"""本地提交范围的 JITLine 语义模型推理与 LIME 行级证据。"""
from __future__ import annotations

import math
import re
from pathlib import Path

from ..author_repro import jitline, jitline_package
from ..catalog_storage import utc_now
from ..errors import BaselineError
from ..multilang_languages import LANGUAGE_LABELS, header_language_hint, language_for_path
from ..services import pr_git_input
from . import collect
from .catalog import JITLINE_MULTILANGUAGE_SCHEMA, JITLINE_SCHEMAS

JITLINE_LINE_METHOD = "lime-token-contribution"
RESEARCH_SCORE_LABEL = "研究排序分，不是缺陷概率"
CAPABILITY = "commit-score+lime-line-evidence"
HEX64 = re.compile(r"^[a-f0-9]{64}$")
JITLINE_METHOD_DECLARATION = {
    "method": JITLINE_LINE_METHOD,
    "name": "LIME 词元贡献",
    "unit": "local-weight",
    "baseline": "JITLine 固定 LIME 背景样本（256 行，seed 42）",
    "cost": "每个提交 512 次局部扰动采样，按新增行汇总正向词元权重",
    "costClass": "high",
    "deterministic": True,
    "limitations": [
        "LIME 词元贡献是局部代理权重，不是概率变化、因果效应或可加特征分解。",
        "行分为正向词元权重之和，只用于研究排序，不是缺陷概率。",
    ],
}


def _nonempty(value):
    return value if isinstance(value, str) and value.strip() else None


def _artifact_sha(payload, manifest, manifest_sha256):
    candidate = payload.get("sha256")
    if isinstance(candidate, str) and HEX64.fullmatch(candidate):
        return candidate
    weights = (manifest.get("files") or {}).get(jitline_package.WEIGHTS)
    if isinstance(weights, str) and HEX64.fullmatch(weights):
        return weights
    if isinstance(manifest_sha256, str) and HEX64.fullmatch(manifest_sha256):
        return manifest_sha256
    return None


def _declared_languages(payload, schema, identity=None):
    for source in (identity or {}, payload):
        declared = source.get("languages")
        if isinstance(declared, list) and declared and all(
            isinstance(item, str) and item for item in declared
        ):
            return list(declared)
    return ["java"] if schema == "jitline-git-java-v1" else []


def _local_commit_changes(repo, entry, *, languages, header_hint, header_state):
    """解析提交相对第一父的统一 diff；目标侧新增行带提交内行号。"""
    sha = entry["id"]
    parent = entry["parents"][0] if entry["parents"] else None
    if len(entry["parents"]) > 1:
        return [], [{"reason": "merge-commit"}]
    renamed = pr_git_input._renames(repo, parent, sha)
    previous_paths = {target: source for source, target in renamed.items()}
    result, skipped = [], []
    for file in entry["files"]:
        path = file["path"]
        if path in renamed:
            continue
        previous = previous_paths.get(path, path)
        language = language_for_path(path, hint=header_hint)
        reason = None
        if language not in languages:
            if Path(path).suffix.lower() in (".h", ".hh", ".hpp", ".hxx"):
                reason = ("header-language-ambiguous"
                          if header_state == "ambiguous-source-extensions"
                          else "header-language-unknown")
            else:
                reason = "unsupported-language"
        elif not pr_git_input._is_source_path(path) or pr_git_input._generated_path(path):
            reason = "generated-or-skipped-path"
        elif file["binary"]:
            reason = "binary"
        if reason:
            skipped.append({"path": path, "reason": reason})
            continue
        patch = pr_git_input._file_patch(repo, parent, sha, dict.fromkeys((previous, path)))
        for side, number, code in pr_git_input._lines(patch):
            result.append({
                "path": path if side == "head" else previous,
                "side": side,
                "line": number,
                "headLine": number if side == "head" else None,
                "text": code,
                "revision": sha if side == "head" else parent,
            })
    return result, skipped


def _prepare_commits(repo, records, entry_by_id, *, languages, header_hint, header_state):
    prepared = []
    for record in records:
        entry = entry_by_id.get(record["id"])
        if entry is None or len(entry["parents"]) > 1:
            continue
        lines, skipped = _local_commit_changes(
            repo, entry, languages=languages, header_hint=header_hint, header_state=header_state,
        )
        prepared.append({
            "id": record["id"], "epoch": record["epoch"], "time": record["time"],
            "subject": record["subject"], "authorName": record["authorName"],
            "filePaths": record["filePaths"], "metrics": record["metrics"],
            "lines": lines, "skipped": skipped,
            "features": {name: float(record["metrics"][name])
                         for name in jitline.METRIC_FEATURES},
        })
    return prepared


