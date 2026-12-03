"""完整候选集导出与行级定位评价。

候选总体事先确定为每个提交的真实 diff 中全部合格新增/修改代码行（side=new），
不从标签挑选或补齐；未在 SZZ 证据中的行是“未观测”，不是已证实无缺陷。
评价只使用固定启发式与固定种子随机排序，不训练模型、不接入产品分析。
"""
from __future__ import annotations

import csv
import json
import random
import re
from pathlib import Path

from ..config import BACKEND
from ..errors import BaselineError
from ..multilang_languages import language_for_path
from .line_dataset import LANGUAGE, _git, _is_source_path, _noise_line, _repo_path

FORMAT = "line-candidates-v1"
POPULATION = "introduced-added-lines-v1"
HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
RENAME_FROM = re.compile(r"^rename from (.+)$")
RENAME_TO = re.compile(r"^rename to (.+)$")
BUDGETS = (0.10, 0.20)
SEEDS = (42, 43, 44)
KEYWORDS = ("except", "eval(", "exec(", "catch", "panic", "unwrap(", "todo", "fixme",
            "assert", "null", "undefined", "==", "!=")
GENERATED = ("dist/", "build/", "vendor/", "node_modules/", "coverage/", ".min.js",
             ".bundle.js")


def _generated_path(path):
    """构建产物与第三方打包目录不作为候选总体：它们是生成代码，不是被审查的源码。"""
    lowered = path.lower()
    return any(token in lowered for token in GENERATED)


def _csv_path(manifest):
    raw = (manifest.get("file") or {}).get("path")
    if not raw:
        raise BaselineError("INPUT_INVALID", "数据集描述缺少 CSV 路径")
    return Path(raw) if Path(raw).is_absolute() else BACKEND / raw


def _csv_features(manifest):
    """CSV 中全部提交身份，保持文件顺序；不读取特征值。"""
    path = _csv_path(manifest)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [row["commit_id"] for row in reader if row.get("commit_id")]


def _evidence(manifest):
    """SZZ 行级证据条目：每条含引入提交、路径别名与逐行信息。

    同一证据可能在修复提交发生重命名时同时记录新路径与 oldPath；这里保留为一组别名，
    覆盖判定只按证据条目计一次，避免同一行既算正例又算不可覆盖。
    """
    entries = []
    for item in (manifest.get("collection") or {}).get("labelEvidence") or []:
        commit = item.get("introducedCommit")
        if not commit:
            continue
        paths = [path for path in dict.fromkeys((item.get("path"), item.get("oldPath"))) if path]
        if not paths:
            continue
        lines = {}
        for start, end in item.get("lineRanges") or []:
            for line in range(int(start), int(end) + 1):
                lines[line] = {
                    "fixCommit": item.get("fixCommit"),
                    "issueRefs": list(item.get("issueRefs") or []),
                    "fixSource": item.get("fixSource"),
                }
        if lines:
            entries.append({"commit": commit, "paths": paths, "lines": lines})
    return entries


