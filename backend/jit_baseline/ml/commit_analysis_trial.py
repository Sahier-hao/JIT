"""本地提交范围的 JIT-Smart、JIT-Fine 与 DeepJIT 试用模型推理。"""
# ============================================================================
# 文件职责（给初学者）
# ----------------------------------------------------------------------------
# 本模块负责“PR 研究试用模型”在本机提交范围上的推理，涵盖三类来源方法：
#   - JIT-Smart  ：提交说明 + 代码词元 + 14 项历史特征 -> 提交分 + HAN 行分类分；
#   - JIT-Fine   ：提交说明 + 代码词元 + 14 项历史特征 -> 提交分 + CLS 注意力行权重；
#   - DeepJIT    ：只看提交说明与固定代码占位输入 -> 提交分（无行级证据）。
# 它同时提供 CodeBERT 语义模型共用的报告拼装函数（_build_report）、模型身份字段
# 提取（_model_controls）与语言声明读取（_declared_languages），由
# commit_analysis_semantic.py 复用。
#
# 调用链：
#   commit_analysis.analyze()
#     -> 识别出 featureSchemaVersion 属于 PR_TRIAL_SCHEMAS 且非 JITLine/语义
#     -> 本文件 analyze_pr_trial()
#        -> catalog.load_pr_trial() 加载 checkpoint/配置与清单
#        -> collect._entries() 读取历史 -> _features_from_entries() 计算 v3 特征
#           （并像在线链路一样把 entropy 除以 ln(2) 改成 log2 口径）
#        -> 按模型声明的 languages 过滤文件，读取每个提交的增删行
#        -> pr_text_package.predict() 推理（torch）
#        -> 按来源方法生成 explanation 与 lineEvidence
#        -> 静态规则扫描 + _build_report() 输出 jit-commit-analysis-v2 报告
#
# 容易误解的点：
#   * 三个来源的提交分都不是缺陷概率；行级证据（若有）只是研究排序分；
#   * DeepJIT 消息版不读取真实 diff，也没有行级证据；
#   * JIT-Smart/JIT-Fine 的行级证据只覆盖目标侧(head)的新增/修改行，且不读完整文件；
#   * 特征历史只沿第一父链推进，合并提交不评分；
#   * 输入缺文本/语言不支持/文件被跳过的提交不会静默打分，而是进入 skippedCommits；
#   * 本模块只输出报告，不写仓库、不评论 PR、不改默认模型。
# ============================================================================
from __future__ import annotations

import importlib.util
import math
import os

from ..errors import BaselineError
from .catalog import DEEPJIT_TRIAL_SCHEMAS, SEMANTIC_PR_SCHEMA

# 按模型来源把 schema 分组：同一个来源有 Java 版与多语言/跨语言版。
# 这些 schema 字符串必须与 ml/catalog.py 中 PR_TRIAL_SCHEMAS 的定义一致。
JITSMART_SCHEMAS = ("jitsmart-git-java-v1", "jitsmart-git-multilanguage-v1")
JITFINE_SCHEMAS = ("jitfine-git-java-v1", "jitfine-git-multilanguage-v1")
# 本模块可处理的全部非 JITLine 试用 schema（DeepJIT 两个消息版 + Smart + Fine）。
TEXT_TRIAL_SCHEMAS = (*JITSMART_SCHEMAS, *JITFINE_SCHEMAS, *DEEPJIT_TRIAL_SCHEMAS)
# 能力映射：决定报告 model.capability 与前端展示用什么能力标签。
#   JIT-Smart -> 提交分 + 行级排序（HAN 行分类分）
#   JIT-Fine  -> 提交分 + 注意力行排序（CLS 注意力）
#   DeepJIT   -> 仅提交分
#   CodeBERT 语义 -> 仅提交分（共享给 semantic 模块使用）
CAPABILITIES = {
    **{schema: "commit-score+line-ranking" for schema in JITSMART_SCHEMAS},
    **{schema: "commit-score+attention" for schema in JITFINE_SCHEMAS},
    **{schema: "commit-score" for schema in DEEPJIT_TRIAL_SCHEMAS},
    SEMANTIC_PR_SCHEMA: "commit-score",
}
# 环境前置依赖列表：通过 importlib.util.find_spec 判断是否存在，不真正导入。
# 注意这是一个“宁严勿松”的粗粒度检查：DeepJIT 实际只需要 torch/numpy，
# 但这里连同 JIT-Fine/JIT-Smart 一起要求 transformers/tokenizers。
TEXT_RUNTIME_DEPENDENCIES = ("numpy", "torch", "sklearn", "transformers", "tokenizers")
# 语义融合模型（CodeBERT）依赖：编码器推理还需要 scipy/joblib 序列化/矩阵工具。
SEMANTIC_RUNTIME_DEPENDENCIES = ("numpy", "torch", "transformers", "scipy", "sklearn", "joblib")


