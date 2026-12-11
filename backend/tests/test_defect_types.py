"""缺陷类型分类、旁车、CSV 边界与证据传播测试。"""
import json
import os
import shutil
import subprocess

import pytest

from jit_baseline import datasets
from jit_baseline.core.schemas import SCHEMAS
from jit_baseline.data import KAMEI_2013_COHORT, parse_source
from jit_baseline.errors import BaselineError
from jit_baseline.ml import defect_types
from jit_baseline.ml.collect import collect_repository
from jit_baseline.services import szz_flow

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="系统缺少 git 命令")

LINES = "\n".join(f"line {index}" for index in range(30)) + "\n"


def _git(repo, *args, env=None):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True, env=env).stdout.strip()


def _make_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "author@example.com")
    _git(path, "config", "user.name", "Author")
    return path


def _commit(repo, subject, files, moment):
    for name, content in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    env = dict(os.environ, GIT_AUTHOR_DATE=moment, GIT_COMMITTER_DATE=moment)
    _git(repo, "commit", "-q", "-m", subject, env=env)
    return _git(repo, "rev-parse", "HEAD")


def test_taxonomy_and_rule_version():
    assert defect_types.RULE == "defect-type-rules-v1"
    assert len(defect_types.TAXONOMY) == 10
    assert [item["key"] for item in defect_types.TAXONOMY][-1] == "unclassified"
    assert set(defect_types.CLASSIFIABLE_KEYS) == {
        "configuration", "database", "gui", "network", "performance",
        "permission-deprecation", "program-anomaly", "security", "test-code",
    }


def test_issue_label_wins_over_title_and_message():
    result = defect_types.classify_text(
        subject="fix: improve network retry",
        snapshots=[{"number": 7, "kind": "issue", "title": "NullPointerException in parser",
                    "labels": ["type/performance"]}],
        issue_refs=[7], issue_metadata="snapshot")
    assert result["primary"] == "performance"
    assert result["confidence"] == "high"
    assert result["signals"][0]["source"] == "issue-label"
    assert result["signals"][0]["word"] == "performance"
    assert result["signals"][0]["issue"] == 7


def test_title_used_when_labels_have_no_type():
    result = defect_types.classify_text(
        subject="fix: crash",
        snapshots=[{"number": 3, "kind": "issue", "title": "SQL query fails", "labels": ["bug"]}],
        issue_metadata="snapshot")
    assert result["primary"] == "database"
    assert result["confidence"] == "medium"
    assert result["signals"][0]["source"] == "issue-title"


def test_commit_message_fallback_and_unclassified():
    low = defect_types.classify_text(subject="fix: add null pointer guard")
    assert low["primary"] == "program-anomaly"
    assert low["confidence"] == "low"
    assert low["issueMetadata"] == "not-referenced"
    assert low["signals"][0]["source"] == "commit-message"

    empty = defect_types.classify_text(subject="fix: update wording")
    assert empty["primary"] == "unclassified"
    assert empty["types"] == []
    assert empty["confidence"] == "none"


def test_multiple_types_keep_all_matches_with_primary():
    result = defect_types.classify_text(
        subject="fix: slow SQL query and GUI timeout", issue_metadata="not-queried")
    assert result["primary"] in {"performance", "network", "database", "gui"}
    assert set(result["types"]) >= {"performance", "database", "gui"}
    assert len(result["signals"]) >= 3


def test_normalize_type_accepts_keys_labels_and_english():
    assert defect_types.normalize_type("permission-deprecation") == "permission-deprecation"
    assert defect_types.normalize_type("权限/弃用") == "permission-deprecation"
    assert defect_types.normalize_type("Program Anomaly") == "program-anomaly"
    assert defect_types.normalize_type("  ") is None
    with pytest.raises(BaselineError) as error:
        defect_types.normalize_type("not-a-type")
    assert error.value.code == "DATA_INVALID"


def test_summary_counts_cover_all_taxonomy_keys():
    records = [
        {"primary": "performance", "confidence": "high", "signals": [{"source": "issue-label"}]},
        {"primary": "performance", "confidence": "low", "signals": [{"source": "commit-message"}]},
        {"primary": "unclassified", "confidence": "none", "signals": []},
    ]
    summary = defect_types.summary(records)
    assert summary["total"] == 3
    assert summary["classified"] == 2
    assert summary["unclassified"] == 1
    assert tuple(summary["counts"]) == defect_types.KEYS
    assert summary["confidence"]["high"] == 1