def commit_diff(repo, commit):
    """返回 (candidates, renames, exclusions)；candidates 为 (path, line, text)。

    只解析新增/修改侧；删除行、二进制与空 diff 分别计数，不补齐。
    """
    # 构建产物用 git pathspec 排除：它们不是被审查的源码，也能避免解析数百 MB 的打包 diff。
    pathspecs = [".", ":(exclude)dist/**", ":(exclude)build/**", ":(exclude)vendor/**",
                 ":(exclude)node_modules/**", ":(exclude)coverage/**",
                 ":(exclude)**/*.min.js", ":(exclude)**/*.bundle.js"]
    diff = _git(repo, ["show", "--format=", "--unified=0", "--find-renames=50%",
                       "--no-color", commit, "--", *pathspecs], timeout=300)
    exclusions = {"missingDiff": 0, "skippedPath": 0, "generatedPath": 0, "noise": 0,
                  "binary": 0, "empty": 0}
    if diff is None:
        exclusions["missingDiff"] += 1
        return [], {}, exclusions
    candidates, renames = [], {}
    current = None
    next_line = None
    pending_from = None
    for line in diff.splitlines():
        match = RENAME_FROM.match(line)
        if match:
            pending_from = match.group(1)
            continue
        match = RENAME_TO.match(line)
        if match and pending_from:
            renames[pending_from] = match.group(1)
            pending_from = None
            continue
        if line.startswith("+++ "):
            raw = line[4:].split("	", 1)[0].strip()
            current = None if raw == "/dev/null" else raw[2:] if raw.startswith("b/") else raw
            next_line = None
            if current is not None and not _is_source_path(current):
                exclusions["skippedPath"] += 1
                current = None
            elif current is not None and _generated_path(current):
                exclusions["generatedPath"] += 1
                current = None
            continue
        if line.startswith("Binary files") or line.startswith("GIT binary patch"):
            exclusions["binary"] += 1
            continue
        if line.startswith("@@"):
            match = HUNK.match(line)
            next_line = int(match.group(1)) if (match and current) else None
            continue
        if current is None or next_line is None or not line.startswith("+"):
            continue
        candidates.append((current, next_line, line[1:]))
        next_line += 1
    if not candidates:
        exclusions["empty"] += 1
    return candidates, renames, exclusions


def export_candidates(manifest, repo, output):
    """导出一个数据集的完整候选集与摘要；正例不可覆盖时单独计数。"""
    from ..data import sha256 as _sha256
    repo_path = _repo_path(manifest, repo)
    csv_path = _csv_path(manifest)
    try:
        blob = csv_path.read_bytes()
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", f"原始 CSV 不可用：{csv_path.name}") from exc
    declared = (manifest.get("file") or {}).get("sha256")
    if not declared or _sha256(blob) != declared:
        raise BaselineError("DATASET_INVALID", "原始 CSV 校验值与描述文件不一致")
    commits = _csv_features(manifest)
    evidence = _evidence(manifest)
    marks_by_key = {}
    for entry in evidence:
        for path in entry["paths"]:
            marks_by_key.setdefault((entry["commit"], path), {}).update(entry["lines"])
    version = manifest.get("version") or manifest.get("dataset")
    repo_name = manifest.get("dataset") or version
    revision = ((manifest.get("collection") or {}).get("repository") or {}).get("head")
    language_hint = ((manifest.get("collection") or {}).get("languages") or {}).get("hint")
    summary = {
        "format": FORMAT, "population": POPULATION, "datasetVersion": version,
        "repo": repo_name, "revision": revision, "commits": len(commits),
        "commitsWithCandidates": 0, "candidates": 0, "positives": 0,
        "uncoverable": 0, "uncoverableReasons": {}, "exclusions": {
            "missingDiff": 0, "skippedPath": 0, "generatedPath": 0, "noise": 0,
            "binary": 0, "empty": 0},
        "byLanguage": {},
        "generatedPathScope": "excluded-by-pathspec (dist/build/vendor/node_modules/coverage/*.min.js/*.bundle.js)",
    }
    covered = set()
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for commit in commits:
            lines, renames, exclusions = commit_diff(repo_path, commit)
            for key, value in exclusions.items():
                summary["exclusions"][key] += value
            if lines:
                summary["commitsWithCandidates"] += 1
            for path, line, text in lines:
                stripped = text.strip()
                if not stripped or _noise_line(text):
                    summary["exclusions"]["noise"] += 1
                    continue
                marks = marks_by_key.get((commit, path)) or {}
                evidence_entry = marks.get(line)
                if evidence_entry:
                    covered.add((commit, path, line))
                language = language_for_path(path, hint=language_hint)
                row = {
                    "schema": FORMAT, "population": POPULATION,
                    "datasetId": manifest.get("dataset"), "datasetVersion": version,
                    "repo": repo_name, "revision": revision, "commitId": commit,
                    "path": path, "side": "new", "line": line, "text": text,
                    "labelStatus": "positive" if evidence_entry else "unobserved",
                    "evidence": evidence_entry,
                    "language": language,
                    "id": f"{commit[:12]}:{path}:{line}",
                }
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                summary["candidates"] += 1
                summary["byLanguage"][language] = summary["byLanguage"].get(language, 0) + 1
                if evidence_entry:
                    summary["positives"] += 1
    # 证据中不在候选总体里的行：不可覆盖，不是负例。
    for entry in evidence:
        commit, paths = entry["commit"], entry["paths"]
        for line in entry["lines"]:
            if any((commit, path, line) in covered for path in paths):
                continue
            if any(_generated_path(path) for path in paths):
                reason = "generated-path"
            elif not any(_is_source_path(path) for path in paths):
                reason = "path-excluded"
            else:
                reason = "line-not-in-diff"
            summary["uncoverable"] += 1
            summary["uncoverableReasons"][reason] = summary["uncoverableReasons"].get(reason, 0) + 1
    summary_path = target.with_suffix(target.suffix + ".summary.json")
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def _keyword_score(text):
    lowered = text.lower()
    hits = sum(1 for token in KEYWORDS if token in lowered)
    return min(hits / 3.0, 1.0)


