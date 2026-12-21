"""本地提交范围的 JIT-Smart、JIT-Fine 与 DeepJIT 试用模型推理。"""
from __future__ import annotations

import importlib.util
import math
import os

from ..errors import BaselineError
from .catalog import DEEPJIT_TRIAL_SCHEMAS, SEMANTIC_PR_SCHEMA

JITSMART_SCHEMAS = ("jitsmart-git-java-v1", "jitsmart-git-multilanguage-v1")
JITFINE_SCHEMAS = ("jitfine-git-java-v1", "jitfine-git-multilanguage-v1")
TEXT_TRIAL_SCHEMAS = (*JITSMART_SCHEMAS, *JITFINE_SCHEMAS, *DEEPJIT_TRIAL_SCHEMAS)
CAPABILITIES = {
    **{schema: "commit-score+line-ranking" for schema in JITSMART_SCHEMAS},
    **{schema: "commit-score+attention" for schema in JITFINE_SCHEMAS},
    **{schema: "commit-score" for schema in DEEPJIT_TRIAL_SCHEMAS},
    SEMANTIC_PR_SCHEMA: "commit-score",
}
TEXT_RUNTIME_DEPENDENCIES = ("numpy", "torch", "sklearn", "transformers", "tokenizers")
SEMANTIC_RUNTIME_DEPENDENCIES = ("numpy", "torch", "transformers", "scipy", "sklearn", "joblib")


def trial_origin(schema):
    """把试用 schema 映射到来源方法；未知 schema 返回 None。"""
    if schema in JITSMART_SCHEMAS:
        return "jitsmart"
    if schema in JITFINE_SCHEMAS:
        return "jitfine"
    if schema in DEEPJIT_TRIAL_SCHEMAS:
        return "deepjit"
    return None


def semantic_runtime_reason():
    """本机运行语义融合模型的前置条件；返回 None 表示可尝试运行。"""
    missing = [name for name in SEMANTIC_RUNTIME_DEPENDENCIES
               if importlib.util.find_spec(name) is None]
    if missing:
        return "缺少运行依赖：" + "、".join(missing)
    try:
        from ..author_repro.catalog import material_entry
        from ..author_repro.data import material_path

        entry = material_entry("codebert-base")
        directory = material_path("codebert-base")
    except BaselineError as exc:
        return str(exc)
    missing_files = [name for name in entry.get("files") or []
                     if not (directory / name).is_file()]
    if missing_files:
        return "本机缺少 CodeBERT 权重：" + "、".join(missing_files)
    return None


def local_availability_reason(schema):
    """检查本地提交链路所需的运行依赖；返回 None 表示可列出或运行。"""
    if schema == SEMANTIC_PR_SCHEMA:
        return semantic_runtime_reason()
    if trial_origin(schema) is None:
        return "本地提交检查不支持该 schema"
    missing = [name for name in TEXT_RUNTIME_DEPENDENCIES
               if importlib.util.find_spec(name) is None]
    if missing:
        return "缺少运行依赖：" + "、".join(missing)
    return None


def _nonempty(value):
    return value if isinstance(value, str) and value.strip() else None


def _declared_languages(payload, schema, identity, manifest=None):
    for source in (identity or {}, payload, manifest or {}):
        declared = source.get("languages")
        if isinstance(declared, list) and declared and all(
            isinstance(item, str) and item for item in declared
        ):
            return list(declared)
    return ["java"] if schema.endswith("-java-v1") else []


def _model_controls(payload, manifest, manifest_sha256, model_id):
    from . import commit_analysis_jitline as jitline_analysis

    model_id_value = _nonempty(payload.get("modelId")) or model_id
    model_name = _nonempty(payload.get("name"))
    model_method = (_nonempty(payload.get("method")) or _nonempty(manifest.get("format"))
                    or model_id_value)
    model_sha = jitline_analysis._artifact_sha(payload, manifest, manifest_sha256)
    run_id = (_nonempty(payload.get("artifactRunId")) or _nonempty(payload.get("runId"))
              or manifest_sha256 or model_id_value)
    return model_id_value, model_name, model_method, model_sha, run_id