def _line_contributions(tokens):
    result = []
    for token in tokens or []:
        weight = float(token["weight"])
        result.append({
            "feature": str(token["token"]),
            "value": 1.0,
            "baseline": 0.0,
            "delta": weight,
            "direction": "increases" if weight > 0 else "decreases",
        })
    return result


def _summary_contributions(rows, limit=5):
    totals = {}
    for row in rows:
        for item in row["contributions"]:
            entry = totals.setdefault(item["feature"], [0.0, 0.0])
            entry[0] += item["value"]
            entry[1] += item["delta"]
    ordered = sorted(totals.items(), key=lambda pair: (-abs(pair[1][1]), pair[0]))[:limit]
    return [{
        "feature": token,
        "value": values[0],
        "baseline": 0.0,
        "delta": values[1],
        "direction": "increases" if values[1] > 0 else "decreases",
    } for token, values in ordered]


def _dominant_language(paths, header_hint):
    counts = {}
    for path in paths:
        language = language_for_path(path, hint=header_hint)
        counts[language] = counts.get(language, 0) + 1
    if not counts:
        return None
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def _line_evidence(commit, prediction, *, model, languages, header_hint, artifact_sha):
    head_lines = []
    for line in prediction.get("lines") or []:
        if line.get("side") != "head":
            continue
        number = line.get("headLine") if line.get("headLine") is not None else line.get("line")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            continue
        head_lines.append(line)
    rows = []
    for line in head_lines:
        tokens = line.get("tokens") or []
        if line.get("score") is None or not tokens:
            continue
        number = int(line.get("headLine") if line.get("headLine") is not None else line["line"])
        rows.append({
            "path": line["path"],
            "line": number,
            "text": line["text"],
            "score": float(line["score"]),
            "contributions": _line_contributions(tokens),
        })
    rows.sort(key=lambda item: (-item["score"], item["path"], item["line"]))
    listed = len(rows)
    unlisted = len(head_lines) - listed
    head_paths = [line["path"] for line in head_lines]
    row_paths = [row["path"] for row in rows]
    coverage = {
        "headLines": len(head_lines),
        "listedLines": listed,
        "unlistedLines": unlisted,
        "zeroScoreLines": sum(1 for row in rows if row["score"] == 0),
        "unlistedReason": "no-token-contribution" if unlisted else None,
        "modelLanguages": list(languages),
        "headLanguages": sorted({language_for_path(path, hint=header_hint) for path in head_paths}),
    }
    caveats = [
        "研究排序分来自 LIME 词元正权重之和，不是缺陷概率。",
        "行分为 0 不代表该行无缺陷。",
        "无词元贡献的行（score 为空或没有词元权重）不列入行列表，也不参与排序。",
        "行级贡献只根据该提交补丁的新增行文本计算，不读取完整文件上下文。",
        "提交级分数与行级研究排序分口径不同，不能相加或互相替代。",
    ]
    if unlisted:
        caveats.append(
            f"本次提交有 {unlisted} 行新增行属于无词元贡献行（score 为空或没有词元权重），未列入行列表，也不参与排序。"
        )
    available = bool(rows)
    language_paths = row_paths if rows else head_paths
    return {
        "status": "available" if available else "not-available",
        "reason": None if available else (
            "新增行没有可归因的词元贡献" if head_lines
            else "该提交没有模型支持语言的目标侧新增行"
        ),
        "researchScore": rows[0]["score"] if available else None,
        "researchScoreLabel": RESEARCH_SCORE_LABEL,
        "researchScoreKind": "uncalibrated-research-ranking",
        "language": _dominant_language(language_paths, header_hint),
        "languageCoverage": {**coverage, "supportedLanguages": list(languages)},
        "supportedLanguages": list(languages),
        "locationSource": "fixed-commit-patch",
        "location": {
            "kind": "fixed-commit-patch",
            "commitId": commit["id"],
            "paths": sorted({row["path"] for row in rows}) if rows else sorted(set(head_paths)),
            "side": "head",
        },
        "model": model,
        "attribution": {
            "kind": JITLINE_LINE_METHOD, "label": "LIME 词元贡献",
            "unit": "local-weight", "available": True,
        },
        "artifactSha256": artifact_sha,
        "caveats": caveats,
        "contributions": _summary_contributions(rows),
        "lines": rows,
        "coverage": coverage,
    }