def _structure_score(text):
    return min(len(text) / 120.0, 1.0)


SCORERS = {
    "structure-v1": _structure_score,
    "keyword-v1": _keyword_score,
}


def _rows(path):
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def _score_rows(rows, scorer, seed=None):
    """返回 {id: score}；随机基线按固定种子产生候选规模相同的排列。"""
    if scorer == "random":
        generator = random.Random(seed)
        order = list(range(len(rows)))
        generator.shuffle(order)
        return {rows[index]["id"]: 1.0 - rank / max(len(rows) - 1, 1)
                for rank, index in enumerate(order)}
    if scorer == "file-order-v1":
        result = {}
        by_commit = {}
        for index, row in enumerate(rows):
            by_commit.setdefault(row["commitId"], []).append((index, row))
        for items in by_commit.values():
            group_size = max(len(items) - 1, 1)
            for rank, (_, row) in enumerate(items):
                result[row["id"]] = 1.0 - rank / group_size
        return result
    return {row["id"]: SCORERS[scorer](row["text"]) for row in rows}


def _commit_metrics(rows, scores, budgets=BUDGETS, *, unscored_as_miss=False):
    """按提交分组计算 IFA、Top-K、MRR 与行预算召回。

    同分时按 (commit, path, line) 固定顺序，预算按整行累计、不拆分。
    `topK`/`hitAtK` 是“前 K 行至少命中一条正例”的含正例提交比例；
    `positiveRecallAtK` 是“前 K 行找回的正例数 / 全部正例数”。两者不同，
    不能被合并成一个指标。给定 unscored_as_miss 时，缺分正例保留在召回分母，
    未命中提交的倒数排名为零，首个正例位置仅在有命中的提交中统计。
    """
    groups = {}
    for row in rows:
        groups.setdefault(row["commitId"], []).append(row)
    ifa_values, reciprocal_ranks = [], []
    top = {1: 0, 5: 0, 10: 0}
    top_positive = {1: 0, 5: 0, 10: 0}
    commits_with_positive = 0
    no_scored_positive = 0
    total_positive = sum(1 for row in rows if row["labelStatus"] == "positive")
    for commit, items in groups.items():
        if unscored_as_miss:
            if not any(item["labelStatus"] == "positive" for item in items):
                continue
            items = [item for item in items if scores.get(item["id"]) is not None]
        ordered = sorted(items, key=lambda item: (-scores[item["id"]], item["path"], item["line"]))
        first = next((index for index, item in enumerate(ordered)
                      if item["labelStatus"] == "positive"), None)
        if first is None:
            if unscored_as_miss:
                commits_with_positive += 1
                no_scored_positive += 1
                reciprocal_ranks.append(0.0)
            continue
        commits_with_positive += 1
        ifa_values.append(first)
        reciprocal_ranks.append(1.0 / (first + 1))
        for k in top:
            if first < k:
                top[k] += 1
            top_positive[k] += sum(
                1 for item in ordered[:k] if item["labelStatus"] == "positive"
            )
    result = {"candidates": len(rows), "positives": total_positive,
              "commitsWithPositive": commits_with_positive,
              "ordering": "score-desc,path-asc,line-asc",
              "ifaMean": (sum(ifa_values) / len(ifa_values)) if ifa_values else None,
              "ifaMedian": (sorted(ifa_values)[len(ifa_values) // 2] if ifa_values else None),
              "firstPositiveMeanRank1Based": (
                  (sum(ifa_values) / len(ifa_values) + 1) if ifa_values else None
              ),
              "firstPositiveMedianRank1Based": (
                  sorted(ifa_values)[len(ifa_values) // 2] + 1 if ifa_values else None
              ),
              "mrr": (sum(reciprocal_ranks) / len(reciprocal_ranks)
                      if reciprocal_ranks else None),
              "top": {f"top{k}": (top[k] / commits_with_positive if commits_with_positive else None)
                      for k in top},
              "hitAtK": {f"hitAt{k}": (top[k] / commits_with_positive
                                      if commits_with_positive else None) for k in top},
              "positiveRecallAtK": {
                  f"positiveRecallAt{k}": (top_positive[k] / total_positive
                                            if total_positive else None) for k in top
              }}
    available = [row for row in rows if scores.get(row["id"]) is not None] if unscored_as_miss else rows
    if unscored_as_miss:
        result.update(scoredCandidates=len(available), commitsWithoutScoredPositive=no_scored_positive)
    ordered_all = sorted(available, key=lambda item: (-scores[item["id"]], item["path"], item["line"]))
    for budget in budgets:
        limit = int(len(rows) * budget)
        selected = ordered_all[:limit]
        hits = sum(1 for item in selected if item["labelStatus"] == "positive")
        result[f"recall@{int(budget * 100)}%"] = hits / total_positive if total_positive else None
        budget_result = {"lines": limit, "positives": hits}
        if unscored_as_miss:
            budget_result["scoredLinesReviewed"] = len(selected)
        result[f"budget@{int(budget * 100)}%"] = budget_result
    return result


def evaluate_candidates(inputs, output):
    """在完整候选总体上评价固定启发式与随机基线；按仓库与语言报告。"""
    rows_by_repo = {}
    generated = {}
    for path in inputs:
        for row in _rows(path):
            key = (row.get("repo"), row.get("datasetVersion"))
            if _generated_path(row.get("path") or ""):
                generated[key] = generated.get(key, 0) + 1
                continue
            rows_by_repo.setdefault(key, []).append(row)
    if not rows_by_repo:
        raise BaselineError("INPUT_INVALID", "没有候选行")
    report = {"format": "line-candidate-evaluation-v1", "population": POPULATION,
              "budgets": list(BUDGETS), "scorers": {}, "repos": []}
    for (repo, version), rows in sorted(rows_by_repo.items()):
        language = rows[0].get("language")
        entry = {"repo": repo, "version": version, "language": language,
                 "candidates": len(rows),
                 "excludedGenerated": generated.get((repo, version), 0),
                 "positives": sum(1 for row in rows if row["labelStatus"] == "positive"),
                 "scorers": {}}
        for scorer in ("structure-v1", "keyword-v1", "file-order-v1"):
            entry["scorers"][scorer] = _commit_metrics(rows, _score_rows(rows, scorer))
        for seed in SEEDS:
            entry["scorers"][f"random-{seed}"] = _commit_metrics(
                rows, _score_rows(rows, "random", seed=seed))
        report["repos"].append(entry)
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    return report


def case_pack(inputs, output, *, limit=30, seed=42):
    """跨仓库正例案例包，供人工复核；未复核前不改写任何标签或结论。"""
    rows = []
    for path in inputs:
        for row in _rows(path):
            if _generated_path(row.get("path") or ""):
                continue
            if row.get("labelStatus") == "positive":
                rows.append(row)
    random.Random(seed).shuffle(rows)
    picked = rows[:limit]
    pack = {"format": "line-candidate-cases-v1", "population": POPULATION,
            "note": "弱标签案例包；未经人工复核前不代表真实缺陷检出率。",
            "cases": picked}
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"cases": len(picked), "output": str(target)}
