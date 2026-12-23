"""把作者行表映射到真实的 Git 新侧行号。

作者 JIT-Defect4J 表通过提交、文件和内部索引标识一行。该索引是枚举顺序，并非 Git 行号。本模块使用提交的零上下文 diff，按文件与归一化文本进行对齐。重复的相同行会被报告为有歧义，而不是编造一个行号；未出现在新增侧的作者行保持未匹配。

只使用只读 Git 命令。缺失的仓库会报告为 ``unmapped-project``，避免把部分映射误认为完整覆盖。
"""
from __future__ import annotations

import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from ..errors import BaselineError
from ..research.line_candidates import commit_diff
from .common import write_json, write_jsonl

SCHEMA = "author-line-identity-v1"
MAPPING_RULE = (
    "same commit and file; whitespace-normalized text equals an added (new-side) "
    "line, else whitespace/underscore-compacted text; unique match -> matched, "
    "repeated text -> ambiguous, absent -> unmatched; JIT-Fine rows without a "
    "file column search all files in the commit"
)


def _normalize(text) -> str:
    return " ".join(str(text).split())


def _compact(text) -> str:
    """还原作者分词产生的空格（表中 ``UTF_8`` 会变成 ``UTF 8``）。"""
    return "".join(str(text).replace("_", "").split())


def _git_head(repo: Path):
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return completed.stdout.strip() if completed.returncode == 0 and completed.stdout.strip() else None


def _match_row(row, candidates_by_path, all_candidates):
    path = str(row.get("path") or "")
    text = _normalize(row.get("text"))
    candidates = candidates_by_path.get(path, []) if path else all_candidates
    matches = [item for item in candidates if _normalize(item[2]) == text]
    if len(matches) == 1:
        line = matches[0]
        return "matched", line, None, [], "text"
    if len(matches) > 1:
        return "ambiguous", None, "multiple-added-lines-have-same-text", matches, "text"
    compact = _compact(row.get("text"))
    matches = [item for item in candidates
               if _compact(item[2]) == compact] if compact else []
    if len(matches) == 1:
        line = matches[0]
        return "matched", line, None, [], "text-compact"
    if len(matches) > 1:
        return "ambiguous", None, "multiple-added-lines-have-same-compact-text", matches, "text-compact"
    reason = "path-not-in-added-side" if path and not candidates else "text-not-in-added-side"
    return "unmatched", None, reason, [], None


def map_author_lines(rows, repos, *, project_lookup=None, source_run=None):
    """为作者行预测记录返回 ``(mapped_rows, summary)``。

    ``repos`` 将项目名映射到本地 Git 仓库。记录没有项目时使用特殊键 ``"*"``。``project_lookup`` 可以是从提交 ID 到项目名的映射或可调用对象。
    """
    mapped = []
    by_commit = defaultdict(list)
    lookup = project_lookup.get if isinstance(project_lookup, dict) else project_lookup
    for row in rows:
        by_commit[((row.get("project") or (lookup(row["commitId"])
                                           if lookup else None)),
                    row["commitId"])].append(row)
    project_counts = Counter()
    stats = Counter()
    exclusions = Counter()
    by_commit_summary = []
    revisions = {}
    cache = {}
    for (project, commit), commit_rows in sorted(
            by_commit.items(), key=lambda item: (str(item[0][0]), item[0][1])):
        project_counts[str(project)] += len(commit_rows)
        repo = repos.get(project) if project in repos else repos.get("*")
        if repo is None:
            for row in commit_rows:
                item = dict(row)
                item.update({"side": "new", "gitLine": None,
                             "mappingStatus": "unmapped-project",
                             "mappingReason": "no-local-repository-for-project"})
                mapped.append(item)
                stats["unmappedProject"] += 1
            by_commit_summary.append({
                "commitId": commit, "project": project,
                "rows": len(commit_rows), "matched": 0, "ambiguous": 0,
                "unmatched": 0, "unmappedProject": len(commit_rows),
            })
            continue
        repo = Path(repo)
        key = str(repo.resolve())
        if key not in cache:
            if not repo.is_dir():
                raise BaselineError("REPOSITORY_UNAVAILABLE", f"本地仓库不存在：{repo}")
            cache[key] = None
            revisions[str(project)] = _git_head(repo)
        candidates, _renames, excluded = commit_diff(repo, commit)
        for name, value in excluded.items():
            exclusions[name] += value
        candidates_by_path = defaultdict(list)
        for candidate in candidates:
            candidates_by_path[candidate[0]].append(candidate)
        commit_stats = Counter()
        for row in commit_rows:
            status, match, reason, candidates_found, method = _match_row(
                row, candidates_by_path, candidates)
            item = dict(row)
            item.update({
                "side": "new",
                "gitLine": match[1] if match else None,
                "mappingStatus": status,
                "mappingReason": reason,
                "mappingMethod": method,
            })
            if match and not item.get("path"):
                item["authorPath"] = None
                item["path"] = match[0]
            if candidates_found:
                item["candidateGitLines"] = sorted({entry[1] for entry in candidates_found})
                item["candidateLocations"] = [
                    {"path": entry[0], "line": entry[1]} for entry in candidates_found
                ]
            mapped.append(item)
            commit_stats[status] += 1
            stats[status] += 1
            if status == "matched":
                stats[f"method:{method}"] += 1
        by_commit_summary.append({
            "commitId": commit, "project": project, "rows": len(commit_rows),
            "matched": commit_stats["matched"],
            "ambiguous": commit_stats["ambiguous"],
            "unmatched": commit_stats["unmatched"],
            "unmappedProject": 0,
            "exclusions": dict(excluded),
        })
    total = len(mapped)
    summary = {
        "schema": SCHEMA,
        "sourceRun": source_run,
        "mappingRule": MAPPING_RULE,
        "rows": total,
        "positives": sum(int(row.get("label") or 0) for row in mapped),
        "matched": stats["matched"],
        "ambiguous": stats["ambiguous"],
        "unmatched": stats["unmatched"],
        "unmappedProject": stats["unmappedProject"],
        "coverage": (stats["matched"] / total) if total else None,
        "matchedByMethod": {
            "text": stats["method:text"],
            "textCompact": stats["method:text-compact"],
        },
        "commits": len(by_commit),
        "commitsWithMatched": sum(1 for item in by_commit_summary if item["matched"]),
        "projects": sorted(project_counts),
        "byProject": dict(project_counts),
        "revisions": revisions,
        "exclusions": dict(exclusions),
        "byCommit": by_commit_summary,
    }
    return mapped, summary


def author_project_lookup():
    """从作者测试行表返回“提交 -> JIT-Defect4J 项目”的映射。"""
    from .data import jitsmart_line_labels

    try:
        frame = jitsmart_line_labels("test")
    except BaselineError:
        return None
    return dict(zip(frame["commit hash"].astype(str), frame["project"].astype(str)))


def map_run(run_dir, repos, *, output=None, project_lookup=None):
    """映射已保存作者运行中的 ``line-predictions.jsonl`` 并写出证据。"""
    run_dir = Path(run_dir)
    predictions = run_dir / "line-predictions.jsonl"
    if not predictions.is_file():
        raise BaselineError("AUTHOR_RUN_INVALID", f"运行目录缺少 line-predictions.jsonl：{run_dir}")
    rows = []
    for line in predictions.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    source_run = run_dir.name
    mapped, summary = map_author_lines(rows, repos, project_lookup=project_lookup,
                                       source_run=source_run)
    if output is not None:
        output = Path(output)
        write_jsonl(output / "author-line-identity.jsonl", mapped)
        write_json(output / "author-line-identity.json", summary)
    return summary