def _build_report(*, repo, base_sha, head_sha, ids, model, method_directory,
                  selected_methods, explanations_status, commits, paths,
                  participants, unparsed, limitations, coverage_extra=None):
    from ..catalog_storage import utc_now
    from . import commit_analysis as base

    for candidate in participants["candidates"]:
        candidate["evidenceKind"] = "rule"
        candidate["lineEvidenceStatus"] = "rule-only"
        candidate["researchScore"] = None
    fingerprint = base._digest({
        "baseSha": base_sha, "headSha": head_sha, "modelRunId": model["runId"],
        "commits": [item["commitId"] for item in commits],
    })
    coverage = {
        "commitsTotal": len(ids),
        "commitsScored": len(commits),
        "commitsWithoutChanges": len(ids) - len(commits),
        "unparsedHistory": unparsed,
        "candidateFiles": len(paths),
        "candidates": participants["analyzed"],
        "candidatesSkipped": participants["skipped"],
        "ruleSets": participants["ruleSets"],
    }
    if coverage_extra:
        coverage.update(coverage_extra)
    body = {
        "format": "jit-commit-analysis-v2",
        "generatedAt": utc_now(),
        "analysisId": fingerprint[:16],
        "contentSha256": None,
        "repository": {
            "path": str(repo), "baseSha": base_sha, "headSha": head_sha,
            "commitsInRange": len(ids),
        },
        "model": model,
        "methodDirectory": method_directory,
        "selectedMethods": selected_methods,
        "explanationsStatus": explanations_status,
        "coverage": coverage,
        "commits": sorted(commits, key=lambda item: (-item["risk"], item["commitId"])),
        "candidates": participants["candidates"],
        "limitations": limitations,
    }
    body["contentSha256"] = base._digest({
        key: value for key, value in body.items()
        if key not in ("generatedAt", "contentSha256")
    })
    return body


def _unavailable_line_evidence(reason, *, supported_languages=None):
    return {
        "status": "not-available",
        "reason": reason,
        "researchScore": None,
        "researchScoreLabel": "研究排序分，不是缺陷概率",
        "supportedLanguages": list(supported_languages or []),
        "contributions": [],
        "lines": [],
    }


def _pr_text_runtime():
    try:
        from ..author_repro import pr_text_package
    except ImportError as exc:
        raise BaselineError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"研究试用模型运行依赖缺失：{exc}") from exc
    return pr_text_package


def _commit_explanation(origin, manifest):
    explanation = manifest.get("explanation")
    kind = (_nonempty(explanation.get("kind"))
            if isinstance(explanation, dict) else None)
    if origin == "deepjit":
        return {
            "status": "not-supported",
            "method": kind or "commit-message",
            "unit": None,
            "items": [],
            "summary": "DeepJIT 消息版只读取提交说明与固定代码占位输入，"
                       "不提供表格特征级解释；提交级预测分数仍然有效。",
            "contributionTotal": None,
            "baselineSource": None,
            "stability": None,
            "limitations": [
                "DeepJIT 消息版只读取提交说明与固定代码占位输入，不读取真实代码 diff。",
                "提交分不是缺陷概率，也不提供行级证据。",
            ],
        }
    if origin == "jitfine":
        return {
            "status": "not-supported",
            "method": kind or "cls-attention",
            "unit": "local-weight",
            "items": [],
            "summary": "JIT-Fine 模型提供提交分与 CLS 注意力行级证据，"
                       "不提供表格特征级解释；提交级预测分数仍然有效。",
            "contributionTotal": None,
            "baselineSource": None,
            "stability": None,
            "limitations": [
                "JIT-Fine 读取提交说明、增删代码词元与 14 项历史特征，"
                "不支持表格遮挡、线性分解等提交特征解释。",
                "行级 CLS 注意力权重见该提交的行级研究证据，只用于排序，不是缺陷概率。",
            ],
        }
    return {
        "status": "not-supported",
        "method": kind or "line-classifier-score",
        "unit": None,
        "items": [],
        "summary": "JIT-Smart 模型提供提交分与 HAN 行分类行级分，"
                   "不提供表格特征级解释；提交级预测分数仍然有效。",
        "contributionTotal": None,
        "baselineSource": None,
        "stability": None,
        "limitations": [
            "JIT-Smart 读取提交说明、增删代码词元与 14 项历史特征，"
            "不支持表格遮挡、线性分解等提交特征解释。",
            "行级 HAN 行分类分见该提交的行级研究证据，只用于排序，不是缺陷概率。",
        ],
    }


