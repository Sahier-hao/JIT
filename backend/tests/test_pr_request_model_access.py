"""用独立会话检查 PR 重试时的模型绑定和可见结果。"""

import json
import shutil
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_artifacts import real_run as real_run
from test_model_policy import tree_run as tree_run
from test_pr_updates import env as env

from jit_baseline.api import create_app
from jit_baseline.catalog_storage import utc_now


@pytest.fixture
def pr_api(env, monkeypatch, tmp_path, real_run, tree_run):
    env.github.add()
    repository_id = env.repository()
    artifact_root = tmp_path / 'artifacts'
    shutil.copytree(real_run, artifact_root / 'personal')
    shutil.copytree(tree_run, artifact_root / 'public')
    app = create_app(database=env.watcher.storage.path, artifact_root=artifact_root, sync_service=env.service)
    app.state.pr_review.request = env.github
    app.state.pr_updates.executor.shutdown(wait=True)
    app.state.pr_updates.executor = env.worker
    with TestClient(app) as owner:
        other = TestClient(app)
        try:
            for connection, name in ((owner, 'owner-test'), (other, 'other-test')):
                assert connection.post('/api/user/register', json={
                    'username': name, 'password': 'disposable-password',
                }).status_code == 201
            catalog = app.state.catalog
            personal = catalog.register_key('personal', owner_user_id='owner-test')['model']['modelId']
            shared = catalog.register_key('public')['model']['modelId']
            catalog.set_shared(shared, True, 'test-admin')
            catalog.update_policy(personal, {'isDefault': True})
            monkeypatch.setattr(env.service.catalog, 'default_model_id', catalog.default_model_id)
            yield env, owner, other, f'/api/v1/repositories/{repository_id}', repository_id, personal, shared, catalog
        finally:
            other.close()


