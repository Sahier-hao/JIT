"""从本地 Git 提交范围执行真实特征采集、模型推理和检查报告生成。"""
# ============================================================================
# 文件职责（给初学者）
# ----------------------------------------------------------------------------
# 这个模块是 `pr-check-analyze` 提交范围检查的主入口，负责把一段本地 Git 提交
# 历史（base..head）变成一份可保存、可在 VS Code / CI 中阅读的 JSON 报告。
# 它本身不训练模型，也不修改仓库、不评论 PR、不阻断合并，只做只读分析。
#
# 一次分析的调用链大致是：
#   1. resolve_range()：把 base/head 解析成完整 SHA，并列出范围内非合并提交；
#   2. 按所选模型的特征 schema（featureSchemaVersion）分流：
#        - JITLine 模型       -> commit_analysis_jitline.analyze_jitline()
#        - CodeBERT 语义模型  -> commit_analysis_semantic.analyze_semantic()
#        - JIT-Smart / JIT-Fine / DeepJIT 试用模型
#                             -> commit_analysis_trial.analyze_pr_trial()
#        - 普通表格模型       -> 本文件的通用路径（收集 Kamei 特征 -> 推理 -> 解释）
#   3. 所有分支最后都构造同一种报告格式 `jit-commit-analysis-v2`，包含：
#        仓库身份、模型身份、逐提交分数/解释/行级证据、静态规则候选、覆盖信息与限制。
#
# 几个容易混淆的概念：
#   * “提交分”（risk）是模型输出的排序/估计值，不是“这个提交一定有缺陷”的概率；
#   * `lineEvidence` 是行级研究排序证据（如果有），与提交分口径不同，不能相加；
#   * `explanation` 是表格模型的特征归因；JITLine/试用/语义模型的提交级解释通常是
#     `not-supported`，它们可能改用行级证据说明；
#   * `analysisId` 只由范围、模型和提交列表生成；`contentSha256` 还会覆盖报告内容，
#     因此同一范围换解释方法时 analysisId 相同，但 contentSha256 会变化。
#
# 小例子：
#   仓库历史为 A -- B -- C，base=A、head=C：
#   resolve_range() 会得到提交列表 [B, C]；如果 B、C 都没有文件改动则报 NO_CHANGES，
#   否则对每个提交计算特征、打分并写入报告。合并提交不进入评分列表。
# ============================================================================
from __future__ import annotations

import hashlib
import json
from pathlib import Path

# candidate 负责静态规则候选（如 eval/exec、裸 except 等）；
# collect 负责 Git 提交读取与 Kamei 历史特征；
# explanations/attribution 负责模型解释方法。
from .. import candidate as candidate_rules
from ..catalog_storage import utc_now
from ..errors import BaselineError
from ..schemas import resolve
from . import attribution, collect, explanations
from .explanation_input import ExplanationInput


# CommitAnalysisError 是提交检查对外统一的领域错误：
# - code：稳定的错误码（例如 NO_CHANGES、IDENTITY_MISMATCH、SCHEMA_UNSUPPORTED）；
# - exit_code：CLI 退出码。约定 2=没有可分析内容/模型不可用，3=提交身份不一致，
#   4=输入或仓库无效，5=特征/解释/推理能力不支持。默认 1 表示一般失败。
class CommitAnalysisError(BaselineError):
    def __init__(self, code, message, exit_code=1):
        super().__init__(code, message)
        self.exit_code = exit_code


# 将任意 JSON 可序列化对象压成稳定的字符串（键排序、无多余空格），
# 这样同一份数据在不同机器/不同次运行中得到完全相同的哈希输入。
def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# 对规范化后的 JSON 做 SHA-256。用于 analysisId 和 contentSha256。
# 例：_digest({"b": 1, "a": 2}) 与 _digest({"a": 2, "b": 1}) 结果相同。
def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


# 提交检查默认按 kamei14-git-v2 采集特征；这里返回该 schema 真正进入模型的
# 字段名集合，用来判断一个已登记表格模型是否“所有入模字段都能由本链路生成”。
def _commit_feature_names():
    return frozenset(resolve(collect.SCHEMA_NAME).in_model_names())


# 判断加载后的流水线是否为校准派生封装；校准只改变提交级概率尺度，
# 不改变父模型身份与解释口径。
def _is_calibrated_model(model):
    from .calibration import CalibratedPipeline

    return isinstance(model, CalibratedPipeline)


# 从已登记 payload 提取可写入报告与模型列表的校准身份摘要。
# 只有通过 calibration_problem 校验的声明才会被保留；普通模型返回 None。
def _calibration_identity(payload):
    entry = payload.get("calibration")
    if not isinstance(entry, dict):
        return None
    try:
        from .calibration import calibration_problem
        if calibration_problem(entry) is not None:
            return None
    except Exception:
        return None
    return {
        "calibrated": True,
        "format": entry.get("format"),
        "method": entry.get("method"),
        "methodLabel": entry.get("methodLabel"),
        "calibrator": entry.get("calibrator"),
        "calibratorSha256": entry.get("calibratorSha256"),
        "parentModelId": entry.get("parentModelId"),
        "parentName": entry.get("parentName"),
        "parentRunId": entry.get("parentRunId"),
        "parentModelSha256": entry.get("parentModelSha256"),
    }


# 校准派生模型只能解释校准后的概率；以下方法分解父模型原始输出，单位或尺度不同。
_CALIBRATED_UNSUPPORTED_METHODS = frozenset((
    explanations.LINEAR_METHOD,
    explanations.TREE_SHAP_METHOD,
    explanations.INTEGRATED_GRADIENTS_METHOD,
))
_CALIBRATED_EXPLANATION_LIMITATION = (
    "校准派生模型的解释针对校准后的提交概率；线性 log-odds、TreeSHAP 与 "
    "Integrated Gradients 分解的是父模型原始输出，不适用于校准后概率。"
)


def _calibrated_method_reason(method_id, calibration):
    label = ((calibration or {}).get("methodLabel")
             or (calibration or {}).get("method") or "概率校准")
    method_names = {
        explanations.LINEAR_METHOD: "线性 log-odds 分解",
        explanations.TREE_SHAP_METHOD: "TreeSHAP 概率贡献",
        explanations.INTEGRATED_GRADIENTS_METHOD: "Integrated Gradients 梯度贡献",
    }
    name = method_names.get(method_id, method_id)
    return (
        f"校准派生模型（{label}）只解释校准后的提交概率，"
        f"{name}（{method_id}）分解的是父模型原始输出，与校准后概率口径不同，"
        "不适用于校准模型。"
    )


