"""GitHub Check publication: authority, idempotency, content and retries."""
import json

import pytest
from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage, utc_now
from jit_baseline.errors import BaselineError
from jit_baseline.services.check_publication import CheckPublicationService
from jit_baseline.services.github_app import GitHubApp, GitHubAppError

REPO = 'https://github.com/example/project'
OWNER = 'owner-account'


class FakeApp(GitHubApp):
    def __init__(self, *, private=False, permissions=None, failure=None):
        self.calls = []
        self.private = private
        self.permissions = permissions or {'admin': True, 'push': True}
        self.failure = failure
        super().__init__(request=lambda *_args, **_kwargs: {}, app_jwt=lambda: 'app-jwt')

    def configured(self):
        return True

    def installations(self):
        return [{'id': 7, 'account': {'login': 'octocat', 'type': 'User'}}]

    def repository(self, owner, name, installation_id):
        return {'private': self.private, 'permissions': dict(self.permissions)}

    def upsert_check(self, owner, name, payload, check_run_id=None):
        if self.failure:
            raise self.failure
        self.calls.append({'owner': owner, 'name': name, 'payload': payload, 'check_run_id': check_run_id})
        return {'id': 900 + len(self.calls)}


def fixture(tmp_path, *, publish=0, github_login='octocat'):
    store = CatalogStorage(tmp_path / 'catalog.sqlite3')
    store.initialize()
    with store.connection(write=True) as db:
        db.execute(
            'INSERT INTO user_account(username,salt,password_hash,created_at,display_name,github_login) '
            "VALUES (?,?,?,?,?,?)",
            (OWNER, '00' * 16, 'hash', 0, None, github_login),
        )
        db.execute(
            'INSERT INTO repository(id,url,display_name,default_branch,created_at,updated_at,'
            'owner_user_id,publish_check) VALUES (?,?,?,?,?,?,?,?)',
            ('repo-1', REPO, 'project', 'main', utc_now(), utc_now(), OWNER, publish),
        )
        db.execute(
            'INSERT INTO github_installation(username,installation_id,account_login,account_type,'
            'repositories_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
            (OWNER, '7', 'octocat', 'User', '{}', utc_now(), utc_now()),
        )
    return store


def enqueue(service, store, *, publish=1):
    with store.connection(write=True) as db:
        if publish:
            db.execute('UPDATE repository SET publish_check=? WHERE id=?', (publish, 'repo-1'))
        return service.enqueue(
            db, repository_id='repo-1', number=12, head_sha='a' * 40,
            snapshot_id='snap-1', model_id='model-1', model_sha256='b' * 64,
            model_name='逻辑回归', method='logistic-regression',
            facts={'highScoreCount': 2, 'scoredCount': 10, 'totalCommits': 10,
                   'coverageComplete': True, 'filesComplete': True,
                   'distributionRule': 'repo-distribution-v1'},
        )


def test_enable_requires_owner_login_and_repository_permission(tmp_path):
    store = fixture(tmp_path)
    app = FakeApp()
    service = CheckPublicationService(store, app)
    with pytest.raises(BaselineError) as error:
        service.configure('repo-1', 'someone-else', True, True)
    assert error.value.code == 'CHECK_PUBLICATION_FORBIDDEN'
    with pytest.raises(BaselineError) as error:
        service.configure('repo-1', OWNER, True, False)
    assert error.value.code == 'CHECK_PUBLICATION_CONFIRM_REQUIRED'

    with store.connection(write=True) as db:
        db.execute('UPDATE user_account SET github_login=NULL WHERE username=?', (OWNER,))
    with pytest.raises(BaselineError) as error:
        service.configure('repo-1', OWNER, True, True)
    assert error.value.code == 'GITHUB_CONNECTION_REQUIRED'

    with store.connection(write=True) as db:
        db.execute('UPDATE user_account SET github_login=? WHERE username=?', ('octocat', OWNER))
    private = CheckPublicationService(store, FakeApp(private=True))
    with pytest.raises(BaselineError) as error:
        private.configure('repo-1', OWNER, True, True)
    assert error.value.code == 'CHECK_PUBLICATION_FORBIDDEN'

    read_only = CheckPublicationService(store, FakeApp(permissions={'admin': False, 'push': False}))
    with pytest.raises(BaselineError) as error:
        read_only.configure('repo-1', OWNER, True, True)
    assert error.value.code == 'CHECK_PUBLICATION_FORBIDDEN'


def test_enable_and_disable_persist_state(tmp_path):
    store = fixture(tmp_path)
    service = CheckPublicationService(store, FakeApp())
    enabled = service.configure('repo-1', OWNER, True, True)
    assert enabled['enabled'] is True and enabled['canManage'] is True
    with store.connection() as db:
        row = db.execute('SELECT publish_check,publish_enabled_by FROM repository WHERE id=?', ('repo-1',)).fetchone()
        installation = db.execute('SELECT installation_id,account_login FROM github_installation').fetchone()
    assert row['publish_check'] == 1 and row['publish_enabled_by'] == OWNER
    assert installation['installation_id'] == '7' and installation['account_login'] == 'octocat'
    disabled = service.configure('repo-1', OWNER, False, False)
    assert disabled['enabled'] is False


