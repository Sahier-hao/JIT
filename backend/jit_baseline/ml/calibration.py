"""面向已登记数值模型的事后概率校准。

只有冻结的验证分区可以拟合或选择校准器。测试分区仅用于报告。
校准后的模型是绑定到父模型身份的新自包含运行；父模型产物永远不会被修改。
"""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.pipeline import Pipeline

from .. import trends as trend_service
from ..config import BACKEND, SOURCES
from ..core.source_fingerprint import source_hashes
from ..data import BaselineError, parse_source, sha256
from .artifacts import CORE_FILES, PARTITIONS, environment, read_json, write_json
from .datasets import load_manifest
from .metrics import evaluate
from .model import predict_risks

CALIBRATION_FORMAT = "probability-calibration-v1"
PLATT = "platt"
ISOTONIC = "isotonic"
METHOD_LABELS = {PLATT: "Platt / sigmoid", ISOTONIC: "isotonic 保序回归"}
MIN_RECORDS = 100
MIN_POSITIVES = 20
MIN_NEGATIVES = 20
SELECTION_RULE = (
    "验证集 Brier（保留 12 位小数）较小者优先；Brier 相同时比较验证集 log loss；"
    "仍相同则选择保持严格单调的 Platt。测试分区不参与拟合或选择。"
)
THRESHOLD_NOTE = {
    "high": 0.25,
    "medium": 0.10,
    "meaning": "审查优先档；不是确诊概率，也不是按测试集选出的概率切点。",
}
_EPS = 1e-6
_LOG_LOSS_EPS = 1e-15
_HEX64 = re.compile(r"[0-9a-f]{64}")
PARTITION_LABELS = {"train": "训练", "validation": "验证", "test": "测试"}
LEGACY_OPENSTACK_SCHEMA = "openstack-six-v1"
CALIBRATION_COMPARISONS = ("brier", "logLoss", "platt-tie-break")


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def calibrator_sha256(calibrator):
    return sha256(_canonical(calibrator).encode("utf-8"))


def gate_counts(count, positives, negatives):
    """对已计数的分区应用固定样本门槛。"""
    reasons = []
    if count < MIN_RECORDS:
        reasons.append(f"记录 {count} 条，少于所需 {MIN_RECORDS} 条")
    if positives < MIN_POSITIVES:
        reasons.append(f"正例 {positives} 条，少于所需 {MIN_POSITIVES} 条")
    if negatives < MIN_NEGATIVES:
        reasons.append(f"负例 {negatives} 条，少于所需 {MIN_NEGATIVES} 条")
    return {
        "status": "available" if not reasons else "unavailable",
        "records": count,
        "positives": positives,
        "negatives": negatives,
        "reason": "；".join(reasons) if reasons else None,
    }


def availability(records):
    """返回拟合与报告共用的固定样本门槛。"""
    count = len(records)
    positives = sum(1 for record in records if record.get("label") == 1)
    return gate_counts(count, positives, count - positives)


def _read_declared_file(path, label):
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise BaselineError("ARTIFACT_UNAVAILABLE", f"父模型声明的{label}不可用") from exc