# 参数 catalog 是已初始化的模型目录库客户端（ModelCatalog 或兼容测试替身）。
# 返回一个列表，每项是给 CLI `pr-check-models` / VS Code QuickPick 使用的展示与身份信息：
#   {modelId, name, method, featureSchema, isDefault, runId, languages?, capability?}
# 注意：这里只“筛选并列出”模型，不会修改默认模型或启用状态。
# 排序规则：默认模型放最前，其余按名称、modelId 排序；not isDefault 使 False 排前。
# 小例子：
#   若目录库有 default=逻辑回归(v2)、随机森林(v2)、停用的 JITLine，
#   结果只包含前两个，且逻辑回归因 isDefault=True 排在随机森林之前。
def compatible_models(catalog):
    """列出可由提交检查直接使用的真实模型。

    表格模型只返回目录库状态为 ready、当前启用且所有入模字段都能由提交采集
    生成的模型；语义模型按目录库登记的 schema 追加（本地提交链路提供提交分，
    JIT-Smart/JIT-Fine/JITLine 另提供行级证据；CodeBERT 需要本机编码器与依赖）。
    产物加载、schema 校验或本地运行依赖不满足时跳过，不猜测、不回退到其他模型。
    """
    # 这两组常量在函数内延迟导入，避免模块导入阶段的循环依赖。
    # JITLINE_SCHEMAS：JITLine Java/多语言；PR_TRIAL_SCHEMAS：所有 PR 研究试用 schema。
    from . import commit_analysis_trial as trial
    from .catalog import JITLINE_SCHEMAS, PR_TRIAL_SCHEMAS

    # 表格模型入模字段必须全部能在本地提交特征里生成，否则直接跳过。
    required = _commit_feature_names()
    result = []
    for saved in catalog.registered_models(state="ready"):
        # 只考虑目录库中“产物校验通过(ready) 且当前启用(enabled)”的模型；
        # 停用模型仍保留在目录库中，但不能出现在新分析的候选列表里。
        if not saved.get("enabled"):
            continue
        model_id = saved.get("modelId")
        if not model_id:
            continue
        schema_version = saved.get("featureSchemaVersion")
        # 分支一：JITLine（Java 试用 / 多语言试用 / 用户训练）。
        # JITLine 包由作者脚本或训练任务生成，特征 schema 固定为 jitline-*。
        # 这里直接读目录库登记的 payload，不打开产物文件；语言缺省时按 schema 推断
        # （Java 包默认 ['java']，多语言包无法推断则为空列表，由实际分析时报错）。
        if schema_version in JITLINE_SCHEMAS:
            declared = saved.get("languages")
            if not isinstance(declared, list) or not declared:
                declared = ["java"] if schema_version == "jitline-git-java-v1" else []
            result.append({
                "modelId": model_id,
                "name": saved.get("name"),
                "method": saved.get("method") or saved.get("artifactModelId"),
                "featureSchema": schema_version,
                "isDefault": bool(saved.get("isDefault")),
                # runId 优先用产物运行 ID，其次业务目录运行 ID；两者都可能为空。
                "runId": saved.get("artifactRunId") or saved.get("runId"),
                # JITLine 提交分 + LIME 词元行级证据；与 trial.CAPABILITIES 保持同一字符串。
                "capability": "commit-score+lime-line-evidence",
                "languages": list(declared),
            })
            continue
        # 分支二：其他 PR 研究试用模型（JIT-Smart / JIT-Fine / DeepJIT 消息版 / CodeBERT 语义融合）。
        # 先用 local_availability_reason() 检查本机运行依赖（以及语义模型的 CodeBERT 权重），
        # 依赖不满足时跳过，不向用户展示一个一运行就会失败的选项。
        if schema_version in PR_TRIAL_SCHEMAS:
            if trial.local_availability_reason(schema_version) is not None:
                continue
            # 语言必须是“非空字符串列表”；否则按 Java schema 后缀兜底，不能乱猜。
            declared = saved.get("languages")
            if not isinstance(declared, list) or not declared or not all(
                isinstance(item, str) and item for item in declared
            ):
                declared = ["java"] if schema_version.endswith("-java-v1") else []
            result.append({
                "modelId": model_id,
                "name": saved.get("name"),
                "method": saved.get("method") or saved.get("artifactModelId"),
                "featureSchema": schema_version,
                "isDefault": bool(saved.get("isDefault")),
                "runId": saved.get("artifactRunId") or saved.get("runId"),
                # 能力表由 commit_analysis_trial 统一维护；未知 schema 回退为仅提交分。
                "capability": trial.CAPABILITIES.get(schema_version, "commit-score"),
                "languages": list(declared),
            })
            continue
        # 分支三：普通表格模型（逻辑回归、树模型、深度表格模型等）。
        # 这里真正调用 load_model()，因为要读取产物里的 schema 和字段列表来确认
        # “当前提交采集能生成它的全部入模字段”。产物损坏/缺失时 load_model 抛
        # BaselineError，被捕获后跳过该模型，不影响其他模型列出。
        try:
            snapshot, payload = catalog.load_model(model_id)
        except BaselineError:
            continue
        # 提交范围检查只支持 kamei14-git-v2 与旧版 kamei14-git-v1 两张表；
        # 其余 schema（如 openstack-six-v1、离线 benchmark、kamei14-2013）不在列表里。
        if snapshot.schema.name not in (collect.SCHEMA_NAME, collect.LEGACY_SCHEMA_NAME):
            continue
        # 显式拒绝带语义块的旧 schema（其 14 维专家特征之外还需要 768 维语义向量，
        # 本地提交检查不会现场调用编码器）。
        if snapshot.schema.semantic is not None:
            continue
        # 字段集合必须是可采集字段的子集：v2 的 14 个字段包含 v1 的全部字段，
        # 所以旧 v1 表格模型也能通过；字段名缺失（例如 openstack 的 ent）则跳过。
        if not set(snapshot.schema.in_model_names()).issubset(required):
            continue
        entry = {
            "modelId": model_id,
            "name": payload.get("name"),
            # 方法标识优先取登记 payload，缺失时退回产物 manifest 的算法版本。
            "method": payload.get("method")
            or snapshot.manifest.get("config", {}).get("algorithmVersion"),
            "featureSchema": snapshot.schema.name,
            "isDefault": bool(saved.get("isDefault")),
            "runId": payload.get("artifactRunId") or snapshot.manifest.get("runId"),
        }
        calibration = _calibration_identity(payload)
        if calibration is not None:
            entry["calibration"] = calibration
        result.append(entry)
    # 稳定排序：默认模型优先（not True=False 排前面），再按展示名和 modelId；
    # 这样同一目录库、同一语言环境下列表顺序可预测。
    result.sort(key=lambda item: (not item["isDefault"], item["name"] or "", item["modelId"]))
    return result


# 内部 Git 命令封装：check=False 先拿退出码，再由本函数转成带错误码的
# CommitAnalysisError。真正的 git 参数来自调用方列表，不经过 shell 拼接。
# 例：_git(repo, ["rev-list", "--count", "A..B"]) 返回 stdout 文本。
def _git(repo, args, code="REPOSITORY_UNAVAILABLE", message="Git 命令失败", exit_code=4):
    result = collect._run(repo, args, check=False)
    if result.returncode != 0:
        raise CommitAnalysisError(code, message, exit_code)
    return result.stdout


