"""数据质量报告 dataset-quality-v1 的行为测试。"""
import csv
import io
import json
from datetime import datetime, timezone

from admin_support import AdminTestClient
from fastapi.testclient import TestClient

from jit_baseline import collect, curation, datasets, store
from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.data import KAMEI_2013_COHORT, sha256
from jit_baseline.ml import admission, dataset_quality
from jit_baseline.schemas import KAMEI_2013_SCHEMA, resolve

NAMES = resolve("kamei14-git-v2").in_model_names()
BASE = dict(ns=1, nd=2, nf=3, entropy=0.5, la=10, ld=1, lt=100, fix=0,
            ndev=2, age=3, nuc=2, exp=4, rexp=1, sexp=2)
EPOCH = datetime(2024, 1, 1, tzinfo=timezone.utc)


def _epoch(day):
    return int(datetime(2024, 1, day, tzinfo=timezone.utc).timestamp())


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")


def _csv_text(rows, names=NAMES):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["commit_id", "author_date", "bugcount"] + list(names))
    for row in rows:
        writer.writerow([row["id"], row["date"], row["label"]]
                        + [row["metrics"].get(name, "") for name in names])
    return stream.getvalue().encode("utf-8")


def _write_manifest(root, dataset, version, csv_path, *, schema="kamei14-git-v2",
                    start_epoch, end_epoch, extra=None):
    blob = csv_path.read_bytes()
    names = resolve(schema).in_model_names()
    manifest = {
        "schema": 1,
        "dataset": dataset,
        "version": version,
        "publisher": "test",
        "revision": "a" * 40,
        "url": "https://example.invalid/repo",
        "citation": "test fixture",
        "schemaName": schema,
        "file": {"name": csv_path.name, "path": str(csv_path),
                 "sha256": sha256(blob), "bytes": len(blob)},
        "fields": datasets.field_definitions(schema),
        "cohort": dict(KAMEI_2013_COHORT),
        "quality": {
            "rawRows": 0, "includedRows": 0, "positiveLabels": 0, "blankLabels": 0,
            "featureMissing": {name: 0 for name in names},
            "excluded": {key: 0 for key in datasets.EXCLUDED_KEYS},
        },
        "timeRange": {"start": _iso(start_epoch), "end": _iso(end_epoch),
                      "startEpoch": start_epoch, "endEpoch": end_epoch},
        "samples": [{"id": "b" * 40, "time": _iso(start_epoch)}],
        "usage": "branch",
    }
    manifest.update(extra or {})
    target = root / dataset / f"{version}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _check(report, check_id):
    return next(item for item in report["checks"] if item["id"] == check_id)