def test_private_branch_results_are_filtered_before_pagination_and_projection(pr_api):
    env, owner, other, project, repository_id, personal, shared, catalog = pr_api
    sync = env.service.sync

    def save(model_id, when, *, failed=False):
        sync_id = str(uuid4())
        commit_id = ('c' if model_id == personal else 'a') * 40
        sync.create(dict(id=sync_id, repository_id=repository_id, repository_url='https://github.com/example/repo',
                         branch='main', commit_limit=500, requested_strategy='generic-model',
                         resolved_model_id=model_id, status='scoring', stage='scoring',
                         created_at=when, updated_at=utc_now()), publish=True)
        if failed:
            sync.finish(sync_id, 'failed', 'SYNC_TIMEOUT', '测试超时')
        else:
            sync.complete(sync_id, repository_id, [dict(id=commit_id, epoch=int(datetime(2026, 1, 10,
                          tzinfo=timezone.utc).timestamp()), risk=.7 if model_id == personal else .1,
                          addedLines=3, deletedLines=0, files=1, features={'la': 3}, label=0)],
                          head_commit=commit_id, dataset_version='saved-dataset', run_id='saved-run',
                          model_id=model_id, feature_schema_version='kamei14-git-v2', analysis_branch='main')
        return sync_id, commit_id

    public, public_commit = save(shared, '2026-01-01T00:00:00Z')
    private, private_commit = save(personal, '2026-01-02T00:00:00Z')
    failed, _ = save(personal, '2026-01-03T00:00:00Z', failed=True)
    assert owner.get(project).json()['viewSyncId'] == private
    summary = other.get(project).json()
    assert summary['viewSyncId'] == summary['latestSyncId'] == public
    assert summary['headCommit'] == public_commit and summary['modelId'] == shared
    listed = next(row for row in other.get('/api/v1/repositories').json()['repositories']
                  if row['repositoryId'] == repository_id)
    assert listed['viewSyncId'] == public and listed['distribution']['high'] == 0
    for path, key in ((project + '/syncs', 'syncs'), ('/api/v1/repository-syncs', 'syncs')):
        first = other.get(path, params={'limit': 1}).json()
        assert first['total'] == 1 and first[key][0]['syncId'] == public
        assert other.get(path, params={'limit': 1, 'offset': 1}).json()[key] == []
    assert other.get(project + '/commits').json()['commits'][0]['commitId'] == public_commit
    assert other.get(project + '/summary').json()['high'] == 0
    assert other.get(project + '/events').json()['total'] == 1

    job = f'/api/v1/repository-syncs/{private}'
    analysis = f'{project}/analyses/{private}/dataset'
    commit = f'{project}/commits/{private_commit}'
    window = {'start': '2026-01-01', 'end': '2026-02-01'}
    view = owner.post(project + '/trend-views', json=dict(window, sourceSyncId=private)).json()
    trend = f'{project}/trend-views/{view["viewId"]}'
    assert [row['modelId'] for row in other.get(project + '/trend-groups').json()['groups']] == [shared]
    for path, params in (
        (job, {}), (f'/api/v1/repository-syncs/{failed}', {}), (job + '/commits', {}),
        (job + f'/commits/{private_commit}', {}), (project, {'viewSyncId': private}),
        (project + '/summary', {'viewSyncId': private}), (project + '/commits', {'viewSyncId': private}),
        (commit, {'viewSyncId': private}), (commit + '/explanation', {'viewSyncId': private}),
        (commit + '/explanations', {'viewSyncId': private}), (commit + '/explanation-methods', {'viewSyncId': private}),
        (commit + '/review-suggestions', {'viewSyncId': private}),
        (analysis, {}), (analysis + '/export/zip', {}), (analysis + '/export/xlsx', {}),
        (project + '/comparison', {'baseSyncId': public, 'targetSyncId': private}), (trend, {}), (trend + '/commits', {}),
    ):
        denied = other.get(path, params=params)
        assert denied.status_code == 403, (path, denied.text)
        assert denied.json()['error']['code'] == 'MODEL_FORBIDDEN'
    owner_suggestions = owner.get(commit + '/review-suggestions', params={'viewSyncId': private})
    assert owner_suggestions.status_code == 200
    assert owner_suggestions.headers['Cache-Control'] == 'no-store'
    assert owner_suggestions.json()['explanation']['status'] == 'not-generated'
    assert owner_suggestions.json()['suggestions'] == []
    assert other.post(project + '/trend-views', json=dict(window, sourceSyncId=private)).status_code == 403
    assert other.post(commit + '/explanation', params={'viewSyncId': private}).status_code == 403
    assert other.post(job + '/cancel').status_code == 403
    assert other.patch(project, json={'viewSyncId': private}).status_code == 403
    assert other.delete(job).status_code == 403
    assert other.delete(project).status_code == 403
    assert other.post('/api/v1/user/prediction-batches/single', json={
        'modelId': shared, 'source': {'kind': 'project', 'repositoryId': repository_id,
                                    'syncId': private, 'commitId': private_commit},
    }).status_code == 403

    catalog.set_shared(personal, True, 'test-admin')
    assert other.get(job).status_code == 200
    assert other.get(trend).status_code == 200
    catalog.set_shared(personal, False, 'test-admin')
    assert other.get(trend).status_code == 403
    assert owner.get(trend).status_code == 200
    assert owner.get(project).json()['viewSyncId'] == private


@pytest.mark.parametrize('status', ['renamed', 'copied', 'modified'])
def test_pr_suggestions_map_only_confirmed_renames(pr_api, status):
    env, owner, other, project, _, personal, _, _ = pr_api
    old, new = 'src/Old.java', 'src/Current.java'

    def remote(path):
        response = env.github(path)
        if '/files?' in path:
            response[0].update(filename=new, previous_filename=old, status=status)
        return response

    owner.app.state.pr_review.request = remote
    started = owner.post(project + '/pull-requests/1/analyze', json={'modelId': personal})
    assert started.status_code == 200
    job = started.json()['analyses'][0]['sync']
    env.complete(job)
    commit_id = env.review.get(job['sourceSnapshotId'])['headSha']
    env.service.sync.write_commits(job['syncId'], [
        dict(id=commit_id, epoch=1793232000, risk=.3, addedLines=1, deletedLines=1,
             files=1, features={}, filePaths=[old], label=0),
    ])
    endpoint = f"{project}/commits/{commit_id}/review-suggestions"
    query = {'viewSyncId': job['syncId'], 'path': new}
    assert other.get(endpoint, params=query).status_code == 403
    result = owner.get(endpoint, params=query)
    analyses = owner.get(f"/api/v1/pr-snapshots/{job['sourceSnapshotId']}/analyses").json()
    paths = analyses['analyses'][0]['scores'][0]['files']
    if status == 'renamed':
        assert paths == [new]
        assert result.status_code == 200
        assert result.json()['path'] == result.json()['defectTypes']['path'] == new
    else:
        assert paths == []
        assert result.status_code == 422
        assert result.json()['error']['code'] == 'INPUT_INVALID'


