"""本地提交范围的 CodeBERT 语义融合提交模型推理。"""
# ============================================================================
# 文件职责（给初学者）
# ----------------------------------------------------------------------------
# 当用户选择一个 CodeBERT 语义融合模型（featureSchemaVersion =
# "codebert-semantic-pr-v1"，通常是用户在“我的训练”里自训的语义+专家模型）时，
# commit_analysis.analyze() 把提交范围分析交给本文件的 analyze_semantic()。
#
# 该模型把两类输入拼在一起再分类：
#   1. 14 项专家特征（expertSchema，登记为 kamei14-git-v2，即本地 Git 采集特征）；
#   2. 768 维语义向量：由本机固定 CodeBERT 编码器对“提交标题 + 有界 diff”编码得到。
# 因此本模块的职责是：
#   - 读取固定提交历史并计算 v2 专家特征；
#   - 用 pr_git_input._bounded_commit_text() 按 diff-bound-v1 规则为每个提交
#     取有界 diff 文本（不读取完整文件）；
#   - 组装标题+diff 文本，校验本机 CodeBERT 编码器身份，批量生成语义向量；
#   - 把专家特征与语义向量交给 semantic_package.predict_many() 得到提交分；
#   - 对“缺少代码文本”的提交明确记为未评分（不补零、不跳过、不伪造分数）；
#   - 组装 jit-commit-analysis-v2 报告（复用 trial 模块的 _build_report 等工具）。
#
# 关键边界：
#   * 模型只输出提交分，没有行级证据，也没有本地表格特征解释；
#   * 提交分不是缺陷概率；
#   * 缺少代码文本的提交不评分；标题为空但 diff 非空仍可评分，因为文本由两者拼接；
#   * 编码器只读本机已校验的固定权重，不联网下载、不替换；
#   * 范围历史只沿第一父链推进，合并提交不评分。
# ============================================================================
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


# 非空字符串返回自身，否则 None（从 manifest/payload 读可选字段用）。
def _nonempty(value):
    return value if isinstance(value, str) and value.strip() else None


# 延迟导入语义包运行时模块；把 ImportError 转成带错误码的 BaselineError，
# 便于调用方统一映射为 MODEL_DEPENDENCY_UNAVAILABLE。
# 返回 (semantic_package, semantic_training) 两个模块对象。
def _semantic_runtime():
    try:
        from ..research import semantic_package, semantic_training
    except ImportError as exc:
        raise BaselineError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"语义模型运行依赖缺失：{exc}") from exc
    return semantic_package, semantic_training


# 构造语义模型的提交级“解释”占位结果。
# 参数 manifest：模型包清单，读取 explanation.kind 作为方法名（缺省 semantic-commit-score）。
# 语义模型不提供本地表格特征解释，也不提供词元/行级证据，因此：
#   status=not-supported、items=[]、unit=None；summary/limitations 说明模型只输出提交分。
# 例：manifest.explanation.kind == "expert-occlusion-semantic-block" 时 method 取该值。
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


# 生成语义模型的限制说明：固定边界 + 登记 payload 携带的额外限制（去重）。
# 语义输入使用 diff-bound-v1 截断规则；缺少代码文本的提交不评分；
# 没有行级证据与本地特征解释；历史特征只沿第一父链；候选位置来自静态规则。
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


