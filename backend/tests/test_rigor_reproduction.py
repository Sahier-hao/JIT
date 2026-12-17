"""多语言统一交集评价 CLI：可信产物校验、覆盖范围与拒绝路径。"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from rigor_fixture import FIXTURE_ID, build_fixture, write_json

from jit_baseline.errors import BaselineError
from jit_baseline.reports import rigor_reproduction
from jit_baseline.reports.rigor_identity import (
    JITLINE_METHOD,
    REQUIRED_METHODS,
    load_identity,
)
from jit_baseline.reports.rigor_reproduction import (
    run_reproduction,
    verify_split_partitions,
)
from scripts import evaluate_rigor


def _cli_args(fixture, output, runs=8):
    return [
        "--manifest", str(fixture["manifest"]),
        "--artifacts-root", str(fixture["artifacts"]),
        "--identity", str(fixture["identity"]),
        "--repository", FIXTURE_ID,
        "--output", str(output),
        "--runs", str(runs),
        "--seed", "2026",
    ]


def _fixture_copy(source: Path, target: Path) -> dict:
    shutil.copytree(source["root"], target)
    return {
        **source,
        "root": target,
        "manifest": target / source["manifest"].relative_to(source["root"]),
        "artifacts": target / "artifacts",
        "identity": target / "identity.json",
    }


def _no_load(monkeypatch):
    calls = []

    def bomb(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("校验失败前不得加载模型")

    monkeypatch.setattr(rigor_reproduction.joblib, "load", bomb)
    return calls


def test_cli_reproduces_fixture_and_refuses_overwrite(tmp_path, capsys):
    fixture = build_fixture(tmp_path / "fixture")
    output = tmp_path / "output"
    assert evaluate_rigor.main(_cli_args(fixture, output)) == 0
    stdout = capsys.readouterr().out
    summary = json.loads(stdout)
    assert set(summary) == {"repository", "intersection", "methods", "baselines"}
    rigor = json.loads((output / "rigor.json").read_text(encoding="utf-8"))
    verification = json.loads((output / "verification.json").read_text(encoding="utf-8"))
    assert rigor["schema"] == "multilanguage-jit-rigor-v1"
    assert list(rigor["methods"]) == list(REQUIRED_METHODS)
    assert rigor["repository"]["id"] == FIXTURE_ID
    assert rigor["repository"]["fullTestMembers"] == len(fixture["split"]["test"])
    assert rigor["repository"]["jitlineTestMembers"] == len(fixture["split"]["test"])
    assert rigor["repository"]["axisTestOnly"] == 0
    assert rigor["repository"]["jitlineTestOnly"] == 0
    assert rigor["intersection"]["members"] == len(fixture["split"]["test"])
    assert rigor["intersection"]["positives"] == sum(
        record["label"] for record in fixture["split"]["test"])
    assert set(rigor["methodsByIdentity"]) == set(REQUIRED_METHODS)
    for method, value in rigor["methods"].items():
        assert set(value["metrics"]) == {"averagePrecision", "rocAuc", "recall20Loc", "popt"}
        for metric in ("averagePrecision", "rocAuc", "recall20Loc", "popt"):
            assert 0 < value["intervals"][metric]["validRuns"] <= 8
            assert value["metrics"][metric] is None or 0 <= value["metrics"][metric] <= 1
    assert verification["schema"] == "multilanguage-jit-rigor-verification-v1"
    assert verification["splitPreset"] == "temporal-70-15-15"
    assert verification["fullSplit"]["disjoint"] is True
    assert verification["jitlineSplit"]["disjoint"] is True
    assert verification["fullSplit"]["counts"] == {
        "train": len(fixture["split"]["train"]),
        "validation": len(fixture["split"]["validation"]),
        "test": len(fixture["split"]["test"]),
    }
    assert len(verification["models"]) == 5
    assert verification["scoresCovered"] == {
        method: len(fixture["split"]["test"]) for method in REQUIRED_METHODS
    }
    before = (output / "rigor.json").read_bytes()
    assert evaluate_rigor.main(_cli_args(fixture, output)) == 1
    assert "RIGOR_OUTPUT_EXISTS" in capsys.readouterr().err
    assert (output / "rigor.json").read_bytes() == before


def test_cli_requires_runs_at_least_two(tmp_path, capsys):
    fixture = build_fixture(tmp_path / "fixture")
    output = tmp_path / "output"
    assert evaluate_rigor.main(_cli_args(fixture, output, runs=1)) == 1
    assert "RIGOR_EVALUATION_INVALID" in capsys.readouterr().err
    assert not output.exists()


def test_artifact_hash_or_metadata_mismatch_fails_before_loading(tmp_path, monkeypatch):
    fixture = build_fixture(tmp_path / "fixture")
    target = _fixture_copy(fixture, tmp_path / "tampered")
    model = target["artifacts"] / target["models"]["random-forest-v1"]["key"] / "model.joblib"
    model.write_bytes(b"not-a-trusted-model")
    calls = _no_load(monkeypatch)
    with pytest.raises(BaselineError) as error:
        run_reproduction(
            manifest_path=target["manifest"], artifacts_root=target["artifacts"],
            identity_path=target["identity"], repository_id=FIXTURE_ID, runs=8)
    assert error.value.code == "RIGOR_ARTIFACT_INVALID"
    assert "校验不匹配" in str(error.value)
    assert calls == []

    metadata_target = _fixture_copy(fixture, tmp_path / "metadata")
    package_path = (metadata_target["artifacts"]
                    / metadata_target["models"][JITLINE_METHOD]["key"]
                    / "jitline-package.json")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["dataset"]["sources"]["python"]["testMemberSha256"] = "0" * 64
    write_json(package_path, package)
    with pytest.raises(BaselineError) as error:
        run_reproduction(
            manifest_path=metadata_target["manifest"],
            artifacts_root=metadata_target["artifacts"],
            identity_path=metadata_target["identity"], repository_id=FIXTURE_ID, runs=8)
    assert error.value.code == "RIGOR_ARTIFACT_INVALID"
    assert "testMemberSha256" in str(error.value)
    assert calls == []


def test_missing_artifact_and_dataset_identity_mismatch_rejected(tmp_path, monkeypatch):
    fixture = build_fixture(tmp_path / "fixture")
    calls = _no_load(monkeypatch)
    missing_root = tmp_path / "missing-root"
    shutil.copytree(fixture["artifacts"], missing_root)
    shutil.rmtree(missing_root / fixture["models"]["mlp-v1"]["key"])
    with pytest.raises(BaselineError) as error:
        run_reproduction(
            manifest_path=fixture["manifest"], artifacts_root=missing_root,
            identity_path=fixture["identity"], repository_id=FIXTURE_ID, runs=8)
    assert error.value.code == "RIGOR_ARTIFACT_UNAVAILABLE"
    assert calls == []

    identity = json.loads(fixture["identity"].read_text(encoding="utf-8"))
    identity["repositories"][0]["datasetVersion"] = "other-version"
    bad_identity = tmp_path / "bad-identity.json"
    write_json(bad_identity, identity)
    with pytest.raises(BaselineError) as error:
        run_reproduction(
            manifest_path=fixture["manifest"], artifacts_root=fixture["artifacts"],
            identity_path=bad_identity, repository_id=FIXTURE_ID, runs=8)
    assert error.value.code == "RIGOR_DATASET_MISMATCH"
    assert calls == []


def test_identity_validation_rejects_missing_method_and_path_traversal(tmp_path):
    fixture = build_fixture(tmp_path / "fixture")
    original = json.loads(fixture["identity"].read_text(encoding="utf-8"))
    missing = json.loads(json.dumps(original))
    missing["repositories"][0]["methods"] = [
        item for item in missing["repositories"][0]["methods"]
        if item["method"] != "mlp-v1"
    ]
    path = tmp_path / "missing.json"
    write_json(path, missing)
    with pytest.raises(BaselineError) as error:
        load_identity(path)
    assert error.value.code == "RIGOR_IDENTITY_INVALID"
    assert "缺少方法" in str(error.value)

    traversal = json.loads(json.dumps(original))
    traversal["repositories"][0]["methods"][0]["artifactKey"] = "../outside"
    path = tmp_path / "traversal.json"
    write_json(path, traversal)
    with pytest.raises(BaselineError) as error:
        load_identity(path)
    assert error.value.code == "RIGOR_ARTIFACT_INVALID"

    duplicate = json.loads(json.dumps(original))
    duplicate["repositories"][0]["methods"].append(
        dict(duplicate["repositories"][0]["methods"][0]))
    path = tmp_path / "duplicate.json"
    write_json(path, duplicate)
    with pytest.raises(BaselineError) as error:
        load_identity(path)
    assert error.value.code == "RIGOR_IDENTITY_INVALID"


def test_split_verification_rejects_overlap_and_time_crossing():
    records = [
        {"id": "a" * 40, "epoch": 10, "label": 0},
        {"id": "b" * 40, "epoch": 20, "label": 1},
        {"id": "c" * 40, "epoch": 30, "label": 0},
        {"id": "d" * 40, "epoch": 40, "label": 1},
    ]
    valid = {"train": [records[0], records[1]], "validation": [records[2]],
             "test": [records[3]]}
    assert verify_split_partitions(valid, records, "测试")["test"] == [records[3]["id"]]
    overlap = {"train": [records[0], records[1]], "validation": [records[2]],
               "test": [records[1], records[3]]}
    with pytest.raises(BaselineError) as error:
        verify_split_partitions(overlap, records, "测试")
    assert error.value.code == "RIGOR_SPLIT_INVALID"
    crossing = {"train": [records[0], records[3]], "validation": [records[1]],
                "test": [records[2]]}
    with pytest.raises(BaselineError) as error:
        verify_split_partitions(crossing, records, "测试")
    assert error.value.code == "RIGOR_SPLIT_INVALID"