def _token_contributions(tokens):
    result = []
    for token in tokens or []:
        if not isinstance(token, dict):
            continue
        name = token.get("token")
        weight = token.get("weight")
        if (not isinstance(name, str) or not name
                or not isinstance(weight, (int, float)) or isinstance(weight, bool)
                or not math.isfinite(float(weight))):
            continue
        result.append({
            "feature": name,
            "value": 1.0,
            "baseline": 0.0,
            "delta": float(weight),
            "direction": "increases" if float(weight) > 0 else "decreases",
        })
    return result


def _head_lines(prediction):
    result = []
    for line in prediction.get("lines") or []:
        if not isinstance(line, dict) or line.get("side") != "head":
            continue
        number = line.get("headLine") if line.get("headLine") is not None else line.get("line")
        if type(number) is not int or number < 1:
            continue
        result.append((line, number))
    return result


def _line_evidence_smart(commit, prediction, *, model, languages, header_hint, artifact_sha):
    from ..multilang_languages import language_for_path
    from . import commit_analysis_jitline as jitline_analysis

    head_lines = _head_lines(prediction)
    rows, unlisted = [], 0
    for line, number in head_lines:
        path = line.get("path")
        score = line.get("score")
        if (not isinstance(path, str) or not path
                or not isinstance(score, (int, float)) or isinstance(score, bool)
                or not math.isfinite(float(score))):
            unlisted += 1
            continue
        rows.append({
            "path": path,
            "line": number,
            "text": line.get("text") if isinstance(line.get("text"), str) else "",
            "score": float(score),
            "contributions": _token_contributions(line.get("tokens") or []),
        })
    rows.sort(key=lambda item: (-item["score"], item["path"], item["line"]))
    head_paths = [line.get("path") for line, _ in head_lines
                  if isinstance(line.get("path"), str)]
    row_paths = [row["path"] for row in rows]
    raw_coverage = prediction.get("coverage")
    model_coverage = dict(raw_coverage) if isinstance(raw_coverage, dict) else {}
    coverage = {
        "headLines": len(head_lines),
        "listedLines": len(rows),
        "unlistedLines": unlisted,
        "zeroScoreLines": sum(1 for row in rows if row["score"] == 0),
        "unlistedReason": "invalid-line-score" if unlisted else None,
        "modelLanguages": list(languages),
        "headLanguages": sorted({
            language_for_path(path, hint=header_hint) for path in head_paths
        }),
        "modelCoverage": model_coverage,
    }
    available = bool(rows)
    language_paths = row_paths if rows else head_paths
    caveats = [
        "行分来自 HAN 行分类分支的 softmax 输出，只用于研究排序，不是缺陷概率。",
        "行分为 0 不代表该行无缺陷。",
        "行级证据只使用该提交补丁的新增/删除行文本，不读取完整文件上下文。",
        "提交级分数与行级研究排序分口径不同，不能相加或互相替代。",
    ]
    if any(isinstance(model_coverage.get(key), int) and model_coverage[key] > 0
           for key in ("lineTruncations", "lineTokenTruncations", "commitTokenTruncations")):
        caveats.append("部分行或词元超出模型输入上限，被截断后不参与完整行级评分。")
    if unlisted:
        caveats.append(f"本次提交有 {unlisted} 行缺少有效 HAN 行分类分，未列入行列表，也不参与排序。")
    return {
        "status": "available" if available else "not-available",
        "reason": None if available else (
            "新增行没有有效的 HAN 行分类分" if head_lines
            else "该提交没有模型支持语言的目标侧新增行"),
        "researchScore": rows[0]["score"] if available else None,
        "researchScoreLabel": jitline_analysis.RESEARCH_SCORE_LABEL,
        "researchScoreKind": "uncalibrated-research-ranking",
        "language": jitline_analysis._dominant_language(language_paths, header_hint),
        "languageCoverage": {**coverage, "supportedLanguages": list(languages)},
        "supportedLanguages": list(languages),
        "locationSource": "fixed-commit-patch",
        "location": {
            "kind": "fixed-commit-patch",
            "commitId": commit["id"],
            "paths": sorted(set(row_paths)) if rows else sorted(set(head_paths)),
            "side": "head",
        },
        "model": model,
        "attribution": {
            "kind": "line-classifier-score", "label": "HAN 行分类分",
            "unit": "line-score", "available": True,
        },
        "artifactSha256": artifact_sha,
        "caveats": caveats,
        "contributions": jitline_analysis._summary_contributions(rows) if rows else [],
        "lines": rows,
        "coverage": coverage,
    }