# 把试用 schema 映射到“来源方法”，用于选择推理输出结构和文案。
# 返回 "jitsmart" / "jitfine" / "deepjit"；不是这三类的 schema 返回 None。
# 小例子：trial_origin("jitfine-git-multilanguage-v1") == "jitfine"。
def trial_origin(schema):
    """把试用 schema 映射到来源方法；未知 schema 返回 None。"""
    if schema in JITSMART_SCHEMAS:
        return "jitsmart"
    if schema in JITFINE_SCHEMAS:
        return "jitfine"
    if schema in DEEPJIT_TRIAL_SCHEMAS:
        return "deepjit"
    return None


# 检查本机是否能运行 CodeBERT 语义融合模型。
# 返回 None 表示“看起来可以尝试”（依赖齐全且本机 CodeBERT 材料目录文件齐全）；
# 返回字符串表示第一个不满足的原因（缺 Python 依赖 / 材料目录缺失 / 权重文件缺失）。
# 只做前置检查，真正推理前 analyze_semantic 还会 verify_local_encoder 校验身份。
def semantic_runtime_reason():
    """本机运行语义融合模型的前置条件；返回 None 表示可尝试运行。"""
    missing = [name for name in SEMANTIC_RUNTIME_DEPENDENCIES
               if importlib.util.find_spec(name) is None]
    if missing:
        return "缺少运行依赖：" + "、".join(missing)
    try:
        from ..author_repro.catalog import material_entry
        from ..author_repro.data import material_path

        # codebert-base 是固定材料条目；检查其声明的每个文件在本地目录存在。
        entry = material_entry("codebert-base")
        directory = material_path("codebert-base")
    except BaselineError as exc:
        return str(exc)
    missing_files = [name for name in entry.get("files") or []
                     if not (directory / name).is_file()]
    if missing_files:
        return "本机缺少 CodeBERT 权重：" + "、".join(missing_files)
    return None


# 给 compatible_models() 用的本地可用性检查，返回 None 表示可列出/可尝试运行。
# - CodeBERT 语义 schema：调用 semantic_runtime_reason() 检查编码器材料与依赖；
# - 其他非 JITLine 试用 schema：检查 TEXT_RUNTIME_DEPENDENCIES 是否可找到；
# - 未知 schema：明确返回不支持。
# 注意：JITLine 不走本函数；JITLine 的运行依赖（joblib/scipy/lime/sklearn 等）
# 目前也没有被本函数检查。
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


# 非空字符串返回自身，否则返回 None（用于可选身份字段）。
def _nonempty(value):
    return value if isinstance(value, str) and value.strip() else None


