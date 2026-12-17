"""Strict OpenAPI contract coverage for the remaining auth, profile, repository,
line-research, PR static-rule and user-model operations."""
from __future__ import annotations

import base64
import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.errors import BaselineError
from openapi_contract_support import (
    component_validator, document, register_seed_dataset, schema_by_name, validate_response)

ROOT = Path(__file__).resolve().parents[2]
REMAINING = {
    ('DELETE', '/api/v1/repositories/{repositoryId}'),
    ('DELETE', '/api/v1/repository-syncs/{syncId}'),
    ('DELETE', '/api/v1/user/datasets/{version}'),
    ('GET', '/api/admin/curation/compare'),
    ('GET', '/api/admin/curation/export'),
    ('GET', '/api/health'),
    ('GET', '/api/user/session'),
    ('GET', '/api/v1/pr-snapshots/{snapshotId}/candidates'),
    ('GET', '/api/v1/repositories/{repositoryId}/syncs'),
    ('GET', '/api/v1/research/line-model'),
    ('GET', '/api/v1/training-experiments/{experimentId}'),
    ('GET', '/api/v1/training-experiments/{experimentId}/comparison'),
    ('GET', '/api/v1/user/dataset-builds'),
    ('GET', '/api/v1/user/dataset-builds/{taskId}'),
    ('GET', '/api/v1/user/dataset-imports'),
    ('GET', '/api/v1/user/dataset-imports/{taskId}'),
    ('GET', '/api/v1/user/datasets/{version}/export'),
    ('GET', '/api/v1/user/datasets/{version}/split-preview'),
    ('GET', '/api/v1/user/models'),
    ('GET', '/api/v1/user/profile'),
    ('GET', '/api/v1/user/training-experiments'),
    ('GET', '/api/v1/user/training-experiments/{experimentId}'),
    ('GET', '/api/v1/user/training-experiments/{experimentId}/comparison'),
    ('PATCH', '/api/v1/repositories/{repositoryId}'),
    ('PATCH', '/api/v1/user/profile'),
    ('POST', '/api/admin/curation/derive'),
    ('POST', '/api/admin/curation/preview'),
    ('POST', '/api/user/login'),
    ('POST', '/api/user/logout'),
    ('POST', '/api/user/password'),
    ('POST', '/api/user/register'),
    ('POST', '/api/v1/pr-snapshots/{snapshotId}/candidates'),
    ('POST', '/api/v1/research/line-model/score'),
    ('POST', '/api/v1/training-experiments'),
    ('POST', '/api/v1/user/dataset-builds'),
    ('POST', '/api/v1/user/dataset-builds/{taskId}/cancel'),
    ('POST', '/api/v1/user/dataset-builds/{taskId}/retry'),
    ('POST', '/api/v1/user/dataset-imports'),
    ('POST', '/api/v1/user/datasets/import-zip'),
    ('POST', '/api/v1/user/datasets/import'),
    ('POST', '/api/v1/user/datasets/{version}/curation/derive'),
    ('POST', '/api/v1/user/datasets/{version}/curation/preview'),
    ('POST', '/api/v1/user/github/link'),
    ('POST', '/api/v1/user/training-experiments'),
    ('POST', '/api/v1/user/training-experiments/{experimentId}/register'),
    ('POST', '/api/v1/user/training-tasks/{taskId}/cancel'),
    ('POST', '/api/v1/user/training-tasks/{taskId}/retry'),
    ('PUT', '/api/admin/datasets/{datasetVersion}/sharing'),
}


