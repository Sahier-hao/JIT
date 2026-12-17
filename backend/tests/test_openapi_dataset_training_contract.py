"""Strict OpenAPI contract coverage for dataset, curation, build and training routes."""
from __future__ import annotations

import csv
import io
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from label_fixtures import register_labeled
from openapi_contract_support import register_seed_dataset, validate_response

from jit_baseline import collect
from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.data import sha256
from jit_baseline.dataset_builds import DatasetBuildService
from jit_baseline.datasets import load_manifest
from jit_baseline.schemas import resolve
from jit_baseline.split_preview import validate_dataset_split
from jit_baseline.training_tasks import TrainingTaskService


def demonstration_csv(rows: int = 30) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(['commit_id', 'author_date', 'bugcount', 'ns', 'nd', 'nf', 'ent', 'la', 'ld'])
    for index in range(rows):
        writer.writerow([f'{index + 1:040x}', str(1_350_000_000 + index * 86_400),
                         str(index % 2), '1', '2', '3', '0.5', str(index + 1), '1'])
    return stream.getvalue().encode()


def project_csv() -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow('transactionid commitdate ns nm nf entropy la ld lt fix ndev pd npt exp rexp sexp bug'.split())
    for number in range(1, 21):
        writer.writerow((number, f'2001/1/{number} 12:00', 1, 2, 3, 0.4,
                         0.12, 0.2, 123.2, 0, 2, 50, 0.5, 3, 2.2, 1, number % 2))
    return stream.getvalue().encode()


def mature_records(count: int = 120):
    names = resolve('kamei14-git-v2').in_model_names()
    base = dict(ns=1, nd=2, nf=3, entropy=0.5, la=10, ld=1, lt=100, fix=0,
                ndev=2, age=3, nuc=2, exp=4, rexp=1, sexp=2)
    records = []
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    for index in range(count):
        moment = start + timedelta(days=index)
        records.append({
            'id': f'{index + 1:040x}', 'epoch': int(moment.timestamp()),
            'time': moment.isoformat(timespec='seconds').replace('+00:00', 'Z'),
            'label': index % 2, 'metrics': dict(base),
        })
    return names, records


