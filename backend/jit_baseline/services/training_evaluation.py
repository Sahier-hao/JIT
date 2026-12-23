"""用验证集选择阈值，再基于冻结分数进行测试复核。"""

# 文件用途：
# 本文件实现“训练完成后”的阈值评估。先用验证集上保存的 101 档阈值预览
# 选出一个风险阈值，再读取训练时冻结的测试集标签与风险分数做复核，输出
# training-threshold-evaluation-v1 结构。
#
# 数据流：
# 1. 路由把“实验视图 view、客户端请求 request、训练产物根目录 artifact_root”
#    交给 evaluate_thresholds；
# 2. 校验所选训练任务属于同一实验、已完成、且数据版本与冻结分区成员一致；
# 3. 对每个任务用验证集阈值预览计算阈值和验证集分类计数；
# 4. 从产物目录读取 test-labels.json 与 reference-predictions.json，逐个核对
#    SHA-256 与冻结分区 ID 顺序；
# 5. 判断是否满足正式评估条件（成熟标签策略且测试集正负例齐全），组装结果。
#
# 基础薄弱读者注意：评估不会重新训练模型，也不会改模型产物；它只读取训练时
# 已经冻结并校验过的文件。任何产物缺失、哈希不一致或身份不一致都会直接报错。

import json
# json 用于解析产物目录中的 JSON 文件。
# 下面进入依赖导入区域；这些模块提供产物校验、错误类型、指标计算和分区摘要。

from ..artifacts import check_files
from ..data import BaselineError, sha256
from ..metrics import THRESHOLD, classification, classification_counts
from ..splits import membership_digest


# 从训练任务视图里取冻结分区成员摘要（splitPolicy.memberSha256）。
# 输入：task 为训练任务字典；输出：成员摘要字符串，缺失时返回 None。
# 用途：比较评估所选任务是否使用完全相同的训练/验证/测试分区成员。
def split_member_sha(task):
    return (task.get("splitPolicy") or {}).get("memberSha256")


# 校验一个比率参数。
# 输入：value 待校验值，label 用于错误提示的中文字段名；输出：原数值。
# 关键判断：只接受 int/float（bool 会被 type(...) 检查排除），且必须在 [0, 1]。
def _ratio(value, label):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise BaselineError("INPUT_INVALID", f"{label}须为 0 到 1 的数值")
    return value


# 解析客户端请求里的阈值选择策略。
# 输入：request 字典；输出：规范化后的 selection 字典。
# 支持三种策略：
# - fixed：直接给阈值，最多保留两位小数，以对齐 0.00~1.00 的 101 档网格；
# - target-recall：给定目标召回率，必须大于 0；
# - max-f1：在 101 档中挑选 F1 最大的阈值。
def _selection(request):
    strategy = request.get("strategy")
    if strategy == "fixed":
        threshold = _ratio(request.get("threshold"), "阈值")
        if round(threshold, 2) != threshold:
            raise BaselineError("INPUT_INVALID", "阈值最多保留两位小数")
        return {"strategy": strategy, "threshold": threshold}
    if strategy == "target-recall":
        target = _ratio(request.get("targetRecall"), "目标召回率")
        if target == 0:
            raise BaselineError("INPUT_INVALID", "目标召回率须大于 0")
        return {"strategy": strategy, "targetRecall": target}
    if strategy == "max-f1":
        return {"strategy": strategy}
    raise BaselineError("INPUT_INVALID", "请选择有效的阈值选择方式")