# 解析并校验一次提交范围，返回 (仓库路径, base SHA, head SHA, 非合并提交 ID 列表)。
# 参数：
#   repo_path：本地 Git 仓库目录（普通仓库或裸仓库）；
#   base：基准提交的 SHA/分支/标签，必须是 head 的祖先；
#   head_ref：目标提交引用，CLI 默认 HEAD。
# 处理顺序和错误语义：
#   1. collect.repository() 校验目录确实是 Git 仓库（不是则抛 BaselineError）；
#   2. 分别用 `rev-parse --verify <ref>^{commit}` 解析出完整 commit SHA，
#      不可用抛 IDENTITY_MISMATCH（退出码 3）；
#   3. `merge-base --is-ancestor base head` 检查祖先关系，不是祖先也抛 3；
#   4. base 与 head 相同抛 NO_CHANGES（退出码 2）；
#   5. `rev-list --no-merges --reverse base..head` 按时间正序列出提交，
#      注意 --no-merges 表示合并提交不参与评分；若范围只有合并提交也会得到空列表，
#      此时同样报 NO_CHANGES。
# 小例子：A--B--C，base=A、head=C -> ids=[B, C]；base=C、head=A -> 祖先检查失败。
def resolve_range(repo_path, base, head_ref):
    repo = collect.repository(repo_path)
    # ^{commit} 会把标签/分支解析到其指向的提交对象；annotated tag 也能正确处理。
    head_result = collect._run(repo, ["rev-parse", "--verify", f"{head_ref}^{{commit}}"], check=False)
    if head_result.returncode != 0:
        raise CommitAnalysisError("IDENTITY_MISMATCH", f"目标提交不可用：{head_ref}", 3)
    head_sha = head_result.stdout.strip()
    base_result = collect._run(repo, ["rev-parse", "--verify", f"{base}^{{commit}}"], check=False)
    if base_result.returncode != 0:
        raise CommitAnalysisError("IDENTITY_MISMATCH", f"基准提交不可用：{base}", 3)
    base_sha = base_result.stdout.strip()
    # 只有 base 是 head 的祖先时，base..head 才表示一段连续的演进范围；
    # 两个无关分支之间直接比较提交数没有审查意义，因此拒绝。
    ancestor = collect._run(repo, ["merge-base", "--is-ancestor", base_sha, head_sha], check=False)
    if ancestor.returncode != 0:
        raise CommitAnalysisError("IDENTITY_MISMATCH", "基准提交不是目标提交的祖先", 3)
    if base_sha == head_sha:
        raise CommitAnalysisError("NO_CHANGES", "基准与目标相同，没有可分析的提交", 2)
    # --reverse 使列表按提交时间从旧到新；后面计算第一父链历史特征时依赖这个顺序。
    # 列表只含非合并提交（--no-merges），合并提交只在重建历史时作为第一父链的分叉点出现。
    ids = [line.strip() for line in _git(
        repo, ["rev-list", "--no-merges", "--reverse", f"{base_sha}..{head_sha}"]).splitlines()
        if line.strip()]
    if not ids:
        raise CommitAnalysisError("NO_CHANGES", "范围内没有可分析的提交", 2)
    return repo, base_sha, head_sha, ids


# 沿“第一父链”重建历史状态，为 wanted 中的提交计算真实 Kamei 14 项特征。
# 参数：
#   entries：collect._entries() 的输出，已按拓扑顺序排列（父提交在前、子提交在后），
#            包含全部可达历史提交（包括合并提交），每个提交有 id/parents/files/epoch 等；
#   wanted：本次真正要输出特征的提交 id 集合（来自 resolve_range 的非合并提交）；
#   schema：用哪张特征规范计算历史量（v2/v3 决定 rexp 是 90 天计数还是时间衰减）。
# 返回值：记录列表，按 epoch 从旧到新排序；每条含 id/epoch/time/subject/authorName/
#         filePaths/metrics。没有改动的提交不会产生记录。
#
# 历史状态复制思路（初学者可把它想成“按家谱回溯”）：
#   remaining[id] 记录“还有多少个第一父链子提交会用到这个状态”。每个线性提交先
#   从父状态取出一份 state，算出本提交特征，再 state.advance(commit) 把本提交的
#   文件/作者信息并入历史；如果还有别的子分支要用同一个父状态，就 clone() 一份，
#   避免一个分支的推进污染另一个分支。
#   合并提交（parents>1）只把第一父状态继续传给子提交，不调用 advance，因此
#   合并提交本身及其第二个父分支的修改都不会进入线性历史特征。
# 注意：如果仓库是浅克隆或历史被截断，父提交可能不在 entries 中；此时
#   take(parent) 会得到全新的空历史，历史特征会偏小且 unparsed 仍为 0，
#   调用方需要自己检查仓库历史完整性（本函数不负责）。
def _features_from_entries(entries, wanted, *, schema=collect.SCHEMA_NAME):
    """沿第一父链重建历史状态，只为指定提交计算真实 Kamei 特征。"""
    # 先统计每个提交作为“第一父提交”被多少个子提交引用。
    remaining = {commit["id"]: 0 for commit in entries}
    for commit in entries:
        if commit["parents"] and commit["parents"][0] in remaining:
            remaining[commit["parents"][0]] += 1
    states = {}

    # take(parent) 取出 parent 当前的历史状态：
    #   - parent 没有任何记录（例如根提交或缺失的浅克隆父提交）-> 新建空历史；
    #   - 还有多个子提交要共享这份状态 -> 复制一份并减少计数，原状态留给其他子提交；
    #   - 这是最后一个子提交 -> 直接把状态从缓存弹出并复用，省一次复制。
    # 小例子：B 同时有 C、D 两个孩子，C 先处理时 clone B 的状态，D 再处理时弹出原状态。
    def take(parent):
        if parent not in states:
            return collect._History()
        if remaining[parent] > 1:
            remaining[parent] -= 1
            return states[parent].clone()
        remaining[parent] -= 1
        return states.pop(parent)

    records = []
    for commit in entries:
        parent = commit["parents"][0] if commit["parents"] else None
        state = take(parent) if parent is not None else collect._History()
        # 合并提交不是线性演进的一部分：只把第一父状态交给后续子提交，
        # 不计算特征、不推进文件/作者历史。若已是最后一个使用者则直接丢弃缓存。
        if len(commit["parents"]) > 1:
            states[commit["id"]] = state
            if remaining[commit["id"]] == 0:
                states.pop(commit["id"], None)
            continue
        # 只对“目标范围内且确实改了文件”的提交计算特征并输出记录。
        # 没有文件的空提交不进入记录，报告里会体现在 commitsWithoutChanges 计数中。
        if commit["id"] in wanted and commit["files"]:
            metrics = state.features(commit, schema=schema)
            # _negativeFileAges 是采集中用于审计“被钳制为 0 的负文件年龄数”的
            # 内部字段，不能作为模型特征输出；同理 _negativeAuthorAges 也属于内部
            # 统计（当前只移除了前者，后者仍会留在 metrics 字典中）。
            metrics.pop("_negativeFileAges", None)
            records.append({
                "id": commit["id"], "epoch": commit["epoch"],
                "time": commit["time"].isoformat(timespec="seconds").replace("+00:00", "Z"),
                "subject": commit["subject"], "authorName": commit["author"],
                "filePaths": [item["path"] for item in commit["files"]],
                "metrics": metrics,
            })
        # 把当前提交的文件行数、作者、目录、时间加入历史，再交给后续子提交使用。
        state.advance(commit)
        states[commit["id"]] = state
        if remaining[commit["id"]] == 0:
            states.pop(commit["id"], None)
    # 特征记录按作者时间升序返回；稍后报告展示会另按风险分排序。
    records.sort(key=lambda item: item["epoch"])
    return records


