"""SZZ flow projection: frozen metadata, verified evidence and honest gaps."""
import json
import os
import subprocess
from pathlib import Path

from jit_baseline.services import szz_flow


def manifest(*, rule="szz-full-v1", stats=None, evidence=None, collection=True,
             dataset="demo", revision="a" * 40, sample_window=None):
    stats = stats or {
        "rule": rule, "mode": "full", "fixCommits": 3, "labeledCommits": 2,
        "evidencePairs": len(evidence or []), "unresolvedRanges": 1,
        "skippedFiles": 2, "skippedExcluded": 1, "skippedWhitespace": 0,
        "skippedNoiseLines": 1, "skippedDocsOnly": 0, "outsideWindow": 4,
        "budgetSeconds": 120, "truncated": False, "budgetHits": {},
        "fixSignals": {"issue": 1, "issueRef": 1, "keyword": 1},
        "issueLookup": {"attempted": 2, "succeeded": 2, "failed": 0, "unavailable": 0},
    }
    collection_value = {
        "repository": {"head": revision, "branch": "main", "resolvedBranch": "main"},
        "window": sample_window or {"since": "2024-01-01", "until": "2024-01-31",
                                    "startEpoch": 1704067200, "endEpoch": 1706659200},
        "szz": stats,
        "labelEvidence": evidence or [],
        "fixSignals": [{
            "fixCommit": "f" * 40, "source": "issue", "issueRefs": [12],
            "issues": [{"number": 12, "title": "repair parser", "state": "closed",
                        "labels": ["bug"], "kind": "issue",
                        "url": "https://github.com/example/repo/issues/12"}],
            "fixTime": "2024-01-03T00:00:00Z",
        }],
    }
    labeling = {
        "sampleWindow": sample_window or {"since": "2024-01-01", "until": "2024-01-31",
                                          "startEpoch": 1704067200, "endEpoch": 1706659200},
        "observationWindow": {"fromEpoch": 1704067200, "throughEpoch": 1706659200,
                              "through": "2024-01-31"},
        "observedThrough": 1706659200, "observedThroughIso": "2024-01-31T00:00:00Z",
        "maturityDays": 90, "revision": revision, "historyStatus": "complete",
        "coverage": {"complete": True, "truncated": False, "historyBounded": False,
                     "unresolvedRanges": 1},
        "counts": {"positive": 2, "unobserved": 3, "immature": 1},
    }
    result = {
        "dataset": dataset,
        "publisher": "collected",
        "url": "https://github.com/example/repo",
        "label": {"rule": rule, "limitations": ["不是缺陷概率"]},
        "labeling": labeling,
        "labelRule": rule,
    }
    if collection:
        result["collection"] = collection_value
    return result


def test_full_flow_projects_steps_statistics_and_paginated_evidence():
    evidence = [
        {"introducedCommit": "a" * 40, "fixCommit": "b" * 40, "path": "pkg/a.py",
         "lineRanges": [[3, 4]], "parentRanges": [[8, 9]],
         "fixTime": "2024-01-03T00:00:00Z", "fixSource": "issue", "issueRefs": [12]},
        {"introducedCommit": "c" * 40, "fixCommit": "d" * 40, "path": "pkg/b.py",
         "lineRanges": [[10, 10]], "parentRanges": [[12, 12]],
         "fixTime": "2024-01-04T00:00:00Z", "fixSource": "keyword", "issueRefs": []},
    ]
    flow = szz_flow.build_szz_flow(manifest(evidence=evidence), "demo-v1", offset=0, limit=1)
    assert flow["available"] is True
    assert flow["schema"] == "dataset-szz-flow-v1"
    assert flow["mode"] == "full"
    assert flow["rule"] == "szz-full-v1"
    assert flow["evidence"]["total"] == 2
    assert len(flow["evidence"]["items"]) == 1
    assert flow["evidence"]["items"][0]["lineRanges"] == [[3, 4]]
    assert flow["labelCounts"]["positive"] == 2
    assert {step["id"] for step in flow["flow"]["steps"]} == {
        "revision", "fix", "blame", "filter", "window", "label", "metadata",
    }
    assert any(gap["code"] == "unresolved-ranges" for gap in flow["gaps"])
    assert any(gap["code"] == "outside-window" for gap in flow["gaps"])
    assert flow["signals"]["items"][0]["metadataStatus"] == "snapshot"
    second = szz_flow.build_szz_flow(manifest(evidence=evidence), "demo-v1", offset=1, limit=1)
    assert second["evidence"]["items"][0]["fixCommit"] == "d" * 40


