"""可配置执行时限：默认值不变，环境变量只影响显式部署的实例。"""
import pytest

from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.config import env_positive_int
from jit_baseline.dataset_builds import DatasetBuildService
from jit_baseline.services.training_tasks import TrainingTaskService
from jit_baseline.sync import SyncService


def storage(tmp_path):
    value = CatalogStorage(tmp_path / "catalog.sqlite3")
    value.initialize()
    return value


def test_env_positive_int_uses_default_and_rejects_invalid(monkeypatch):
    monkeypatch.delenv("JIT_TEST_TIMEOUT", raising=False)
    assert env_positive_int("JIT_TEST_TIMEOUT", 600) == 600
    monkeypatch.setenv("JIT_TEST_TIMEOUT", "1800")
    assert env_positive_int("JIT_TEST_TIMEOUT", 600) == 1800
    for value in ("0", "-1", "abc", "1.5"):
        monkeypatch.setenv("JIT_TEST_TIMEOUT", value)
        with pytest.raises(RuntimeError):
            env_positive_int("JIT_TEST_TIMEOUT", 600)


def test_dataset_build_timeout_defaults_and_env_override(monkeypatch, tmp_path):
    store = storage(tmp_path)
    monkeypatch.delenv("JIT_DATASET_BUILD_TIMEOUT", raising=False)
    assert DatasetBuildService(store, collect_fn=lambda *args, **kwargs: None).timeout == 600
    monkeypatch.setenv("JIT_DATASET_BUILD_TIMEOUT", "1800")
    service = DatasetBuildService(store, collect_fn=lambda *args, **kwargs: None)
    assert service.timeout == 1800
    explicit = DatasetBuildService(store, collect_fn=lambda *args, **kwargs: None, timeout=42)
    assert explicit.timeout == 42
    service.close()
    explicit.close()


def test_training_timeout_defaults_and_env_override(monkeypatch, tmp_path):
    store = storage(tmp_path)
    monkeypatch.delenv("JIT_TRAINING_TIMEOUT", raising=False)
    assert TrainingTaskService(store, artifact_root=tmp_path / "artifacts").timeout == 1800
    monkeypatch.setenv("JIT_TRAINING_TIMEOUT", "7200")
    service = TrainingTaskService(store, artifact_root=tmp_path / "artifacts")
    try:
        assert service.timeout == 7200
    finally:
        service._executor.shutdown(wait=True)


def test_sync_timeout_defaults_and_env_override(monkeypatch, tmp_path):
    store = storage(tmp_path)
    monkeypatch.delenv("JIT_SYNC_TIMEOUT", raising=False)
    assert SyncService(store, dataset_root=tmp_path / "datasets",
                       artifact_root=tmp_path / "artifacts").timeout == 600
    monkeypatch.setenv("JIT_SYNC_TIMEOUT", "1800")
    service = SyncService(store, dataset_root=tmp_path / "datasets",
                          artifact_root=tmp_path / "artifacts")
    try:
        assert service.timeout == 1800
    finally:
        service._executor.shutdown(wait=True)