def test_all_remaining_operations_are_strict_documented_and_allowlist_empty():
    data = document()
    for method, path in REMAINING:
        operation = data['paths'][path][method.lower()]
        assert operation['operationId']
        assert 'responses' in operation and operation['responses']
        assert 'security' in operation
    allowlist = (ROOT / 'docs' / 'api' / 'openapi-undocumented.txt').read_text(encoding='utf-8')
    entries = [line for line in allowlist.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    assert entries == []
    operations = [operation for item in data['paths'].values() for method, operation in item.items()
                  if method in {'get', 'post', 'put', 'patch', 'delete'}]
    identities = [item['operationId'] for item in operations]
    assert len(identities) == len(set(identities)) == 199
    strict = [
        'UserSessionState', 'UserProfile', 'UserModel', 'TrainingExperiment',
        'TrainingExperimentComparison', 'TrainingExperimentCreate', 'DatasetImportTask',
        'UserDatasetBuildTaskCreate', 'UserDatasetBuildTaskView', 'CurationPreview',
        'CurationRecipe', 'CurationDerived', 'CurationCompare', 'ResearchLineModelMetadata',
        'ResearchLineModelScore', 'PRCandidates', 'PRCandidateAnalyzeRequest',
        'RepositoryProjectView', 'RepositorySyncHistory', 'DatasetSharingUpdate',
        'SplitPreview', 'TrainingTaskView', 'UserDatasetRows', 'ProjectAnalysisDataset',
    ]
    for name in strict:
        schema = schema_by_name(name)
        assert schema.get('additionalProperties') is False, name
        component_validator({'$ref': f'#/components/schemas/{name}'})


def test_request_contracts_reject_unknown_fields_and_invalid_values():
    cases = [
        ('UserRegisterInput', {'username': 'reader', 'password': 'short'}),
        ('UserRegisterInput', {'username': 'reader', 'password': 'long-enough', 'extra': 1}),
        ('UserProfileUpdate', {'displayName': 'x' * 41}),
        ('UserProfileUpdate', {'displayName': 'ok', 'extra': True}),
        ('TrainingExperimentCreate', {'datasetVersion': 'v', 'methods': []}),
        ('TrainingExperimentCreate', {'datasetVersion': 'v',
                                      'methods': [{'method': 'not-a-method'}]}),
        ('TrainingExperimentCreate', {'datasetVersion': 'v', 'unknown': True,
                                      'methods': [{'method': 'mlp-v1'}]}),
        ('TrainingExperimentCreate', {'datasetVersion': 'v',
                                      'methods': [{'method': 'mlp-v1', 'params': [1]}]}),
        ('PRCandidateAnalyzeRequest', {'side': 'middle'}),
        ('PRCandidateAnalyzeRequest', {'paths': [1]}),
        ('PRCandidateAnalyzeRequest', {'paths': ['a.py'], 'notes': 'x'}),
        ('ResearchLineScoreRequest', {'code': '', 'language': 'java'}),
        ('CurationRecipe', {'version': 1, 'rules': []}),
        ('CurationRecipe', {'version': 1, 'rules': [{'id': 'unknown'}]}),
        ('CurationRule', {'id': 'keep-range', 'field': 'la'}),
        ('CurationRule', {'id': 'keep-date', 'start': '2024-1-1'}),
        ('RepositoryRenameRequest', {'displayName': ''}),
        ('DatasetSharingUpdate', {'shared': 'yes'}),
    ]
    for name, value in cases:
        assert not component_validator(schema_by_name(name)).is_valid(value), (name, value)
    assert component_validator(schema_by_name('UserRegisterInput')).is_valid(
        {'username': 'reader', 'password': 'long-enough'})
    assert component_validator(schema_by_name('DatasetSharingUpdate')).is_valid({'shared': True})
    assert component_validator(schema_by_name('TrainingExperimentMethod')).is_valid(
        {'method': 'jitline-user-train-v1', 'params': None})


def _pr_request(pr, files):
    def request(path):
        if '/contents/' in path:
            return {'type': 'file', 'encoding': 'base64', 'size': 4,
                    'content': base64.b64encode(b'try:\n    pass\nexcept:\n    pass\n').decode()}
        if '/files?' in path:
            return deepcopy(files)
        if '/commits?' in path:
            return [{'sha': pr['head']['sha'], 'commit': {'message': 'handle expiry'}}]
        if '/pulls?' in path:
            return [deepcopy(pr)]
        if path == '/repos/example/project':
            return deepcopy(pr['base']['repo'])
        return deepcopy(pr)
    return request


def _insert_synthetic_model(storage: CatalogStorage, username: str = 'alice') -> str:
    model_id = '11111111-1111-4111-8111-111111111111'
    run_id = '22222222-2222-4222-8222-222222222222'
    payload = {
        'modelId': model_id, 'runId': run_id, 'datasetId': 'ds', 'artifactRunId': 'a' * 64,
        'artifactDatasetVersion': 'd', 'artifactModelId': 'logistic-regression-l2-v1',
        'name': '逻辑回归 · L2', 'method': 'logistic-regression-l2-v1', 'parameters': None,
        'ownerUserId': username, 'sha256': 'b' * 64, 'featureSchemaVersion': 'kamei14-git-v2',
        'featureSchema': {}, 'jsonPredictionSupported': True, 'trainingEnvironment': {},
        'verificationEnvironment': {}, 'reproducibility': {}, 'origin': 'local',
        'releaseStatus': 'qualified', 'releaseReportId': None, 'defaultCandidate': False,
        'releaseError': None, 'lifecycleState': 'released', 'lifecycleLabel': '已发布',
    }
    with storage.connection(write=True) as db:
        db.execute('INSERT INTO dataset_version(id,artifact_version,source_json) VALUES (?,?,?)',
                   ('ds', 'd', '{}'))
        db.execute('INSERT INTO experiment_run(id,artifact_run_id,dataset_id,config_json,schema_json) '
                   'VALUES (?,?,?,?,?)', (run_id, 'a' * 64, 'ds', '{}', '{}'))
        db.execute('INSERT INTO run_location(id,run_id,relative_key,manifest_json,summary_json,'
                   'verification_json,verified_at) VALUES (?,?,?,?,?,?,?)',
                   ('loc', run_id, 'tmpmodel', '{}', '{}', '{}', '2026-01-01'))
        db.execute('INSERT INTO model_version(id,run_id,preferred_location_id,state,error_code,'
                   'payload_json,owner_user_id,lifecycle_state) VALUES (?,?,?,?,?,?,?,?)',
                   (model_id, run_id, 'loc', 'ready', None, json.dumps(payload, ensure_ascii=False),
                    username, 'released'))
    return model_id


def test_auth_profile_health_models_repository_line_and_pr_contracts(tmp_path, monkeypatch):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    dataset_root = tmp_path / 'datasets'
    register_seed_dataset(dataset_root)
    app = create_app(tmp_path / 'missing', database=storage.path,
                     artifact_root=tmp_path / 'artifacts', dataset_root=dataset_root)
    with TestClient(app) as client:
        health = validate_response(client.get('/api/health'), '/api/health')
        assert health == {'status': 'ok'}
        assert validate_response(client.get('/api/user/session'), '/api/user/session') == {
            'authenticated': False, 'username': None}
        created = validate_response(client.post('/api/user/register', json={
            'username': 'alice', 'password': 'alice-password'}), '/api/user/register', 'post', 201)
        assert created == {'authenticated': True, 'username': 'alice'}
        assert 'jit_user_session' in client.cookies
        assert validate_response(client.get('/api/user/session'), '/api/user/session')['authenticated'] is True
        model_id = _insert_synthetic_model(storage, 'alice')
        validate_response(client.post('/api/user/logout'), '/api/user/logout', 'post', 204)
        validate_response(client.get('/api/v1/user/profile'), '/api/v1/user/profile', status=401)
        validate_response(client.post('/api/user/login', json={
            'username': 'alice', 'password': 'wrong-password'}), '/api/user/login', 'post', 401)
        validate_response(client.post('/api/user/login', json={
            'username': 'alice', 'password': 'alice-password'}), '/api/user/login', 'post', 200)
        profile = validate_response(client.get('/api/v1/user/profile'), '/api/v1/user/profile')
        assert profile['username'] == 'alice' and profile['datasetCount'] == 0
        updated = validate_response(client.patch('/api/v1/user/profile', json={
            'displayName': ' 审阅者 '}), '/api/v1/user/profile', 'patch')
        assert updated['displayName'] == '审阅者'
        validate_response(client.patch('/api/v1/user/profile', json={'displayName': 'x' * 41}),
                          '/api/v1/user/profile', 'patch', 422)
        validate_response(client.post('/api/user/password', json={
            'currentPassword': 'alice-password', 'newPassword': 'new-alice-password'}),
            '/api/user/password', 'post', 200)
        validate_response(client.post('/api/user/password', json={
            'currentPassword': 'bad-password', 'newPassword': 'another-password'}),
            '/api/user/password', 'post', 401)

        models = validate_response(client.get('/api/v1/user/models'), '/api/v1/user/models')
        assert [item['modelId'] for item in models['models']] == [model_id]
        model = models['models'][0]
        assert model['mine'] is True and model['usage']['kind'] == 'trainable'
        assert model['interface']['input'] == 'commit-features'
        assert model['calibrationEligibility']['code'] == 'CALIBRATION_UNAVAILABLE'

        # GitHub link: service token missing, service error, and success.
        from jit_baseline.services import user_api
        monkeypatch.setattr(user_api, 'github_token', lambda: None)
        validate_response(client.post('/api/v1/user/github/link'), '/api/v1/user/github/link', 'post', 409)
        monkeypatch.setattr(user_api, 'github_token', lambda: 'server-token')
        monkeypatch.setattr(user_api, 'github_request', lambda path: {'login': 'octocat'})
        linked = validate_response(client.post('/api/v1/user/github/link'),
                                   '/api/v1/user/github/link', 'post', 200)
        assert linked == {'connected': True, 'login': 'octocat'}
        assert validate_response(client.get('/api/v1/user/profile'),
                                 '/api/v1/user/profile')['github'] == {
            'connected': True, 'login': 'octocat'}
        def failing(path):
            raise BaselineError('PR_SOURCE_UNAVAILABLE', 'fixture failure')
        monkeypatch.setattr(user_api, 'github_request', failing)
        validate_response(client.post('/api/v1/user/github/link'), '/api/v1/user/github/link', 'post', 502)

        # Read-only line research model and scoring.
        meta = validate_response(client.get('/api/v1/research/line-model'), '/api/v1/research/line-model')
        assert meta['identity']['id'] == 'line-model-v1'
        validate_response(client.get('/api/v1/research/line-model', params={'language': 'java'}),
                          '/api/v1/research/line-model')
        validate_response(client.get('/api/v1/research/line-model', params={'language': 'python'}),
                          '/api/v1/research/line-model', status=422)
        score = validate_response(client.post('/api/v1/research/line-model/score', json={
            'code': 'const value = 1\n', 'language': 'typescript'}),
            '/api/v1/research/line-model/score', 'post')
        assert score['count'] == 1 and score['contributionUnit'] == 'logit'
        validate_response(client.post('/api/v1/research/line-model/score', json={
            'code': '   \n', 'language': 'javascript'}),
            '/api/v1/research/line-model/score', 'post', 422)

        # Project creation, rename/view selection, history, deletions.
        repository = validate_response(client.post('/api/v1/repositories', json={
            'repositoryUrl': 'https://github.com/example/demo', 'autoUpdate': False}),
            '/api/v1/repositories', 'post', 201)
        repo_id = repository['repositoryId']
        assert validate_response(client.patch(f'/api/v1/repositories/{repo_id}', json={
            'displayName': ' 演示项目 '}), '/api/v1/repositories/{repositoryId}', 'patch')['displayName'] == '演示项目'
        validate_response(client.patch(f'/api/v1/repositories/{repo_id}', json={'displayName': ' '}),
                          '/api/v1/repositories/{repositoryId}', 'patch', 422)
        sync_id = '33333333-3333-4333-8333-333333333333'
        now = '2026-01-01T00:00:00+00:00'
        service = app.state.sync
        service.sync.create({'id': sync_id, 'repository_url': 'https://github.com/example/demo',
                             'repository_id': repo_id, 'branch': 'main',
                             'requested_strategy': 'auto', 'status': 'completed',
                             'stage': 'completed', 'created_at': now, 'updated_at': now,
                             'dataset_version': 'data-sync-one'})
        service.sync.repository_update(repo_id, latest_sync_id=sync_id, latest_sync_at=now)
        history = validate_response(client.get(f'/api/v1/repositories/{repo_id}/syncs'),
                                    '/api/v1/repositories/{repositoryId}/syncs')
        assert history['repositoryId'] == repo_id and history['total'] == 1
        selected = validate_response(client.patch(f'/api/v1/repositories/{repo_id}', json={
            'viewSyncId': sync_id}), '/api/v1/repositories/{repositoryId}', 'patch')
        assert selected['viewSyncId'] == sync_id and selected['latestSync']['syncId'] == sync_id
        validate_response(client.patch(f'/api/v1/repositories/{repo_id}', json={
            'viewSyncId': '99999999-9999-4999-8999-999999999999'}),
            '/api/v1/repositories/{repositoryId}', 'patch', 404)
        validate_response(client.delete(f'/api/v1/repository-syncs/{sync_id}'),
                          '/api/v1/repository-syncs/{syncId}', 'delete', 204)
        validate_response(client.delete(f'/api/v1/repositories/{repo_id}'),
                          '/api/v1/repositories/{repositoryId}', 'delete', 204)
        validate_response(client.delete('/api/v1/repositories/missing'),
                          '/api/v1/repositories/{repositoryId}', 'delete', 404)

        # Fixed PR snapshot static rules.
        pr = {'number': 12, 'title': 'Reset token', 'body': 'Body', 'state': 'open',
              'merged': False, 'user': {'login': 'author'}, 'updated_at': '2026-10-26T00:00:00Z',
              'base': {'sha': 'a' * 40, 'ref': 'main', 'repo': {'full_name': 'example/project'}},
              'head': {'sha': 'b' * 40, 'ref': 'token', 'repo': {'full_name': 'example/project'}},
              'changed_files': 1, 'commits': 1}
        files = [{'filename': 'src/token.py', 'sha': 'c' * 40, 'status': 'modified',
                  'additions': 1, 'deletions': 1, 'patch': '@@ -1 +1 @@\n-old\n+new'}]
        app.state.pr_review.request = _pr_request(pr, files)
        refreshed = client.post('/api/v1/pr-sources/example/project/12/refresh', json={})
        assert refreshed.status_code == 200, refreshed.text
        snapshot_id = refreshed.json()['snapshot']['snapshotId']
        empty = validate_response(client.get(f'/api/v1/pr-snapshots/{snapshot_id}/candidates'),
                                  '/api/v1/pr-snapshots/{snapshotId}/candidates')
        assert empty['coverage'] is None and empty['candidates'] == []
        analyzed = validate_response(client.post(f'/api/v1/pr-snapshots/{snapshot_id}/candidates',
                                                 json={'paths': ['src/token.py'], 'side': 'head'}),
                                     '/api/v1/pr-snapshots/{snapshotId}/candidates', 'post')
        assert analyzed['coverage']['side'] == 'head'
        assert analyzed['candidates'][0]['path'] == 'src/token.py'
        stored = validate_response(client.get(f'/api/v1/pr-snapshots/{snapshot_id}/candidates'),
                                   '/api/v1/pr-snapshots/{snapshotId}/candidates')
        assert stored['candidates'][0]['ruleId'] == analyzed['candidates'][0]['ruleId']
        validate_response(client.post(f'/api/v1/pr-snapshots/{snapshot_id}/candidates',
                                      json={'side': 'middle'}),
                          '/api/v1/pr-snapshots/{snapshotId}/candidates', 'post', 422)
        validate_response(client.get('/api/v1/pr-snapshots/missing/candidates'),
                          '/api/v1/pr-snapshots/{snapshotId}/candidates', status=404)
