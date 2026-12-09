"""GitHub App request shape: JWT auth, installation token and Check payload."""
from jit_baseline.services.github_app import CHECK_NAME, GitHubApp


def test_app_requests_use_jwt_and_installation_token():
    calls = []

    def request(method, path, body=None, token=None):
        calls.append({'method': method, 'path': path, 'body': body, 'token': token})
        if path.endswith('/access_tokens'):
            return {'token': 'install-token', 'expires_at': '2099-01-01T00:00:00Z'}
        if path == '/app/installations?per_page=100':
            return [{'id': 7, 'account': {'login': 'octocat', 'type': 'User'}}]
        return {'id': 100}

    app = GitHubApp(request=request, clock=lambda: 1000, app_jwt=lambda: 'app-jwt')
    installations = app.installations()
    assert installations[0]['id'] == 7
    assert calls[0]['method'] == 'GET' and calls[0]['path'] == '/app/installations?per_page=100'
    assert calls[0]['token'] == 'app-jwt'

    payload = {'installationId': 7, 'check': app.check_payload(
        head_sha='a' * 40, external_id='jit:repo:1:sha:model:snap',
        title='逻辑回归', summary='未校准', completed_at='2026-12-10T00:00:00Z')}
    app.upsert_check('example', 'project', payload)
    create = calls[-1]
    assert create['method'] == 'POST' and create['path'] == '/repos/example/project/check-runs'
    assert create['token'] == 'install-token'
    check = create['body']
    assert check['name'] == CHECK_NAME
    assert check['conclusion'] == 'neutral' and check['status'] == 'completed'
    assert check['external_id'] == 'jit:repo:1:sha:model:snap'
    assert check['output']['summary'] == '未校准'


def test_existing_check_is_patched():
    calls = []

    def request(method, path, body=None, token=None):
        calls.append((method, path))
        if path.endswith('/access_tokens'):
            return {'token': 'install-token', 'expires_at': '2099-01-01T00:00:00Z'}
        return {'id': 100}

    app = GitHubApp(request=request, clock=lambda: 1000, app_jwt=lambda: 'app-jwt')
    payload = {'installationId': 7, 'check': app.check_payload(
        head_sha='a' * 40, external_id='external', title='t', summary='s',
        completed_at='2026-12-10T00:00:00Z')}
    app.upsert_check('example', 'project', payload, check_run_id='99')
    assert calls[-1] == ('PATCH', '/repos/example/project/check-runs/99')