def test_dirty_csv_detects_every_issue(tmp_path):
    root = tmp_path / "datasets"
    csv_path = tmp_path / "dirty.csv"
    first_epoch, cutoff_epoch = _epoch(15), _epoch(25)
    rows = [
        {"id": f"{1:040x}", "date": _epoch(10), "label": 0, "metrics": dict(BASE)},
        {"id": f"{2:040x}", "date": _epoch(20), "label": 1, "metrics": dict(BASE)},
        {"id": f"{2:040x}", "date": _epoch(20), "label": 0, "metrics": dict(BASE, nd=3)},
        {"id": f"{3:040x}", "date": _epoch(21), "label": 0, "metrics": dict(BASE, la=-1)},
        {"id": f"{4:040x}", "date": _epoch(22), "label": 0,
         "metrics": dict(BASE, nf=0, la=5, entropy=0)},
        {"id": f"{5:040x}", "date": _epoch(23), "label": 0, "metrics": dict(BASE, entropy=5)},
        {"id": f"{6:040x}", "date": _epoch(24), "label": 0, "metrics": dict(BASE, fix=2)},
        {"id": f"{7:040x}", "date": _epoch(26), "label": 1, "metrics": dict(BASE, nd="")},
        {"id": f"{8:040x}", "date": _epoch(27), "label": 1,
         "metrics": dict(BASE, la=600, ld=100)},
        {"id": f"{9:040x}", "date": _epoch(28), "label": 0, "metrics": dict(BASE, fix=1)},
        {"id": f"{11:040x}", "date": _epoch(27), "label": 0, "metrics": dict(BASE, nd=4)},
        {"id": f"{10:040x}", "date": "bad", "label": 0, "metrics": dict(BASE)},
        {"id": f"{100:040x}", "date": _epoch(19), "label": 0, "metrics": dict(BASE, fix=0, nd=5)},
    ]
    csv_path.write_bytes(_csv_text(rows))
    extra = {
        "collection": {
            "kind": "git-repository",
            "window": {"since": "2024-01-01", "until": "2024-01-25",
                       "startEpoch": _epoch(1), "endEpoch": cutoff_epoch},
            "repository": {"firstCommitSha": "c" * 40, "firstCommitEpoch": first_epoch,
                           "firstCommitTime": _iso(first_epoch)},
            "szz": {"truncated": False, "unresolvedRanges": 0,
                    "fixSignals": {"issue": 1, "issueRef": 1, "keyword": 5}},
            "fixSignals": [{"fixCommit": f"{100:040x}", "fixSource": "keyword"}],
            "labelEvidence": [
                {"fixCommit": f"{100:040x}", "introducedCommit": f"{8:040x}",
                 "fixSource": "keyword"},
                *[{"fixCommit": f"{100:040x}", "introducedCommit": f"{200 + index:040x}",
                   "fixSource": "keyword"} for index in range(1, 12)],
            ],
            "defectTypes": {"rule": "defect-type-rules-v1", "available": True,
                            "source": "szz", "total": 10, "unclassified": 6,
                            "counts": {"unclassified": 6, "configuration": 4}},
        },
    }
    version = "dirty-2024-01-10_2024-01-28"
    _write_manifest(root, "dirty", version, csv_path,
                    start_epoch=_epoch(10), end_epoch=_epoch(28), extra=extra)
    csv_before = csv_path.read_bytes()
    manifest_before = (root / "dirty" / f"{version}.json").read_bytes()

    report = dataset_quality.report_for_version(version, root=root)

    assert csv_path.read_bytes() == csv_before
    assert (root / "dirty" / f"{version}.json").read_bytes() == manifest_before
    assert _check(report, "completeness.field_missing.nd")["status"] == "problem"
    assert _check(report, "completeness.field_missing.nd")["hits"] == 1
    assert _check(report, "completeness.timestamp_missing")["hits"] == 1
    assert _check(report, "consistency.duplicate_commit")["hits"] == 1
    conflict = _check(report, "consistency.label_conflict")
    assert conflict["status"] == "problem" and conflict["hits"] == 2
    assert _check(report, "consistency.timestamp_after_cutoff")["hits"] == 3
    assert _check(report, "consistency.timestamp_before_first_commit")["hits"] == 1
    assert _check(report, "consistency.value_negative")["hits"] == 1
    assert _check(report, "consistency.value_negative")["status"] == "problem"
    assert _check(report, "consistency.nf_zero_la")["hits"] == 1
    assert _check(report, "consistency.entropy_bounds")["hits"] == 1
    assert _check(report, "consistency.ratio_bounds")["hits"] == 1
    mismatch = _check(report, "consistency.fix_field_mismatch")
    assert mismatch["status"] == "attention" and mismatch["hits"] == 2
    assert _check(report, "accuracy.fix_source_keyword")["status"] == "problem"
    assert _check(report, "accuracy.entangled_fix")["hits"] == 1
    assert _check(report, "accuracy.fix_many_introductions")["hits"] == 1
    assert _check(report, "accuracy.unclassified_defect")["hits"] == 6
    assert all(len(check["examples"]) <= 10 for check in report["checks"])
    assert report["source"]["rawRows"] == len(rows)