# 在单个任务的验证集阈值预览上计算“选中阈值”和对应混淆矩阵。
# 输入：task 训练任务字典；selection 已规范化的选择策略。
# 输出：(threshold 阈值小数, classification_counts 返回的验证集分类计数)。
# 关键数据结构：metricsByPartition.validation.thresholdPreview 内含
# positives/negatives 两个总数，以及长度必须为 101 的 truePositives/falsePositives 列表。
def _validation_point(task, selection):
    validation = (task.get("metricsByPartition") or {}).get("validation") or {}
    preview = validation.get("thresholdPreview")
    # 没有阈值预览就无法在验证集选阈值；正式训练（未注入自定义 runner）会写入该字段。
    if not isinstance(preview, dict):
        raise BaselineError("INPUT_INVALID", "所选模型未保存验证集阈值数据")
    positives, negatives = preview.get("positives"), preview.get("negatives")
    hits, errors = preview.get("truePositives"), preview.get("falsePositives")
    # 逐项检查计数类型、非负性、序列长度 101 以及每个位置的命中数不超过总数，
    # 防止损坏或伪造的预览数据进入指标计算。
    for count, series in ((positives, hits), (negatives, errors)):
        if (type(count) is not int or count < 0 or not isinstance(series, list)
                or len(series) != 101 or any(type(n) is not int or not 0 <= n <= count for n in series)):
            raise BaselineError("INPUT_INVALID", "验证集阈值数据无效")
    strategy = selection["strategy"]
    if strategy == "fixed":
        # 把 0.00~1.00 的阈值映射为 0~100 的整数档位，避免浮点误差。
        tick = round(selection["threshold"] * 100)
    else:
        # max-f1 与 target-recall 都依赖验证集中存在正例，否则无法计算召回率。
        if not positives:
            raise BaselineError("INPUT_INVALID", "验证集没有正例，无法按 F1 或目标召回率选阈值")
        if strategy == "max-f1":
            # F1 = 2*TP / (正例总数 + TP + FP)；最大值平局时优先误报更少，再取更小阈值。
            tick = max(range(101), key=lambda i: (2 * hits[i] / (positives + hits[i] + errors[i]), -errors[i], i))
        else:
            # 先筛出满足 召回率=TP/正例总数 >= targetRecall 的档位；
            # 再在合格档位里选误报最少、命中最多、阈值更小的那个。
            eligible = [i for i in range(101) if hits[i] / positives >= selection["targetRecall"]]
            if not eligible:
                raise BaselineError("INPUT_INVALID", "验证集未达到目标召回率")
            tick = max(eligible, key=lambda i: (-errors[i], hits[i], i))
    # 该档位下的 TP/FP 作为验证集“阈值选择”的复核记录随响应一起返回。
    tp, fp = hits[tick], errors[tick]
    return tick / 100, classification_counts(tp, fp, negatives - fp, positives - tp)


# 读取并校验训练产物中的一个 JSON 核心文件。
# 输入：directory 产物目录 Path；hashes 文件名到期望 SHA-256 的映射；name 文件名。
# 输出：解析后的 JSON 对象。
# 错误映射：读取失败 ARTIFACT_UNAVAILABLE；摘要不一致 INTEGRITY_ERROR；JSON 格式坏 ARTIFACT_INVALID。
def _verified_json(directory, hashes, name):
    try:
        blob = (directory / name).read_bytes()
    except OSError as exc:
        raise BaselineError("ARTIFACT_UNAVAILABLE", f"无法读取测试产物：{name}") from exc
    if sha256(blob) != hashes.get(name):
        raise BaselineError("INTEGRITY_ERROR", f"测试产物校验失败：{name}")
    try:
        return json.loads(blob)
    except ValueError as exc:
        raise BaselineError("ARTIFACT_INVALID", f"测试产物格式无效：{name}") from exc


