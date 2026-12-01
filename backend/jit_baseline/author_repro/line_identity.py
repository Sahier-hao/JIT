"""Map author line tables to real Git new-side line numbers.

The author JIT-Defect4J tables identify a line by commit, file and an internal
index.  The index is an enumeration order, not a Git line number.  This module
uses the commit's zero-context diff and aligns by file plus normalized text.
Repeated identical lines are reported as ambiguous instead of being assigned a
made-up line number; author lines absent from the added side stay unmatched.

Only read-only Git commands are used.  Missing repositories are reported as
``unmapped-project`` so a partial mapping cannot be mistaken for full coverage.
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
    """Undo author token spacing (``UTF_8`` becomes ``UTF 8`` in the table)."""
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
    """Return ``(mapped_rows, summary)`` for author line prediction rows.

    ``repos`` maps project names to local Git repositories.  The special key
    ``"*"`` is used when a row has no project.  ``project_lookup`` may be a
    mapping or callable from commit id to project name.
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
    """Return commit -> JIT-Defect4J project from the author test line table."""
    from .data import jitsmart_line_labels

    try:
        frame = jitsmart_line_labels("test")
    except BaselineError:
        return None
    return dict(zip(frame["commit hash"].astype(str), frame["project"].astype(str)))


def map_run(run_dir, repos, *, output=None, project_lookup=None):
    """Map ``line-predictions.jsonl`` in a saved author run and write evidence."""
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
