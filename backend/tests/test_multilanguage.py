from pathlib import Path

import json
import pytest

from jit_baseline.errors import BaselineError
from jit_baseline.multilang_languages import (language_for_path, language_summary,
                                              SUPPORTED_LANGUAGES)
from jit_baseline.multilang_matrix import (_blocked_cell, _cell_from_run, _gate,
                                           _repository_gate, _run_repository_count)
from jit_baseline.multilanguage import (PRIOR_USE_CLASSES, _comparison,
                                        capabilities_from_evaluation, load_capabilities,
                                        load_registry)
from jit_baseline.research.line_candidates import _commit_metrics, _score_rows


def test_ambiguous_header_requires_explicit_c_or_cpp_hint():
    assert language_for_path("include/fmt/format.h", hint="cpp") == "cpp"
    assert language_for_path("src/redis.h", hint="c") == "c"
    assert language_for_path("include/unknown.h") == "other"
    assert language_for_path("src/main.go") == "go"
    assert language_for_path("src/component.tsx") == "typescript"


def test_language_summary_separates_commit_and_file_language():
    summary = language_summary(
        ["src/a.ts", "src/b.js", "include/header.h", "LICENSE"],
        [{"path": "src/a.ts", "added": 2, "deleted": 0},
         {"path": "src/b.js", "added": 1, "deleted": 0},
         {"path": "include/header.h", "added": 3, "deleted": 1},
         {"path": "LICENSE", "added": 1, "deleted": 0}],
        hint="cpp",
    )
    assert summary["commitLanguages"] == ["cpp", "javascript", "typescript"]
    assert summary["mixedLanguage"] is True
    assert summary["languageByPath"]["include/header.h"] == "cpp"
    assert summary["unknownLanguageFiles"] == 1


def test_registry_has_exactly_seven_languages_and_each_has_an_entry():
    registry = load_registry()
    assert tuple(registry["languages"]) == SUPPORTED_LANGUAGES
    assert all(registry["languages"][language]["entries"] for language in SUPPORTED_LANGUAGES)


def test_registry_prior_use_class_is_structured():
    registry = load_registry()
    for language in SUPPORTED_LANGUAGES:
        for entry in registry["languages"][language]["entries"]:
            assert entry["priorUseClass"] in PRIOR_USE_CLASSES


def test_registry_rejects_unknown_prior_use_class(tmp_path):
    registry = load_registry()
    registry["languages"]["python"]["entries"][0]["priorUseClass"] = "maybe-seen"
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(registry, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(BaselineError) as raised:
        load_registry(path)
    assert raised.value.code == "MULTILANG_REGISTRY_INVALID"


def test_non_java_author_methods_are_explicitly_blocked_by_input_contract():
    gates = {
        "minimumTestPositives": 20,
        "minimumCommitsWithPositives": 20,
        "minimumCandidateLines": 1000,
        "minimumRepositoriesForGeneralization": 2,
    }
    cell = _blocked_cell("deepjit", "java", {"status": "ready", "id": "java-demo"},
                         "DeepJIT 作者数据是 Python OpenStack",
                         gates=gates, repositories=1)
    assert cell["material"] is True
    assert cell["inputContract"] is False
    assert cell["lineOutput"] is False
    assert cell["smokeType"] == "c"
    assert cell["runId"] is None
    assert "Python OpenStack" in cell["blocker"]


def test_gates_are_executed_from_frozen_thresholds():
    gates = {
        "minimumTestPositives": 20,
        "minimumCommitsWithPositives": 20,
        "minimumCandidateLines": 1000,
        "minimumRepositoriesForGeneralization": 2,
    }
    assert _gate("commit", {"testPositives": 19}, gates)["passed"] is False
    assert _gate("commit", {"testPositives": 20}, gates)["passed"] is True
    line = _gate("line", {"commitsWithPositives": 19, "candidates": 1000}, gates)
    assert line["passed"] is False
    assert _repository_gate(1, gates)["passed"] is False
    assert _repository_gate(2, gates)["passed"] is True


def test_repository_gate_counts_only_selected_variant_runs():
    runs = [
        {"method": "kamei", "language": "python", "status": "completed",
         "datasetVariant": "local-kamei14-git-v2",
         "split": {"memberSha256": "a" * 64}},
        {"method": "kamei", "language": "python", "status": "completed",
         "datasetVariant": "local-kamei14-git-v2",
         "split": {"memberSha256": "b" * 64}},
        {"method": "kamei", "language": "python",
         "datasetVariant": "other-variant",
         "split": {"memberSha256": "c" * 64}},
    ]
    selected = {"datasetVariant": "local-kamei14-git-v2"}
    assert _run_repository_count(runs, "kamei", "python", selected) == 2


def test_cell_from_run_keeps_author_line_metrics_separate(tmp_path):
    run_dir = tmp_path / "java" / "jitline" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "metrics.json").write_text(json.dumps({
        "commit": {"samples": 500, "positives": 30, "metrics": {"averagePrecision": {"value": 0.4}}},
        "line": {"samples": 600, "positives": 10,
                 "coverage": {"testPositiveCommits": 30}},
    }), encoding="utf-8")
    run = {
        "runId": "run-1", "directory": str(run_dir), "status": "completed",
        "method": "jitline", "language": "java", "datasetVariant": "jitfine-baseline",
        "smokeType": "b", "authorProtocol": False, "messageOnly": False,
        "materialHashes": {"candidate": "a" * 64},
    }
    gates = {
        "minimumTestPositives": 20,
        "minimumCommitsWithPositives": 20,
        "minimumCandidateLines": 1000,
        "minimumRepositoriesForGeneralization": 2,
    }
    cell = _cell_from_run("jitline", "java", run, {"status": "ready", "id": "java-demo"},
                          gates, repositories=1)
    assert cell["realSmoke"] is True
    assert cell["smokeType"] == "b"
    assert cell["authorLineMetrics"]["lineMetricsSource"] == "method-output"
    assert cell["authorLineMetrics"]["methodOutput"] is True
    assert cell["authorLineMetrics"]["gitLine"] is None
    assert cell["lineMetricsSource"] == "method-output"
    assert cell["formalEvaluation"] is False
    assert cell["formalGate"]["line"]["checks"][1]["actual"] == 600