# 在特征采集入口校验仓库历史完整性：浅克隆或缺失父提交会让依赖第一父链的
# Kamei 历史特征静默偏小，必须明确拒绝而不是给出错误分数。
def _require_complete_history(repo, entries):
    status = collect._history_status(repo, entries)
    if status == "complete":
        return status
    if status == "shallow":
        message = (
            "本地仓库是浅克隆，缺少完整的第一父链历史，无法计算 Kamei 历史特征；"
            "请先补全历史（例如 git fetch --unshallow）后再分析。"
        )
    else:
        message = (
            "本地仓库历史不完整，最早可见提交仍缺少父提交，无法计算 Kamei 历史特征；"
            "请先补全仓库历史后再分析。"
        )
    raise CommitAnalysisError("HISTORY_INCOMPLETE", message, 4)


# 便捷包装：一次读取仓库历史，再调用 _features_from_entries 计算目标提交特征。
# 返回 (records, unparsed)；unparsed 是 git log/numstat 解析失败的行数，
# 会原样写入报告的 coverage.unparsedHistory 供使用者判断覆盖完整性。
# 历史不完整（浅克隆或缺少父提交）时抛 HISTORY_INCOMPLETE，不返回偏小的特征。
def collect_features(repo, head_sha, wanted, *, schema=collect.SCHEMA_NAME):
    """沿第一父链重建历史状态，只为指定提交计算真实 Kamei 特征。"""
    entries, unparsed = collect._entries(repo, head_sha)
    _require_complete_history(repo, entries)
    return _features_from_entries(entries, wanted, schema=schema), unparsed


# 对指定文件路径运行静态规则扫描，生成报告中的 `candidates` 和覆盖率摘要。
# 参数：
#   repo：本地仓库路径；head_sha：目标提交（总是按目标侧的完整文件内容扫描）；
#   paths：所有被分析提交触及的文件路径（调用方已去重排序）；
#   limit：最多扫描多少个文件（默认 50，避免超大范围报告过慢/过大）。
# 返回字典：
#   analyzed：实际读取并完成规则分析的文件路径；
#   skipped：跳过项 {path, reason}，reason 例如 unsupported-language、
#            content-unavailable（目标提交里没有该文件，如已删除）、规则解析错误、
#            limit-exceeded（用一个占位路径提示还有多少文件未扫描）；
#   candidates：规则候选列表，每项额外带 suggestion 修复建议；
#   ruleSets：本次真正用到的规则分析器版本集合；side 固定为 head。
# 小例子：paths=["app.py","notes.md"]，app.py 命中 eval 规则 -> candidates 含 py-eval-exec，
# notes.md 因没有规则分析器进入 skipped(unsupported-language)。
def _candidate_coverage(repo, head_sha, paths, limit=50):
    analyzed, skipped, items = [], [], []
    rule_sets = {}
    for path in paths[:limit]:
        analyzer = candidate_rules.analyzer_for(path)
        if analyzer is None:
            skipped.append({"path": path, "reason": "unsupported-language"})
            continue
        # 用 git show 读取目标提交中的文件全文；文件已删除或读取失败则记为不可用。
        result = collect._run(repo, ["show", f"{head_sha}:{path}"], check=False)
        if result.returncode != 0:
            skipped.append({"path": path, "reason": "content-unavailable"})
            continue
        found, error = candidate_rules.analyze(path, "head", result.stdout)
        if error:
            skipped.append({"path": path, "reason": error})
            continue
        analyzed.append(path)
        # 规则集按 (分析器版本, 规则版本) 去重，报告只声明实际用到的规则版本。
        rule_sets[(analyzer["analyzerVersion"], analyzer["ruleVersion"])] = {
            "analyzerVersion": analyzer["analyzerVersion"],
            "ruleVersion": analyzer["ruleVersion"],
            "language": analyzer["language"],
            "status": "current",
        }
        # 规则候选与模型行级证据不是一回事：这里统一标记为规则来源，并附模板建议。
        items.extend(dict(item, suggestion=candidate_rules.suggestion(item)) for item in found)
    if len(paths) > limit:
        skipped.append({"path": f"<{len(paths) - limit} more>", "reason": "limit-exceeded"})
    return {"analyzed": analyzed, "skipped": skipped, "candidates": items,
            "ruleSets": list(rule_sets.values()), "side": "head"}


# 当所选解释方法都不可用时使用的统一占位解释结构。
# 重点：提交级预测分数仍然有效，只是没有可展示的特征归因。
def _not_supported(reason):
    return {"status": "not-supported", "method": None, "items": [],
            "summary": f"{reason} 提交级预测分数仍然有效。"}


# 单提交范围的通用行级研究证据（普通表格模型走这里）。
# 参数：
#   repo：仓库路径；record：_features_from_entries() 产出的提交记录（需 id、filePaths）。
# 为什么要求“恰好一个文件”：
#   行级证据接口按 (commitId, path) 获取；一个提交改多个文件时自动挑哪个文件
#   都会引入隐含偏好，因此这里直接返回 not-available，让用户明确选择文件再查看。
#   注意：Git 重命名在 --no-renames 的 numstat 里同时算旧路径和新路径，也会被当成多文件。
# 返回值：
#   有结果时 status=available，researchScore 是最高行分，lines 按分数从高到低排序，
#   contributions 只保留最高行的前 5 个特征贡献；否则 status=not-available 并给出 reason。
def _single_commit_line_evidence(repo, record):
    if len(record.get("filePaths") or []) != 1:
        return {
            "status": "not-available",
            "reason": "单提交多文件时不自动选择行级模型证据",
            "researchScore": None,
            "researchScoreLabel": "研究排序分，不是缺陷概率",
            "contributions": [],
            "lines": [],
        }
    # 延迟导入服务层，避免模块加载时引入更重的依赖；allow_local=True 表示
    # 传入的 repository.url 是本地路径时直接用本地 git 读取固定 patch，不访问 GitHub。
    from ..services.commit_line_evidence import commit_line_evidence

    path = record["filePaths"][0]
    result = commit_line_evidence(
        {"url": str(repo), "displayName": Path(repo).name},
        record["id"],
        path,
        allow_local=True,
    )
    # 行级模型不支持该语言、缺少模型产物、patch 不完整或没有可解释新增行时，
    # 统一降级为 not-available，但不影响提交级分数本身。
    if result.get("status") != "supported" or not result.get("lines"):
        return {
            "status": "not-available",
            "reason": result.get("reason") or result.get("status"),
            "researchScore": None,
            "researchScoreLabel": "研究排序分，不是缺陷概率",
            "contributions": [],
            "lines": [],
        }
    ranked = sorted(result["lines"], key=lambda item: item["score"], reverse=True)
    lead = ranked[0]
    coverage = result.get("coverage") or {}
    return {
        "status": "available",
        "reason": None,
        # researchScore 是“行级研究排序分”，不是缺陷概率，也不是提交分。
        "researchScore": lead["score"],
        "researchScoreLabel": "研究排序分，不是缺陷概率",
        "researchScoreKind": "uncalibrated-research-ranking",
        "language": result.get("language"),
        "languageCoverage": coverage,
        "supportedLanguages": coverage.get("supportedLanguages") or [],
        "locationSource": "fixed-commit-patch",
        "location": {
            "kind": "fixed-commit-patch",
            "commitId": record["id"],
            "path": path,
            "side": "head",
        },
        "attribution": result.get("attribution"),
        "artifactSha256": result.get("artifactSha256"),
        "caveats": list(result.get("caveats") or []),
        "model": result.get("model"),
        # 服务层字段名是 contribution，报告统一成 delta/direction；只取最高行前 5 项。
        "contributions": [
            {
                "feature": item["feature"],
                "value": item.get("value", 0),
                "baseline": item.get("baseline", 0),
                "delta": item["contribution"],
                "direction": "increases" if item["contribution"] > 0 else "decreases",
            }
            for item in lead.get("contributions", [])[:5]
        ],
        "lines": ranked,
    }