def _declared_training_input(snapshot):
    """根据父模型产物声明并校验哈希的输入重建训练行。

    现代运行会声明带自身校验和的数据集描述文件，再由该描述文件指定训练 CSV。
    旧版 OpenStack 基线早于这一声明机制，改为绑定到锁定的发布者文件。
    两条路径都复用规范的描述文件校验与来源解析器，使标签、特征和提交时间
    来自声明的字节内容，而不是同名的本地数据库行。
    """
    config = snapshot.manifest["config"]
    summary = snapshot.summary
    schema = snapshot.schema
    declared = config.get("datasetManifest")
    if declared is not None:
        if (not isinstance(declared, dict) or not isinstance(declared.get("path"), str)
                or not isinstance(declared.get("sha256"), str)):
            raise BaselineError("ARTIFACT_INVALID", "父模型的数据集描述文件声明无效")
        manifest_path = Path(declared["path"])
        if not manifest_path.is_absolute():
            manifest_path = BACKEND / manifest_path
        manifest_blob = _read_declared_file(manifest_path, "数据集描述文件")
        if sha256(manifest_blob) != declared["sha256"]:
            raise BaselineError("INTEGRITY_ERROR", "父模型声明的数据集描述文件校验不匹配")
        try:
            dataset = load_manifest(manifest_path)
        except BaselineError as exc:
            raise BaselineError(
                "ARTIFACT_INVALID", f"父模型声明的数据集描述文件无效：{exc}") from exc
        if (dataset["version"] != config.get("datasetVersion")
                or dataset["schemaName"] != schema.name):
            raise BaselineError("ARTIFACT_INVALID", "父模型声明的数据集版本或 schema 与运行不一致")
        csv_path = Path(dataset["file"]["path"])
        if not csv_path.is_absolute():
            csv_path = BACKEND / csv_path
        csv_blob = _read_declared_file(csv_path, "训练输入文件")
        if sha256(csv_blob) != dataset["file"]["sha256"]:
            raise BaselineError("INTEGRITY_ERROR", "父模型声明的训练输入校验不匹配")
        try:
            records, quality = parse_source(csv_blob, schema, dataset["cohort"])
        except BaselineError as exc:
            raise BaselineError(
                "ARTIFACT_INVALID", f"父模型声明的训练输入无法按声明解析：{exc}") from exc
        if quality != dataset["quality"]:
            raise BaselineError("ARTIFACT_INVALID", "父模型声明的训练输入质量统计与描述文件不一致")
        return {"records": records, "sourceSha256": dataset["file"]["sha256"],
                "datasetVersion": dataset["version"], "schema": dataset["schemaName"]}

    # 早期 OpenStack 运行先于数据集描述文件机制；只接受其摘要声明的来源哈希与
    # 固定发布者文件完全一致的情况，不按名称猜测其他数据。
    source = summary.get("source") or {}
    expected = SOURCES["openstack.csv"]["sha256"]
    if schema.name != LEGACY_OPENSTACK_SCHEMA or source.get("sha256") != expected:
        raise BaselineError("ARTIFACT_UNAVAILABLE", "父模型没有可核对的训练输入声明")
    csv_path = BACKEND / "data/openstack/openstack.csv"
    csv_blob = _read_declared_file(csv_path, "训练输入文件")
    if sha256(csv_blob) != expected:
        raise BaselineError("INTEGRITY_ERROR", "父模型声明的训练输入校验不匹配")
    try:
        records, quality = parse_source(csv_blob, schema, config.get("cohort"))
    except BaselineError as exc:
        raise BaselineError(
            "ARTIFACT_INVALID", f"父模型声明的训练输入无法按声明解析：{exc}") from exc
    if quality != source.get("quality"):
        raise BaselineError("ARTIFACT_INVALID", "父模型声明的训练输入质量统计与摘要不一致")
    return {"records": records, "sourceSha256": expected,
            "datasetVersion": config.get("datasetVersion"), "schema": schema.name}


def _check_test_members(snapshot, records, directory):
    """冻结的测试输入和标签必须与重建的判定行一致。"""
    frozen = snapshot.records
    if [record["id"] for record in frozen] != [record["id"] for record in records]:
        raise BaselineError("ARTIFACT_INVALID", "测试分区成员与父运行冻结输入不一致")
    names = list(snapshot.schema.in_model_names())
    for frozen_record, record in zip(frozen, records, strict=True):
        prefix = str(record["id"])[:12]
        if (frozen_record.get("time") != record["time"]
                or frozen_record.get("epoch") != record["epoch"]):
            raise BaselineError("ARTIFACT_INVALID",
                                f"测试分区成员 {prefix} 的提交时间与冻结输入不一致")
        expected_features = [record["metrics"].get(name) for name in names]
        metrics = frozen_record.get("metrics")
        if (not isinstance(metrics, dict)
                or any(metrics.get(name) != record["metrics"].get(name) for name in names)
                or frozen_record.get("features") != expected_features):
            raise BaselineError("ARTIFACT_INVALID",
                                f"测试分区成员 {prefix} 的特征与冻结输入不一致")
    if directory is None:
        return
    label_path = Path(directory) / "test-labels.json"
    label_blob = _read_declared_file(label_path, "测试标签文件")
    if sha256(label_blob) != (snapshot.manifest.get("files") or {}).get("test-labels.json"):
        raise BaselineError("INTEGRITY_ERROR", "父模型测试标签文件校验不匹配")
    labels = read_json(label_path)
    try:
        label_ids = [item["id"] for item in labels]
        label_values = [item["label"] for item in labels]
    except (KeyError, TypeError) as exc:
        raise BaselineError("ARTIFACT_INVALID", "父模型测试标签文件结构无效") from exc
    if (label_ids != [record["id"] for record in records]
            or label_values != [int(record["label"]) for record in records]):
        raise BaselineError("ARTIFACT_INVALID", "测试分区标签与父运行冻结标签不一致")


def _check_catalog_members(snapshot, selected, commits):
    """本机登记的数据版本必须仍与声明的字节内容一致。"""
    by_id = {}
    for commit in commits:
        commit_id = commit.get("commitId")
        if commit_id in by_id:
            raise BaselineError("ARTIFACT_INVALID", "本机登记的训练数据包含重复的提交记录")
        by_id[commit_id] = commit
    names = list(snapshot.schema.in_model_names())
    for name in PARTITIONS:
        label = PARTITION_LABELS[name]
        for record in selected[name]:
            prefix = str(record["id"])[:12]
            commit = by_id.get(record["id"])
            if commit is None:
                raise BaselineError(
                    "ARTIFACT_INVALID", f"本机登记的训练数据缺少{label}分区成员 {prefix}")
            if (commit.get("authorTime") != record["time"]
                    or commit.get("label") != record["label"]):
                raise BaselineError(
                    "ARTIFACT_INVALID",
                    f"本机登记的训练数据与父模型声明的{label}分区成员 {prefix} 标签或提交时间不一致")
            features = commit.get("features")
            if (not isinstance(features, dict)
                    or any(features.get(field) != record["metrics"].get(field)
                           for field in names)):
                raise BaselineError(
                    "ARTIFACT_INVALID",
                    f"本机登记的训练数据与父模型声明的{label}分区成员 {prefix} 特征不一致")


