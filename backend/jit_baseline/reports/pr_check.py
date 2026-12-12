"""Offline PR check bundle and report; reads saved scores without loading models."""
import hashlib
import json
import math
from pathlib import Path

from ..catalog_storage import utc_now
from ..errors import BaselineError
from ..research.pr_line_ranking import LineRankingError, build_line_ranking

BUNDLE_FORMAT = "jit-pr-check-bundle-v1"
REPORT_FORMAT = "jit-pr-check-v1"


class PrCheckError(BaselineError):
    def __init__(self, code, message, exit_code=1):
        super().__init__(code, message)
        self.exit_code = exit_code


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def export_bundle(storage, snapshot_id, sync_id, *, authorize=None):
    """从固定快照与分析导出可移植包；不读取个人草稿，不加载模型。"""
    with storage.connection() as db:
        snapshot_row = db.execute("SELECT base_sha, head_sha, payload_json FROM pr_snapshot WHERE id=?",
                                  (snapshot_id,)).fetchone()
        sync = db.execute("SELECT * FROM repository_sync WHERE id=?", (sync_id,)).fetchone()
        if snapshot_row is None or sync is None:
            raise PrCheckError("NOT_FOUND", "快照或分析不存在", 2)
        if sync["source_kind"] != "pr" or sync["source_snapshot_id"] != snapshot_id:
            raise PrCheckError("IDENTITY_MISMATCH", "分析不属于该快照", 3)
        if authorize is not None:
            authorize(sync["model_id"] or sync["resolved_model_id"] or sync["requested_model_id"])
        if sync["status"] != "completed":
            raise PrCheckError("ANALYSIS_INCOMPLETE", "分析未成功完成", 2)
        snapshot = json.loads(snapshot_row["payload_json"])
        if (sync["head_commit"] != snapshot_row["head_sha"]
                or snapshot.get("snapshotId", snapshot_id) != snapshot_id
                or snapshot.get("headSha") != snapshot_row["head_sha"]
                or snapshot.get("baseSha") != snapshot_row["base_sha"]
                or not sync["model_id"] or not sync["run_id"]
                or sync["resolved_model_id"] not in (None, sync["model_id"])):
            raise PrCheckError("IDENTITY_MISMATCH", "已保存的快照、提交或模型运行身份不一致", 3)
        snapshot["snapshotId"] = snapshot_id
        rows = db.execute(
            "SELECT commit_id, epoch, risk, added_lines, deleted_lines, files, subject, author_name "
            "FROM repository_commit WHERE sync_id=? AND risk IS NOT NULL "
            "ORDER BY risk DESC, epoch DESC, commit_id ASC",
            (sync_id,)).fetchall()
        saved_model_evidence = db.execute('SELECT payload_json FROM pr_model_evidence WHERE sync_id=?',
                                          (sync_id,)).fetchone()
    source_commits = snapshot.get("commits")
    if isinstance(source_commits, list):
        source_ids = {commit["sha"] for commit in source_commits}
        rows = [row for row in rows if row["commit_id"] in source_ids]
    if not rows:
        raise PrCheckError("ANALYSIS_INCOMPLETE", "固定分析没有已保存的提交分数", 2)
    commits = []
    for row in rows:
        evidence = (
            storage.commit_label_evidence(sync["dataset_version"], row["commit_id"])
            if sync["dataset_version"] else []
        )
        commits.append({
            "commitId": row["commit_id"], "epoch": row["epoch"], "risk": row["risk"],
            "addedLines": row["added_lines"], "deletedLines": row["deleted_lines"],
            "files": row["files"], "subject": row["subject"], "authorName": row["author_name"],
            "repairEvidence": evidence,
        })
    body = {
        "format": BUNDLE_FORMAT,
        "exportedAt": utc_now(),
        "snapshot": snapshot,
        "analysis": {"syncId": sync_id, "status": sync["status"], "datasetVersion": sync["dataset_version"],
                     "modelId": sync["model_id"], "runId": sync["run_id"]},
        "model": {"modelId": sync["model_id"], "runId": sync["run_id"]},
        "commits": commits,
        "coverage": {"commitsTotal": snapshot.get("totalCommits", len(commits)),
                     "commitsScored": len(commits)},
        "candidates": [],
        "personalDataIncluded": False,
    }
    if sync['feature_source_json']:
        model_sha = json.loads(sync['feature_source_json']).get('modelSha256')
        if model_sha:
            body['model']['sha256'] = model_sha
    if sync['feature_schema_version']:
        body['model']['featureSchema'] = sync['feature_schema_version']
    if saved_model_evidence:
        evidence = json.loads(saved_model_evidence[0])
        body['modelEvidence'] = evidence
        _validate_model_evidence(body)
        try:
            body['lineRanking'] = build_line_ranking(snapshot, evidence)
        except LineRankingError as exc:
            raise PrCheckError('IDENTITY_MISMATCH', f'行级排序无法由已保存证据生成：{exc}', 3) from exc
    body["contentSha256"] = _digest(body)
    return body


