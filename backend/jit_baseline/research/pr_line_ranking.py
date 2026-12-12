"""PR-wide tiering for saved line-level research scores.

The module is intentionally pure: it reads a frozen PR snapshot and the saved
model evidence, and returns the same ranking for the API, the portable report
and the VS Code extension. It never loads a model, reads source files or writes
storage.
"""
from __future__ import annotations

import math
import re

SCHEMA = "pr-line-ranking-v1"
RULE = {
    "id": "pr-line-tier-v1",
    "population": "fixed-patch-head-added-lines",
    "topPercent": 10,
    "elevatedPercent": 30,
    "order": ["score-desc", "path-asc", "line-asc"],
    "ties": "same-score-lowest-qualifying-tier",
}
TIERS = ("top", "elevated", "baseline")
HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

SKIP_PRIORITY = (
    "unsupported-language",
    "generated-or-skipped-path",
    "binary",
    "deleted",
    "header-language-ambiguous",
    "header-language-unknown",
    "merge-commit",
    "no-added-code",
    "patch-incomplete",
    "no-added-lines",
)


class LineRankingError(ValueError):
    """The saved evidence cannot be ranked for this snapshot."""


class LineRankingUnavailable(LineRankingError):
    """The analysis has no complete PR-wide line ranking input."""


def has_line_evidence(evidence):
    """区分提交级证据和带逐行结果或文件跳过原因的证据。"""
    explanation = evidence.get("explanation")
    if isinstance(explanation, dict) and explanation.get("kind") in ("commit-message", "semantic-block-v1"):
        return False
    return any(commit.get("lines") or commit.get("skippedFiles")
               for commit in evidence.get("commits") or []
               if isinstance(commit, dict)) or any(
        commit.get("files") for commit in evidence.get("skippedCommits") or []
        if isinstance(commit, dict)
    )


def added_head_lines(patch):
    """Return (line numbers, added count) for the target side of a fixed patch."""
    if not isinstance(patch, str) or not patch:
        return None
    lines, added, next_line = set(), 0, None
    for raw in patch.splitlines():
        hunk = HUNK.match(raw)
        if hunk:
            next_line = int(hunk.group(1))
            continue
        if next_line is None:
            continue
        if raw.startswith("+"):
            lines.add(next_line)
            next_line += 1
            added += 1
        elif raw.startswith("-") or raw.startswith("\\"):
            continue
        elif raw.startswith(" "):
            next_line += 1
        else:
            next_line = None
    return lines, added


def _identity(snapshot, evidence, *, sync_id, model_id, model_sha256):
    if not isinstance(evidence, dict) or evidence.get("schema") != "pr-model-evidence-v1":
        raise LineRankingError("行级证据不是受支持的 pr-model-evidence-v1")
    snapshot_id = snapshot.get("snapshotId")
    if not snapshot_id or evidence.get("snapshotId") != snapshot_id:
        raise LineRankingError("行级证据不属于当前固定快照")
    for key in ("baseSha", "headSha"):
        if not snapshot.get(key) or evidence.get(key) != snapshot.get(key):
            raise LineRankingError("行级证据的基准或目标提交与固定快照不一致")
    saved_sync_id = evidence.get("syncId")
    if not isinstance(saved_sync_id, str) or not saved_sync_id or (
            sync_id is not None and saved_sync_id != sync_id):
        raise LineRankingError("行级证据的分析身份与固定运行不一致")
    model = evidence.get("model")
    if not isinstance(model, dict) or not model.get("modelId") or not model.get("sha256"):
        raise LineRankingError("行级证据缺少模型身份")
    if model_id is not None and model["modelId"] != model_id:
        raise LineRankingError("行级证据的模型身份与固定运行不一致")
    if model_sha256 is not None and model["sha256"] != model_sha256:
        raise LineRankingError("行级证据的产物哈希与固定运行不一致")
    commits = evidence.get("commits")
    skipped_commits = evidence.get("skippedCommits", [])
    if not isinstance(commits, list) or not isinstance(skipped_commits, list):
        raise LineRankingError("行级证据缺少有效提交列表")
    known = {row.get("sha") for row in snapshot.get("commits") or [] if isinstance(row, dict)}
    for commit in (*commits, *skipped_commits):
        if not isinstance(commit, dict) or commit.get("commitId") not in known:
            raise LineRankingError("行级证据的提交不属于当前固定快照")
    return model, commits, skipped_commits


def _file_sets(snapshot):
    files, aliases = {}, {}
    for file in snapshot.get("files") or []:
        if not isinstance(file, dict) or not isinstance(file.get("path"), str):
            continue
        path = file["path"]
        if isinstance(file.get("previousPath"), str):
            aliases[file["previousPath"]] = path
        status, reason = "not-in-analysis", None
        if file.get("status") in ("removed", "deleted"):
            status, reason = "deleted", "deleted"
        elif not file.get("patchComplete"):
            status, reason = "patch-incomplete", "patch-incomplete"
        else:
            parsed = added_head_lines(file.get("patch"))
            if parsed is None or (isinstance(file.get("additions"), int)
                                  and parsed[1] != file["additions"]):
                status, reason = "patch-incomplete", "patch-incomplete"
            elif not parsed[0]:
                status, reason = "no-added-lines", "no-added-lines"
            else:
                status = "eligible"
        files[path] = {
            "path": path,
            "status": status,
            "reasonCodes": [] if reason is None else [reason],
            "scoredLines": 0,
            "unscoredLines": 0,
            "unmappedLines": 0,
            "patchComplete": bool(file.get("patchComplete")),
            "addedLines": parsed[0] if status == "eligible" else set(),
        }
    return files, aliases