def test_project_and_snapshot_retry_reuse_original_model_and_filter_results(pr_api):
    env, owner, other, project, _, personal, shared, catalog = pr_api
    url = f'{project}/pull-requests/1/analyze'
    initial = owner.post(url, json={'modelId': personal})
    assert initial.status_code == 200
    job = initial.json()['analyses'][0]['sync']
    env.fail(job)
    catalog.update_policy(shared, {'isDefault': True})
    retry = owner.post(url, json={'retry': True})
    assert retry.status_code == 200
    retried = next(entry['sync'] for entry in retry.json()['analyses'] if entry['sync']['syncId'] != job['syncId'])
    assert retried['resolvedModelId'] == personal
    assert retried['sourceSnapshotId'] == job['sourceSnapshotId']
    snapshot_url = f"/api/v1/pr-snapshots/{job['sourceSnapshotId']}/analyses"
    repeat = owner.post(snapshot_url, json={'retry': True})
    assert repeat.status_code == 200
    assert {entry['sync']['syncId'] for entry in repeat.json()['analyses']} == {job['syncId'], retried['syncId']}

    assert other.post(url, json={'retry': True}).status_code == 403
    sync_list = '/api/v1/repository-syncs'
    sync_url = f"{sync_list}/{job['syncId']}"
    assert owner.get(sync_url).status_code == 200
    assert owner.get(sync_list).json()['total'] == 2
    assert other.get(sync_list).json()['total'] == 0
    assert other.get(sync_url).status_code == 403
    assert other.get(f'{sync_url}/commits').status_code == 403
    assert other.post(f'{sync_url}/cancel').status_code == 403
    assert other.delete(sync_url).status_code == 403
    assert other.get(f"{project}?viewSyncId={job['syncId']}").status_code == 403
    with env.watcher.storage.connection(write=True) as db:
        env.watcher._event(db, job['repositoryId'], 'pr-analysis-failed', 'private-failure',
                           '分析失败', '此事件来自个人模型', number=1, snapshot_id=job['sourceSnapshotId'],
                           sync_id=job['syncId'], model_id=personal)
    assert owner.get(f'{project}/events').json()['total'] == 1
    assert other.get(f'{project}/events').json()['total'] == 0
    owner_list = owner.post(f'{project}/pull-requests/refresh')
    assert owner_list.status_code == 200
    assert owner_list.json()['pullRequests'][0]['modelId'] == personal
    other_list = other.get(f'{project}/pull-requests').json()['pullRequests'][0]
    assert all(other_list.get(key) is None for key in ('modelId', 'syncId', 'maxRisk'))
    normal = other.post(url, json={})
    assert normal.status_code == 200
    visible = normal.json()['analyses']
    assert [entry['sync']['resolvedModelId'] for entry in visible] == [shared]
    assert other.get(snapshot_url).json()['analyses'] == visible
    env.complete(retried)
    env.service.sync.update(retried['syncId'], run_id='saved-test-run')
    catalog.update_policy(personal, {'enabled': False})
    history = next(entry for entry in owner.get(snapshot_url).json()['analyses'] if entry['sync']['syncId'] == retried['syncId'])
    assert history['sync']['modelId'] == personal and history['scores']
    for kind in ('report', 'bundle'):
        export = f"{snapshot_url}/{retried['syncId']}/export/{kind}"
        downloaded = owner.get(export)
        assert downloaded.status_code == 200
        assert downloaded.headers['cache-control'] == 'no-store'
        assert 'attachment' in downloaded.headers['content-disposition']
        assert downloaded.json()['model']['modelId'] == personal
        assert downloaded.json()['commits'][0]['risk'] == history['scores'][0]['risk']
        assert downloaded.json()['personalDataIncluded'] is False
        denied = other.get(export)
        assert denied.status_code == 403
        assert denied.json()['error']['code'] == 'MODEL_FORBIDDEN'
        assert 'content-disposition' not in denied.headers
        catalog.set_shared(personal, True, 'test-admin')
        assert other.get(export).status_code == 200
        catalog.set_shared(personal, False, 'test-admin')
        assert other.get(export).status_code == 403
    assert owner.get(f"{snapshot_url}/{job['syncId']}/export/report").status_code == 409


