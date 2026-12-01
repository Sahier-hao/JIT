"""Unified author line scores and exact-key comparison."""
from jit_baseline.author_repro.common import write_jsonl
from jit_baseline.author_repro.line_scoring import (compare_methods,
                                                    score_identity_rows)


def _identity():
    return [
        {"commitId": "c1", "path": "A.java", "idx": 0, "gitLine": 10,
         "mappingStatus": "matched", "text": "if (x) {", "label": 0,
         "lineScore": 0.2, "mappingMethod": "text"},
        {"commitId": "c1", "path": "A.java", "idx": 1, "gitLine": 11,
         "mappingStatus": "matched", "text": "bug();", "label": 1,
         "lineScore": 0.9, "mappingMethod": "text"},
        {"commitId": "c1", "path": "A.java", "idx": 2, "gitLine": 12,
         "mappingStatus": "matched", "text": "return;", "label": 1,
         "lineScore": 0.1, "mappingMethod": "text"},
        {"commitId": "c1", "path": "A.java", "idx": 3, "gitLine": None,
         "mappingStatus": "ambiguous", "text": "}", "label": 1,
         "lineScore": 0.8},
    ]


def test_author_line_scores_keep_only_matched_git_lines():
    rows = score_identity_rows(_identity(), "jitline")
    assert len(rows) == 3
    assert {row["schema"] for row in rows} == {"author-line-score-v1"}
    assert [row["line"] for row in rows] == [10, 11, 12]
    assert all(row["side"] == "new" for row in rows)
    assert [row["labelStatus"] for row in rows] == ["negative", "positive", "positive"]


def test_line_comparison_uses_exact_common_keys(tmp_path):
    first = tmp_path / "a.jsonl"
    second = tmp_path / "b.jsonl"
    write_jsonl(first, score_identity_rows(_identity(), "jitline"))
    reversed_rows = list(reversed(score_identity_rows(_identity(), "jitfine")))
    write_jsonl(second, reversed_rows)
    report = compare_methods({"jitline": first, "jitfine": second})
    assert report["sameBatch"]["identicalKeySets"] is True
    assert report["sameBatch"]["commonKeys"] == 3
    assert report["sameBatch"]["labelMismatches"] == 0
    assert report["metrics"]["jitline"]["common"]["mrr"] == 1.0
    assert report["metrics"]["jitfine"]["common"]["mrr"] == 1.0
    assert report["metrics"]["jitline"]["full"]["hitAtK"]["hitAt1"] == 1.0
    assert report["metrics"]["jitline"]["full"]["positiveRecallAtK"]["positiveRecallAt1"] == 0.5
    assert report["metrics"]["jitline"]["full"]["recallAt20PercentLinesPerCommit"] == 0.5
    assert report["noRanking"] is True


def test_line_comparison_reports_non_identical_keys(tmp_path):
    first = tmp_path / "a.jsonl"
    second = tmp_path / "b.jsonl"
    write_jsonl(first, score_identity_rows(_identity(), "jitline"))
    extra = score_identity_rows(_identity(), "jitsmart")
    extra.append(dict(extra[0], commitId="c2", path="B.java", line=1))
    write_jsonl(second, extra)
    report = compare_methods({"jitline": first, "jitsmart": second})
    assert report["sameBatch"]["identicalKeySets"] is False
    assert report["sameBatch"]["commonKeys"] == 3
    assert report["sameBatch"]["keyCounts"]["jitsmart"] == 4