def _validate_bundle(bundle):
    if not isinstance(bundle, dict) or bundle.get("format") != BUNDLE_FORMAT:
        raise PrCheckError("INPUT_INVALID", "不是受支持的 PR 检查分析包", 4)
    saved = bundle.get("contentSha256")
    body = {key: value for key, value in bundle.items() if key != "contentSha256"}
    if saved != _digest(body):
        raise PrCheckError("INPUT_INVALID", "分析包内容哈希不匹配", 4)
    snapshot = bundle.get("snapshot") or {}
    analysis = bundle.get("analysis") or {}
    model = bundle.get("model") or {}
    if not snapshot.get("baseSha") or not snapshot.get("headSha"):
        raise PrCheckError("IDENTITY_MISMATCH", "分析包缺少基准或目标 SHA", 3)
    if analysis.get("modelId") != model.get("modelId") or analysis.get("runId") != model.get("runId"):
        raise PrCheckError("IDENTITY_MISMATCH", "分析包中的模型身份不一致", 3)
    _validate_model_evidence(bundle)
    _validate_line_ranking(bundle)
    return snapshot, analysis


def _validate_model_evidence(bundle):
    evidence = bundle.get('modelEvidence')
    if evidence is None:
        return
    snapshot, analysis = bundle['snapshot'], bundle['analysis']
    if (not isinstance(evidence, dict) or evidence.get('schema') != 'pr-model-evidence-v1'
            or any(evidence.get(key) != snapshot.get(key) for key in ('snapshotId', 'baseSha', 'headSha'))
            or evidence.get('syncId') != analysis.get('syncId')
            or (evidence.get('model') or {}).get('modelId') != analysis.get('modelId')):
        raise PrCheckError('IDENTITY_MISMATCH', '行级证据与快照、分析或模型身份不一致', 3)


def _validate_line_ranking(bundle):
    ranking = bundle.get('lineRanking')
    if ranking is None:
        return
    snapshot, analysis = bundle['snapshot'], bundle['analysis']
    evidence = bundle.get('modelEvidence')
    if (not isinstance(ranking, dict) or ranking.get('schema') != 'pr-line-ranking-v1'
            or evidence is None
            or any(ranking.get(key) != snapshot.get(key)
                   for key in ('snapshotId', 'baseSha', 'headSha'))
            or ranking.get('syncId') != analysis.get('syncId')
            or (ranking.get('model') or {}).get('modelId') != analysis.get('modelId')
            or (ranking.get('model') or {}).get('sha256') != (evidence.get('model') or {}).get('sha256')):
        raise PrCheckError('IDENTITY_MISMATCH', '行级排序与快照、分析或模型身份不一致', 3)
    population = ranking.get('population') or {}
    lines = ranking.get('lines')
    if (not isinstance(lines, list) or not isinstance(population, dict)
            or population.get('scoredLines') != len(lines)
            or sum(population.get(tier, 0) for tier in ('top', 'elevated', 'baseline')) != len(lines)
            or not isinstance(population.get('allTied'), bool)):
        raise PrCheckError('IDENTITY_MISMATCH', '行级排序的母数或档位计数不一致', 3)
    seen = set()
    for row in lines:
        key = (row.get('path'), row.get('line')) if isinstance(row, dict) else None
        if (key is None or key in seen or not isinstance(row.get('path'), str)
                or not isinstance(row.get('line'), int) or row['line'] < 1
                or row.get('tier') not in ('top', 'elevated', 'baseline')
                or not isinstance(row.get('rank'), int) or not 1 <= row['rank'] <= len(lines)
                or isinstance(row.get('score'), bool) or not isinstance(row.get('score'), (int, float))
                or not math.isfinite(row['score'])):
            raise PrCheckError('IDENTITY_MISMATCH', '行级排序包含无效行或重复位置', 3)
        seen.add(key)