def frozen_partitions(snapshot, split, *, directory=None, commits=None):
    """根据父模型声明的训练输入重建每个冻结分区。

    重建行按冻结成员顺序，对照冻结切分文档与运行摘要校验数量、正例数和
    时间范围；测试分区还额外绑定到运行冻结测试输入的成员顺序、特征和标签。
    提供目录提交记录时，它们必须逐行一致，因此同名但标签被调换或特征被
    修改的本地数据版本会被拒绝，而不是被静默使用。测试标签绝不用于拟合或选择。
    """
    source = _declared_training_input(snapshot)
    by_id = {record["id"]: record for record in source["records"]}
    partitions = split.get("partitions") if isinstance(split, dict) else None
    summary_split = snapshot.summary.get("split")
    if (not isinstance(partitions, dict) or set(partitions) != set(PARTITIONS)
            or not isinstance(summary_split, dict)):
        raise BaselineError("ARTIFACT_INVALID", "父模型冻结切分缺少完整的训练、验证、测试分区")
    selected = {}
    seen = set()
    for name in PARTITIONS:
        label = PARTITION_LABELS[name]
        part = partitions[name]
        ids = part.get("ids") if isinstance(part, dict) else None
        if (not isinstance(ids, list) or not ids or len(ids) != len(set(ids))
                or any(not isinstance(value, str) or not value for value in ids)):
            raise BaselineError("ARTIFACT_INVALID", f"{label}分区冻结成员无效")
        if seen & set(ids):
            raise BaselineError("ARTIFACT_INVALID", f"{label}分区与其他分区存在重叠成员")
        seen.update(ids)
        records = []
        for commit_id in ids:
            record = by_id.get(commit_id)
            if record is None:
                raise BaselineError(
                    "ARTIFACT_INVALID",
                    f"{label}分区成员 {commit_id[:12]} 不在父模型声明的训练输入中")
            records.append(record)
        positives = sum(1 for record in records if record.get("label") == 1)
        declared = summary_split.get(name)
        if (part.get("count") != len(records) or part.get("positiveCount") != positives
                or not isinstance(declared, dict)
                or declared.get("count") != len(records)
                or declared.get("positiveCount") != positives):
            raise BaselineError(
                "ARTIFACT_INVALID", f"{label}分区成员数或正例数与冻结摘要不一致")
        if part.get("start") != records[0]["time"] or part.get("end") != records[-1]["time"]:
            raise BaselineError("ARTIFACT_INVALID", f"{label}分区时间范围与冻结摘要不一致")
        selected[name] = records
    _check_test_members(snapshot, selected["test"], directory)
    if commits is not None:
        _check_catalog_members(snapshot, selected, commits)
    return {"partitions": selected, "sourceSha256": source["sourceSha256"],
            "datasetVersion": source["datasetVersion"], "schema": source["schema"]}



def brier_score(probabilities, labels):
    return sum((float(p) - int(y)) ** 2 for p, y in zip(probabilities, labels, strict=True)) / len(labels)


def log_loss(probabilities, labels):
    total = 0.0
    for p, y in zip(probabilities, labels, strict=True):
        value = min(1.0 - _LOG_LOSS_EPS, max(_LOG_LOSS_EPS, float(p)))
        total += -(math.log(value) if int(y) == 1 else math.log(1.0 - value))
    return total / len(labels)


def reliability_buckets(probabilities, labels, *, bins=10):
    """十个等宽概率分桶及其观测率与预测率。"""
    buckets = []
    total = len(labels)
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        selected = [(float(p), int(y)) for p, y in zip(probabilities, labels, strict=True)
                    if p >= low and (p < high or (index == bins - 1 and p <= 1.0))]
        count = len(selected)
        mean_predicted = sum(p for p, _ in selected) / count if count else None
        observed = sum(y for _, y in selected) / count if count else None
        buckets.append({
            "index": index,
            "range": [low, high],
            "records": count,
            "share": count / total if total else None,
            "meanPredicted": mean_predicted,
            "observedRate": observed,
            "difference": (abs(mean_predicted - observed)
                           if mean_predicted is not None and observed is not None else None),
        })
    return buckets


