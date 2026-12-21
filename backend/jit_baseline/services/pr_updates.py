"""公开 PR 的持久跟踪、固定分析意图与站内事件；不保存个人审查状态。"""
import json
import logging
import math
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone

from .. import collect
from ..errors import BaselineError
from .check_publication import CheckPublicationService
from .pr_review import github_source
from .sync import DISTRIBUTION_RULE, PROGRESS, distribution_of

LOGGER = logging.getLogger('jit.catalog')
RETRY_DELAYS = (60, 300, 900)
TRANSIENT = {'PR_RATE_LIMITED', 'PR_SOURCE_UNAVAILABLE', 'PR_VERSION_CHANGED',
             'REPOSITORY_UNAVAILABLE', 'REPOSITORY_CHECK_TIMEOUT', 'NETWORK_ERROR'}
TERMINAL = {'completed', 'failed', 'cancelled', 'interrupted'}
SCORING_CONTRACT = 'pr-commits-v1:' + DISTRIBUTION_RULE
DEEP_LIMIT = 20
QUEUE_LIMIT = 2
LEASE_SECONDS = 600
BATCH_LIMIT_MAX = 500
BATCH_CANCELLED = 'PR_BATCH_CANCELLED'
BATCH_CANCELLED_MESSAGE = '批次已取消，未提交的条目不再处理'


def _dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


