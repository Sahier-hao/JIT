"""Auditable fixed runs and a read-only, label-free inference snapshot."""
import json
import platform
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import joblib
import numpy as np
from sklearn.pipeline import Pipeline

from .. import trends

from .algorithms import (DEFAULT_ALGORITHM, PARAMETER_CONTRACT, get_algorithm,
                         model_descriptor, params_display, resolve_params,
                         validate_declared_params)
from ..config import BACKEND, BASE_URL, COHORT, LIMITATIONS, REVISION, SOURCES, THRESHOLD
from ..core.source_fingerprint import source_hashes
from . import admission

from ..data import BaselineError, parse_source, published_cost_scale, review_cost, sha256, verified_bytes
from .datasets import load_manifest, manifest_relative
from .label_maturity import apply_label_maturity, resolve_policy, status_counts
from .metrics import DEFAULT_METRIC_SET, declared_metric_set, evaluate
from .model import apply_class_policy, feature_matrix, fit_model, predict_risks
from ..schemas import DEFAULT_SCHEMA, KAMEI_2013_SCHEMA, get_schema, resolve
from .splits import DEFAULT_PRESET, resolve_preset, rule_text, split_records

DEFAULT_RUN = BACKEND / "artifacts/baseline"
PARTITION_DIAGNOSTICS_VERSION = "partition-diagnostics-v1"
PARTITIONS = ("train", "validation", "test")
CORE_FILES = ("source.json", "split.json", "test-input.json", "test-labels.json", "model.joblib", "reference-predictions.json", "metrics.json")
SERVICE_FILES = ("source.json", "split.json", "test-input.json", "model.joblib", "metrics.json", "summary.json")
TRAINING_CODE = {
    "config.py": "jit_baseline.core.config",
    "data.py": "jit_baseline.data",
    "model.py": "jit_baseline.ml.model",
    "metrics.py": "jit_baseline.ml.metrics",
    "artifacts.py": "jit_baseline.ml.artifacts",
    "schemas.py": "jit_baseline.core.schemas",
    "algorithms.py": "jit_baseline.ml.algorithms",
    "errors.py": "jit_baseline.core.errors",
    "deep.py": "jit_baseline.ml.deep",
    "trends.py": "jit_baseline.services.trends",
    "splits.py": "jit_baseline.ml.splits",
    "label_maturity.py": "jit_baseline.ml.label_maturity",
}
KAMEI14_FIELDS = ("ns", "nd", "nf", "entropy", "la", "ld", "lt", "fix",
                  "ndev", "age", "nuc", "exp", "rexp", "sexp")
# 每个运行都记录的基础依赖；方法可在其声明里追加自己需要的包（PDB-11）。
BASE_PACKAGES = ("numpy", "scipy", "scikit-learn", "joblib", "threadpoolctl", "fastapi", "uvicorn")


def identity(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))


def write_json(path, obj):
    payload = json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n"
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise BaselineError("ARTIFACT_UNAVAILABLE", f"产物不可用：{Path(path).name}") from exc
    except (ValueError, UnicodeError) as exc:
        raise BaselineError("ARTIFACT_INVALID", f"产物格式无效：{Path(path).name}") from exc


def environment(requires=()):
    """运行记录的环境：基础包加该方法声明的依赖（PDB-11）。

    声明的依赖在本机取不到版本时在此给出可定位的领域错误：既不抛出未归类的
    `PackageNotFoundError`，也不把缺失的依赖从记录里省略——省略会让声明与
    实际的运行条件不符，而"运行可追踪"要求声明与事实一致。
    """
    packages = dict.fromkeys((*BASE_PACKAGES, *requires))
    recorded = {}
    for name in packages:
        try:
            recorded[name] = version(name)
        except PackageNotFoundError:
            raise BaselineError("ARTIFACT_INVALID", f"方法声明的依赖未安装：{name}") from None
    return {"python": platform.python_version(), "platform": platform.platform(),
            "packages": recorded}


def environment_matches_this_machine(recorded):
    """该运行是否产生于与本机相同的平台与 Python。

    这只用于**分类**该运行是本机产生还是外部产生，不再作为准入条件：
    跨机器时平台与本机不同是常态，不是失败理由（PDB-16）。
    """
    return (recorded.get("python") == platform.python_version()
            and recorded.get("platform") == platform.platform())


def check_environment(recorded, *, local=None):
    """校验收录的环境声明（PDB-11／PDB-16）。

    结构与取值永远校验。**仅当该运行产生于本机环境时**，才要求它声明的依赖在
    本机以相同版本被满足；外部产生的运行不以此为准入条件——本机满不满足它的
    训练环境，与本机能否加载并重算它无关，后者由加载与重算把关（PDB-17／PDB-18）。
    这样新增依赖（如深度框架）不会作废既有运行，也不会把跨机器产物挡在门外。
    """
    if not isinstance(recorded, dict) or set(recorded) != {"python", "platform", "packages"}:
        raise BaselineError("ARTIFACT_INVALID", "环境声明结构不完整")
    packages = recorded["packages"]
    if not isinstance(packages, dict) or not packages:
        raise BaselineError("ARTIFACT_INVALID", "依赖声明缺失")
    for name in sorted(packages):
        expected = packages[name]
        if not isinstance(expected, str) or not expected:
            raise BaselineError("ARTIFACT_INVALID", f"依赖声明无效：{name}")
    if local is None:
        local = environment_matches_this_machine(recorded)
    if not local:
        return
    for name in sorted(packages):
        expected = packages[name]
        try:
            actual = version(name)
        except PackageNotFoundError:
            raise BaselineError("ARTIFACT_INVALID", f"声明的依赖未安装：{name}") from None
        if actual != expected:
            raise BaselineError("ARTIFACT_INVALID", f"依赖版本不符：{name}（声明 {expected}，当前 {actual}）")


def run_origin(manifest):
    """该运行是本机产生还是外部产生（PDB-19）。

    只依赖产物自身声明的产出环境与本机的比较，不依赖任何本机既存的运行目录或
    某个人本地的状态，因此任一席位在任一台机器上得到一致结论（PDB-15 第四场景）。
    这是校验方的判定，不写回产物：产物只声明它自己的产出环境。
    """
    config = manifest["config"]
    recorded = config.get("trainingEnvironment") or config.get("environment")
    return "local" if environment_matches_this_machine(recorded) else "external"