# 读取模型声明支持的语言，优先级：identity -> 登记 payload -> 模型清单 manifest。
# 只接受“非空列表且每项为非空字符串”；都没有时按 schema 后缀兜底：
#   以 "-java-v1" 结尾 -> ["java"]；否则 []（调用方会报模型未声明可用语言）。
# 例：jitsmart-git-multilanguage-v1 的 payload 若漏了 languages，但 manifest 有声明，
#   这里仍能读到；这与 jitline 模块仅查 identity/payload 的实现不同。
def _declared_languages(payload, schema, identity, manifest=None):
    for source in (identity or {}, payload, manifest or {}):
        declared = source.get("languages")
        if isinstance(declared, list) and declared and all(
            isinstance(item, str) and item for item in declared
        ):
            return list(declared)
    return ["java"] if schema.endswith("-java-v1") else []


# 从登记 payload、模型清单与 manifest 摘要中提取对外展示的模型身份字段。
# 返回五个值：(model_id, name, method, model_sha, run_id)。
#   model_id：payload.modelId 或传入的 model_id；
#   name：payload.name（可空）；
#   method：payload.method -> manifest.format -> model_id 兜底；
#   model_sha：复用 jitline._artifact_sha 的哈希优先级；
#   run_id：payload.artifactRunId -> payload.runId -> manifest_sha256 -> model_id；
# 这样即使旧包缺少部分字段，报告也总能给出可追溯的身份，且不会编造新模型。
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


# 组装最终 `jit-commit-analysis-v2` 报告（trial 与 semantic 分支共用）。
# 参数说明（都是关键字参数）：
#   repo/base_sha/head_sha/ids：范围信息；model：model 区字典；
#   method_directory/selected_methods/explanations_status：解释方法元数据；
#   commits：逐提交结果；paths：所有被分析提交触及的文件路径；
#   participants：_candidate_coverage() 的返回值；
#   unparsed：git 历史解析失败行数；limitations：限制说明列表；
#   coverage_extra：额外并入 coverage 的字段（如 skippedCommits / 文本截断信息）。
# 处理步骤：
#   1. 给规则候选统一打上 evidenceKind=rule / lineEvidenceStatus=rule-only /
#      researchScore=None，防止被误读为模型行级证据；
#   2. 用 baseSha/headSha/modelRunId/commits 生成短指纹 analysisId；
#   3. 组装 coverage（提交覆盖、文件覆盖、规则集版本）；
#   4. 组合报告主体，提交按 (-risk, commitId) 排序；
#   5. 对除 generatedAt/contentSha256 外的全部字段计算 contentSha256。
# 返回：报告字典。
def _build_report(*, repo, base_sha, head_sha, ids, model, method_directory,
                  selected_methods, explanations_status, commits, paths,
                  participants, unparsed, limitations, coverage_extra=None):
    from ..catalog_storage import utc_now
    from . import commit_analysis as base

    # 静态规则候选不是模型输出：统一标记来源，researchScore 留空。
    for candidate in participants["candidates"]:
        candidate["evidenceKind"] = "rule"
        candidate["lineEvidenceStatus"] = "rule-only"
        candidate["researchScore"] = None
    # analysisId 指纹只依赖范围、模型运行和提交列表；与解释方法/候选内容无关。
    fingerprint = base._digest({
        "baseSha": base_sha, "headSha": head_sha, "modelRunId": model["runId"],
        "commits": [item["commitId"] for item in commits],
    })
    # coverage 基础统计；commitsWithoutChanges = 总提交数 - 实际评分提交数。
    # 注意被跳过的提交（不支持语言/无改动等）也计入 commitsWithoutChanges，
    # 具体原因由调用方通过 coverage_extra.skippedCommits 补充（如果有）。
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
    # 报告主体字段顺序与通用/JITLine 分支保持一致（JSON 内容以字典最终形态为准）。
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
        # 提交按风险降序、同分按 commitId 升序展示；输入 commits 顺序是特征/评分顺序。
        "commits": sorted(commits, key=lambda item: (-item["risk"], item["commitId"])),
        "candidates": participants["candidates"],
        "limitations": limitations,
    }
    # 内容哈希排除生成时间和自身，覆盖其余全部字段。
    body["contentSha256"] = base._digest({
        key: value for key, value in body.items()
        if key not in ("generatedAt", "contentSha256")
    })
    return body


