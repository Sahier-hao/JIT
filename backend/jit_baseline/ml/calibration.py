"""Post-hoc probability calibration for registered numeric models.

Only the frozen validation partition may fit or select a calibrator. The test
partition is used exclusively for reporting. A calibrated model is a new
self-contained run bound to its parent identity; the parent artifact is never
modified.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.pipeline import Pipeline

from .. import trends as trend_service
from ..core.source_fingerprint import source_hashes
from ..data import BaselineError, sha256
from .artifacts import CORE_FILES, environment, write_json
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


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def calibrator_sha256(calibrator):
    return sha256(_canonical(calibrator).encode("utf-8"))


def gate_counts(count, positives, negatives):
    """Apply the fixed sample gate to already-counted partitions."""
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
    """Return the fixed sample gate shared by fitting and reporting."""
    count = len(records)
    positives = sum(1 for record in records if record.get("label") == 1)
    return gate_counts(count, positives, count - positives)


def brier_score(probabilities, labels):
    return sum((float(p) - int(y)) ** 2 for p, y in zip(probabilities, labels, strict=True)) / len(labels)


def log_loss(probabilities, labels):
    total = 0.0
    for p, y in zip(probabilities, labels, strict=True):
        value = min(1.0 - _LOG_LOSS_EPS, max(_LOG_LOSS_EPS, float(p)))
        total += -(math.log(value) if int(y) == 1 else math.log(1.0 - value))
    return total / len(labels)


def reliability_buckets(probabilities, labels, *, bins=10):
    """Ten equal-width probability buckets with observed and predicted rates."""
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
    """Brier, log loss, ECE and a reliability table for one fixed member set."""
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
    clipped = min(1.0 - _EPS, max(_EPS, float(probability)))
    return math.log(clipped / (1.0 - clipped))


def fit_platt(probabilities, labels):
    """Fit ``sigmoid(a * logit(p) + b)`` with deterministic Newton steps.

    A non-positive slope would reverse or destroy the parent ordering, so it is
    reported as an unusable candidate instead of being silently repaired.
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
    candidate["validation"] = probability_report(
        [{"label": label} for label in labels], calibrated, label="验证分区（校准后）")
    candidate["calibratorSha256"] = calibrator_sha256(calibrator)
    return candidate


def select_calibrator(validation_records, validation_probabilities):
    """Fit both candidates on validation and apply the fixed selection rule."""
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

    def key(candidate):
        report = candidate["validation"]
        return (round(report["brier"], 12), round(report["logLoss"], 12))

    ordered = sorted(usable, key=key)
    best, second = ordered[0], ordered[1] if len(ordered) > 1 else None
    compared = "brier"
    chosen = best
    if second is not None and key(second)[0] == key(best)[0]:
        if key(second)[1] < key(best)[1]:
            chosen, compared = second, "logLoss"
        elif key(second)[1] == key(best)[1]:
            chosen = next(candidate for candidate in usable if candidate["method"] == PLATT)
            compared = "platt-tie-break"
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
    """Compare ordering metrics on the same members with the same tie rule."""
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
    """A parent pipeline whose positive-class probabilities pass a calibrator.

    Subclassing ``Pipeline`` keeps every existing loader, feature transform,
    explanation adapter and artifact check working unchanged.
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


def _records_by_id(records):
    return {record["id"]: record for record in records}


def build_calibrated_run(parent_snapshot, parent_payload, parent_directory, partitions, output, *,
                         partition_records, created_at):
    """Write and verify a self-contained calibrated run next to the parent.

    ``partitions`` is the parent split summary (ids per partition) and
    ``partition_records`` maps partition name to rebuilt dataset records.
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
