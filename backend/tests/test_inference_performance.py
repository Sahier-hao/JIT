"""单条预测性能修复的存储与校验回归测试。"""
import json

import pytest

from jit_baseline.catalog import ModelCatalog
from jit_baseline.catalog_storage import CatalogStorage, utc_now
from jit_baseline.data import sha256
from jit_baseline.errors import BaselineError


def _store(tmp_path):
    store = CatalogStorage(tmp_path / 'catalog.sqlite3')
    store.initialize()
    with store.connection(write=True) as db:
        db.execute("INSERT INTO dataset_version VALUES ('v','v','{}')")
        db.execute(
            "INSERT INTO dataset_record(dataset_version,dataset_name,manifest_json,"
            "manifest_sha256,source_sha256,row_count,created_at) "
            "VALUES ('v','fixture','{}','m','s',3,'now')"
        )
        for commit_id in ('c1', 'c2', 'c3'):
            db.execute(
                "INSERT INTO commit_record(dataset_version,commit_id,author_time,label,label_rule) "
                "VALUES ('v',?,'2026-01-01T00:00:00Z',0,'rule')",
                (commit_id,),
            )
            for field, value in (('ns', 1), ('nd', 2)):
                db.execute(
                    "INSERT INTO feature_record VALUES ('v',?,?,?)",
                    (commit_id, field, json.dumps(value)),
                )
    return store


def test_features_reads_only_requested_commits(tmp_path):
    store = _store(tmp_path)
    first = store.commit('v', 'c1')
    second = store.commit('v', 'c2')
    assert first['features'] == {'ns': 1, 'nd': 2}
    assert second['features'] == {'ns': 1, 'nd': 2}
    assert first['commitId'] == 'c1' and second['commitId'] == 'c2'


def _location(tmp_path):
    root = tmp_path / 'artifacts'
    directory = root / 'model'
    directory.mkdir(parents=True)
    contents = {
        'source.json': b'{"source":"fixture"}',
        'split.json': b'{"partitions":{}}',
        'test-input.json': b'{"records":[]}',
        'model.joblib': b'model-bytes',
        'metrics.json': b'{"metrics":{}}',
        'summary.json': b'{"summary":{}}',
    }
    for name, value in contents.items():
        (directory / name).write_bytes(value)
    manifest = {
        'files': {name: sha256(value) for name, value in contents.items()},
        'runId': 'r1',
        'config': {'modelSha256': 'a' * 64},
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True).encode()
    (directory / 'manifest.json').write_bytes(manifest_bytes)
    saved = {'sha256': sha256(manifest_bytes), 'manifest': manifest}
    return root, directory, saved


def test_location_verification_is_reused_until_files_change(tmp_path):
    root, directory, saved = _location(tmp_path)
    store = CatalogStorage(tmp_path / 'catalog.sqlite3')
    store.initialize()
    catalog = ModelCatalog(store, root)
    catalog._check_location(directory, saved)

    # 同样的指纹直接命中缓存，不重新读取 model.joblib。
    catalog._check_location(directory, saved)

    (directory / 'model.joblib').write_bytes(b'tampered')
    with pytest.raises(BaselineError) as error:
        catalog._check_location(directory, saved)
    assert error.value.code == 'INTEGRITY_ERROR'

    (directory / 'model.joblib').unlink()
    with pytest.raises(BaselineError) as error:
        catalog._check_location(directory, saved)
    assert error.value.code == 'ARTIFACT_UNAVAILABLE'
