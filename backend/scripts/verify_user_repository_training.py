"""用隔离账户和服务验证 Git 数据构建、训练、登记和分支分析。"""
import argparse
import json
import os
import secrets
import shutil
import time
from pathlib import Path

from fastapi.testclient import TestClient

from jit_baseline.api.app import create_app
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.config import BACKEND

def get(response):
    if not response.is_success:
        raise RuntimeError(f'{response.status_code} {response.json()}')
    return response.json()


def wait(client, path, active, timeout=600):
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        entry = get(client.get(path))
        if entry['status'] not in active:
            return entry, round(time.monotonic() - start, 2)
        time.sleep(2)
    raise TimeoutError(path)


def register(client, name):
    get(client.post('/api/user/register', json={'username': name, 'password': secrets.token_urlsafe(22)}))


def verify(client, app, args, work):
    register(client, 'repo-train-owner')
    other = TestClient(app)
    register(other, 'repo-train-other')
    repo = args.repository
    branch = args.revision
    built = get(client.post('/api/v1/user/dataset-builds', json=dict(repositoryUrl=repo, branch=branch,
                        since=args.sample_since, until=args.sample_until, commitLimit=5000)))
    built_url = '/api/v1/user/dataset-builds/' + built['taskId']
    built, build_seconds = wait(client, built_url, ('queued', 'collecting', 'registering', 'running'))
    print('构建', built['taskId'], built['status'], built['quality'], flush=True)
    assert built['status'] == 'completed', built
    assert other.get(built_url).status_code in (403, 404)
    version = built['datasetVersion']
    training = get(client.post('/api/v1/user/training-experiments', json=dict(datasetVersion=version,
                         methods=[{'method': 'logistic-regression-l2-v1'}, {'method': 'decision-tree-v1'}],
                         splitPreset='temporal-70-15-15')))
    training_url = '/api/v1/user/training-experiments/' + training['experimentId']
    training, train_seconds = wait(client, training_url, ('queued', 'running'))
    print('训练', training['status'], [(t['status'], t.get('error')) for t in training['tasks']], flush=True)
    assert training['status'] in ('succeeded', 'partial'), training
    assert other.get(training_url).status_code in (403, 404)
    task = next(item for item in training['tasks'] if item.get('status') == 'succeeded')
    comparison = get(client.get(training_url + '/comparison'))
    registered = get(client.post(training_url + '/tasks/' + task['taskId'] + '/register', json={}))
    model_id = registered['modelId']
    assert any(model['modelId'] == model_id for model in get(client.get('/api/v1/repository-models'))['models'])
    assert all(model['modelId'] != model_id for model in get(other.get('/api/v1/repository-models'))['models'])
    project = get(client.post('/api/v1/repositories', json={'repositoryUrl': repo, 'branch': branch}))
    request = dict(repositoryUrl=repo, branch=branch, strategy='generic-model', modelId=model_id,
                   since=args.score_since, until=args.score_until, commitLimit=75)
    assert other.post('/api/v1/repository-syncs', json=request).status_code == 403
    result = get(client.post('/api/v1/repository-syncs', json=request))
    sync, sync_seconds = wait(client, '/api/v1/repository-syncs/' + result['syncId'],
                              ('queued', 'collecting', 'scoring', 'registering', 'training'))
    assert sync['status'] == 'completed' and sync['modelId'] == model_id, sync
    models = get(client.get('/api/v1/user/models'))
    (work / 'verification.json').write_text(json.dumps(dict(revision=branch,
        dataset=built, buildSeconds=build_seconds, training=training, trainSeconds=train_seconds,
        comparison=comparison, model=registered, models=models, project=project, analysis=sync,
        analysisSeconds=sync_seconds, isolationChecked=True), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('完成', model_id, sync['syncId'], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--sample-since', required=True)
    parser.add_argument('--sample-until', required=True)
    parser.add_argument('--score-since', required=True)
    parser.add_argument('--score-until', required=True)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    dataset_root = work / 'datasets'
    shutil.copytree(BACKEND / 'data/datasets/openstack-six-v1', dataset_root / 'openstack-six-v1')
    if Path(args.repository).is_dir():
        args.repository = Path(args.repository).resolve().as_posix()
        os.environ['JIT_SYNC_ALLOW_LOCAL'] = '1'
    os.environ['JIT_REPO_CACHE_DIR'] = str(work / 'git')
    database = work / 'catalog.sqlite3'
    CatalogStorage(database).initialize()
    app = create_app(database=database, artifact_root=work / 'artifacts', dataset_root=dataset_root)
    with TestClient(app) as client:
        verify(client, app, args, work)


if __name__ == '__main__':
    main()