def build_report(bundle):
    snapshot, analysis = _validate_bundle(bundle)
    commits = bundle.get("commits") or []
    coverage = bundle.get("coverage") or {}
    total = coverage.get("commitsTotal", len(commits))
    scored = coverage.get("commitsScored", len(commits))
    scored_ids = {row["commitId"] for row in commits}
    unscored = [row["sha"] for row in snapshot.get("commits") or [] if row["sha"] not in scored_ids]
    limitations = [
        "模型分数是提交级估计，不是缺陷概率，也不是行级定位。",
        "报告只读取已保存分数，不重新推理、不训练、不选择模型。",
        "后续修复证据来自历史 SZZ，只是参考证据，不是模型生成的修复建议。",
        "默认不包含个人草稿、笔记或反馈；报告不修改远端 PR，也不构成合并门禁。",
    ]
    if scored < total:
        limitations.append(f"只覆盖 {scored}/{total} 个提交，未覆盖提交不能视为低风险。")
    if not bundle.get("candidates"):
        limitations.append("该分析没有静态代码候选位置，候选未生成或不可用。")
    report = {
        "format": REPORT_FORMAT,
        "generatedAt": utc_now(),
        "repository": {"owner": snapshot.get("owner"), "name": snapshot.get("name")},
        "pullRequest": {"number": snapshot.get("number"), "title": snapshot.get("title"),
                        "url": snapshot.get("url")},
        "baseSha": snapshot.get("baseSha"),
        "headSha": snapshot.get("headSha"),
        "snapshotId": snapshot.get("snapshotId"),
        "analysis": analysis,
        "model": bundle.get("model"),
        "coverage": {"commitsTotal": total, "commitsScored": scored,
                     "commitsComplete": snapshot.get("commitsComplete"), "unscoredCommitIds": unscored,
                     "filesTotal": snapshot.get("totalFiles"),
                     "filesComplete": snapshot.get("filesComplete")},
        "commits": commits,
        "candidates": bundle.get("candidates") or [],
        "personalDataIncluded": False,
        "limitations": limitations,
    }
    if bundle.get('modelEvidence') is not None:
        report['modelEvidence'] = bundle['modelEvidence']
    if bundle.get('lineRanking') is not None:
        report['lineRanking'] = bundle['lineRanking']
    report['contentSha256'] = _digest(report)
    return report