def probability_report(records, probabilities, *, bins=10, label="分区"):
    """针对一个固定成员集的 Brier、log loss、ECE 和可靠性表。"""
    gate = availability(records)
    labels = [int(record["label"]) for record in records]
    if gate["status"] != "available":
        return {
            "status": "unavailable",
            "label": label,
            "reason": gate["reason"],
            "records": gate["records"],
            "positives": gate["positives"],
            "negatives": gate["negatives"],
            "brier": None,
            "logLoss": None,
            "ece": None,
            "buckets": [],
        }
    if len(probabilities) != len(labels):
        raise BaselineError("CALIBRATION_REPORT_INVALID", "预测数量与评价成员不一致")
    buckets = reliability_buckets(probabilities, labels, bins=bins)
    ece = sum(bucket["share"] * bucket["difference"] for bucket in buckets
              if bucket["share"] is not None and bucket["difference"] is not None)
    return {
        "status": "computed",
        "label": label,
        "reason": None,
        "records": len(labels),
        "positives": gate["positives"],
        "negatives": gate["negatives"],
        "brier": brier_score(probabilities, labels),
        "logLoss": log_loss(probabilities, labels),
        "ece": ece,
        "buckets": buckets,
    }


def _sigmoid(value):
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exponent = math.exp(value)
    return exponent / (1.0 + exponent)


def _logit(probability):
    probability = float(probability)
    # 端点附近线性收缩，让 0 和 1 的 logit 有限，同时保留相邻分数的顺序。
    if probability < 2 * _EPS:
        probability = _EPS + probability / 2
    elif probability > 1.0 - 2 * _EPS:
        probability = 1.0 - _EPS - (1.0 - probability) / 2
    return math.log(probability / (1.0 - probability))


def fit_platt(probabilities, labels):
    """用确定性牛顿迭代拟合 ``sigmoid(a * logit(p) + b)``。

    非正斜率会逆转或破坏父模型的排序，因此将其报告为不可用候选，
    而不是静默修复。
    """
    x = np.asarray([_logit(p) for p in probabilities], dtype=np.float64)
    y = np.asarray([int(label) for label in labels], dtype=np.float64)
    design = np.column_stack([x, np.ones_like(x)])
    weights = np.asarray([1.0, 0.0], dtype=np.float64)
    for _ in range(100):
        scores = np.clip(design @ weights, -30.0, 30.0)
        fitted = 1.0 / (1.0 + np.exp(-scores))
        gradient = design.T @ (fitted - y) / len(y)
        curvature = (design * (fitted * (1.0 - fitted))[:, None]).T @ design / len(y)
        curvature += np.eye(2) * 1e-9
        try:
            step = np.linalg.solve(curvature, gradient)
        except np.linalg.LinAlgError:
            return {"valid": False, "reason": "验证集上 sigmoid 拟合不可求解", "parameters": None}
        weights -= step
        if float(np.max(np.abs(step))) < 1e-12:
            break
    slope, intercept = float(weights[0]), float(weights[1])
    if not math.isfinite(slope) or not math.isfinite(intercept) or slope <= 0:
        return {
            "valid": False,
            "reason": f"验证集上 sigmoid 斜率为 {slope:.6g}，非正斜率会破坏父模型排序",
            "parameters": {"a": slope, "b": intercept},
        }
    return {"valid": True, "reason": None, "parameters": {"a": slope, "b": intercept}}


def fit_isotonic(probabilities, labels):
    model = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
    model.fit(np.asarray(probabilities, dtype=np.float64),
              np.asarray([int(label) for label in labels], dtype=np.float64))
    x = getattr(model, "X_thresholds_", None)
    y = getattr(model, "y_thresholds_", None)
    if x is None or y is None:
        x = np.asarray(model.X_, dtype=np.float64).ravel()
        y = np.asarray(model.y_, dtype=np.float64)
    x_values, y_values = [float(value) for value in np.asarray(x).ravel()], [float(value)
                                                                             for value in np.asarray(y).ravel()]
    if not x_values or len(x_values) != len(y_values):
        return {"valid": False, "reason": "验证集上 isotonic 拟合没有可用阈值点", "parameters": None}
    strict = all(right > left for left, right in zip(y_values, y_values[1:]))
    return {
        "valid": True,
        "reason": None,
        "parameters": {"x": x_values, "y": y_values},
        "strictlyMonotonic": strict,
    }