def feature_schema(schema):
    """摘要里的特征来源说明：已提供与未提供字段及原因（FSV-01、CRR-13）。"""
    return {"name": schema.name,
            "inModel": list(schema.in_model_names()),
            "unavailable": [{"name": field.name, "reason": field.reason} for field in schema.unavailable()]}


def limitations(schema):
    """按当前 schema 生成局限说明，第一项如实列出未提供字段。"""
    fields = "、".join(schema.in_model_names())
    gaps = schema.unavailable()
    complete = set(KAMEI14_FIELDS) <= set(schema.in_model_names())
    if gaps:
        first = (f"特征为具名 schema {schema.name}，入模 {len(schema.in_model_names())} 项（{fields}）；"
                 + "未提供：" + "；".join(f"{field.name}（{field.reason}）" for field in gaps)
                 + "。预测解释由服务端按遮挡法实时计算，不在此产物内冻结。")
    elif schema.semantic_only:
        first = (f"特征为具名 schema {schema.name}，模型仅入模 {schema.semantic_dim()} 维语义表示；"
                 + "声明的 14 项 Kamei 专家字段仅用于数据完整性，未进入本模型。"
                 + "预测解释由服务端按遮挡法实时计算，不在此产物内冻结。")
    elif schema.semantic:
        first = (f"特征为具名 schema {schema.name}，Kamei14 专家字段完整；"
                 + f"模型另入模 {schema.semantic_dim()} 维语义表示。"
                 + "预测解释由服务端按遮挡法实时计算，不在此产物内冻结。")
    elif not complete:
        first = (f"特征为具名 schema {schema.name}（{fields}），尚非完整 Kamei14；"
                 + "预测解释由服务端按遮挡法实时计算，不在此产物内冻结。")
    else:
        first = (f"特征为具名 schema {schema.name}（{fields}），Kamei14 专家字段完整；"
                 + "预测解释由服务端按遮挡法实时计算，不在此产物内冻结。")
    return [first, *LIMITATIONS]


def partition_diagnostics(pipeline, split, schema, metric_set, validation_callback=None):
    """按原始唯一分区成员评价；训练采样副本不进入分母。"""
    result = {}
    for name in PARTITIONS:
        records = split[name]
        risks = predict_risks(pipeline, records, schema)
        result[name] = evaluate(records, risks, metric_set)
        if name == "validation" and validation_callback is not None:
            validation_callback(records, risks)
    return result


def data_scale(summary_split, schema, *, total_records, trainable_records):
    return {
        "records": total_records,
        "trainableRecords": trainable_records,
        "featureWidth": schema.input_width(),
        "expertFeatureWidth": len(schema.in_model_names()),
        "semanticFeatureWidth": schema.semantic_dim() if schema.semantic else 0,
        "partitions": {
            name: {
                "records": summary_split[name]["count"],
                "positives": summary_split[name]["positiveCount"],
                "negatives": summary_split[name]["count"] - summary_split[name]["positiveCount"],
            }
            for name in PARTITIONS
        },
    }


def training_performance(duration_seconds, split):
    duration = max(float(duration_seconds), 0.0)
    records = len(split["train"])
    return {
        "durationSeconds": duration,
        "trainingRecords": records,
        "recordsPerSecond": round(records / duration, 6) if duration > 0 else None,
    }


def _label_admission(dataset, records, maturity_policy, *,
                     allow_legacy=False, allow_restricted=False):
    """Apply the shared admission contract while retaining recorded-v2 datasets."""
    input_count = len(records)
    dataset = dataset or {}
    collection = dataset.get("collection") or {}
    source_projects = dataset.get("sourceProjects") or collection.get("sourceProjects") or []
    if (collection.get("kind") == "pooled-release-baseline" and source_projects
            and all((project.get("maturity") or {}).get("releaseEligible") is True
                    for project in source_projects)):
        first = source_projects[0]["maturity"]
        counts = {
            "originalRecords": input_count,
            "eligibleRecords": input_count,
            "excludedImmature": 0,
            "excludedUnknown": 0,
            "positivesOriginal": sum(record["label"] for record in records),
            "positivesEligible": sum(record["label"] for record in records),
        }
        maturity = {
            "requestedPolicy": resolve_policy(maturity_policy),
            "effectivePolicy": "mature-only",
            "releaseEligible": True,
            "inputRecords": input_count,
            "excludedImmature": 0,
            "statusCounts": status_counts(records),
            "observedThroughEpoch": first.get("observedThroughEpoch"),
            "maturityDays": first.get("maturityDays"),
        }
        evaluated = {
            "protocol": "recorded-maturity-v1",
            "policy": "recorded-maturity-v1",
            "available": True,
            "restricted": False,
            "reason": None,
            "observedThrough": maturity["observedThroughEpoch"],
            "observedThroughIso": None,
            "maturityDays": maturity["maturityDays"],
            "sampleWindow": collection.get("window"),
            "observationWindow": None,
            "revision": dataset.get("revision"),
            "revisionEpoch": None,
            "historyStatus": None,
            "coverage": None,
            "counts": counts,
            "identity": None,
            "statusFile": None,
        }
        return records, maturity, evaluated
    declared = (dataset or {}).get("labeling") or {}
    if declared.get("protocol"):
        evaluated = admission.evaluate(
            dataset, records, allow_legacy=allow_legacy,
            allow_restricted=allow_restricted,
        )
        if not evaluated["available"]:
            reason = evaluated["reason"]
            raise BaselineError(reason["code"], reason["message"])
        eligible = evaluated["eligible"]
        counts = evaluated["counts"]
        maturity = {
            "requestedPolicy": resolve_policy(maturity_policy),
            "effectivePolicy": evaluated["policy"],
            "releaseEligible": not evaluated.get("restricted", False),
            "inputRecords": input_count,
            "excludedImmature": counts["excludedImmature"],
            "excludedUnknown": counts["excludedUnknown"],
            "statusCounts": status_counts(records),
            "observedThroughEpoch": evaluated.get("observedThrough"),
            "maturityDays": evaluated.get("maturityDays"),
        }
        return eligible, maturity, evaluated

    recorded = any(record.get("labelStatus", "unrecorded") != "unrecorded"
                   for record in records)
    if dataset is not None and admission.is_szz(dataset) and recorded:
        eligible, maturity = apply_label_maturity(records, maturity_policy)
        counts = {
            "originalRecords": maturity["inputRecords"],
            "eligibleRecords": len(eligible),
            "excludedImmature": maturity["excludedImmature"],
            "excludedUnknown": 0,
            "positivesOriginal": sum(record["label"] for record in records),
            "positivesEligible": sum(record["label"] for record in eligible),
        }
        evaluated = {
            "protocol": "recorded-maturity-v1",
            "policy": "recorded-maturity-v1",
            "available": True,
            "restricted": not maturity["releaseEligible"],
            "reason": None,
            "observedThrough": maturity["observedThroughEpoch"],
            "observedThroughIso": None,
            "maturityDays": maturity["maturityDays"],
            "sampleWindow": None,
            "observationWindow": None,
            "revision": (dataset or {}).get("revision"),
            "revisionEpoch": None,
            "historyStatus": None,
            "coverage": None,
            "counts": counts,
            "identity": None,
            "statusFile": None,
        }
        return eligible, maturity, evaluated

    evaluated = admission.evaluate(
        dataset or {}, records, allow_legacy=allow_legacy,
        allow_restricted=allow_restricted,
    )
    if not evaluated["available"]:
        reason = evaluated["reason"]
        raise BaselineError(reason["code"], reason["message"])
    maturity = {
        "requestedPolicy": resolve_policy(maturity_policy),
        "effectivePolicy": evaluated["policy"],
        "releaseEligible": (evaluated["policy"] != admission.PUBLISHER_PROTOCOL
                            and not evaluated.get("restricted", False)),
        "inputRecords": input_count,
        "excludedImmature": evaluated["counts"]["excludedImmature"],
        "excludedUnknown": evaluated["counts"]["excludedUnknown"],
        "statusCounts": status_counts(records),
        "observedThroughEpoch": evaluated.get("observedThrough"),
        "maturityDays": evaluated.get("maturityDays"),
    }
    return evaluated["eligible"], maturity, evaluated


