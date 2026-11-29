"""Run-directory contract for the multilanguage method matrix."""
import json
from pathlib import Path

import pytest

from jit_baseline.data import BaselineError
from jit_baseline.multilang_runs import (complete_run, fail_run, load_runs,
                                         register_author_run, select_run,
                                         start_run)


def _run(tmp_path, **overrides):
    values = {
        "method": "kamei",
        "language": "java",
        "dataset_variant": "local-kamei14-git-v2",
        "smoke_type": "a",
        "author_protocol": False,
        "material_hashes": {"manifest": "a" * 64},
        "config": {"algorithm": "logistic-regression-l2-v1"},
        "split": {"kind": "temporal-70-15-15"},
        "seed": 42,
        "command": ["multilang-evaluate", "baseline", "java"],
        "root": tmp_path,
    }
    values.update(overrides)
    return start_run(**values)


def test_run_directory_identity_and_resume(tmp_path):
    first = _run(tmp_path)
    assert (Path(first["directory"]) / "run.json").is_file()
    assert (Path(first["directory"]) / "environment.json").is_file()
    assert (Path(first["directory"]) / "run.log").is_file()
    complete_run(first, {"schema": "demo", "value": 1},
                 predictions=[{"commitId": "a", "label": 0, "score": 0.1}])
    runs = load_runs(tmp_path)
    assert len(runs) == 1 and runs[0]["status"] == "completed"
    assert select_run(runs, "kamei", "java")["runId"] == first["runId"]
    again = _run(tmp_path, resume=True)
    assert again["runId"] == first["runId"]
    assert (Path(first["directory"]) / "metrics.json").is_file()
    with pytest.raises(BaselineError, match="拒绝覆盖"):
        _run(tmp_path)


def test_failed_run_is_persisted(tmp_path):
    run = _run(tmp_path)
    fail_run(run, "TEST_FAILED", "demo failure")
    loaded = load_runs(tmp_path)[0]
    assert loaded["status"] == "failed"
    assert loaded["failure"] == {"code": "TEST_FAILED", "message": "demo failure"}
    assert select_run(load_runs(tmp_path), "kamei", "java") is None


def test_register_author_run_keeps_source_identity(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "run.json").write_text(json.dumps({
        "schema": "author-repro-run-v1", "runId": "source-run",
        "method": "deepjit", "methodVersion": "deepjit-author-code-v1",
        "status": "completed", "command": ["author-run"],
        "materialHashes": {"deepjit-openstack-test": {"md5": "b" * 32}},
    }), encoding="utf-8")
    (source / "metrics.json").write_text('{"metrics": {"samples": 10}}',
                                         encoding="utf-8")
    (source / "predictions.jsonl").write_text('{"commitId": "a"}\n',
                                              encoding="utf-8")
    run = register_author_run(
        source, method="deepjit", language="python",
        dataset_variant="openstack-author", smoke_type="b",
        author_protocol=True, material_hashes={"deepjit-openstack-test": {"md5": "b" * 32}},
        message_only=True, evidence_score=10, root=tmp_path,
    )
    assert run["status"] == "completed"
    assert run["sourceRun"]["runId"] == "source-run"
    assert run["methodVersion"] == "deepjit-author-code-v1"
    assert (Path(run["directory"]) / "metrics.json").is_file()
    assert select_run(load_runs(tmp_path), "deepjit", "python")["messageOnly"] is True
