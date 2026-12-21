"""Shared collection-to-registration primitives for analysis and dataset builds."""

# 文件用途：
# 项目分支分析（sync）与数据集构建任务（dataset_builds）共用的“采集结果落盘并登记”逻辑。
# 它把采集器返回的原始 CSV、逐提交标签状态旁车、可选文本旁车、缺陷类型旁车写入磁盘，
# 生成 manifest 登记到数据集目录，并返回可供训练的成员列表与准入视图。
#
# 数据流：
# collected（采集器输出）-> parse_source 解析 CSV -> 生成版本号与目录
# -> 写入各类旁车文件（按内容 SHA-256 命名，防覆盖）
# -> admission.declaration 生成标签观察声明
# -> store.publish_unique 登记 manifest 与导入目录库
# -> admission.evaluate 评估标签成熟准入 -> 返回 trainable 列表。
#
# 账户隔离说明：
# 本文件不处理用户账户与权限；版本归属（dataset_owner）由调用方在登记成功后写入：
# - 数据集构建任务由 dataset_builds._run 在“新建版本”时绑定 owner_user_id；
# - 分析流程由同步服务按其上下文处理。
# source_id / source_key 只记录来源任务（sourceSyncId 或 sourceBuildId），不作为权限凭据。

import hashlib
# hashlib 用于计算旁车文件 SHA-256 摘要，作为旁车文件名的一部分并写入 manifest。
# 下面导入准入评估、采集工具、存储、错误类型、数据集登记与缺陷类型规则。
from pathlib import Path

from .. import admission, collect, store
from ..config import BACKEND
from ..data import BaselineError, parse_source
from ..datasets import DATASETS, manifest_relative
from ..ml import defect_types as defect_type_rules


