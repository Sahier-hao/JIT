"""Public GitHub source snapshots. Personal review work never enters this store."""
import base64
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from email.utils import parsedate_to_datetime
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..catalog_storage import utc_now
from ..errors import BaselineError
from ..research.line_evidence import build_line_evidence
from ..research.pr_line_ranking import LineRankingError, LineRankingUnavailable, build_line_ranking
from . import candidate

NAME = re.compile(r'^[A-Za-z0-9_.-]{1,100}$')
SHA = re.compile(r'^[a-f0-9]{40,64}$')


@lru_cache(maxsize=1)
def _cli_github_token():
    executable = shutil.which('gh')
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, 'auth', 'token', '--hostname', 'github.com'],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    token = result.stdout.strip() if result.returncode == 0 else ''
    return token or None


def github_token():
    """Read a server-side token without sending credentials to the browser."""
    for name in ('JIT_GITHUB_TOKEN', 'GITHUB_TOKEN', 'GH_TOKEN'):
        value = os.environ.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return _cli_github_token()


def github_source(url):
    if not isinstance(url, str):
        raise BaselineError('INPUT_INVALID', '请输入公开 GitHub 仓库或 PR 地址')
    parsed = urlparse(url.strip().rstrip('/'))
    parts = parsed.path.strip('/').split('/')
    if (parsed.scheme != 'https' or parsed.netloc.lower() != 'github.com' or parsed.query or parsed.fragment
            or len(parts) not in (2, 4) or any(not NAME.fullmatch(part) or part in ('.', '..') for part in parts[:2])
            or len(parts) == 4 and (parts[2] != 'pull' or not parts[3].isdigit() or int(parts[3]) < 1)):
        raise BaselineError('INPUT_INVALID', '只支持公开 GitHub 仓库和具体 PR 地址')
    return parts[0], parts[1].removesuffix('.git'), int(parts[3]) if len(parts) == 4 else None


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).netloc != 'api.github.com' or urlparse(newurl).scheme != 'https':
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '来源重定向不受支持')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github_request(path):
    request = Request('https://api.github.com' + path, headers={
        'Accept': 'application/vnd.github+json', 'User-Agent': 'JIT-Personal-Review',
        'X-GitHub-Api-Version': '2022-11-28'})
    token = github_token()
    if token:
        request.add_header('Authorization', 'Bearer ' + token)
    # 代理或跨境链路偶发 TLS/连接中断；只对连接级失败做有限重试，HTTP 错误不重试。
    for attempt in range(3):
        try:
            with build_opener(GitHubRedirect()).open(request, timeout=15) as response:
                data = response.read(8 * 1024 * 1024 + 1)
                if len(data) > 8 * 1024 * 1024:
                    raise BaselineError('PR_SOURCE_TOO_LARGE', '远端响应超过读取上限')
                return json.loads(data)
        except HTTPError as exc:
            code = 'PR_RATE_LIMITED' if exc.code in (403, 429) else 'PR_SOURCE_UNAVAILABLE'
            error = BaselineError(code, 'GitHub 读取失败，请稍后重试')
            error.retry_after = 300
            if code == 'PR_RATE_LIMITED':
                retry = exc.headers.get('Retry-After')
                reset = exc.headers.get('X-RateLimit-Reset')
                try:
                    seconds = float(retry) if retry and retry.isdigit() else (parsedate_to_datetime(retry).timestamp() - time.time() if retry else 0)
                    error.retry_after = max(1, int(seconds), int(reset or 0) - int(time.time()))
                except (TypeError, ValueError, OverflowError):
                    pass
            raise error from exc
        except (URLError, socket.timeout, TimeoutError, http.client.HTTPException,
                ConnectionError, OSError) as exc:
            if attempt == 2:
                raise BaselineError('PR_SOURCE_UNAVAILABLE', 'GitHub 读取失败，请重试') from exc
            time.sleep(0.5 * (attempt + 1))
        except ValueError as exc:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', 'GitHub 读取失败，请重试') from exc
    raise BaselineError('PR_SOURCE_UNAVAILABLE', 'GitHub 读取失败，请重试')


def summary(pr, owner, name):
    return dict(number=pr['number'], title=pr['title'], author=pr['user']['login'],
                url=f'https://github.com/{owner}/{name}/pull/{pr["number"]}',
                updatedAt=pr['updated_at'], draft=bool(pr.get('draft')),
                remoteState='merged' if pr.get('merged') or pr.get('merged_at') else pr['state'])