def _line_evidence_fine(commit, prediction, *, model, languages, header_hint, artifact_sha):
    from ..multilang_languages import language_for_path
    from . import commit_analysis_jitline as jitline_analysis

    head_lines = _head_lines(prediction)
    rows, reasons = [], {}
    for line, number in head_lines:
        path = line.get("path")
        score = line.get("score")
        if score is None:
            reason = (line.get("reason") if isinstance(line.get("reason"), str)
                      and line.get("reason") else "no-mapped-tokens")
            reasons[reason] = reasons.get(reason, 0) + 1
            continue
        if (not isinstance(path, str) or not path
                or not isinstance(score, (int, float)) or isinstance(score, bool)
                or not math.isfinite(float(score))):
            reasons["invalid-line-score"] = reasons.get("invalid-line-score", 0) + 1
            continue
        rows.append({
            "path": path,
            "line": number,
            "text": line.get("text") if isinstance(line.get("text"), str) else "",
            "score": float(score),
            "contributions": _token_contributions(line.get("tokens") or []),
        })
    rows.sort(key=lambda item: (-item["score"], item["path"], item["line"]))
    head_paths = [line.get("path") for line, _ in head_lines
                  if isinstance(line.get("path"), str)]
    row_paths = [row["path"] for row in rows]
    raw_coverage = prediction.get("coverage")
    model_coverage = dict(raw_coverage) if isinstance(raw_coverage, dict) else {}
    coverage = {
        "headLines": len(head_lines),
        "listedLines": len(rows),
        "unlistedLines": len(head_lines) - len(rows),
        "zeroScoreLines": sum(1 for row in rows if row["score"] == 0),
        "unlistedReason": "；".join(
            f"{key}:{value}" for key, value in sorted(reasons.items())) or None,
        "unlistedReasons": reasons,
        "modelLanguages": list(languages),
        "headLanguages": sorted({
            language_for_path(path, hint=header_hint) for path in head_paths
        }),
        "modelCoverage": model_coverage,
    }
    available = bool(rows)
    language_paths = row_paths if rows else head_paths
    caveats = [
        "行分为最后一层 CLS 注意力在新增行词元上的权重之和，只用于研究排序，不是缺陷概率。",
        "行分为 0 不代表该行无缺陷。",
        "被截断或词元边界不明的行不提供行分，不列入行列表，也不参与排序。",
        "行级贡献只根据该提交补丁的新增行文本计算，不读取完整文件上下文。",
        "提交级分数与行级研究排序分口径不同，不能相加或互相替代。",
    ]
    unlisted = len(head_lines) - len(rows)
    if unlisted:
        caveats.append(
            f"本次提交有 {unlisted} 行未映射到可归因词元或超出截断上限，未列入行列表，也不参与排序。")
    return {
        "status": "available" if available else "not-available",
        "reason": None if available else (
            "新增行没有可归因的 CLS 注意力词元" if head_lines
            else "该提交没有模型支持语言的新增行"),
        "researchScore": rows[0]["score"] if available else None,
        "researchScoreLabel": jitline_analysis.RESEARCH_SCORE_LABEL,
        "researchScoreKind": "uncalibrated-research-ranking",
        "language": jitline_analysis._dominant_language(language_paths, header_hint),
        "languageCoverage": {**coverage, "supportedLanguages": list(languages)},
        "supportedLanguages": list(languages),
        "locationSource": "fixed-commit-patch",
        "location": {
            "kind": "fixed-commit-patch",
            "commitId": commit["id"],
            "paths": sorted(set(row_paths)) if rows else sorted(set(head_paths)),
            "side": "head",
        },
        "model": model,
        "attribution": {
            "kind": "cls-attention", "label": "CLS 注意力",
            "unit": "local-weight", "available": True,
        },
        "artifactSha256": artifact_sha,
        "caveats": caveats,
        "contributions": jitline_analysis._summary_contributions(rows) if rows else [],
        "lines": rows,
        "coverage": coverage,
    }