def persist_collected_dataset(storage, dataset_root, *, repository_url, since, until,
                              collected, usage, source_id):
    """Persist one collected branch/PR snapshot without training or scoring.

    写入原始 CSV、逐提交标签状态旁车与观察声明；返回可进入成熟训练的成员，
    调用方不能把评分覆盖数当作训练样本数。
    """
    # 输入参数说明：
    # - storage：目录库存储对象，后续导入 CSV 记录到数据库；
    # - dataset_root：数据集登记根目录，None 时使用默认 DATASETS；
    # - repository_url/since/until：仓库地址与采集时间窗口，用于派生数据集名与 cohort；
    # - collected：采集器返回的字典，主要字段有 blob（CSV 字节）、status/statusEntries
    #   （逐提交标签状态）、observation（观察窗口声明）、collection（仓库与采集信息）、
    #   可选 text/textPayload（文本旁车）与 defectTypes（缺陷类型旁车）；
    # - usage：用途（branch/pr/import 等），决定来源键名 sourceSyncId 还是 sourceBuildId；
    # - source_id：触发本次落盘的同步/构建任务 ID。
    # 返回值：
    # (manifest_path 绝对路径, version 数据集版本号, trainable 可训练成员列表,
    #  created 是否新建版本, admission_view 准入视图)。
    schema = collect.SCHEMA_NAME
    # 数据集名称由 schema 与仓库名派生；cohort 由采集时间窗口生成。
    dataset = f"{schema}-{collect.dataset_name(repository_url)}"
    cohort = collect.cohort(since, until)
    parsed, _ = parse_source(collected["blob"], schema, cohort)
    # 没有任何可纳入记录时直接拒绝，避免登记空版本。
    if not parsed:
        raise BaselineError("DATASET_INVALID", "采集结果没有可纳入的记录；请确认分支存在且仓库可读")
    # 版本号取实际记录中最早和最晚日期（YYYY-MM-DD），保证同一批数据得到同一版本名。
    days = [record["time"][:10] for record in parsed]
    version = f"{dataset}-{min(days)}_{max(days)}"
    root = Path(dataset_root) if dataset_root is not None else DATASETS
    # 每个数据集一个子目录，防止不同数据集的文件混放。
    room = root / dataset
    try:
        room.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", "数据集目录不可写，请检查存储权限") from exc

    # 来源键：分析同步(branch/pr)记录 sourceSyncId，数据集构建记录 sourceBuildId。
    source_key = "sourceSyncId" if usage in ("branch", "pr") else "sourceBuildId"
    status_entries = collected.get("status") or collected.get("statusEntries")
    observation = collected.get("observation")
    # 关键分支：旧采集结果没有“逐提交状态 + 观察窗口声明”。
    # 这类结果只能登记为历史遗留协议版本（可审计、可评分），不能进入新的训练。
    if status_entries is None or observation is None:
        # 没有观察事实的采集结果只能登记为历史协议版本：可审计、可评分，
        # 但不能进入新训练或完整可信评价。
        legacy_defect_meta = _persist_defect_types(room, dataset, collected)
        registered = store.publish_unique(
            room, dataset, version, collected["blob"], schema=schema, cohort=cohort,
            root=root,
            extra={"collection": collected["collection"], "usage": usage, source_key: source_id,
                   **({"defectTypesFile": legacy_defect_meta} if legacy_defect_meta else {})},
            provenance={"publisher": "collected",
                        "revision": (collected["collection"].get("repository") or {}).get("head")
                        or "0" * 40,
                        "url": repository_url,
                        "citation": "由仓库采集生成（未记录观察窗口的历史版本）"},
            after=lambda entry, csv: store.import_dataset(csv, _absolute(entry["path"]), storage),
        )
        manifest_path = _absolute(registered["path"])
        view = {"protocol": admission.LEGACY_PROTOCOL, "policy": admission.LEGACY_PROTOCOL,
                "available": False, "restricted": True,
                "reason": {"code": "LABEL_OBSERVATION_UNKNOWN",
                           "message": "采集结果没有观察窗口事实，不能进入新训练；请按当前采集器重建"},
                "counts": {"originalRecords": len(parsed), "eligibleRecords": 0,
                           "excludedImmature": 0, "excludedUnknown": len(parsed),
                           "positivesOriginal": sum(record["label"] for record in parsed),
                           "positivesEligible": 0}}
        return (manifest_path, registered["version"], [], bool(registered.get("created")), view)

    # 写入“逐提交标签状态”旁车（JSONL），文件名包含内容摘要前 16 位。
    # 若同名文件已存在但内容不同，说明摘要碰撞或目录被篡改，拒绝覆盖并报 DATASET_EXISTS。
    status_bytes = admission.status_bytes(status_entries)
    status_digest = hashlib.sha256(status_bytes).hexdigest()
    status_path = room / f"{dataset}-label-status-{status_digest[:16]}.jsonl"
    if status_path.exists():
        if status_path.read_bytes() != status_bytes:
            raise BaselineError("DATASET_EXISTS", "逐提交状态旁车已存在且内容不同，不覆盖")
    else:
        # 先写临时文件再原子替换：避免进程中断留下半截旁车文件。
        temporary = status_path.with_name(status_path.name + ".tmp")
        temporary.write_bytes(status_bytes)
        temporary.replace(status_path)
    status_meta = {"path": manifest_relative(status_path), "sha256": status_digest,
                   "records": len(status_entries), "rule": admission.STATUS_RULE}
    # 记录本次观察声明：标签规则、采样/观察窗口、观察截止时间、成熟天数、历史状态、覆盖率。
    labeling = admission.declaration(
        label_rule=observation["labelRule"], sample_window=observation["sampleWindow"],
        observation_window=observation["observationWindow"],
        observed_through=observation["observedThrough"],
        maturity_days=observation["maturityDays"], revision=observation["revision"],
        revision_epoch=observation["revisionEpoch"], history_status=observation["historyStatus"],
        coverage=observation["coverage"], entries=status_entries, status_file=status_meta,
        requested_through=observation.get("requestedThrough"))

    # 再次确定来源键，保证与上面 legacy 路径保持同一命名约定。
    source_key = "sourceSyncId" if usage in ("branch", "pr") else "sourceBuildId"

    # 可选“文本旁车”：保存提交信息/代码等文本内容（JSONL 字节）。
    # 同样做类型校验、内容摘要命名、冲突拒绝与临时文件原子替换。
    text_meta = collected.get("text")
    text_payload = collected.get("textPayload")
    if text_payload is not None:
        if not isinstance(text_payload, (bytes, bytearray)):
            raise BaselineError("DATASET_INVALID", "文本旁车内容不是字节")
        text_bytes = bytes(text_payload)
        text_digest = hashlib.sha256(text_bytes).hexdigest()
        text_path = room / f"{dataset}-text-{text_digest[:16]}.jsonl"
        if text_path.exists():
            if text_path.read_bytes() != text_bytes:
                raise BaselineError("DATASET_EXISTS", "文本旁车已存在且内容不同，不覆盖")
        else:
            temporary = text_path.with_name(text_path.name + ".tmp")
            temporary.write_bytes(text_bytes)
            temporary.replace(text_path)
        text_meta = dict(text_meta or {},
                         path=manifest_relative(text_path), sha256=text_digest,
                         bytes=len(text_bytes))

    # 可选缺陷类型旁车；无记录时返回 None，不写入 manifest 字段。
    defect_meta = _persist_defect_types(room, dataset, collected)

    # store.publish_unique 在登记 manifest 之后执行的钩子：把 CSV 导入目录库。
    def import_after(entry, csv):
        return store.import_dataset(csv, _absolute(entry["path"]), storage)

    # 登记数据集版本：写入 manifest，附带归集信息、标签声明、旁车元数据与来源用途；
    # publish_unique 通过“版本唯一”语义避免同名版本被重复覆盖，
    # published 结果里的 created 标记本次是否新建（复用已有版本时为 False）。
    registered = store.publish_unique(
        room, dataset, version, collected["blob"], schema=schema, cohort=cohort,
        root=root, identity=labeling["identity"],
        extra={
            "collection": collected["collection"],
            "labeling": labeling,
            "labelStatusFile": status_meta,
            "usage": usage,
            source_key: source_id,
            **({"text": text_meta} if text_meta else {}),
            **({"defectTypesFile": defect_meta} if defect_meta else {}),
        },
        provenance={
            "publisher": "collected",
            "revision": collected["collection"]["repository"]["head"],
            "url": repository_url,
            "citation": "由仓库采集生成（完整 SZZ）",
        },
        after=import_after,
    )
    manifest_path = _absolute(registered["path"])
    # 用标签观察声明重新做准入评估：
    # available=False（观察不完整/证据截断/标签不满足成熟策略）时版本仍可登记与审计，
    # 但 trainable 为空列表，不能用于新的训练。
    evaluate_manifest = {"schemaName": schema, "collection": collected["collection"],
                         "labeling": labeling}
    evaluated = admission.evaluate(evaluate_manifest, parsed)
    if not evaluated["available"]:
        # 观察不完整或证据截断的版本可以登记与审计，但不能进入新训练。
        trainable = []
    else:
        trainable = evaluated["eligible"]
    return (manifest_path, registered["version"], trainable,
            bool(registered.get("created")), admission.view(evaluated))