def apply_calibrator(calibrator, probabilities):
    method = calibrator.get("method")
    values = np.asarray([float(value) for value in probabilities], dtype=np.float64)
    if not np.isfinite(values).all() or (values < 0).any() or (values > 1).any():
        raise BaselineError("CALIBRATION_INVALID", "待校准分数必须是有限概率")
    if method == PLATT:
        parameters = calibrator.get("parameters") or {}
        a, b = parameters.get("a"), parameters.get("b")
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            raise BaselineError("CALIBRATION_INVALID", "Platt 校准器参数缺失")
        result = np.asarray([_sigmoid(float(a) * _logit(p) + float(b)) for p in values],
                            dtype=np.float64)
    elif method == ISOTONIC:
        parameters = calibrator.get("parameters") or {}
        x, y = parameters.get("x"), parameters.get("y")
        if (not isinstance(x, list) or not isinstance(y, list) or not x or len(x) != len(y)
                or any(not isinstance(value, (int, float)) for value in x + y)):
            raise BaselineError("CALIBRATION_INVALID", "isotonic 校准器阈值点缺失")
        result = np.interp(values, np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64))
    else:
        raise BaselineError("CALIBRATION_INVALID", f"未知校准方法：{method}")
    result = np.clip(result, 0.0, 1.0)
    if not np.isfinite(result).all():
        raise BaselineError("CALIBRATION_INVALID", "校准器输出不是有限概率")
    return result


def calibration_problem(entry):
    """当校准声明自身不一致时返回稳定的原因。

    这里只检查声明本身。实际流水线是否为匹配的校准封装由
    ``calibration_pipeline_problem`` 检查。
    """
    if not isinstance(entry, dict):
        return "校准声明必须是对象"
    if entry.get("format") != CALIBRATION_FORMAT:
        return "校准格式无效"
    method = entry.get("method")
    if not isinstance(method, str) or method not in METHOD_LABELS:
        return f"校准方法无效：{method}"
    if entry.get("methodLabel") != METHOD_LABELS[method]:
        return "校准方法名称与校准方法不一致"
    calibrator = entry.get("calibrator")
    if not isinstance(calibrator, dict) or calibrator.get("method") != method:
        return "校准器声明与校准方法不一致"
    parameters = calibrator.get("parameters")
    if not isinstance(parameters, dict):
        return "校准器参数缺失"
    if method == PLATT:
        slope, intercept = parameters.get("a"), parameters.get("b")
        if (isinstance(slope, bool) or isinstance(intercept, bool)
                or not isinstance(slope, (int, float)) or not isinstance(intercept, (int, float))
                or not math.isfinite(float(slope)) or not math.isfinite(float(intercept))):
            return "Platt 校准器参数缺失或无效"
        if float(slope) <= 0:
            return "Platt 校准器斜率必须为正，不能破坏父模型排序"
    else:
        x, y = parameters.get("x"), parameters.get("y")
        if (not isinstance(x, list) or not isinstance(y, list) or not x or len(x) != len(y)
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(float(value)) for value in x + y)):
            return "isotonic 校准器阈值点缺失或无效"
        x_values, y_values = [float(value) for value in x], [float(value) for value in y]
        if any(right <= left for left, right in zip(x_values, x_values[1:])):
            return "isotonic 校准器阈值点必须严格递增"
        if any(right < left for left, right in zip(y_values, y_values[1:])):
            return "isotonic 校准器输出必须单调不减"
        if any(value < 0.0 or value > 1.0 for value in y_values):
            return "isotonic 校准器输出必须是概率"
    try:
        apply_calibrator(calibrator, [0.5])
    except BaselineError as exc:
        return f"校准器参数无法应用：{exc}"
    digest = entry.get("calibratorSha256")
    if not isinstance(digest, str) or not _HEX64.fullmatch(digest):
        return "校准器哈希无效"
    if digest != calibrator_sha256(calibrator):
        return "校准器哈希与参数不一致"
    parent_model_id = entry.get("parentModelId")
    if not isinstance(parent_model_id, str) or not parent_model_id:
        return "缺少父模型标识"
    parent_run_id = entry.get("parentRunId")
    if not isinstance(parent_run_id, str) or not parent_run_id:
        return "缺少父运行标识"
    parent_sha = entry.get("parentModelSha256")
    if not isinstance(parent_sha, str) or not _HEX64.fullmatch(parent_sha):
        return "父模型文件哈希无效"
    if entry.get("selectionCompared") not in CALIBRATION_COMPARISONS:
        return "校准器选择依据无效"
    return None


def _candidate(method, probabilities, labels):
    if method == PLATT:
        fit = fit_platt(probabilities, labels)
    else:
        fit = fit_isotonic(probabilities, labels)
    candidate = {
        "method": method,
        "label": METHOD_LABELS[method],
        "valid": bool(fit["valid"]),
        "reason": fit["reason"],
        "parameters": fit["parameters"],
        "strictlyMonotonic": bool(fit.get("strictlyMonotonic", True)) if fit["valid"] else None,
    }
    if not fit["valid"]:
        return candidate
    calibrator = {"method": method, "parameters": fit["parameters"]}
    calibrated = apply_calibrator(calibrator, probabilities)
    if method == PLATT:
        _, first_indices = np.unique(probabilities, return_index=True)
        if (np.diff(calibrated[first_indices]) <= 0).any():
            candidate.update(valid=False, strictlyMonotonic=False,
                             reason="验证集上的不同父分数因数值精度产生并列")
            return candidate
    candidate["validation"] = probability_report(
        [{"label": label} for label in labels], calibrated, label="验证分区（校准后）")
    candidate["calibratorSha256"] = calibrator_sha256(calibrator)
    return candidate


