"""User-owned text dataset, research training, registration, PR inference and restore.

Usage (from repository root):
  PYTHONPATH=backend backend/.venv/Scripts/python.exe backend/scripts/verify_user_research_training.py

The script builds a Flask dataset with text, trains JITLine and DeepJIT message models,
registers them, analyzes a fixed PR, checks account isolation and a backup restore. It
writes results.json under .cache/jit-upgrade/round7/research; credentials are not written.
"""
from __future__ import annotations

import json
import os
import sqlite3
import secrets
import shutil
import time
from pathlib import Path

from fastapi.testclient import TestClient

from jit_baseline.api.app import create_app
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.research.methods import DEEPJIT_METHOD, JITLINE_METHOD

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / '.cache/jit-upgrade/round7/research'
CACHE = ROOT / 'backend/.cache/repositories'
RUNNING = ('queued', 'collecting', 'registering', 'running', 'training', 'scoring')


def read(response):
    if not response.is_success:
        raise RuntimeError(f'{response.status_code} {response.text[:1500]}')
    return response.json()


def wait(client, path, active, timeout=1200):
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        value = read(client.get(path))
        if value.get('status') not in active:
            return value, round(time.monotonic() - started, 2)
        time.sleep(1)
    raise TimeoutError(path)


def wait_sync(client, prefix, sync_id, timeout=900):
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        value = read(client.get(prefix + '/analyses'))
        entry = next((item for item in value['analyses'] if item['sync']['syncId'] == sync_id), None)
        if entry is not None and entry['sync']['status'] not in ('queued', 'collecting', 'registering',
                                                                 'training', 'scoring'):
            return entry, round(time.monotonic() - started, 2)
        time.sleep(1)
    raise TimeoutError(sync_id)


