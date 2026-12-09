"""训练分区基线缓存：复用、失效与数值一致性。"""
import json
import os

import pytest

from jit_baseline.ml.baseline_cache import FeatureBaselineCache
from jit_baseline.ml import attribution


class FakeStorage:
    def __init__(self, values):
        self.values = values
        self.calls = []

    def feature_means(self, version, fields, commit_ids=None):
        self.calls.append((version, tuple(fields), None if commit_ids is None else tuple(commit_ids)))
        selected = set(commit_ids) if commit_ids is not None else set(self.values)
        fields = tuple(fields)
        totals = {name: 0.0 for name in fields}
        counts = {name: 0 for name in fields}
        for commit_id in selected:
            for name, value in self.values.get(commit_id, {}).items():
                if name in totals:
                    totals[name] += value
                    counts[name] += 1
        return {name: totals[name] / counts[name] for name in fields if counts[name]}


def _artifact(tmp_path, ids, name='artifact'):
    directory = tmp_path / name
    directory.mkdir()
    (directory / 'split.json').write_text(
        json.dumps({'partitions': {'train': {'ids': ids}}}), encoding='utf-8',
    )
    return directory


def _bump(path):
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))


def test_baseline_is_computed_once_and_matches_direct_query(tmp_path):
    storage = FakeStorage({
        'c1': {'ns': 1.0, 'nd': 2.0},
        'c2': {'ns': 3.0, 'nd': 6.0},
        'c3': {'ns': 100.0, 'nd': 200.0},
    })
    directory = _artifact(tmp_path, ['c1', 'c2'])
    cache = FeatureBaselineCache(storage)
    direct = attribution.feature_baseline(storage, 'v1', ('ns', 'nd'), ['c1', 'c2'])
    first = cache.get(model_id='m1', artifact_sha256='a' * 64, directory=directory,
                      dataset_version='v1', names=('ns', 'nd'))
    second = cache.get(model_id='m1', artifact_sha256='a' * 64, directory=directory,
                       dataset_version='v1', names=('ns', 'nd'))
    assert first['means'] == direct == second['means']
    assert first['memberSha256'] == second['memberSha256']
    assert first['trainingPartitionSize'] == 2
    # 直接查询一次 + 缓存首次计算一次；第二次命中缓存。
    assert len(storage.calls) == 2


def test_member_and_artifact_changes_invalidate_the_cached_baseline(tmp_path):
    storage = FakeStorage({
        'c1': {'ns': 1.0}, 'c2': {'ns': 3.0}, 'c3': {'ns': 5.0},
    })
    directory = _artifact(tmp_path, ['c1', 'c2'])
    cache = FeatureBaselineCache(storage)
    first = cache.get(model_id='m1', artifact_sha256='a' * 64, directory=directory,
                      dataset_version='v1', names=('ns',))
    assert first['means'] == {'ns': 2.0}

    (directory / 'split.json').write_text(
        json.dumps({'partitions': {'train': {'ids': ['c1', 'c2', 'c3']}}}), encoding='utf-8',
    )
    _bump(directory / 'split.json')
    changed = cache.get(model_id='m1', artifact_sha256='a' * 64, directory=directory,
                        dataset_version='v1', names=('ns',))
    assert changed['means'] == {'ns': 3.0}
    assert changed['memberSha256'] != first['memberSha256']
    assert changed['trainingPartitionSize'] == 3

    replaced = cache.get(model_id='m1', artifact_sha256='b' * 64, directory=directory,
                         dataset_version='v1', names=('ns',))
    assert replaced['means'] == {'ns': 3.0}
    assert replaced['artifactSha256'] == 'b' * 64


def test_missing_training_partition_falls_back_to_dataset_means(tmp_path):
    storage = FakeStorage({
        'c1': {'ns': 2.0}, 'c2': {'ns': 4.0},
    })
    directory = tmp_path / 'no-split'
    directory.mkdir()
    cache = FeatureBaselineCache(storage)
    result = cache.get(model_id='m1', artifact_sha256='a' * 64, directory=directory,
                       dataset_version='v1', names=('ns', 'nd'))
    assert result['means'] == {'ns': 3.0}
    assert result['trainingPartitionSize'] == 0
    assert result['memberSha256'] is None
    assert storage.calls[0][2] is None


def test_missing_dataset_version_returns_no_baseline(tmp_path):
    storage = FakeStorage({'c1': {'ns': 1.0}})
    directory = _artifact(tmp_path, ['c1'])
    result = FeatureBaselineCache(storage).get(
        model_id='m1', artifact_sha256='a' * 64, directory=directory,
        dataset_version=None, names=('ns',),
    )
    assert result['means'] == {}
    assert result['trainingPartitionSize'] == 1
    assert storage.calls == []


def test_dataset_version_rebuild_with_new_manifest_does_not_hit_old_baseline(tmp_path):
    from jit_baseline.catalog_storage import CatalogStorage

    store = CatalogStorage(tmp_path / 'catalog.sqlite3')
    store.initialize()
    directory = _artifact(tmp_path, ['c1'])
    cache = FeatureBaselineCache(store)

    def rebuild(manifest_sha, value):
        with store.connection(write=True) as db:
            for table in ('feature_record', 'commit_record', 'dataset_record'):
                db.execute(f'DELETE FROM {table} WHERE dataset_version=?', ('v1',))
            db.execute(
                'INSERT INTO dataset_record(dataset_version,dataset_name,manifest_json,'
                'manifest_sha256,source_sha256,row_count,created_at) '
                "VALUES ('v1','fixture','{}',?,'source',1,'now')",
                (manifest_sha,),
            )
            db.execute(
                "INSERT INTO commit_record(dataset_version,commit_id,author_time,label,label_rule) "
                "VALUES ('v1','c1','2026-01-01T00:00:00Z',0,'rule')",
            )
            db.execute(
                "INSERT INTO feature_record VALUES ('v1','c1','ns',?)",
                (json.dumps(value),),
            )

    def baseline():
        return cache.get(
            model_id='m1', artifact_sha256='a' * 64, directory=directory,
            dataset_version='v1', names=('ns',),
            dataset_manifest_sha256=store.dataset('v1')['manifestSha256'],
        )

    rebuild('manifest-one', 1)
    assert baseline()['means'] == {'ns': 1.0}
    rebuild('manifest-two', 9)
    second = baseline()
    assert second['means'] == {'ns': 9.0}
    assert second['datasetManifestSha256'] == 'manifest-two'


def test_locks_are_evicted_with_entries(tmp_path):
    storage = FakeStorage({'c1': {'ns': 1.0}})
    directory = _artifact(tmp_path, ['c1'])
    cache = FeatureBaselineCache(storage, max_entries=1)
    common = dict(model_id='m1', artifact_sha256='a' * 64, directory=directory,
                  dataset_version='v1', names=('ns',))
    cache.get(**common, dataset_manifest_sha256='manifest-one')
    cache.get(**common, dataset_manifest_sha256='manifest-two')
    assert len(cache._entries) == 1
    assert len(cache._locks) == 1