# 构造“没有行级证据”的统一结构（DeepJIT 消息版和 CodeBERT 语义模型使用）。
# 参数 reason：给读者看的具体原因；supported_languages：模型声明支持的语言列表。
# 返回 status=not-available 且 lines/contributions 为空，并带固定口径标签。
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


# 延迟导入 pr_text_package（torch 文本推理运行时）；导入缺失说明本机依赖不全，
# 包装成带 MODEL_DEPENDENCY_UNAVAILABLE 错误码的 BaselineError。
def _pr_text_runtime():
    try:
        from ..author_repro import pr_text_package
    except ImportError as exc:
        raise BaselineError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"研究试用模型运行依赖缺失：{exc}") from exc
    return pr_text_package


# 构造提交级解释占位结果（试用包都不支持表格特征级解释）。
# 参数 origin：trial_origin() 的返回（deepjit / jitfine / jitsmart）；
#      manifest：模型包清单，可能带 explanation.kind 作为方法名称。
# 返回结构相同，但不同的 summary/unit/limitations 说明各方法的能力边界：
#   - deepjit：只读提交说明与固定代码占位输入，无行级证据；
#   - jitfine：提供 CLS 注意力行级权重，提交分不是缺陷概率；
#   - jitsmart：提供 HAN 行分类行级分，提交分不是缺陷概率。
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


# 把运行时输出的词元列表转换为报告统一贡献项；与 jitline 版本不同，这里做了
# 严格的逐项校验：token 必须是 dict，token/weight 必须合法且 weight 有限，
# 不合法项直接跳过，避免坏数据进入报告。
# 每项：feature=词元，value=1.0，baseline=0.0，delta=权重，
#   direction=weight>0 为 increases，否则 decreases（包含 0）。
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


# 从预测结果的 lines 中挑出目标侧(head)且行号合法的行。
# 返回 [(line_dict, line_number), ...]；line_number 优先 headLine，缺省回退 line。
# 只接受真正的 int（type(...) is int）且 >=1，排除 bool、float、字符串等非法值。
# 这些行在后续按文件/行号生成 lineEvidence；base 侧删除行不在此列。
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


# 构造 JIT-Smart 的行级证据：行分来自 HAN 行分类分支的 softmax 输出。
# 参数：
#   commit/prediction：提交对象与该提交的预测结果；
#   model/languages/header_hint/artifact_sha：身份与语言覆盖信息。
# 处理逻辑：
#   - 只处理目标侧(head)合法行；
#   - 每行要求 path 非空字符串且 score 为有限数值，否则计入 unlisted（原因
#     invalid-line-score），不列入 lines、不参与排序；
#   - tokens 通过 _token_contributions() 校验后转成贡献项；
#   - 行按 (-score, path, line) 排序，researchScore 为最高分行分；
#   - coverage 记录 headLines/listedLines/unlistedLines、模型输入覆盖(modelCoverage)
#     以及 headLanguages，帮助区分“模型未覆盖”与“该文件没有被评分”。
# 返回 lineEvidence；没有有效行时 status=not-available 并给出具体 reason。
def _line_evidence_smart(commit, prediction, *, model, languages, header_hint, artifact_sha):
    from ..multilang_languages import language_for_path
    from . import commit_analysis_jitline as jitline_analysis

    head_lines = _head_lines(prediction)
    rows, unlisted = [], 0
    for line, number in head_lines:
        path = line.get("path")
        score = line.get("score")
        # 行分缺失/非法或路径非法的行不进入排序，只计数。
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
    # 模型运行时可能返回自己的 coverage（如截断计数）；原样保存到 modelCoverage，
    # 如果存在行/词元/提交截断计数，会在 caveats 里补充说明。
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