def _trial_limitations(origin, payload):
    common = [
        "分数是提交级模型估计，不是缺陷概率，也不是行级定位。",
        "候选位置来自静态规则，与模型分数分属不同依据，不换算成行级概率。",
        "历史特征依赖第一父链；合并提交不进入评分。",
        "报告默认不评论 PR、不阻断合并、不修改远端配置。",
    ]
    if origin == "deepjit":
        specific = [
            "DeepJIT 消息版只读取提交说明与固定代码占位输入，不读取真实代码 diff，不提供行级证据。",
            "提交分不是缺陷概率。",
        ]
    elif origin == "jitfine":
        specific = [
            "提交分由 JIT-Fine 基于提交说明、增删代码词元与 14 项历史特征给出，不是缺陷概率。",
            "行分为最后一层 CLS 注意力在新增行词元上的权重之和，只用于研究排序，不是缺陷概率，也不与提交分相加。",
            "被截断或词元边界不明的新增行不提供行分，不列入行列表，也不参与排序；行级证据不读取完整文件上下文。",
            "行级证据仅覆盖模型声明语言的文件；缺少模型支持语言改动的提交不评分。",
        ]
    else:
        specific = [
            "提交分由 JIT-Smart 基于提交说明、增删代码词元与 14 项历史特征给出，不是缺陷概率。",
            "行分为 HAN 行分类分支的 softmax 输出，只用于研究排序，不是缺陷概率，也不与提交分相加。",
            "行级模型最多处理前 256 行、每行 64 词元与 512 序列词元；超出部分被截断后在行级覆盖信息中记录。",
            "行级证据仅覆盖模型声明语言的文件；缺少模型支持语言改动的提交不评分。",
        ]
    limitations = [*specific, *common]
    for item in payload.get("limitations") or []:
        if isinstance(item, str) and item.strip() and item not in limitations:
            limitations.append(item)
    return limitations