def _commit_explanation():
    return {
        "status": "not-supported",
        "method": JITLINE_LINE_METHOD,
        "unit": "local-weight",
        "items": [],
        "summary": "JITLine 模型提供提交分与 LIME 词元级行级贡献，不提供表格特征级解释；提交级预测分数仍然有效。",
        "contributionTotal": None,
        "baselineSource": None,
        "stability": None,
        "limitations": [
            "JITLine 读取规范化新增/删除代码词元与 14 项历史特征，不支持表格遮挡、线性分解等提交特征解释。",
            "行级 LIME 贡献见该提交的行级研究证据，用于排序，不是缺陷概率。",
        ],
    }


def analyze_jitline(repo, base_sha, head_sha, ids, catalog, model_id, schema, *,
                    max_candidate_files=50, identity=None):
    from . import commit_analysis as base

    try:
        bundle, payload, manifest_sha256, _explanation, manifest = catalog.load_pr_trial(model_id)
    except BaselineError as exc:
        raise base.CommitAnalysisError(getattr(exc, "code", "MODEL_UNAVAILABLE"),
                                       f"模型不可用：{exc}", 2) from exc
    schema = payload.get("featureSchemaVersion") or manifest.get("inputSchema") or schema
    if schema not in JITLINE_SCHEMAS:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {schema} 不能由本地 JITLine 提交链路生成", 5)
    feature_schema = (collect.SCHEMA_NAME if schema == JITLINE_MULTILANGUAGE_SCHEMA
                      else collect.REXP_DECAY_SCHEMA)
    entries, unparsed = collect._entries(repo, head_sha)
    entry_by_id = {entry["id"]: entry for entry in entries}
    records = base._features_from_entries(entries, set(ids), schema=feature_schema)
    if feature_schema == collect.REXP_DECAY_SCHEMA:
        # 与 services/pr_git_input._features 的在线口径一致：JIT-Fine 训练数据熵以 2 为底。
        for record in records:
            record["metrics"]["entropy"] = record["metrics"]["entropy"] / math.log(2)
    if not records:
        raise base.CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    languages = _declared_languages(payload, schema, identity)
    if not languages:
        raise base.CommitAnalysisError("SCHEMA_UNSUPPORTED", "模型未声明可用语言", 5)
    range_paths = sorted({path for record in records for path in record["filePaths"]})
    header_hint, header_state = header_language_hint(range_paths, languages)
    prepared = _prepare_commits(
        repo, records, entry_by_id, languages=languages,
        header_hint=header_hint, header_state=header_state,
    )
    if schema == JITLINE_MULTILANGUAGE_SCHEMA:
        for commit in prepared:
            commit["code"] = jitline_package.added_code(
                line["text"] for line in commit["lines"] if line["side"] == "head")
        ready = [commit for commit in prepared if commit["code"]]
    else:
        for commit in prepared:
            if commit["lines"]:
                commit["code"] = jitline.change_text(
                    (line["text"] for line in commit["lines"] if line["side"] == "head"),
                    (line["text"] for line in commit["lines"] if line["side"] == "base"))
        ready = [commit for commit in prepared if commit["lines"]]
    if not ready:
        supported = "、".join(LANGUAGE_LABELS.get(item, item) for item in languages)
        raise base.CommitAnalysisError(
            "NO_CHANGES",
            f"范围内没有可分析的改动（模型支持 {supported}），请选择兼容模型", 2)
    for commit in ready:
        commit["message"] = collect._run(
            repo, ["show", "-s", "--format=%B", commit["id"]]).stdout.rstrip("\n")
    try:
        predictions = list(jitline_package.predict(bundle, ready))
    except BaselineError as exc:
        raise base.CommitAnalysisError(getattr(exc, "code", "INFERENCE_ERROR"),
                                       f"JITLine 推理失败：{exc}", 5) from exc
    model_name = _nonempty(payload.get("name"))
    model_method = _nonempty(payload.get("method")) or _nonempty(manifest.get("format"))
    model_sha = _artifact_sha(payload, manifest, manifest_sha256)
    run_id = (_nonempty(payload.get("artifactRunId")) or _nonempty(payload.get("runId"))
              or manifest_sha256)
    model_record = {
        "id": _nonempty(payload.get("modelId")) or model_id,
        "name": model_name,
        "version": model_method,
        "artifactSha256": model_sha,
    }
    commits = []
    for commit, prediction in zip(ready, predictions, strict=True):
        raw_risk = prediction.get("score")
        if (not isinstance(raw_risk, (int, float)) or isinstance(raw_risk, bool)
                or not math.isfinite(float(raw_risk))):
            raise base.CommitAnalysisError("INFERENCE_ERROR", "JITLine 未返回有效提交分", 5)
        explanation = _commit_explanation()
        metrics = commit["metrics"]
        commits.append({
            "commitId": commit["id"],
            "epoch": commit["epoch"],
            "time": commit["time"],
            "subject": commit["subject"],
            "authorName": commit["authorName"],
            "risk": float(raw_risk),
            "addedLines": metrics["la"],
            "deletedLines": metrics["ld"],
            "files": metrics["nf"],
            "filePaths": commit["filePaths"],
            "explanation": explanation,
            "explanations": [explanation],
            "lineEvidence": _line_evidence(
                commit, prediction, model=model_record, languages=languages,
                header_hint=header_hint, artifact_sha=model_sha,
            ),
        })
    paths = sorted({path for record in records for path in record["filePaths"]})
    participants = base._candidate_coverage(repo, head_sha, paths, max_candidate_files)
    for candidate in participants["candidates"]:
        candidate["evidenceKind"] = "rule"
        candidate["lineEvidenceStatus"] = "rule-only"
        candidate["researchScore"] = None
    commits.sort(key=lambda item: (-item["risk"], item["commitId"]))
    fingerprint = base._digest({
        "baseSha": base_sha, "headSha": head_sha, "modelRunId": run_id,
        "commits": [item["commitId"] for item in commits],
    })
    limitations = [
        "提交级分数由 JITLine 模型基于 14 项历史特征与规范化代码词元给出，不是缺陷概率。",
        "JITLine 的提交级解释不采用表格特征遮挡方法；模型只提供提交分与 LIME 行级词元贡献。",
        "行级研究排序分来自 LIME 正向词元贡献之和，不是缺陷概率；0 分不代表无缺陷，且不与提交分相加。",
        "没有可归因词元贡献（score 为空）的新增行不列入行级证据，也不参与排序；行级证据不读取完整文件上下文。",
        "行级证据仅覆盖模型声明语言的文件；缺少模型支持语言改动的提交不评分。",
        "候选位置来自静态规则，与模型分数分属不同依据，不换算成行级概率。",
        "历史特征依赖第一父链；合并提交不进入评分。",
        "报告默认不评论 PR、不阻断合并、不修改远端配置。",
    ]
    for item in payload.get("limitations") or []:
        if isinstance(item, str) and item.strip() and item not in limitations:
            limitations.append(item)
    body = {
        "format": "jit-commit-analysis-v2",
        "generatedAt": utc_now(),
        "analysisId": fingerprint[:16],
        "contentSha256": None,
        "repository": {"path": str(repo), "baseSha": base_sha, "headSha": head_sha,
                       "commitsInRange": len(ids)},
        "model": {
            "modelId": _nonempty(payload.get("modelId")) or model_id,
            "name": model_name,
            "runId": run_id,
            "method": model_method,
            "featureSchema": schema,
            "parameters": manifest.get("explanation"),
            "modelSha256": model_sha,
            "languages": languages,
            "capability": CAPABILITY,
        },
        "methodDirectory": [dict(JITLINE_METHOD_DECLARATION)],
        "selectedMethods": [JITLINE_LINE_METHOD],
        "explanationsStatus": "not-supported",
        "coverage": {"commitsTotal": len(ids), "commitsScored": len(commits),
                     "commitsWithoutChanges": len(ids) - len(commits),
                     "unparsedHistory": unparsed,
                     "candidateFiles": len(paths), "candidates": participants["analyzed"],
                     "candidatesSkipped": participants["skipped"],
                     "ruleSets": participants["ruleSets"]},
        "commits": commits,
        "candidates": participants["candidates"],
        "limitations": limitations,
    }
    body["contentSha256"] = base._digest({
        key: value for key, value in body.items() if key not in ("generatedAt", "contentSha256")
    })
    return body
