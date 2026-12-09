"""Process-level cache for training-partition feature baselines.

Computing a baseline reads every training commit of a dataset version and was the
dominant cost of a single prediction for fourteen-field models. Baselines depend
only on the registered model artifact, the dataset version and the training
partition members, so they are computed once per process and reused. The cache
key includes the artifact hash and the member hash; replacing the artifact,
rewriting the split or pointing at another dataset version produces a new key.
"""
from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from pathlib import Path

from . import attribution


def member_sha256(commit_ids) -> str:
    payload = json.dumps(
        {'ids': sorted({str(value) for value in commit_ids})},
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
    )
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _split_fingerprint(directory):
    try:
        stat = (Path(directory) / 'split.json').stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size


class FeatureBaselineCache:
    """Bounded, thread-safe cache keyed by model, artifact, dataset and members."""

    def __init__(self, storage, max_entries=32):
        self.storage = storage
        self.max_entries = max_entries
        self._entries = OrderedDict()
        self._partitions = OrderedDict()
        self._locks = {}
        self._guard = threading.Lock()

    def _lock_for(self, key):
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def clear(self):
        with self._guard:
            self._entries.clear()
            self._partitions.clear()
            self._locks.clear()

    def _training_ids(self, directory, artifact_sha256):
        fingerprint = _split_fingerprint(directory)
        key = (str(directory), artifact_sha256, fingerprint)
        with self._guard:
            cached = self._partitions.get(key)
            if cached is not None:
                self._partitions.move_to_end(key)
                return cached
        ids = attribution.training_partition_ids(directory)
        value = (tuple(ids), member_sha256(ids)) if ids else ((), None)
        with self._guard:
            self._partitions[key] = value
            self._partitions.move_to_end(key)
            while len(self._partitions) > self.max_entries:
                self._partitions.popitem(last=False)
        return value

    def get(self, *, model_id, artifact_sha256, directory, dataset_version,
            names, dataset_manifest_sha256=None):
        """Return means, member identity and training ids for one model baseline."""
        names = tuple(names)
        ids, member = self._training_ids(directory, artifact_sha256)
        if not dataset_version:
            return {
                'means': {},
                'memberSha256': member,
                'artifactSha256': artifact_sha256,
                'datasetVersion': dataset_version,
                'datasetManifestSha256': dataset_manifest_sha256,
                'trainingPartitionSize': len(ids),
                'trainingIds': ids,
            }
        key = (str(model_id), artifact_sha256, str(dataset_version),
               dataset_manifest_sha256 or '', member, names)
        lock = self._lock_for(key)
        with lock:
            with self._guard:
                cached = self._entries.get(key)
                if cached is not None:
                    self._entries.move_to_end(key)
                    return {**cached, 'means': dict(cached['means'])}
            # 训练分区不可用时退回整个数据集版本均值，与未分区基线口径一致。
            means = attribution.feature_baseline(
                self.storage, dataset_version, names, ids or None,
            )
            entry = {
                'means': {name: float(value) for name, value in means.items()},
                'memberSha256': member,
                'artifactSha256': artifact_sha256,
                'datasetVersion': dataset_version,
                'datasetManifestSha256': dataset_manifest_sha256,
                'trainingPartitionSize': len(ids),
                'trainingIds': ids,
            }
            with self._guard:
                self._entries[key] = entry
                self._entries.move_to_end(key)
                while len(self._entries) > self.max_entries:
                    evicted, _ = self._entries.popitem(last=False)
                    if evicted != key:
                        self._locks.pop(evicted, None)
            return {**entry, 'means': dict(entry['means'])}