# 构造 JIT-Fine 的行级证据：行分是最后一层 CLS 注意力在新增行词元上的权重和。
# 与 JIT-Smart 的关键差异：
#   - 注意力可能没有映射到某行的词元（score=None）；此时保留 runtime 给出的原因，
#     例如 truncated / ambiguous-token-boundary / no-mapped-tokens，按原因计数到
#     coverage.unlistedReasons；
#   - score 非 None 但类型/路径非法时记为 invalid-line-score；
#   - coverage 同时给出 unlistedReason（把原因拼成 "原因:数量" 字符串，便于展示）
#     和 unlistedReasons 字典（便于程序判断）。
# 返回结构与 _line_evidence_smart 一致，attribution.kind 为 cls-attention。
def _line_evidence_fine(commit, prediction, *, model, languages, header_hint, artifact_sha):
    from ..multilang_languages import language_for_path
    from . import commit_analysis_jitline as jitline_analysis

    head_lines = _head_lines(prediction)
    rows, reasons = [], {}
    for line, number in head_lines:
        path = line.get("path")
        score = line.get("score")
        # score 为空表示该行没有可归因的注意力映射；按 runtime 原因分类统计。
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


# 生成报告的 limitations 限制说明（按来源方法给具体边界 + 公共限制 + payload 声明）。
# 参数 origin：trial_origin() 返回值；payload：登记 payload（可能带 limitations 列表）。
# 公共限制：分数不是缺陷概率/行级定位、规则候选独立、第一父链历史、只写报告。
# 来源限制：
#   - deepjit：只读提交说明与固定代码占位输入，不读真实 diff，无行级证据；
#   - jitfine：CLS 注意力行分、截断/词元边界、语言覆盖限制；
#   - 其他（jitsmart）：HAN 行分类分、输入上限（256 行/64 词元/512 序列词元）、语言覆盖。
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


