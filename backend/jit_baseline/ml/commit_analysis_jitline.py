"""本地提交范围的 JITLine 语义模型推理与 LIME 行级证据。"""
# ============================================================================
# 文件职责（给初学者）
# ----------------------------------------------------------------------------
# 当用户在 `pr-check-analyze --model-id ...` 中选择了一个 JITLine 模型时，
# commit_analysis.analyze() 会把分析任务交给本文件的 analyze_jitline()。
# JITLine 的特征 schema 有两类：
#   - jitline-git-java-v1          ：Java 试用包/权重包，训练特征复用 kamei14-git-v3
#                                     （历史量 rexp 为时间衰减），代码文本使用新增+删除行；
#   - jitline-git-multilanguage-v1 ：多语言/用户自训包，训练特征为 kamei14-git-v2，
#                                     代码文本只使用新增行（added_code）。
# 完整链路：
#   1. catalog.load_pr_trial(model_id) 读取模型包与清单（manifest）；
#   2. collect._entries() 读仓库历史，_features_from_entries() 算 v2/v3 特征；
#   3. 按模型声明语言筛选每个提交的新增/删除行（_local_commit_changes）；
#   4. 把行文本拼成 JITLine 代码输入（added_code 或 change_text），连同 14 项
#      提交特征一起交给 jitline_package.predict() 推理；
#   5. 从模型的 LIME 词元权重生成行级证据（_line_evidence）；
#   6. 运行静态规则候选扫描，组装 `jit-commit-analysis-v2` 报告并计算内容哈希。
#
# 关键边界（读报告时不要误解）：
#   * 提交分（risk）是随机森林输出的排序/估计值，不等于缺陷概率；
#   * 行分（researchScore）是该行正向 LIME 词元权重之和，只用于排序，不是概率；
#   * 行级证据只读取固定提交补丁文本，不读取完整文件上下文；
#   * 多语言包没有新增代码文本的提交不会评分；Java 包则用增删词元共同构成代码输入；
#   * 支持的代码文件语言由模型声明（languages），未声明语言的文件被跳过并记录原因。
# ============================================================================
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

# 行级方法 ID 与展示标签：
# researchScore 在报告里固定标注“研究排序分，不是缺陷概率”，避免被当成提交分或概率。
JITLINE_LINE_METHOD = "lime-token-contribution"
RESEARCH_SCORE_LABEL = "研究排序分，不是缺陷概率"
# 给 compatible_models() / 前端展示使用的模型能力字符串。
CAPABILITY = "commit-score+lime-line-evidence"
# 校验 64 位小写十六进制 SHA-256 哈希。
HEX64 = re.compile(r"^[a-f0-9]{64}$")
# methodDirectory 中描述 LIME 行级方法的元数据：
#   unit=local-weight 表示“局部代理权重”，不是概率变化或可加特征分解；
#   baseline 说明固定 256 行背景与 seed 42；
#   cost 说明每个提交 512 次局部扰动采样并按正向词元权重汇总行分。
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


# 空字符串/纯空白/非字符串统一返回 None，否则返回原字符串。
# 用于读取 payload/manifest 中可选的 modelId、name、method、runId 等字段。
def _nonempty(value):
    return value if isinstance(value, str) and value.strip() else None


# 计算报告中的产物哈希（artifactSha256 / modelSha256），优先级从高到低：
#   1. payload 中登记的 sha256（通常是 model.joblib 权重文件哈希）；
#   2. manifest.files 中权重文件的哈希；
#   3. manifest 文件自身的哈希 manifest_sha256；
#   4. 都没有时返回 None。
# 只有符合 64 位小写十六进制的字符串才会被采用，避免把非法值写进报告。
# 小例子：用户训练包登记后 payload.sha256 是权重哈希，报告行证据与模型区的
#   artifactSha256/modelSha256 因而相同，便于核对推理使用的权重。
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


# 读取模型声明的支持语言列表，依次查目录库身份 identity、登记 payload。
# 只有“非空列表且每项都是非空字符串”才接受；否则按 schema 兜底：
#   jitline-git-java-v1       -> ["java"]
#   jitline-git-multilanguage -> []（无法推断，调用方会报“模型未声明可用语言”）
# 易误解点：这里没有像 commit_analysis_trial._declared_languages 那样把 manifest
# 作为第三个来源；如果 payload/identity 缺失语言而 manifest 有声明，多语言包会报错。
def _declared_languages(payload, schema, identity=None):
    for source in (identity or {}, payload):
        declared = source.get("languages")
        if isinstance(declared, list) and declared and all(
            isinstance(item, str) and item for item in declared
        ):
            return list(declared)
    return ["java"] if schema == "jitline-git-java-v1" else []


