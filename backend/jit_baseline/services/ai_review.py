"""Manually triggered AI fix suggestions on fixed public PR snapshots."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

from ..catalog_storage import utc_now
from ..errors import BaselineError
from . import ai_review_input as prompt_input
from .ai_review_view import request_view
from .deepseek_client import DeepSeekClient

LOGGER = logging.getLogger('jit.ai_review')
NOTICE = '将把以上公开代码片段发送到 DeepSeek'
PUBLIC = 'public'
PRIVATE = 'private'
UNVERIFIED = 'unverified'
DEFAULT_TTL = 86400


def _age_seconds(value):
    try:
        checked = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (AttributeError, ValueError, TypeError):
        return None
    if checked.tzinfo is None:
        checked = checked.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - checked).total_seconds()


class AiReviewService:
    """Persistence, public-repository checks and one in-flight call per user."""

    def __init__(self, storage, pr_review, explanation_service, key_service,
                 *, client=None, github_metadata=None, executor=None):
        self.storage = storage
        self.pr_review = pr_review
        self.explanations = explanation_service
        self.keys = key_service
        self.client = client or DeepSeekClient()
        self.github_metadata = github_metadata or self._github_metadata
        self.executor = executor or ThreadPoolExecutor(max_workers=2,
                                                       thread_name_prefix='ai-review')
        self._prompts = {}
        self._lock = threading.Lock()
        self._create_lock = threading.Lock()

    def _github_metadata(self, owner, name):
        return self.pr_review.request(f'/repos/{owner}/{name}')

    def _ttl(self):
        try:
            return max(60, int(os.environ.get('JIT_GITHUB_METADATA_TTL_SECONDS', DEFAULT_TTL)))
        except (TypeError, ValueError):
            return DEFAULT_TTL

    def _public_state(self, snapshot):
        base = snapshot.get('baseRepository')
        head = snapshot.get('headRepository')
        result = self._repository_state(base)
        if result['state'] != PUBLIC:
            return result
        if not isinstance(head, str) or head.lower() != base.lower():
            source = self._repository_state(head)
            if source['state'] != PUBLIC:
                return source
        return result

    def _repository_state(self, repository):
        if not isinstance(repository, str) or not re.fullmatch(
                r'[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+', repository) or repository.split('/')[1] in ('.', '..'):
            return {'state': UNVERIFIED, 'owner': None, 'name': None,
                    'checkedAt': None, 'reason': '无法确认 PR 所属的 GitHub 仓库'}
        owner, name = repository.split('/', 1)
        owner, name = owner.lower(), name.lower()
        with self.storage.connection() as db:
            row = db.execute(
                'SELECT is_public,checked_at,payload_json FROM repository_public_state '
                'WHERE owner=? AND name=?', (owner, name)).fetchone()
        age = _age_seconds(row['checked_at']) if row is not None else None
        if row is not None and age is not None and 0 <= age <= self._ttl():
            try:
                cached = json.loads(row['payload_json'])
            except (ValueError, TypeError):
                cached = None
            if (isinstance(cached, dict) and cached.get('private') is False
                    and cached.get('visibility') == PUBLIC and row['is_public']
                    and str(cached.get('fullName')).lower() == repository.lower()):
                return {'state': PUBLIC, 'owner': owner, 'name': name,
                        'checkedAt': row['checked_at'], 'reason': None}
            if not row['is_public']:
                return {'state': PRIVATE, 'owner': owner, 'name': name,
                        'checkedAt': row['checked_at'], 'reason': '该仓库是私有仓库，不能发送给 DeepSeek'}
        try:
            metadata = self.github_metadata(owner, name)
        except (BaselineError, OSError, ValueError):
            return {'state': UNVERIFIED, 'owner': owner, 'name': name,
                    'checkedAt': None, 'reason': '无法确认仓库公开状态'}
        if not isinstance(metadata, dict) or not isinstance(metadata.get('private'), bool):
            return {'state': UNVERIFIED, 'owner': owner, 'name': name,
                    'checkedAt': None, 'reason': 'GitHub 未返回可确认的公开状态'}
        if (str(metadata.get('full_name')).lower() != repository.lower()
                or (not metadata['private'] and metadata.get('visibility') != PUBLIC)):
            return {'state': UNVERIFIED, 'owner': owner, 'name': name,
                    'checkedAt': None, 'reason': '无法确认仓库身份或公开范围'}
        public = not metadata['private']
        checked = utc_now()
        payload = {
            'private': metadata['private'],
            'visibility': metadata.get('visibility'),
            'fullName': metadata.get('full_name'),
            'defaultBranch': metadata.get('default_branch'),
            'repositoryId': metadata.get('id'),
        }
        with self.storage.connection(write=True) as db:
            db.execute(
                'INSERT INTO repository_public_state'
                '(owner,name,is_public,checked_at,payload_json) VALUES (?,?,?,?,?) '
                'ON CONFLICT(owner,name) DO UPDATE SET is_public=excluded.is_public,'
                'checked_at=excluded.checked_at,payload_json=excluded.payload_json',
                (owner, name, 1 if public else 0, checked,
                 json.dumps(payload, ensure_ascii=False, sort_keys=True)),
            )
        return {'state': PUBLIC if public else PRIVATE, 'owner': owner, 'name': name,
                'checkedAt': checked,
                'reason': None if public else '该仓库是私有仓库，不能发送给 DeepSeek'}

    def availability(self, username, snapshot_id):
        snapshot = self.pr_review.get(snapshot_id)
        key = self.keys.status(username)
        public = self._public_state(snapshot)
        reason_code, reason = None, None
        if public['state'] == PRIVATE:
            reason_code, reason = 'AI_PUBLIC_REPOSITORY_REQUIRED', public['reason']
        elif public['state'] == UNVERIFIED:
            reason_code, reason = 'AI_PUBLIC_REPOSITORY_UNVERIFIED', public['reason']
        elif not key['configured']:
            reason_code, reason = 'DEEPSEEK_KEY_REQUIRED', '请先在个人中心接入自己的 DeepSeek API Key'
        elif key['needsReentry']:
            reason_code, reason = 'DEEPSEEK_KEY_UNREADABLE', '密钥无法解密，请在个人中心重新填写'
        return {
            'snapshotId': snapshot_id,
            'repository': public,
            'key': key,
            'eligible': reason_code is None,
            'reasonCode': reason_code,
            'reason': reason,
            'notice': NOTICE,
        }

    @staticmethod
    def _target(payload):
        if not isinstance(payload, dict):
            raise BaselineError('INPUT_INVALID', '请求无效')
        allowed = {'snapshotId', 'path', 'side', 'startLine', 'endLine',
                   'viewSyncId', 'method'}
        if set(payload) - allowed:
            raise BaselineError('INPUT_INVALID', '请求包含未知字段')
        snapshot_id = payload.get('snapshotId')
        path = payload.get('path')
        side = payload.get('side', 'head')
        start = payload.get('startLine')
        end = payload.get('endLine')
        view = payload.get('viewSyncId')
        method = payload.get('method')
        if not isinstance(snapshot_id, str) or not snapshot_id.strip():
            raise BaselineError('INPUT_INVALID', '缺少 PR 快照标识')
        if not isinstance(path, str) or not path.strip() or len(path) > 1000:
            raise BaselineError('INPUT_INVALID', '缺少有效的文件路径')
        if side not in ('base', 'head'):
            raise BaselineError('INPUT_INVALID', '代码侧别无效')
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            raise BaselineError('INPUT_INVALID', '目标行范围无效')
        if end - start >= 500:
            raise BaselineError('INPUT_INVALID', '一次最多选择 500 行')
        if view is not None and (not isinstance(view, str) or not view.strip()):
            raise BaselineError('INPUT_INVALID', '分析标识无效')
        if method is not None and (not isinstance(method, str) or not method.strip()):
            raise BaselineError('INPUT_INVALID', '解释方法无效')
        if method is not None and view is None:
            raise BaselineError('INPUT_INVALID', '指定解释方法时需要同时指定分析')
        return snapshot_id, path.strip(), side, start, end, view, method

    def _context(self, snapshot, path, side, start, end, view, method):
        file = next((item for item in snapshot.get('files') or []
                     if item.get('path') == path), None)
        if file is None:
            raise BaselineError('INPUT_INVALID', '文件不属于当前固定 PR 快照')
        candidates, ranking, explanation = [], None, None
        try:
            candidates = self.pr_review.stored_candidates(snapshot['snapshotId'])['candidates']
        except BaselineError:
            candidates = []
        if view:
            with self.storage.connection() as db:
                bound = db.execute(
                    "SELECT 1 FROM pr_analysis a JOIN repository_sync s ON s.id=a.sync_id "
                    "WHERE a.snapshot_id=? AND s.id=? AND s.repository_id=? "
                    "AND s.source_kind='pr' AND s.source_snapshot_id=a.snapshot_id "
                    "AND s.head_commit=? AND s.status='completed' AND s.model_id=s.resolved_model_id",
                    (snapshot['snapshotId'], view, snapshot['repositoryId'], snapshot['headSha']),
                ).fetchone()
            if not bound:
                raise BaselineError('INPUT_INVALID', '分析与当前固定 PR 快照不匹配或尚未完成')
            try:
                ranking = self.pr_review.line_ranking(snapshot['snapshotId'], view)
            except BaselineError:
                ranking = None
            try:
                explanation = self.explanations.suggestions(
                    snapshot['repositoryId'], snapshot['headSha'], view, method, path)
            except BaselineError:
                explanation = None
        return file, candidates, ranking, explanation

    def _running(self, username):
        with self.storage.connection() as db:
            return db.execute(
                'SELECT * FROM ai_review_request WHERE username=? AND status=?',
                (username, 'running')).fetchone()

    @staticmethod
    def _same_target(row, snapshot_id, path, side, start, end, model, digest):
        return (row is not None and row['snapshot_id'] == snapshot_id
                and row['path'] == path and row['side'] == side
                and row['start_line'] == start and row['end_line'] == end
                and row['model'] == model and row['prompt_sha256'] == digest)

    def create(self, username, payload, *, authorize=None):
        snapshot_id, path, side, start, end, view, method = self._target(payload)
        snapshot = self.pr_review.get(snapshot_id)
        public = self._public_state(snapshot)
        if public['state'] == PRIVATE:
            raise BaselineError('AI_PUBLIC_REPOSITORY_REQUIRED', public['reason'])
        if public['state'] == UNVERIFIED:
            raise BaselineError('AI_PUBLIC_REPOSITORY_UNVERIFIED', public['reason'])
        api_key, model = self.keys.credentials(username)
        if view and authorize is not None:
            authorize(view)
        file, candidates, ranking, explanation = self._context(
            snapshot, path, side, start, end, view, method)
        prompt, digest, meta, snippet = prompt_input.build_input(
            snapshot, file, side, start, end, candidates=candidates,
            ranking=ranking, explanation=explanation)
        with self._create_lock:
            pending = self._running(username)
            if pending is not None:
                if self._same_target(pending, snapshot_id, path, side, start, end, model, digest):
                    return {'request': self.view(pending), 'reused': True, 'notice': NOTICE}
                raise BaselineError('AI_REQUEST_BUSY', '已有进行中的 DeepSeek 请求，请等待完成')
            request_id = str(uuid4())
            now = utc_now()
            try:
                with self.storage.connection(write=True) as db:
                    db.execute(
                        'INSERT INTO ai_review_request'
                        '(id,username,snapshot_id,repository_id,number,base_sha,head_sha,'
                        'path,side,start_line,end_line,model,template_version,prompt_sha256,'
                        'input_json,status,created_at) '
                        'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (request_id, username, snapshot_id, snapshot['repositoryId'],
                         snapshot['number'], snapshot['baseSha'], snapshot['headSha'],
                         path, side, start, end, model, prompt_input.TEMPLATE_VERSION,
                         digest, json.dumps(meta, ensure_ascii=False, sort_keys=True),
                         'running', now),
                    )
            except sqlite3.IntegrityError:
                pending = self._running(username)
                if pending is not None and self._same_target(
                        pending, snapshot_id, path, side, start, end, model, digest):
                    return {'request': self.view(pending), 'reused': True, 'notice': NOTICE}
                raise BaselineError('AI_REQUEST_BUSY', '已有进行中的 DeepSeek 请求，请等待完成')
        with self._lock:
            self._prompts[request_id] = (prompt, hashlib.sha256(api_key.encode()).digest())
        row = self._row(request_id)
        LOGGER.info('operation=ai-review requestId=%s status=running user=%s model=%s',
                    request_id, username, model)
        self.executor.submit(self._run, request_id)
        return {'request': self.view(row), 'reused': False, 'notice': NOTICE}

    def _row(self, request_id):
        with self.storage.connection() as db:
            return db.execute('SELECT * FROM ai_review_request WHERE id=?',
                              (request_id,)).fetchone()

    def _run(self, request_id):
        started = time.monotonic()
        with self._lock:
            pending = self._prompts.pop(request_id, None)
        row = self._row(request_id)
        if row is None or row['status'] != 'running':
            return
        if pending is None:
            self._fail(request_id, 'AI_REQUEST_INTERRUPTED', '请求已中断，请重新生成')
            return
        try:
            api_key, model = self.keys.credentials(row['username'])
            prompt, original_key = pending
            if model != row['model'] or hashlib.sha256(api_key.encode()).digest() != original_key:
                self._fail(request_id, 'AI_REQUEST_INTERRUPTED', '密钥或模型已更换，请重新生成')
                return
            result = self.client.complete(api_key, model, prompt)
            meta = json.loads(row['input_json'])
            element = meta.get('snippet') or {}
            items, dropped = prompt_input.parse_response(
                result['content'], element.get('startLine'), element.get('endLine', 0),
                element.get('includedLines'))
            usage = result['usage']
            now = utc_now()
            with self.storage.connection(write=True) as db:
                db.execute(
                    "UPDATE ai_review_request SET status='completed',response_sha256=?,"
                    'prompt_tokens=?,completion_tokens=?,total_tokens=?,dropped_count=?,'
                    'completed_at=? WHERE id=?',
                    (prompt_input.response_sha256(result['content']),
                     usage.get('promptTokens'), usage.get('completionTokens'),
                     usage.get('totalTokens'), dropped, now, request_id))
                for ordinal, item in enumerate(items):
                    db.execute(
                        'INSERT INTO ai_review_suggestion'
                        '(id,request_id,ordinal,line,problem,suggestion,patch,risk) '
                        'VALUES (?,?,?,?,?,?,?,?)',
                        (str(uuid4()), request_id, ordinal, item['line'],
                         item['problem'], item['suggestion'], item['patch'],
                         item['risk']))
            LOGGER.info(
                'operation=ai-review requestId=%s status=completed durationMs=%s '
                'promptTokens=%s completionTokens=%s suggestions=%s dropped=%s',
                request_id, int((time.monotonic() - started) * 1000),
                usage.get('promptTokens'), usage.get('completionTokens'),
                len(items), dropped)
        except BaselineError as exc:
            self._fail(request_id, exc.code, str(exc))
            LOGGER.warning('operation=ai-review requestId=%s status=failed code=%s',
                           request_id, exc.code)
        except Exception:
            self._fail(request_id, 'AI_SERVICE_UNAVAILABLE', 'AI 建议生成失败，请稍后重试')
            LOGGER.error('operation=ai-review requestId=%s status=failed code=unexpected',
                             request_id)

    def _fail(self, request_id, code, message):
        with self._lock:
            self._prompts.pop(request_id, None)
        with self.storage.connection(write=True) as db:
            db.execute(
                "UPDATE ai_review_request SET status='failed',error_code=?,error_message=?,"
                'completed_at=? WHERE id=? AND status=?',
                (code, message[:500], utc_now(), request_id, 'running'))

    def view(self, row):
        return request_view(self.storage, row)

    def get(self, username, request_id):
        with self.storage.connection() as db:
            row = db.execute(
                'SELECT * FROM ai_review_request WHERE id=? AND username=?',
                (request_id, username)).fetchone()
        if row is None:
            raise BaselineError('NOT_FOUND', 'AI 建议请求不存在')
        return {'request': self.view(row), 'notice': NOTICE}

    def list(self, username, snapshot_id, *, path=None, request_id=None):
        if request_id:
            result = self.get(username, request_id)
            request = result['request']
            if request['snapshotId'] != snapshot_id or (path and request['path'] != path):
                raise BaselineError('NOT_FOUND', '当前快照或文件没有该建议请求')
            return result
        self.pr_review.get(snapshot_id)
        query = ('SELECT * FROM ai_review_request WHERE username=? AND snapshot_id=?')
        params = [username, snapshot_id]
        if path:
            query += ' AND path=?'
            params.append(path)
        query += ' ORDER BY created_at DESC LIMIT 20'
        with self.storage.connection() as db:
            rows = db.execute(query, params).fetchall()
        return {'snapshotId': snapshot_id, 'requests': [self.view(row) for row in rows],
                'notice': NOTICE}

    def recover(self):
        with self.storage.connection(write=True) as db:
            rows = db.execute(
                "SELECT id FROM ai_review_request WHERE status='running'").fetchall()
            if rows:
                db.execute(
                    "UPDATE ai_review_request SET status='failed',"
                    "error_code='AI_REQUEST_INTERRUPTED',"
                    "error_message='服务重启时请求未完成，请重新生成',completed_at=? "
                    "WHERE status='running'", (utc_now(),))
        with self._lock:
            self._prompts.clear()
        return len(rows)

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