def _record_reason(state, reason):
    if isinstance(reason, str) and reason and reason not in state["reasonCodes"]:
        state["reasonCodes"].append(reason)


def _collect_skip_reasons(files, aliases, skipped_files):
    for skipped in skipped_files or []:
        if not isinstance(skipped, dict) or not isinstance(skipped.get("path"), str):
            continue
        path = aliases.get(skipped["path"], skipped["path"])
        if path in files:
            _record_reason(files[path], skipped.get("reason"))


def _pick_status(state):
    reasons = [reason for reason in SKIP_PRIORITY if reason in state["reasonCodes"]]
    if state["scoredLines"]:
        return "scored"
    if reasons:
        return reasons[0]
    if state["unscoredLines"]:
        return "unscored"
    if state["unmappedLines"]:
        return "not-mapped"
    return state["status"] if state["status"] != "eligible" else "not-in-analysis"


def _tier(rank, total):
    if (rank - 1) * 10 < total:
        return "top"
    if (rank - 1) * 10 < 3 * total:
        return "elevated"
    return "baseline"


def build_line_ranking(snapshot, evidence, *, sync_id=None, model_id=None, model_sha256=None):
    """Build the deterministic PR-wide ranking payload from saved evidence."""
    model, commits, skipped_commits = _identity(snapshot, evidence, sync_id=sync_id, model_id=model_id,
                                                model_sha256=model_sha256)
    if snapshot.get("filesComplete") is False:
        raise LineRankingUnavailable("固定 PR 的文件列表不完整，无法计算全 PR 行级排名")
    if not has_line_evidence(evidence):
        raise LineRankingUnavailable("这次分析没有保存行级模型证据")
    files, aliases = _file_sets(snapshot)
    for commit in skipped_commits:
        _collect_skip_reasons(files, aliases, commit.get("files"))
    picked = {}
    for commit in commits:
        commit_id = commit["commitId"]
        _collect_skip_reasons(files, aliases, commit.get("skippedFiles"))
        for line in commit.get("lines") or []:
            if not isinstance(line, dict) or line.get("side") != "head":
                continue
            path = line.get("headPath") or aliases.get(line.get("path")) or line.get("path")
            if path not in files:
                # 中间重命名路径或其他不属于最终快照的行：不参与分母。
                continue
            state = files[path]
            head_line = line.get("headLine")
            score = line.get("score")
            if head_line is None:
                state["unmappedLines"] += 1
                _record_reason(state, line.get("mappingReason"))
                continue
            if type(head_line) is not int or head_line < 1:
                raise LineRankingError("行级证据的目标侧行号无效")
            if score is not None and (type(score) not in (int, float) or not math.isfinite(score)):
                raise LineRankingError("行级证据包含非有限分数")
            if line.get("revision") != commit_id:
                raise LineRankingError("行级证据的目标侧版本与提交不一致")
            if state["status"] != "eligible":
                continue
            if head_line not in state["addedLines"]:
                _record_reason(state, "not-in-fixed-patch")
                continue
            picked[(path, head_line)] = {
                "path": path,
                "line": head_line,
                "score": float(score) if score is not None else None,
                "reason": line.get("reason"),
                "commitId": commit_id,
                "text": line.get("text") if isinstance(line.get("text"), str) else "",
            }

    scored = []
    for row in picked.values():
        if row["score"] is None:
            state = files[row["path"]]
            state["unscoredLines"] += 1
            _record_reason(state, row["reason"] or "unscored")
        else:
            scored.append(row)
    ordered = sorted(scored, key=lambda row: (-row["score"], row["path"], row["line"]))
    total = len(ordered)
    counts = dict.fromkeys(TIERS, 0)
    index = 0
    while index < total:
        end = index + 1
        while end < total and ordered[end]["score"] == ordered[index]["score"]:
            end += 1
        tier = _tier(end, total)
        for row in ordered[index:end]:
            row["rank"] = index + 1
            row["tier"] = tier
            row["tieGroupSize"] = end - index
            counts[tier] += 1
            files[row["path"]]["scoredLines"] += 1
        index = end
    for state in files.values():
        state.pop("addedLines", None)
        state["status"] = _pick_status(state)
        state["reasonCodes"] = sorted(set(state["reasonCodes"]))
    return {
        "schema": SCHEMA,
        "snapshotId": snapshot["snapshotId"],
        "baseSha": snapshot["baseSha"],
        "headSha": snapshot["headSha"],
        "syncId": evidence["syncId"],
        "model": {key: model.get(key) for key in ("modelId", "method", "name", "sha256", "releaseState")},
        "explanation": evidence.get("explanation") if isinstance(evidence.get("explanation"), dict) else {},
        "inputSchema": evidence.get("inputSchema"),
        "rule": dict(RULE),
        "population": {
            "scoredLines": total,
            "top": counts["top"],
            "elevated": counts["elevated"],
            "baseline": counts["baseline"],
            "allTied": bool(total > 1 and len({row["score"] for row in ordered}) == 1),
        },
        "lines": [{key: row[key] for key in
                   ("path", "line", "score", "rank", "tier", "tieGroupSize", "commitId", "text")}
                  for row in ordered],
        "files": [files[path] for path in sorted(files)],
    }