# 语义融合模型本地提交范围分析入口，返回 jit-commit-analysis-v2 报告。
# 参数：
#   repo/base_sha/head_sha/ids：已校验的仓库与提交范围；
#   catalog/model_id：目录库客户端与模型 ID；schema：登记的 featureSchemaVersion；
#   max_candidate_files：静态规则最多扫描文件数；identity：目录库身份（可为 None）。
# 返回值：报告字典（由 _build_report 统一拼装），关键字段：
#   model.capability 固定 commit-score；explanationsStatus=not-supported；
#   coverage.skippedCommits 列出缺少代码文本等未评分提交；
#   coverage.textTruncatedCommits / skippedTextFiles 记录截断与跳过文件；
#   每个 commit.lineEvidence 都是 not-available（语义模型不提供行级证据）。
# 处理流程：
#   1. 加载语义模型包并校验 schema/manifest/expertSchema；
#   2. 读取仓库历史、计算 kamei14-git-v2 专家特征；
#   3. 为每个提交读取有界 diff；无可用 diff 的提交进入 skippedCommits，不评分；
#   4. 校验本机 CodeBERT 编码器并批量编码“标题+diff”得到语义向量；
#   5. 把专家特征+语义向量交给分类器预测提交分，逐项校验数值合法性；
#   6. 静态规则扫描 + 组装 coverage/model/commits，调用 _build_report。
# 错误语义：模型/材料/依赖/schema 不满足时抛 CommitAnalysisError 并携带明确退出码；
#   不会回退到纯专家模型，也不会为缺文本提交补零分。
def analyze_semantic(repo, base_sha, head_sha, ids, catalog, model_id, schema, *,
                     max_candidate_files=50, identity=None):
    """在本地 Git 提交范围上运行用户自训的 CodeBERT 语义融合模型。"""
    from ..schemas import resolve
    from ..services import pr_git_input
    from . import commit_analysis as base
    from . import collect

    # 本模块只处理 codebert-semantic-pr-v1；其他 schema 明确拒绝。
    if schema != SEMANTIC_PR_SCHEMA:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {schema} 不能由本地语义提交链路生成", 5)
    # 加载语义包；load_pr_trial 会校验清单/权重/编码器材料等并返回：
    #   pipeline（训练好的分类器）、payload（登记身份）、manifest_sha256、explanation、manifest。
    # BaselineError 统一变为 MODEL_UNAVAILABLE（退出码 2）；
    # ImportError（缺 torch 等运行依赖）变为 MODEL_DEPENDENCY_UNAVAILABLE（退出码 5）。
    try:
        pipeline, payload, manifest_sha256, _explanation, manifest = catalog.load_pr_trial(model_id)
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_UNAVAILABLE"), f"模型不可用：{exc}", 2) from exc
    except ImportError as exc:
        raise base.CommitAnalysisError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"语义模型运行依赖缺失：{exc}", 5) from exc
    # 再次核对登记 payload 与 manifest 声明的 schema 都必须是语义融合 schema。
    loaded_schema = payload.get("featureSchemaVersion") or manifest.get("inputSchema") or schema
    if loaded_schema != SEMANTIC_PR_SCHEMA:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {loaded_schema} 不能由本地语义提交链路生成", 5)
    if not isinstance(manifest, dict):
        raise base.CommitAnalysisError("ARTIFACT_INVALID", "语义包清单无效", 2)
    # expertSchema 告诉我们需要哪些专家特征列；缺失或无法解析都拒绝。
    expert_schema = manifest.get("expertSchema")
    if not isinstance(expert_schema, str) or not expert_schema:
        raise base.CommitAnalysisError("ARTIFACT_INVALID", "语义包清单缺少专家特征 schema", 2)
    try:
        names = tuple(resolve(expert_schema).in_model_names())
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "SCHEMA_UNSUPPORTED"),
            f"语义包专家特征 schema 不受支持：{exc}", 5) from exc
    # 读取仓库历史并计算 v2 专家特征（语义融合模型的专家分支固定使用 kamei14-git-v2）。
    entries, unparsed = collect._entries(repo, head_sha)
    base._require_complete_history(repo, entries)
    entry_by_id = {entry["id"]: entry for entry in entries}
    records = base._features_from_entries(entries, set(ids), schema=collect.SCHEMA_NAME)
    if not records:
        raise base.CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    # 对每个记录准备语义文本输入：
    # prepared 项字段：record（原始特征记录）、subject、diff、truncated、skippedFiles、
    #                 textAvailable（diff.strip() 是否非空）、reason（未评分原因）。
    # 注意：条目不在本地历史或为合并提交时，不读 diff，textAvailable=False。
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
        # 按训练侧 diff-bound-v1 规则生成有界 diff（每文件 80 行/每提交 8KB/跳过二进制）；
        # 返回 (diff 文本, 是否发生截断, 被跳过文件路径列表)。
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
    # 只有 textAvailable=True 的提交进入语义评分；其余进入 skippedCommits。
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
    # 范围内有文件改动记录之外的提交（例如没有文件改动）也算未评分，明确给出原因。
    for commit_id in ids:
        if commit_id not in record_ids:
            skipped_commits.append({"commitId": commit_id, "reason": "没有文件改动"})
    # 小例子：范围里唯一提交只改了二进制图片 -> _bounded_commit_text 读不到非空文本，
    # textAvailable=False、reason="缺少代码文本"；available 为空时直接报 NO_CHANGES，
    # 不会把它记为 0 分，也不会回退到只用 14 项专家特征的纯表格模型。
    if not available:
        raise base.CommitAnalysisError(
            "NO_CHANGES",
            "范围内没有可评分的提交（语义模型需要提交标题与代码 diff；"
            "缺少代码文本的提交不评分）", 2)
    # 延迟导入语义运行时（research.semantic_package / semantic_training）。
    # 导入失败映射为 MODEL_DEPENDENCY_UNAVAILABLE（退出码 5）。
    try:
        semantic_package, semantic_training = _semantic_runtime()
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_DEPENDENCY_UNAVAILABLE"), str(exc), 5) from exc
    # 校验本机固定 CodeBERT 编码器：模型清单声明的编码器身份、维度与本地材料必须匹配；
    # 不允许静默下载或换用其他编码器。
    #   BaselineError（如材料缺失/身份不一致）-> 保留原错误码，退出码 2；
    #   ImportError/OSError（依赖或文件系统问题）-> MODEL_DEPENDENCY_UNAVAILABLE，退出码 2。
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
    # 组装每条可用提交的语义输入文本："提交标题\n有界 diff"。
    # build_text 与训练侧格式一致（参考 research/semantic_package.build_text）。
    texts = [semantic_package.build_text(item["subject"], item["diff"]) for item in available]
    # 批量编码为语义向量；编码失败/数量不符都拒绝继续。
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
    # 把每条可用提交的专家特征与语义向量拼成一行输入：
    #   features = 按 expertSchema 入模字段顺序取出的数值（kamei14-git-v2 默认 14 项）；
    #   semantic = 768 维（或清单声明的维度）浮点语义向量。
    # 任一字段缺失 -> SCHEMA_UNSUPPORTED；非有限数值 -> INPUT_INVALID；
    # 语义向量不是 list/tuple 或含非法值/bool -> INFERENCE_ERROR。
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
    # 融合分类器批量推理；任何异常统一转为 INFERENCE_ERROR，并校验返回分数数量。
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
    # 模型身份：复用 trial 模块的 _model_controls；语言声明复用 _declared_languages。
    model_id_value, model_name, model_method, model_sha, run_id = _model_controls(
        payload, manifest, manifest_sha256, model_id)
    languages = _declared_languages(payload, SEMANTIC_PR_SCHEMA, identity, manifest)
    commits = []
    # 逐提交校验分数（有限数值、非 bool）并组装报告条目。
    # 语义模型没有行级证据：lineEvidence 固定 not-available，并附 supportedLanguages。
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
    # 静态规则扫描仍覆盖所有被分析提交触及的文件；规则候选独立于语义模型。
    paths = sorted({path for record in records for path in record["filePaths"]})
    participants = base._candidate_coverage(repo, head_sha, paths, max_candidate_files)
    # 语义链路比 trial 多输出三类文本覆盖明细：
    #   skippedCommits：缺代码文本/无文件改动等未评分提交；
    #   textTruncatedCommits：diff 被 diff-bound-v1 截断过的提交；
    #   skippedTextFiles：有界 diff 过程中被跳过（如二进制/超额）的文件。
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
    # 模型区记录可复现所需的关键参数（分类器/编码器/截断规则/专家 schema）。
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
    # 交给共享 _build_report 生成 analysisId/contentSha256/coverage/排序。
    return _build_report(
        repo=repo, base_sha=base_sha, head_sha=head_sha, ids=ids,
        model=model_section, method_directory=[], selected_methods=[],
        explanations_status="not-supported", commits=commits, paths=paths,
        participants=participants, unparsed=unparsed,
        limitations=_limitations(payload), coverage_extra=coverage_extra,
    )