# 读取单个提交相对第一父提交的逐行改动，供 JITLine 输入和行级证据共用。
# 参数：
#   repo：本地 Git 仓库路径；entry：collect._entries() 中的单个提交（含 id/parents/files）；
#   languages：模型声明的支持语言；header_hint/header_state：C/C++ 头文件语言提示，
#   由 multilang_languages.header_language_hint() 根据本次范围文件推断。
# 返回 (lines, skipped)：
#   lines：每项 {path, side, line, headLine, text, revision}；
#          side=="head" 表示新增/修改后的目标行，line=headLine=提交内行号，revision=提交 SHA；
#          side=="base" 表示父提交侧被删除/替换的旧行，headLine=None，revision=父提交 SHA；
#          path 在 head 侧用新路径，在 base 侧用重命名前的旧路径。
#   skipped：未纳入模型分析的文件 {path, reason}，可能原因：
#          unsupported-language / header-language-ambiguous / header-language-unknown /
#          generated-or-skipped-path / binary；合并提交直接返回 merge-commit。
# 重命名说明：_renames() 返回 {旧路径: 新路径}；numstat 使用 --no-renames，会同时
#   列出旧、新路径。这里跳过旧路径条目，只处理新路径并把 previous 设为旧路径，
#   这样 _file_patch 会拿到合并后的重命名 diff。
# 易误解点：本地链路没有像在线 PR 链路那样限制单提交文件数/补丁总字节数。
def _local_commit_changes(repo, entry, *, languages, header_hint, header_state):
    """解析提交相对第一父的统一 diff；目标侧新增行带提交内行号。"""
    sha = entry["id"]
    parent = entry["parents"][0] if entry["parents"] else None
    # 合并提交不做逐行 diff，交给上游按“合并提交不评分”处理。
    if len(entry["parents"]) > 1:
        return [], [{"reason": "merge-commit"}]
    # 找出本次提交里发生重命名的文件：renamed = {旧路径: 新路径}。
    renamed = pr_git_input._renames(repo, parent, sha)
    previous_paths = {target: source for source, target in renamed.items()}
    result, skipped = [], []
    for file in entry["files"]:
        path = file["path"]
        # 旧路径也会出现在 --no-renames 的 numstat 中；重命名内容统一从新路径读取，
        # 避免同一批改动被重复计算。
        if path in renamed:
            continue
        # 新路径对应旧路径（如果没有重命名则 previous==path）。
        previous = previous_paths.get(path, path)
        language = language_for_path(path, hint=header_hint)
        reason = None
        if language not in languages:
            # .h / .hh / .hpp / .hxx 头文件语言依赖上下文，单独标记原因。
            if Path(path).suffix.lower() in (".h", ".hh", ".hpp", ".hxx"):
                reason = ("header-language-ambiguous"
                          if header_state == "ambiguous-source-extensions"
                          else "header-language-unknown")
            else:
                reason = "unsupported-language"
        elif not pr_git_input._is_source_path(path) or pr_git_input._generated_path(path):
            # 文档、测试、构建产物、第三方目录不作为模型代码证据。
            reason = "generated-or-skipped-path"
        elif file["binary"]:
            reason = "binary"
        if reason:
            skipped.append({"path": path, "reason": reason})
            continue
        # 读取父提交到当前提交的零上下文补丁；同时传入 previous 和 path，
        # 让重命名文件也能在同一个 patch 中被 git 正确识别。
        patch = pr_git_input._file_patch(repo, parent, sha, dict.fromkeys((previous, path)))
        for side, number, code in pr_git_input._lines(patch):
            result.append({
                "path": path if side == "head" else previous,
                "side": side,
                "line": number,
                # 只有目标侧新增/修改行才有 headLine；base 侧删除行不参与行级证据。
                "headLine": number if side == "head" else None,
                "text": code,
                "revision": sha if side == "head" else parent,
            })
    return result, skipped