def _selection_key(candidate):
    report = candidate["validation"]
    return round(report["brier"], 12), report["logLoss"]


def choose_candidate(candidates):
    """应用固定的验证集比较规则，并报告由哪一级决定。

    候选必须可用且带有已计算的验证报告。Brier 并列时由 log loss 决定，
    无论哪个候选恰好排在前面；只有两项指标都精确并列时，才回退到
    单调的 Platt 校准器。
    """
    ordered = sorted(candidates, key=_selection_key)
    chosen = ordered[0]
    compared = "brier"
    if len(ordered) > 1:
        best_brier, best_log_loss = _selection_key(chosen)
        second_brier, second_log_loss = _selection_key(ordered[1])
        if best_brier == second_brier:
            if best_log_loss == second_log_loss:
                chosen = next(candidate for candidate in candidates
                              if candidate.get("method") == PLATT)
                compared = "platt-tie-break"
            else:
                compared = "logLoss"
    return chosen, compared


def select_calibrator(validation_records, validation_probabilities):
    """在验证集上拟合两个候选并应用固定选择规则。"""
    gate = availability(validation_records)
    if gate["status"] != "available":
        return {"status": "unavailable", "reason": gate["reason"], "gate": gate,
                "rule": SELECTION_RULE, "candidates": [], "method": None, "calibrator": None}
    labels = [int(record["label"]) for record in validation_records]
    candidates = [_candidate(PLATT, validation_probabilities, labels),
                  _candidate(ISOTONIC, validation_probabilities, labels)]
    usable = [candidate for candidate in candidates if candidate["valid"]]
    if not usable:
        return {
            "status": "unavailable",
            "reason": "两种校准器在验证集上均不可用：" + "；".join(
                f"{candidate['label']} {candidate['reason']}" for candidate in candidates),
            "gate": gate,
            "rule": SELECTION_RULE,
            "candidates": candidates,
            "method": None,
            "calibrator": None,
        }
    chosen, compared = choose_candidate(usable)
    calibrator = {"method": chosen["method"], "parameters": chosen["parameters"]}
    return {
        "status": "selected",
        "reason": None,
        "gate": gate,
        "rule": SELECTION_RULE,
        "compared": compared,
        "method": chosen["method"],
        "methodLabel": chosen["label"],
        "calibrator": calibrator,
        "calibratorSha256": calibrator_sha256(calibrator),
        "candidates": candidates,
    }


def ranking_impact(records, before, after):
    """用相同的并列规则比较同一批成员的排序指标。"""
    before_metrics = evaluate([dict(record) for record in records], list(before), "metric-set-v2")
    after_metrics = evaluate([dict(record) for record in records], list(after), "metric-set-v2")
    groups = {}
    for raw, calibrated in zip(before, after, strict=True):
        groups.setdefault(float(calibrated), []).append(float(raw))
    created = [values for values in groups.values()
               if len(values) > 1 and len(set(values)) > 1]
    ties = {
        "createdRecords": sum(len(values) for values in created),
        "groups": len(created),
        "maxGroup": max((len(values) for values in created), default=0),
    }

    def project(metrics):
        return {name: metrics[name] for name in (
            "averagePrecision", "popt", "recall20Loc", "ifa", "rocAuc", "confusion",
        ) if name in metrics}

    return {
        "members": len(records),
        "tieRule": "risk-desc,time-desc,id-asc",
        "before": project(before_metrics),
        "after": project(after_metrics),
        "ties": ties,
    }


class CalibratedPipeline(Pipeline):
    """正类概率经过校准器的父流水线。

    继承 ``Pipeline`` 可让所有现有加载器、特征变换、解释适配器和产物检查
    保持不变地继续工作。
    """

    def __init__(self, steps, *, calibrator=None, parent_model_sha256=None,
                 parent_run_id=None, calibration_version=CALIBRATION_FORMAT):
        super().__init__(steps=steps)
        self.calibrator = calibrator
        self.parent_model_sha256 = parent_model_sha256
        self.parent_run_id = parent_run_id
        self.calibration_version = calibration_version

    def predict_proba(self, X, **kwargs):
        raw = np.asarray(super().predict_proba(X, **kwargs), dtype=np.float64)
        positive = list(self.classes_).index(1)
        calibrated = apply_calibrator(self.calibrator, raw[:, positive])
        result = np.empty_like(raw)
        result[:, positive] = calibrated
        result[:, 1 - positive] = 1.0 - calibrated
        return result