def test_user_datasets_import_curation_export_and_admin_contracts(tmp_path):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    dataset_root = tmp_path / 'datasets'
    register_seed_dataset(dataset_root)
    app = create_app(tmp_path / 'missing', database=storage.path,
                     artifact_root=tmp_path / 'artifacts', dataset_root=dataset_root)
    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': 'alice', 'password': 'alice-password'}).status_code == 201
        imported = validate_response(client.post(
            '/api/v1/user/datasets/import?dataset=demo&schema=openstack-six-v1&filename=demo.csv',
            content=demonstration_csv(), headers={'Content-Type': 'text/csv'}),
            '/api/v1/user/datasets/import', 'post', 201)
        version = imported['version']
        validate_response(client.get(f'/api/v1/user/datasets/{version}/split-preview'),
                          '/api/v1/user/datasets/{version}/split-preview')
        validate_response(client.get(f'/api/v1/user/datasets/{version}/split-preview',
                                     params={'preset': 'temporal-80-10-10'}),
                          '/api/v1/user/datasets/{version}/split-preview')
        validate_response(client.get(f'/api/v1/user/datasets/{version}/split-preview',
                                     params={'preset': 'random'}),
                          '/api/v1/user/datasets/{version}/split-preview', status=422)
        exported = client.get(f'/api/v1/user/datasets/{version}/export')
        validate_response(exported, '/api/v1/user/datasets/{version}/export', binary=True)
        assert version in exported.headers['Content-Disposition']

        recipe = {'version': 2, 'rules': [
            {'id': 'max-value', 'field': 'la', 'value': 10},
            {'id': 'drop-duplicates'},
        ]}
        preview = validate_response(client.post(
            f'/api/v1/user/datasets/{version}/curation/preview', json={'recipe': recipe}),
            '/api/v1/user/datasets/{version}/curation/preview', 'post')
        assert preview['stats']['excluded'] == {'max-value': 20}
        derived = validate_response(client.post(
            f'/api/v1/user/datasets/{version}/curation/derive', json={'recipe': recipe}),
            '/api/v1/user/datasets/{version}/curation/derive', 'post')
        assert derived['dataset']['created'] is True
        derived_version = derived['dataset']['version']

        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('bugzilla.csv', project_csv())
        zipped = validate_response(client.post(
            '/api/v1/user/datasets/import-zip?filename=jit.zip',
            content=stream.getvalue(), headers={'Content-Type': 'application/zip'}),
            '/api/v1/user/datasets/import-zip', 'post', 201)
        assert zipped['createdCount'] == 1
        zip_version = zipped['datasets'][0]['version']

        job = validate_response(client.post(
            '/api/v1/user/dataset-imports?format=csv&filename=job.csv&schema=openstack-six-v1&dataset=jobdemo',
            content=demonstration_csv(5), headers={'Content-Type': 'text/csv'}),
            '/api/v1/user/dataset-imports', 'post', 202)
        for _ in range(100):
            detail = validate_response(
                client.get('/api/v1/user/dataset-imports/' + job['taskId']),
                '/api/v1/user/dataset-imports/{taskId}')
            if detail['status'] in ('completed', 'failed', 'interrupted'):
                break
            time.sleep(0.05)
        assert detail['status'] == 'completed' and detail['preferredVersion']
        listing = validate_response(client.get('/api/v1/user/dataset-imports'),
                                    '/api/v1/user/dataset-imports')
        assert any(task['taskId'] == job['taskId'] for task in listing['tasks'])
        validate_response(client.post(
            '/api/v1/user/dataset-imports?format=csv', content=b'x',
            headers={'Content-Type': 'application/zip'}),
            '/api/v1/user/dataset-imports', 'post', 422)

        admin = TestClient(app)
        assert admin.post('/api/admin/setup', json={
            'username': 'admin', 'password': 'admin-password-long'}).status_code == 201
        admin_preview = validate_response(admin.post('/api/admin/curation/preview', json={
            'datasetVersion': version, 'recipe': recipe}),
            '/api/admin/curation/preview', 'post')
        assert admin_preview['recipeSha256'] == preview['recipeSha256']
        admin_derived = validate_response(admin.post('/api/admin/curation/derive', json={
            'datasetVersion': version, 'recipe': {'rules': [{'id': 'max-value', 'field': 'la', 'value': 8}]}}),
            '/api/admin/curation/derive', 'post')
        compared = validate_response(admin.get('/api/admin/curation/compare', params={
            'source': version, 'derived': admin_derived['dataset']['version']}),
            '/api/admin/curation/compare')
        assert compared['recipeSha256'] == admin_derived['preview']['recipeSha256']
        admin_export = admin.get('/api/admin/curation/export',
                                 params={'version': admin_derived['dataset']['version']})
        validate_response(admin_export, '/api/admin/curation/export', binary=True)
        assert admin_export.content[:2] == b'PK'
        for path in ('/api/admin/curation/preview', '/api/admin/curation/derive'):
            invalid = admin.post(path, json={
                'datasetVersion': {'invalid': True}, 'recipe': recipe})
            validate_response(invalid, path, 'post', 422)
            assert invalid.json()['error']['code'] == 'INPUT_INVALID'
            missing = admin.post(path, json={'datasetVersion': version})
            validate_response(missing, path, 'post', 422)
            assert missing.json()['error']['code'] == 'INPUT_INVALID'

        names, records = mature_records()
        source = tmp_path / 'mature.csv'
        source.write_bytes(collect._csv_bytes(records, names))
        mature = register_labeled(source, records, schema='kamei14-git-v2', dataset='mature',
                                  root=dataset_root, cohort=collect.cohort('2020-01-01', '2030-01-01'))
        shared = validate_response(admin.put(
            f"/api/admin/datasets/{mature['version']}/sharing", json={'shared': True}),
            '/api/admin/datasets/{datasetVersion}/sharing', 'put')
        assert shared == {'version': mature['version'], 'shared': True}
        validate_response(admin.put(
            f"/api/admin/datasets/{mature['version']}/sharing", json={'shared': False}),
            '/api/admin/datasets/{datasetVersion}/sharing', 'put')
        validate_response(admin.put(
            f"/api/admin/datasets/{mature['version']}/sharing", json={}),
            '/api/admin/datasets/{datasetVersion}/sharing', 'put', 422)

        deleted = validate_response(client.delete(f'/api/v1/user/datasets/{zip_version}'),
                                    '/api/v1/user/datasets/{version}', 'delete')
        assert deleted == {'deleted': zip_version}
        validate_response(client.delete(f"/api/v1/user/datasets/{mature['version']}"),
                          '/api/v1/user/datasets/{version}', 'delete', 403)
        assert derived_version != version


