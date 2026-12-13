"""P6b: user-owned DeepSeek key, public repo gate and AI suggestions."""
import base64
import json
import logging
import time

import httpx
import pytest

from jit_baseline.catalog_storage import CatalogStorage, utc_now
from jit_baseline.errors import BaselineError
from jit_baseline.services import ai_review_input as prompt_input
from jit_baseline.services.ai_review import AiReviewService
from jit_baseline.services.deepseek_client import DeepSeekClient
from jit_baseline.services.deepseek_secrets import DeepSeekKeyService, SecretBox

TEST_KEY = 'sk-' + 'test-only-' + 'x' * 24
MASTER_KEY = base64.urlsafe_b64encode(b'1' * 32).decode()
PATCH = """@@ -1,4 +1,6 @@
 public class ReviewHandler {
-    void run() {}
+    void run() {
+        try { work(); }
+        catch (Exception e) { }
+    }
 }"""


def snapshot_payload(snapshot_id='snap-1', head='b' * 40):
    return {
        'snapshotId': snapshot_id, 'repositoryId': 'repo-1', 'owner': 'example',
        'name': 'project', 'number': 12, 'title': 'Fix handler', 'author': 'author',
        'url': 'https://github.com/example/project/pull/12',
        'updatedAt': '2026-12-13T00:00:00Z', 'draft': False, 'remoteState': 'open',
        'baseSha': 'a' * 40, 'headSha': head, 'baseBranch': 'main',
        'headBranch': 'feature', 'baseRepository': 'example/project',
        'headRepository': 'example/project', 'capturedAt': '2026-12-13T00:00:00Z',
        'body': '', 'files': [{
            'path': 'src/main/java/demo/ReviewHandler.java', 'previousPath': None,
            'blobSha': 'c' * 40, 'status': 'modified', 'additions': 5,
            'deletions': 1, 'patch': PATCH, 'patchComplete': True,
        }], 'totalFiles': 1, 'filesComplete': True,
        'commits': [{'sha': head, 'message': 'handle review'}],
        'totalCommits': 1, 'commitsComplete': True,
        'previousSnapshotId': None, 'historyRelation': 'first',
    }


def seed_snapshot(storage, payload=None):
    payload = payload or snapshot_payload()
    now = utc_now()
    with storage.connection(write=True) as db:
        db.execute(
            'INSERT OR IGNORE INTO repository(id,url,display_name,created_at,updated_at) '
            'VALUES (?,?,?,?,?)',
            ('repo-1', 'https://github.com/example/project', 'example/project', now, now))
        db.execute(
            'INSERT OR IGNORE INTO pr_snapshot'
            '(id,repository_id,owner,name,number,base_sha,head_sha,payload_json,created_at) '
            'VALUES (?,?,?,?,?,?,?,?,?)',
            (payload['snapshotId'], 'repo-1', payload['owner'], payload['name'],
             payload['number'], payload['baseSha'], payload['headSha'],
             json.dumps(payload), now))
        db.execute(
            'INSERT OR REPLACE INTO pr_latest'
            '(repository_id,owner,name,number,snapshot_id,remote_state,checked_at) '
            'VALUES (?,?,?,?,?,?,?)',
            ('repo-1', payload['owner'], payload['name'], payload['number'],
             payload['snapshotId'], 'open', now))
    return payload


class FakeReview:
    def __init__(self, payload):
        self.payload = payload
        self.candidates = [{
            'side': 'head', 'path': payload['files'][0]['path'], 'line': 4,
            'ruleId': 'java-empty-catch', 'ruleVersion': '1',
            'message': '空 catch 块', 'evidence': 'catch (Exception e) { }',
            'suggestion': {'title': '核对空 catch 块', 'rationale': '异常被忽略'},
        }]

    def get(self, snapshot_id):
        if snapshot_id != self.payload['snapshotId']:
            raise BaselineError('NOT_FOUND', 'PR 版本不存在')
        return self.payload

    def stored_candidates(self, snapshot_id):
        return {'candidates': self.candidates}

    def line_ranking(self, snapshot_id, sync_id):
        raise BaselineError('LINE_RANKING_UNAVAILABLE', '没有行级排序')