def build_run(source_dir, output, schema=None, algorithm=None, metric_set=None, dataset_manifest=None,
              holdout=None, embedding_dir=None, model_name=None, class_policy=None,
              split_preset=None, maturity_policy=None, split_override=None, params=None,
              allow_legacy_labels=False,
              allow_restricted_labels=False, history_callback=None, validation_callback=None):
    """跑一次冻结复现；`dataset_manifest` 指定描述文件时改读该数据集而不是 OpenStack 快照。

    `holdout` 给出 epoch 截止时间时，只把 `epoch < holdout` 的记录用于时间切分、训练与
    评估，质量统计与文件校验仍按全量；默认 `None` 保持既有行为。
    `model_name` 覆盖产物里的模型显示名，用于区分同一方法在不同仓库或范围上训练出的模型；
    模型身份仍由 runId 与产物内容确定。
    `params` 是显式参数覆盖；为空时使用方法冻结声明，运行配置与旧运行完全一致。
    """
    output, source_dir = Path(output), Path(source_dir)
    algorithm_version = algorithm if algorithm else DEFAULT_ALGORITHM
    entry = get_algorithm(algorithm_version)
    resolved_params, params_explicit = resolve_params(algorithm_version, params)
    metric_set = metric_set if metric_set else DEFAULT_METRIC_SET
    declared_metric_set(metric_set)
    if dataset_manifest is None and schema is not None and resolve(schema).semantic:
        raise BaselineError("DATASET_INVALID", "语义 schema 需要带文本的数据集描述文件")
    if output.exists():
        raise BaselineError("OUTPUT_EXISTS", "运行目录已存在，请为独立复现指定新目录")
    manifest_file, dataset, declared = None, None, False
    if dataset_manifest is not None:
        manifest_file = Path(dataset_manifest)
        dataset = load_manifest(manifest_file)
        schema = resolve(schema if schema is not None else dataset["schemaName"])
        if dataset["schemaName"] != schema.name:
            base = resolve(dataset["schemaName"])
            compatible = schema.semantic and list(schema.in_model_names()) == list(base.in_model_names())
            if not compatible:
                raise BaselineError("DATASET_INVALID", "数据集描述文件的 schema 与运行声明不一致")
        csv_path = Path(dataset["file"]["path"])
        csv_path = csv_path if csv_path.is_absolute() else BACKEND / csv_path
        try:
            blob = csv_path.read_bytes()
        except OSError as exc:
            raise BaselineError("DATASET_UNAVAILABLE", f"原始 CSV 不可用：{csv_path.name}") from exc
        if sha256(blob) != dataset["file"]["sha256"]:
            raise BaselineError("DATASET_INVALID", "原始 CSV 校验值与描述文件不一致")
        records, quality = parse_source(blob, schema, dataset["cohort"])
        if quality != dataset["quality"]:
            raise BaselineError("DATASET_INVALID", "按描述文件规则重算的质量统计与描述不一致")
        sources = {csv_path.name: {"url": dataset["url"], "sha256": dataset["file"]["sha256"],
                                   "bytes": len(blob)}}
        dataset_version, declared = dataset["version"], True
    else:
        schema = resolve(schema if schema is not None else DEFAULT_SCHEMA)
        source_entry = SOURCES["openstack.csv"]
        sources = {name: {"url": BASE_URL + entry["path"], "sha256": entry["sha256"],
                          "bytes": len(verified_bytes(source_dir / name, entry["sha256"]))}
                   for name, entry in SOURCES.items()}
        records, quality = parse_source(
            verified_bytes(source_dir / "openstack.csv", source_entry["sha256"]), schema,
            COHORT)
        declared_manifest = source_entry.get("datasetManifest")
        if declared_manifest:
            manifest_file = Path(declared_manifest) if Path(declared_manifest).is_absolute() else BACKEND / declared_manifest
            dataset = load_manifest(manifest_file)
            if dataset["file"]["sha256"] != source_entry["sha256"]:
                raise BaselineError("DATASET_INVALID", "数据集描述文件的来源校验值与锁定版本不一致")
            if dataset["cohort"] != COHORT:
                raise BaselineError("DATASET_INVALID", "数据集描述文件的纳入规则与当前协议不一致")
            if dataset["schemaName"] == schema.name and quality != dataset["quality"]:
                raise BaselineError("DATASET_INVALID", "按描述文件规则重算的质量统计与描述不一致")
            dataset_version, declared = dataset["version"], True
        else:
            dataset_version = "openstack-" + identity({"sources": sources, "cohort": COHORT, "features": list(schema.in_model_names()),
                                                       "labelRule": "bugcount > 0; blank = 0", "protocol": schema.name})
    input_record_count = len(records)
    semantic_meta = None
    records, maturity, admission_result = _label_admission(
        dataset, records, maturity_policy,
        allow_legacy=allow_legacy_labels,
        allow_restricted=allow_restricted_labels,
    )
    if not records:
        raise BaselineError("DATASET_INVALID", "成熟样本准入后没有可训练记录，请检查观察窗口与成熟期")
    if schema.semantic and dataset_manifest is None:
        raise BaselineError("DATASET_INVALID", "语义 schema 需要带文本的数据集描述文件")
    if schema.semantic:
        if embedding_dir is None:
            raise BaselineError("ARTIFACT_UNAVAILABLE", "含语义的 schema 需要 --embedding-dir 指定嵌入表")
        from .semantic import load_embeddings, validate_embedding_meta
        table, meta = load_embeddings(embedding_dir)
        validate_embedding_meta(meta, schema.semantic, dataset.get("text"))
        for record in records:
            vector = table.get(record["id"])
            if vector is None:
                raise BaselineError("ARTIFACT_INVALID", f"缺少嵌入：{record['id'][:12]}")
            record["semantic"] = [float(value) for value in vector]
        semantic_meta = {"model": meta["model"], "revision": meta["revision"], "dim": meta["dim"],
                         "pooling": meta["pooling"], "maxLength": meta["maxLength"],
                         "embeddingsSha256": meta["embeddingsSha256"],
                         "textSha256": meta.get("textSha256")}
    fields = list(schema.in_model_names())
    trainable = records
    if holdout is not None:
        cutoff = int(holdout)
        trainable = [record for record in records if record["epoch"] < cutoff]
        if not trainable:
            raise BaselineError("SPLIT_INVALID", "holdout 之前没有可训练记录，无法完成时间切分")
    split_preset = resolve_preset(split_preset)
    if split_override is not None:
        if holdout is not None:
            raise BaselineError("SPLIT_INVALID", "显式成员切分不能与 holdout 同时使用")
        if not isinstance(split_override, dict):
            raise BaselineError("SPLIT_INVALID", "显式成员切分必须是对象")
        partitions = split_override.get("partitions")
        policy = split_override.get("policy")
        if not isinstance(partitions, dict) or set(partitions) != set(PARTITIONS):
            raise BaselineError("SPLIT_INVALID", "显式成员切分缺少训练、验证或测试分区")
        if not isinstance(policy, dict):
            raise BaselineError("SPLIT_INVALID", "显式成员切分缺少策略声明")
        by_id = {record["id"]: record for record in trainable}
        split = {}
        seen = set()
        for name in PARTITIONS:
            ids = partitions[name]
            if (not isinstance(ids, list) or not ids
                    or any(not isinstance(item, str) for item in ids)):
                raise BaselineError("SPLIT_INVALID", f"{name} 分区成员无效")
            split[name] = [by_id[item] for item in ids if item in by_id]
            if len(split[name]) != len(ids) or seen & set(ids):
                raise BaselineError("SPLIT_INVALID", "显式切分包含未知或重复成员")
            seen.update(ids)
        if seen != set(by_id):
            raise BaselineError("SPLIT_INVALID", "显式切分没有覆盖全部可训练记录")
        if any({record["label"] for record in split[name]} != {0, 1}
               for name in ("train", "test")):
            raise BaselineError("SPLIT_INVALID", "训练集或测试集只有一类标签")
        boundaries = list(split_override.get("boundaries") or [])
        split_policy = policy
        explicit_split_rule = split_override.get("rule")
    else:
        split, boundaries, split_policy = split_records(trainable, split_preset)
        explicit_split_rule = None
    started = time.perf_counter()
    _, _, class_summary = apply_class_policy(split["train"], class_policy)
    pipeline = fit_model(split["train"], schema=schema, algorithm=algorithm_version,
                         class_policy=class_policy, params=resolved_params,
                         **({"history_callback": history_callback, "validation_records": split["validation"]}
                            if history_callback is not None else {}))
    training_seconds = round(time.perf_counter() - started, 6)
    estimator = pipeline.named_steps.get("model") if hasattr(pipeline, "named_steps") else None
    training_history = getattr(estimator, "training_history_", None)
    if training_history is not None:
        training_history = dict(training_history)
        training_history["method"] = algorithm_version
    partitioned_metrics = partition_diagnostics(pipeline, split, schema, metric_set, validation_callback)
    risks = predict_risks(pipeline, split["test"], schema)
    metrics = partitioned_metrics["test"]
    # 时间桶聚合在离线产生（design D1/D10）：产物里只有聚合值，服务不必读测试标签。
    trend = trends.build_trend_buckets(split, risks)
    cohort = dict(dataset["cohort"]) if dataset else dict(COHORT)
    stats = {key: {"count": len(part), "positiveCount": sum(r["label"] for r in part),
                   "start": part[0]["time"], "end": part[-1]["time"], "ids": [r["id"] for r in part]}
             for key, part in split.items()}
    summary_split = {key: {k: v for k, v in stat.items() if k != "ids"}
                     for key, stat in stats.items()}
    scale = data_scale(summary_split, schema, total_records=input_record_count,
                       trainable_records=len(trainable))
    performance = training_performance(training_seconds, split)
    if dataset_manifest is not None:
        label_rule = dataset.get("labelRule") or "bugcount > 0 为 1；零或空计数为未观测到缺陷引入（0），并非已证实无缺陷。"
        source = {"publisher": dataset["publisher"], "revision": dataset["revision"],
                  "url": dataset["url"], "citation": dataset["citation"],
                  "files": sources, "sha256": dataset["file"]["sha256"], "quality": quality,
                  "labelRule": label_rule}
    else:
        source = {"publisher": "software-rebels/JITMovingTarget", "revision": REVISION,
                  "url": "https://github.com/software-rebels/JITMovingTarget/tree/" + REVISION,
                  "citation": "McIntosh & Kamei (2018), Are Fix-Inducing Changes a Moving Target? TSE 44(5), 412–428.",
                  "files": sources, "sha256": SOURCES["openstack.csv"]["sha256"], "quality": quality,
                  "labelRule": "bugcount > 0 为 1；零或空计数为未观测到缺陷引入（0），并非已证实无缺陷。"}
    # No usable manifest exists until every artifact is written and checked.
    output.mkdir(parents=True)
    write_json(output / "source.json", source)
    split_rule = explicit_split_rule or rule_text(split_preset)
    if holdout is not None:
        split_rule += f"; only records with epoch < {int(holdout)}"
    write_json(output / "split.json", {
        "boundaries": boundaries,
        "rule": split_rule,
        "policy": split_policy,
        "partitions": stats,
        "admission": admission.view(admission_result),
    })
    keys = ["id", "time", "epoch", "sourceRow", "metrics", "features"]
    if schema.semantic:
        keys.append("semantic")
    inputs = [{k: r[k] for k in keys} for r in split["test"]]
    write_json(output / "test-input.json", {"features": fields, "records": inputs})
    write_json(output / "test-labels.json", [{"id": r["id"], "label": r["label"]} for r in split["test"]])
    joblib.dump(pipeline, output / "model.joblib")
    write_json(output / "reference-predictions.json", [{"id": r["id"], "risk": p} for r, p in zip(split["test"], risks, strict=True)])
    write_json(output / "metrics.json", metrics)
    artifact_names = list(CORE_FILES)
    if training_history is not None:
        write_json(output / "training-history.json", training_history)
        artifact_names.append("training-history.json")
    files = {name: sha256((output / name).read_bytes()) for name in artifact_names}
    config = {"protocol": schema.name, "schema": schema.name, "algorithmVersion": algorithm_version,
              "metricSet": metric_set,
              "datasetVersion": dataset_version, "features": fields, "cohort": cohort,
              "diagnosticsVersion": PARTITION_DIAGNOSTICS_VERSION,
              "threshold": THRESHOLD, "model": resolved_params, "modelSha256": files["model.joblib"], "coreFiles": files,
              "splitPolicy": split_policy,
              "splitPreset": split_preset,
              "maturityPolicy": maturity,
              "admission": admission.view(admission_result),
              "trainingEnvironment": environment(entry["requires"]), "sourceCode": source_hashes(TRAINING_CODE)}
    if params_explicit:
        config["parameterContract"] = PARAMETER_CONTRACT
    if declared:
        config["datasetManifest"] = {"path": manifest_relative(manifest_file),
                                     "sha256": sha256(Path(manifest_file).read_bytes())}
    if holdout is not None:
        config["holdout"] = {"epoch": int(holdout), "trainableRecords": len(trainable)}
    if semantic_meta is not None:
        config["semantic"] = semantic_meta
    if class_policy is not None:
        config["classPolicy"] = class_policy
    run_id = identity(config)
    label = model_descriptor(schema.name, algorithm_version)
    if model_name is not None:
        if not isinstance(model_name, str) or not model_name.strip():
            raise BaselineError("INPUT_INVALID", "模型显示名必须是非空字符串")
        label = {"id": label["id"], "name": model_name.strip()}
    if params_explicit:
        suffix = params_display(resolved_params, algorithm_version)
        if suffix:
            label = {"id": label["id"], "name": f"{label['name']}（{suffix}）"}
    summary = {"runId": run_id, "datasetVersion": dataset_version, "modelSha256": files["model.joblib"], "source": source,
               "features": fields, "featureSchema": feature_schema(schema), "cohort": cohort,
               "split": summary_split, "splitPolicy": split_policy, "splitRule": split_rule,
               "maturity": maturity,
               "admission": admission.view(admission_result),
               "metrics": metrics, "metricsByPartition": partitioned_metrics,
               "diagnosticsVersion": PARTITION_DIAGNOSTICS_VERSION,
               "dataScale": scale, "trainingPerformance": performance,
               "threshold": THRESHOLD, "protocolVersion": schema.name,
               "algorithmVersion": algorithm_version, "metricSet": metric_set,
               "model": {"id": label["id"], "name": label["name"]},
               "parameters": resolved_params,
               "trainingSeconds": training_seconds,
               trends.TREND_KEY: trend,
               "limitations": limitations(schema)}
    if holdout is not None:
        summary["holdout"] = {"epoch": int(holdout), "trainableRecords": len(trainable)}
    if semantic_meta is not None:
        summary["semantic"] = semantic_meta
    if class_summary is not None:
        summary["classPolicy"] = class_summary
    if params_explicit:
        summary["parameterContract"] = PARAMETER_CONTRACT
    if training_history is not None:
        summary["trainingHistory"] = training_history
    write_json(output / "summary.json", summary)
    files = dict(files, **{"summary.json": sha256((output / "summary.json").read_bytes())})
    command = (f"python -m jit_baseline.cli run --output {output.as_posix()}"
               f" --schema {schema.name} --algorithm {algorithm_version}")
    if dataset_manifest is not None:
        command += f" --dataset-manifest {Path(dataset_manifest).as_posix()}"
    if holdout is not None:
        command += f" --holdout {int(holdout)}"
    if split_preset != DEFAULT_PRESET:
        command += f" --split-preset {split_preset}"
    if maturity["requestedPolicy"] != "mature-only":
        command += f" --maturity-policy {maturity['requestedPolicy']}"
    if allow_legacy_labels:
        command += " --allow-legacy-labels"
    if embedding_dir is not None:
        command += f" --embedding-dir {Path(embedding_dir).as_posix()}"
    manifest = {"schema": 1, "runId": run_id, "config": config, "files": files,
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "command": command}
    write_json(output / "manifest.json", manifest)
    verify_run(output)
    return manifest


