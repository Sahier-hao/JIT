import json
from pathlib import Path

from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage


def test_multilanguage_capabilities_are_read_only_and_expose_no_models(tmp_path):
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    app = create_app(database=storage.path, artifact_root=tmp_path / "artifacts")
    with TestClient(app) as client:
        response = client.get("/api/v1/capabilities/multilanguage")

    assert response.status_code == 200
    body = response.json()
    assert body["schema"] == "multilanguage-jit-capabilities-v1"
    assert body["modelSelection"] == "not-available"
    assert body["selectableModels"] == []
    evidence = body["endToEndEvidence"]
    directory = Path(__file__).resolve().parents[2] / "docs/evidence/improve-multilanguage-rigor"
    assert evidence == json.loads((directory / "end-to-end-evidence.json").read_text(encoding="utf-8"))
    # 冻结标签旁车中已纳入且已成熟的正例，排除观察期不足的正例。
    assert {repo["repository"]: repo["eligiblePositives"] for repo in evidence["repositories"]} == {
        "pallets/flask": 418, "axios/axios": 427, "apache/commons-lang": 573,
    }
    assert all(repo["pr"]["scoredCommits"] == repo["pr"]["totalCommits"]
               for repo in evidence["repositories"])
    assert all(repo["rigor"]["bootstrap"]["runs"] == 1000
               for repo in evidence["repositories"])
    assert {item["id"] for item in body["languages"]} == {
        "java", "javascript", "typescript", "python", "c", "cpp", "go",
    }
    assert all(item["status"] != "release-qualified" for item in body["languages"])


def _end_to_end_evidence(status="completed"):
    return {
        "schema": "multilanguage-jit-e2e-evidence-v1",
        "boundaries": [],
        "validatedAt": "2026-12-13",
        "protocol": "temporal-70-15-15",
        "repositories": [{
            "id": "python-flask", "language": "Python", "repository": "pallets/flask",
            "revision": "49943b5a94413a530761350f04e896f76e8d620e",
            "datasetVersion": "kamei14-git-v2-flask-2016-01-02_2024-11-27",
            "records": 1769, "positives": 124, "eligibleRecords": 1731,
            "eligiblePositives": 124, "window": "2016–2024",
            "testMembers": 265, "testPositives": 15, "textRecords": 1829,
            "textTruncated": 195, "limitations": [], "totalSeconds": 12.5,
            "predictionEvaluation": None, "branchAnalysis": None,
            "quality": {"completeness": "problem", "consistency": "problem",
                        "accuracy": "problem"},
            "pr": {"number": 5918, "baseSha": "a" * 40, "headSha": "b" * 40,
                   "scoredCommits": 1, "totalCommits": 1, "scoredLines": 4,
                   "filesWithLines": 1},
            "methods": [{
                "method": "logistic-regression-l2-v1", "label": "逻辑回归",
                "status": status, "available": status == "completed",
                "averagePrecision": 0.4 if status == "completed" else None,
                "rocAuc": 0.7 if status == "completed" else None,
                "recall20Loc": 0.3 if status == "completed" else None,
                "popt": 0.6 if status == "completed" else None,
                "seconds": 12.5, "records": 265, "positives": 15,
                "reason": None if status == "completed" else "训练失败",
            }],
        }],
    }


def _rigor():
    def interval(low, high):
        return {"low": low, "high": high, "validRuns": 1000}

    def comparison(delta, low, high, verdict="no-significant-difference"):
        return {"delta": delta, "low": low, "high": high, "validRuns": 1000,
                "verdict": verdict}

    return {
        "schema": "multilanguage-jit-rigor-v1",
        "bootstrap": {"runs": 1000, "seed": 2026, "confidence": 0.95},
        "intersection": {"members": 94, "positives": 11, "memberSha256": "a" * 64},
        "methods": {
            "logistic-regression-l2-v1": {
                "metrics": {"averagePrecision": 0.4, "rocAuc": 0.7,
                            "recall20Loc": 0.3, "popt": 0.6},
                "intervals": {
                    "averagePrecision": interval(0.3, 0.5),
                    "rocAuc": interval(0.6, 0.8),
                    "recall20Loc": interval(0.1, 0.5),
                    "popt": interval(0.5, 0.7),
                },
                "comparisons": {
                    "time": {name: comparison(0.01, -0.02, 0.04)
                             for name in ("averagePrecision", "rocAuc",
                                          "recall20Loc", "popt")},
                    "random": {name: comparison(0.01, -0.02, 0.04)
                               for name in ("averagePrecision", "rocAuc",
                                            "recall20Loc", "popt")},
                },
                "comparisonSummary": "时间顺序：四项均无显著差异；随机顺序：四项均无显著差异",
            },
        },
        "limitations": ["区间来自测试提交的有放回重采样"],
    }