def analyze_pr_trial(repo, base_sha, head_sha, ids, catalog, model_id, schema, *,
                     max_candidate_files=50, identity=None):
    """在本地 Git 提交范围上运行 JIT-Smart、JIT-Fine 或 DeepJIT 消息版。"""
    from ..multilang_languages import LANGUAGE_LABELS, header_language_hint, language_for_path
    from ..schemas import resolve
    from . import commit_analysis as base
    from . import commit_analysis_jitline as jitline_analysis
    from . import collect

    if schema not in TEXT_TRIAL_SCHEMAS:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {schema} 不能由本地试用提交链路生成", 5)
    try:
        bundle, payload, manifest_sha256, _explanation, manifest = catalog.load_pr_trial(model_id)
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_UNAVAILABLE"), f"模型不可用：{exc}", 2) from exc
    except ImportError as exc:
        raise base.CommitAnalysisError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"研究试用模型运行依赖缺失：{exc}", 5) from exc
    loaded_schema = payload.get("featureSchemaVersion") or manifest.get("inputSchema") or schema
    if loaded_schema not in TEXT_TRIAL_SCHEMAS:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {loaded_schema} 不能由本地试用提交链路生成", 5)
    schema = loaded_schema
    origin = trial_origin(schema)
    entries, unparsed = collect._entries(repo, head_sha)
    entry_by_id = {entry["id"]: entry for entry in entries}
    records = base._features_from_entries(entries, set(ids), schema=collect.REXP_DECAY_SCHEMA)
    for record in records:
        # 与在线 PR 试用链路一致：JIT-Fine 训练数据熵以 2 为底。
        record["metrics"]["entropy"] = record["metrics"]["entropy"] / math.log(2)
    if not records:
        raise base.CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    languages = _declared_languages(payload, schema, identity, manifest)
    if not languages:
        raise base.CommitAnalysisError("SCHEMA_UNSUPPORTED", "模型未声明可用语言", 5)
    range_paths = sorted({path for record in records for path in record["filePaths"]})
    header_hint, header_state = header_language_hint(range_paths, languages)
    feature_names = resolve(collect.REXP_DECAY_SCHEMA).in_model_names()
    prepared = []
    for record in records:
        entry = entry_by_id.get(record["id"])
        if entry is None or len(entry["parents"]) > 1:
            continue
        item = {
            "id": record["id"], "epoch": record["epoch"], "time": record["time"],
            "subject": record["subject"], "authorName": record["authorName"],
            "filePaths": record["filePaths"], "metrics": record["metrics"],
            "features": {name: float(record["metrics"][name]) for name in feature_names},
            "entry": entry, "lines": [], "skipped": [],
        }
        if origin != "deepjit":
            item["lines"], item["skipped"] = jitline_analysis._local_commit_changes(
                repo, entry, languages=languages, header_hint=header_hint,
                header_state=header_state,
            )
        prepared.append(item)
    if origin == "deepjit":
        ready = [item for item in prepared if any(
            language_for_path(file["path"], hint=header_hint) in languages
            for file in item["entry"]["files"])]
    else:
        ready = [item for item in prepared if item["lines"]]
    if not ready:
        supported = "、".join(LANGUAGE_LABELS.get(item, item) for item in languages)
        raise base.CommitAnalysisError(
            "NO_CHANGES",
            f"范围内没有可分析的改动（模型支持 {supported}），请选择兼容模型", 2)
    ready_ids = {item["id"] for item in ready}
    prepared_ids = {item["id"] for item in prepared}
    skipped_commits = []
    for item in prepared:
        if item["id"] in ready_ids:
            continue
        if origin == "deepjit":
            files = [{"path": file["path"], "reason": "unsupported-language"}
                     for file in item["entry"]["files"]
                     if language_for_path(file["path"], hint=header_hint) not in languages]
        else:
            files = item["skipped"]
        skipped_commits.append({
            "commitId": item["id"], "reason": "no-supported-changes", "files": list(files),
        })
    for commit_id in ids:
        if commit_id not in prepared_ids:
            skipped_commits.append({"commitId": commit_id, "reason": "no-file-changes"})
    for item in ready:
        item["message"] = collect._run(
            repo, ["show", "-s", "--format=%B", item["id"]]).stdout.rstrip("\n")
    try:
        runtime = _pr_text_runtime()
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_DEPENDENCY_UNAVAILABLE"), str(exc), 5) from exc
    try:
        threads = getattr(getattr(runtime, "torch", None), "set_num_threads", None)
        if callable(threads):
            threads(min(4, os.cpu_count() or 1))
    except Exception:
        pass
    inputs = [{
        "id": item["id"], "epoch": item["epoch"], "time": item["time"],
        "subject": item["subject"], "authorName": item["authorName"],
        "parents": list(item["entry"]["parents"]),
        "filePaths": item["filePaths"], "metrics": item["metrics"],
        "features": item["features"], "lines": item["lines"],
        "skipped": item["skipped"], "message": item["message"],
    } for item in ready]
    try:
        predictions = list(runtime.predict(bundle, inputs))
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "INFERENCE_ERROR"),
            f"研究试用模型推理失败：{exc}", 5) from exc
    except Exception as exc:
        raise base.CommitAnalysisError(
            "INFERENCE_ERROR",
            f"研究试用模型推理失败：{type(exc).__name__}: {exc}", 5) from exc
    if len(predictions) != len(ready):
        raise base.CommitAnalysisError("INFERENCE_ERROR", "研究试用模型返回的提交数不一致", 5)
    model_id_value, model_name, model_method, model_sha, run_id = _model_controls(
        payload, manifest, manifest_sha256, model_id)
    model_record = {
        "id": model_id_value,
        "name": model_name,
        "version": model_method,
        "artifactSha256": model_sha,
    }
    commits = []
    for item, prediction in zip(ready, predictions, strict=True):
        raw_risk = prediction.get("score") if isinstance(prediction, dict) else None
        if (not isinstance(raw_risk, (int, float)) or isinstance(raw_risk, bool)
                or not math.isfinite(float(raw_risk))):
            raise base.CommitAnalysisError("INFERENCE_ERROR", "研究试用模型未返回有效提交分", 5)
        explanation = _commit_explanation(origin, manifest)
        if origin == "deepjit":
            line_evidence = _unavailable_line_evidence(
                "DeepJIT 消息版只读取提交说明与固定代码占位输入，不提供行级证据。",
                supported_languages=languages)
        elif origin == "jitfine":
            line_evidence = _line_evidence_fine(
                item, prediction, model=model_record, languages=languages,
                header_hint=header_hint, artifact_sha=model_sha)
        else:
            line_evidence = _line_evidence_smart(
                item, prediction, model=model_record, languages=languages,
                header_hint=header_hint, artifact_sha=model_sha)
        metrics = item["metrics"]
        commits.append({
            "commitId": item["id"], "epoch": item["epoch"], "time": item["time"],
            "subject": item["subject"], "authorName": item["authorName"],
            "risk": float(raw_risk),
            "addedLines": metrics["la"], "deletedLines": metrics["ld"],
            "files": metrics["nf"], "filePaths": item["filePaths"],
            "explanation": explanation, "explanations": [explanation],
            "lineEvidence": line_evidence,
        })
    paths = sorted({path for record in records for path in record["filePaths"]})
    participants = base._candidate_coverage(repo, head_sha, paths, max_candidate_files)
    model_section = {
        "modelId": model_id_value,
        "name": model_name,
        "runId": run_id,
        "method": model_method,
        "featureSchema": schema,
        "parameters": manifest.get("explanation"),
        "modelSha256": model_sha,
        "languages": languages,
        "capability": CAPABILITIES.get(schema, "commit-score"),
    }
    return _build_report(
        repo=repo, base_sha=base_sha, head_sha=head_sha, ids=ids,
        model=model_section, method_directory=[], selected_methods=[],
        explanations_status="not-supported", commits=commits, paths=paths,
        participants=participants, unparsed=unparsed,
        limitations=_trial_limitations(origin, payload),
        coverage_extra={"skippedCommits": skipped_commits} if skipped_commits else None,
    )