# 为普通表格模型的每个提交生成所选特征解释方法的结果。
# 参数：
#   catalog：模型目录（用来取训练分区基线）；
#   model_id/payload/snapshot：当前模型身份、payload 与已加载的模型快照；
#   names：入模特征名（顺序与 records[].features 一致）；
#   records：已填好 features 的提交记录；
#   method_ids：用户选择且已去重的方法 ID 列表（如 occlusion-mean-v1、lime-tabular-v1）。
# 返回：{commitId: [每条方法的解释结果]}；每个方法彼此独立，某个方法失败只把
#   该方法标成 not-supported，不会改变已经计算好的提交分。
# 核心概念：
#   - 解释回答“模型为什么给出这个分数”，不是缺陷标签；
#   - baseline 是训练分区均值，用来表示“把这个字段换回平均水平”的参照；
#   - LIME/TreeSHAP 还需要一批训练分区背景样本（background）做局部采样；
#   - 线性 log-odds 是精确可加的 logit 分解，概率遮挡是概率变化，单位不同不能混加。
# 小例子：若训练分区基线取不到，方法仍会尝试按零基线计算，并在 summary 末尾
#   追加“训练分区基线不可用，缺失字段按零基线计算。”提醒读者。
def _commit_explanations(catalog, model_id, payload, snapshot, names, records,
                         method_ids):
    """独立生成所选解释方法；单个方法失败不会改变提交分。"""
    from .model import predict_risks

    calibrated = _is_calibrated_model(snapshot.model)
    calibration = _calibration_identity(payload) if calibrated else None

    # 基线/背景默认空；后续若数据可用则从目录库读取训练分区的字段均值与最多
    # 64 条真实训练提交作为背景。store 需要实现 commit(dataset_version, commit_id)。
    baseline, background, partition_ids = {}, None, None
    dataset_version = payload.get("artifactDatasetVersion")
    store = getattr(catalog, "store", None)
    note = None
    try:
        info = catalog.feature_baseline(model_id, names, dataset_version=dataset_version)
        # 空列表视为没有训练分区成员；否则保存成员 ID 供背景抽样与来源判断。
        partition_ids = info['trainingIds'] or None
        if store is not None and dataset_version:
            baseline = info['means']
            rows = []
            # dict.fromkeys 去重并保持顺序；只取前 64 条，控制 LIME/TreeSHAP 计算量。
            for commit_id in list(dict.fromkeys(partition_ids or []))[:64]:
                saved = store.commit(dataset_version, commit_id)
                if saved is None:
                    continue
                try:
                    rows.append([saved["features"][name] for name in names])
                except (KeyError, TypeError):
                    # 某条训练记录的字段缺失/类型异常时跳过该行，不构造假背景。
                    continue
            background = rows or None
        if not baseline:
            note = "训练分区基线不可用，缺失字段按零基线计算。"
        elif any(name not in baseline for name in names):
            note = "部分字段缺少训练分区均值，缺失字段按零基线计算。"
    except Exception:
        # 基线查询/数据集读取失败不应阻断预测：保留空基线并记录说明，
        # ExplanationInput 会把缺失字段当 0 处理，结果摘要中会明确提示。
        note = "训练分区基线不可用，缺失字段按零基线计算。"

    # 先统一校验方法是否适用于当前 schema/模型；方法本身不受支持属于输入问题，
    # 直接抛 CommitAnalysisError（退出码 5），不会生成半份报告。
    selected = []
    for method_id in method_ids:
        try:
            selected.append(explanations.require_applicable(
                method_id, snapshot.schema.name, snapshot.model,
            ))
        except BaselineError as exc:
            raise CommitAnalysisError(
                exc.code,
                f"所选解释方法不可用：{exc}",
                5,
            ) from exc

    result = {}
    for record in records:
        values = record["features"]
        # 先独立计算一次该提交当前预测概率，供解释校验和报告展示使用。
        current = float(predict_risks(
            snapshot.model,
            [{"features": values}],
            snapshot.schema,
        )[0])

        # 遮挡均值等实验性方法通过回调 predict(vector) 反复推理单条特征向量。
        # 每次只传一个字段向量，返回值是正类概率（float）。
        def predict(vector):
            return predict_risks(
                snapshot.model,
                [{"features": vector}],
                snapshot.schema,
            )[0]

        # ExplanationInput 是数值适配器：保存原始特征、基线、背景矩阵，并暴露
        # preprocess/predict 接口给各解释方法，缺失基线字段按 0 处理。
        adapter = ExplanationInput(
            snapshot.model,
            names,
            values,
            baseline,
            background=background,
        )
        generated = []
        for declaration in selected:
            method_id = declaration["method"]
            # 校准模型上不接受直接分解父模型原始输出的方法；返回结构化
            # not-supported，保留方法、单位、稳定原因码，且不影响提交分。
            if calibrated and method_id in _CALIBRATED_UNSUPPORTED_METHODS:
                reason = _calibrated_method_reason(method_id, calibration)
                generated.append({
                    "status": "not-supported",
                    "method": method_id,
                    "unit": declaration["unit"],
                    "items": [],
                    "summary": f"{reason} 提交级预测分数仍然有效。",
                    "featureSummary": None,
                    "reasonCode": "EXPLANATION_METHOD_UNSUPPORTED",
                    "reason": reason,
                    "limitations": [
                        *declaration["limitations"],
                        _CALIBRATED_EXPLANATION_LIMITATION,
                    ],
                })
                continue
            try:
                # 每个分支都计算两件事：
                #   explained：当前提交的特征贡献项；
                #   stable：对扰动/重复采样的一致性评估，帮助判断贡献是否稳定。
                if method_id == explanations.LINEAR_METHOD:
                    # 线性 log-odds：只适用于二元逻辑回归，贡献单位为 logit。
                    explained = explanations.linear_logodds(
                        snapshot.model, values, baseline, names,
                    )
                    stable = explanations.linear_stability(
                        snapshot.model, values, baseline, names,
                    )
                elif method_id == explanations.LIME_METHOD:
                    # LIME：在基线与背景样本附近采样，用局部线性代理近似模型；
                    # 稳定性检查会围绕扰动输入重新构造 ExplanationInput 再算一次。
                    explained = explanations.lime_tabular(adapter)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.lime_tabular(
                            ExplanationInput(
                                snapshot.model, names, perturbed, baseline,
                                background=background,
                            )
                        ),
                        adapter,
                    )
                elif method_id == explanations.TREE_SHAP_METHOD:
                    # TreeSHAP：对树模型做精确的路径贡献分解，单位为概率。
                    explained = explanations.tree_shap(adapter)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.tree_shap(
                            ExplanationInput(
                                snapshot.model, names, perturbed, baseline,
                                background=background,
                            )
                        ),
                        adapter,
                    )
                elif method_id == explanations.INTEGRATED_GRADIENTS_METHOD:
                    # Integrated Gradients：可微分深度模型的梯度积分，单位为梯度。
                    explained = explanations.integrated_gradients(adapter)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.integrated_gradients(
                            ExplanationInput(
                                snapshot.model, names, perturbed, baseline,
                            )
                        ),
                        adapter,
                    )
                else:
                    # 其他方法（例如默认 occlusion-mean-v1）走通用遮挡 explain：
                    # 逐字段替换为基线并观察概率变化；stability 做重复扰动检查。
                    explained = attribution.explain(
                        predict, values, baseline, names,
                    )
                    stable = attribution.stability(
                        predict, values, baseline, names,
                    )
                # 校验方法输出结构、单位、是否可加等契约；不合法的结果按
                # BaselineError 走下面的降级分支，而不是污染报告。
                explanations.validate_explanation(declaration, {
                    **explained,
                    "currentOutput": explained.get("currentOutput", current),
                    "baselineOutput": explained.get("baselineOutput", 0.0),
                })
                summary = explained["summary"]
                # 校准模型明确说明解释对象是校准后的概率，并把基线缺失提醒追加到
                # 摘要末尾，避免把“0 基线”误认为训练数据的真实均值。
                if calibrated:
                    label = ((calibration or {}).get("methodLabel")
                             or (calibration or {}).get("method") or "概率校准")
                    notes = [f"解释对象为校准后的提交概率（校准方法：{label}）。"]
                    if note:
                        notes.append(note)
                    summary = f"{summary}（{'；'.join(notes)}）"
                elif note:
                    summary = f"{summary}（{note}）"
                limitations = list(declaration["limitations"])
                if calibrated:
                    limitations.append(_CALIBRATED_EXPLANATION_LIMITATION)
                generated.append({
                    "status": "supported",
                    "method": method_id,
                    "unit": declaration["unit"],
                    "items": explained["items"],
                    "summary": summary,
                    "featureSummary": explanations.feature_summary(
                        explained["items"], declaration["unit"], stable,
                    ),
                    "contributionTotal": explained.get("contributionTotal"),
                    "currentOutput": explained.get("currentOutput", current),
                    "baselineOutput": explained.get("baselineOutput", 0.0),
                    # 基线来源：方法自带说明优先；否则只有存在训练分区成员且
                    # 所有字段都在均值表里时才标 training-partition-mean，否则标 mixed。
                    "baselineSource": explained.get("baselineSource") or (
                        "training-partition-mean"
                        if partition_ids and not any(
                            name not in baseline for name in names
                        )
                        else "mixed"
                    ),
                    "completeness": explained.get("completeness"),
                    "approximation": explained.get("approximation"),
                    "stability": stable,
                    "limitations": limitations,
                })
            except BaselineError as exc:
                # 领域错误携带稳定错误码，保留原因和失败的方法身份。
                generated.append({
                    "status": "not-supported",
                    "method": method_id,
                    "unit": declaration["unit"],
                    "items": [],
                    "summary": f"{exc} 提交级预测分数仍然有效。",
                    "featureSummary": None,
                    "reasonCode": exc.code,
                    "reason": str(exc),
                    "limitations": list(declaration["limitations"]),
                })
            except Exception:
                # 非预期异常也不让整份报告失败：记录通用原因，并明确分数仍有效。
                generated.append({
                    "status": "not-supported",
                    "method": method_id,
                    "unit": declaration["unit"],
                    "items": [],
                    "summary": "本次解释计算不可用。提交级预测分数仍然有效。",
                    "featureSummary": None,
                    "reasonCode": "EXPLANATION_FAILED",
                    "reason": "本次解释计算不可用。",
                    "limitations": list(declaration["limitations"]),
                })
        result[record["id"]] = generated
    return result


