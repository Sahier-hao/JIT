"""Unified author line scores and same-candidate line comparison.

Author line outputs use different score fields and identities.  This module
keeps only rows that the identity adapter matched to a real Git new-side line,
emits one stable schema, and compares methods on the exact intersection of
``(commit, path, line)`` keys.  It never pads a missing method with another
method's rows and never builds a composite score or leaderboard.
"""
from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from pathlib import Path

from ..errors import BaselineError
from ..research.line_candidates import _keyword_score, _structure_score
from .common import write_json, write_jsonl

SCHEMA = "author-line-score-v1"
REPORT_SCHEMA = "author-line-comparison-v1"
TIE_RULE = "score desc, path asc, line asc"
BUDGET_SCOPE = "per-commit ceil(20% of that commit's compared lines)"


def _score(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def score_identity_rows(rows, method, *, score_key="lineScore"):
    """Return unified rows for matched author lines; unmatched rows are omitted.

    Repeated author rows can resolve to the same Git line.  The unified output
    keeps one row per ``(commit, path, line)`` and the highest score; the count
    of collapsed author rows stays visible on the kept row.
    """
    result = {}
    for row in rows:
        if row.get("mappingStatus") != "matched" or row.get("gitLine") is None:
            continue
        score = _score(row.get(score_key))
        if score is None:
            continue
        key = (row["commitId"], row["path"], int(row["gitLine"]))
        current = result.get(key)
        if current is None:
            result[key] = {
                "schema": SCHEMA,
                "method": method,
                "commitId": row["commitId"],
                "path": row["path"],
                "line": int(row["gitLine"]),
                "side": "new",
                "text": row.get("text"),
                "score": score,
                "label": int(row.get("label") or 0),
                "labelStatus": "positive" if int(row.get("label") or 0) else "negative",
                "authorIdx": row.get("idx"),
                "mappingMethod": row.get("mappingMethod"),
                "duplicateAuthorRows": 1,
            }
        else:
            current["duplicateAuthorRows"] += 1
            if score > current["score"]:
                current["score"] = score
            if int(row.get("label") or 0):
                current["label"] = 1
                current["labelStatus"] = "positive"
    return [result[key] for key in sorted(result)]


def read_jsonl(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def score_run(run_dir, method, *, output=None, score_key="lineScore"):
    """Score one author run's identity output and write ``line-scores.jsonl``."""
    run_dir = Path(run_dir)
    identity = run_dir / "line-identity" / "author-line-identity.jsonl"
    if not identity.is_file():
        identity = run_dir / "author-line-identity.jsonl"
    if not identity.is_file():
        raise BaselineError("AUTHOR_RUN_INVALID", "缺少 author-line-identity.jsonl")
    rows = score_identity_rows(read_jsonl(identity), method, score_key=score_key)
    summary = {
        "schema": SCHEMA,
        "method": method,
        "rows": len(rows),
        "duplicateAuthorRows": sum(row["duplicateAuthorRows"] - 1 for row in rows),
        "commits": len({row["commitId"] for row in rows}),
        "positives": sum(row["label"] for row in rows),
        "tieRule": TIE_RULE,
        "output": None,
    }
    if output is not None:
        output = Path(output)
        write_jsonl(output / "line-scores.jsonl", rows)
        summary["output"] = "line-scores.jsonl"
        write_json(output / "line-scores.json", summary)
    return summary


def _metrics(rows, scores):
    """Per-commit line metrics with explicit hit-at-K and positive-recall-at-K."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["commitId"]].append(row)
    total_positive = sum(1 for row in rows if row["labelStatus"] == "positive")
    reciprocal, first_ranks = [], []
    hit = {1: 0, 5: 0, 10: 0}
    recalled = {1: 0, 5: 0, 10: 0}
    budget_hits = 0
    commits_with_positive = 0
    for items in groups.values():
        ordered = sorted(items, key=lambda item: (
            -scores[f"{item['commitId']}:{item['path']}:{item['line']}"],
            item["path"], item["line"]))
        first = next((index for index, item in enumerate(ordered)
                      if item["labelStatus"] == "positive"), None)
        if first is None:
            continue
        commits_with_positive += 1
        first_ranks.append(first + 1)
        reciprocal.append(1.0 / (first + 1))
        for k in hit:
            if first < k:
                hit[k] += 1
            recalled[k] += sum(1 for item in ordered[:k]
                               if item["labelStatus"] == "positive")
        budget = math.ceil(len(ordered) * 0.20)
        budget_hits += sum(1 for item in ordered[:budget]
                           if item["labelStatus"] == "positive")
    return {
        "rows": len(rows),
        "positives": total_positive,
        "commitsWithPositive": commits_with_positive,
        "tieRule": TIE_RULE,
        "budgetScope": BUDGET_SCOPE,
        "hitAtK": {f"hitAt{k}": (hit[k] / commits_with_positive
                                if commits_with_positive else None) for k in hit},
        "positiveRecallAtK": {f"positiveRecallAt{k}": (recalled[k] / total_positive
                                                      if total_positive else None)
                              for k in recalled},
        "mrr": (sum(reciprocal) / len(reciprocal)) if reciprocal else None,
        "firstPositiveInspectionMean": (
            (sum(first_ranks) / len(first_ranks) - 1) if first_ranks else None),
        "recallAt20PercentLinesPerCommit": (budget_hits / total_positive
                                            if total_positive else None),
    }


def _baseline_scores(rows, name, seed=42):
    if name == "structure-v1":
        return {f"{row['commitId']}:{row['path']}:{row['line']}": _structure_score(row.get("text", ""))
                for row in rows}
    if name == "keyword-v1":
        return {f"{row['commitId']}:{row['path']}:{row['line']}": _keyword_score(row.get("text", ""))
                for row in rows}
    if name == "file-order-v1":
        result = {}
        groups = defaultdict(list)
        for row in rows:
            groups[row["commitId"]].append(row)
        for items in groups.values():
            items = sorted(items, key=lambda item: (item["path"], item["line"]))
            for rank, item in enumerate(items):
                result[f"{item['commitId']}:{item['path']}:{item['line']}"] = (
                    1.0 - rank / max(len(items) - 1, 1))
        return result
    generator = random.Random(seed)
    order = list(rows)
    generator.shuffle(order)
    return {f"{row['commitId']}:{row['path']}:{row['line']}": 1.0 - rank / max(len(order) - 1, 1)
            for rank, row in enumerate(order)}


def compare_methods(inputs, output=None, *, baselines=True):
    """Compare score files on their exact key intersection.

    ``inputs`` maps display method names to ``line-scores.jsonl`` paths.
    """
    if len(inputs) < 2:
        raise BaselineError("INPUT_INVALID", "同批行比较至少需要两个方法")
    loaded = {}
    for method, path in inputs.items():
        rows = read_jsonl(path)
        if not rows:
            raise BaselineError("INPUT_INVALID", f"{method} 没有可评分的行")
        loaded[method] = rows
    key_sets = {
        method: {(row["commitId"], row["path"], int(row["line"])) for row in rows}
        for method, rows in loaded.items()
    }
    common = set.intersection(*key_sets.values())
    labels = {
        method: {(row["commitId"], row["path"], int(row["line"])): int(row["label"])
                 for row in rows}
        for method, rows in loaded.items()
    }
    label_mismatches = sum(
        1 for key in common
        if len({labels[method][key] for method in labels}) > 1
    )
    commits = {key[0] for key in common}
    report = {
        "schema": REPORT_SCHEMA,
        "methods": list(loaded),
        "noRanking": True,
        "rounding": "line budget uses ceil(0.20 * compared lines); ranks are 1-based",
        "sameBatch": {
            "identicalKeySets": all(keys == key_sets[next(iter(key_sets))]
                                    for keys in key_sets.values()),
            "commonKeys": len(common),
            "commonCommits": len(commits),
            "labelMismatches": label_mismatches,
            "keyCounts": {method: len(keys) for method, keys in key_sets.items()},
            "commitCounts": {method: len({row["commitId"] for row in rows})
                             for method, rows in loaded.items()},
        },
        "metrics": {},
        "baselines": {},
        "definitions": {
            "hitAtK": "fraction of positive commits with at least one positive in the first K lines",
            "positiveRecallAtK": "positive lines found in the first K lines / all positive lines",
            "recallAt20PercentLinesPerCommit": "positive lines in the first ceil(20% of commit lines) / all positive lines",
            "mrr": "mean reciprocal rank of the first positive line",
            "firstPositiveInspectionMean": "lines ranked before the first positive line",
        },
    }
    for method, rows in loaded.items():
        full = _metrics(rows, {f"{row['commitId']}:{row['path']}:{row['line']}": row["score"]
                               for row in rows})
        common_rows = [row for row in rows
                       if (row["commitId"], row["path"], int(row["line"])) in common]
        report["metrics"][method] = {
            "full": full,
            "common": _metrics(common_rows, {
                f"{row['commitId']}:{row['path']}:{row['line']}": row["score"]
                for row in common_rows}) if common_rows else None,
        }
    if baselines and common:
        first = next(iter(loaded.values()))
        common_rows = [row for row in first
                       if (row["commitId"], row["path"], int(row["line"])) in common]
        for name in ("structure-v1", "keyword-v1", "file-order-v1"):
            report["baselines"][name] = _metrics(common_rows, _baseline_scores(common_rows, name))
        report["baselines"]["random-42"] = _metrics(common_rows, _baseline_scores(
            common_rows, "random", seed=42))
    if output is not None:
        write_json(Path(output), report)
    return report
