"""本地提交范围的 CodeBERT 语义融合提交模型推理。"""
from __future__ import annotations

import math

from ..errors import BaselineError
from .catalog import SEMANTIC_PR_SCHEMA
from .commit_analysis_trial import (
    _build_report,
    _declared_languages,
    _model_controls,
    _unavailable_line_evidence,
)


def _nonempty(value):
    return value if isinstance(value, str) and value.strip() else None


def _semantic_runtime():
    try:
        from ..research import semantic_package, semantic_training
    except ImportError as exc:
        raise BaselineError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"语义模型运行依赖缺失：{exc}") from exc
    return semantic_package, semantic_training


def _commit_explanation(manifest):
    explanation = manifest.get("explanation")
    kind = (_nonempty(explanation.get("kind"))
            if isinstance(explanation, dict) else None)
    return {
        "status": "not-supported",
        "method": kind or "semantic-commit-score",
        "unit": None,
        "items": [],
        "summary": "CodeBERT 语义融合模型只输出提交分，不提供本地表格特征级解释；"
                   "提交级预测分数仍然有效。",
        "contributionTotal": None,
        "baselineSource": None,
        "stability": None,
        "limitations": [
            "CodeBERT 语义融合模型读取提交标题、有界代码 diff 与 14 项历史特征，只输出提交分。",
            "语义向量由本机固定 CodeBERT 编码器生成，不提供词元级或行级证据。",
        ],
    }


def _limitations(payload):
    result = [
        "提交分由 CodeBERT 语义向量与 14 项历史专家特征融合给出，不是缺陷概率。",
        "语义输入由提交标题与按 diff-bound-v1 截断的有界 diff 组成；缺少代码文本的提交不评分。",
        "CodeBERT 语义融合模型只输出提交分，不提供行级证据或本地特征解释。",
        "候选位置来自静态规则，与模型分数分属不同依据，不换算成行级概率。",
        "历史特征依赖第一父链；合并提交不进入评分。",
        "报告默认不评论 PR、不阻断合并、不修改远端配置。",
    ]
    for item in payload.get("limitations") or []:
        if isinstance(item, str) and item.strip() and item not in result:
            result.append(item)
    return result