def build_fixture():
    stream = io.StringIO()
    fields = ['commit_id', 'author_date', 'bugcount', 'ns', 'nd', 'nf', 'entropy',
              'la', 'ld', 'lt', 'fix', 'ndev', 'age', 'nuc', 'exp', 'rexp', 'sexp']
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for index, epoch in enumerate((1_350_000_000, 1_350_086_400, 1_350_172_800)):
        writer.writerow({
            'commit_id': f'{index:040x}', 'author_date': str(epoch),
            'bugcount': str(index % 2), 'ns': '1', 'nd': '1', 'nf': '1',
            'entropy': '0.5', 'la': str(index + 1), 'ld': '1', 'lt': '10',
            'fix': '0', 'ndev': '1', 'age': '1', 'nuc': '1', 'exp': '1',
            'rexp': '1', 'sexp': '1',
        })
    return {
        'records': [
            {'id': f'{index:040x}', 'epoch': epoch,
             'time': f'2012-10-{index + 1:02d}T00:00:00Z', 'label': index % 2}
            for index, epoch in enumerate((1_350_000_000, 1_350_086_400, 1_350_172_800))
        ],
        'blob': stream.getvalue().encode(),
        'collection': {
            'repository': {'head': 'f' * 40, 'branch': 'main', 'resolvedBranch': 'main'},
            'window': {'since': '2012-01-01T00:00:00+00:00',
                       'until': '2013-01-01T00:00:00+00:00'},
            'szz': {'rule': 'szz-simple-v1'},
            'limitations': ['fixture'],
        },
    }


