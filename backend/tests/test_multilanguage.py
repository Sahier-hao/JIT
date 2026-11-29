from pathlib import Path

from jit_baseline.multilang_languages import (language_for_path, language_summary,
                                              SUPPORTED_LANGUAGES)
from jit_baseline.multilanguage import _comparison, _method_cell, load_registry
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


def test_non_java_author_methods_are_explicitly_blocked_by_input_contract():
    dataset = {"status": "ready"}
    commit = {"status": "failed", "message": "insufficient positive commits"}
    line = {"status": "succeeded"}
    cell = _method_cell("deepjit", "python", dataset, commit, line, {})
    assert cell["material"] is True
    assert cell["inputContract"] is False
    assert cell["lineOutput"] is False
    assert "没有 Python 兼容" in cell["blocker"]


def test_java_author_methods_keep_commit_and_line_capabilities_distinct():
    cell = _method_cell(
        "jitline", "java", {"status": "ready"},
        {"status": "succeeded"}, {"status": "succeeded"}, {},
    )
    assert cell["inputContract"] is True
    assert cell["realSmoke"] is True
    assert cell["commitOutput"] is True
    assert cell["lineOutput"] is True
    assert cell["authorProtocol"] is False
    assert cell["status"] == "smoke-run-only"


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