# 把特征记录整理为 JITLine 推理输入列表。
# 参数：records 来自 _features_from_entries()；entry_by_id 是 id->提交元数据映射；
#   languages/header_hint/header_state 用于 _local_commit_changes() 过滤文件。
# 返回每项包含：id/epoch/time/subject/authorName/filePaths/metrics/lines/skipped，
#   以及 features（只保留 jitline.METRIC_FEATURES 的 14 项并转成 float）。
# 注意：entry 缺失（提交不在本地历史）或合并提交会被直接跳过，不出现在返回列表。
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


# 把 JITLine 运行时给出的词元权重转换为报告统一贡献项。
# 输入 tokens：[{"position": 1, "token": "eval", "weight": 0.42}, ...]；
# 输出每项：feature=词元文本、value=1.0（出现一次）、baseline=0.0、delta=权重、
#   direction=权重>0 为 increases，否则 decreases。
# 易误解点：delta 是 LIME 局部权重，既不是概率差也不是可相加的特征分解；
#   本函数直接信任 token 结构（未像 trial 模块那样校验类型），运行时异常会向上抛出。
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


# 汇总所有已列入的行级贡献，输出 lineEvidence.contributions 摘要（默认前 5 项）。
# 按 feature 累计：value=该词元在所有行出现次数之和，delta=权重之和；
# 排序按 |delta| 从大到小，其次按词元名升序，保证结果确定。
# 小例子：两行都包含词元 "beta"，权重分别是 0.4、0.1 -> beta 的 value=2.0、
#   delta=0.5、direction=increases；若 |0.5| 最大则排在摘要第一条。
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


# 按文件路径判断出现次数最多的语言，用于 lineEvidence.language。
# 参数 paths 中的 .h 会使用 header_hint 判定；出现次数相同时按语言名排序；
# 没有路径时返回 None（例如行级证据完全没有可列出的行）。
def _dominant_language(paths, header_hint):
    counts = {}
    for path in paths:
        language = language_for_path(path, hint=header_hint)
        counts[language] = counts.get(language, 0) + 1
    if not counts:
        return None
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


# 从 JITLine 推理结果构造报告中的行级研究证据（lineEvidence）。
# 参数：
#   commit：_prepare_commits() 产出的提交对象（需要 id）；
#   prediction：jitline_package.predict() 对该提交返回的预测字典；
#   model：报告模型身份字典；languages：声明语言；header_hint；artifact_sha。
# 处理步骤：
#   1. 只保留 side=="head" 且行号为正整数（排除 bool、None、负数）的目标侧行；
#   2. 对 score 不为 None 且 tokens 非空的行，把 tokens 转成 contributions；
#   3. 行按 (-score, path, line) 排序，researchScore 取排序后第一名的 score；
#   4. 没有词元贡献的行（score 为空或 tokens 为空）不列入 lines、不参与排序，
#      在 coverage.unlistedLines/unlistedReason 和 caveats 中说明；
#   5. 返回 status、reason、language、location、attribution、coverage、caveats 等。
# 小例子：两行 head 行中一行有 tokens 且行分 0.8，另一行 tokens 为空 ->
#   lines 只含第一行，researchScore=0.8，coverage.headLines=2、listedLines=1、
#   unlistedLines=1，caveats 追加“无词元贡献的行不列入/不参与排序”。
# 易误解点：行分不是缺陷概率；0 分不代表该行没有缺陷；行级证据不读完整文件上下文。
def _line_evidence(commit, prediction, *, model, languages, header_hint, artifact_sha):
    # 第一步：从模型输出的所有行中只挑目标侧(head)且行号合法的行。
    head_lines = []
    for line in prediction.get("lines") or []:
        if line.get("side") != "head":
            continue
        # 优先用 headLine（目标侧最终行号），没有时退回 line；bool 是 int 子类要排除。
        number = line.get("headLine") if line.get("headLine") is not None else line.get("line")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            continue
        head_lines.append(line)
    rows = []
    # 第二步：只有同时存在有效行分和至少一个词元权重的行才进入可排序列表。
    # 注意：score=0.0 是有效分数（仍会列入），score=None 或 tokens 为空才被排除。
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
    # 按行分从高到低；同分按路径、行号升序，保证报告稳定可复现。
    rows.sort(key=lambda item: (-item["score"], item["path"], item["line"]))
    # 统计覆盖：headLines 是所有目标侧合法行，listed 是进入排序的行，其余为 unlisted。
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
    # caveats 是给人类读者的强制免责声明；前端/扩展会原样展示。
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
        # 区分两种不可用：有 head 行但都没词元贡献；或根本没有支持语言的目标行。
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