def test_pr_line_ranking_respects_private_model_visibility(pr_api):
    env, owner, other, project, _, personal, _, catalog = pr_api
    started = owner.post(f'{project}/pull-requests/1/analyze', json={'modelId': personal})
    assert started.status_code == 200
    job = started.json()['analyses'][0]['sync']
    env.complete(job)
    snapshot = env.review.get(job['sourceSnapshotId'])
    head = snapshot['headSha']
    model = catalog.identity(personal)
    evidence = {
        'schema': 'pr-model-evidence-v1', 'snapshotId': snapshot['snapshotId'],
        'baseSha': snapshot['baseSha'], 'headSha': head, 'syncId': job['syncId'],
        'model': {key: model.get(key) for key in ('modelId', 'name', 'method', 'sha256', 'releaseState')},
        'commits': [{'commitId': head, 'lines': [
            {'path': 'src/app.py', 'side': 'head', 'headLine': 1, 'revision': head,
             'score': 0.6, 'text': 'new'},
        ]}],
    }
    with env.watcher.storage.connection(write=True) as db:
        db.execute('INSERT INTO pr_model_evidence(sync_id,payload_json) VALUES (?,?)',
                   (job['syncId'], json.dumps(evidence)))
    url = f"/api/v1/pr-snapshots/{snapshot['snapshotId']}/line-ranking"
    params = {'syncId': job['syncId']}
    denied = other.get(url, params=params)
    assert denied.status_code == 403 and denied.json()['error']['code'] == 'MODEL_FORBIDDEN'
    allowed = owner.get(url, params=params)
    assert allowed.status_code == 200 and allowed.json()['model']['modelId'] == personal
    assert allowed.json()['population']['scoredLines'] == 1
    assert allowed.headers['cache-control'] == 'no-store'
    catalog.set_shared(personal, True, 'test-admin')
    assert other.get(url, params=params).json() == allowed.json()
    catalog.set_shared(personal, False, 'test-admin')
    assert other.get(url, params=params).status_code == 403
    assert owner.get(url, params=params).json() == allowed.json()


def test_retry_batch_authorizes_original_model_before_creating_tasks(pr_api, monkeypatch):
    env, owner, other, project, repository_id, personal, _, catalog = pr_api
    assert other.post(f'{project}/pull-requests/1/analyze', json={'retry': True}).status_code == 409
    # 模拟 API 接入时读不到默认值，而批次准入时默认值指向个人模型。
    monkeypatch.setattr(catalog, 'default_model_id', lambda: None)
    monkeypatch.setattr(env.service.catalog, 'default_model_id', lambda: personal)
    assert other.post(f'{project}/pull-requests/analyze', json={}).status_code == 403
    assert owner.get(f'{project}/pull-request-batches/latest').json() is None
    submitted = owner.post(f'{project}/pull-requests/analyze', json={'modelId': personal})
    assert submitted.status_code == 202
    batch_id = submitted.json()['batchId']
    batch_url = f'{project}/pull-request-batches/{batch_id}'
    assert other.get(f'{project}/pull-request-batches/latest').json() is None
    assert other.get(batch_url).status_code == 403
    assert other.post(f'{batch_url}/cancel').status_code == 403
    assert owner.get(batch_url).status_code == 200
    env.worker.run()
    env.fail(env.jobs(repository_id)[0])
    url = f'{batch_url}/retry'
    denied = other.post(url)
    assert denied.status_code == 403 and denied.json()['error']['code'] == 'MODEL_FORBIDDEN'
    with env.watcher.storage.connection() as db:
        assert db.execute('SELECT COUNT(*) FROM pr_batch').fetchone()[0] == 1
    retried = owner.post(url)
    assert retried.status_code == 202
    assert retried.json()['modelId'] == personal and retried.json()['retryOf'] == batch_id


def test_project_tracking_protects_a_fixed_personal_model(pr_api):
    _, owner, other, project, _, personal, _, _ = pr_api
    url = f'{project}/pr-tracking'
    selection = {'enabled': True, 'modelId': personal, 'confirmExisting': True}
    assert other.patch(url, json=selection).status_code == 403
    configured = owner.patch(url, json=selection)
    assert configured.status_code == 200 and configured.json()['modelId'] == personal
    assert other.get(url).status_code == 403
    assert other.patch(url, json={'enabled': False}).status_code == 403
    assert other.post(f'{url}/check').status_code == 403
    assert owner.get(url).json()['enabled'] is True