# 读取所选任务对应的“冻结测试集”标签与风险分数。
# 输入：task 训练任务字典；artifact_root 训练产物根目录。
# 输出：(labels 标签列表, risks 风险分数列表)，二者顺序与冻结测试集 ID 顺序一致。
# 关键判断：
# - 任务必须记录 artifactKey 与 artifactRunId；
# - 产物目录必须直接位于 artifact_root 下，防止路径穿越读取其他文件；
# - 产物清单 runId、数据清单 SHA-256、分区成员摘要都必须与任务记录一致；
# - split/test-labels/reference-predictions 三个文件的 ID 列表必须完全相同。
def _frozen_test(task, artifact_root):
    key = task.get("artifactKey")
    if not key or not task.get("artifactRunId"):
        raise BaselineError("ARTIFACT_UNAVAILABLE", "所选模型缺少冻结测试产物")
    directory = (artifact_root / key).resolve()
    # 只允许 artifact_root 的直接子目录，拒绝 ../ 或嵌套路径。
    if directory.parent != artifact_root:
        raise BaselineError("ARTIFACT_INVALID", "测试产物路径无效")
    # check_files 会校验产物清单声明的核心文件，返回 manifest（内含 config）。
    manifest = check_files(directory, ())
    config = manifest["config"]
    if (manifest["runId"] != task["artifactRunId"]
            or (config.get("datasetManifest") or {}).get("sha256") != task["manifestSha256"]):
        raise BaselineError("ARTIFACT_INVALID", "测试产物与训练运行身份不一致")
    # coreFiles 记录了训练时冻结的 split.json / test-labels.json / reference-predictions.json。
    files = config["coreFiles"]
    partitions = _verified_json(directory, files, "split.json")["partitions"]
    labels = _verified_json(directory, files, "test-labels.json")
    scores = _verified_json(directory, files, "reference-predictions.json")
    ids = partitions["test"]["ids"]
    # 三重一致性检查：分区内容摘要，以及标签/分数记录顺序必须逐一匹配测试集 ID。
    if (membership_digest(partitions) != split_member_sha(task)
            or [row["id"] for row in labels] != ids or [row["id"] for row in scores] != ids):
        raise BaselineError("ARTIFACT_INVALID", "测试产物与冻结分区成员不一致")
    return [row["label"] for row in labels], [row["risk"] for row in scores]