def test_simple_flow_is_file_level_and_does_not_invent_line_ranges():
    evidence = [{
        "introducedCommit": "a" * 40, "fixCommit": "b" * 40, "path": "pkg/a.py",
        "fixTime": "2024-01-03T00:00:00Z",
    }]
    stats = {
        "rule": "szz-simple-v1", "pattern": r"(?i)\bfix\b", "fixCommits": 1,
        "labeledCommits": 1, "unresolved": {"noEarlierChange": 0, "outsideWindow": 0},
        "truncated": False,
    }
    flow = szz_flow.build_szz_flow(
        manifest(rule="szz-simple-v1", stats=stats, evidence=evidence), "demo-simple",
    )
    assert flow["mode"] == "simple"
    assert flow["evidence"]["items"][0]["lineRanges"] is None
    ids = [step["id"] for step in flow["flow"]["steps"]]
    assert "blame" in ids and "filter" not in ids
    assert "文件最后修改回溯" == next(
        step["title"] for step in flow["flow"]["steps"] if step["id"] == "blame")
    assert any("没有行号" in item for item in flow["flow"]["current"]["differences"])


def test_imported_csv_has_no_szz_collection_and_reports_the_gap():
    flow = szz_flow.build_szz_flow(manifest(collection=False), "imported-v1")
    assert flow["available"] is False
    assert flow["reason"]["code"] == "no-collection"
    assert flow["flow"]["steps"] == []
    assert len(flow["flow"]["methods"]) == 3
    assert flow["evidence"]["total"] == 0


def test_missing_evidence_file_keeps_run_stats_but_masks_items(tmp_path):
    item = manifest(evidence=[])
    item["labelEvidenceFile"] = {"path": str(tmp_path / "missing.jsonl"),
                                 "sha256": "0" * 64, "records": 1}
    flow = szz_flow.build_szz_flow(item, "demo-v1")
    assert flow["available"] is False
    assert flow["reason"]["code"] == "evidence-unavailable"
    assert flow["stats"]["fixCommits"] == 3
    assert flow["evidence"]["total"] == 0
    assert any(gap["code"] == "evidence-file-missing" for gap in flow["gaps"])


def test_comparisons_require_same_dataset_revision_window_and_visibility():
    current = manifest(evidence=[], dataset="demo")
    line = manifest(rule="szz-line-v1", evidence=[], dataset="demo")
    simple = manifest(rule="szz-simple-v1", evidence=[], dataset="demo")
    other_window = manifest(rule="szz-simple-v1", evidence=[], dataset="demo",
                            sample_window={"since": "2024-02-01", "until": "2024-02-29",
                                           "startEpoch": 1706745600, "endEpoch": 1709164800})
    other_dataset = manifest(rule="szz-line-v1", evidence=[], dataset="other")
    registry = {
        "current": current, "line": line, "simple": simple,
        "other-window": other_window, "other-dataset": other_dataset,
    }
    rows = szz_flow.comparison_runs(current, "current", registry, {"current", "line", "simple"})
    assert [row["mode"] for row in rows] == ["line", "simple"]
    hidden = szz_flow.comparison_runs(current, "current", registry, {"current", "line"})
    assert [row["version"] for row in hidden] == ["line"]


def _git(repo, *args, env=None):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, env=env)


def test_collect_and_project_a_replayable_git_repository(tmp_path):
    from jit_baseline.ml.collect import collect

    repo = tmp_path / "repository"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "szz@example.com")
    _git(repo, "config", "user.name", "SZZ Test")
    (repo / "app.py").write_text("one\ntwo\nthree\nfour\nfive\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "initial",
         env={**os.environ, "GIT_AUTHOR_DATE": "2024-01-01T00:00:00+0000",
              "GIT_COMMITTER_DATE": "2024-01-01T00:00:00+0000"})
    introduced = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True,
                                capture_output=True, text=True).stdout.strip()
    (repo / "app.py").write_text("one\nbuggy\nthree\nfour\nfive\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "fix: repair second line",
         env={**os.environ, "GIT_AUTHOR_DATE": "2024-01-03T00:00:00+0000",
              "GIT_COMMITTER_DATE": "2024-01-03T00:00:00+0000"})
    fix = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True,
                         capture_output=True, text=True).stdout.strip()

    collected = collect(str(repo), since="2024-01-01", until="2024-01-10",
                        szz="line", maturity_days=0)
    item = {
        "dataset": "szz-replay",
        "collection": collected["collection"],
        "label": collected["collection"]["label"],
        "labeling": collected["observation"],
        "labelRule": collected["collection"]["label"]["rule"],
    }
    flow = szz_flow.build_szz_flow(item, "szz-replay-v1")
    assert flow["available"] is True
    assert flow["mode"] == "line"
    assert flow["stats"]["fixCommits"] >= 1
    assert flow["evidence"]["total"] >= 1
    pair = flow["evidence"]["items"][0]
    assert pair["introducedCommit"] == introduced
    assert pair["fixCommit"] == fix
    assert pair["path"] == "app.py"
    assert pair["lineRanges"]
    assert flow["flow"]["steps"][0]["state"] == "observed"
    assert flow["labelCounts"]["positive"] >= 1