def calibration_pipeline_problem(model, entry):
    """要求已加载的流水线是条目声明的校准封装。"""
    if not isinstance(model, CalibratedPipeline):
        return "模型流水线不是校准封装"
    if model.calibration_version != entry.get("format"):
        return "校准封装格式与声明不一致"
    if model.calibrator != entry.get("calibrator"):
        return "校准封装参数与声明不一致"
    if model.parent_model_sha256 != entry.get("parentModelSha256"):
        return "校准封装父模型哈希与声明不一致"
    if model.parent_run_id != entry.get("parentRunId"):
        return "校准封装父运行与声明不一致"
    return None


def verify_calibration(model, config, summary):
    """交叉核对运行声明、摘要和已加载的流水线。

    携带空校准块或伪造校准块的普通模型会被拒绝，不会被登记或作为校准模型
    提供服务；缺少声明的校准封装同样被拒绝。返回已校验的声明；普通模型返回
    ``None``。失败信息会指出运行，但绝不暴露产物路径。
    """
    run_id = summary.get("runId") if isinstance(summary, dict) else None
    prefix = f"运行 {str(run_id)[:12]} " if isinstance(run_id, str) and run_id else ""
    declared = config.get("calibration")
    recorded = summary.get("calibration") if isinstance(summary, dict) else None
    if declared is None and recorded is None:
        if isinstance(model, CalibratedPipeline):
            raise BaselineError("ARTIFACT_INVALID", f"{prefix}校准封装缺少校准声明")
        return None
    if declared is None or recorded is None:
        raise BaselineError("ARTIFACT_INVALID", f"{prefix}校准声明与运行摘要或模型封装不一致")
    problem = calibration_problem(declared)
    if problem is not None:
        raise BaselineError("ARTIFACT_INVALID", f"{prefix}校准声明无效：{problem}")
    if not isinstance(recorded, dict):
        raise BaselineError("ARTIFACT_INVALID", f"{prefix}运行摘要中的校准声明无效")
    for field in ("format", "parentModelId", "parentRunId", "parentModelSha256",
                  "method", "calibrator", "calibratorSha256"):
        if recorded.get(field) != declared.get(field):
            raise BaselineError("ARTIFACT_INVALID",
                                f"{prefix}运行摘要中的校准字段与声明不一致：{field}")
    problem = calibration_pipeline_problem(model, declared)
    if problem is not None:
        raise BaselineError("ARTIFACT_INVALID", f"{prefix}{problem}")
    return declared



def _records_by_id(records):
    return {record["id"]: record for record in records}