def declared_schema(config):
    """运行声明的 schema：新运行用 `schema`，旧运行以 `protocol` 作声明；未知名称被拒绝。"""
    return get_schema(config.get("schema") or config.get("protocol"))


def check_files(directory, names):
    directory = Path(directory)
    manifest = read_json(directory / "manifest.json")
    try:
        config = manifest["config"]
        if manifest["schema"] != 1 or identity(config) != manifest["runId"]:
            raise BaselineError("ARTIFACT_INVALID", "运行身份不匹配")
        # 校验按该运行声明的 schema，而不是模块级常量；旧运行按自身声明继续通过。
        schema = declared_schema(config)
        if config["features"] != list(schema.in_model_names()) or config["protocol"] != schema.name:
            raise BaselineError("ARTIFACT_INVALID", "声明字段或协议与 schema 不一致")
        # 按该运行声明的方法校验超参，不再与模块级常量比较（PDB-10）；
        # 未注册的方法名在这里以 ALGORITHM_UNKNOWN 被拒绝。
        algorithm_version = config.get("algorithmVersion") or DEFAULT_ALGORITHM
        entry = get_algorithm(algorithm_version)
        if config.get("parameterContract") is None:
            # 旧运行与默认运行：参数必须与注册表冻结声明完全相等。
            if config["model"] != entry["params"]:
                raise BaselineError("ARTIFACT_INVALID", f"运行声明的超参与 {algorithm_version} 的注册声明不一致")
        else:
            if config["parameterContract"] != PARAMETER_CONTRACT:
                raise BaselineError("ARTIFACT_INVALID", "运行声明的参数契约版本未知")
            validate_declared_params(algorithm_version, config["model"])
        if config["threshold"] != THRESHOLD:
            raise BaselineError("ARTIFACT_INVALID", "阈值不匹配")
        if schema.semantic:
            semantic = config.get("semantic")
            if not isinstance(semantic, dict):
                raise BaselineError("ARTIFACT_INVALID", "语义运行缺少嵌入声明")
            if any(semantic.get(key) != schema.semantic.get(key)
                   for key in ("model", "revision", "dim", "pooling", "maxLength")):
                raise BaselineError("ARTIFACT_INVALID", "嵌入声明与 schema 不一致")
        # 声明了数据集描述文件的运行按其声明校验（DSR-06、PDB-01）；未声明的旧运行
        # 继续按模块常量校验，行为不变（design D3 兼容路径）。
        declared_manifest = config.get("datasetManifest")
        if declared_manifest is None:
            if config["cohort"] != COHORT:
                raise BaselineError("ARTIFACT_INVALID", "纳入规则不匹配")
        else:
            if (not isinstance(declared_manifest, dict) or not isinstance(declared_manifest.get("path"), str)
                    or not isinstance(declared_manifest.get("sha256"), str)):
                raise BaselineError("ARTIFACT_INVALID", "数据集描述文件声明无效")
            manifest_path = Path(declared_manifest["path"])
            if not manifest_path.is_absolute():
                manifest_path = BACKEND / manifest_path
            try:
                manifest_blob = manifest_path.read_bytes()
            except OSError as exc:
                raise BaselineError("DATASET_UNAVAILABLE", f"数据集描述文件不可用：{manifest_path.name}") from exc
            if sha256(manifest_blob) != declared_manifest["sha256"]:
                raise BaselineError("ARTIFACT_INVALID", "数据集描述文件校验不匹配")
            dataset = load_manifest(manifest_path)
            if dataset["cohort"] != config["cohort"] or dataset["version"] != config["datasetVersion"]:
                raise BaselineError("ARTIFACT_INVALID", "运行声明与数据集描述文件不一致")
        # 未注册的指标集名称在这里以 METRIC_SET_UNKNOWN 被拒绝（PDB-12）。
        declared_metric_set(config.get("metricSet"))
        if config["modelSha256"] != manifest["files"]["model.joblib"]:
            raise BaselineError("ARTIFACT_INVALID", "模型身份不匹配")
        for name in names:
            try:
                blob = (directory / name).read_bytes()
            except OSError as exc:
                raise BaselineError("ARTIFACT_UNAVAILABLE", f"产物不可用：{name}") from exc
            if sha256(blob) != manifest["files"][name]:
                raise BaselineError("INTEGRITY_ERROR", f"产物校验不匹配：{name}")
            if name in CORE_FILES and manifest["files"][name] != config["coreFiles"][name]:
                raise BaselineError("INTEGRITY_ERROR", f"产物与运行配置校验不匹配：{name}")
        # 源码指纹是溯源记录（D6）：不再要求与当前文件逐字节相同，运行身份由 identity(config) 与声明算法版本约束。
        code = config.get("sourceCode")
        if not isinstance(code, dict) or not code or any(not isinstance(value, str) or len(value) != 64 for value in code.values()):
            raise BaselineError("ARTIFACT_INVALID", "训练代码溯源记录缺失或无效")
        # 环境声明按运行自身记录：新运行用 `trainingEnvironment`（产出它的环境），
        # 无该字段的旧运行回退到 `environment`。是否为本机产生由声明分类，不由外部传参。
        check_environment(config.get("trainingEnvironment") or config.get("environment"))
    except (KeyError, TypeError) as exc:
        raise BaselineError("ARTIFACT_INVALID", "运行 manifest 结构不完整") from exc
    return manifest