def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    datasets = WORK / 'datasets'
    shutil.copytree(ROOT / 'backend/data/datasets/openstack-six-v1', datasets / 'openstack-six-v1')
    database = WORK / 'catalog.sqlite3'
    os.environ['JIT_REPO_CACHE_DIR'] = str(CACHE)
    
    CatalogStorage(database).initialize()
    app = create_app(database=database, artifact_root=WORK / 'artifacts', dataset_root=datasets)
    output = {}
    with TestClient(app) as client:
        owner = 'research-owner-' + secrets.token_hex(3)
        other = 'research-other-' + secrets.token_hex(3)
        passwords = {owner: secrets.token_urlsafe(20), other: secrets.token_urlsafe(20)}
        other_client = TestClient(app)
        for name, connection in ((owner, client), (other, other_client)):
            read(connection.post('/api/user/register', json={'username': name, 'password': passwords[name]}))
        built = read(client.post('/api/v1/user/dataset-builds', json={
            'repositoryUrl': 'https://github.com/pallets/flask',
            'branch': 'stable', 'since': '2022-01-01', 'until': '2024-12-31',
            'commitLimit': 2000, 'withText': True,
        }))
        built, build_seconds = wait(client, f"/api/v1/user/dataset-builds/{built['taskId']}", RUNNING)
        assert built['status'] == 'completed' and built['withText'], built
        version = built['datasetVersion']
        manifest = json.loads(Path(built['datasetManifest']).read_text(encoding='utf-8'))
        assert manifest.get('text', {}).get('records', 0) > 0, manifest.get('text')
        output['build'] = {'taskId': built['taskId'], 'version': version, 'seconds': build_seconds,
                           'quality': built['quality'], 'text': manifest['text'],
                           'manifestSha256': built['manifestSha256']}
        methods = read(client.get('/api/v1/training-methods', params={
            'schema': manifest['schemaName'], 'datasetVersion': version}))
        research = [item for item in methods['methods'] if item['method'] in (JITLINE_METHOD, DEEPJIT_METHOD)]
        assert all(item['available'] for item in research), research
        output['methods'] = [{'method': item['method'], 'available': item['available'],
                              'reason': item['reason']} for item in research]
        experiment = read(client.post('/api/v1/user/training-experiments', json={
            'datasetVersion': version,
            'splitPreset': 'temporal-70-15-15',
            'methods': [{'method': JITLINE_METHOD}, {'method': DEEPJIT_METHOD}],
        }))
        experiment, train_seconds = wait(client,
                                        f"/api/v1/user/training-experiments/{experiment['experimentId']}",
                                        ('queued', 'running'))
        output['training'] = {'experimentId': experiment['experimentId'], 'seconds': train_seconds,
                              'tasks': [{'taskId': task['taskId'], 'method': task['method'],
                                         'status': task['status'], 'error': task.get('error'),
                                         'metrics': task.get('metrics'),
                                         'metricsByPartition': task.get('metricsByPartition'),
                                         'dataScale': task.get('dataScale')}
                                        for task in experiment['tasks']]}
        assert all(task['status'] == 'succeeded' for task in experiment['tasks']), output['training']
        registered = []
        for task in experiment['tasks']:
            result = read(client.post(
                f"/api/v1/user/training-experiments/{experiment['experimentId']}/tasks/{task['taskId']}/register",
                json={}))
            registered.append({'taskId': task['taskId'], 'method': task['method'], **result})
        output['registered'] = registered
        mine = read(client.get('/api/v1/user/models'))['models']
        models = read(client.get('/api/v1/repository-models'))['models']
        for entry in registered:
            assert any(item['modelId'] == entry['modelId'] for item in mine), entry
            assert any(item['modelId'] == entry['modelId'] and item['mine'] for item in models), entry
        read(client.post('/api/v1/repositories', json={
            'repositoryUrl': 'https://github.com/pallets/flask', 'branch': 'main'}))
        source = read(client.post('/api/v1/review-sources', json={
            'url': 'https://github.com/pallets/flask/pull/5660'}))['snapshot']
        prefix = f"/api/v1/pr-snapshots/{source['snapshotId']}"
        path = 'src/flask/sansio/sessions.py'
        analyses = []
        for entry in registered:
            submitted = read(client.post(prefix + '/analyses', json={'modelId': entry['modelId']}))
            sync = next(item['sync'] for item in submitted['analyses']
                        if item['sync']['resolvedModelId'] == entry['modelId'])
            analysis, seconds = wait_sync(client, prefix, sync['syncId'], timeout=600)
            evidence = read(client.get(prefix + '/line-evidence',
                                       params={'path': path, 'syncId': sync['syncId']}))
            analyses.append({'modelId': entry['modelId'], 'syncId': sync['syncId'],
                             'status': analysis['sync']['status'], 'error': analysis['sync'].get('error'),
                             'scores': analysis.get('scores'),
                             'explanation': evidence.get('explanation'),
                             'languages': evidence.get('languages'),
                             'commits': len(evidence.get('commits', [])),
                             'lines': sum(len(commit.get('lines', [])) for commit in evidence.get('commits', [])),
                             'scoredLines': sum(line.get('score') is not None for commit in evidence.get('commits', [])
                                                for line in commit.get('lines', []))})
        output['pr'] = {'snapshotId': source['snapshotId'], 'baseSha': source['baseSha'],
                        'headSha': source['headSha'], 'analyses': analyses}
        read(other_client.post('/api/user/login', json={'username': other, 'password': passwords[other]}))
        assert all(item['modelId'] not in [row['modelId'] for row in read(other_client.get('/api/v1/repository-models'))['models']]
                   for item in registered), 'private model leaked to another account'
        denied = other_client.post(prefix + '/analyses', json={'modelId': registered[0]['modelId']})
        output['isolation'] = {'otherSeesModel': False, 'analysisStatus': denied.status_code}
        assert denied.status_code == 403
        baseline_evidence = read(client.get(prefix + '/line-evidence',
                                            params={'path': path, 'syncId': analyses[0]['syncId']}))
    backup = WORK / 'backup.sqlite3'
    with sqlite3.connect(database) as original, sqlite3.connect(backup) as copy:
        original.backup(copy)
    restored = create_app(database=backup, artifact_root=WORK / 'artifacts', dataset_root=datasets)
    with TestClient(restored) as client:
        read(client.post('/api/user/login', json={'username': owner, 'password': passwords[owner]}))
        visible = read(client.get('/api/v1/repository-models'))['models']
        assert any(item['modelId'] == entry['modelId'] for entry in registered for item in visible)
        reopened = read(client.get(prefix + '/line-evidence',
                                   params={'path': path, 'syncId': analyses[0]['syncId']}))
        new_source = read(client.post('/api/v1/review-sources', json={
            'url': 'https://github.com/pallets/flask/pull/5918'}))['snapshot']
        new_prefix = f"/api/v1/pr-snapshots/{new_source['snapshotId']}"
        submitted = read(client.post(new_prefix + '/analyses',
                                     json={'modelId': registered[0]['modelId']}))
        sync = next(item['sync'] for item in submitted['analyses']
                    if item['sync']['resolvedModelId'] == registered[0]['modelId'])
        new_analysis, new_seconds = wait_sync(client, new_prefix, sync['syncId'])
        output['restore'] = {
            'sameEvidence': reopened == baseline_evidence,
            'modelsVisible': True,
            'newSnapshotId': new_source['snapshotId'],
            'newStatus': new_analysis['sync']['status'],
            'newSeconds': new_seconds,
            'newScores': new_analysis.get('scores'),
        }
        assert reopened == baseline_evidence and new_analysis['sync']['status'] == 'completed'
    (WORK / 'results.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n',
                                       encoding='utf-8')
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