def test_user_dataset_build_contracts(tmp_path):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    dataset_root = tmp_path / 'datasets'
    register_seed_dataset(dataset_root)
    started = threading.Event()
    release = threading.Event()
    calls = []

    def collect_fn(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            started.set()
            release.wait(10)
        return build_fixture()

    service = DatasetBuildService(storage, dataset_root, allow_local=False, collect_fn=collect_fn)
    app = create_app(tmp_path / 'missing', database=storage.path,
                     artifact_root=tmp_path / 'artifacts', dataset_root=dataset_root,
                     dataset_build_service=service)
    try:
        with TestClient(app) as client:
            assert client.post('/api/user/register', json={
                'username': 'alice', 'password': 'alice-password'}).status_code == 201
            created = validate_response(client.post('/api/v1/user/dataset-builds', json={
                'repositoryUrl': 'https://github.com/example/demo', 'branch': 'main',
                'since': '2012-01-01', 'until': '2013-01-01',
                'commitLimit': 100, 'withText': False}),
                '/api/v1/user/dataset-builds', 'post', 202)
            task_id = created['taskId']
            assert created['repositoryId'] is None and created['withText'] is False
            assert started.wait(5)
            running = validate_response(client.get(f'/api/v1/user/dataset-builds/{task_id}'),
                                        '/api/v1/user/dataset-builds/{taskId}')
            assert running['status'] == 'running'
            cancelled = validate_response(client.post(f'/api/v1/user/dataset-builds/{task_id}/cancel'),
                                          '/api/v1/user/dataset-builds/{taskId}/cancel', 'post')
            assert cancelled['cancelRequestedAt']
            release.set()
            deadline = time.time() + 5
            while time.time() < deadline:
                current = client.get(f'/api/v1/user/dataset-builds/{task_id}').json()
                if current['status'] == 'cancelled':
                    break
                time.sleep(0.05)
            assert current['status'] == 'cancelled'
            retried = validate_response(client.post(f'/api/v1/user/dataset-builds/{task_id}/retry'),
                                        '/api/v1/user/dataset-builds/{taskId}/retry', 'post', 202)
            assert retried['parentTaskId'] == task_id
            deadline = time.time() + 5
            while time.time() < deadline:
                finished = client.get(f"/api/v1/user/dataset-builds/{retried['taskId']}").json()
                if finished['status'] == 'completed':
                    break
                time.sleep(0.05)
            assert finished['status'] == 'completed' and finished['datasetVersion']
            page = validate_response(client.get('/api/v1/user/dataset-builds'),
                                     '/api/v1/user/dataset-builds')
            assert page['total'] == 2
            validate_response(client.post('/api/v1/user/dataset-builds', json={}),
                              '/api/v1/user/dataset-builds', 'post', 422)
            validate_response(client.get('/api/v1/user/dataset-builds/missing'),
                              '/api/v1/user/dataset-builds/{taskId}', status=404)
    finally:
        release.set()
        service.close()


def test_training_experiment_and_user_task_contracts(tmp_path):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    dataset_root = tmp_path / 'datasets'
    dataset_root.mkdir()
    names, records = mature_records()
    source = tmp_path / 'train.csv'
    source.write_bytes(collect._csv_bytes(records, names))
    registered = register_labeled(source, records, schema='kamei14-git-v2', dataset='train-demo',
                                  root=dataset_root, cohort=collect.cohort('2020-01-01', '2030-01-01'))
    version = registered['version']
    release = threading.Event()
    started = threading.Event()
    blocking = {'on': False}

    def runner(manifest_path, algorithm, metric_set, **kwargs):
        if blocking['on']:
            started.set()
            release.wait(10)
        manifest_path = Path(manifest_path)
        manifest = load_manifest(manifest_path)
        preview = validate_dataset_split(
            dataset_root, manifest['version'],
            kwargs.get('split_preset') or 'temporal-70-15-15',
            kwargs.get('maturity_policy') or 'mature-only')
        return {
            'artifactKey': kwargs['output_key'], 'artifactRunId': 'a' * 64,
            'runId': '11111111-1111-4111-8111-111111111111',
            'modelId': '22222222-2222-4222-8222-222222222222',
            'datasetVersion': manifest['version'],
            'manifestSha256': sha256(manifest_path.read_bytes()),
            'featureSchemaVersion': 'kamei14-git-v2', 'metricSet': metric_set,
            'metrics': {'averagePrecision': {'value': 0.42, 'reason': None}},
            'metricsByPartition': {
                'train': {'counts': {'records': 10}},
                'validation': {'counts': {'records': 5}},
                'test': {'counts': {'records': 5}},
            },
            'split': {'train': {'count': 10}, 'validation': {'count': 5}, 'test': {'count': 5}},
            'splitRule': 'UTC distinct timestamps',
            'dataScale': {'records': 120, 'featureWidth': 14},
            'trainingPerformance': {'durationSeconds': 0.01},
            'trainingSeconds': 0.01, 'parameters': {},
            'trainingHistory': None,
            'classPolicy': kwargs.get('class_policy'),
            'splitPolicy': preview['policy'], 'maturity': preview['maturity'],
            'releaseEligible': False, 'registered': False,
        }

    service = TrainingTaskService(storage, artifact_root=tmp_path / 'artifacts',
                                  dataset_root=dataset_root, runner=runner, timeout=15)
    app = create_app(tmp_path / 'missing', database=storage.path,
                     artifact_root=tmp_path / 'artifacts', dataset_root=dataset_root,
                     training_service=service)
    try:
        with TestClient(app) as client:
            assert client.post('/api/user/register', json={
                'username': 'alice', 'password': 'alice-password'}).status_code == 201
            request = {'datasetVersion': version,
                       'methods': [{'method': 'logistic-regression-l2-v1'}],
                       'metricSet': 'metric-set-v2'}
            created = validate_response(client.post('/api/v1/user/training-experiments', json=request),
                                        '/api/v1/user/training-experiments', 'post', 202)
            experiment_id = created['experimentId']
            deadline = time.time() + 10
            while time.time() < deadline:
                current = client.get(f'/api/v1/user/training-experiments/{experiment_id}').json()
                if current['status'] not in ('queued', 'running'):
                    break
                time.sleep(0.05)
            assert current['status'] == 'succeeded'
            detail = validate_response(
                client.get(f'/api/v1/user/training-experiments/{experiment_id}'),
                '/api/v1/user/training-experiments/{experimentId}')
            assert detail['tasks'][0]['splitPolicy']['admission']
            listing = validate_response(client.get('/api/v1/user/training-experiments'),
                                        '/api/v1/user/training-experiments')
            assert listing['total'] == 1
            comparison = validate_response(
                client.get(f'/api/v1/user/training-experiments/{experiment_id}/comparison'),
                '/api/v1/user/training-experiments/{experimentId}/comparison')
            assert comparison['comparable'] is True
            registration = validate_response(
                client.post(f'/api/v1/user/training-experiments/{experiment_id}/register'),
                '/api/v1/user/training-experiments/{experimentId}/register', 'post')
            assert registration['items'] == []
            validate_response(client.get('/api/v1/user/training-experiments/missing'),
                              '/api/v1/user/training-experiments/{experimentId}', status=404)

            blocking['on'] = True
            second = validate_response(client.post('/api/v1/user/training-experiments', json={
                'datasetVersion': version,
                'methods': [{'method': 'decision-tree-v1'}],
                'metricSet': 'metric-set-v2'}),
                '/api/v1/user/training-experiments', 'post', 202)
            task_id = second['tasks'][0]['taskId']
            assert started.wait(5)
            cancelled = validate_response(
                client.post(f'/api/v1/user/training-tasks/{task_id}/cancel'),
                '/api/v1/user/training-tasks/{taskId}/cancel', 'post')
            assert cancelled['cancelRequestedAt']
            blocking['on'] = False
            release.set()
            deadline = time.time() + 10
            while time.time() < deadline:
                if service.get(task_id)['status'] == 'cancelled':
                    break
                time.sleep(0.05)
            assert service.get(task_id)['status'] == 'cancelled'
            retried = validate_response(client.post(f'/api/v1/user/training-tasks/{task_id}/retry'),
                                        '/api/v1/user/training-tasks/{taskId}/retry', 'post', 202)
            assert retried['parentTaskId'] == task_id
            deadline = time.time() + 10
            while time.time() < deadline:
                detail = client.get(
                    f"/api/v1/user/training-experiments/{second['experimentId']}").json()
                if detail['status'] not in ('queued', 'running'):
                    break
                time.sleep(0.05)
            assert detail['status'] == 'succeeded'

        admin = TestClient(app)
        assert admin.post('/api/admin/setup', json={
            'username': 'admin', 'password': 'admin-password-long'}).status_code == 201
        admin_created = validate_response(admin.post('/api/v1/training-experiments', json=request),
                                          '/api/v1/training-experiments', 'post', 202)
        admin_id = admin_created['experimentId']
        deadline = time.time() + 10
        while time.time() < deadline:
            current = admin.get(f'/api/v1/training-experiments/{admin_id}').json()
            if current['status'] not in ('queued', 'running'):
                break
            time.sleep(0.05)
        assert current['status'] == 'succeeded'
        validate_response(admin.get(f'/api/v1/training-experiments/{admin_id}'),
                          '/api/v1/training-experiments/{experimentId}')
        validate_response(admin.get(f'/api/v1/training-experiments/{admin_id}/comparison'),
                          '/api/v1/training-experiments/{experimentId}/comparison')
        validate_response(admin.get('/api/v1/training-experiments/missing'),
                          '/api/v1/training-experiments/{experimentId}', status=404)
    finally:
        release.set()
        service.close()
