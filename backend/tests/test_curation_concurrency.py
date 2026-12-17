"""并发清洗派生：同请求收敛到一个版本，来源无损，失败后可以恢复。"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
from label_fixtures import register_labeled

from jit_baseline import collect, curation, datasets
from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.config import USER_DATASET_LIMIT
from jit_baseline.errors import BaselineError
from jit_baseline.schemas import resolve

NAMES = resolve('kamei14-git-v2').in_model_names()


def _records(count=40):
    base = dict(ns=1, nd=2, nf=3, entropy=0.5, la=10, ld=1, lt=100, fix=0,
                ndev=2, age=3, nuc=2, exp=4, rexp=1, sexp=2)
    return [{
        'id': f'{index + 1:040x}',
        'epoch': 1_704_067_200 + index * 86_400,
        'time': f'2024-{index // 28 + 1:02d}-{index % 28 + 1:02d}T00:00:00Z',
        'label': index % 2,
        'metrics': {**base, 'la': 100 + index * 5},
    } for index in range(count)]


def _workspace(tmp_path):
    root = tmp_path / 'datasets'
    source = tmp_path / 'source.csv'
    records = _records()
    source.write_bytes(collect._csv_bytes(records, NAMES))
    registered = register_labeled(
        source, records, schema='kamei14-git-v2', dataset='demo', root=root,
        cohort=collect.cohort('2024-01-01', '2024-12-31'),
    )
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    app = create_app(
        tmp_path / 'missing', database=storage.path,
        artifact_root=tmp_path / 'artifacts', dataset_root=root,
    )
    return root, registered['version'], storage, app


def _recipe(threshold):
    return {'version': 2, 'rules': [{'id': 'max-value', 'field': 'la', 'value': threshold}]}


def _post_derive(client, version, recipe):
    return client.post(
        f'/api/v1/user/datasets/{version}/curation/derive', json={'recipe': recipe},
    )


def _concurrent_posts(client, version, recipe, workers):
    barrier = threading.Barrier(workers)

    def call():
        barrier.wait()
        return _post_derive(client, version, recipe)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return [future.result() for future in [pool.submit(call) for _ in range(workers)]]


def test_concurrent_identical_derive_publishes_once_and_keeps_source(tmp_path):
    root, source_version, storage, app = _workspace(tmp_path)
    source_csv = tmp_path / 'source.csv'
    source_manifest = root / 'demo' / f'{source_version}.json'
    source_status = next(root.glob('demo-label-status-*.jsonl'))
    originals = {
        source_csv: source_csv.read_bytes(),
        source_manifest: source_manifest.read_bytes(),
        source_status: source_status.read_bytes(),
    }
    rounds = 10
    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': 'alice', 'password': '{{SECRET_4v8m2q9r}}'}).status_code == 201
        storage.add_dataset_owner(source_version, 'alice')
        versions = []
        for index in range(rounds):
            recipe = _recipe(110 + index * 15)
            responses = _concurrent_posts(client, source_version, recipe, workers=8)
            statuses = [response.status_code for response in responses]
            assert statuses == [200] * 8, [response.text for response in responses]
            bodies = [response.json() for response in responses]
            derived_versions = {body['dataset']['version'] for body in bodies}
            assert len(derived_versions) == 1
            version = derived_versions.pop()
            versions.append(version)
            assert sum(body['dataset']['created'] is True for body in bodies) == 1
            assert sum(body['dataset']['created'] is False for body in bodies) == 7
            assert all(body['preview']['sourceVersion'] == source_version for body in bodies)
            assert all(body['preview']['recipeSha256'] for body in bodies)

    assert len(set(versions)) == rounds
    for path, original in originals.items():
        assert path.read_bytes() == original, f'来源文件被改写：{path.name}'

    registry = datasets.load_all(root)
    assert set(registry) == {source_version, *versions}
    curation_versions = [
        version for version, manifest in registry.items()
        if (manifest.get('curation') or {}).get('sourceVersion') == source_version
    ]
    assert sorted(curation_versions) == sorted(versions)
    room = root / 'demo'
    assert {path.stem for path in room.glob('demo-*.json')} == {
        source_version, *versions}
    assert len(list(room.glob('demo-*.csv'))) == rounds
    assert len(list(room.glob('demo-*.curation.jsonl'))) == rounds
    assert len(list(room.glob('demo-label-status-*.jsonl'))) >= rounds
    assert not list(root.rglob('*.tmp'))
    assert storage.dataset_owners(source_version) == ['alice']
    for version in versions:
        assert storage.dataset_owners(version) == ['alice']
    assert storage.dataset_owner_count('alice') == rounds + 1

    # 已有版本再次生成仍返回同一版本，不新增文件或归属记录。
    last_recipe = _recipe(110 + (rounds - 1) * 15)
    replay = _post_derive(client, source_version, last_recipe)
    assert replay.status_code == 200, replay.text
    assert replay.json()['dataset']['version'] == versions[-1]
    assert replay.json()['dataset']['created'] is False
    assert storage.dataset_owner_count('alice') == rounds + 1


def test_concurrent_derive_isolates_other_users(tmp_path):
    root, source_version, storage, app = _workspace(tmp_path)
    source_manifest = root / 'demo' / f'{source_version}.json'
    source_bytes = source_manifest.read_bytes()
    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': 'alice', 'password': '{{SECRET_6p3k9x2m}}'}).status_code == 201
        storage.add_dataset_owner(source_version, 'alice')
        recipe = _recipe(160)
        assert client.post('/api/user/logout').status_code == 204
        assert client.post('/api/user/register', json={
            'username': 'bob', 'password': '{{SECRET_7r4t1w8n}}'}).status_code == 201
        rejected = _post_derive(client, source_version, recipe)
        assert rejected.status_code == 403
        assert rejected.json()['error']['code'] == 'DATASET_FORBIDDEN'
        assert set(datasets.load_all(root)) == {source_version}
        assert list(root.rglob('*.tmp')) == []
        assert source_manifest.read_bytes() == source_bytes
        assert storage.dataset_owners(source_version) == ['alice']

        assert client.post('/api/user/logout').status_code == 204
        assert client.post('/api/user/login', json={
            'username': 'alice', 'password': '{{SECRET_6p3k9x2m}}'}).status_code == 200
        responses = _concurrent_posts(client, source_version, recipe, workers=2)
        assert [response.status_code for response in responses] == [200, 200]
        derived_version = responses[0].json()['dataset']['version']
        assert responses[1].json()['dataset']['version'] == derived_version
        assert storage.dataset_owners(derived_version) == ['alice']

        assert client.post('/api/user/logout').status_code == 204
        assert client.post('/api/user/login', json={
            'username': 'bob', 'password': '{{SECRET_7r4t1w8n}}'}).status_code == 200
        assert client.get(f'/api/v1/user/datasets/{derived_version}').status_code == 403
        assert _post_derive(client, derived_version, recipe).status_code == 403
        bob_versions = client.get('/api/v1/user/datasets?scope=mine').json()['datasets']
        assert bob_versions == []


def test_failed_publish_leaves_no_partial_files_and_retry_recovers(tmp_path, monkeypatch):
    root, source_version, storage, app = _workspace(tmp_path)
    source_csv = tmp_path / 'source.csv'
    source_manifest = root / 'demo' / f'{source_version}.json'
    source_csv_bytes = source_csv.read_bytes()
    source_manifest_bytes = source_manifest.read_bytes()
    room = root / 'demo'
    recipe = _recipe(160)
    original_write_bytes = Path.write_bytes
    failed = {'triggered': False}

    def interrupted_write(self, data):
        if (not failed['triggered'] and self.parent == room
                and self.name.startswith('demo-2024-')
                and (self.name.endswith('.csv') or self.name.endswith('.tmp'))):
            failed['triggered'] = True
            original_write_bytes(self, bytes(data)[: max(1, len(data) // 2)])
            raise OSError('模拟写入中断')
        return original_write_bytes(self, data)

    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': 'alice', 'password': '{{SECRET_4v8m2q9r}}'}).status_code == 201
        storage.add_dataset_owner(source_version, 'alice')
        monkeypatch.setattr(Path, 'write_bytes', interrupted_write)
        failed_response = _post_derive(client, source_version, recipe)
        monkeypatch.undo()
        assert failed['triggered'] is True
        assert failed_response.status_code == 503
        assert failed_response.json()['error']['code'] == 'DATASET_UNAVAILABLE'
        assert not list(room.glob('demo-*.csv'))
        assert {path.name for path in room.glob('demo-*.json')} == {
            source_version + '.json'}
        assert not list(room.glob('demo-*.jsonl'))
        assert not list(room.glob('demo-label-status-*.jsonl'))
        assert not list(root.rglob('*.tmp'))
        assert set(datasets.load_all(root)) == {source_version}
        assert storage.dataset_owner_count('alice') == 1

        retried = _post_derive(client, source_version, recipe)
        assert retried.status_code == 200, retried.text
        derived_version = retried.json()['dataset']['version']
        assert retried.json()['dataset']['created'] is True
        assert not list(root.rglob('*.tmp'))
        assert storage.dataset_owners(derived_version) == ['alice']
        assert storage.dataset_owner_count('alice') == 2
        assert len([version for version in datasets.load_all(root)
                    if version != source_version]) == 1

    assert source_csv.read_bytes() == source_csv_bytes
    assert source_manifest.read_bytes() == source_manifest_bytes


def test_register_failure_recovers_reusing_published_files(tmp_path, monkeypatch):
    root, source_version, storage, app = _workspace(tmp_path)
    recipe = _recipe(170)
    original_register = datasets.register
    attempts = {'count': 0}

    def flaky_register(*args, **kwargs):
        attempts['count'] += 1
        if attempts['count'] == 1:
            raise BaselineError('DATASET_UNAVAILABLE', '模拟登记写入失败')
        return original_register(*args, **kwargs)

    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': 'alice', 'password': '{{SECRET_4v8m2q9r}}'}).status_code == 201
        storage.add_dataset_owner(source_version, 'alice')
        monkeypatch.setattr(curation.datasets, 'register', flaky_register)
        failed_response = _post_derive(client, source_version, recipe)
        monkeypatch.undo()
        assert failed_response.status_code == 503
        assert failed_response.json()['error']['code'] == 'DATASET_UNAVAILABLE'
        remaining = set(datasets.load_all(root))
        assert remaining == {source_version}
        room = root / 'demo'
        published_csv = list(room.glob('demo-*.csv'))
        assert len(published_csv) == 1
        before = published_csv[0].read_bytes()
        assert not list(root.rglob('*.tmp'))
        assert storage.dataset_owner_count('alice') == 1

        retried = _post_derive(client, source_version, recipe)
        assert retried.status_code == 200, retried.text
        derived_version = retried.json()['dataset']['version']
        assert retried.json()['dataset']['created'] is True
        assert published_csv[0].read_bytes() == before
        assert set(datasets.load_all(root)) == {source_version, derived_version}
        assert not list(root.rglob('*.tmp'))
        assert storage.dataset_owners(derived_version) == ['alice']
        assert storage.dataset_owner_count('alice') == 2


def test_quota_refusal_publishes_nothing_and_retry_recovers(tmp_path):
    root, source_version, storage, app = _workspace(tmp_path)
    source_csv = tmp_path / 'source.csv'
    source_manifest = root / 'demo' / f'{source_version}.json'
    source_csv_bytes = source_csv.read_bytes()
    source_manifest_bytes = source_manifest.read_bytes()
    recipe = _recipe(160)
    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': 'alice', 'password': '{{SECRET_4v8m2q9r}}'}).status_code == 201
        storage.add_dataset_owner(source_version, 'alice')
        for index in range(USER_DATASET_LIMIT - 1):
            storage.add_dataset_owner(f'filler-{index}', 'alice')
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT

        refused = _post_derive(client, source_version, recipe)
        assert refused.status_code == 429
        assert refused.json()['error']['code'] == 'QUOTA_EXCEEDED'
        room = root / 'demo'
        assert {path.name for path in room.glob('demo-*.json')} == {source_version + '.json'}
        assert not list(room.glob('demo-*.csv'))
        assert not list(room.glob('demo-*.curation.jsonl'))
        assert not list(room.glob('demo-label-status-*.jsonl'))
        assert not list(root.rglob('*.tmp'))
        assert set(datasets.load_all(root)) == {source_version}
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT

        with storage.connection(write=True) as db:
            db.execute("DELETE FROM dataset_owner WHERE dataset_version='filler-0'")
        retried = _post_derive(client, source_version, recipe)
        assert retried.status_code == 200, retried.text
        derived_version = retried.json()['dataset']['version']
        assert retried.json()['dataset']['created'] is True
        assert set(datasets.load_all(root)) == {source_version, derived_version}
        assert storage.dataset_owners(derived_version) == ['alice']
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT
        assert not list(root.rglob('*.tmp'))

        replay = _post_derive(client, source_version, recipe)
        assert replay.status_code == 200, replay.text
        assert replay.json()['dataset']['version'] == derived_version
        assert replay.json()['dataset']['created'] is False
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT

    assert source_csv.read_bytes() == source_csv_bytes
    assert source_manifest.read_bytes() == source_manifest_bytes


def test_quota_race_between_guard_and_attach_leaves_no_ownerless_version(tmp_path, monkeypatch):
    root, source_version, storage, app = _workspace(tmp_path)
    source_csv = tmp_path / 'source.csv'
    source_manifest = root / 'demo' / f'{source_version}.json'
    source_status = next(root.glob('demo-label-status-*.jsonl'))
    originals = {
        source_csv: source_csv.read_bytes(),
        source_manifest: source_manifest.read_bytes(),
        source_status: source_status.read_bytes(),
    }
    existing_recipe = _recipe(180)
    race_recipe = _recipe(160)

    with TestClient(app) as client:
        assert client.post('/api/user/register', json={
            'username': 'alice', 'password': '{{SECRET_4v8m2q9r}}'}).status_code == 201
        storage.add_dataset_owner(source_version, 'alice')
        existing = _post_derive(client, source_version, existing_recipe)
        assert existing.status_code == 200, existing.text
        existing_version = existing.json()['dataset']['version']
        assert existing.json()['dataset']['created'] is True

        for index in range(USER_DATASET_LIMIT - 3):
            storage.add_dataset_owner(f'filler-{index}', 'alice')
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT - 1

        preview = client.post(
            f'/api/v1/user/datasets/{source_version}/curation/preview',
            json={'recipe': race_recipe})
        assert preview.status_code == 200, preview.text
        preview_body = preview.json()
        start = preview_body['stats']['timeRange']['start'][:10]
        end = preview_body['stats']['timeRange']['end'][:10]
        raced_version = f"demo-{start}_{end}-{preview_body['recipeSha256'][:8]}"
        before_race = {
            path: path.read_bytes()
            for path in root.rglob('*') if path.is_file()
        }

        original_add = CatalogStorage.add_dataset_owner
        stolen = {'done': False}

        def racing_add(self, version, username, *, limit=None, connection=None, exclusive=False):
            if (not stolen['done'] and username == 'alice'
                    and version == raced_version and exclusive):
                stolen['done'] = True
                # 模拟其他导入或构建在 guard 通过后占用最后一个名额。
                original_add(self, 'competing-import', 'alice', limit=limit)
            return original_add(self, version, username, limit=limit,
                                connection=connection, exclusive=exclusive)

        monkeypatch.setattr(CatalogStorage, 'add_dataset_owner', racing_add)
        refused = _post_derive(client, source_version, race_recipe)
        monkeypatch.undo()
        assert stolen['done'] is True
        assert refused.status_code == 429, refused.text
        assert refused.json()['error']['code'] == 'QUOTA_EXCEEDED'
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT
        assert storage.dataset_owners(raced_version) == []
        assert client.get(f'/api/v1/user/datasets/{raced_version}').status_code == 404
        registry = datasets.load_all(root)
        assert set(registry) == {source_version, existing_version}
        assert not list(root.rglob('*.tmp'))
        assert {
            path: path.read_bytes()
            for path in root.rglob('*') if path.is_file()
        } == before_race

        replay_existing = _post_derive(client, source_version, existing_recipe)
        assert replay_existing.status_code == 200, replay_existing.text
        assert replay_existing.json()['dataset']['version'] == existing_version
        assert replay_existing.json()['dataset']['created'] is False
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT

        storage.remove_dataset_owner('competing-import', 'alice')
        retried = _post_derive(client, source_version, race_recipe)
        assert retried.status_code == 200, retried.text
        assert retried.json()['dataset']['version'] == raced_version
        assert retried.json()['dataset']['created'] is True
        assert storage.dataset_owners(raced_version) == ['alice']
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT
        assert raced_version in datasets.load_all(root)
        assert not list(root.rglob('*.tmp'))

        replay = _post_derive(client, source_version, race_recipe)
        assert replay.status_code == 200, replay.text
        assert replay.json()['dataset']['version'] == raced_version
        assert replay.json()['dataset']['created'] is False
        assert storage.dataset_owner_count('alice') == USER_DATASET_LIMIT

    for path, original in originals.items():
        assert path.read_bytes() == original, f'来源文件被改写：{path.name}'
    for path, original in before_race.items():
        assert path.read_bytes() == original, f'既有文件被改写：{path.name}'


def test_concurrent_register_publishes_single_manifest_without_temp_files(tmp_path):
    root = tmp_path / 'datasets'
    source = tmp_path / 'source.csv'
    records = _records(8)
    source.write_bytes(collect._csv_bytes(records, NAMES))
    barrier = threading.Barrier(4)

    def call():
        barrier.wait()
        return datasets.register(
            source, schema='kamei14-git-v2', dataset='demo', root=root,
            cohort=collect.cohort('2024-01-01', '2024-12-31'),
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = [future.result() for future in [pool.submit(call) for _ in range(4)]]
    assert len({result['version'] for result in results}) == 1
    assert sorted(result['created'] for result in results) == [False, False, False, True]
    room = root / 'demo'
    assert len(list(room.glob('*.json'))) == 1
    assert not list(root.rglob('*.tmp'))
    assert len(datasets.load_all(root)) == 1