def test_sample_rows_are_stratified_and_manual_type_blank():
    records = [{"fixCommit": f"{index:040x}", "subject": f"fix {index}",
                "primary": defect_types.KEYS[index % 3], "types": [],
                "confidence": "low", "fixTime": f"2024-01-{index + 1:02d}"}
               for index in range(30)]
    rows = defect_types.sample_rows(records, limit=12)
    assert len(rows) == 12
    assert all(row["manualType"] == "" for row in rows)
    assert {row["sha"] for row in rows} <= {record["fixCommit"] for record in records}


def test_defect_types_never_in_model_input():
    for schema in SCHEMAS.values():
        names = set(schema.in_model_names())
        assert not names & {"defect_type", "defect_types", "defectType",
                            "defect_type_primary", "defect_type_confidence"}
    blob = ("commit_id,author_date,bugcount,ns,nd,nf,entropy,la,ld,lt,fix,ndev,age,nuc,exp,rexp,sexp,"
            "defect_type\n"
            + "a" * 40 + ",1700000000,1,1,1,1,1,0,1,10,10,0,1,1,1,1,1,performance\n").encode("utf-8")
    records, _quality = parse_source(blob, "kamei14-git-v2", cohort=KAMEI_2013_COHORT)
    assert records[0]["metrics"] == {name: records[0]["metrics"][name]
                                     for name in SCHEMAS["kamei14-git-v2"].in_model_names()}
    assert "defect_type" not in records[0]["metrics"]
    assert records[0]["defectType"] == "performance"


def test_csv_invalid_defect_type_rejects_whole_batch():
    blob = ("commit_id,author_date,bugcount,ns,nd,nf,entropy,la,ld,lt,fix,ndev,age,nuc,exp,rexp,sexp,"
            "defect_type\n"
            + "a" * 40 + ",1700000000,1,1,1,1,1,0,1,10,10,0,1,1,1,1,1,performance\n"
            + "b" * 40 + ",1700086400,0,1,1,1,1,0,1,10,10,0,1,1,1,1,1,not-a-type\n").encode("utf-8")
    with pytest.raises(BaselineError) as error:
        parse_source(blob, "kamei14-git-v2")
    assert error.value.code == "DATA_INVALID"
    assert "defect_type" in str(error.value)