def test_kamei_2013_report_marks_missing_facts(tmp_path):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow("transactionid commitdate ns nm nf entropy la ld lt fix ndev pd npt exp rexp sexp bug".split())
    for number in range(1, 13):
        writer.writerow((number, f"2001/1/{number} 12:00", 1, 2, 3, 0.4,
                         0.12, 0.2, 123.2, 0, 2, 50, 0.5, 3, 2.2, 1, number % 2))
    csv_path = tmp_path / "columba.csv"
    csv_path.write_bytes(stream.getvalue().encode())
    manifest, _records = datasets.describe_source(
        csv_path.read_bytes(), csv_path, schema=KAMEI_2013_SCHEMA,
        dataset="columba", version_stamp="a1b2c3d4",
        extra={"usage": "import"})
    root = tmp_path / "datasets"
    target = root / "columba" / f"{manifest['version']}.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    report = dataset_quality.report_for_version(manifest["version"], root=root)

    assert report["source"]["kind"] == "publisher"
    assert _check(report, "completeness.field_missing.la")["status"] == "pass"
    assert _check(report, "completeness.label_immature")["status"] == "not_recorded"
    assert _check(report, "completeness.label_evidence_truncated")["status"] == "not_recorded"
    assert _check(report, "accuracy.fix_source_keyword")["status"] == "not_recorded"
    assert _check(report, "accuracy.unclassified_defect")["status"] == "not_recorded"
    assert _check(report, "consistency.fix_field_mismatch")["status"] == "not_recorded"
    assert report["dimensions"][0]["status"] == "pass"
    assert report["dimensions"][2]["status"] == "not_recorded"


def _labelled_fixture(tmp_path):
    root = tmp_path / "datasets"
    records = [
        {"id": f"{index:040x}", "epoch": _epoch(index), "time": _iso(_epoch(index)),
         "label": 1 if index in (1, 4) else 0, "metrics": dict(BASE)}
        for index in range(1, 5)
    ]
    csv_path = tmp_path / "labels.csv"
    csv_path.write_bytes(collect._csv_bytes(records, NAMES))
    manifest, parsed = datasets.describe_source(
        csv_path.read_bytes(), csv_path, schema="kamei14-git-v2", dataset="labels",
        cohort=collect.cohort("2024-01-01", "2024-01-05"))
    assert len(parsed) == 4
    observed, maturity = _epoch(4), 2
    entries = admission.build_status(parsed, observed, maturity)
    status_path = tmp_path / "labels.label-status.jsonl"
    status_bytes = admission.status_bytes(entries)
    status_path.write_bytes(status_bytes)
    status_meta = {"path": str(status_path), "sha256": sha256(status_bytes),
                   "records": len(entries), "rule": admission.STATUS_RULE}
    labeling = admission.declaration(
        label_rule="szz-full-v1",
        sample_window={"since": "2024-01-01", "until": "2024-01-05",
                       "startEpoch": _epoch(1), "endEpoch": _epoch(5)},
        observation_window={"fromEpoch": _epoch(1), "throughEpoch": observed,
                            "through": _iso(observed)},
        observed_through=observed, maturity_days=maturity,
        revision="d" * 40, revision_epoch=observed, history_status="complete",
        coverage={"complete": True, "truncated": False, "historyBounded": False,
                  "unresolvedRanges": 0, "reason": None},
        entries=entries, status_file=status_meta,
    )
    text_entries = [
        {"commit_id": f"{1:040x}", "truncated": False},
        {"commit_id": f"{2:040x}", "truncated": True},
    ]
    text_path = tmp_path / "labels.text.jsonl"
    text_bytes = b"\n".join(json.dumps(item).encode() for item in text_entries) + b"\n"
    text_path.write_bytes(text_bytes)
    defect_records = [
        {"fixCommit": f"{100:040x}", "primary": "unclassified", "types": []},
        {"fixCommit": f"{101:040x}", "primary": "configuration", "types": ["configuration"]},
        {"fixCommit": f"{102:040x}", "primary": "configuration", "types": ["configuration"]},
    ]
    defect_path = tmp_path / "labels.defect-types.jsonl"
    defect_bytes = b"\n".join(json.dumps(item).encode() for item in defect_records) + b"\n"
    defect_path.write_bytes(defect_bytes)
    evidence = [
        {"fixCommit": f"{100:040x}", "introducedCommit": f"{1:040x}", "fixSource": "keyword"},
        {"fixCommit": f"{101:040x}", "introducedCommit": f"{2:040x}", "fixSource": "issueRef"},
        {"fixCommit": f"{102:040x}", "introducedCommit": f"{3:040x}", "fixSource": "issue"},
    ]
    evidence_path = tmp_path / "labels.label-evidence.jsonl"
    evidence_bytes = b"\n".join(json.dumps(item).encode() for item in evidence) + b"\n"
    evidence_path.write_bytes(evidence_bytes)
    manifest.update({
        "labeling": labeling,
        "labelStatusFile": status_meta,
        "text": {"path": str(text_path), "sha256": sha256(text_bytes), "records": 2,
                 "rule": "diff-bound-v1", "truncated": 1, "skippedFiles": 0},
        "defectTypesFile": {"path": str(defect_path), "sha256": sha256(defect_bytes),
                            "records": 3, "rule": "defect-type-rules-v1"},
        "collection": {
            "kind": "git-repository",
            "window": {"since": "2024-01-01", "until": "2024-01-05",
                       "startEpoch": _epoch(1), "endEpoch": _epoch(5)},
            "repository": {"firstCommitSha": "e" * 40, "firstCommitEpoch": _epoch(1)},
            "labelEvidenceFile": {"path": str(evidence_path),
                                  "sha256": sha256(evidence_bytes),
                                  "records": len(evidence), "rule": "szz-full-v1"},
            "szz": {"truncated": False, "unresolvedRanges": 0,
                    "fixSignals": {"issue": 1, "issueRef": 1, "keyword": 1}},
            "defectTypes": {"rule": "defect-type-rules-v1", "available": True,
                            "source": "szz", "total": 3, "unclassified": 1,
                            "counts": {"unclassified": 1, "configuration": 2}},
        },
    })
    target = root / "labels" / f"{manifest['version']}.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return manifest["version"]