def markdown_report(report):
    evidence_rows = [
        (commit, evidence)
        for commit in report["commits"]
        for evidence in commit.get("repairEvidence") or []
    ]
    lines = [
        "# PR 检查报告",
        "",
        f"- 仓库：{report['repository'].get('owner')}/{report['repository'].get('name')}",
        f"- PR：#{report['pullRequest'].get('number')} {report['pullRequest'].get('title') or ''}".rstrip(),
        f"- 基准：{report['baseSha']}",
        f"- 目标：{report['headSha']}",
        f"- 模型：{report['model'].get('modelId')} · 运行 {report['model'].get('runId')}",
        f"- 覆盖：{report['coverage']['commitsScored']}/{report['coverage']['commitsTotal']} 个提交",
        "",
        "## 提交分数",
        "",
        "| 提交 | 分数 | 新增行 | 删除行 | 文件数 | 标题 |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in report["commits"]:
        subject = (item['subject'] or '').partition('\n')[0][:80]
        lines.append(f"| `{item['commitId'][:12]}` | {item['risk']:.4f} | {item['addedLines']} | "
                     f"{item['deletedLines']} | {item['files']} | {subject} |")
    if report['coverage'].get('unscoredCommitIds'):
        lines += ['', '未评分提交', '']
        lines += [f"- `{commit}`" for commit in report['coverage']['unscoredCommitIds']]
    if evidence_rows:
        lines += ["", "## 后续修复证据", "",
                  "| 引入提交 | 修复提交 | 文件 | 修复 diff 行 | 引入行 |",
                  "| --- | --- | --- | --- | --- |"]
        for commit, evidence in evidence_rows:
            fix = f"`{evidence['fixCommit'][:12]}`"
            anchor = evidence.get("diffAnchor")
            parent = evidence.get("parentRanges") or []
            if anchor and parent:
                fix = f"[{evidence['fixCommit'][:12]}](https://github.com/{report['repository']['owner']}/"
                fix += f"{report['repository']['name']}/commit/{evidence['fixCommit']}#{anchor}L{parent[0][0]})"
            lines.append(
                f"| `{commit['commitId'][:12]}` | {fix} | {evidence['path']} | "
                f"{_ranges(evidence.get('parentRanges'))} | {_ranges(evidence.get('lineRanges'))} |"
            )
    model_evidence = report.get('modelEvidence')
    if model_evidence:
        model = model_evidence['model']
        lines += ['', '## 已保存的模型行级排序', '',
                  f"{model['name']} · 权重 `{model['sha256']}` · 解释 `{model_evidence['explanation']['kind']}`", '']
        for commit in model_evidence['commits']:
            candidates = sorted((row for row in commit['lines'] if row['score'] is not None),
                                key=lambda row: (-row['score'], row['path'], row['line']))
            mapped = sum(row['headLine'] is not None for row in candidates)
            lines.append(f"- `{commit['commitId']}` · {mapped}/{len(candidates)} 行可定位到目标侧")
            for row in candidates[:10]:
                location = (f"目标侧 {row['headLine']} 行" if row['headLine'] is not None else
                            f"原始版本 `{row['revision'][:12]}` {row['line']} 行")
                lines.append(f"  - `{row['path']}` · {location} · 行分 {row['score']:.6f}")
    ranking = report.get('lineRanking')
    if ranking:
        population = ranking['population']
        rule = ranking['rule']
        lines += ['', '## PR 范围行级排序分档', '',
                  f"共 {population['scoredLines']} 行有效行分；前 {rule['topPercent']}% "
                  f"{population['top']} 行，{rule['topPercent']}–{rule['elevatedPercent']}% "
                  f"{population['elevated']} 行，其余已评分 {population['baseline']} 行。",
                  '',
                  '三档只表示同一次固定分析内的研究排序，不是缺陷概率，也不改变提交分数或合并结论。']
        if population['allTied']:
            lines.append('全部分数相同，没有更高档行。')
        ranked = sorted(ranking['lines'], key=lambda row: (row['rank'], row['path'], row['line']))
        tier_labels = {'top': '前 10%', 'elevated': '10–30%', 'baseline': '其余已评分'}
        for row in ranked[:10]:
            lines.append(f"- `{row['path']}` · 目标侧 {row['line']} 行 · "
                         f"第 {row['rank']} 位 · {tier_labels.get(row['tier'], row['tier'])} · 行分 {row['score']:.6f}")
    lines += ["", "## 限制", ""]
    lines += [f"- {item}" for item in report["limitations"]]
    return "\n".join(lines) + "\n"


def _ranges(value):
    if not value:
        return "—"
    return "、".join(
        f"{start}" if start == end else f"{start}–{end}"
        for start, end in value[:4]
    ) + ("…" if len(value) > 4 else "")


def write_report(bundle, output, fmt="json"):
    report = build_report(bundle)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "markdown":
        path.write_text(markdown_report(report), encoding="utf-8")
    elif fmt == "json":
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        raise PrCheckError("INPUT_INVALID", "报告格式必须是 json 或 markdown", 4)
    return report, path