def test_capabilities_accept_rigor(tmp_path):
    import json

    from jit_baseline.multilanguage import load_capabilities

    evidence = _end_to_end_evidence()
    evidence["repositories"][0]["rigor"] = _rigor()
    source = tmp_path / "capabilities.json"
    source.write_text(json.dumps({
        "schema": "multilanguage-jit-capabilities-v1",
        "languages": [], "methods": [], "selectableModels": [],
        "endToEndEvidence": evidence,
    }), encoding="utf-8")
    value = load_capabilities(source)
    rigor = value["endToEndEvidence"]["repositories"][0]["rigor"]
    assert rigor["intersection"]["members"] == 94
    assert rigor["methods"]["logistic-regression-l2-v1"]["intervals"][
        "averagePrecision"]["low"] == 0.3


def test_capabilities_reject_invalid_rigor(tmp_path):
    import json

    import pytest

    from jit_baseline.data import BaselineError
    from jit_baseline.multilanguage import load_capabilities

    cases = []
    value = _rigor()
    value["bootstrap"]["runs"] = 999
    cases.append(value)
    value = _rigor()
    value["intersection"]["positives"] = 94
    cases.append(value)
    value = _rigor()
    value["methods"]["logistic-regression-l2-v1"]["intervals"][
        "averagePrecision"] = {"low": 0.6, "high": 0.5, "validRuns": 1000}
    cases.append(value)
    value = _rigor()
    value["methods"]["logistic-regression-l2-v1"]["comparisons"]["time"][
        "averagePrecision"]["verdict"] = "significant"
    cases.append(value)
    for rigor in cases:
        evidence = _end_to_end_evidence()
        evidence["repositories"][0]["rigor"] = rigor
        source = tmp_path / "capabilities.json"
        source.write_text(json.dumps({
            "schema": "multilanguage-jit-capabilities-v1",
            "languages": [], "methods": [], "selectableModels": [],
            "endToEndEvidence": evidence,
        }), encoding="utf-8")
        with pytest.raises(BaselineError) as caught:
            load_capabilities(source)
        assert caught.value.code == "MULTILANG_CAPABILITIES_INVALID"


def test_capabilities_accept_end_to_end_evidence(tmp_path):
    import json

    from jit_baseline.multilanguage import load_capabilities

    source = tmp_path / "capabilities.json"
    source.write_text(json.dumps({
        "schema": "multilanguage-jit-capabilities-v1",
        "languages": [], "methods": [], "selectableModels": [],
        "endToEndEvidence": _end_to_end_evidence(),
    }), encoding="utf-8")
    value = load_capabilities(source)
    assert value["endToEndEvidence"]["repositories"][0]["methods"][0]["averagePrecision"] == 0.4


def test_capabilities_reject_invalid_end_to_end_evidence(tmp_path):
    import json

    import pytest

    from jit_baseline.data import BaselineError
    from jit_baseline.multilanguage import load_capabilities

    source = tmp_path / "capabilities.json"
    source.write_text(json.dumps({
        "schema": "multilanguage-jit-capabilities-v1",
        "languages": [], "methods": [], "selectableModels": [],
        "endToEndEvidence": _end_to_end_evidence(status="completed") | {
            "repositories": [{
                **_end_to_end_evidence()["repositories"][0],
                "methods": [{
                    **_end_to_end_evidence()["repositories"][0]["methods"][0],
                    "averagePrecision": 1.5,
                }],
            }]
        },
    }), encoding="utf-8")
    with pytest.raises(BaselineError) as caught:
        load_capabilities(source)
    assert caught.value.code == "MULTILANG_CAPABILITIES_INVALID"


def test_evidence_requires_complete_fields_and_strict_values():
    import pytest

    from jit_baseline.data import BaselineError
    from jit_baseline.multilanguage import _validate_end_to_end

    for key in ("window", "testMembers", "textRecords", "branchAnalysis",
                "predictionEvaluation", "totalSeconds", "limitations"):
        evidence = _end_to_end_evidence()
        del evidence["repositories"][0][key]
        with pytest.raises(BaselineError, match=key):
            _validate_end_to_end(evidence)
    for key, value in (("textRecords", True), ("totalSeconds", -1), ("limitations", [""]),
                       ("revision", "abc"), ("branchAnalysis", 3)):
        evidence = _end_to_end_evidence()
        evidence["repositories"][0][key] = value
        with pytest.raises(BaselineError, match=key):
            _validate_end_to_end(evidence)