def test_label_maturity_text_and_accuracy_signals(tmp_path):
    root = tmp_path / "datasets"
    version = _labelled_fixture(tmp_path)

    report = dataset_quality.report_for_version(version, root=root)

    immature = _check(report, "completeness.label_immature")
    assert immature["hits"] == 2 and immature["status"] == "problem"
    assert _check(report, "completeness.label_observation_unknown")["hits"] == 0
    assert _check(report, "completeness.text_missing")["hits"] == 2
    assert _check(report, "completeness.text_truncated")["hits"] == 1
    source = _check(report, "accuracy.fix_source_keyword")
    assert source["hits"] == 1 and source["status"] == "attention"
    unclassified = _check(report, "accuracy.unclassified_defect")
    assert unclassified["hits"] == 1 and unclassified["status"] == "attention"
    assert unclassified["examples"][0]["commitId"] == f"{100:040x}"
    assert _check(report, "accuracy.entangled_fix")["status"] == "pass"
    assert _check(report, "accuracy.fix_many_introductions")["status"] == "pass"


def test_cache_and_curation_comparison(tmp_path):
    root = tmp_path / "datasets"
    csv_path = tmp_path / "source.csv"
    rows = [
        {"id": f"{index:040x}", "date": _epoch(index), "label": index % 2,
         "metrics": dict(BASE, nd="" if index == 3 else 2)}
        for index in range(1, 5)
    ]
    csv_path.write_bytes(_csv_text(rows))
    registered = datasets.register(
        csv_path, schema="kamei14-git-v2", dataset="source", root=root,
        cohort=collect.cohort("2024-01-01", "2024-01-05"))
    source_version = registered["version"]
    derived = curation.derive(
        source_version, {"version": 1, "rules": [{"id": "drop-missing", "fields": ["nd"]}]},
        root=root)
    derived_version = derived["dataset"]["version"]

    first = dataset_quality.report_for_version(source_version, root=root)
    second = dataset_quality.report_for_version(source_version, root=root)
    assert first is second or first["generatedAt"] == second["generatedAt"]
    assert _check(first, "completeness.field_missing.nd")["hits"] == 1

    compared = dataset_quality.report_for_version(
        derived_version, root=root, compare_to=source_version)
    comparison = compared["comparison"]
    assert comparison["available"] is True
    item = next(check for check in comparison["checks"]
                if check["id"] == "completeness.field_missing.nd")
    assert item["sourceHits"] == 1 and item["hits"] == 0 and item["deltaHits"] == -1

    manifest_path = root / "source" / f"{source_version}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["citation"] = "changed citation"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    changed = dataset_quality.report_for_version(source_version, root=root)
    assert changed["manifestSha256"] != first["manifestSha256"]