def analyze_semantic(repo, base_sha, head_sha, ids, catalog, model_id, schema, *,
                     max_candidate_files=50, identity=None):
    """在本地 Git 提交范围上运行用户自训的 CodeBERT 语义融合模型。"""
    from ..schemas import resolve
    from ..services import pr_git_input
    from . import commit_analysis as base
    from . import collect

    if schema != SEMANTIC_PR_SCHEMA:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {schema} 不能由本地语义提交链路生成", 5)
    try:
        pipeline, payload, manifest_sha256, _explanation, manifest = catalog.load_pr_trial(model_id)
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_UNAVAILABLE"), f"模型不可用：{exc}", 2) from exc
    except ImportError as exc:
        raise base.CommitAnalysisError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"语义模型运行依赖缺失：{exc}", 5) from exc
    loaded_schema = payload.get("featureSchemaVersion") or manifest.get("inputSchema") or schema
    if loaded_schema != SEMANTIC_PR_SCHEMA:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {loaded_schema} 不能由本地语义提交链路生成", 5)
    if not isinstance(manifest, dict):
        raise base.CommitAnalysisError("ARTIFACT_INVALID", "语义包清单无效", 2)
    expert_schema = manifest.get("expertSchema")
    if not isinstance(expert_schema, str) or not expert_schema:
        raise base.CommitAnalysisError("ARTIFACT_INVALID", "语义包清单缺少专家特征 schema", 2)
    try:
        names = tuple(resolve(expert_schema).in_model_names())
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "SCHEMA_UNSUPPORTED"),
            f"语义包专家特征 schema 不受支持：{exc}", 5) from exc
    entries, unparsed = collect._entries(repo, head_sha)
    entry_by_id = {entry["id"]: entry for entry in entries}
    records = base._features_from_entries(entries, set(ids), schema=collect.SCHEMA_NAME)
    if not records:
        raise base.CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    prepared = []
    for record in records:
        entry = entry_by_id.get(record["id"])
        subject = record.get("subject") or ""
        if entry is None:
            prepared.append({
                "record": record, "subject": subject, "diff": "",
                "truncated": False, "skippedFiles": [],
                "textAvailable": False, "reason": "提交不在本地历史中",
            })
            continue
        if len(entry["parents"]) > 1:
            prepared.append({
                "record": record, "subject": subject, "diff": "",
                "truncated": False, "skippedFiles": [],
                "textAvailable": False, "reason": "合并提交未进入语义评分范围",
            })
            continue
        try:
            diff, truncated, skipped_files = pr_git_input._bounded_commit_text(repo, entry)
        except BaselineError as exc:
            raise base.CommitAnalysisError(
                getattr(exc, "code", "REPOSITORY_UNAVAILABLE"),
                f"读取提交 diff 失败：{exc}", 4) from exc
        prepared.append({
            "record": record, "subject": subject, "diff": diff,
            "truncated": bool(truncated), "skippedFiles": list(skipped_files),
            "textAvailable": bool(diff.strip()),
            "reason": None if diff.strip() else "缺少代码文本",
        })
    available = [item for item in prepared if item["textAvailable"]]
    record_ids = {record["id"] for record in records}
    skipped_commits = []
    for item in prepared:
        if item["textAvailable"]:
            continue
        entry = {
            "commitId": item["record"]["id"],
            "reason": item.get("reason") or "缺少代码文本",
        }
        if item.get("skippedFiles"):
            entry["skippedFiles"] = item["skippedFiles"]
        if item.get("truncated"):
            entry["truncated"] = True
        skipped_commits.append(entry)
    for commit_id in ids:
        if commit_id not in record_ids:
            skipped_commits.append({"commitId": commit_id, "reason": "没有文件改动"})
    if not available:
        raise base.CommitAnalysisError(
            "NO_CHANGES",
            "范围内没有可评分的提交（语义模型需要提交标题与代码 diff；"
            "缺少代码文本的提交不评分）", 2)
    try:
        semantic_package, semantic_training = _semantic_runtime()
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_DEPENDENCY_UNAVAILABLE"), str(exc), 5) from exc
    try:
        encoder = semantic_package.verify_local_encoder(
            manifest, semantic_training.encoder_directory())
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_UNAVAILABLE"),
            f"语义模型的本地 CodeBERT 编码器不可用：{exc}", 2) from exc
    except (ImportError, OSError) as exc:
        raise base.CommitAnalysisError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"语义模型的本地 CodeBERT 编码器不可用：{exc}", 2) from exc
    texts = [semantic_package.build_text(item["subject"], item["diff"]) for item in available]
    try:
        vectors = semantic_package.embed_texts(texts, encoder)
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "INFERENCE_ERROR"),
            f"语义模型编码失败：{exc}", 5) from exc
    except Exception as exc:
        raise base.CommitAnalysisError(
            "INFERENCE_ERROR",
            f"语义模型编码失败：{type(exc).__name__}: {exc}", 5) from exc
    if len(vectors) != len(available):
        raise base.CommitAnalysisError(
            "INFERENCE_ERROR", "语义模型返回的向量数量与提交数不一致", 5)
    rows = []
    for item, vector in zip(available, vectors, strict=True):
        metrics = item["record"]["metrics"]
        try:
            features = [float(metrics[name]) for name in names]
        except (KeyError, TypeError, ValueError) as exc:
            raise base.CommitAnalysisError(
                "SCHEMA_UNSUPPORTED",
                f"提交特征缺少语义模型所需的专家字段：{exc}", 5) from exc
        if not all(math.isfinite(value) for value in features):
            raise base.CommitAnalysisError("INPUT_INVALID", "提交专家特征包含非有限数值", 4)
        if (not isinstance(vector, (list, tuple)) or not all(
            isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)) for value in vector
        )):
            raise base.CommitAnalysisError("INFERENCE_ERROR", "语义模型返回了无效语义向量", 5)
        rows.append({
            "features": features,
            "semantic": [float(value) for value in vector],
        })
    try:
        scores = semantic_package.predict_many(pipeline, rows, names)
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "INFERENCE_ERROR"),
            f"语义模型推理失败：{exc}", 5) from exc
    except Exception as exc:
        raise base.CommitAnalysisError(
            "INFERENCE_ERROR",
            f"语义模型推理失败：{type(exc).__name__}: {exc}", 5) from exc
    if len(scores) != len(available):
        raise base.CommitAnalysisError(
            "INFERENCE_ERROR", "语义模型返回的提交分数数量不一致", 5)
    model_id_value, model_name, model_method, model_sha, run_id = _model_controls(
        payload, manifest, manifest_sha256, model_id)
    languages = _declared_languages(payload, SEMANTIC_PR_SCHEMA, identity, manifest)
    commits = []
    for item, raw_risk in zip(available, scores, strict=True):
        if (not isinstance(raw_risk, (int, float)) or isinstance(raw_risk, bool)
                or not math.isfinite(float(raw_risk))):
            raise base.CommitAnalysisError("INFERENCE_ERROR", "语义模型未返回有效提交分", 5)
        explanation = _commit_explanation(manifest)
        metrics = item["record"]["metrics"]
        commits.append({
            "commitId": item["record"]["id"],
            "epoch": item["record"]["epoch"],
            "time": item["record"]["time"],
            "subject": item["record"]["subject"],
            "authorName": item["record"]["authorName"],
            "risk": float(raw_risk),
            "addedLines": metrics["la"],
            "deletedLines": metrics["ld"],
            "files": metrics["nf"],
            "filePaths": item["record"]["filePaths"],
            "explanation": explanation,
            "explanations": [explanation],
            "lineEvidence": _unavailable_line_evidence(
                "CodeBERT 语义融合模型只输出提交分，不提供行级证据。",
                supported_languages=languages),
        })
    paths = sorted({path for record in records for path in record["filePaths"]})
    participants = base._candidate_coverage(repo, head_sha, paths, max_candidate_files)
    coverage_extra = {
        "skippedCommits": skipped_commits,
        "textTruncatedCommits": [
            item["record"]["id"] for item in prepared if item.get("truncated")
        ],
        "skippedTextFiles": [
            {"commitId": item["record"]["id"], "path": path}
            for item in prepared for path in item.get("skippedFiles") or []
        ],
    }
    model_section = {
        "modelId": model_id_value,
        "name": model_name,
        "runId": run_id,
        "method": model_method,
        "featureSchema": SEMANTIC_PR_SCHEMA,
        "parameters": {
            "classifier": manifest.get("classifier"),
            "encoder": manifest.get("encoder"),
            "truncation": manifest.get("truncation"),
            "expertSchema": expert_schema,
        },
        "modelSha256": model_sha,
        "languages": languages,
        "capability": "commit-score",
    }
    return _build_report(
        repo=repo, base_sha=base_sha, head_sha=head_sha, ids=ids,
        model=model_section, method_directory=[], selected_methods=[],
        explanations_status="not-supported", commits=commits, paths=paths,
        participants=participants, unparsed=unparsed,
        limitations=_limitations(payload), coverage_extra=coverage_extra,
    )