class PullRequestReview:
    def __init__(self, sync_service, *, request=None, allow_private=None):
        self.sync = sync_service
        self.storage = sync_service.sync.storage
        self.request = request or github_request
        # 服务端令牌可用于公开请求的额度，仓库权限仍由用户工作区决定。
        self.allow_private = allow_private is True
        self.lock = threading.Lock()

    def _repository(self, owner, name, repository_id=None):
        if repository_id is not None:
            repository = self.sync.sync.repository_get(repository_id)
            if repository is None:
                raise BaselineError('REPOSITORY_UNKNOWN', '项目不存在')
            actual_owner, actual_name, number = github_source(repository['url'])
            if number or (actual_owner.lower(), actual_name.lower()) != (owner.lower(), name.lower()):
                raise BaselineError('CONTEXT_MISMATCH', 'PR 不属于当前项目')
            return repository
        return self.sync.create_repository({'repositoryUrl': f'https://github.com/{owner.lower()}/{name.lower()}'})[0]

    def _cached_latest(self, repository_id, owner, name, number):
        """Return the last saved snapshot before a remote refresh removes access."""
        query = ('SELECT l.snapshot_id,l.remote_state,l.checked_at,p.payload_json '
                 'FROM pr_latest l JOIN pr_snapshot p ON p.id=l.snapshot_id '
                 'WHERE lower(l.owner)=? AND lower(l.name)=? AND l.number=?')
        params = [owner.lower(), name.lower(), number]
        if repository_id is not None:
            query += ' AND l.repository_id=?'
            params.append(repository_id)
        query += ' ORDER BY l.checked_at DESC LIMIT 1'
        with self.storage.connection() as db:
            row = db.execute(query, params).fetchone()
        if row is None:
            return None
        snapshot = json.loads(row['payload_json'])
        remote_state = row['remote_state'] or snapshot.get('remoteState') or 'open'
        public = {key: snapshot.get(key) for key in
                  ('number', 'title', 'author', 'url', 'updatedAt', 'draft', 'remoteState')}
        public['remoteState'] = remote_state
        return {
            'snapshot': snapshot,
            'remoteState': remote_state,
            'checkedAt': row['checked_at'] or snapshot.get('capturedAt'),
            'draft': bool(snapshot.get('draft')),
            'pullRequest': public,
        }

    def latest_snapshots(self, limit=50):
        """Read-only local list of already saved public PR snapshots."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise BaselineError('INPUT_INVALID', 'PR 快照分页参数无效')
        with self.storage.connection() as db:
            rows = db.execute(
                'SELECT l.snapshot_id,l.owner,l.name,l.number,l.remote_state,'
                'l.checked_at,p.head_sha,p.payload_json '
                'FROM pr_latest l JOIN pr_snapshot p ON p.id=l.snapshot_id '
                'ORDER BY l.checked_at DESC,l.number DESC LIMIT ?',
                (limit,),
            ).fetchall()
        result = []
        for row in rows:
            try:
                snapshot = json.loads(row['payload_json'])
            except (TypeError, ValueError):
                continue
            result.append({
                'snapshotId': row['snapshot_id'],
                'owner': row['owner'],
                'name': row['name'],
                'number': row['number'],
                'title': snapshot.get('title') or f"PR #{row['number']}",
                'headSha': row['head_sha'],
                'updatedAt': snapshot.get('updatedAt') or row['checked_at'],
                'remoteState': row['remote_state'] or snapshot.get('remoteState') or 'open',
            })
        return {'pullRequests': result}

    def _list(self, owner, name, state, page, repository):
        if state not in ('open', 'closed', 'all') or type(page) is not int or not 1 <= page <= 100:
            raise BaselineError('INPUT_INVALID', 'PR 列表参数无效')
        metadata = self.request(f'/repos/{owner}/{name}')
        if metadata.get('private') and not self.allow_private:
            raise BaselineError('PR_PRIVATE_REPOSITORY', '当前站点只支持公开 GitHub 仓库的 PR')
        items = self.request(f'/repos/{owner}/{name}/pulls?state={state}&sort=updated&direction=desc&per_page=30&page={page}')
        if not isinstance(items, list):
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '无法读取 PR 列表')
        if repository is None:
            repository = self._repository(owner, name)
        return dict(owner=owner, name=name, supported=True, repositoryId=repository['repositoryId'], repositoryUrl=repository['url'],
                    pullRequests=[summary(item, owner, name) for item in items], page=page,
                    hasMore=len(items) == 30, checkedAt=utc_now(), state=state)

    def list_for_repository(self, repository_id, state='open', page=1):
        repository = self.sync.sync.repository_get(repository_id)
        if repository is None:
            raise BaselineError('REPOSITORY_UNKNOWN', '项目不存在')
        owner, name, number = github_source(repository['url'])
        if number:
            raise BaselineError('INPUT_INVALID', '项目来源不是仓库地址')
        return self._list(owner.lower(), name.lower(), state, page, repository)

    def count_open(self, repository_id):
        """用搜索接口读取开放 PR 真实总数，不读取快照或改写列表缓存。"""
        repository = self.sync.sync.repository_get(repository_id)
        if repository is None:
            raise BaselineError('REPOSITORY_UNKNOWN', '项目不存在')
        owner, name, number = github_source(repository['url'])
        if number:
            raise BaselineError('INPUT_INVALID', '项目来源不是仓库地址')
        if not self.allow_private and self.request(f'/repos/{owner.lower()}/{name.lower()}').get('private'):
            raise BaselineError('PR_PRIVATE_REPOSITORY', '当前站点只支持公开 GitHub 仓库的 PR')
        query = quote(f'repo:{owner.lower()}/{name.lower()} type:pr state:open')
        result = self.request(f'/search/issues?q={query}&per_page=1')
        total = result.get('total_count') if isinstance(result, dict) else None
        if type(total) is not int or total < 0:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '无法读取开放 PR 总数')
        return {'count': total}

    def intake(self, payload):
        if not isinstance(payload, dict) or set(payload) - {'url', 'state', 'page'}:
            raise BaselineError('INPUT_INVALID', '请求无效')
        owner, name, number = github_source(payload.get('url'))
        owner, name = owner.lower(), name.lower()
        if number:
            return self.refresh(owner, name, number)
        return self._list(owner, name, payload.get('state', 'open'), payload.get('page', 1), None)

    def refresh(self, owner, name, number, repository_id=None):
        github_source(f'https://github.com/{owner}/{name}/pull/{number}')
        owner, name = owner.lower(), name.lower()
        if repository_id is not None:
            self._repository(owner, name, repository_id)
        with self.lock:
            prefix = f'/repos/{owner}/{name}/pulls/{number}'
            try:
                pr = self.request(prefix)
            except BaselineError as exc:
                if exc.code in ('PR_RATE_LIMITED', 'PR_SOURCE_UNAVAILABLE'):
                    cached = self._cached_latest(repository_id, owner, name, number)
                    if cached is not None:
                        return cached
                raise
            public_pr = summary(pr, owner, name)
            private = bool(pr['base']['repo'].get('private')
                           or (pr['head'].get('repo') or {}).get('private'))
            if private and not self.allow_private:
                raise BaselineError('PR_PRIVATE_REPOSITORY', '当前站点只支持公开 GitHub 仓库的 PR')
            if pr['base']['repo']['full_name'].lower() != f'{owner}/{name}':
                raise BaselineError('PR_SOURCE_UNAVAILABLE', '只支持属于该项目的 PR')
            base, head = pr['base']['sha'], pr['head']['sha']
            if not SHA.fullmatch(base) or not SHA.fullmatch(head):
                raise BaselineError('PR_SOURCE_UNAVAILABLE', '远端版本无效')
            repository = self._repository(owner, name, repository_id)
            identity = str(uuid.uuid5(uuid.NAMESPACE_URL, f'{repository["repositoryId"]}/{owner}/{name}/{number}/{base}/{head}'))
            with self.storage.connection(write=True) as db:
                cached = db.execute('SELECT id FROM pr_snapshot WHERE repository_id=? AND lower(owner)=? '
                                    'AND lower(name)=? AND number=? AND base_sha=? AND head_sha=? LIMIT 1',
                                    (repository['repositoryId'], owner, name, number, base, head)).fetchone()
                if cached:
                    identity = cached[0]
                    checked, remote_state = utc_now(), summary(pr, owner, name)['remoteState']
                    db.execute('INSERT INTO pr_latest VALUES (?,?,?,?,?,?,?) ON CONFLICT(repository_id,owner,name,number) DO UPDATE SET '
                               'snapshot_id=excluded.snapshot_id,remote_state=excluded.remote_state,checked_at=excluded.checked_at',
                               (repository['repositoryId'], owner, name, number, identity, remote_state, checked))
            if cached:
                return dict(snapshot=self.get(identity), remoteState=remote_state, checkedAt=checked,
                            draft=public_pr['draft'], pullRequest=public_pr)
            with self.storage.connection() as db:
                old = db.execute('SELECT snapshot_id FROM pr_latest WHERE repository_id=? AND lower(owner)=? AND lower(name)=? AND number=?',
                                 (repository['repositoryId'], owner, name, number)).fetchone()
            previous = self.get(old[0]) if old else None
            relation = 'first' if not previous else 'unknown'
            if previous and previous['headSha'] == head:
                relation = 'identical'
            elif previous:
                try:
                    comparison = self.request(f'/repos/{owner}/{name}/compare/{previous["headSha"]}...{head}')
                    if comparison.get('status') in ('ahead', 'behind', 'diverged', 'identical'):
                        relation = comparison['status']
                except BaselineError:
                    relation = 'unknown'
            files, started = [], time.monotonic()
            for page in range(1, 31):
                if time.monotonic() - started > 90:
                    raise BaselineError('PR_SOURCE_TOO_LARGE', '文件列表未完整读取，请重试')
                batch = self.request(f'{prefix}/files?per_page=100&page={page}')
                files.extend(batch)
                if len(batch) < 100:
                    break
            commits = self.request(f'{prefix}/commits?per_page=100&page=1')
            current = self.request(prefix)
            if current['base']['sha'] != base or current['head']['sha'] != head:
                raise BaselineError('PR_VERSION_CHANGED', '读取时 PR 版本发生变化，请重新检查')
            checked = utc_now()
            prepared = []
            for item in files:
                patch = item.get('patch')
                patch = patch if isinstance(patch, str) and len(patch) <= 200000 else None
                complete = (patch is not None and sum(line.startswith('+') for line in patch.splitlines()) == item['additions']
                            and sum(line.startswith('-') for line in patch.splitlines()) == item['deletions'])
                prepared.append(dict(path=item['filename'], previousPath=item.get('previous_filename'), blobSha=item['sha'],
                                     status=item['status'], additions=item['additions'], deletions=item['deletions'],
                                     patch=patch, patchComplete=complete))
            checked = utc_now()
            snapshot = dict(**summary(pr, owner, name), snapshotId=identity, repositoryId=repository['repositoryId'], owner=owner, name=name,
                            previousSnapshotId=previous['snapshotId'] if previous else None, historyRelation=relation,
                            body=pr.get('body') or '', baseSha=base, headSha=head, baseBranch=pr['base']['ref'], headBranch=pr['head']['ref'],
                            baseRepository=pr['base']['repo']['full_name'],
                            headRepository=(pr['head'].get('repo') or {}).get('full_name'),
                            capturedAt=checked, files=prepared, totalFiles=pr['changed_files'],
                            filesComplete=len(prepared) == pr['changed_files'],
                            commits=[{'sha': item['sha'], 'message': item['commit']['message'], 'time': item['commit'].get('author', {}).get('date')} for item in commits],
                            totalCommits=pr['commits'], commitsComplete=len(commits) == pr['commits'])
            public_pr = summary(current, owner, name)
            remote_state = public_pr['remoteState']
            with self.storage.connection(write=True) as db:
                db.execute('INSERT OR IGNORE INTO pr_snapshot VALUES (?,?,?,?,?,?,?,?,?)',
                           (identity, repository['repositoryId'], owner, name, number, base, head, json.dumps(snapshot), checked))
                db.execute('INSERT INTO pr_latest VALUES (?,?,?,?,?,?,?) ON CONFLICT(repository_id,owner,name,number) DO UPDATE SET '
                           'snapshot_id=excluded.snapshot_id,remote_state=excluded.remote_state,checked_at=excluded.checked_at',
                           (repository['repositoryId'], owner, name, number, identity, remote_state, checked))
            return dict(snapshot=self.get(identity), remoteState=remote_state, checkedAt=checked,
                            draft=public_pr['draft'], pullRequest=public_pr)

    def get(self, snapshot_id):
        with self.storage.connection() as db:
            row = db.execute('SELECT payload_json FROM pr_snapshot WHERE id=?', (snapshot_id,)).fetchone()
        if row is None:
            raise BaselineError('NOT_FOUND', 'PR 版本不存在')
        return json.loads(row[0])

    def analyze(self, snapshot_id, payload, *, retry=False, automatic=False, authorize=None, can_view=None):
        source = self.get(snapshot_id)
        if (not isinstance(payload, dict) or set(payload) - {'modelId', 'retry'}
                or 'retry' in payload and type(payload['retry']) is not bool):
            raise BaselineError('INPUT_INVALID', '分析参数无效')
        retry = retry or payload.get('retry', False)
        model_id = payload.get('modelId')
        if retry and not model_id:
            model_id = self.retry_model(snapshot_id)
            if not model_id:
                raise BaselineError('TASK_NOT_RETRYABLE', '当前 PR 版本没有可重试的模型分析，请先选择模型分析')
        model_id = model_id or self.sync.catalog.default_model_id()
        if not model_id:
            raise BaselineError('DEFAULT_MODEL_REQUIRED', '请管理员先设置默认模型或明确选择模型')
        if authorize is not None:
            authorize(model_id)
        dates = [item['time'][:10] for item in source['commits'] if item.get('time')]
        data = dict(repositoryUrl='https://github.com/' + (source['headRepository'] or source['baseRepository']), branch=source['headSha'],
                    strategy='generic-model', commitLimit=5000)
        if dates:
            data.update(since=min(dates), until=max(dates))
        data['modelId'] = model_id
        self.sync.create(data, _pr_source=source, _retry=retry, _automatic=automatic)
        return self.analyses(snapshot_id, can_view=can_view)

    def retry_model(self, snapshot_id):
        with self.storage.connection() as db:
            row = db.execute('SELECT COALESCE(s.resolved_model_id,s.requested_model_id,s.model_id) AS model_id '
                             'FROM pr_analysis a JOIN repository_sync s ON s.id=a.sync_id '
                             'WHERE a.snapshot_id=? AND s.status IN (?,?,?) '
                             'ORDER BY a.created_at DESC,s.rowid DESC LIMIT 1',
                             (snapshot_id, 'failed', 'cancelled', 'interrupted')).fetchone()
        return row['model_id'] if row else None

    def analyses(self, snapshot_id, *, can_view=None):
        source = self.get(snapshot_id)
        with self.storage.connection() as db:
            visibility = ''
            if can_view is not None:
                db.create_function('can_view_pr', 1, lambda model: not model or can_view(model))
                visibility = 'AND can_view_pr(COALESCE(s.model_id,s.resolved_model_id,s.requested_model_id)) '
            associations = db.execute('SELECT a.sync_id,l.sync_id IS NOT NULL AS legacy, '
                'e.sync_id IS NOT NULL AS has_model_evidence FROM pr_analysis a '
                'JOIN repository_sync s ON s.id=a.sync_id '
                'LEFT JOIN pr_legacy_analysis_binding l ON l.snapshot_id=a.snapshot_id AND l.sync_id=a.sync_id '
                'LEFT JOIN pr_model_evidence e ON e.sync_id=a.sync_id '
                f'WHERE a.snapshot_id=? {visibility}ORDER BY a.created_at DESC,s.rowid DESC LIMIT 20', (snapshot_id,)).fetchall()
        records = []
        for association in associations:
            identity, legacy = association['sync_id'], bool(association['legacy'])
            job = self.sync.get(identity)
            valid = (job['status'] == 'completed' and job.get('headCommit') == source['headSha']
                     and job.get('sourceKind') == 'pr' and job.get('sourceSnapshotId') == snapshot_id
                     and job.get('modelId') == job.get('resolvedModelId'))
            limitations = []
            if legacy:
                # 只兼容迁移冻结的旧关联，不凭新任务缺字段推断历史身份。
                actual_model = job.get('modelId')
                valid = (job['status'] == 'completed' and job.get('headCommit') == source['headSha']
                         and isinstance(actual_model, str) and bool(actual_model.strip())
                         and (job.get('resolvedModelId') is None or actual_model == job['resolvedModelId']))
                limitations = [
                    '旧记录仅证明既有快照关联与固定 HEAD 的提交评分，不证明新任务的独占基项目和快照绑定。',
                    '旧关联不证明新任务契约要求的提交前模型绑定；仅沿用历史任务保存的实际模型身份。',
                ]
            scores, file_risks = [], {}
            if valid:
                with self.storage.connection() as db:
                    rows = db.execute(
                        'SELECT commit_id, risk, NULL AS score_reason, \'scored\' AS score_status, '
                        'added_lines, deleted_lines, files AS file_count, file_paths_json '
                        'FROM repository_commit WHERE sync_id=? UNION ALL '
                        'SELECT commit_id, NULL AS risk, score_reason, \'unscored\' AS score_status, '
                        'added_lines, deleted_lines, files AS file_count, file_paths_json '
                        'FROM repository_commit_unscored WHERE sync_id=?',
                        (identity, identity)).fetchall()
                by_commit = {row['commit_id']: row for row in rows}
                snapshot_paths = {}
                for file in source.get('files', []):
                    snapshot_paths[file['path']] = file['path']
                    if file.get('previousPath'):
                        snapshot_paths[file['previousPath']] = file['path']
                for item in source['commits']:
                    row = by_commit.get(item['sha'])
                    if row is None:
                        continue
                    risk = row['risk']
                    files = []
                    for raw_path in (json.loads(row['file_paths_json']) if row['file_paths_json'] else []):
                        path = snapshot_paths.get(raw_path)
                        if path is not None and path not in files:
                            files.append(path)
                    evidence = (
                        self.storage.commit_label_evidence(job['datasetVersion'], item['sha'])
                        if job.get('datasetVersion') else []
                    )
                    score = dict(commitId=item['sha'], risk=risk, files=files,
                                 addedLines=row['added_lines'], deletedLines=row['deleted_lines'],
                                 fileCount=row['file_count'])
                    if risk is None:
                        score['scoreStatus'] = 'unscored'
                        score['scoreReason'] = row['score_reason']
                    if evidence:
                        score['labelEvidence'] = evidence
                    scores.append(score)
                    if risk is None:
                        continue
                    for path in files:
                        known = file_risks.get(path)
                        if known is None or risk > known:
                            file_risks[path] = risk
            records.append(dict(sync=job, contextValid=valid, scores=scores,
                                fileRisks=[dict(path=path, risk=risk) for path, risk in
                                           sorted(file_risks.items(), key=lambda pair: (-pair[1], pair[0]))],
                                bindingKind='legacy-head-v1' if legacy else 'snapshot-model-v1', bindingLimitations=limitations,
                                hasModelEvidence=bool(valid and association['has_model_evidence']),
                                coverageComplete=bool(valid and source['commitsComplete'] and len(scores) == source['totalCommits']),
                                scoredCommits=sum(1 for score in scores if score['risk'] is not None),
                                unscoredCommits=sum(1 for score in scores if score['risk'] is None),
                                totalCommits=source['totalCommits']))
        return dict(snapshotId=snapshot_id, analyses=records)

    def candidates(self, snapshot_id, paths=None, side='head'):
        """按固定快照的完整文件内容生成静态候选；只返回候选，不生成模型分数。"""
        if side not in ('base', 'head'):
            raise BaselineError('INPUT_INVALID', '版本侧无效')
        source = self.get(snapshot_id)
        files = source['files']
        wanted = set(paths) if paths is not None else None
        selected = [item for item in files if wanted is None or item['path'] in wanted]
        selected = selected[:20]
        groups = {}
        for file in selected:
            analyzer = candidate.analyzer_for(file['path'])
            version = (analyzer['analyzerVersion'] if analyzer
                       else candidate.COVERAGE_ANALYZER_VERSION)
            group = groups.setdefault(version, {
                'analyzer': analyzer, 'analyzed': [], 'skipped': [], 'items': [],
            })
            if analyzer is None:
                group['skipped'].append({'path': file['path'], 'reason': 'unsupported-language'})
                continue
            try:
                context = self.context(snapshot_id, file['path'], side)
            except BaselineError as exc:
                group['skipped'].append({'path': file['path'], 'reason': exc.code})
                continue
            if context.get('absent'):
                group['skipped'].append({'path': file['path'], 'reason': 'absent'})
                continue
            if context.get('complete') is False:
                group['skipped'].append({'path': file['path'], 'reason': 'incomplete-content'})
                continue
            items, error = analyzer['analyze'](file['path'], side, context['content'])
            if error:
                group['skipped'].append({'path': file['path'], 'reason': error})
                continue
            group['analyzed'].append(file['path'])
            unique_rules = {(item['line'], item['ruleId'], item['ruleVersion']): item for item in items}
            group['items'].extend(
                dict(item, suggestion=candidate.suggestion(item))
                for item in unique_rules.values()
            )
        touched = []
        with self.storage.connection(write=True) as db:
            for version, group in groups.items():
                analyzer = group['analyzer']
                rule_version = analyzer['ruleVersion'] if analyzer else None
                language = analyzer['language'] if analyzer else None
                entries = [
                    self._candidate_file_entry(
                        path, side, None, version, rule_version, language, 'current')
                    for path in group['analyzed']
                ]
                entries.extend(
                    self._candidate_file_entry(
                        item['path'], side, item['reason'], version, rule_version,
                        language, 'current')
                    for item in group['skipped']
                )
                previous = db.execute(
                    'SELECT coverage_json FROM pr_candidate_run WHERE snapshot_id=? AND analyzer_version=?',
                    (snapshot_id, version)).fetchone()
                saved_files = (
                    self._candidate_file_coverage(json.loads(previous[0]), version)
                    if previous else {}
                )
                saved_files.update({(entry['path'], entry['side']): entry for entry in entries})
                coverage = {'files': list(saved_files.values())}
                db.execute('INSERT INTO pr_candidate_run VALUES (?,?,?,?,?) '
                           'ON CONFLICT(snapshot_id,analyzer_version) DO UPDATE SET '
                           'status=excluded.status,coverage_json=excluded.coverage_json,created_at=excluded.created_at',
                           (snapshot_id, version, 'complete',
                            json.dumps(coverage, ensure_ascii=False), utc_now()))
                for path in group['analyzed']:
                    db.execute('DELETE FROM pr_candidate WHERE snapshot_id=? AND analyzer_version=? '
                               'AND side=? AND path=?', (snapshot_id, version, side, path))
                for item in group['items']:
                    db.execute('INSERT OR IGNORE INTO pr_candidate VALUES (?,?,?,?,?,?,?,?,?)',
                               (snapshot_id, version, item['side'], item['path'],
                                item['line'], item['ruleId'], item['ruleVersion'], item['message'],
                                item['evidence']))
                touched.extend(entries)
        rule_sets = self._candidate_rule_sets(touched)
        return {'snapshotId': snapshot_id,
                'coverage': {'files': touched, 'side': side},
                'candidates': [item for group in groups.values() for item in group['items']],
                'ruleSets': rule_sets}

    @staticmethod
    def _candidate_file_entry(path, side, reason, analyzer_version, rule_version,
                              language, status):
        return dict(path=path, side=side, reason=reason,
                    analyzerVersion=analyzer_version, ruleVersion=rule_version,
                    status=status, language=language)

    @staticmethod
    def _candidate_rule_sets(files):
        seen, result = set(), []
        for entry in files:
            version = entry.get('analyzerVersion')
            if version == candidate.COVERAGE_ANALYZER_VERSION:
                continue
            key = (version, entry.get('ruleVersion'), entry.get('language'))
            if key in seen:
                continue
            seen.add(key)
            result.append({
                'analyzerVersion': version,
                'ruleVersion': entry.get('ruleVersion'),
                'status': entry.get('status') or 'current',
                'language': entry.get('language'),
            })
        return result

    @staticmethod
    def _candidate_file_coverage(coverage, analyzer_version):
        files = coverage.get('files')
        language = (
            'python' if analyzer_version.startswith('python-ast-')
            else 'java' if analyzer_version.startswith('java-rules-')
            else None
        )
        if files is None:
            side = coverage.get('side') or 'head'
            rule_version = coverage.get('ruleVersion') or candidate.rule_version_for(analyzer_version)
            status = 'legacy' if analyzer_version in candidate.LEGACY_RULE_VERSIONS else 'current'
            files = [
                dict(path=path, side=side, reason=None, analyzerVersion=analyzer_version,
                     ruleVersion=rule_version, status=status, language=language)
                for path in coverage.get('analyzed') or []
            ]
            files.extend(
                dict(path=item.get('path'), side=side, reason=item.get('reason'),
                     analyzerVersion=analyzer_version, ruleVersion=rule_version,
                     status=status, language=language)
                for item in coverage.get('skipped') or []
            )
        result = {}
        for item in files:
            entry = dict(item)
            entry.setdefault('analyzerVersion', analyzer_version)
            if analyzer_version == candidate.COVERAGE_ANALYZER_VERSION:
                entry['ruleVersion'] = None
            else:
                entry.setdefault('ruleVersion', candidate.rule_version_for(analyzer_version))
            entry['language'] = language
            entry.setdefault(
                'status',
                'legacy' if analyzer_version in candidate.LEGACY_RULE_VERSIONS else 'current',
            )
            result[(entry['path'], entry.get('side') or 'head')] = entry
        return result

    def stored_candidates(self, snapshot_id):
        self.get(snapshot_id)
        versions = [
            *candidate.CURRENT_ANALYZER_VERSIONS,
            *candidate.LEGACY_RULE_VERSIONS,
            candidate.COVERAGE_ANALYZER_VERSION,
        ]
        with self.storage.connection() as db:
            placeholders = ','.join('?' for _ in versions)
            runs = db.execute(
                f'SELECT analyzer_version,coverage_json FROM pr_candidate_run '
                f'WHERE snapshot_id=? AND analyzer_version IN ({placeholders})',
                (snapshot_id, *versions),
            ).fetchall()
            rows = db.execute(
                'SELECT * FROM pr_candidate WHERE snapshot_id=? '
                'ORDER BY path, line, rule_id',
                (snapshot_id,),
            ).fetchall()
        if not runs:
            return {'snapshotId': snapshot_id, 'coverage': None,
                    'candidates': [], 'ruleSets': []}
        entries = {}
        for run in runs:
            version = run['analyzer_version']
            for entry in self._candidate_file_coverage(
                    json.loads(run['coverage_json']), version).values():
                # 旧 Python 检查曾把 Java 文件记为不支持，不能当成 Java 已检查。
                analyzer = candidate.analyzer_for(entry['path'])
                if analyzer and entry['language'] != analyzer['language']:
                    continue
                if not analyzer:
                    entry.update(analyzerVersion=candidate.COVERAGE_ANALYZER_VERSION,
                                 language=None, ruleVersion=None)
                entries.setdefault((entry['path'], entry.get('side') or 'head'), []).append(
                    (version, entry))
        chosen = {}
        for key, options in entries.items():
            analyzer = candidate.analyzer_for(key[0])
            preferred = (
                analyzer['analyzerVersion'] if analyzer
                else candidate.COVERAGE_ANALYZER_VERSION
            )
            pick = next((option for option in options if option[0] == preferred), None)
            if pick is None:
                pick = next((option for option in options if option[1].get('status') == 'current'), None)
            if pick is None:
                pick = next(
                    (option for option in options
                     if option[0] in candidate.CURRENT_ANALYZER_VERSIONS),
                    None,
                )
            chosen[key] = pick or options[0]
        files = [entry for _, entry in chosen.values()]
        files.sort(key=lambda item: (item.get('path') or '', item.get('side') or 'head'))
        candidates = []
        for row in rows:
            key = (row['path'], row['side'])
            picked = chosen.get(key)
            if picked is None or picked[0] != row['analyzer_version']:
                continue
            if picked[1].get('reason') is not None:
                continue
            candidates.append(dict({
                'side': row['side'], 'path': row['path'], 'line': row['line'],
                'ruleId': row['rule_id'], 'ruleVersion': row['rule_version'],
                'message': row['message'], 'evidence': row['evidence'],
            }, suggestion=candidate.suggestion({
                'side': row['side'], 'path': row['path'], 'line': row['line'],
                'ruleId': row['rule_id'], 'ruleVersion': row['rule_version'],
            })))
        return {'snapshotId': snapshot_id,
                'coverage': {'files': files},
                'ruleSets': self._candidate_rule_sets(files),
                'candidates': candidates}

    def evidence_model_id(self, snapshot_id, sync_id):
        with self.storage.connection() as db:
            row = db.execute('SELECT s.model_id FROM pr_analysis a JOIN repository_sync s ON s.id=a.sync_id '
                             'JOIN pr_model_evidence e ON e.sync_id=a.sync_id '
                             'WHERE a.snapshot_id=? AND a.sync_id=? AND s.status=?',
                             (snapshot_id, sync_id, 'completed')).fetchone()
        if row is None:
            raise BaselineError('NOT_FOUND', '当前 PR 版本没有这条模型分析记录')
        return row['model_id']

    def line_ranking(self, snapshot_id, sync_id, *, authorize=None):
        """从已保存的行级模型证据生成 PR 范围三档，不加载模型、不读工作树。"""
        source = self.get(snapshot_id)
        with self.storage.connection() as db:
            row = db.execute('SELECT s.status, s.model_id, s.resolved_model_id, s.requested_model_id, s.source_kind, '
                             's.source_snapshot_id, s.head_commit, s.feature_source_json, '
                             'e.payload_json, m.payload_json AS model_payload_json FROM pr_analysis a '
                             'JOIN repository_sync s ON s.id=a.sync_id '
                             'LEFT JOIN pr_model_evidence e ON e.sync_id=a.sync_id '
                             'LEFT JOIN model_version m ON m.id=s.model_id '
                             'WHERE a.snapshot_id=? AND a.sync_id=?',
                             (snapshot_id, sync_id)).fetchone()
        if row is None:
            raise BaselineError('NOT_FOUND', '当前 PR 版本没有这条分析记录')
        if authorize is not None:
            authorize(row['model_id'] or row['resolved_model_id'] or row['requested_model_id'])
        if row['status'] != 'completed':
            raise BaselineError('LINE_RANKING_UNAVAILABLE', '这次分析尚未成功完成，不能生成行级排序')
        if not row['payload_json']:
            raise BaselineError('LINE_RANKING_UNAVAILABLE', '这次分析没有可排序的行级模型结果')
        if (row['source_kind'] != 'pr' or row['source_snapshot_id'] != snapshot_id
                or source.get('snapshotId') != snapshot_id or row['head_commit'] != source.get('headSha')
                or not row['model_id'] or row['resolved_model_id'] not in (None, row['model_id'])):
            raise BaselineError('LINE_RANKING_INVALID', '已保存的分析身份与固定 PR 或模型不一致')
        try:
            feature_source = json.loads(row['feature_source_json'] or '{}')
            model = json.loads(row['model_payload_json'] or '{}')
            if not isinstance(feature_source, dict) or not isinstance(model, dict):
                raise LineRankingError('已保存的分析来源或模型不是对象')
            expected_sha = feature_source.get('modelSha256') or model.get('sha256')
            return build_line_ranking(source, json.loads(row['payload_json']), sync_id=sync_id,
                                      model_id=row['model_id'], model_sha256=expected_sha)
        except LineRankingUnavailable as exc:
            raise BaselineError('LINE_RANKING_UNAVAILABLE', str(exc)) from exc
        except ValueError as exc:
            raise BaselineError('LINE_RANKING_INVALID', '已保存的行级证据身份或格式不一致') from exc

    def line_evidence(self, snapshot_id, path, side='head', sync_id=None, commit_id=None):
        if side != 'head':
            raise BaselineError('INPUT_INVALID', '行级研究证据只读取 PR 目标侧的固定新增或修改行')
        source = self.get(snapshot_id)
        file = next((item for item in source['files'] if item['path'] == path), None)
        if file is None:
            raise BaselineError('INPUT_INVALID', '文件不属于当前固定 PR 快照')
        if sync_id is not None:
            with self.storage.connection() as db:
                saved = db.execute('SELECT e.payload_json FROM pr_model_evidence e '
                                   'JOIN pr_analysis a ON a.sync_id=e.sync_id WHERE a.snapshot_id=? AND e.sync_id=?',
                                   (snapshot_id, sync_id)).fetchone()
            if saved is None:
                raise BaselineError('NOT_FOUND', '当前 PR 版本没有这条模型分析记录')
            evidence = json.loads(saved[0])
            commits = []
            related_paths = {path, file.get('previousPath')}
            for commit in evidence['commits']:
                if commit_id is not None and commit['commitId'] != commit_id:
                    continue
                lines = sorted((line for line in commit['lines'] if line['path'] in related_paths or line.get('headPath') == path),
                               key=lambda line: (line['score'] is None, -float(line['score'] or 0),
                                                 line['side'] != 'head', line['line']))
                skipped = [entry for entry in commit['skippedFiles'] if entry.get('path') in related_paths]
                if lines or skipped:
                    commits.append(dict(commit, lines=lines, skippedFiles=skipped))
            return dict(evidence, path=path, commits=commits)
        return build_line_evidence(
            source_kind='pr-snapshot',
            resource_id=snapshot_id,
            repository_id=source.get('repositoryId'),
            commit_id=source['headSha'],
            ref=source['headSha'],
            path=path,
            side='head',
            patch=file.get('patch'),
            patch_status=file.get('status') or 'modified',
            patch_complete=bool(file.get('patchComplete')),
            expected_additions=file.get('additions'),
        )

    def context(self, snapshot_id, path, side):
        source = self.get(snapshot_id)
        file = next((item for item in source['files'] if item['path'] == path), None)
        if file is None or side not in ('base', 'head'):
            raise BaselineError('INPUT_INVALID', '文件或版本侧无效')
        with self.storage.connection() as db:
            saved = db.execute('SELECT payload_json FROM pr_file_content WHERE snapshot_id=? AND path=? AND side=?', (snapshot_id, path, side)).fetchone()
        if saved:
            return json.loads(saved[0])
        absent = file['status'] == ('added' if side == 'base' else 'removed')
        repository = source[f'{side}Repository']
        if not absent and not repository:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '该版本仓库已不可访问，仍可阅读保存的 Diff')
        actual_path = file.get('previousPath') or path if side == 'base' else path
        ref = source[f'{side}Sha']
        content = ''
        if not absent:
            data = self.request(f'/repos/{repository}/contents/{quote(actual_path, safe="/")}?ref={ref}')
            if data.get('type') != 'file' or data.get('encoding') != 'base64' or data.get('size', 0) > 1024 * 1024:
                raise BaselineError('PR_CONTENT_UNAVAILABLE', '二进制、过大或非普通文件无法显示')
            try:
                content = base64.b64decode(data['content']).decode('utf-8')
            except (UnicodeError, ValueError) as exc:
                raise BaselineError('PR_CONTENT_UNAVAILABLE', '该文件不是可读取的 UTF-8 文本') from exc
            if '\0' in content:
                raise BaselineError('PR_CONTENT_UNAVAILABLE', '二进制内容不可显示')
        lines = content.splitlines()
        result = dict(snapshotId=snapshot_id, path=path, side=side, ref=ref, absent=absent,
                      content=content if len(lines) <= 10000 else '\n'.join(lines[:10000]), totalLines=len(lines), complete=len(lines) <= 10000)
        with self.storage.connection(write=True) as db:
            db.execute('INSERT OR IGNORE INTO pr_file_content VALUES (?,?,?,?)', (snapshot_id, path, side, json.dumps(result)))
        return result