class PullRequestUpdates:
    def __init__(self, sync_service, pr_review, *, clock=None, executor=None):
        self.service = sync_service
        self.review = pr_review
        self.storage = sync_service.sync.storage
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix='pr-check')
        self.stop = threading.Event()
        self.lock = threading.RLock()
        self.thread = None
        self.publisher = CheckPublicationService(self.storage)

    def _now(self):
        value = self.clock()
        return value if isinstance(value, str) else value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')

    def _after(self, seconds):
        return (datetime.fromisoformat(self._now().replace('Z', '+00:00')) + timedelta(seconds=seconds)).isoformat().replace('+00:00', 'Z')

    def start(self):
        with self.lock:
            if self.thread is None and not self.stop.is_set():
                self._recover_leases()
                self._recover_batches()
                self.thread = threading.Thread(target=self._loop, daemon=True, name='pr-schedule')
                self.thread.start()

    def _loop(self):
        while not self.stop.is_set():
            try:
                self.tick()
            except BaselineError as exc:
                if exc.code != 'STORAGE_UNAVAILABLE':
                    LOGGER.warning('PR 跟踪检查失败：%s', exc.code)
            except Exception:
                LOGGER.exception('PR 跟踪调度失败')
            self.stop.wait(5)

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=10)
        self.executor.shutdown(wait=True)

    def _repository(self, repository_id):
        repository = self.service.sync.repository_get(repository_id)
        if repository is None:
            raise BaselineError('REPOSITORY_UNKNOWN', '项目不存在')
        try:
            owner, name, number = github_source(repository['url'])
            supported = number is None
        except BaselineError:
            owner, name, supported = None, None, False
        return repository, owner, name, supported

    def _row(self, repository_id):
        with self.storage.connection() as db:
            row = db.execute('SELECT * FROM pr_watch WHERE repository_id=?', (repository_id,)).fetchone()
        return dict(row) if row else dict(repository_id=repository_id, enabled=0, ever_enabled=0, model_id=None,
            interval_seconds=300, status='idle', last_checked_at=None, next_check_at=None,
            error_code=None, retry_not_before=None, discovery_complete=0, initial_done=0)

    def _recover_leases(self):
        with self.storage.connection(write=True) as db:
            return db.execute("UPDATE pr_watch SET status='error',error_code='SYNC_INTERRUPTED',"
                'check_token=NULL,lease_until=NULL WHERE status=\'checking\' AND (lease_until IS NULL OR lease_until<=?)',
                (self._now(),)).rowcount

    def _recover_batches(self):
        """服务重启时未完成批次如实标为中断；已请求取消的批次标为已取消。"""
        now = self._now()
        with self.storage.connection(write=True) as db:
            count = db.execute("UPDATE pr_batch SET status='interrupted',error_code='SYNC_INTERRUPTED',"
                'error_message=?,updated_at=?,completed_at=? WHERE status IN (\'discovering\',\'running\')',
                ('服务重启时批量分析未完成，请重试失败项', now, now)).rowcount
            db.execute("UPDATE pr_batch SET cancelled_at=?,error_code=?,error_message=? "
                       'WHERE cancelled_at IS NULL AND cancel_requested_at IS NOT NULL '
                       "AND status IN ('discovering','running','interrupted')",
                       (now, BATCH_CANCELLED, '服务重启时批次取消未完成，已停止未提交条目'))
        return count

    def get(self, repository_id):
        _, _, _, supported = self._repository(repository_id)
        row = self._row(repository_id)
        with self.storage.connection() as db:
            cached = db.execute("SELECT COUNT(*),COALESCE(SUM(draft=0),0) FROM pr_cache WHERE repository_id=? AND remote_state='open'", (repository_id,)).fetchone()
            pending = db.execute('SELECT COUNT(*) FROM pr_auto_intent i JOIN pr_cache c ON c.repository_id=i.repository_id AND c.number=i.number '
                "WHERE i.repository_id=? AND i.model_id=? AND c.snapshot_id=i.snapshot_id AND c.remote_state='open' AND c.draft=0 "
                "AND i.status IN ('pending','backoff')", (repository_id, row['model_id'])).fetchone()[0]
        return dict(repositoryId=repository_id, supported=supported, enabled=bool(row['enabled']),
            modelId=row['model_id'], intervalSeconds=row['interval_seconds'], status=row['status'],
            lastCheckedAt=row['last_checked_at'], nextCheckAt=row['next_check_at'] if row['enabled'] else None,
            errorCode=row['error_code'], retryNotBefore=row['retry_not_before'],
            discoveryComplete=bool(row['discovery_complete']), initialScanComplete=bool(row['initial_done']),
            publicOnly=True, maxDeepChecks=DEEP_LIMIT, maxAutomaticQueued=QUEUE_LIMIT,
            openCachedCount=cached[0], eligibleCachedCount=cached[1], pendingCount=pending,
            discoveryPage=row.get('discovery_page', 1))

    def configure(self, repository_id, payload, *, authorize=None):
        allowed = {'enabled', 'modelId', 'intervalSeconds', 'confirmExisting'}
        if (not isinstance(payload, dict) or not payload or set(payload) - allowed
                or 'enabled' in payload and type(payload['enabled']) is not bool
                or 'confirmExisting' in payload and type(payload['confirmExisting']) is not bool
                or 'modelId' in payload and (not isinstance(payload['modelId'], str) or not payload['modelId'].strip())
                or 'intervalSeconds' in payload and (type(payload['intervalSeconds']) is not int or not 300 <= payload['intervalSeconds'] <= 86400)):
            raise BaselineError('INPUT_INVALID', 'PR 跟踪设置无效，检查间隔至少五分钟')
        with self.lock:
            _, _, _, supported = self._repository(repository_id)
            row = self._row(repository_id)
            if authorize is not None and row['model_id']:
                authorize(row['model_id'])
            enabled = payload.get('enabled', bool(row['enabled']))
            model_id = payload.get('modelId', row['model_id'])
            if enabled and not supported:
                raise BaselineError('PR_SOURCE_UNAVAILABLE', '自动 PR 跟踪只支持公开 GitHub 项目')
            if enabled and not row['ever_enabled'] and not payload.get('confirmExisting'):
                raise BaselineError('INPUT_INVALID', '首次开启需确认分析当前开放且非草稿的 PR')
            if row['status'] == 'checking' and model_id != row['model_id']:
                raise BaselineError('CONFLICT_ACTIVE_SYNC', '正在检查 PR，请稍后修改模型')
            if enabled and not model_id:
                model_id = self.service.catalog.default_model_id()
                if not model_id:
                    raise BaselineError('DEFAULT_MODEL_REQUIRED', '请选择兼容模型或先设置默认模型')
            if 'modelId' in payload or enabled:
                if authorize is not None and model_id != row['model_id']:
                    authorize(model_id)
                self.service._pr_model_schema(model_id)
            interval = payload.get('intervalSeconds', row['interval_seconds'])
            now = self._now()
            with self.storage.connection(write=True) as db:
                db.execute('INSERT OR IGNORE INTO pr_watch(repository_id) VALUES (?)', (repository_id,))
                db.execute('UPDATE pr_watch SET enabled=?,ever_enabled=MAX(ever_enabled,?),model_id=?,interval_seconds=?,next_check_at=?, '
                    "status=CASE WHEN status='checking' THEN status ELSE ? END,error_code=NULL WHERE repository_id=?",
                    (int(enabled), int(enabled), model_id, interval, max(now, row['retry_not_before'] or now) if enabled else None,
                     'idle' if enabled else 'paused', repository_id))
            return self.get(repository_id)

    @staticmethod
    def _pagination(state, page):
        if state not in ('open', 'closed', 'all') or type(page) is not int or not 1 <= page <= 100:
            raise BaselineError('INPUT_INVALID', 'PR 列表参数无效')

    @staticmethod
    # 把前端传来的范围整理成统一格式。limit 是从头取多少条，page 是取第几页，两个数字含义不同。
    def _batch_scope(payload):
        """校验批量范围；省略时保持全部开放 PR。"""
        if payload is None:
            return {'kind': 'all', 'limit': None, 'page': None}
        if not isinstance(payload, dict) or set(payload) - {'kind', 'limit', 'page'}:
            raise BaselineError('INPUT_INVALID', '批量范围参数无效')
        kind = payload.get('kind', 'all')
        if kind == 'all':
            return {'kind': 'all', 'limit': None, 'page': None}
        if kind == 'limit':
            limit = payload.get('limit')
            if type(limit) is not int or not 1 <= limit <= BATCH_LIMIT_MAX:
                raise BaselineError('INPUT_INVALID', f'批量数量必须是 1 到 {BATCH_LIMIT_MAX} 之间的整数')
            return {'kind': 'limit', 'limit': limit, 'page': None}
        if kind == 'page':
            page = payload.get('page')
            if type(page) is not int or not 1 <= page <= 100:
                raise BaselineError('INPUT_INVALID', '批量页码必须是 1 到 100 之间的整数')
            return {'kind': 'page', 'limit': None, 'page': page}
        raise BaselineError('INPUT_INVALID', '批量范围只能是全部、前 N 个或当前页')

    def open_count(self, repository_id):
        _, _, _, supported = self._repository(repository_id)
        return self.review.count_open(repository_id) if supported else {'count': None}

    # 从这里读批量分析。先固定模型和范围，再看项目有没有活跃批次，最后才创建任务。
    # 这里的锁保护“查到没有进行中的批次，再写入一条新记录”这两个连续动作。
    def analyze_all_prs(self, repository_id, model_id=None, request_id=None, scope=None, *, authorize=None):
        """创建或复用一次「分析全部 PR」持久批次。

        批次在开始时固定真实兼容模型与范围，随后按范围获取开放 PR 条目，
        再逐条刷新快照并复用/入队分析。返回批次进度，而不是候选数量回执。
        """
        _, _, _, supported = self._repository(repository_id)
        if not supported:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '该项目不是公开 GitHub 来源')
        fixed_model = self._fixed_model(model_id, authorize=authorize)
        fixed_scope = self._batch_scope(scope)
        with self.lock:
            row = self._active_batch_row(repository_id)
            if row is not None:
                if row['model_id'] != fixed_model:
                    raise BaselineError('CONFLICT_ACTIVE_SYNC',
                                        '已有进行中的批量分析，请等待完成或使用同一模型')
                # 同一个项目的两个标签页可能同时发起分析，不能把上一页的任务当成新范围。
                active_scope = (row.get('scope_kind') or 'all', row.get('scope_limit'), row.get('scope_page'))
                if active_scope != (fixed_scope['kind'], fixed_scope['limit'], fixed_scope['page']):
                    raise BaselineError('CONFLICT_ACTIVE_SYNC', '已有其他范围的批量分析，请等待完成后再提交')
                return self.batch(repository_id, row['id'])
            batch_id = str(uuid.uuid4())
            now = self._now()
            with self.storage.connection(write=True) as db:
                db.execute('INSERT INTO pr_batch(id,repository_id,model_id,status,discovery_complete,'
                           'discovered,request_id,scope_kind,scope_limit,scope_page,created_at,updated_at) '
                           'VALUES (?,?,?,?,0,0,?,?,?,?,?,?)',
                           (batch_id, repository_id, fixed_model, 'discovering', request_id,
                            fixed_scope['kind'], fixed_scope['limit'], fixed_scope['page'], now, now))
            try:
                self.executor.submit(self._run_batch, batch_id, repository_id, fixed_model, fixed_scope)
            except RuntimeError as exc:
                self._finish_batch(batch_id, 'interrupted', 'SYNC_SERVICE_STOPPING',
                                   'PR 批量分析服务正在停止，请稍后重试')
                raise BaselineError('SYNC_SERVICE_STOPPING', 'PR 批量分析服务正在停止') from exc
        return self.batch(repository_id, batch_id)

    def analyze_pr(self, repository_id, number, model_id=None, retry=False, *, authorize=None, can_view=None):
        """为项目 PR 读取固定快照并创建分析；列表页可直接调用。"""
        _, owner, name, supported = self._repository(repository_id)
        if not supported:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '该项目不是公开 GitHub 来源')
        prepared = self.review.refresh(owner, name, number, repository_id)
        snapshot_id = prepared['snapshot']['snapshotId']
        payload = {'modelId': model_id} if model_id else {}
        if retry:
            payload['retry'] = True
        return self.review.analyze(snapshot_id, payload, authorize=authorize, can_view=can_view)

    # 只在确定批次身份时读取默认模型。逐条执行时沿用选定的编号，避免中途改默认值造成同一批使用多个模型。
    def _fixed_model(self, model_id=None, *, authorize=None):
        """批次开始时解析并固定模型；未选择时固定当时默认模型。"""
        fixed = model_id or self.service.catalog.default_model_id()
        if not fixed:
            raise BaselineError('DEFAULT_MODEL_REQUIRED', '请选择兼容模型或先设置默认模型')
        if authorize is not None:
            authorize(fixed)
        self.service._pr_model_schema(fixed)
        return fixed

    def _active_batch_row(self, repository_id):
        with self.storage.connection() as db:
            row = db.execute("SELECT * FROM pr_batch WHERE repository_id=? AND status IN ('discovering','running') "
                             'ORDER BY created_at DESC, id DESC LIMIT 1', (repository_id,)).fetchone()
        return dict(row) if row else None

    def _finish_batch(self, batch_id, status, error_code=None, error_message=None):
        now = self._now()
        with self.storage.connection(write=True) as db:
            db.execute('UPDATE pr_batch SET status=?,error_code=?,error_message=?,updated_at=?,completed_at=? WHERE id=?',
                       (status, error_code, error_message, now, now, batch_id))

    def _item(self, batch_id, number, status, *, snapshot_id=None, sync_id=None, model_id=None,
              error_code=None, error_message=None):
        with self.storage.connection(write=True) as db:
            db.execute('INSERT INTO pr_batch_item(batch_id,number,status,snapshot_id,sync_id,model_id,'
                       'error_code,error_message,updated_at) VALUES (?,?,?,?,?,?,?,?,?) '
                       'ON CONFLICT(batch_id,number) DO UPDATE SET status=excluded.status,'
                       'snapshot_id=excluded.snapshot_id,sync_id=excluded.sync_id,model_id=excluded.model_id,'
                       'error_code=excluded.error_code,error_message=excluded.error_message,'
                       'updated_at=excluded.updated_at',
                       (batch_id, number, status, snapshot_id, sync_id, model_id,
                        error_code, error_message, self._now()))

    def _cancel_requested(self, batch_id):
        with self.storage.connection() as db:
            row = db.execute('SELECT cancel_requested_at,cancelled_at FROM pr_batch WHERE id=?',
                             (batch_id,)).fetchone()
        return bool(row and (row['cancel_requested_at'] or row['cancelled_at']))

    def _converge_cancel(self, batch_id):
        """把未提交条目标记为取消，并结束批次；已入队任务保持原状态。"""
        now = self._now()
        with self.storage.connection(write=True) as db:
            db.execute("UPDATE pr_batch_item SET status='failed',error_code=?,error_message=?,updated_at=? "
                       "WHERE batch_id=? AND status='pending'",
                       (BATCH_CANCELLED, BATCH_CANCELLED_MESSAGE, now, batch_id))
            db.execute('UPDATE pr_batch SET status=?,cancelled_at=?,error_code=?,error_message=?,'
                       'updated_at=?,completed_at=? WHERE id=?',
                       ('interrupted', now, BATCH_CANCELLED, BATCH_CANCELLED_MESSAGE, now, now, batch_id))

    def cancel_batch(self, repository_id, batch_id, *, authorize=None):
        """请求取消批次；重复取消幂等，已结束批次返回冲突。"""
        self._repository(repository_id)
        with self.lock:
            with self.storage.connection() as db:
                row = db.execute('SELECT * FROM pr_batch WHERE id=? AND repository_id=?',
                                 (batch_id, repository_id)).fetchone()
            if row is None:
                raise BaselineError('NOT_FOUND', 'PR 批量分析批次不存在')
            if authorize is not None:
                authorize(row['model_id'])
            if row['cancelled_at']:
                return self.batch(repository_id, batch_id)
            if row['status'] not in ('discovering', 'running'):
                raise BaselineError('PR_BATCH_NOT_CANCELLABLE', '该批次已经结束，无法取消')
            if row['cancel_requested_at'] is None:
                with self.storage.connection(write=True) as db:
                    db.execute('UPDATE pr_batch SET cancel_requested_at=?,updated_at=? WHERE id=?',
                               (self._now(), self._now(), batch_id))
        return self.batch(repository_id, batch_id)

    def _repository_cache(self, repository_id):
        repository = self.service.sync.repository_get(repository_id)
        if (repository is None or not collect._is_remote(repository['url'])
                or not collect._cache_enabled()):
            return nullcontext()
        cached = collect._cache_root() / f"{collect._cache_key(repository['url'])}.git"
        if not cached.exists():
            # 首次批次由各分析作业按需填充缓存；已有副本时整批持有租约，避免边分析边被淘汰。
            return nullcontext()
        return collect._cache_lease(repository['url'], 'HEAD')

    def _run_batch(self, batch_id, repository_id, model_id, scope):
        with self._repository_cache(repository_id):
            self._run_batch_inner(batch_id, repository_id, model_id, scope)

    def _run_batch_inner(self, batch_id, repository_id, model_id, scope):
        """按范围发现条目后逐条刷新快照、复用或入队；失败逐条记录，不吞掉批次状态。"""
        discovered, discovery_error = [], None
        try:
            _, owner, name, _ = self._repository(repository_id)
            if scope['kind'] == 'page':
                result = self._refresh_list(repository_id, 'open', scope['page'])
                discovered.extend((item['number'], item) for item in result['pullRequests'])
            else:
                for page in range(1, 101):
                    if self.stop.is_set():
                        raise BaselineError('SYNC_SERVICE_STOPPING', 'PR 批量分析服务正在停止')
                    if self._cancel_requested(batch_id):
                        self._converge_cancel(batch_id)
                        return
                    result = self._refresh_list(repository_id, 'open', page)
                    discovered.extend((item['number'], item) for item in result['pullRequests'])
                    if scope['kind'] == 'limit' and len({number for number, _ in discovered}) >= scope['limit']:
                        break
                    if not result['hasMore']:
                        break
                    if page == 100:
                        raise BaselineError('PR_SOURCE_TOO_LARGE', '开放 PR 超过可读取分页上限，范围可能不完整')
        except BaselineError as exc:
            discovery_error = exc
        except Exception:
            LOGGER.exception('PR 批量发现失败')
            discovery_error = BaselineError('PR_SOURCE_UNAVAILABLE', '开放 PR 范围读取失败，请重试')

        numbers, seen = [], set()
        for number, _ in discovered:
            if number not in seen:
                seen.add(number)
                numbers.append(number)
        if scope['kind'] == 'limit':
            numbers = numbers[:scope['limit']]
        for number in numbers:
            self._item(batch_id, number, 'pending', model_id=model_id)
        with self.storage.connection(write=True) as db:
            db.execute('UPDATE pr_batch SET discovered=?,discovery_complete=?,status=?,updated_at=?,'
                       'error_code=?,error_message=? WHERE id=?',
                       (len(numbers), int(discovery_error is None), 'running', self._now(),
                        discovery_error.code if discovery_error else None,
                        str(discovery_error) if discovery_error else None, batch_id))

        if self._cancel_requested(batch_id):
            self._converge_cancel(batch_id)
            return

        failures = successes = 0
        try:
            for number in numbers:
                if self.stop.is_set():
                    raise BaselineError('SYNC_SERVICE_STOPPING', 'PR 批量分析服务正在停止')
                if self._cancel_requested(batch_id):
                    self._converge_cancel(batch_id)
                    return
                try:
                    self._submit_item(batch_id, repository_id, owner, name, number, model_id)
                    successes += 1
                except BaselineError as exc:
                    failures += 1
                    self._item(batch_id, number, 'failed', model_id=model_id,
                               error_code=exc.code, error_message=str(exc))
                except Exception:
                    failures += 1
                    LOGGER.exception('PR 批量分析单条失败 repository=%s number=%s', repository_id, number)
                    self._item(batch_id, number, 'failed', model_id=model_id,
                               error_code='PR_SOURCE_UNAVAILABLE',
                               error_message='该 PR 当前无法读取或提交分析，可稍后重试')
        except BaselineError as exc:
            self._finish_batch(batch_id, 'interrupted', exc.code, str(exc))
            return
        except Exception:
            LOGGER.exception('PR 批量分析中断')
            self._finish_batch(batch_id, 'interrupted', 'PR_SOURCE_UNAVAILABLE',
                               '批量分析中断，可稍后重试失败项')
            return

        if discovery_error is not None:
            status = 'partial' if successes else 'failed'
        elif failures and not successes:
            status = 'failed'
        elif failures:
            status = 'partial'
        else:
            status = 'completed'
        self._finish_batch(batch_id, status,
                           discovery_error.code if discovery_error else None,
                           str(discovery_error) if discovery_error else None)

    def _submit_item(self, batch_id, repository_id, owner, name, number, model_id):
        prepared = self.review.refresh(owner, name, number, repository_id)
        snapshot_id = prepared['snapshot']['snapshotId']
        records = [record for record in self.review.analyses(snapshot_id)['analyses']
                   if self._model(record['sync']) == model_id]
        active = next((record['sync'] for record in records
                       if record['sync']['status'] in PROGRESS), None)
        if active is not None:
            self._item(batch_id, number, 'submitted', snapshot_id=snapshot_id,
                       sync_id=active['syncId'], model_id=model_id)
            return
        completed = next((record['sync'] for record in records
                          if record['sync']['status'] == 'completed'), None)
        if completed is not None:
            self._item(batch_id, number, 'reused', snapshot_id=snapshot_id,
                       sync_id=completed['syncId'], model_id=model_id)
            return
        # 用户本次主动发起：失败、取消或中断的旧任务允许创建重试；后台轮询不会走到这里。
        retry = any(record['sync']['status'] in ('failed', 'cancelled', 'interrupted')
                    for record in records)
        envelope = self.review.analyze(snapshot_id, {'modelId': model_id}, retry=retry)
        jobs = [record['sync'] for record in envelope['analyses'] if self._model(record['sync']) == model_id]
        if not jobs:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '分析未返回固定模型的任务')
        job = next((item for item in jobs if item['status'] in PROGRESS), jobs[0])
        self._item(batch_id, number, 'submitted', snapshot_id=snapshot_id,
                   sync_id=job['syncId'], model_id=model_id)

    def batch(self, repository_id, batch_id):
        self._repository(repository_id)
        with self.storage.connection() as db:
            row = db.execute('SELECT * FROM pr_batch WHERE id=? AND repository_id=?',
                             (batch_id, repository_id)).fetchone()
            if row is None:
                raise BaselineError('NOT_FOUND', 'PR 批量分析批次不存在')
            items = db.execute('SELECT * FROM pr_batch_item WHERE batch_id=? ORDER BY number',
                               (batch_id,)).fetchall()
            jobs = {}
            sync_ids = [item['sync_id'] for item in items if item['sync_id']]
            if sync_ids:
                marks = ','.join('?' for _ in sync_ids)
                jobs = {job['id']: job for job in db.execute(
                    f'SELECT id,status,model_id,resolved_model_id,requested_model_id,error_code,error_message '
                    f'FROM repository_sync WHERE id IN ({marks})', sync_ids)}
        return self._batch_view(dict(row), [dict(item) for item in items], jobs)

    def latest_batch(self, repository_id, *, can_view=None):
        self._repository(repository_id)
        with self.storage.connection() as db:
            rows = db.execute('SELECT id,model_id FROM pr_batch WHERE repository_id=? '
                              'ORDER BY created_at DESC, id DESC', (repository_id,))
            row = next((row for row in rows if can_view is None or can_view(row['model_id'])), None)
        return self.batch(repository_id, row['id']) if row else None

    # 先查看原批次中每一项的实际状态。用户点重试时，已经成功的 PR 不应再次排队。
    def retry_batch(self, repository_id, batch_id, request_id=None, kind='failed', *, authorize=None):
        """把指定状态（失败或中断）的条目复制到新批次，固定原模型，不复活原批次。"""
        if kind not in ('failed', 'interrupted'):
            raise BaselineError('INPUT_INVALID', '重试范围只能是失败项或中断项')
        original = self.batch(repository_id, batch_id)
        if authorize is not None:
            authorize(original['modelId'])
        if original['status'] in ('discovering', 'running'):
            raise BaselineError('CONFLICT_ACTIVE_SYNC', '批次仍在处理，请等待完成后再重试失败项')
        def wanted(item):
            # 单个 PR 分析被取消仍属可重试的失败工作；批次取消产生的条目不跟着重试。
            if kind == 'failed':
                return (item['effectiveStatus'] == 'failed'
                        or (item['effectiveStatus'] == 'cancelled' and item['errorCode'] != BATCH_CANCELLED))
            return item['effectiveStatus'] == 'interrupted'

        failed = [item['number'] for item in original['items'] if wanted(item)]
        if not failed:
            label = '失败' if kind == 'failed' else '中断'
            raise BaselineError('TASK_NOT_RETRYABLE', f'该批次没有可重试的{label}项')
        fixed_model = self._fixed_model(original['modelId'])
        with self.lock:
            active = self._active_batch_row(repository_id)
            if active is not None:
                if active['model_id'] != fixed_model:
                    raise BaselineError('CONFLICT_ACTIVE_SYNC', '已有进行中的批量分析，请等待完成')
                return self.batch(repository_id, active['id'])
            new_id, now = str(uuid.uuid4()), self._now()
            with self.storage.connection(write=True) as db:
                db.execute('INSERT INTO pr_batch(id,repository_id,model_id,status,discovery_complete,'
                           'discovered,retry_of,request_id,scope_kind,scope_limit,created_at,updated_at) '
                           'VALUES (?,?,?,?,0,?,?,?,?,?,?,?)',
                           (new_id, repository_id, fixed_model, 'discovering', len(failed),
                            batch_id, request_id, 'retry', len(failed), now, now))
                for number in failed:
                    db.execute('INSERT INTO pr_batch_item(batch_id,number,status,model_id,updated_at) '
                               'VALUES (?,?,?,?,?)', (new_id, number, 'pending', fixed_model, now))
            try:
                self.executor.submit(self._run_batch_items, new_id, repository_id, fixed_model, failed)
            except RuntimeError as exc:
                self._finish_batch(new_id, 'interrupted', 'SYNC_SERVICE_STOPPING',
                                   'PR 批量分析服务正在停止，请稍后重试')
                raise BaselineError('SYNC_SERVICE_STOPPING', 'PR 批量分析服务正在停止') from exc
        return self.batch(repository_id, new_id)

    def _run_batch_items(self, batch_id, repository_id, model_id, numbers):
        with self._repository_cache(repository_id):
            self._run_batch_items_inner(batch_id, repository_id, model_id, numbers)

    def _run_batch_items_inner(self, batch_id, repository_id, model_id, numbers):
        """重试批次不重新发现范围；只处理复制过来的失败条目。"""
        _, owner, name, _ = self._repository(repository_id)
        with self.storage.connection(write=True) as db:
            db.execute("UPDATE pr_batch SET status='running',discovery_complete=1,discovered=?,updated_at=? "
                       'WHERE id=?', (len(numbers), self._now(), batch_id))
        failures = successes = 0
        try:
            for number in numbers:
                if self.stop.is_set():
                    raise BaselineError('SYNC_SERVICE_STOPPING', 'PR 批量分析服务正在停止')
                if self._cancel_requested(batch_id):
                    self._converge_cancel(batch_id)
                    return
                try:
                    self._submit_item(batch_id, repository_id, owner, name, number, model_id)
                    successes += 1
                except BaselineError as exc:
                    failures += 1
                    self._item(batch_id, number, 'failed', model_id=model_id,
                               error_code=exc.code, error_message=str(exc))
                except Exception:
                    failures += 1
                    LOGGER.exception('PR 批量重试单条失败 repository=%s number=%s', repository_id, number)
                    self._item(batch_id, number, 'failed', model_id=model_id,
                               error_code='PR_SOURCE_UNAVAILABLE',
                               error_message='该 PR 当前无法读取或提交分析，可稍后重试')
        except BaselineError as exc:
            self._finish_batch(batch_id, 'interrupted', exc.code, str(exc))
            return
        self._finish_batch(batch_id, 'partial' if failures and successes else 'failed' if failures else 'completed')

    def _batch_view(self, row, items, jobs):
        counts = {key: 0 for key in ('pending', 'queued', 'running', 'completed', 'failed',
                                     'cancelled', 'interrupted', 'skipped')}
        submission = {key: 0 for key in ('pending', 'submitted', 'reused', 'failed', 'skipped')}
        result = []
        for item in items:
            job = jobs.get(item['sync_id'])
            status = job['status'] if job else None
            if item['status'] == 'reused':
                effective = 'completed'
            elif item['status'] == 'failed':
                effective = 'cancelled' if item['error_code'] == BATCH_CANCELLED else 'failed'
            elif item['status'] == 'skipped':
                effective = 'skipped'
            elif item['status'] == 'pending':
                effective = 'pending'
            elif item['sync_id'] and job is None:
                effective = 'failed'
            else:
                effective = status if status in counts else 'queued'
            counts[effective] = counts.get(effective, 0) + 1
            submission[item['status']] = submission.get(item['status'], 0) + 1
            error_code, error_message = item['error_code'], item['error_message']
            if not error_code and job and job['error_code']:
                error_code, error_message = job['error_code'], job['error_message']
            result.append(dict(number=item['number'], status=item['status'], effectiveStatus=effective,
                               snapshotId=item['snapshot_id'], syncId=item['sync_id'],
                               modelId=item['model_id'], errorCode=error_code,
                               errorMessage=error_message, updatedAt=item['updated_at']))
        scope_kind = row.get('scope_kind') or 'all'
        scope = {'kind': scope_kind}
        if scope_kind == 'limit':
            scope['limit'] = row.get('scope_limit')
        elif scope_kind == 'page':
            scope['page'] = row.get('scope_page')
        elif scope_kind == 'retry':
            scope['count'] = row.get('scope_limit')
        return dict(batchId=row['id'], repositoryId=row['repository_id'], modelId=row['model_id'],
                    status='cancelled' if row.get('cancelled_at') else row['status'],
                    discoveryComplete=bool(row['discovery_complete']),
                    discovered=row['discovered'], retryOf=row['retry_of'], scope=scope,
                    cancelRequested=bool(row.get('cancel_requested_at')),
                    cancelledAt=row.get('cancelled_at'),
                    createdAt=row['created_at'], updatedAt=row['updated_at'],
                    completedAt=row['completed_at'],
                    error=({'code': row['error_code'], 'message': row['error_message']}
                           if row['error_code'] else None),
                    counts=counts, submission=submission, items=result)

    def list_prs(self, repository_id, state='open', page=1, *, can_view=None):
        """只读取持久缓存；GET 不访问远端，也不补建配置或项目。"""
        self._pagination(state, page)
        _, owner, name, supported = self._repository(repository_id)
        result = dict(repositoryId=repository_id, supported=supported, pullRequests=[], page=page,
                      hasMore=False, checkedAt=None, publicOnly=True, discoveryComplete=False)
        if not supported:
            return result
        result.update(owner=owner, name=name)
        with self.storage.connection() as db:
            saved = db.execute('SELECT * FROM pr_list_page WHERE repository_id=? AND state=? AND page=?',
                               (repository_id, state, page)).fetchone()
            watch = db.execute('SELECT * FROM pr_watch WHERE repository_id=?', (repository_id,)).fetchone()
            result['discoveryComplete'] = bool(watch and watch['discovery_complete'])
            if saved is None:
                return result
            result.update(checkedAt=saved['checked_at'], hasMore=bool(saved['has_more']), errorCode=saved['error_code'])
            for number in json.loads(saved['numbers_json']):
                row = db.execute('SELECT * FROM pr_cache WHERE repository_id=? AND number=?', (repository_id, number)).fetchone()
                if row is None:
                    continue
                item = dict(number=row['number'], title=row['title'], author=row['author'], url=row['url'],
                            updatedAt=row['updated_at'], remoteState=row['remote_state'], draft=bool(row['draft']))
                snapshot_id = row['snapshot_id']
                if snapshot_id is None:
                    # 用户手动查看后保存的快照在 pr_latest；列表也要能关联它的分析。
                    # 比较前统一小写：仓库 URL 中的 owner 大小写与 pr_latest 保存值可能不同。
                    latest = db.execute('SELECT snapshot_id FROM pr_latest WHERE repository_id=? AND lower(owner)=? '
                                        'AND lower(name)=? AND number=?',
                                        (repository_id, owner.lower(), name.lower(), number)).fetchone()
                    snapshot_id = latest['snapshot_id'] if latest else None
                snapshot_payload = None
                if snapshot_id:
                    item['snapshotId'] = snapshot_id
                    snapshot_row = db.execute(
                        'SELECT payload_json FROM pr_snapshot WHERE id=?', (snapshot_id,),
                    ).fetchone()
                    if snapshot_row:
                        try:
                            snapshot_payload = json.loads(snapshot_row['payload_json'])
                        except (TypeError, ValueError):
                            snapshot_payload = None
                    if snapshot_payload:
                        commits = snapshot_payload.get('commits')
                        item['headSha'] = snapshot_payload.get('headSha')
                        item['commitsComplete'] = bool(snapshot_payload.get('commitsComplete'))
                        item['commitCount'] = snapshot_payload.get('totalCommits')
                        item['commits'] = [
                            {
                                'sha': commit.get('sha'),
                                'message': commit.get('message'),
                                'time': commit.get('time'),
                            }
                            for commit in (commits if isinstance(commits, list) else [])
                            if isinstance(commit, dict) and isinstance(commit.get('sha'), str)
                        ]
                    item['checkedAt'] = snapshot_payload.get('capturedAt') if snapshot_payload else row['checked_at']
                    intent = None
                    if row['snapshot_id']:
                        intent = db.execute('SELECT * FROM pr_auto_intent WHERE repository_id=? AND number=? AND snapshot_id=? '
                            'AND model_id=? ORDER BY updated_at DESC LIMIT 1',
                            (repository_id, number, row['snapshot_id'], watch['model_id'] if watch else None)).fetchone()
                    if intent and can_view is not None and not can_view(intent['model_id']):
                        intent = None
                    if intent:
                        item.update(analysisStatus=intent['status'], modelId=intent['model_id'], syncId=intent['sync_id'])
                        if intent['sync_id']:
                            job = db.execute('SELECT status FROM repository_sync WHERE id=?', (intent['sync_id'],)).fetchone()
                            if job and job[0] in PROGRESS:
                                item['analysisStatus'] = 'queued' if job[0] == 'queued' else 'running'
                    analysis_sync = intent['sync_id'] if intent and intent['sync_id'] else None
                    if analysis_sync is None:
                        attempts = db.execute('SELECT s.id AS sync_id, s.status AS status, '
                                              'COALESCE(s.model_id,s.resolved_model_id,s.requested_model_id) AS model_id, '
                                              's.feature_source_json FROM pr_analysis a '
                                              'JOIN repository_sync s ON s.id=a.sync_id WHERE a.snapshot_id=? '
                                              'ORDER BY a.created_at DESC, s.rowid DESC', (snapshot_id,))
                        manual = next((attempt for attempt in attempts if can_view is None
                                       or not attempt['model_id'] or can_view(attempt['model_id'])), None)
                        if manual:
                            analysis_sync = manual['sync_id']
                            state = manual['status']
                            mapped = ('completed' if state == 'completed' else 'queued' if state == 'queued'
                                      else state if state in ('failed', 'cancelled', 'interrupted') else 'running')
                            item.update(analysisStatus=mapped, syncId=analysis_sync,
                                        modelId=manual['model_id'])
                            if manual['feature_source_json']:
                                item['featureSource'] = json.loads(manual['feature_source_json'])
                    if analysis_sync and item.get('analysisStatus') == 'completed':
                        shas = [
                            commit.get('sha')
                            for commit in ((snapshot_payload or {}).get('commits') or [])
                            if isinstance(commit, dict) and commit.get('sha')
                        ]
                        if shas:
                            marks = ','.join('?' for _ in shas)
                            stats = db.execute(f'SELECT COUNT(*), MAX(risk) FROM repository_commit WHERE sync_id=? AND commit_id IN ({marks})',
                                               (analysis_sync, *shas)).fetchone()
                            if stats and stats[0]:
                                item.update(scoredCommits=stats[0], maxRisk=stats[1])
                result['pullRequests'].append(item)
        return result

    def refresh_list(self, repository_id, state='open', page=1, *, can_view=None):
        self._pagination(state, page)
        if not self._repository(repository_id)[3]:
            return self.list_prs(repository_id, state, page, can_view=can_view)
        try:
            self._refresh_list(repository_id, state, page)
        except BaselineError as exc:
            self._list_error(repository_id, state, page, exc.code)
        return self.list_prs(repository_id, state, page, can_view=can_view)

    def _list_error(self, repository_id, state, page, code):
        with self.storage.connection(write=True) as db:
            db.execute("INSERT INTO pr_list_page(repository_id,state,page,numbers_json,error_code) VALUES (?,?,?,'[]',?) "
                'ON CONFLICT(repository_id,state,page) DO UPDATE SET error_code=excluded.error_code',
                (repository_id, state, page, code))

    def _refresh_list(self, repository_id, state, page, token=None):
        # 不能调用 intake：它会登记项目；公开性及基项目身份由此专用入口再次校验。
        result = self.review.list_for_repository(repository_id, state=state, page=page)
        _, owner, name, _ = self._repository(repository_id)
        if (result.get('repositoryId') != repository_id or result.get('owner', '').lower() != owner.lower()
                or result.get('name', '').lower() != name.lower()):
            raise BaselineError('INPUT_INVALID', 'PR 列表不属于当前基项目')
        now = self._now()
        with self.storage.connection(write=True) as db:
            if token and not self._owns(db, repository_id, token):
                return None
            numbers = []
            for item in result['pullRequests']:
                number = item['number']
                numbers.append(number)
                db.execute('INSERT INTO pr_cache(repository_id,number,title,author,url,updated_at,remote_state,draft,checked_at) '
                    'VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(repository_id,number) DO UPDATE SET title=excluded.title,'
                    'author=excluded.author,url=excluded.url,updated_at=excluded.updated_at,remote_state=excluded.remote_state,'
                    'draft=excluded.draft,checked_at=excluded.checked_at',
                    (repository_id, number, item['title'], item['author'], item['url'], item['updatedAt'],
                     item['remoteState'], int(bool(item.get('draft'))), now))
            db.execute('INSERT INTO pr_list_page VALUES (?,?,?,?,?,?,NULL) ON CONFLICT(repository_id,state,page) DO UPDATE SET '
                'numbers_json=excluded.numbers_json,has_more=excluded.has_more,checked_at=excluded.checked_at,error_code=NULL',
                (repository_id, state, page, _dump(numbers), int(result['hasMore']), now))
        return result

    @staticmethod
    def _owns(db, repository_id, token):
        return db.execute("SELECT 1 FROM pr_watch WHERE repository_id=? AND check_token=? AND status='checking'",
                          (repository_id, token)).fetchone() is not None

    def _renew(self, repository_id, token):
        with self.storage.connection(write=True) as db:
            return db.execute("UPDATE pr_watch SET lease_until=? WHERE repository_id=? AND check_token=? AND status='checking'",
                              (self._after(LEASE_SECONDS), repository_id, token)).rowcount == 1

    def request(self, repository_id, *, authorize=None):
        with self.lock:
            if self.stop.is_set():
                raise BaselineError('SYNC_SERVICE_STOPPING', 'PR 检查服务正在停止')
            if not self._repository(repository_id)[3]:
                return self.get(repository_id)
            self._recover_leases()
            row, now = self._row(repository_id), self._now()
            if authorize is not None and row['model_id']:
                authorize(row['model_id'])
            if row['status'] == 'checking' or row['retry_not_before'] and row['retry_not_before'] > now:
                return self.get(repository_id)
            token = str(uuid.uuid4())
            with self.storage.connection(write=True) as db:
                db.execute('INSERT OR IGNORE INTO pr_watch(repository_id) VALUES (?)', (repository_id,))
                claimed = db.execute("UPDATE pr_watch SET status='checking',check_token=?,lease_until=?,last_attempt_at=?,error_code=NULL "
                    "WHERE repository_id=? AND status!='checking'", (token, self._after(LEASE_SECONDS), now, repository_id)).rowcount
            if claimed:
                try:
                    self.executor.submit(self._check, repository_id, token)
                except RuntimeError as exc:
                    with self.storage.connection(write=True) as db:
                        db.execute("UPDATE pr_watch SET status='error',check_token=NULL,lease_until=NULL,error_code='SYNC_INTERRUPTED' "
                                   'WHERE repository_id=? AND check_token=?', (repository_id, token))
                    raise BaselineError('SYNC_SERVICE_STOPPING', 'PR 检查服务正在停止') from exc
            return self.get(repository_id)

    def tick(self):
        with self.lock:
            if self.stop.is_set():
                return 0
            self._recover_leases()
            self._observe()
            self.publisher.publish_due()
            with self.storage.connection() as db:
                # 已有检查尚未结束时不再领取，避免执行器队列把项目租约耗尽。
                if db.execute("SELECT 1 FROM pr_watch WHERE status='checking'").fetchone():
                    return 0
                due = db.execute("SELECT repository_id FROM pr_watch WHERE enabled=1 AND status!='checking' "
                    'AND (next_check_at IS NULL OR next_check_at<=?) AND (retry_not_before IS NULL OR retry_not_before<=?) '
                    'ORDER BY last_attempt_at,repository_id LIMIT 1', (self._now(), self._now())).fetchone()
            if due:
                self.request(due[0])
                return 1
            return 0

    def _check(self, repository_id, token):
        error, retry_after, completed = None, 0, False
        try:
            if self.stop.is_set() or not self._renew(repository_id, token):
                return
            row = self._row(repository_id)
            _, owner, name, _ = self._repository(repository_id)
            page = row['discovery_page']
            result = self._refresh_list(repository_id, 'open', page, token)
            if result is None:
                return
            with self.storage.connection(write=True) as db:
                if not self._owns(db, repository_id, token):
                    return
                db.execute('UPDATE pr_watch SET discovery_page=?,discovery_complete=? WHERE repository_id=?',
                    (page + 1 if result['hasMore'] and page < 100 else 1,
                     int(not result['hasMore']), repository_id))
                cached = db.execute('SELECT number FROM pr_cache WHERE repository_id=? '
                    'ORDER BY CASE WHEN number>? THEN 0 ELSE 1 END,number LIMIT ?',
                    (repository_id, row['deep_cursor'], DEEP_LIMIT)).fetchall()
            for cached_row in cached:
                if self.stop.is_set() or not self._renew(repository_id, token):
                    return
                # 暂停不取消已提交分析，但停止随后远端深入检查和新入队。
                if row['enabled'] and not self._row(repository_id)['enabled']:
                    break
                try:
                    self._deep(repository_id, owner, name, cached_row['number'], token)
                except BaselineError as exc:
                    if exc.code in {'PR_RATE_LIMITED', 'STORAGE_UNAVAILABLE', 'REPOSITORY_UNKNOWN'}:
                        raise
                    error = exc.code
                    retry_after = max(retry_after, self._retry_after(exc))
                finally:
                    # 单个来源暂时不可读也推进游标，不能永久饿死其后的 PR。
                    with self.storage.connection(write=True) as db:
                        if self._owns(db, repository_id, token):
                            db.execute('UPDATE pr_watch SET deep_cursor=? WHERE repository_id=?', (cached_row['number'], repository_id))
                if self._row(repository_id).get('check_token') != token:
                    return
            self._announce(repository_id, token)
            self._observe()
            self._schedule(repository_id, token)
            completed = True
        except BaselineError as exc:
            error = exc.code
            retry_after = self._retry_after(exc)
        except Exception:
            LOGGER.exception('PR 项目检查失败')
            error = 'PR_SOURCE_UNAVAILABLE'
        finally:
            with self.lock, self.storage.connection(write=True) as db:
                row = db.execute('SELECT * FROM pr_watch WHERE repository_id=? AND check_token=?', (repository_id, token)).fetchone()
                if row:
                    delay = max(row['interval_seconds'], retry_after)
                    retry = db.execute('SELECT MIN(i.retry_at) FROM pr_auto_intent i JOIN pr_cache c '
                        'ON c.repository_id=i.repository_id AND c.number=i.number WHERE i.repository_id=? '
                        "AND i.status='backoff' AND i.model_id=? AND c.snapshot_id=i.snapshot_id AND c.remote_state='open' AND c.draft=0",
                        (repository_id, row['model_id'])).fetchone()[0]
                    next_at = self._after(delay)
                    if retry and not error:
                        next_at = min(next_at, max(self._after(5), retry))
                    db.execute('UPDATE pr_watch SET status=?,error_code=?,check_token=NULL,lease_until=NULL,'
                        'last_checked_at=CASE WHEN ? THEN ? ELSE last_checked_at END,next_check_at=?,retry_not_before=? WHERE repository_id=?',
                        ('error' if error else ('unchanged' if row['enabled'] else 'paused'), error,
                         int(completed), self._now(), next_at if row['enabled'] else None,
                         self._after(retry_after) if retry_after else None, repository_id))

    @staticmethod
    def _retry_after(value):
        raw = getattr(value, 'retry_after', 0) if not isinstance(value, dict) else value.get('retryAfter', value.get('retry_after', 0))
        try:
            seconds = float(raw or 0)
            return max(0, math.ceil(seconds)) if math.isfinite(seconds) else 0
        except (ValueError, TypeError):
            return 0

    def _deep(self, repository_id, owner, name, number, token):
        prepared = self.review.refresh(owner, name, number, repository_id=repository_id)
        source = prepared['snapshot']
        if (source.get('repositoryId') != repository_id or source.get('owner', '').lower() != owner.lower()
                or source.get('name', '').lower() != name.lower() or source.get('number') != number):
            raise BaselineError('INPUT_INVALID', 'PR 快照不属于当前基项目')
        state, now = prepared['remoteState'], self._now()
        snapshot_id = source['snapshotId']
        with self.storage.connection(write=True) as db:
            if not self._owns(db, repository_id, token):
                return
            old = db.execute('SELECT * FROM pr_cache WHERE repository_id=? AND number=?', (repository_id, number)).fetchone()
            watch = db.execute('SELECT * FROM pr_watch WHERE repository_id=?', (repository_id,)).fetchone()
            latest = prepared.get('pullRequest', {})
            draft = bool(prepared.get('draft', latest.get('draft', old['draft'])))
            updated_at = latest.get('updatedAt', old['updated_at'])
            db.execute('UPDATE pr_cache SET title=?,updated_at=?,remote_state=?,draft=?,snapshot_id=?,checked_at=? '
                'WHERE repository_id=? AND number=?', (latest.get('title', old['title']), updated_at, state,
                 int(draft), snapshot_id, now, repository_id, number))
            if old['snapshot_id'] and old['snapshot_id'] != snapshot_id and watch['initial_done']:
                self._event(db, repository_id, 'pr-updated', f'version:{repository_id}:{number}:{snapshot_id}',
                    'PR 有新版本', '作者或基准版本已变化；原审查和固定结果保持不变。',
                    number=number, snapshot_id=snapshot_id)
            if old['announced_state'] != state and watch['initial_done'] and state in ('closed', 'merged'):
                self._event(db, repository_id, 'pr-' + state, f'state:{repository_id}:{number}:{state}:{updated_at}',
                    'PR 已合并' if state == 'merged' else 'PR 已关闭', '停止新增自动分析，历史记录仍可阅读。',
                    number=number, snapshot_id=snapshot_id)
            db.execute('UPDATE pr_cache SET announced_state=? WHERE repository_id=? AND number=?', (state, repository_id, number))
            if watch['enabled'] and state == 'open' and not draft:
                identity = str(uuid.uuid5(uuid.NAMESPACE_URL, f'{repository_id}:{number}:{snapshot_id}:{watch["model_id"]}:{SCORING_CONTRACT}'))
                db.execute('INSERT OR IGNORE INTO pr_auto_intent(id,repository_id,number,snapshot_id,model_id,scoring_contract,created_at,updated_at) '
                    'VALUES (?,?,?,?,?,?,?,?)', (identity, repository_id, number, snapshot_id, watch['model_id'], SCORING_CONTRACT, now, now))
                # 只保留最新待处理目标。正在执行的旧版本仍可完成，手动任务不受影响。
                db.execute("UPDATE pr_auto_intent SET status='superseded',retry_at=NULL,updated_at=? WHERE repository_id=? AND number=? AND id!=? "
                           "AND status IN ('pending','backoff')", (now, repository_id, number, identity))
        self._supersede_queued(repository_id, number, snapshot_id, token)
        self._adopt_existing(repository_id, number, snapshot_id)

    def _supersede_queued(self, repository_id, number, snapshot_id, token):
        # 条件更新保证 worker 已领取时不被自动取消，也不把手动分析改成过时任务。
        with self.service._lock, self.storage.connection(write=True) as db:
            watch = db.execute('SELECT model_id,enabled FROM pr_watch WHERE repository_id=?', (repository_id,)).fetchone()
            latest = db.execute('SELECT snapshot_id FROM pr_cache WHERE repository_id=? AND number=?', (repository_id, number)).fetchone()
            if (not watch or not watch['enabled'] or not latest or latest[0] != snapshot_id
                    or not self._owns(db, repository_id, token)):
                return
            rows = db.execute('SELECT i.id,i.sync_id FROM pr_auto_intent i JOIN repository_sync s ON s.id=i.sync_id '
                "WHERE i.repository_id=? AND i.number=? AND (i.snapshot_id!=? OR i.model_id!=?) AND s.status='queued' "
                "AND s.source_kind='pr' AND s.origin='automatic'", (repository_id, number, snapshot_id, watch[0])).fetchall()
            for row in rows:
                changed = db.execute("UPDATE repository_sync SET status='cancelled',cancel_requested_at=?,completed_at=?,updated_at=?,"
                    "error_code='SYNC_CANCELLED',error_message='已有更新的 PR 自动分析目标' WHERE id=? AND status='queued'",
                    (self._now(), self._now(), self._now(), row['sync_id'])).rowcount
                if changed:
                    db.execute("UPDATE pr_auto_intent SET status='superseded',retry_at=NULL WHERE id=?", (row['id'],))

    def _adopt_existing(self, repository_id, number, snapshot_id):
        """手动与自动同来源同模型共用结果；主动重试由 PR 服务创建，不改个人模型选择。"""
        row = self._row(repository_id)
        if not row['enabled'] or not row['model_id']:
            return
        records = self.review.analyses(snapshot_id)['analyses']
        matching = [record['sync'] for record in records if self._model(record['sync']) == row['model_id']]
        if not matching:
            return
        preferred = next((job for job in matching if job['status'] in PROGRESS), None)
        preferred = preferred or next((job for job in matching if job['status'] == 'completed'), None) or matching[0]
        with self.storage.connection(write=True) as db:
            intent = db.execute('SELECT * FROM pr_auto_intent WHERE repository_id=? AND number=? AND snapshot_id=? AND model_id=? AND scoring_contract=?',
                (repository_id, number, snapshot_id, row['model_id'], SCORING_CONTRACT)).fetchone()
            if intent and intent['sync_id'] != preferred['syncId']:
                self._attach(db, intent['id'], preferred)

    @staticmethod
    def _model(job):
        return job.get('modelId') or job.get('resolvedModelId') or job.get('requestedModelId')

    def _attach(self, db, intent_id, job):
        now = self._now()
        db.execute('UPDATE pr_auto_intent SET sync_id=?,status=?,retry_at=NULL,error_code=NULL,updated_at=? WHERE id=?',
            (job['syncId'], 'queued' if job['status'] == 'queued' else 'running', now, intent_id))
        db.execute('INSERT OR IGNORE INTO pr_auto_attempt(intent_id,sync_id,created_at) VALUES (?,?,?)',
                   (intent_id, job['syncId'], now))

    def _announce(self, repository_id, token):
        with self.storage.connection(write=True) as db:
            if not self._owns(db, repository_id, token):
                return
            watch = db.execute('SELECT * FROM pr_watch WHERE repository_id=?', (repository_id,)).fetchone()
            rows = db.execute('SELECT * FROM pr_cache WHERE repository_id=? AND announced=0 ORDER BY number', (repository_id,)).fetchall()
            if not watch['initial_done']:
                if not watch['discovery_complete']:
                    return
                eligible = sum(row['remote_state'] == 'open' and not row['draft'] for row in rows)
                self._event(db, repository_id, 'pr-initial-summary', 'initial:' + repository_id,
                    'PR 初次检查完成', f'已发现 {len(rows)} 个 PR，其中 {eligible} 个开放非草稿 PR；按资源上限轮转检查和分析。',
                    payload=dict(discoveredCount=len(rows), eligibleCount=eligible, maxDeepChecks=DEEP_LIMIT))
                db.execute('UPDATE pr_watch SET initial_done=1 WHERE repository_id=?', (repository_id,))
            else:
                for row in rows:
                    self._event(db, repository_id, 'pr-discovered', f'discovered:{repository_id}:{row["number"]}',
                        '发现新 PR', row['title'], number=row['number'], snapshot_id=row['snapshot_id'])
            db.execute('UPDATE pr_cache SET announced=1 WHERE repository_id=?', (repository_id,))

    def _schedule(self, repository_id, token):
        with self.lock, self.service._lock:
            with self.storage.connection() as db:
                watch = db.execute('SELECT * FROM pr_watch WHERE repository_id=?', (repository_id,)).fetchone()
                if not watch or not watch['enabled'] or not self._owns(db, repository_id, token) or self.stop.is_set():
                    return
                queued = db.execute("SELECT COUNT(*) FROM repository_sync WHERE source_kind='pr' AND origin='automatic' AND status='queued'").fetchone()[0]
                if queued >= QUEUE_LIMIT:
                    return
                candidates = db.execute('SELECT i.* FROM pr_auto_intent i JOIN pr_cache c ON c.repository_id=i.repository_id AND c.number=i.number '
                    "WHERE i.repository_id=? AND c.remote_state='open' AND c.draft=0 AND c.snapshot_id=i.snapshot_id AND i.model_id=? "
                    "AND (i.status='pending' OR i.status='backoff' AND i.retry_at<=?) ORDER BY i.updated_at,i.number",
                    (repository_id, watch['model_id'], self._now())).fetchall()
            for row in candidates:
                with self.storage.connection() as db:
                    active = db.execute('SELECT 1 FROM pr_auto_intent i JOIN repository_sync s ON s.id=i.sync_id '
                        f'WHERE i.repository_id=? AND i.number=? AND s.status IN ({",".join("?" for _ in PROGRESS)})',
                        (repository_id, row['number'], *PROGRESS)).fetchone()
                    # 暂停可随时发生，入队前最后一次核对配置及领取身份。
                    current = db.execute('SELECT enabled,check_token,model_id FROM pr_watch WHERE repository_id=?', (repository_id,)).fetchone()
                if not current or not current['enabled'] or current['check_token'] != token or current['model_id'] != row['model_id']:
                    return
                if active:
                    continue
                try:
                    self.service._pr_model_schema(row['model_id'])
                    envelope = self.review.analyze(row['snapshot_id'], {'modelId': row['model_id']},
                                                   retry=row['status'] == 'backoff', automatic=True)
                    jobs = [record['sync'] for record in envelope['analyses'] if self._model(record['sync']) == row['model_id']]
                    if not jobs:
                        raise BaselineError('PR_SOURCE_UNAVAILABLE', '分析未返回固定模型的任务')
                    job = next((job for job in jobs if job['status'] in PROGRESS), jobs[0])
                    with self.storage.connection(write=True) as db:
                        self._attach(db, row['id'], job)
                        if row['status'] == 'backoff':
                            db.execute('UPDATE pr_auto_intent SET retry_count=retry_count+1 WHERE id=?', (row['id'],))
                        db.execute('UPDATE pr_watch SET last_scheduled_at=? WHERE repository_id=?', (self._now(), repository_id))
                except BaselineError as exc:
                    with self.storage.connection(write=True) as db:
                        self._failure(db, dict(row), exc.code, self._retry_after(exc), count_attempt=True)
                return  # 每项目每轮至多提交一个分析。

    def _observe(self):
        with self.storage.connection() as db:
            rows = db.execute('SELECT a.sync_id AS attempt_sync_id,i.* FROM pr_auto_attempt a JOIN pr_auto_intent i ON i.id=a.intent_id '
                              'WHERE a.observed=0 ORDER BY a.created_at,a.sync_id').fetchall()
        for row in rows:
            job = self.service.sync.get(row['attempt_sync_id'])
            if job and job['status'] not in TERMINAL:
                continue
            row = dict(row)
            status = job['status'] if job else 'interrupted'
            facts = None
            if status == 'completed':
                envelope = self.review.analyses(row['snapshot_id'])
                record = next((record for record in envelope['analyses'] if record['sync']['syncId'] == row['attempt_sync_id']), None)
                if record and record.get('contextValid') and self._model(record['sync']) == row['model_id']:
                    source = self.review.get(row['snapshot_id'])
                    scores = record.get('scores', [])
                    counts = distribution_of([item.get('risk') for item in scores])
                    scored = sum(item.get('risk') is not None for item in scores)
                    facts = dict(highScoreCount=counts['high'], scoredCount=scored, totalCommits=source.get('totalCommits'),
                        coverageComplete=bool(source.get('commitsComplete') and scored == source.get('totalCommits')),
                        filesComplete=bool(source.get('filesComplete')), distributionRule=DISTRIBUTION_RULE)
                    try:
                        model_identity = self.service.catalog.identity(row['model_id'])
                        if isinstance(model_identity.get('calibration'), dict):
                            facts['calibrated'] = True
                            facts['calibrationMethod'] = model_identity['calibration'].get('method')
                    except BaselineError:
                        model_identity = None
                else:
                    status = 'failed'
            with self.storage.connection(write=True) as db:
                fresh = db.execute('SELECT observed FROM pr_auto_attempt WHERE intent_id=? AND sync_id=?',
                                   (row['id'], row['attempt_sync_id'])).fetchone()
                if not fresh or fresh[0]:
                    continue
                db.execute('UPDATE pr_auto_attempt SET observed=1 WHERE intent_id=? AND sync_id=?', (row['id'], row['attempt_sync_id']))
                current_intent = db.execute('SELECT sync_id,status,retry_count FROM pr_auto_intent WHERE id=?', (row['id'],)).fetchone()
                if current_intent is None:
                    continue
                row.update(dict(current_intent))
                is_latest = row['sync_id'] == row['attempt_sync_id']
                if status == 'completed':
                    current = db.execute('SELECT c.snapshot_id,w.model_id FROM pr_cache c LEFT JOIN pr_watch w ON w.repository_id=c.repository_id '
                                         'WHERE c.repository_id=? AND c.number=?', (row['repository_id'], row['number'])).fetchone()
                    is_current = bool(current and current['snapshot_id'] == row['snapshot_id'] and current['model_id'] == row['model_id'])
                    facts['isCurrent'] = is_current
                    message = ('当前固定版本' if is_current else '历史固定版本') + '分析已就绪；'
                    message += f'有 {facts["highScoreCount"]} 个高分提交。' if facts['highScoreCount'] else '已评分提交中没有高分提交。'
                    if not facts['coverageComplete']:
                        message += '提交覆盖或评分不完整，不能视为低风险结论。'
                    self._event(db, row['repository_id'], 'pr-analysis-ready', 'ready:' + row['attempt_sync_id'],
                        'PR 分析已就绪' if is_current else 'PR 历史分析已就绪', message, number=row['number'],
                        snapshot_id=row['snapshot_id'], sync_id=row['attempt_sync_id'], model_id=row['model_id'], payload=facts)
                    if is_current and model_identity is not None:
                        self.publisher.enqueue(
                            db, repository_id=row['repository_id'], number=row['number'],
                            head_sha=(source or {}).get('headSha') or '',
                            snapshot_id=row['snapshot_id'], model_id=row['model_id'],
                            model_sha256=model_identity.get('sha256') or '',
                            model_name=model_identity.get('name'), method=model_identity.get('method'),
                            facts=facts)
                    if is_latest:
                        db.execute("UPDATE pr_auto_intent SET status='completed',retry_at=NULL,error_code=NULL,updated_at=? WHERE id=?", (self._now(), row['id']))
                elif is_latest and row['status'] != 'superseded':
                    error = (job or {}).get('error') or {}
                    code = error.get('code') or ('PR_ANALYSIS_CONTEXT_INVALID' if status == 'failed' else 'SYNC_' + status.upper())
                    if status == 'failed':
                        self._failure(db, row, code, self._retry_after(error))
                    else:
                        db.execute('UPDATE pr_auto_intent SET status=?,error_code=?,retry_at=NULL,updated_at=? WHERE id=?',
                                   (status, code, self._now(), row['id']))
                        self._failure_event(db, row, code)

    def _failure(self, db, row, code, retry_after=0, *, count_attempt=False):
        retries = row['retry_count']
        if count_attempt and row['status'] == 'backoff':
            retries += 1
        retry = self._after(max(RETRY_DELAYS[retries], retry_after)) if code in TRANSIENT and retries < len(RETRY_DELAYS) else None
        db.execute('UPDATE pr_auto_intent SET status=?,retry_count=?,retry_at=?,error_code=?,updated_at=? WHERE id=?',
                   ('backoff' if retry else 'failed', retries, retry, code, self._now(), row['id']))
        if retry:
            db.execute('UPDATE pr_watch SET next_check_at=CASE WHEN next_check_at IS NULL OR next_check_at>? THEN ? ELSE next_check_at END '
                       'WHERE repository_id=? AND enabled=1', (retry, retry, row['repository_id']))
        else:
            self._failure_event(db, row, code)

    def _failure_event(self, db, row, code):
        self._event(db, row['repository_id'], 'pr-analysis-failed', f'failed:{row["id"]}:{code}',
            'PR 分析需要处理', '固定模型和来源已保留；可查看错误并主动重试，不会自动更换模型。',
            number=row['number'], snapshot_id=row['snapshot_id'], sync_id=row['attempt_sync_id'] if 'attempt_sync_id' in row else row['sync_id'],
            model_id=row['model_id'], payload=dict(errorCode=code))

    def _event(self, db, repository_id, kind, key, title, message, *, number=None, snapshot_id=None,
               sync_id=None, model_id=None, payload=None):
        db.execute('INSERT OR IGNORE INTO project_event VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
            (str(uuid.uuid5(uuid.NAMESPACE_URL, key)), repository_id, kind, key, number, snapshot_id,
             sync_id, model_id, title, message, _dump(payload or {}), self._now()))

    def events(self, repository_id=None, limit=20, offset=0, *, can_view_sync=None):
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise BaselineError('INPUT_INVALID', '事件分页参数无效')
        if repository_id is not None:
            self._repository(repository_id)
        filters, params = (['e.repository_id=?'], [repository_id]) if repository_id else ([], [])
        with self.storage.connection() as db:
            source = 'FROM project_event e LEFT JOIN repository_sync s ON s.id=e.sync_id '
            if can_view_sync is not None:
                db.create_function('can_view_event', 2, can_view_sync)
                filters.append("can_view_event(COALESCE(s.source_kind,CASE WHEN e.kind LIKE 'pr-%' THEN 'pr' ELSE 'branch' END),"
                               'COALESCE(s.model_id,s.resolved_model_id,s.requested_model_id,e.model_id))')
            where = 'WHERE ' + ' AND '.join(filters) if filters else ''
            total = db.execute(f'SELECT COUNT(*) {source}{where}', params).fetchone()[0]
            rows = db.execute('SELECT e.*,r.url AS repository_url,r.head_commit AS current_head,c.snapshot_id AS current_snapshot,w.model_id AS current_model ' + source +
                'JOIN repository r ON r.id=e.repository_id LEFT JOIN pr_cache c ON c.repository_id=e.repository_id AND c.number=e.number '
                'LEFT JOIN pr_watch w ON w.repository_id=e.repository_id '
                f'{where} ORDER BY e.created_at DESC,e.id DESC LIMIT ? OFFSET ?', (*params, limit, offset)).fetchall()
        result = []
        current_heads = {}
        for row in rows:
            item = dict(eventId=row['id'], repositoryId=row['repository_id'], kind=row['kind'], createdAt=row['created_at'],
                        title=row['title'], message=row['message'], **json.loads(row['payload_json']))
            for column, key in (('number', 'number'), ('snapshot_id', 'snapshotId'), ('sync_id', 'syncId'), ('model_id', 'modelId')):
                if row[column] is not None:
                    item[key] = row[column]
            if row['snapshot_id']:
                item['isCurrent'] = (row['snapshot_id'] == row['current_snapshot']
                                     and (not row['model_id'] or row['model_id'] == row['current_model']))
            elif row['kind'] == 'branch-updated':
                current_head = row['current_head']
                if can_view_sync is not None:
                    repository_id = row['repository_id']
                    if repository_id not in current_heads:
                        repository = self.service.sync.repository_get(repository_id)
                        current_heads[repository_id] = self.service.project_projection(repository, can_view_sync)['headCommit'] if repository else None
                    current_head = current_heads[repository_id]
                    # 旧提醒没有保存用于比较的分析 ID，只能公开远端 HEAD。
                    if item.get('previousHead') is not None:
                        item.pop('previousHead')
                        item['message'] = f'检测到 {item["branch"]} 的 HEAD {item["head"][:12]}。'
                item['isCurrent'] = item.get('head') != current_head
            try:
                item['owner'], item['name'], _ = github_source(row['repository_url'])
            except BaselineError:
                pass
            result.append(item)
        return dict(events=result, total=total, limit=limit, offset=offset)