@dataclass
class Snapshot:
    model: Pipeline
    records: list
    summary: dict
    manifest: dict
    schema: object = None

    @classmethod
    def load(cls, directory):
        directory = Path(directory)
        manifest = check_files(directory, SERVICE_FILES)
        config = manifest["config"]
        schema = declared_schema(config)
        fields = list(schema.in_model_names())
        inputs, source = read_json(directory / "test-input.json"), read_json(directory / "source.json")
        partitions, summary = read_json(directory / "split.json"), read_json(directory / "summary.json")
        metrics = read_json(directory / "metrics.json")
        try:
            if inputs["features"] != fields or summary["features"] != fields:
                raise BaselineError("ARTIFACT_INVALID", "输入字段顺序不匹配")
            if source != summary["source"]:
                raise BaselineError("ARTIFACT_INVALID", "摘要来源不匹配")
            if not config.get("datasetManifest") and (
                    source["revision"] != REVISION or source["sha256"] != SOURCES["openstack.csv"]["sha256"]):
                raise BaselineError("ARTIFACT_INVALID", "摘要来源不匹配")
            if metrics != summary["metrics"] or summary["runId"] != manifest["runId"] or summary["datasetVersion"] != manifest["config"]["datasetVersion"] or summary["modelSha256"] != manifest["config"]["modelSha256"]:
                raise BaselineError("ARTIFACT_INVALID", "摘要与运行身份不匹配")
            if config.get("splitPolicy") is not None:
                recorded_policy = partitions.get("policy")
                if (summary.get("splitPolicy") != config["splitPolicy"]
                        or recorded_policy != config["splitPolicy"]
                        or config.get("splitPreset") != config["splitPolicy"].get("id")
                        or summary.get("splitRule") != partitions.get("rule")):
                    raise BaselineError("ARTIFACT_INVALID", "切分策略与运行身份不匹配")
            records = inputs["records"]
            expected_ids = partitions["partitions"]["test"]["ids"]
            if not records or [r["id"] for r in records] != expected_ids or len(set(expected_ids)) != len(expected_ids) or len(records) != summary["split"]["test"]["count"] or len(records) != metrics["counts"]["records"]:
                raise BaselineError("ARTIFACT_INVALID", "测试身份或数量不一致")
            feature_matrix(records, schema)
            allowed = {"id", "time", "epoch", "sourceRow", "metrics", "features"}
            if schema.semantic:
                allowed.add("semantic")
            for r in records:
                if set(r) != allowed or set(r["metrics"]) != set(fields) or r["features"] != [r["metrics"][f] for f in fields]:
                    raise BaselineError("ARTIFACT_INVALID", "原始字段与模型输入不一致")
                if schema.semantic and (not isinstance(r.get("semantic"), list)
                                        or len(r["semantic"]) != schema.semantic_dim()):
                    raise BaselineError("ARTIFACT_INVALID", "语义向量维度与 schema 不一致")
                if datetime.fromisoformat(r["time"]).timestamp() != r["epoch"]:
                    raise BaselineError("ARTIFACT_INVALID", "提交时间与原始时间不一致")
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, BaselineError):
                raise
            raise BaselineError("ARTIFACT_INVALID", "输入或摘要结构无效") from exc
        try:
            model = joblib.load(directory / "model.joblib")
            if (not isinstance(model, Pipeline) or model.n_features_in_ != schema.input_width()
                    or set(model.classes_.tolist()) != {0, 1}):
                raise ValueError("model shape")
        except (ModuleNotFoundError, ImportError) as exc:
            raise BaselineError(
                "MODEL_DEPENDENCY_UNAVAILABLE",
                "模型运行依赖不可用，无法加载模型",
            ) from exc
        except Exception as exc:
            raise BaselineError("MODEL_INVALID", "模型无法加载或类型无效") from exc
        # 校准声明必须与实际封装和摘要一致；普通模型携带伪声明同样在这里被拒绝。
        # 延迟导入避免 artifacts 与 calibration 的模块级循环依赖。
        from .calibration import verify_calibration
        verify_calibration(model, config, summary)
        if schema.name == KAMEI_2013_SCHEMA:
            for record in records:
                record["costScale"] = published_cost_scale(record["metrics"])
        return cls(model, records, summary, manifest, schema)

    def batch(self):
        risks = predict_risks(self.model, self.records, self.schema)
        records = [{"id": r["id"], "time": r["time"], "risk": p, "lines": review_cost(r),
                    "files": r["metrics"]["nf"], "metrics": r["metrics"]} for r, p in zip(self.records, risks, strict=True)]
        label = self.summary.get("model") or model_descriptor(self.schema.name, self.manifest["config"].get("algorithmVersion"))
        return {"contractVersion": 1, "mode": "historical", "project": "OpenStack", "version": self.summary["datasetVersion"],
                "datasetVersion": self.summary["datasetVersion"], "runId": self.manifest["runId"],
                "model": {"id": label["id"], "name": label["name"], "sha256": self.summary["modelSha256"]},
                "summary": self.summary, "records": records}