# 阈值评估入口：校验请求、选定阈值、读取冻结测试产物并生成评估结果。
# 输入：
# - view：实验视图（experimentId、datasetVersion、manifestSha256、tasks 列表）；
# - request：{'taskIds': [1~2 个不同任务 ID], 'strategy': ..., 'threshold' 或 'targetRecall'}；
# - artifact_root：训练产物根目录。
# 输出：training-threshold-evaluation-v1 字典，methods 中每个任务对应一条评估记录。
# 关键判断：所选任务必须全部 succeeded、数据版本一致、冻结分区成员一致；
# 测试集评估标记为 formal 需要标签成熟策略已完整记录且测试集正负例都存在。
def evaluate_thresholds(view, request, artifact_root):
    task_ids = request.get("taskIds")
    # 只允许选择 1 或 2 个不同任务；类型与重复检查避免异常查询和重复比较。
    if (not isinstance(task_ids, list) or not 1 <= len(task_ids) <= 2
            or any(not isinstance(key, str) for key in task_ids)
            or len(set(task_ids)) != len(task_ids)):
        raise BaselineError("INPUT_INVALID", "请选择一个或两个不同的训练结果")
    selection = _selection(request)
    successful = {task["taskId"]: task for task in view["tasks"] if task["status"] == "succeeded"}
    if any(key not in successful for key in task_ids):
        raise BaselineError("INPUT_INVALID", "请选择同一实验中已完成的训练结果")
    tasks = [successful[key] for key in task_ids]
    members = split_member_sha(tasks[0])
    # 多个方法只有在同一数据清单、同一冻结分区成员上才允许比较阈值结果。
    if not members or any(split_member_sha(task) != members
                          or task["manifestSha256"] != view["manifestSha256"] for task in tasks):
        raise BaselineError("INPUT_INVALID", "所选模型的冻结分区成员或数据版本不一致")
    # 先在验证集上为每个任务选阈值并得到验证集指标。
    points = [_validation_point(task, selection) for task in tasks]
    methods = []
    for task, (threshold, validation) in zip(tasks, points, strict=True):
        # 再读取该任务训练时冻结的测试集标签和分数。
        labels, risks = _frozen_test(task, artifact_root)
        positives = sum(labels)
        negatives = len(labels) - positives
        # 成熟标签策略检查：只有明确请求 mature-only、实际生效策略为已记录策略、
        # 且发布资格 releaseEligible 为 True 时，才允许生成“正式”测试评估。
        maturity = task.get("maturity") or {}
        status_counts = maturity.get("statusCounts") or {}
        effective_policy = maturity.get("effectivePolicy")
        mature_policy = (
            maturity.get("requestedPolicy") == "mature-only"
            and effective_policy in ("mature-only", "mature-observed-v1", "recorded-maturity-v1")
            and maturity.get("releaseEligible") is True
        )
        unavailable_reason = None
        if not mature_policy:
            unavailable_reason = "训练使用了未成熟或成熟状态未记录的标签，不能生成正式测试评估"
        elif positives == 0 or negatives == 0:
            unavailable_reason = "测试分区缺少可靠正例或可靠负例，不能生成正式指标"
        formal = unavailable_reason is None
        # 拼接每个任务的完整评估记录：验证集选阈值结果 + 测试集指标 +
        # 默认阈值 0.5 下的对照指标 + 是否正式可用的说明与标签排除计数。
        methods.append({
            "taskId": task["taskId"],
            "artifactRunId": task["artifactRunId"],
            "runId": task.get("runId"),
            "modelId": task.get("modelId"),
            "method": task["method"],
            "threshold": threshold,
            "validation": validation,
            # 用验证集选出的阈值在冻结测试集上重新判定：risk >= threshold 视为预测为正。
            "test": classification(labels, [risk >= threshold for risk in risks]),
            "defaultThreshold": THRESHOLD,
            # 默认阈值 0.5 的测试集结果作为对照，便于读者理解选阈值带来的变化。
            "defaultTest": classification(labels, [risk >= THRESHOLD for risk in risks]),
            # evaluation 描述本次测试复核的身份与可用性：产物来源是 training，
            # 不是重新训练；不可正式评估时 mode=exploratory 并注明原因。
            "evaluation": {
                "format": "model-evaluation-v1",
                "source": "training",
                "mode": "formal" if formal else "exploratory",
                "formalAvailable": formal,
                "formalUnavailableReason": unavailable_reason,
                "partition": {
                    "kind": "test",
                    "memberSha256": members,
                    "labelSnapshot": True,
                },
                # labelPolicy 明确测试评估纳入了哪些标签、排除了多少未成熟/未知标签，
                # 避免把“未观察完的提交”误当成干净负例。
                "labelPolicy": {
                    "version": "mature-binary-v1",
                    "included": ["positive", "unobserved"],
                    "excludedCounts": {
                        "immature": int(maturity.get("excludedImmature")
                                        or status_counts.get("immature", 0)),
                        "unknown": int(maturity.get("excludedUnknown")
                                       or status_counts.get("unknown", 0)),
                        "unrecorded": status_counts.get("unrecorded", 0),
                    },
                },
                # sampleCounts 记录测试分区实际参与计算的样本数与正负例数量。
                "sampleCounts": {
                    "included": len(labels),
                    "positives": positives,
                    "negatives": negatives,
                    "excluded": int(maturity.get("excludedImmature") or 0),
                },
            },
        })
    # 顶层响应绑定实验、数据版本、数据清单摘要和冻结分区成员摘要，
    # 前端可据此确认多个任务确实在同一数据身份下比较。
    return {
        "format": "training-threshold-evaluation-v1",
        "experimentId": view["experimentId"],
        "datasetVersion": view["datasetVersion"],
        "manifestSha256": view["manifestSha256"],
        "splitMemberSha256": members,
        "selection": selection,
        "methods": methods,
    }