# 读取已登记模型的只读身份字典（不加载产物文件），仅用于判断应该走哪条本地链路
# 以及拿到登记时声明的语言等信息。若目录库客户端没有 identity 方法，或模型不存在/
# 读取失败，则返回 None；后续通用路径会再尝试 load_model 并给出正式错误。
# 返回的是 dict（包含 modelId、featureSchemaVersion、languages、method 等登记字段）。
def _registered_identity(catalog, model_id):
    """读取已登记模型的只读身份，仅用于选择本地分析链路与声明语言。"""
    identity = getattr(catalog, "identity", None)
    if not callable(identity):
        return None
    try:
        view = identity(model_id)
    except BaselineError:
        return None
    return view if isinstance(view, dict) else None


# 提交范围检查的总入口，返回 `jit-commit-analysis-v2` 报告字典（不直接写文件）。
# 参数：
#   repo_path：本地 Git 仓库路径；
#   base/head_ref：提交范围两端（base 必须是 head 的祖先）；
#   catalog：模型目录库客户端；
#   model_id：目录库中明确选择的模型 ID（空/不存在会报模型不可用，不自动替换）；
#   max_commits：范围内非合并提交数上限，超过抛 INPUT_INVALID(4)；
#   max_candidate_files：静态规则最多扫描多少文件，默认 50；
#   methods：表格模型解释方法列表；省略/空列表时使用默认 occlusion-mean-v1。
# 返回值：报告顶层字段包括 format、generatedAt、analysisId、contentSha256、
#   repository、model、methodDirectory、selectedMethods、explanationsStatus、
#   coverage、commits、candidates、limitations。
# 调用链：
#   resolve_range() -> 读取模型身份 -> 按 schema 分流到 JITLine/语义/试用/通用分支；
#   通用分支自行完成特征采集、模型加载、解释、行级证据、静态规则和报告组装。
def analyze(repo_path, base, head_ref, catalog, model_id, *, max_commits=200,
            max_candidate_files=50, methods=None):
    # 先校验仓库与提交范围；这一步不加载任何模型，失败时尽早返回清晰错误码。
    repo, base_sha, head_sha, ids = resolve_range(repo_path, base, head_ref)
    if len(ids) > max_commits:
        raise CommitAnalysisError(
            "INPUT_INVALID", f"范围内提交数 {len(ids)} 超过上限 {max_commits}", 4)
    # 延迟导入常量，避免 ml 子模块之间的循环依赖。
    from .catalog import JITLINE_SCHEMAS, PR_TRIAL_SCHEMAS, SEMANTIC_PR_SCHEMA

    # 不加载产物先看登记身份：featureSchemaVersion 决定特征采集口径与推理链路。
    registered = _registered_identity(catalog, model_id)
    schema_hint = registered.get("featureSchemaVersion") if registered else None
    # 分支 1：JITLine Java/多语言模型，使用 LIME 词元级行证据。
    if schema_hint in JITLINE_SCHEMAS:
        from .commit_analysis_jitline import analyze_jitline

        return analyze_jitline(
            repo, base_sha, head_sha, ids, catalog, model_id, schema_hint,
            max_candidate_files=max_candidate_files, identity=registered,
        )
    # 分支 2：PR 研究试用模型。其中 CodeBERT 语义融合单独处理；
    # JIT-Smart/JIT-Fine/DeepJIT 交给 trial 模块（都读取文本输入）。
    if schema_hint in PR_TRIAL_SCHEMAS:
        if schema_hint == SEMANTIC_PR_SCHEMA:
            from .commit_analysis_semantic import analyze_semantic

            return analyze_semantic(
                repo, base_sha, head_sha, ids, catalog, model_id, schema_hint,
                max_candidate_files=max_candidate_files, identity=registered,
            )
        from .commit_analysis_trial import analyze_pr_trial

        return analyze_pr_trial(
            repo, base_sha, head_sha, ids, catalog, model_id, schema_hint,
            max_candidate_files=max_candidate_files, identity=registered,
        )
    # 分支 3：普通表格模型。这里按默认 kamei14-git-v2 采集完整历史特征；
    # 只对范围列表 ids 中的提交生成记录，没有文件改动的提交被跳过。
    records, unparsed = collect_features(repo, head_sha, set(ids))
    if not records:
        raise CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    # 加载真实模型产物；不存在/损坏统一包装成 CommitAnalysisError（退出码 2）。
    try:
        snapshot, payload = catalog.load_model(model_id)
    except BaselineError as exc:
        raise CommitAnalysisError(getattr(exc, "code", "MODEL_UNAVAILABLE"),
                                  f"模型不可用：{exc}", 2) from exc
    names = list(snapshot.schema.in_model_names())
    # 用第一条记录的 metrics 检查模型所有入模字段是否都能由提交采集生成；
    # 例如 openstack-six-v1 需要的 ent 字段在 Git 特征里叫 entropy，会在这里失败。
    # 注意：这里只按字段名缺失判断，没有单独检查 schema.name 是否在提交检查
    # 支持的白名单（kamei14-git-v2 / kamei14-git-v1），后续解释校验会再拦一次。
    missing = [name for name in names if name not in records[0]["metrics"]]
    if missing or snapshot.schema.semantic:
        raise CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {snapshot.schema.name} 不能由提交采集直接生成", 5)
    # 把每条记录的特征转成与模型名称顺序一致的数值向量。
    for record in records:
        record["features"] = [record["metrics"][name] for name in names]
    # 解释方法列表：省略/空列表时使用默认遮挡均值法；必须是非空字符串列表，
    # 重复方法用 dict.fromkeys 去重并保持首次出现的顺序。
    method_ids = methods or [explanations.DEFAULT_METHOD]
    if not isinstance(method_ids, (list, tuple)) or not all(
        isinstance(item, str) and item for item in method_ids
    ):
        raise CommitAnalysisError("INPUT_INVALID", "解释方法列表无效", 4)
    method_ids = list(dict.fromkeys(method_ids))
    # 先算当前模型支持的方法目录（给 UI 展示可选方法），再批量预测所有提交分数。
    method_directory = explanations.applicable_methods(
        snapshot.schema.name, snapshot.model,
    )
    calibrated = _is_calibrated_model(snapshot.model)
    calibration = _calibration_identity(payload) if calibrated else None
    if calibrated:
        # 校准派生模型的方法目录只保留作用于校准后概率的方法。
        method_directory = [
            item for item in method_directory
            if item["method"] not in _CALIBRATED_UNSUPPORTED_METHODS
        ]
    from .model import predict_risks
    risks = predict_risks(snapshot.model, records, snapshot.schema)
    # 解释失败只影响解释字段，不影响上面的 risk；校验失败（方法不适用）会直接抛错。
    explained_by_commit = _commit_explanations(
        catalog, model_id, payload, snapshot, names, records, method_ids,
    )
    # 只有范围内恰好一个“有改动的提交”时才自动尝试行级研究证据；多提交不自动挑文件。
    line_by_commit = {}
    if len(records) == 1:
        try:
            line_by_commit[records[0]["id"]] = _single_commit_line_evidence(
                repo, records[0],
            )
        except Exception as exc:
            # 行级证据是附加信息，任何异常都降级为 not-available，报告仍可交付。
            line_by_commit[records[0]["id"]] = {
                "status": "not-available",
                "reason": f"行级研究证据生成失败：{type(exc).__name__}",
                "researchScore": None,
                "researchScoreLabel": "研究排序分，不是缺陷概率",
                "contributions": [],
                "lines": [],
            }
    # 逐提交组装报告条目；风险分与记录一一对应，zip(strict=True) 防止长度错位。
    # 每条记录默认选第一个 status=supported 的解释作为主 explanation，
    # 所有方法的完整结果放在 explanations 数组中，供前端切换查看。
    commits = [{
        "commitId": record["id"], "epoch": record["epoch"], "time": record["time"],
        "subject": record["subject"], "authorName": record["authorName"],
        "risk": float(risk), "addedLines": record["metrics"]["la"],
        "deletedLines": record["metrics"]["ld"], "files": record["metrics"]["nf"],
        "filePaths": record["filePaths"],
        "explanation": next(
            (
                item for item in explained_by_commit[record["id"]]
                if item["status"] == "supported"
            ),
            explained_by_commit[record["id"]][0] if explained_by_commit[record["id"]] else _not_supported(
                "所选方法均不可用。",
            ),
        ),
        "explanations": explained_by_commit[record["id"]],
        "lineEvidence": line_by_commit.get(record["id"], {
            "status": "not-available",
            "reason": "本报告未运行可用的行级研究模型；静态规则候选另行展示。",
            "researchScore": None,
            "researchScoreLabel": "研究排序分，不是缺陷概率",
            "contributions": [],
            "lines": [],
        }),
    } for record, risk in zip(records, risks, strict=True)]
    # 静态规则扫描的目标文件集合：所有被评分提交触及的路径（去重、排序）。
    paths = sorted({path for record in records for path in record["filePaths"]})
    participants = _candidate_coverage(repo, head_sha, paths, max_candidate_files)
    # analysisId：范围 + 模型运行 + 提交列表的短指纹，用于同范围同模型的幂等标识。
    # 例：同一 base/head/model 重复分析得到相同 analysisId；首 16 位十六进制作为 ID。
    fingerprint = _digest({"baseSha": base_sha, "headSha": head_sha,
                           "modelRunId": snapshot.manifest["runId"],
                           "commits": [item["commitId"] for item in commits]})
    # 规则候选附带来源标记，防止与模型行级证据混淆（规则候选没有 researchScore）。
    for candidate in participants["candidates"]:
        candidate["evidenceKind"] = "rule"
        candidate["lineEvidenceStatus"] = "rule-only"
        candidate["researchScore"] = None
    # 报告主体；contentSha256 延迟到 body 组装完成后计算（排除生成时间与哈希自身），
    # 因此 report 内容相同（除 generatedAt 外）时哈希稳定。
    model_section = {
        "modelId": payload.get("modelId"),
        "name": payload.get("name"),
        "runId": snapshot.manifest["runId"],
        "method": snapshot.manifest["config"].get("algorithmVersion"),
        "featureSchema": snapshot.schema.name,
        "parameters": snapshot.manifest["config"].get("model"),
        "modelSha256": snapshot.summary.get("modelSha256"),
    }
    if calibration is not None:
        # 校准派生模型保留父模型与校准器身份，明确提交分是校准后概率。
        model_section["calibration"] = calibration
        model_section["probabilityLabel"] = "校准后概率"
    report_limitations = [
        "分数是提交级模型估计，不是缺陷概率，也不是行级定位。",
        "候选位置来自静态规则，与模型分数分属不同依据，不换算成行级概率。",
        "历史特征依赖第一父链；合并提交不进入评分。",
        "行级研究排序分（若提供）不是缺陷概率，也不与提交级特征贡献相加。",
        "报告默认不评论 PR、不阻断合并、不修改远端配置。",
    ]
    if calibration is not None:
        report_limitations.append(
            "提交级分数是校准后的概率；解释作用于校准后概率，不分解父模型原始输出。",
        )
    body = {
        "format": "jit-commit-analysis-v2",
        "generatedAt": utc_now(),
        "analysisId": fingerprint[:16],
        "contentSha256": None,
        "repository": {"path": str(repo), "baseSha": base_sha, "headSha": head_sha,
                       "commitsInRange": len(ids)},
        "model": model_section,
        # methodDirectory 是模型支持的方法全集（供前端展示）；selectedMethods 是本次实际运行的方法。
        "methodDirectory": method_directory,
        "selectedMethods": method_ids,
        # 只要任意提交的任意方法成功，就标记 supported；全部失败才是 not-supported。
        "explanationsStatus": (
            "supported" if any(
                item["status"] == "supported"
                for values in explained_by_commit.values()
                for item in values
            ) else "not-supported"
        ),
        # coverage 给出总提交数、实际评分提交数、无改动数、解析失败数、候选文件统计。
        "coverage": {"commitsTotal": len(ids), "commitsScored": len(commits),
                     "commitsWithoutChanges": len(ids) - len(commits),
                     "unparsedHistory": unparsed,
                     "candidateFiles": len(paths), "candidates": participants["analyzed"],
                     "candidatesSkipped": participants["skipped"], "ruleSets": participants["ruleSets"]},
        # 报告中的提交按风险从高到低展示，同分按 commitId 排序，保证展示稳定。
        "commits": sorted(commits, key=lambda item: (-item["risk"], item["commitId"])),
        "candidates": participants["candidates"],
        "limitations": report_limitations,
    }
    # 内容哈希：排除 generatedAt（每次运行时间不同）和 contentSha256 自身，
    # 覆盖其余所有字段（包括 commits 展示顺序、候选、限制等），用于核对报告是否被改动。
    body["contentSha256"] = _digest({key: value for key, value in body.items()
                                     if key not in ("generatedAt", "contentSha256")})
    return body