def declared_reproducibility(manifest):
    """该运行声明的方法所声明的复现口径（PDB-14）；无方法声明的旧运行回退到首个冻结方法。"""
    method = manifest["config"].get("algorithmVersion") or DEFAULT_ALGORITHM
    return method, get_algorithm(method)["reproducibility"]


def check_reference_predictions(manifest, current, references):
    """按方法**声明的复现口径**比较重算风险与交付的参考预测（PDB-18）。

    不套用统一容差：数值容差按其声明的 `atol`／`rtol` 判定；声明了其它口径（如独立
    协议）的方法，本机不套用数值容差，也不静默接受——以可定位原因判为不可用，该口径
    的判定方式留待其实现冻结后接入（与 `compare_runs` 的既有立场一致）。
    """
    method, discipline = declared_reproducibility(manifest)
    mode = discipline.get("mode")
    if mode != "tolerance":
        raise BaselineError("REPRODUCTION_FAILED",
                            f"方法 {method} 声明的复现口径为 {mode}，本机校验不套用统一数值容差，"
                            "该口径的风险比较尚未接入")
    if not np.allclose(current, references, rtol=discipline["rtol"], atol=discipline["atol"]):
        raise BaselineError("ARTIFACT_INVALID",
                            f"参考风险与真实模型不一致（超出方法 {method} 声明的容差 atol={discipline['atol']}）")