# 把 manifest 路径解析成绝对路径：已绝对则原样返回，否则相对 BACKEND 根目录解析。
# 输入：value 路径字符串/Path；输出：Path。
def dataset_manifest_path(value):
    path = Path(value)
    return path if path.is_absolute() else BACKEND / path


# 写入缺陷类型旁车文件（JSONL）。
# 输入：room 数据集目录；dataset 数据集目录名前缀；collected 采集结果（含 defectTypes）。
# 输出：None（没有记录）或 manifest 旁车元数据字典 {path, sha256, records, rule}。
# 关键判断：按内容摘要命名，同名文件内容不同则 DATASET_EXISTS 拒绝覆盖。
def _persist_defect_types(room, dataset, collected):
    """Write the defect-type sidecar beside the dataset; return its manifest entry."""
    records = collected.get("defectTypes") or []
    if not records:
        return None
    payload = collect._jsonl_bytes(records)
    digest = hashlib.sha256(payload).hexdigest()
    target = room / f"{dataset}-defect-types-{digest[:16]}.jsonl"
    if target.exists():
        if target.read_bytes() != payload:
            raise BaselineError("DATASET_EXISTS", "缺陷类型旁车已存在且内容不同，不覆盖")
    else:
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_bytes(payload)
        temporary.replace(target)
    return {"path": manifest_relative(target), "sha256": digest,
            "records": len(records),
            "rule": defect_type_rules.rule_of(records) or defect_type_rules.RULE}


# 把 manifest 路径转换为相对仓库后端的可移植路径，写入 manifest 时避免本机绝对路径。
def public_manifest_path(path):
    return manifest_relative(path)


# 内部工具：把相对路径按仓库后端根目录解析为绝对路径。
def _absolute(path):
    path = Path(path)
    return path if path.is_absolute() else BACKEND / path