# JIT-Smart / JIT-Fine / DeepJIT 本地提交范围分析入口，返回 jit-commit-analysis-v2 报告。
# 参数：
#   repo/base_sha/head_sha/ids：已校验的仓库与提交范围；
#   catalog/model_id：目录库客户端与模型 ID；schema：登记的 featureSchemaVersion；
#   max_candidate_files：静态规则最多扫描文件数；identity：目录库身份（可为 None）。
# 返回值：报告字典（由 _build_report 组装），关键字段：
#   model.capability 按来源映射；每个提交有 explanation（not-supported 占位）与
#   lineEvidence（DeepJIT 永远 not-available；JIT-Fine/Smart 有各自行级证据）；
#   coverage.skippedCommits 列出未评分提交及文件原因（如有）。
# 处理步骤：
#   1. 加载试用模型包（清单/权重），校验 schema 属于 TEXT_TRIAL_SCHEMAS；
#   2. 读取仓库全部历史与目标提交，计算 kamei14-git-v3 特征并把 entropy 转为 log2；
#   3. 读取语言声明、头文件提示；按提交读取增删行（DeepJIT 不读 diff）；
#   4. 按来源决定 ready 条件：DeepJIT 看是否有支持语言文件，其他看是否有行改动；
#   5. 取提交说明组 inputs，调用 pr_text_package.predict() 推理；
#   6. 校验模型身份/分数，逐提交生成解释与行证据、静态规则候选；
#   7. 调 _build_report() 生成含 analysisId/contentSha256 的报告。
def analyze_pr_trial(repo, base_sha, head_sha, ids, catalog, model_id, schema, *,
                     max_candidate_files=50, identity=None):
    """在本地 Git 提交范围上运行 JIT-Smart、JIT-Fine 或 DeepJIT 消息版。"""
    from ..multilang_languages import LANGUAGE_LABELS, header_language_hint, language_for_path
    from ..schemas import resolve
    from . import commit_analysis as base
    from . import commit_analysis_jitline as jitline_analysis
    from . import collect

    # 先校验 schema 是否属于本模块支持的试用范围；不属于则返回明确的 SCHEMA_UNSUPPORTED。
    if schema not in TEXT_TRIAL_SCHEMAS:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {schema} 不能由本地试用提交链路生成", 5)
    # 加载模型包（会校验清单/权重/依赖版本）；目录库加载失败转为 MODEL_UNAVAILABLE，
    # 导入依赖缺失转为 MODEL_DEPENDENCY_UNAVAILABLE（退出码 5）。
    try:
        bundle, payload, manifest_sha256, _explanation, manifest = catalog.load_pr_trial(model_id)
    except BaselineError as exc:
        raise base.CommitAnalysisError(
            getattr(exc, "code", "MODEL_UNAVAILABLE"), f"模型不可用：{exc}", 2) from exc
    except ImportError as exc:
        raise base.CommitAnalysisError(
            "MODEL_DEPENDENCY_UNAVAILABLE",
            f"研究试用模型运行依赖缺失：{exc}", 5) from exc
    # 以登记 payload 的 schema 为准（其次 manifest.inputSchema、最后调用方传入值）。
    loaded_schema = payload.get("featureSchemaVersion") or manifest.get("inputSchema") or schema
    if loaded_schema not in TEXT_TRIAL_SCHEMAS:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {loaded_schema} 不能由本地试用提交链路生成", 5)
    schema = loaded_schema
    origin = trial_origin(schema)
    entries, unparsed = collect._entries(repo, head_sha)
    base._require_complete_history(repo, entries)
    entry_by_id = {entry["id"]: entry for entry in entries}
    # 试用模型使用 kamei14-git-v3 特征口径（rexp 为时间衰减累计）。
    records = base._features_from_entries(entries, set(ids), schema=collect.REXP_DECAY_SCHEMA)
    for record in records:
        # 与在线 PR 试用链路一致：JIT-Fine 训练数据熵以 2 为底。
        # 这里对所有试用来源（含 JIT-Smart/DeepJIT）都做同样换算，保持在线/本地一致。
        record["metrics"]["entropy"] = record["metrics"]["entropy"] / math.log(2)
    if not records:
        raise base.CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    # 语言声明缺失时如实报错，不猜测模型支持哪些语言。
    languages = _declared_languages(payload, schema, identity, manifest)
    if not languages:
        raise base.CommitAnalysisError("SCHEMA_UNSUPPORTED", "模型未声明可用语言", 5)
    # 所有被分析提交触及的路径集合：用于推断 .h 头文件语言，以及后面的候选文件列表。
    range_paths = sorted({path for record in records for path in record["filePaths"]})
    # header_hint 是 .h 文件的统一语言推断（如 c/cpp/None），header_state 记录推断依据，
    # 例如 source-extension、ambiguous-source-extensions、model-declared-language。
    header_hint, header_state = header_language_hint(range_paths, languages)
    # 14 项 v3 入模字段名；每个提交的 features 按这个顺序/名称转成 float。
    feature_names = resolve(collect.REXP_DECAY_SCHEMA).in_model_names()
    prepared = []
    for record in records:
        entry = entry_by_id.get(record["id"])
        # 不在本地历史中或是合并提交的记录跳过，不进入 prepared。
        if entry is None or len(entry["parents"]) > 1:
            continue
        item = {
            "id": record["id"], "epoch": record["epoch"], "time": record["time"],
            "subject": record["subject"], "authorName": record["authorName"],
            "filePaths": record["filePaths"], "metrics": record["metrics"],
            "features": {name: float(record["metrics"][name]) for name in feature_names},
            "entry": entry, "lines": [], "skipped": [],
        }
        # DeepJIT 只读提交说明，不需要逐行 diff；JIT-Smart/JIT-Fine 需要代码行。
        if origin != "deepjit":
            item["lines"], item["skipped"] = jitline_analysis._local_commit_changes(
                repo, entry, languages=languages, header_hint=header_hint,
                header_state=header_state,
            )
        prepared.append(item)
    # 决定哪些提交真正进入评分子集：
    #   - DeepJIT：只要提交触及的文件里有至少一个模型声明支持的语言（不检查行改动）；
    #   - JIT-Smart/JIT-Fine：必须至少有一行可用改动（lines 非空）。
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
    # 记录已评分提交 id 集合，与全部 prepared 对比即可得到未评分提交。
    ready_ids = {item["id"] for item in ready}
    prepared_ids = {item["id"] for item in prepared}
    skipped_commits = []
    # 未评分提交分两类记录原因：
    #   - 在 prepared 中但未进 ready：reason=no-supported-changes，并附每个文件原因；
    #     DeepJIT 列出不支持语言的文件，其他模型用 _local_commit_changes 的 skipped；
    #   - 范围内完全不在 prepared（例如没有文件改动、合并提交等）：reason=no-file-changes。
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
    # 读取每个已评分提交的完整提交说明（%B），供 JIT-Fine/JIT-Smart/DeepJIT 文本输入。
    for item in ready:
        item["message"] = collect._run(
            repo, ["show", "-s", "--format=%B", item["id"]]).stdout.rstrip("\n")
    # 延迟导入运行时；随后限制 torch 线程数（最多 4，避免占满本机 CPU）；
    # 线程设置是尽力而为，失败不影响分析。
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
    # 模型输入列表：除文本字段外保留 parents（DeepJIT 占位/上下文）、metrics/features、
    # lines/skipped、message 等。这里直接把 prepared/ready 的字段重组为新字典。
    inputs = [{
        "id": item["id"], "epoch": item["epoch"], "time": item["time"],
        "subject": item["subject"], "authorName": item["authorName"],
        "parents": list(item["entry"]["parents"]),
        "filePaths": item["filePaths"], "metrics": item["metrics"],
        "features": item["features"], "lines": item["lines"],
        "skipped": item["skipped"], "message": item["message"],
    } for item in ready]
    # 调用运行时推理；模型可能抛 BaselineError（如输入非有限/产物问题）或底层异常，
    # 两者都统一映射为 INFERENCE_ERROR（退出码 5）。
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
    # 预测条数必须与输入条数完全一致，否则说明运行时输出错位，拒绝生成报告。
    if len(predictions) != len(ready):
        raise base.CommitAnalysisError("INFERENCE_ERROR", "研究试用模型返回的提交数不一致", 5)
    # 提取模型身份字段；model_record 用于行级证据 identity。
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
        # 预测结果必须是 dict 且 score 为有限数值（排除 bool）；否则拒绝。
        raw_risk = prediction.get("score") if isinstance(prediction, dict) else None
        if (not isinstance(raw_risk, (int, float)) or isinstance(raw_risk, bool)
                or not math.isfinite(float(raw_risk))):
            raise base.CommitAnalysisError("INFERENCE_ERROR", "研究试用模型未返回有效提交分", 5)
        explanation = _commit_explanation(origin, manifest)
        # 按来源生成行级证据：
        #   deepjit -> 固定 not-available（只读提交说明，没有行级证据）；
        #   jitfine -> CLS 注意力行证据；
        #   其余    -> JIT-Smart HAN 行分类分证据。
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
    # 静态规则候选与模型证据分别标记；再组装 model 区（capability 来自 CAPABILITIES）。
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
    # 交给 _build_report 统一生成 analysisId/contentSha256/coverage/排序；
    # skippedCommits 仅在非空时并入 coverage，避免空数组污染旧报告对比。
    return _build_report(
        repo=repo, base_sha=base_sha, head_sha=head_sha, ids=ids,
        model=model_section, method_directory=[], selected_methods=[],
        explanations_status="not-supported", commits=commits, paths=paths,
        participants=participants, unparsed=unparsed,
        limitations=_trial_limitations(origin, payload),
        coverage_extra={"skippedCommits": skipped_commits} if skipped_commits else None,
    )
