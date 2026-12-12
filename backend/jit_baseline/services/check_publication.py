"""Project-level GitHub Check publication.

Only background automatic PR analysis using the project's fixed model may
enqueue publication. A publication never changes analysis results; failures are
stored with bounded retries and a visible reason.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from ..catalog_storage import utc_now
from ..errors import BaselineError
from .github_app import CHECK_NAME, GitHubApp, GitHubAppError
from .pr_review import github_source

RETRY_DELAYS = (60, 300, 900)
MAX_ATTEMPTS = 3


def _after(seconds):
    value = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return value.isoformat().replace('+00:00', 'Z')


def _now_due(value):
    if not value:
        return True
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')) <= datetime.now(timezone.utc)
    except (ValueError, TypeError):
        return True


class CheckPublicationService:
    def __init__(self, storage, app=None):
        self.storage = storage
        self.app = app or GitHubApp()

    def _repository(self, repository_id):
        with self.storage.connection() as db:
            row = db.execute('SELECT * FROM repository WHERE id=?', (repository_id,)).fetchone()
        if row is None:
            raise BaselineError('REPOSITORY_UNKNOWN', '项目不存在')
        return dict(row)

    def _view(self, repository, viewer):
        owner = repository.get('owner_user_id')
        can_manage = bool(viewer) and owner == viewer
        with self.storage.connection() as db:
            installation = db.execute(
                'SELECT installation_id,account_login,account_type FROM github_installation WHERE username=?',
                (owner,)).fetchone() if owner else None
            publication = db.execute(
                'SELECT status,error_code,error_message,attempts,updated_at FROM check_publication '
                'WHERE repository_id=? ORDER BY created_at DESC LIMIT 1',
                (repository['id'],)).fetchone()
        login = None
        if owner:
            with self.storage.connection() as db:
                row = db.execute('SELECT github_login FROM user_account WHERE username=?', (owner,)).fetchone()
                login = row['github_login'] if row else None
        reason = None
        if not can_manage:
            reason = '只有项目所有者可以管理 GitHub Check 发布'
        elif not login:
            reason = '项目所有者尚未关联 GitHub 账户'
        elif not self.app.configured():
            reason = 'GitHub App 尚未配置'
        return {
            'repositoryId': repository['id'],
            'enabled': bool(repository.get('publish_check')),
            'canManage': can_manage,
            'reason': reason,
            'githubLogin': login,
            'installation': ({
                'installationId': installation['installation_id'],
                'accountLogin': installation['account_login'],
                'accountType': installation['account_type'],
            } if installation else None),
            'lastPublication': ({
                'status': publication['status'],
                'errorCode': publication['error_code'],
                'errorMessage': publication['error_message'],
                'attempts': publication['attempts'],
                'updatedAt': publication['updated_at'],
            } if publication else None),
            'checkName': CHECK_NAME,
        }

    def get(self, repository_id, viewer):
        return self._view(self._repository(repository_id), viewer)

    def configure(self, repository_id, viewer, enabled, confirm_public):
        if type(enabled) is not bool or type(confirm_public) is not bool:
            raise BaselineError('INPUT_INVALID', '发布开关或确认字段无效')
        repository = self._repository(repository_id)
        if not viewer or repository.get('owner_user_id') != viewer:
            raise BaselineError('CHECK_PUBLICATION_FORBIDDEN', '只有项目所有者可以开启或关闭 GitHub Check 发布')
        if not enabled:
            with self.storage.connection(write=True) as db:
                db.execute('UPDATE repository SET publish_check=0,publish_enabled_by=NULL,publish_enabled_at=NULL,updated_at=? WHERE id=?',
                           (utc_now(), repository_id))
            return self._view(self._repository(repository_id), viewer)
        if not confirm_public:
            raise BaselineError('CHECK_PUBLICATION_CONFIRM_REQUIRED', '请确认模型名称和分数将公开显示在 GitHub')
        owner, name, number = github_source(repository['url'])
        if number is not None:
            raise BaselineError('CHECK_PUBLICATION_FORBIDDEN', '项目来源必须是公开仓库，不能是单个 PR')
        with self.storage.connection() as db:
            user = db.execute('SELECT github_login FROM user_account WHERE username=?', (viewer,)).fetchone()
            conflict = db.execute(
                'SELECT id FROM repository WHERE url=? AND publish_check=1 AND id<>?',
                (repository['url'], repository_id)).fetchone()
        if conflict is not None:
            raise BaselineError('CHECK_PUBLICATION_CONFLICT', '该仓库已有其他项目开启 GitHub Check 发布')
        login = user['github_login'] if user else None
        if not login:
            raise BaselineError('GITHUB_CONNECTION_REQUIRED', '项目所有者尚未关联 GitHub 账户')
        if not self.app.configured():
            raise BaselineError('GITHUB_APP_UNAVAILABLE', 'GitHub App 尚未配置，不能发布 Check')
        try:
            installations = self.app.installations()
        except GitHubAppError as exc:
            raise BaselineError('GITHUB_APP_UNAVAILABLE', f'无法读取 GitHub App 安装：{exc}') from exc
        selected = None
        reason = '没有覆盖该仓库的 GitHub App 安装'
        for installation in installations if isinstance(installations, list) else []:
            account = installation.get('account') if isinstance(installation, dict) else None
            if not isinstance(account, dict) or str(account.get('login', '')).lower() != login.lower():
                continue
            installation_id = installation.get('id')
            try:
                repository_info = self.app.repository(owner, name, installation_id)
            except GitHubAppError as exc:
                if exc.status in (403, 404):
                    reason = 'GitHub App 安装没有该仓库权限'
                    continue
                raise BaselineError('GITHUB_APP_UNAVAILABLE', f'无法校验仓库权限：{exc}') from exc
            if repository_info.get('private'):
                raise BaselineError('CHECK_PUBLICATION_FORBIDDEN', '私有仓库不在当前发布范围')
            permissions = repository_info.get('permissions') or {}
            if not (permissions.get('admin') or permissions.get('push')):
                reason = '项目所有者对仓库没有 admin 或 write 权限'
                continue
            selected = (installation, repository_info)
            break
        if selected is None:
            raise BaselineError('CHECK_PUBLICATION_FORBIDDEN', reason)
        installation, repository_info = selected
        account = installation.get('account') or {}
        now = utc_now()
        with self.storage.connection(write=True) as db:
            db.execute(
                'INSERT INTO github_installation(username,installation_id,account_login,account_type,'
                'repositories_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?) '
                'ON CONFLICT(username) DO UPDATE SET installation_id=excluded.installation_id,'
                'account_login=excluded.account_login,account_type=excluded.account_type,'
                'repositories_json=excluded.repositories_json,updated_at=excluded.updated_at',
                (viewer, str(installation.get('id')), str(account.get('login') or login),
                 str(account.get('type') or 'User'),
                 json.dumps(repository_info, ensure_ascii=False, sort_keys=True), now, now),
            )
            db.execute('UPDATE repository SET publish_check=1,publish_enabled_by=?,publish_enabled_at=?,updated_at=? WHERE id=?',
                       (viewer, now, now, repository_id))
        return self._view(self._repository(repository_id), viewer)

    @staticmethod
    def external_id(repository_id, number, head_sha, model_sha256, snapshot_id):
        return f'jit:{repository_id}:{number}:{head_sha}:{model_sha256}:{snapshot_id}'

    def enqueue(self, db, *, repository_id, number, head_sha, snapshot_id, model_id,
                model_sha256, model_name, method, facts):
        published = db.execute('SELECT publish_check FROM repository WHERE id=?', (repository_id,)).fetchone()
        if published is None or not published['publish_check']:
            return None
        external_id = self.external_id(repository_id, number, head_sha, model_sha256, snapshot_id)
        payload = {
            'repositoryId': repository_id,
            'number': number,
            'headSha': head_sha,
            'snapshotId': snapshot_id,
            'modelId': model_id,
            'modelSha256': model_sha256,
            'modelName': model_name,
            'method': method,
            'highScoreCount': int(facts.get('highScoreCount') or 0),
            'scoredCount': int(facts.get('scoredCount') or 0),
            'totalCommits': int(facts.get('totalCommits') or 0),
            'coverageComplete': bool(facts.get('coverageComplete')),
            'filesComplete': bool(facts.get('filesComplete')),
            'distributionRule': facts.get('distributionRule'),
            'calibrated': bool(facts.get('calibrated')),
            'calibrationMethod': facts.get('calibrationMethod'),
        }
        now = utc_now()
        publication_id = str(uuid4())
        created = db.execute(
            'INSERT OR IGNORE INTO check_publication(id,repository_id,number,head_sha,snapshot_id,'
            'model_id,model_sha256,external_id,payload_json,status,attempts,next_retry_at,created_at,updated_at) '
            'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (publication_id, repository_id, number, head_sha, snapshot_id, model_id, model_sha256,
             external_id, json.dumps(payload, ensure_ascii=False, sort_keys=True), 'pending', 0,
             now, now, now),
        ).rowcount > 0
        return publication_id if created else None

    def publish_due(self, limit=5):
        with self.storage.connection() as db:
            rows = db.execute(
                "SELECT * FROM check_publication WHERE status='pending' "
                'AND (next_retry_at IS NULL OR next_retry_at<=?) ORDER BY created_at LIMIT ?',
                (utc_now(), limit)).fetchall()
        for row in rows:
            try:
                self._publish(dict(row))
            except Exception as exc:
                self._failure(dict(row), GitHubAppError('GITHUB_INTERNAL', str(exc), retryable=True))

    def _publish(self, row):
        repository = self._repository(row['repository_id'])
        if not repository.get('publish_check'):
            self._finish(row, 'stopped', 'CHECK_PUBLICATION_DISABLED', '项目已关闭 GitHub Check 发布')
            return
        owner = repository.get('owner_user_id')
        with self.storage.connection() as db:
            installation = db.execute('SELECT * FROM github_installation WHERE username=?', (owner,)).fetchone()
        if installation is None:
            self._finish(row, 'stopped', 'GITHUB_INSTALLATION_MISSING', 'GitHub App 安装记录不存在')
            return
        payload = json.loads(row['payload_json'])
        summary = self._summary(payload)
        check = self.app.check_payload(
            head_sha=row['head_sha'], external_id=row['external_id'],
            title=payload.get('modelName') or 'JIT 风险估计',
            summary=summary, completed_at=utc_now())
        owner_name = self._owner_name(repository)
        repository_name = self._repository_name(repository)
        if not owner_name or not repository_name:
            self._finish(row, 'stopped', 'REPOSITORY_SOURCE_INVALID', '项目来源不是公开 GitHub 仓库')
            return
        try:
            result = self.app.upsert_check(owner_name, repository_name, {
                'installationId': installation['installation_id'],
                'check': check,
            }, row['check_run_id'])
        except GitHubAppError as exc:
            self._failure(row, exc)
            return
        with self.storage.connection(write=True) as db:
            db.execute(
                "UPDATE check_publication SET status='completed',check_run_id=?,attempts=attempts+1,"
                'next_retry_at=NULL,error_code=NULL,error_message=NULL,updated_at=? WHERE id=?',
                (str(result.get('id') or ''), utc_now(), row['id']))

    def _failure(self, row, exc: GitHubAppError):
        attempts = int(row['attempts']) + 1
        if exc.status in (401, 403, 404) or not exc.retryable:
            status, code, message = 'stopped', exc.code, str(exc)
        elif attempts >= MAX_ATTEMPTS:
            status, code, message = 'failed', exc.code, str(exc)
        else:
            status, code, message = 'pending', exc.code, str(exc)
        next_retry = None
        if status == 'pending':
            delay = RETRY_DELAYS[min(attempts - 1, len(RETRY_DELAYS) - 1)]
            if exc.retry_after:
                delay = max(delay, int(exc.retry_after))
            next_retry = _after(delay)
        with self.storage.connection(write=True) as db:
            db.execute(
                'UPDATE check_publication SET status=?,attempts=?,next_retry_at=?,error_code=?,'
                'error_message=?,updated_at=? WHERE id=?',
                (status, attempts, next_retry, code, message[:1000], utc_now(), row['id']))

    def _finish(self, row, status, code, message):
        with self.storage.connection(write=True) as db:
            db.execute(
                'UPDATE check_publication SET status=?,error_code=?,error_message=?,updated_at=? WHERE id=?',
                (status, code, message[:1000], utc_now(), row['id']))

    @staticmethod
    def _owner_name(repository):
        try:
            owner, _name, _number = github_source(repository['url'])
            return owner
        except BaselineError:
            return None

    @staticmethod
    def _repository_name(repository):
        try:
            _owner, name, _number = github_source(repository['url'])
            return name
        except BaselineError:
            return None

    @staticmethod
    def _summary(payload):
        coverage = '完整' if payload.get('coverageComplete') and payload.get('filesComplete') else '不完整'
        base = os.environ.get('JIT_PUBLIC_BASE_URL', 'http://127.0.0.1:5173').rstrip('/')
        link = f"{base}/#/projects/{payload.get('repositoryId')}/prs"
        return '\n'.join([
            f"模型：{payload.get('modelName') or payload.get('modelId')}"
            f"（{payload.get('method') or '未声明'}，{str(payload.get('modelSha256') or '')[:12]}）",
            f"评分覆盖：{payload.get('scoredCount')}/{payload.get('totalCommits')} 个提交；"
            f"高分提交 {payload.get('highScoreCount')} 个；覆盖 {coverage}",
            f"分布规则：{payload.get('distributionRule') or '未记录'}",
            '模型分数已校准（校准后概率），仍不代表已确认缺陷，不决定合并。'
            if payload.get('calibrated') else
            '模型分数未校准，不代表已确认缺陷，不决定合并。',
            f'平台：{link}',
        ])