def _build_szz_repo(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add module", {"pkg/a.py": LINES}, "2024-01-01T00:00:00+00:00")
    fix = _commit(repo, "fix: slow database query on startup",
                  {"pkg/a.py": "line 0 fixed\n" + LINES.split("\n", 1)[1]},
                  "2024-01-02T00:00:00+00:00")
    return repo, fix


def test_szz_sidecar_and_flow_projection(tmp_path):
    repo, fix = _build_szz_repo(tmp_path)
    output = tmp_path / "dataset.csv"
    root = tmp_path / "datasets"
    result = collect_repository(repo, since="2024-01-01", until="2024-01-10",
                                output=output, register=True, root=root, szz="full")
    manifest_path = root / result["dataset"]["dataset"] / f"{result['dataset']['version']}.json"
    manifest = datasets.load_manifest(manifest_path)
    sidecar = manifest["defectTypesFile"]
    assert sidecar["rule"] == defect_types.RULE
    assert sidecar["records"] == 1
    from pathlib import Path as _Path

    from jit_baseline.config import BACKEND as _BACKEND
    sidecar_path = _Path(sidecar["path"])
    sidecar_path = sidecar_path if sidecar_path.is_absolute() else _BACKEND / sidecar_path
    payload = sidecar_path.read_bytes()
    import hashlib
    assert hashlib.sha256(payload).hexdigest() == sidecar["sha256"]
    record = json.loads(payload.decode("utf-8").splitlines()[0])
    assert record["fixCommit"] == fix
    assert record["primary"] == "database"
    assert record["confidence"] == "low"

    flow = szz_flow.build_szz_flow(manifest, manifest["version"])
    assert flow["defectTypes"]["available"] is True
    assert flow["defectTypes"]["counts"]["database"] == 1
    assert flow["defectTypes"]["items"]["total"] == 1
    assert flow["defectTypes"]["items"]["items"][0]["fixCommit"] == fix
    assert flow["evidence"]["items"][0]["defectTypePrimary"] == "database"
    assert set(flow["evidence"]["items"][0]["defectTypes"]) >= {"database", "performance"}
    secondary = szz_flow.build_szz_flow(manifest, manifest["version"], defect_type="performance")
    assert secondary["defectTypes"]["items"]["total"] == 1


def test_flow_old_dataset_has_no_type_information():
    manifest = {"collection": {}, "dataset": "legacy", "scene": "old"}
    block = szz_flow.build_szz_flow(manifest, "legacy-2024-01-01_2024-01-02")["defectTypes"]
    assert block["available"] is False
    assert block["reason"]["code"] == "defect-types-not-recorded"
    assert block["items"]["total"] == 0


def test_catalog_evidence_round_trip_keeps_types(tmp_path):
    from jit_baseline.storage.catalog_storage import CatalogStorage
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    records = [{"id": "a" * 40, "time": "2024-01-01T00:00:00Z", "label": 1,
                "metrics": {"la": 1.0}}]
    manifest = {
        "version": "demo-2024-01-01_2024-01-02", "dataset": "demo",
        "file": {"sha256": "b" * 64}, "usage": "branch",
        "collection": {
            "labelEvidence": [{
                "introducedCommit": "a" * 40, "fixCommit": "c" * 40,
                "path": "src/A.java", "fixTime": "2024-01-02T00:00:00Z",
                "lineRanges": [[1, 2]], "parentRanges": [[3, 4]],
                "defectTypes": ["performance"], "defectTypePrimary": "performance",
                "defectTypeConfidence": "high",
            }],
            "label": {"version": "szz-full-v1"},
        },
    }
    storage.import_dataset(manifest, records)
    evidence = storage.commit_label_evidence(manifest["version"], "a" * 40)
    assert evidence[0]["defectTypes"] == ["performance"]
    assert evidence[0]["defectTypePrimary"] == "performance"
    assert evidence[0]["defectTypeConfidence"] == "high"
    commit = storage.commit(manifest["version"], "a" * 40)
    assert commit["evidence"][0]["defectTypePrimary"] == "performance"


def test_csv_manifest_records_defect_type_summary(tmp_path):
    from jit_baseline import datasets
    source = tmp_path / "source.csv"
    source.write_text(
        "commit_id,author_date,bugcount,ns,nd,nf,entropy,la,ld,lt,fix,ndev,age,nuc,exp,rexp,sexp,defect_type\n"
        + "a" * 40 + ",1700000000,1,1,1,1,1,0,1,10,10,0,1,1,1,1,1,performance\n",
        encoding="utf-8")
    manifest = datasets.build_manifest(
        source, schema="kamei14-git-v2", dataset="demo", version="demo-2023-11-14_2023-11-14",
        cohort=KAMEI_2013_COHORT, extra={"usage": "import"})
    assert manifest["defectTypes"]["source"] == "csv"
    assert manifest["defectTypes"]["counts"]["performance"] == 1
    assert manifest["defectTypes"]["provided"] == 1
    flow = szz_flow.build_szz_flow(manifest, manifest["version"])
    block = flow["defectTypes"]
    assert block["available"] is True
    assert block["source"] == "csv"
    assert block["counts"]["performance"] == 1
    assert block["reason"]["code"] == "csv-defect-types"


def test_flow_rejects_tampered_defect_sidecar(tmp_path):
    repo, _fix = _build_szz_repo(tmp_path)
    root = tmp_path / "datasets"
    result = collect_repository(repo, since="2024-01-01", until="2024-01-10",
                                output=tmp_path / "dataset.csv", register=True,
                                root=root, szz="full")
    manifest_path = root / result["dataset"]["dataset"] / f"{result['dataset']['version']}.json"
    manifest = datasets.load_manifest(manifest_path)
    from pathlib import Path as _Path

    from jit_baseline.config import BACKEND as _BACKEND
    sidecar = manifest["defectTypesFile"]
    sidecar_path = _Path(sidecar["path"])
    sidecar_path = sidecar_path if sidecar_path.is_absolute() else _BACKEND / sidecar_path
    sidecar_path.write_bytes(sidecar_path.read_bytes() + b" ")
    flow = szz_flow.build_szz_flow(manifest, manifest["version"])
    block = flow["defectTypes"]
    assert block["available"] is False
    assert block["reason"]["code"] == "defect-types-integrity"
    assert block["items"]["total"] == 0


def test_line_dataset_features_exclude_defect_types(tmp_path):
    from jit_baseline.research.line_dataset import _features_by_commit
    source = tmp_path / "source.csv"
    source.write_text(
        "commit_id,author_date,bugcount,la,ld,defect_types\n"
        + "a" * 40 + ",1700000000,1,1,0,performance\n",
        encoding="utf-8")
    features = _features_by_commit({"file": {"path": str(source)}})
    assert set(features["a" * 40]) == {"la", "ld"}


def test_keyword_word_boundaries_apply_to_alternations():
    for subject in ("fix: xcaching", "fix: xlatencies", "fix: wasserting"):
        result = defect_types.classify_text(subject=subject)
        assert result["primary"] == "unclassified", subject