def verify_run(directory):
    manifest = check_files(directory, (*CORE_FILES, "summary.json"))
    snapshot = Snapshot.load(directory)
    references = read_json(Path(directory) / "reference-predictions.json")
    labels = read_json(Path(directory) / "test-labels.json")
    ids = [r["id"] for r in snapshot.records]
    if ids != [r["id"] for r in references] or ids != [r["id"] for r in labels]:
        raise BaselineError("ARTIFACT_INVALID", "参考风险或评价标签身份不一致")
    current = predict_risks(snapshot.model, snapshot.records, snapshot.schema)
    reference_risks = [r["risk"] for r in references]
    # 按该运行声明的方法所声明的复现口径比较，不再写死固定容差（PDB-14、PDB-18）。
    check_reference_predictions(manifest, current, reference_risks)
    evaluation_records = [dict(r, label=y["label"]) for r, y in zip(snapshot.records, labels, strict=True)]
    # 产物里的指标与时间桶聚合是冻结参考预测的函数，不是本机重算结果的函数。
    # 因此先按参考预测**严格**重算，核对记录自洽；本机模型与参考预测的差异只按
    # 方法声明的容差判定（check_reference_predictions）。深度方法在不同 CPU/框架
    # 版本上重算有 ~1e-7 的浮点漂移，落在声明容差内，但它会让未取整的指标与
    # 分位数在末位上不同，若在这里沿用严格比较会把完好的产物误判为损坏。
    # 按该运行声明的指标集重算：新增指标不影响既有运行（PDB-12）。
    metric_set = manifest["config"].get("metricSet")
    recorded_metrics = evaluate(evaluation_records, reference_risks, metric_set)
    if identity(recorded_metrics) != identity(snapshot.summary["metrics"]):
        raise BaselineError("ARTIFACT_INVALID", "记录的指标与冻结参考预测不一致")
    # 声明提供时间桶聚合的运行：重算测试分区的桶并核对守恒（PDB-21）。
    # 未声明的既有运行不受影响：缺少该键时这里不做任何检查。
    recorded_trend = snapshot.summary.get(trends.TREND_KEY)
    if recorded_trend is not None:
        partitions = snapshot.summary["split"]
        expected = None
        split_totals = (sum(part["count"] for part in partitions.values()),
                        sum(part["positiveCount"] for part in partitions.values()))
        quality = snapshot.summary["source"]["quality"]
        if (snapshot.summary.get("holdout")
                or split_totals != (quality["includedRows"], quality["positiveLabels"])):
            # holdout、成熟准入或显式切分可能只聚合可用成员；守恒基准随之收窄。
            expected = split_totals
        trends.check_aggregate(recorded_trend, evaluation_records, reference_risks,
                               partitions, quality, expected)
    return manifest