# 把报告字典写到磁盘：
#   report：analyze() 返回的报告对象；
#   output：JSON 输出路径（父目录不存在会自动创建）；
#   markdown：可选，同时写出人可读的 Markdown 报告路径。
# JSON 先写同目录临时文件 `.tmp` 再用 Path.replace 原子替换，避免进程中途失败
# 留下半截 JSON；Markdown 则是直接写入目标文件。
def write_report(report, output, markdown=None):
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    if markdown is not None:
        target = Path(markdown)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(markdown_report(report), encoding="utf-8")


# 将报告字典渲染为 Markdown 文本（供 CLI --markdown、PR 说明或人工审阅）。
# 内容依次为：范围与模型摘要、提交分数表、每个提交的解释/行级证据、静态候选、限制。
# 注意这里的行级证据最多只展示前 20 行；完整行列表保存在 JSON 报告里。
def markdown_report(report):
    lines = [
        "# 提交范围检查报告",
        "",
        f"- 基准：`{report['repository']['baseSha']}`",
        f"- 目标：`{report['repository']['headSha']}`",
        f"- 模型：{report['model']['name']} · 运行 `{report['model']['runId']}`",
        f"- 覆盖：{report['coverage']['commitsScored']}/{report['coverage']['commitsTotal']} 个提交",
        f"- 解释方法：{', '.join(item['name'] for item in report.get('methodDirectory', []))}",
        "",
        "## 提交分数",
        "",
        "| 提交 | 分数 | 新增行 | 删除行 | 文件数 | 标题 |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in report["commits"]:
        lines.append(f"| `{item['commitId'][:12]}` | {item['risk']:.4f} | {item['addedLines']} | "
                     f"{item['deletedLines']} | {item['files']} | {(item['subject'] or '')[:80]} |")
    lines += ["", "## 提交解释", ""]
    for commit in report["commits"]:
        lines.append(f"### `{commit['commitId'][:12]}`")
        lines.append("")
        # explanations 保存本次所有方法的结果（含 not-supported），逐条列出状态与摘要。
        for explanation in commit.get("explanations", []):
            unit = explanation.get("unit") or "unavailable"
            lines.append(
                f"- {explanation.get('method')} · {unit} · {explanation.get('status')}："
                f"{explanation.get('summary') or '不可用'}"
            )
        lines.append("")
        line_status = commit.get("lineEvidence") or {}
        if line_status.get("status") != "available":
            lines.append(f"- 行级研究证据不可用：{line_status.get('reason') or '未运行行级研究模型'}")
            lines.append("")
        elif line_status.get("lines"):
            for item in line_status["lines"][:20]:
                lines.append(
                    f"- `{item.get('path')}:{item.get('line')}` 研究排序分 "
                    f"{float(item.get('score') or 0.0):.6f}（非缺陷概率）："
                    f"{str(item.get('text') or '')[:80]}"
                )
            lines.append("")
    if report["candidates"]:
        lines += ["", "## 静态候选", ""]
        for item in report["candidates"]:
            lines.append(f"- `{item['path']}:{item['line']}` {item['ruleId']} · {item['message']}")
    lines += ["", "## 限制", ""] + [f"- {item}" for item in report["limitations"]]
    return "\n".join(lines) + "\n"