class FakeExplanations:
    def suggestions(self, *args, **kwargs):
        return {
            'explanation': {'status': 'supported', 'method': 'linear-logodds-v1'},
            'suggestions': [{
                'feature': 'la', 'featureLabel': '新增行数', 'value': 5,
                'baseline': 20, 'delta': 0.2, 'direction': 'increases',
                'title': '核对新增代码', 'rationale': '新增行数贡献为正。',
            }],
            'defectTypes': {'status': 'no-evidence', 'types': []},
        }


class CountingClient(DeepSeekClient):
    """MockTransport client with a call counter; never touches the network."""

    def __init__(self, content=None, error=None, delay=None, event=None):
        self.calls = 0
        self.content = content if content is not None else json.dumps({'suggestions': [{
            'line': 4, 'problem': '空 catch 忽略异常', 'suggestion': '记录并重新抛出',
            'risk': 'medium',
        }]})
        self.error = error
        self.delay = delay
        self.event = event

        def handler(request: httpx.Request):
            self.calls += 1
            if self.event is not None:
                self.event.wait(2)
            if self.delay:
                time.sleep(self.delay)
            if self.error:
                raise self.error
            body = json.loads(request.content or b'{}')
            messages = body.get('messages') or []
            if len(messages) == 1 and messages[0].get('content') == 'ping':
                return httpx.Response(200, json={
                    'choices': [{'message': {'content': '{"ok":true}'}}],
                })
            return httpx.Response(200, json={
                'choices': [{'message': {'content': self.content}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 20,
                          'total_tokens': 30},
            })

        super().__init__(transport=httpx.MockTransport(handler))

@pytest.fixture
def keys(tmp_path):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    with storage.connection(write=True) as db:
        db.execute('INSERT INTO user_account(username,salt,password_hash,created_at) '
                   'VALUES (?,?,?,?)', ('alice', '0' * 32, 'x', 0.0))
    return storage, DeepSeekKeyService(storage, box=SecretBox(tmp_path / 'secret.key'))


def test_secret_box_encrypts_and_masks(keys):
    storage, service = keys
    status = service.save('alice', TEST_KEY, 'deepseek-chat')
    assert status['configured'] is True
    assert status['maskedKey'] == 'sk-…' + TEST_KEY[-4:]
    assert status['model'] == 'deepseek-chat'
    with storage.connection() as db:
        ciphertext = db.execute(
            'SELECT ciphertext FROM user_deepseek_key WHERE username=?',
            ('alice',)).fetchone()[0]
    assert TEST_KEY not in ciphertext
    assert service.credentials('alice')[0] == TEST_KEY
    assert (service.box.key_path).is_file()


def test_missing_master_key_requires_reentry(keys, monkeypatch):
    storage, service = keys
    service.save('alice', TEST_KEY, 'deepseek-chat')
    monkeypatch.setenv('JIT_SECRET_KEY', base64.urlsafe_b64encode(b'2' * 32).decode())
    status = service.status('alice')
    assert status['configured'] is True and status['needsReentry'] is True
    with pytest.raises(BaselineError) as caught:
        service.credentials('alice')
    assert caught.value.code == 'DEEPSEEK_KEY_UNREADABLE'


def test_delete_is_physical_and_status_resets(keys):
    storage, service = keys
    service.save('alice', TEST_KEY, 'deepseek-chat')
    with storage.connection() as idle:
        token = idle.execute('SELECT ciphertext FROM user_deepseek_key').fetchone()[0].encode()
        idle.commit()
        idle.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
        assert token in storage.path.read_bytes()
        service.delete('alice')
        for path in (storage.path, storage.path.with_name(storage.path.name + '-wal')):
            if path.exists():
                assert token not in path.read_bytes()
    with storage.connection() as db:
        assert db.execute('SELECT COUNT(*) FROM user_deepseek_key').fetchone()[0] == 0
    assert service.status('alice')['configured'] is False


def test_client_maps_upstream_failures_and_timeout():
    def response(status):
        return lambda request: httpx.Response(status, json={'error': 'x'})

    for status, code in [(401, 'DEEPSEEK_KEY_INVALID'),
                         (402, 'DEEPSEEK_BALANCE_INSUFFICIENT'),
                         (429, 'DEEPSEEK_RATE_LIMITED'),
                         (503, 'DEEPSEEK_SERVICE_UNAVAILABLE')]:
        client = DeepSeekClient(transport=httpx.MockTransport(response(status)))
        with pytest.raises(BaselineError) as caught:
            client.complete(TEST_KEY, 'deepseek-chat', 'prompt')
        assert caught.value.code == code

    def timeout(request):
        raise httpx.ReadTimeout('slow', request=request)
    client = DeepSeekClient(transport=httpx.MockTransport(timeout))
    with pytest.raises(BaselineError) as caught:
        client.complete(TEST_KEY, 'deepseek-chat', 'prompt')
    assert caught.value.code == 'AI_TIMEOUT'


def test_client_success_and_verify_do_not_leak_key(caplog):
    def success(request):
        assert request.headers['Authorization'] == f'Bearer {TEST_KEY}'
        return httpx.Response(200, json={
            'choices': [{'message': {'content': '{"suggestions":[]}'}}],
            'usage': {'prompt_tokens': 1, 'completion_tokens': 2, 'total_tokens': 3},
        })
    client = DeepSeekClient(transport=httpx.MockTransport(success))
    with caplog.at_level(logging.DEBUG):
        result = client.complete(TEST_KEY, 'deepseek-chat', 'prompt')
    assert result['usage']['totalTokens'] == 3
    assert TEST_KEY not in caplog.text
    assert client.verify(TEST_KEY, 'deepseek-chat')['status'] == 'available'


def test_input_truncation_and_out_of_range_drops():
    entries = prompt_input._patch_entries(PATCH)
    snippet = prompt_input._snippet(entries, 'head', 4, 4)
    assert snippet['startLine'] <= 4 <= snippet['endLine']
    assert snippet['truncated'] is False
    items, dropped = prompt_input.parse_response(json.dumps({'suggestions': [
        {'line': 4, 'problem': 'p', 'suggestion': 's', 'risk': 'high'},
        {'line': 999, 'problem': 'p', 'suggestion': 's', 'risk': 'high'},
        {'line': 4, 'problem': '', 'suggestion': 's', 'risk': 'high'},
    ]}), 1, 10)
    assert len(items) == 1 and dropped == 2
    with pytest.raises(BaselineError) as caught:
        prompt_input.parse_response('not json', 1, 10)
    assert caught.value.code == 'AI_RESPONSE_INVALID'


def test_input_rejects_missing_patch_and_out_of_range_target():
    payload = snapshot_payload()
    file = payload['files'][0]
    with pytest.raises(BaselineError) as caught:
        prompt_input.build_input(payload, file, 'head', 100, 100)
    assert caught.value.code == 'AI_INPUT_UNAVAILABLE'
    without_patch = dict(file, patch=None)
    with pytest.raises(BaselineError) as caught:
        prompt_input.build_input(payload, without_patch, 'head', 4, 4)
    assert caught.value.code == 'AI_INPUT_UNAVAILABLE'


def test_long_snippet_is_truncated():
    lines = ['@@ -1,400 +1,400 @@']
    for index in range(1, 401):
        lines.append(f'+line {index}' + 'x' * 40)
    result = prompt_input._snippet(prompt_input._patch_entries('\n'.join(lines)),
                                   'head', 200, 200)
    assert result['truncated'] is True
    assert result['lineCount'] <= prompt_input.MAX_SNIPPET_LINES
    assert result['charCount'] <= prompt_input.MAX_SNIPPET_CHARS


def make_service(tmp_path, payload, client, metadata=None):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    with storage.connection(write=True) as db:
        db.execute('INSERT INTO user_account(username,salt,password_hash,created_at) '
                   'VALUES (?,?,?,?)', ('alice', '0' * 32, 'x', 0.0))
        db.execute('INSERT INTO user_account(username,salt,password_hash,created_at) '
                   'VALUES (?,?,?,?)', ('bob', '0' * 32, 'x', 0.0))
    seed_snapshot(storage, payload)
    keys = DeepSeekKeyService(storage, box=SecretBox(tmp_path / 'secret.key'))
    keys.save('alice', TEST_KEY, 'deepseek-chat')
    service = AiReviewService(
        storage, FakeReview(payload), FakeExplanations(), keys,
        client=client,
        github_metadata=metadata or (lambda owner, name: {'private': False, 'visibility': 'public',
                                                          'full_name': f'{owner}/{name}'}),
    )
    return storage, keys, service


def wait_for(service, request_id, username='alice', timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        request = service.get(username, request_id)['request']
        if request['status'] != 'running':
            return request
        time.sleep(0.02)
    raise AssertionError('request did not finish')


def test_service_success_persistence_and_account_isolation(tmp_path):
    payload = snapshot_payload()
    storage, keys, service = make_service(tmp_path, payload, CountingClient())
    result = service.create('alice', {
        'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
        'side': 'head', 'startLine': 4, 'endLine': 4,
    })
    request = wait_for(service, result['request']['requestId'])
    assert request['status'] == 'completed'
    assert request['source'] == 'llm' and request['verified'] is False
    assert request['suggestions'][0]['line'] == 4
    assert request['usage']['totalTokens'] == 30
    assert request['promptSha256'] and request['responseSha256']
    assert request['input']['snippet']['startLine'] <= 4 <= request['input']['snippet']['endLine']
    assert request['isOldVersion'] is False
    assert service.list('bob', 'snap-1')['requests'] == []
    with pytest.raises(BaselineError) as caught:
        service.get('bob', request['requestId'])
    assert caught.value.code == 'NOT_FOUND'
    keys.delete('alice')
    assert service.list('alice', 'snap-1')['requests'][0]['suggestions']
    service.close()


def test_private_repository_is_rejected_without_calling_deepseek(tmp_path):
    payload = snapshot_payload()
    client = CountingClient()
    _, _, service = make_service(
        tmp_path, payload, client,
        metadata=lambda owner, name: {'private': True, 'full_name': f'{owner}/{name}'})
    with pytest.raises(BaselineError) as caught:
        service.create('alice', {
            'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
            'side': 'head', 'startLine': 4, 'endLine': 4,
        })
    assert caught.value.code == 'AI_PUBLIC_REPOSITORY_REQUIRED'
    assert client.calls == 0
    service.close()


def test_unverified_repository_and_missing_key_are_rejected(tmp_path, monkeypatch):
    payload = snapshot_payload()

    def failure(owner, name):
        raise BaselineError('PR_SOURCE_UNAVAILABLE', 'github down')
    _, keys, service = make_service(tmp_path, payload, CountingClient(), metadata=failure)
    with pytest.raises(BaselineError) as caught:
        service.create('alice', {
            'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
            'side': 'head', 'startLine': 4, 'endLine': 4,
        })
    assert caught.value.code == 'AI_PUBLIC_REPOSITORY_UNVERIFIED'
    keys.delete('alice')
    assert service.availability('alice', 'snap-1')['reasonCode'] == 'AI_PUBLIC_REPOSITORY_UNVERIFIED'
    service.github_metadata = lambda owner, name: {
        'full_name': f'{owner}/{name}', 'visibility': 'public', 'private': False}
    with pytest.raises(BaselineError) as caught:
        service.create('alice', {
            'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
            'side': 'head', 'startLine': 4, 'endLine': 4,
        })
    assert caught.value.code == 'DEEPSEEK_KEY_REQUIRED'
    service.close()


def test_duplicate_click_reuses_running_request(tmp_path):
    payload = snapshot_payload()
    event = __import__('threading').Event()
    client = CountingClient(event=event)
    _, _, service = make_service(tmp_path, payload, client)
    first = service.create('alice', {
        'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
        'side': 'head', 'startLine': 4, 'endLine': 4,
    })
    second = service.create('alice', {
        'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
        'side': 'head', 'startLine': 4, 'endLine': 4,
    })
    assert second['reused'] is True
    assert second['request']['requestId'] == first['request']['requestId']
    with pytest.raises(BaselineError) as caught:
        service.create('alice', {
            'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
            'side': 'head', 'startLine': 4, 'endLine': 5,
        })
    assert caught.value.code == 'AI_REQUEST_BUSY'
    event.set()
    wait_for(service, first['request']['requestId'])
    assert client.calls == 1
    service.close()


def test_old_head_marks_saved_suggestion(tmp_path):
    payload = snapshot_payload()
    storage, _, service = make_service(tmp_path, payload, CountingClient())
    result = service.create('alice', {
        'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
        'side': 'head', 'startLine': 4, 'endLine': 4,
    })
    wait_for(service, result['request']['requestId'])
    newer = snapshot_payload('snap-2', 'd' * 40)
    seed_snapshot(storage, newer)
    request = service.get('alice', result['request']['requestId'])['request']
    assert request['isOldVersion'] is True
    service.close()


def test_invalid_response_marks_request_failed_without_raw_text(tmp_path):
    payload = snapshot_payload()
    _, _, service = make_service(
        tmp_path, payload, CountingClient(content='<html>not json</html>'))
    result = service.create('alice', {
        'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
        'side': 'head', 'startLine': 4, 'endLine': 4,
    })
    request = wait_for(service, result['request']['requestId'])
    assert request['status'] == 'failed'
    assert request['errorCode'] == 'AI_RESPONSE_INVALID'
    assert 'html' not in (request['errorMessage'] or '')
    service.close()


def test_recover_marks_running_interrupted(tmp_path):
    payload = snapshot_payload()
    storage, _, service = make_service(tmp_path, payload, CountingClient())
    now = utc_now()
    with storage.connection(write=True) as db:
        db.execute(
            'INSERT INTO ai_review_request'
            '(id,username,snapshot_id,repository_id,number,base_sha,head_sha,path,side,'
            'start_line,end_line,model,template_version,prompt_sha256,input_json,status,created_at) '
            'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            ('r1', 'alice', 'snap-1', 'repo-1', 12, 'a' * 40, 'b' * 40,
             payload['files'][0]['path'], 'head', 4, 4, 'deepseek-chat',
             'fix-suggest-v1', '0' * 64, '{}', 'running', now))
    assert service.recover() == 1
    request = service.get('alice', 'r1')['request']
    assert request['status'] == 'failed'
    assert request['errorCode'] == 'AI_REQUEST_INTERRUPTED'
    service.close()


def test_user_api_flow_masks_key_and_persists_suggestions(tmp_path, monkeypatch, caplog):
    from fastapi.testclient import TestClient

    from jit_baseline.api import create_app

    monkeypatch.setenv('JIT_SECRET_KEY', MASTER_KEY)
    payload = snapshot_payload()
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    seed_snapshot(storage, payload)
    app = create_app(directory=tmp_path / 'missing-run', database=storage.path,
                     artifact_root=tmp_path / 'artifacts')
    app.state.ai_review.client = CountingClient()
    app.state.ai_review.github_metadata = lambda owner, name: {
        'private': False, 'visibility': 'public', 'full_name': f'{owner}/{name}'}
    app.state.ai_review.pr_review.stored_candidates = lambda snapshot_id: {
        'candidates': FakeReview(payload).candidates}
    with TestClient(app) as client:
        registered = client.post('/api/user/register', json={
            'username': 'alice', 'password': 'password123'})
        assert registered.status_code == 201
        status = client.get('/api/v1/user/deepseek').json()
        assert status['configured'] is False
        saved = client.put('/api/v1/user/deepseek', json={
            'apiKey': TEST_KEY, 'model': 'deepseek-chat'})
        assert saved.status_code == 200
        with storage.connection() as db:
            ciphertext = db.execute('SELECT ciphertext FROM user_deepseek_key').fetchone()[0]
        assert ciphertext and TEST_KEY not in ciphertext
        body = saved.json()
        assert body['configured'] is True
        assert body['maskedKey'] == 'sk-…' + TEST_KEY[-4:]
        assert TEST_KEY not in saved.text
        availability = client.get('/api/v1/user/deepseek',
                                  params={'snapshotId': 'snap-1'}).json()['availability']
        assert availability['eligible'] is True
        assert availability['notice'] == '将把以上公开代码片段发送到 DeepSeek'
        verified = client.post('/api/v1/user/deepseek/test', json={})
        assert verified.status_code == 200
        assert verified.json()['status'] == 'available'
        assert TEST_KEY not in verified.text
        assert client.get('/api/v1/user/deepseek').json()['lastVerifiedStatus'] == 'available'
        created = client.post('/api/v1/user/ai-review-requests', json={
            'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
            'side': 'head', 'startLine': 4, 'endLine': 4})
        assert created.status_code == 202
        request_id = created.json()['request']['requestId']
        for scope in ({'snapshotId': 'other'}, {'snapshotId': 'snap-1', 'path': 'other.java'}):
            response = client.get('/api/v1/user/ai-review-requests',
                                  params={**scope, 'requestId': request_id})
            assert response.status_code == 404
        detail = None
        for _ in range(100):
            detail = client.get('/api/v1/user/ai-review-requests', params={
                'snapshotId': 'snap-1', 'requestId': request_id}).json()['request']
            if detail['status'] != 'running':
                break
            time.sleep(0.02)
        assert detail['status'] == 'completed'
        assert detail['suggestions'][0]['line'] == 4
        assert detail['source'] == 'llm' and detail['verified'] is False
        assert TEST_KEY not in json.dumps(detail, ensure_ascii=False)
        listed = client.get('/api/v1/user/ai-review-requests',
                            params={'snapshotId': 'snap-1'}).json()
        assert listed['requests'][0]['requestId'] == request_id
        for response in (saved.text, verified.text, created.text, json.dumps(availability),
                         json.dumps(listed), json.dumps(detail), client.get('/api/v1/user/deepseek').text):
            assert ciphertext not in response and TEST_KEY not in response
        assert client.delete('/api/v1/user/deepseek').json()['configured'] is False
        default = client.put('/api/v1/user/deepseek', json={'apiKey': TEST_KEY})
        assert default.status_code == 200 and default.json()['model'] == 'deepseek-chat'
        assert client.delete('/api/v1/user/deepseek').json()['configured'] is False
        assert client.get('/api/v1/user/ai-review-requests', params={
            'snapshotId': 'snap-1'}).json()['requests'][0]['suggestions']
        missing = client.post('/api/v1/user/ai-review-requests', json={
            'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
            'side': 'head', 'startLine': 4, 'endLine': 4})
        assert missing.status_code == 409
        assert missing.json()['error']['code'] == 'DEEPSEEK_KEY_REQUIRED'
        client.post('/api/user/logout')
        client.post('/api/user/register', json={'username': 'bob', 'password': 'password123'})
        assert client.get('/api/v1/user/ai-review-requests', params={
            'snapshotId': 'snap-1'}).json()['requests'] == []
        assert client.get('/api/v1/user/ai-review-requests', params={
            'snapshotId': 'snap-1', 'requestId': request_id}).status_code == 404
        assert TEST_KEY not in caplog.text
        assert ciphertext not in caplog.text


@pytest.mark.parametrize('source,visibility,identity,code', [
    (None, 'public', 'fork/project', 'AI_PUBLIC_REPOSITORY_UNVERIFIED'),
    ('fork/project', 'private', 'fork/project', 'AI_PUBLIC_REPOSITORY_REQUIRED'),
    ('fork/project', 'internal', 'fork/project', 'AI_PUBLIC_REPOSITORY_UNVERIFIED'),
    ('fork/project', None, 'fork/project', 'AI_PUBLIC_REPOSITORY_UNVERIFIED'),
    ('fork/project', 'public', 'other/project', 'AI_PUBLIC_REPOSITORY_UNVERIFIED'),
])
def test_public_base_alone_does_not_allow_sending(tmp_path, source, visibility, identity, code):
    payload = snapshot_payload()
    payload['headRepository'] = source
    client = CountingClient()

    def metadata(owner, name):
        if owner == 'example':
            return {'private': False, 'visibility': 'public', 'full_name': 'example/project'}
        return {'private': visibility == 'private', 'visibility': visibility, 'full_name': identity}

    _, _, service = make_service(tmp_path, payload, client, metadata=metadata)
    try:
        assert service.availability('alice', 'snap-1')['reasonCode'] == code
        with pytest.raises(BaselineError) as caught:
            service.create('alice', {
                'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
                'side': 'head', 'startLine': 4, 'endLine': 4,
            })
        assert caught.value.code == code
        assert client.calls == 0
    finally:
        service.close()


def test_public_fork_cache_expires_and_rechecks_source(tmp_path):
    payload = snapshot_payload()
    payload['headRepository'] = 'fork/project'
    client = CountingClient()
    storage, _, service = make_service(tmp_path, payload, client)
    try:
        assert service.availability('alice', 'snap-1')['eligible']
        with storage.connection(write=True) as db:
            db.execute("UPDATE repository_public_state SET checked_at='2000-01-01T00:00:00Z' WHERE owner='fork'")
        service.github_metadata = lambda owner, name: {
            'private': True, 'visibility': 'private', 'full_name': f'{owner}/{name}'}
        assert service.availability('alice', 'snap-1')['reasonCode'] == 'AI_PUBLIC_REPOSITORY_REQUIRED'
        assert client.calls == 0
    finally:
        service.close()


def test_rejects_hunk_gap_and_preserves_late_target():
    entries = prompt_input._patch_entries('@@ -1 +1 @@\n+a\n@@ -9 +9 @@\n+b')
    with pytest.raises(BaselineError):
        prompt_input._snippet(entries, 'head', 5, 5)
    snippet = prompt_input._snippet(entries, 'head', 1, 9)
    raw = json.dumps({'suggestions': [
        {'line': i, 'problem': 'p', 'suggestion': 's', 'risk': 'low'} for i in (1, 5, 9)]})
    items, dropped = prompt_input.parse_response(raw, 1, 9, snippet['includedLines'])
    assert [item['line'] for item in items] == [1, 9] and dropped == 1
    large = '@@ -1 +1,500 @@\n' + '+long line\n' * 499 + '+target'
    last = prompt_input._snippet(prompt_input._patch_entries(large), 'head', 500, 500)
    assert last['text'].endswith('+target') and last['endLine'] == 500


@pytest.mark.parametrize('model', ['deepseek-chat', 'deepseek-reasoner'])
def test_key_replacement_before_execution_cancels_request(tmp_path, monkeypatch, model):
    payload = snapshot_payload()
    client = CountingClient()
    _, keys, service = make_service(tmp_path, payload, client)
    monkeypatch.setattr(service.executor, 'submit', lambda *args: None)
    try:
        req = service.create('alice', {
            'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
            'side': 'head', 'startLine': 4, 'endLine': 4,
        })['request']['requestId']
        keys.save('alice', TEST_KEY + 'changed', model)
        service._run(req)
        assert service._row(req)['error_code'] == 'AI_REQUEST_INTERRUPTED'
        assert client.calls == 0
    finally:
        service.close()


@pytest.mark.parametrize('extra', [{'viewSyncId': 'different-analysis'}, {'endLine': 504}])
def test_mismatched_analysis_or_oversized_selection_stops_before_send(tmp_path, extra):
    payload = snapshot_payload()
    client = CountingClient()
    _, _, service = make_service(tmp_path, payload, client)
    try:
        with pytest.raises(BaselineError) as caught:
            service.create('alice', {
                'snapshotId': 'snap-1', 'path': payload['files'][0]['path'],
                'side': 'head', 'startLine': 4, 'endLine': 4, **extra,
            })
        assert caught.value.code == 'INPUT_INVALID'
        assert client.calls == 0
    finally:
        service.close()


def test_verify_result_only_applies_to_original_saved_key(keys):
    _, service = keys
    service.save('alice', TEST_KEY, 'deepseek-chat')
    _, _, old = service.verification_credentials('alice')
    service.save('alice', TEST_KEY + 'new', 'deepseek-chat')
    service.record_verification('alice', 'available', old)
    assert service.status('alice')['lastVerifiedAt'] is None
    _, _, current = service.verification_credentials('alice')
    service.record_verification('alice', 'available', current)
    assert service.status('alice')['lastVerifiedStatus'] == 'available'