def test_file_order_metrics_keep_hit_at_k_and_positive_recall_distinct():
    rows = [
        {"id": "a", "commitId": "c1", "path": "a.py", "line": 1,
         "text": "x", "labelStatus": "positive"},
        {"id": "b", "commitId": "c1", "path": "a.py", "line": 2,
         "text": "y", "labelStatus": "unobserved"},
        {"id": "c", "commitId": "c1", "path": "a.py", "line": 3,
         "text": "z", "labelStatus": "positive"},
        {"id": "d", "commitId": "c2", "path": "b.py", "line": 1,
         "text": "p", "labelStatus": "unobserved"},
        {"id": "e", "commitId": "c2", "path": "b.py", "line": 2,
         "text": "q", "labelStatus": "positive"},
    ]
    metrics = _commit_metrics(rows, _score_rows(rows, "file-order-v1"))
    assert metrics["ordering"] == "score-desc,path-asc,line-asc"
    assert metrics["mrr"] == 0.75
    assert metrics["firstPositiveMeanRank1Based"] == 1.5
    assert metrics["hitAtK"]["hitAt1"] == 0.5
    assert metrics["hitAtK"]["hitAt5"] == 1.0
    assert metrics["positiveRecallAtK"]["positiveRecallAt1"] == 1 / 3
    assert metrics["positiveRecallAtK"]["positiveRecallAt5"] == 1.0
    assert metrics["top"]["top1"] == 0.5
    assert metrics["top"]["top5"] == 1.0


def test_comparison_refuses_ranking_when_members_and_candidates_differ():
    languages = {
        "java": {
            "commitBaseline": [{
                "status": "succeeded", "dataset": "java-demo",
                "testMembers": 10, "testPositives": 2,
                "split": {"memberSha256": "a" * 64},
            }],
        },
    }
    evidence = {
        "deepjit": {"samples": 11, "positives": 3},
        "jitlineBaseline": {"commit": {"samples": 12, "positives": 4},
                            "line": {"samples": 5, "positives": 1}},
        "jitfineSmoke": {"commit": {"samples": 2, "positives": 1},
                         "line": {"samples": 1, "positives": 1}},
        "jitsmartProjectSmoke": {"commit": {"samples": 4, "positives": 2},
                                 "line": {"samples": 3, "positives": 1}},
    }
    result = _comparison(evidence, languages, {})
    assert result["commit"]["directlyComparable"] is False
    assert result["line"]["directlyComparable"] is False
    assert result["commit"]["methods"][0]["members"][0]["memberSha256"] == "a" * 64
    assert "作者" in result["line"]["reason"] or "作者" in result["commit"]["reason"]


def test_capabilities_are_generated_from_evaluation_and_bound_to_evidence(tmp_path):
    report = {
        "generatedUtc": "2026-11-30T00:00:00+00:00",
        "gates": {"minimumTestPositives": 20, "minimumCommitsWithPositives": 20,
                  "minimumCandidateLines": 1000,
                  "minimumRepositoriesForGeneralization": 2},
        "languages": {
            language: {"datasets": [], "commitBaseline": [], "lineBaselines": []}
            for language in SUPPORTED_LANGUAGES
        },
        "methodMatrix": [],
        "limitations": [],
    }
    work = Path(__file__).resolve().parents[1] / ".pytest-tmp" / "capabilities" / tmp_path.name
    work.mkdir(parents=True, exist_ok=True)
    status = work / "status.json"
    status.write_text('{"ok": true}', encoding="utf-8")
    result = capabilities_from_evaluation(report, work)
    assert result["selectableModels"] == []
    assert result["evidence"]["statusSha256"]
    assert len(result["languages"]) == 7
    path = tmp_path / "capabilities.json"
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    assert load_capabilities(path)["schema"] == "multilanguage-jit-capabilities-v1"
    result["evidence"]["statusSha256"] = "0" * 64
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(BaselineError) as raised:
        load_capabilities(path)
    assert raised.value.code == "MULTILANG_CAPABILITIES_INVALID"


def test_capabilities_reject_non_release_model(tmp_path):
    report = {
        "generatedUtc": "2026-11-30T00:00:00+00:00",
        "gates": {"minimumTestPositives": 20, "minimumCommitsWithPositives": 20,
                  "minimumCandidateLines": 1000,
                  "minimumRepositoriesForGeneralization": 2},
        "languages": {
            language: {"datasets": [], "commitBaseline": [], "lineBaselines": []}
            for language in SUPPORTED_LANGUAGES
        },
        "methodMatrix": [],
        "limitations": [],
    }
    work = Path(__file__).resolve().parents[1] / ".pytest-tmp" / "capabilities" / tmp_path.name
    work.mkdir(parents=True, exist_ok=True)
    status = work / "status.json"
    status.write_text('{"ok": true}', encoding="utf-8")
    result = capabilities_from_evaluation(report, work)
    result["selectableModels"] = [{"modelId": "research-only", "releaseStatus": "research"}]
    path = tmp_path / "capabilities.json"
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(BaselineError):
        load_capabilities(path)
