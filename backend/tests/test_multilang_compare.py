"""Same-batch commit comparison requires identical members and labels."""
from jit_baseline.multilang_compare import compare_commits
from jit_baseline.multilang_runs import complete_run, start_run


def _run(root, method, member, positives=10):
    run = start_run(
        method, "javascript", dataset_variant="local-kamei14-git-v2",
        smoke_type="a", author_protocol=False, material_hashes={"m": "a" * 64},
        config={"methodVersion": f"{method}-local", "migration": method != "kamei"},
        split={"memberSha256": member,
               "partitionCounts": {"test": {"records": 100, "positives": positives}}},
        seed=42, command=["demo", method], root=root, resume=True,
    )
    complete_run(run, {
        "schema": "multilang-commit-metrics-v1",
        "commit": {
            "testMembers": 100, "testPositives": positives,
            "metrics": {
                "averagePrecision": {"value": 0.4, "reason": None},
                "rocAuc": {"value": 0.7, "reason": None},
                "precision": {"value": 0.5, "reason": None},
                "recall": {"value": 0.2, "reason": None},
                "f1": {"value": 0.28, "reason": None},
                "recall20Loc": {"value": 0.3, "reason": None},
                "popt": {"value": 0.8, "reason": None},
                "ifa": {"value": 2, "reason": None},
                "confusion": {"tp": 2, "fp": 2, "tn": 78, "fn": 18},
                "effort": {"budgetLoc": 20, "usedLoc": 18},
                "reference": {"apNoInformation": 0.1},
                "threshold": 0.5,
            },
        },
    }, predictions=[{"commitId": "a", "label": 0, "score": 0.1}])


def test_same_batch_comparison_requires_identical_members(tmp_path):
    for method in ("kamei", "deepjit", "jitline"):
        _run(tmp_path, method, "a" * 64)
    report = compare_commits(tmp_path, languages=("javascript",))
    language = report["languages"]["javascript"]
    assert language["available"] is True
    assert language["sameMembers"] is True
    assert [item["method"] for item in language["methods"]] == [
        "kamei", "deepjit", "jitline"]
    assert language["methods"][1]["migration"] is True
    assert language["methods"][0]["metrics"]["averagePrecision"] == 0.4


def test_same_batch_comparison_rejects_different_members(tmp_path):
    for method in ("kamei", "deepjit"):
        _run(tmp_path, method, "a" * 64)
    _run(tmp_path, "jitline", "b" * 64)
    report = compare_commits(tmp_path, languages=("javascript",))
    language = report["languages"]["javascript"]
    assert language["sameMembers"] is False
    assert language["differences"]