def test_enqueue_only_when_enabled_and_idempotent(tmp_path):
    store = fixture(tmp_path)
    service = CheckPublicationService(store, FakeApp())
    assert enqueue(service, store, publish=0) is None
    first = enqueue(service, store)
    assert first
    assert enqueue(service, store) is None
    with store.connection() as db:
        rows = db.execute('SELECT external_id,status,attempts FROM check_publication').fetchall()
    assert len(rows) == 1
    assert rows[0]['external_id'] == f'jit:repo-1:12:{"a" * 40}:{"b" * 64}:snap-1'
    assert rows[0]['status'] == 'pending'


def test_publish_creates_neutral_check_and_updates_same_run(tmp_path):
    store = fixture(tmp_path)
    app = FakeApp()
    service = CheckPublicationService(store, app)
    enqueue(service, store)
    service.publish_due()
    assert len(app.calls) == 1
    check = app.calls[0]['payload']['check']
    assert check['conclusion'] == 'neutral' and check['status'] == 'completed'
    assert check['external_id'].startswith('jit:repo-1:12:')
    assert '未校准' in check['output']['summary'] and '不决定合并' in check['output']['summary']
    assert '行级' not in check['output']['summary'] and '单提交' not in check['output']['summary']
    with store.connection() as db:
        row = db.execute('SELECT status,check_run_id FROM check_publication').fetchone()
        assert row['status'] == 'completed' and row['check_run_id'] == '901'
        db.execute("UPDATE check_publication SET status='pending',check_run_id='77',next_retry_at=?",
                   (utc_now(),))
    service.publish_due()
    assert app.calls[-1]['check_run_id'] == '77'


def test_transient_failures_retry_then_fail_and_permission_stops(tmp_path):
    store = fixture(tmp_path)
    app = FakeApp(failure=GitHubAppError('GITHUB_HTTP_ERROR', 'boom', status=500, retryable=True))
    service = CheckPublicationService(store, app)
    enqueue(service, store)
    service.publish_due()
    with store.connection() as db:
        row = db.execute('SELECT status,attempts,next_retry_at FROM check_publication').fetchone()
    assert row['status'] == 'pending' and row['attempts'] == 1 and row['next_retry_at']
    for _ in range(2):
        with store.connection(write=True) as db:
            db.execute('UPDATE check_publication SET next_retry_at=?', (utc_now(),))
        service.publish_due()
    with store.connection() as db:
        assert db.execute('SELECT status FROM check_publication').fetchone()[0] == 'failed'

    store2 = fixture(tmp_path / 'second')
    app2 = FakeApp(failure=GitHubAppError('GITHUB_HTTP_ERROR', 'forbidden', status=403, retryable=False))
    service2 = CheckPublicationService(store2, app2)
    enqueue(service2, store2)
    service2.publish_due()
    with store2.connection() as db:
        row = db.execute('SELECT status,error_code FROM check_publication').fetchone()
    assert row['status'] == 'stopped' and row['error_code'] == 'GITHUB_HTTP_ERROR'


def test_api_requires_owner_and_public_confirmation(tmp_path):
    store = CatalogStorage(tmp_path / 'api.sqlite3')
    store.initialize()
    app = create_app(tmp_path / 'missing', database=store.path, artifact_root=tmp_path / 'artifacts')
    app.state.pr_updates.publisher.app = FakeApp()
    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': OWNER, 'password': 'owner-password'}).status_code == 201
        with store.connection(write=True) as db:
            db.execute('UPDATE user_account SET github_login=? WHERE username=?', ('octocat', OWNER))
            db.execute(
                'INSERT INTO repository(id,url,display_name,default_branch,created_at,updated_at,'
                'owner_user_id,publish_check) VALUES (?,?,?,?,?,?,?,0)',
                ('repo-1', REPO, 'project', 'main', utc_now(), utc_now(), OWNER),
            )
        created = client.post('/api/v1/repositories', json={
            'repositoryUrl': 'https://github.com/example/other', 'autoUpdate': False})
        assert created.status_code == 201, created.text
        assert created.json()['ownerUserId'] == OWNER
        repository_id = 'repo-1'
        rejected = client.put(f'/api/v1/repositories/{repository_id}/check-publication',
                              json={'enabled': True, 'confirmPublic': False})
        assert rejected.status_code == 409 and rejected.json()['error']['code'] == 'CHECK_PUBLICATION_CONFIRM_REQUIRED'
        enabled = client.put(f'/api/v1/repositories/{repository_id}/check-publication',
                             json={'enabled': True, 'confirmPublic': True})
        assert enabled.status_code == 200, enabled.text
        assert enabled.json()['enabled'] is True and enabled.json()['canManage'] is True
        assert client.get(f'/api/v1/repositories/{repository_id}/check-publication').json()['enabled'] is True