# 构造 JITLine 的“提交级解释”占位结果。
# 为什么是 not-supported：LIME 词元贡献只给出行级词元权重，并不是对 14 项表格特征
# 做遮挡/线性分解；强行把词元权重当提交特征解释会误导读者。
# 返回结构与其他分支一致：status=not-supported、summary 说明、limitations 说明。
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


# JITLine 本地提交范围分析的入口函数，返回 `jit-commit-analysis-v2` 报告字典。
# 参数：
#   repo：本地仓库路径；base_sha/head_sha：已解析校验过的范围端点；
#   ids：范围内非合并提交 id 列表（来自 resolve_range）；
#   catalog：模型目录客户端；model_id：登记模型 ID；
#   schema：调用方读到的 featureSchemaVersion 提示（实际以模型包清单为准）；
#   max_candidate_files：静态规则最多扫描文件数（默认 50）；
#   identity：目录库身份字典（可为 None）。
# 返回值：与通用路径同格式的报告；不同点：
#   - model.capability 为 commit-score+lime-line-evidence；
#   - explanationsStatus 固定 not-supported（提交级表格解释不适用）；
#   - 每个提交带 lineEvidence（LIME 词元行级证据，可能 not-available）。
# 步骤概览：
#   加载模型包 -> 校验/确定 schema -> 读取历史并计算 v2 或 v3 特征 ->
#   校验声明语言并生成头文件提示 -> 读取逐行改动 -> 组织代码输入 ->
#   取提交说明 -> 模型推理 -> 组装逐提交分数与行级证据 -> 静态规则扫描 ->
#   生成指纹、覆盖统计与限制，最后计算 contentSha256。
def analyze_jitline(repo, base_sha, head_sha, ids, catalog, model_id, schema, *,
                    max_candidate_files=50, identity=None):
    from . import commit_analysis as base

    # load_pr_trial 会校验模型清单/文件哈希并加载 JITLine bundle；
    # 任何 BaselineError（产物缺失、哈希不一致、清单格式错等）都转为 MODEL_UNAVAILABLE。
    try:
        bundle, payload, manifest_sha256, _explanation, manifest = catalog.load_pr_trial(model_id)
    except BaselineError as exc:
        raise base.CommitAnalysisError(getattr(exc, "code", "MODEL_UNAVAILABLE"),
                                       f"模型不可用：{exc}", 2) from exc
    # schema 以登记 payload 为准，其次清单 inputSchema，最后用调用方提示。
    schema = payload.get("featureSchemaVersion") or manifest.get("inputSchema") or schema
    if schema not in JITLINE_SCHEMAS:
        raise base.CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {schema} 不能由本地 JITLine 提交链路生成", 5)
    # Java 试用包使用 kamei14-git-v3 特征口径（rexp 为时间衰减）；
    # 多语言/用户训练包使用 kamei14-git-v2。
    feature_schema = (collect.SCHEMA_NAME if schema == JITLINE_MULTILANGUAGE_SCHEMA
                      else collect.REXP_DECAY_SCHEMA)
    entries, unparsed = collect._entries(repo, head_sha)
    base._require_complete_history(repo, entries)
    entry_by_id = {entry["id"]: entry for entry in entries}
    records = base._features_from_entries(entries, set(ids), schema=feature_schema)
    if feature_schema == collect.REXP_DECAY_SCHEMA:
        # 与 services/pr_git_input._features 的在线口径一致：JIT-Fine 训练数据熵以 2 为底。
        # collect._History 默认用自然对数，因此这里除以 ln(2) 换成 log2 熵。
        for record in records:
            record["metrics"]["entropy"] = record["metrics"]["entropy"] / math.log(2)
    if not records:
        raise base.CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    # 语言声明来自身份/payload；为空说明无法判断哪些文件属于模型覆盖范围，直接报错。
    languages = _declared_languages(payload, schema, identity)
    if not languages:
        raise base.CommitAnalysisError("SCHEMA_UNSUPPORTED", "模型未声明可用语言", 5)
    # 头文件语言提示基于本次范围内所有改动文件推断（例如同时有 .c 与 .cpp 时 .h 定为不明确）。
    range_paths = sorted({path for record in records for path in record["filePaths"]})
    header_hint, header_state = header_language_hint(range_paths, languages)
    prepared = _prepare_commits(
        repo, records, entry_by_id, languages=languages,
        header_hint=header_hint, header_state=header_state,
    )
    # 组织 JITLine 的代码文本输入：
    # - 多语言包：只把目标侧新增行做 added_code()，没有新增词元的提交不评分；
    # - Java 包：把新增行与删除行一起交给 change_text()，提交即使只删除代码也能评分。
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
    # 取每个待评分提交的完整提交说明（%B 包含标题与正文），供 LIME 文本特征使用。
    for commit in ready:
        commit["message"] = collect._run(
            repo, ["show", "-s", "--format=%B", commit["id"]]).stdout.rstrip("\n")
    # 模型推理：predict() 是生成器，list() 会完整消费并触发所有计算。
    # 注意这里只把 BaselineError 包装成 CommitAnalysisError；其他运行时异常
    # （例如模型内部 ValueError/FloatingPointError 或生成器数量不符导致的 zip 错误）
    # 目前不会被包装，会直接冒泡到 CLI。
    try:
        predictions = list(jitline_package.predict(bundle, ready))
    except BaselineError as exc:
        raise base.CommitAnalysisError(getattr(exc, "code", "INFERENCE_ERROR"),
                                       f"JITLine 推理失败：{exc}", 5) from exc
    # 报告中的模型身份字段：
    #   model_name 可空；method 优先登记 payload，其次包清单 format；
    #   model_sha 由 _artifact_sha() 按优先级取哈希；run_id 依次取登记运行 ID/清单哈希。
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
    # 逐提交消费预测结果；zip(strict=True) 要求预测数量必须与 ready 完全一致，
    # 否则抛 ValueError（当前未捕获，见上一条说明）。
    for commit, prediction in zip(ready, predictions, strict=True):
        raw_risk = prediction.get("score")
        # 分数必须是非 bool 的有限数值；NaN/Inf/字符串/None 一律视为推理失败。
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
            # 行级证据从 prediction["lines"] 中提取，失败时返回 not-available 结构，
            # 不会阻断提交分。
            "lineEvidence": _line_evidence(
                commit, prediction, model=model_record, languages=languages,
                header_hint=header_hint, artifact_sha=model_sha,
            ),
        })
    # 静态规则扫描覆盖所有被分析提交触及的文件（包括未评分的文件），
    # 规则候选与模型行级证据来源不同，统一附加 evidenceKind/lineEvidenceStatus 标记。
    paths = sorted({path for record in records for path in record["filePaths"]})
    participants = base._candidate_coverage(repo, head_sha, paths, max_candidate_files)
    for candidate in participants["candidates"]:
        candidate["evidenceKind"] = "rule"
        candidate["lineEvidenceStatus"] = "rule-only"
        candidate["researchScore"] = None
    # 报告展示按分数降序 + commitId 升序排序；指纹只记录排序前的提交 id 集合。
    commits.sort(key=lambda item: (-item["risk"], item["commitId"]))
    fingerprint = base._digest({
        "baseSha": base_sha, "headSha": head_sha, "modelRunId": run_id,
        "commits": [item["commitId"] for item in commits],
    })
    # 固定限制说明 + 登记 payload 自带的模型限制（去重、跳过空值）。
    # 这些限制会显示在报告与 Markdown 末尾，告诉读者分数/行分的适用范围。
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
    # 报告主体与通用路径保持同一顶层格式。model.parameters 在 JITLine 中实际保存
    # 的是 explanation 配置（LIME 采样次数/背景行数/seed 等），字段名沿用 parameters。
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
        # JITLine 不提供提交级表格解释；methodDirectory/selectedMethods 说明实际使用
        # 的是 LIME 行级词元贡献，explanationsStatus 固定 not-supported。
        "methodDirectory": [dict(JITLINE_METHOD_DECLARATION)],
        "selectedMethods": [JITLINE_LINE_METHOD],
        "explanationsStatus": "not-supported",
        # commitsWithoutChanges = 总数 - 实际评分数；当前没有单独输出 skippedCommits
        # 明细（未评分原因只体现在这个差值里）。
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
    # 内容哈希排除生成时间与哈希自身，用于检查报告内容是否被改动。
    body["contentSha256"] = base._digest({
        key: value for key, value in body.items() if key not in ("generatedAt", "contentSha256")
    })
    return body