def test_szz_endpoint_enforces_dataset_access_and_evidence_pagination(tmp_path):
    from fastapi.testclient import TestClient

    from jit_baseline.api import create_app
    from jit_baseline.catalog_storage import CatalogStorage
    from jit_baseline.data import parse_source, sha256
    from jit_baseline.datasets import register

    root = tmp_path / "registry"
    root.mkdir()
    seed = tmp_path / "seed.csv"
    seed.write_text(
        "commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld\n"
        + "a" * 40 + ",1704067200,1,1,1,1,0.2,3,1\n"
        + "b" * 40 + ",1704153600,0,2,1,2,0.3,4,2\n",
        encoding="utf-8",
    )
    registered = register(seed, dataset="szz-demo", schema="openstack-six-v1", root=root,
                          cohort={"startEpochInclusive": 0, "endEpochExclusive": 2000000000,
                                  "addedLinesGreaterThan": 0, "maxChurnInclusive": 10000,
                                  "maxFilesInclusive": 100})
    version = registered["version"]
    manifest_path = root / "szz-demo" / f"{version}.json"
    item = manifest(evidence=[])
    evidence = [
        {"introducedCommit": "a" * 40, "fixCommit": "b" * 40, "path": "pkg/a.py",
         "lineRanges": [[3, 4]], "parentRanges": [[8, 9]],
         "fixTime": "2024-01-03T00:00:00Z", "fixSource": "issue", "issueRefs": [12]},
        {"introducedCommit": "c" * 40, "fixCommit": "d" * 40, "path": "pkg/b.py",
         "lineRanges": [[10, 10]], "parentRanges": [[12, 12]],
         "fixTime": "2024-01-04T00:00:00Z", "fixSource": "keyword", "issueRefs": []},
    ]
    sidecar = manifest_path.with_name(manifest_path.stem + ".label-evidence.jsonl")
    sidecar.write_text("\n".join(json.dumps(row) for row in evidence) + "\n", encoding="utf-8")
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    document["collection"] = item["collection"]
    document["collection"]["labelEvidence"] = evidence
    document["label"] = {"rule": "szz-full-v1", "statusCounts": {"positive": 1, "unobserved": 1, "immature": 0}}
    document["labelRule"] = "szz-full-v1"
    document["labelEvidenceFile"] = {
        "path": str(sidecar), "sha256": sha256(sidecar.read_bytes()), "records": 2,
    }
    manifest_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    records, _ = parse_source(seed.read_bytes(), document["schemaName"], document["cohort"])
    storage.import_dataset(document, records)

    with TestClient(create_app(tmp_path / "missing", database=storage.path,
                               artifact_root=tmp_path / "artifacts", dataset_root=root)) as client:
        assert client.get(f"/api/v1/user/datasets/{version}/szz").status_code == 401
        assert client.post("/api/user/register", json={"username": "reader", "password": "test-password"}).status_code == 201
        storage.add_dataset_owner(version, "reader")
        response = client.get(f"/api/v1/user/datasets/{version}/szz?limit=1")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["mode"] == "full"
        assert body["evidence"]["total"] == 2
        assert len(body["evidence"]["items"]) == 1
        assert body["evidence"]["items"][0]["lineRanges"] == [[3, 4]]
        assert client.get(f"/api/v1/user/datasets/{version}/szz?limit=0").status_code in (400, 422)
        assert client.get(f"/api/v1/user/datasets/{version}/szz?limit=51").status_code in (400, 422)
        assert client.get(f"/api/v1/user/datasets/{version}/szz?offset=-1").status_code in (400, 422)
        client.post("/api/user/logout")
        assert client.post("/api/user/register", json={"username": "other", "password": "test-password"}).status_code == 201
        assert client.get(f"/api/v1/user/datasets/{version}/szz").status_code == 403