def build_calibrated_run(parent_snapshot, parent_payload, parent_directory, partitions, output, *,
                         partition_records, created_at):
    """在父模型旁写入并校验一个自包含的校准运行。

    ``partitions`` 是父模型的切分摘要（每个分区的 id），
    ``partition_records`` 将分区名映射到重建的数据集记录。
    """
    output = Path(output)
    parent_directory = Path(parent_directory)
    parent_manifest = parent_snapshot.manifest
    parent_config = parent_manifest["config"]
    schema = parent_snapshot.schema
    metric_set = parent_config.get("metricSet")
    partition_order = ("train", "validation", "test")
    for name in partition_order:
        expected = list((partitions.get(name) or {}).get("ids") or [])
        actual = [record["id"] for record in partition_records.get(name) or []]
        if not expected or actual != expected:
            raise BaselineError("CALIBRATION_UNAVAILABLE",
                                f"{name} 分区成员与父运行冻结成员不一致，不能校准")
    raw = {name: predict_risks(parent_snapshot.model, partition_records[name], schema)
           for name in partition_order}
    validation_records = partition_records["validation"]
    selection = select_calibrator(validation_records, raw["validation"])
    if selection["status"] != "selected":
        raise BaselineError("CALIBRATION_UNAVAILABLE", selection["reason"])
    selected_candidate = next(candidate for candidate in selection["candidates"]
                              if candidate["method"] == selection["method"])
    calibrator = selection["calibrator"]
    calibrated = {name: [float(value) for value in apply_calibrator(calibrator, raw[name])]
                  for name in partition_order}
    test_before = probability_report(partition_records["test"], raw["test"], label="测试分区（校准前）")
    test_after = probability_report(partition_records["test"], calibrated["test"],
                                    label="测试分区（校准后）")
    if test_before["status"] != "computed":
        raise BaselineError("CALIBRATION_UNAVAILABLE",
                            f"测试分区不可用于报告：{test_before['reason']}")
    ranking = ranking_impact(partition_records["test"], raw["test"], calibrated["test"])
    calibrator_hash = selection["calibratorSha256"]
    calibration_identity = {
        "format": CALIBRATION_FORMAT,
        "parentModelId": parent_payload["modelId"],
        "parentName": parent_payload.get("name"),
        "parentRunId": parent_payload.get("artifactRunId"),
        "parentModelSha256": parent_payload.get("sha256"),
        "method": selection["method"],
        "methodLabel": selection["methodLabel"],
        "calibrator": calibrator,
        "calibratorSha256": calibrator_hash,
        "selectionRule": selection["rule"],
        "selectionCompared": selection["compared"],
        "candidates": selection["candidates"],
        "validation": {
            "records": len(validation_records),
            "positives": sum(int(record["label"]) for record in validation_records),
            "negatives": len(validation_records) - sum(int(record["label"]) for record in validation_records),
            "brier": selected_candidate["validation"]["brier"],
            "logLoss": selected_candidate["validation"]["logLoss"],
        },
        "test": {
            "records": test_before["records"],
            "positives": test_before["positives"],
            "negatives": test_before["negatives"],
            "before": test_before,
            "after": test_after,
        },
        "ranking": ranking,
        "thresholds": THRESHOLD_NOTE,
    }

    started = time.perf_counter()
    output.mkdir(parents=True)
    for name in ("source.json", "split.json", "test-input.json", "test-labels.json"):
        (output / name).write_bytes((parent_directory / name).read_bytes())
    pipeline = CalibratedPipeline(
        parent_snapshot.model.steps,
        calibrator=calibrator,
        parent_model_sha256=parent_payload.get("sha256"),
        parent_run_id=parent_payload.get("artifactRunId"),
    )
    joblib.dump(pipeline, output / "model.joblib")
    test_records = partition_records["test"]
    if [record["id"] for record in test_records] != [record["id"] for record in parent_snapshot.records]:
        raise BaselineError("CALIBRATION_UNAVAILABLE", "测试分区成员与父运行测试输入不一致")
    test_calibrated = calibrated["test"]
    write_json(output / "reference-predictions.json",
               [{"id": record["id"], "risk": float(risk)}
                for record, risk in zip(test_records, test_calibrated, strict=True)])
    metrics = evaluate([dict(record) for record in test_records], test_calibrated, metric_set)
    write_json(output / "metrics.json", metrics)
    metrics_by_partition = {
        name: evaluate([dict(record) for record in partition_records[name]], calibrated[name], metric_set)
        for name in partition_order
    }
    trend = trend_service.build_trend_buckets(
        {name: partition_records[name] for name in partition_order}, calibrated["test"])
    duration = round(time.perf_counter() - started, 6)
    parent_summary = parent_snapshot.summary
    model = parent_summary.get("model") or {}
    summary = dict(parent_summary)
    for key in ("trainingHistory", "training-history.json"):
        summary.pop(key, None)
    summary.update({
        "runId": None,
        "modelSha256": None,
        "metrics": metrics,
        "metricsByPartition": metrics_by_partition,
        trend_service.TREND_KEY: trend,
        "trainingSeconds": duration,
        "trainingPerformance": {
            "durationSeconds": duration,
            "trainingRecords": len(validation_records),
            "recordsPerSecond": (len(validation_records) / duration if duration > 0 else None),
            "kind": "probability-calibration",
        },
        "model": {
            "id": f"{model.get('id') or parent_payload.get('method')}@{CALIBRATION_FORMAT}",
            "name": f"{model.get('name') or parent_payload.get('name') or '模型'}"
                    f"（{selection['methodLabel']}校准）",
        },
        "calibration": dict(
            calibration_identity,
            createdAt=created_at,
            durationSeconds=duration,
            environment=environment(("numpy", "scipy", "scikit-learn", "joblib")),
        ),
        "limitations": [
            "输出为校准后概率，只调整提交级概率尺度；不改变父模型的排序证据与标签口径。",
            *[value for value in (parent_summary.get("limitations") or [])
              if isinstance(value, str)],
        ],
    })
    write_json(output / "summary.json", summary)
    files = {name: sha256((output / name).read_bytes()) for name in CORE_FILES}
    config = dict(parent_config)
    config["calibration"] = calibration_identity
    config["modelSha256"] = files["model.joblib"]
    config["coreFiles"] = dict(files)
    config["sourceCode"] = dict(parent_config.get("sourceCode") or {},
                                **source_hashes(
                                    {"calibration.py": "jit_baseline.ml.calibration"}))
    run_id = _identity(config)
    summary["runId"] = run_id
    summary["modelSha256"] = files["model.joblib"]
    write_json(output / "summary.json", summary)
    files["summary.json"] = sha256((output / "summary.json").read_bytes())
    manifest = {
        "schema": 1,
        "runId": run_id,
        "config": config,
        "files": files,
        "generatedAt": created_at,
        "command": (f"python -m jit_baseline.cli calibrate --parent {parent_payload['modelId']}"
                    f" --method {selection['method']}"),
    }
    write_json(output / "manifest.json", manifest)
    from .artifacts import verify_run
    verify_run(output)
    return {"runId": run_id, "manifest": manifest, "summary": summary,
            "calibration": calibration_identity}


def _identity(value):
    return sha256(_canonical(value).encode("utf-8"))