def _app_workspace(tmp_path, root):
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    return storage, create_app(tmp_path / "missing", database=storage.path,
                               artifact_root=tmp_path / "artifacts", dataset_root=root)


def test_user_and_admin_quality_permissions(tmp_path):
    root = tmp_path / "datasets"
    csv_path = tmp_path / "perm.csv"
    csv_path.write_bytes(_csv_text([
        {"id": f"{index:040x}", "date": _epoch(index), "label": index % 2,
         "metrics": dict(BASE)} for index in range(1, 5)]))
    registered = datasets.register(csv_path, schema="kamei14-git-v2", dataset="perm",
                                   root=root, cohort=collect.cohort("2024-01-01", "2024-01-05"))
    version = registered["version"]
    storage, app = _app_workspace(tmp_path, root)
    url = f"/api/v1/user/datasets/{version}/quality-report"

    with TestClient(app) as owner:
        assert owner.post("/api/user/register",
                          json={"username": "owner", "password": "secret-pass-1"}).status_code == 201
        manifest_path = root / "perm" / f"{version}.json"
        store.import_dataset(csv_path, manifest_path, storage)
        assert owner.get(url).status_code == 403
        storage.set_dataset_share(version, True, "admin")
        assert owner.get(url).status_code == 200
        storage.set_dataset_share(version, False, "admin")
        assert owner.get(url).status_code == 403

        storage.add_dataset_owner(version, "owner")
        comparison = datasets.register(
            csv_path, schema="kamei14-git-v2", dataset="unshared",
            root=root, cohort=collect.cohort("2024-01-01", "2024-01-05"),
        )
        assert owner.get(url, params={"compareTo": comparison["version"]}).status_code == 403
        response = owner.get(url)
        assert response.status_code == 200, response.text
        assert response.json()["reportId"] == "dataset-quality-v1"

    with TestClient(app) as stranger:
        assert stranger.post("/api/user/register",
                             json={"username": "stranger", "password": "secret-pass-2"}).status_code == 201
        assert stranger.get(url).status_code == 403

    with TestClient(app) as anonymous:
        assert anonymous.get(url).status_code == 401

    with AdminTestClient(app) as admin:
        response = admin.get(f"/api/admin/datasets/{version}/quality-report")
        assert response.status_code == 200, response.text
        assert response.json()["datasetVersion"] == version


def test_incomplete_fix_membership_cannot_report_mismatches(tmp_path):
    root = tmp_path / "datasets"
    csv_path = tmp_path / "capped.csv"
    missing_fix = "a" * 40
    csv_path.write_bytes(_csv_text([
        {"id": missing_fix, "date": _epoch(5), "label": 0, "metrics": dict(BASE, fix=1)},
    ]))
    retained = [{"fixCommit": f"{index:040x}"} for index in range(1, 501)]
    _write_manifest(
        root, "capped", "capped-2024-01-01_2024-01-10", csv_path, start_epoch=_epoch(1), end_epoch=_epoch(10),
        extra={"collection": {
            "kind": "git-repository",
            "szz": {"fixCommits": 501, "fixSignals": {"issue": 1, "keyword": 500}},
            "fixSignals": retained,
        }},
    )

    report = dataset_quality.report_for_version("capped-2024-01-01_2024-01-10", root=root)

    mismatch = _check(report, "consistency.fix_field_mismatch")
    assert mismatch["status"] == "not_recorded"
    assert mismatch["hits"] is None
    assert mismatch["examples"] == []
    assert _check(report, "accuracy.fix_source_keyword")["hits"] == 500