def comparable_metrics(metrics):
    """可数值比较的标量指标：{value, reason} 形态；混淆矩阵等结构项不参与容差比较。"""
    return {name: entry for name, entry in metrics.items()
            if isinstance(entry, dict) and set(entry) == {"value", "reason"}}


def compare_runs(first, second):
    """独立复现比较；容差与指标口径均取自两个运行自身声明的方法（PDB-14）。"""
    a, b = Snapshot.load(first), Snapshot.load(second)
    verify_run(first)
    verify_run(second)
    if read_json(Path(first) / "split.json") != read_json(Path(second) / "split.json"):
        raise BaselineError("REPRODUCTION_FAILED", "复现分区不一致")
    config_a, config_b = a.manifest["config"], b.manifest["config"]
    method_a = config_a.get("algorithmVersion") or DEFAULT_ALGORITHM
    method_b = config_b.get("algorithmVersion") or DEFAULT_ALGORITHM
    if method_a != method_b:
        raise BaselineError("REPRODUCTION_FAILED", f"两次运行声明的方法不同（{method_a} 与 {method_b}），不能按同一口径比较")
    set_a = config_a.get("metricSet") or DEFAULT_METRIC_SET
    set_b = config_b.get("metricSet") or DEFAULT_METRIC_SET
    if set_a != set_b:
        raise BaselineError("REPRODUCTION_FAILED", f"两次运行声明的指标集不同（{set_a} 与 {set_b}），不能按同一口径比较")
    discipline = get_algorithm(method_a)["reproducibility"]
    if discipline.get("mode") != "tolerance":
        raise BaselineError("REPRODUCTION_FAILED", f"方法 {method_a} 声明的复现口径为 {discipline.get('mode')}，本检查只处理数值容差口径")
    atol = discipline["atol"]
    maximum = float(np.max(np.abs(np.array(predict_risks(a.model, a.records, a.schema)) - np.array(predict_risks(b.model, b.records, b.schema)))))
    metrics_a, metrics_b = comparable_metrics(a.summary["metrics"]), comparable_metrics(b.summary["metrics"])
    if set(metrics_a) != set(metrics_b):
        raise BaselineError("REPRODUCTION_FAILED", "两次运行的标量指标集不一致")
    differences = {}
    for key in sorted(metrics_a):
        x, y = metrics_a[key]["value"], metrics_b[key]["value"]
        if (x is None) != (y is None):
            raise BaselineError("REPRODUCTION_FAILED", f"指标 {key} 的定义状态不同")
        differences[key] = None if x is None else abs(x - y)
    if maximum > atol or any(d is not None and d > atol for d in differences.values()):
        raise BaselineError("REPRODUCTION_FAILED", f"复现数值超出 {method_a} 声明的容差（atol={atol}）")
    return {"kind": "real-independent-reproduction", "firstRunId": a.manifest["runId"], "secondRunId": b.manifest["runId"],
            "partitionMembershipExact": True, "testCount": len(a.records), "maxRiskAbsoluteDifference": maximum,
            "metricAbsoluteDifferences": differences, "method": method_a, "metricSet": set_a,
            "reproducibility": discipline, "tolerance": atol, "passed": True}


COMPARISON_PROTOCOL_KEYS = ("name", "ordering", "policy")
COMPARISON_LABELS = {"test": "测试成员", "datasetVersion": "数据版本", "featureSchema": "特征 schema",
                     "threshold": "分类阈值", "metricSet": "指标集", "protocol": "评价协议"}


def compare_methods(directories):
    """并列比较多个方法的运行；只有测试成员与评价口径一致时才声明可直接排名（PDB-20）。

    训练耗时是墙钟量，记在摘要里仅供展示，不进入运行身份。
    """
    if not directories:
        raise BaselineError("EVALUATION_INVALID", "没有可比较的运行")
    entries, reasons, baseline = [], [], None
    for directory in directories:
        snapshot = Snapshot.load(directory)
        summary, config = snapshot.summary, snapshot.manifest["config"]
        metrics = summary["metrics"]
        method = config.get("algorithmVersion") or DEFAULT_ALGORITHM
        entries.append({"method": method, "runId": snapshot.manifest["runId"],
                        "datasetVersion": summary["datasetVersion"],
                        "featureSchema": summary["featureSchema"]["name"],
                        "parameters": config["model"], "threshold": summary["threshold"],
                        "metricSet": config.get("metricSet") or DEFAULT_METRIC_SET,
                        "trainingSeconds": summary.get("trainingSeconds"),
                        "metrics": comparable_metrics(metrics),
                        "counts": metrics.get("counts"), "confusion": metrics.get("confusion"),
                        "effort": metrics.get("effort")})
        current = {"test": tuple(r["id"] for r in snapshot.records),
                   "datasetVersion": summary["datasetVersion"],
                   "featureSchema": summary["featureSchema"]["name"],
                   "threshold": summary["threshold"],
                   "metricSet": config.get("metricSet") or DEFAULT_METRIC_SET,
                   "protocol": tuple((metrics.get("effort") or {}).get(key) for key in COMPARISON_PROTOCOL_KEYS)}
        if baseline is None:
            baseline = current
            continue
        for key, label in COMPARISON_LABELS.items():
            if current[key] != baseline[key]:
                reasons.append(f"{entries[-1]['method']} 的{label}与 {entries[0]['method']} 不同")
    return {"kind": "method-comparison", "directlyRankable": not reasons, "reasons": sorted(set(reasons)),
            "testCount": len(baseline["test"]), "threshold": baseline["threshold"],
            "featureSchema": baseline["featureSchema"], "datasetVersion": baseline["datasetVersion"],
            "metricSet": baseline["metricSet"], "methods": entries,
            "note": "同口径时可并列比较；口径不一致时不可直接排名，也不得据此择优。"}
