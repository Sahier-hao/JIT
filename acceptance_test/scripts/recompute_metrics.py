"""独立复算冻结测试分区指标，不调用应用服务。

输入是一个已登记模型产物目录：
    manifest.json / summary.json / metrics.json / split.json
    test-input.json / test-labels.json / reference-predictions.json

复算内容：
* 用 joblib 加载 model.joblib，对测试输入重新打分；
* 用 scikit-learn 从真实标签与复算分数计算混淆矩阵、Accuracy、Precision、
  Recall、F1、ROC-AUC、Average Precision；
* 与产物声明指标、参考预测分数逐条对照；
* 若存在界面验收保存的 API 评估 JSON，也与其阈值 0.5 的计数对照。

输出只写仓库相对标识，不写本机绝对路径。
"""
import argparse
import json
import math
import sys
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _read_optional(path):
    path = Path(path)
    return _load(path) if path.is_file() else None


def _value(metric):
    if isinstance(metric, dict):
        return metric.get("value")
    return metric


def recompute(artifact_dir, api_evaluation):
    manifest = _load(artifact_dir / "manifest.json")
    summary = _load(artifact_dir / "summary.json")
    metrics = _load(artifact_dir / "metrics.json")
    split = _load(artifact_dir / "split.json")
    test_input = _load(artifact_dir / "test-input.json")
    test_labels = _load(artifact_dir / "test-labels.json")
    reference = _load(artifact_dir / "reference-predictions.json")

    records = test_input["records"]
    labels_by_id = {item["id"]: int(item["label"]) for item in test_labels}
    reference_by_id = {item["id"]: float(item["risk"]) for item in reference}
    test_ids = list(split["partitions"]["test"]["ids"])
    if set(labels_by_id) != set(test_ids):
        raise SystemExit("测试标签成员与 split.json 的 test 分区不一致")
    if set(reference_by_id) != set(test_ids):
        raise SystemExit("参考预测成员与 split.json 的 test 分区不一致")

    ordered = [next(item for item in records if item["id"] == record_id) for record_id in test_ids]
    matrix = np.asarray([item["features"] for item in ordered], dtype=float)
    labels = np.asarray([labels_by_id[record_id] for record_id in test_ids], dtype=int)

    model = joblib.load(artifact_dir / "model.joblib")
    scores = np.asarray(model.predict_proba(matrix)[:, 1], dtype=float)
    reference_scores = np.asarray([reference_by_id[record_id] for record_id in test_ids], dtype=float)

    threshold = float(metrics.get("threshold", 0.5))
    predicted = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(labels, predicted, labels=[0, 1]).ravel()
    positives = int(labels.sum())
    negatives = int(len(labels) - positives)

    artifact_confusion = metrics.get("confusion") or {}
    artifact_metrics = {
        "accuracy": (artifact_confusion.get("tp", 0) + artifact_confusion.get("tn", 0))
        / max(1, sum(artifact_confusion.values())),
        "precision": _value(metrics.get("precision")),
        "recall": _value(metrics.get("recall")),
        "f1": _value(metrics.get("f1")),
        "rocAuc": _value(metrics.get("rocAuc")),
        "averagePrecision": _value(metrics.get("averagePrecision")),
    }

    result = {
        "format": "acceptance-metric-recomputation-v1",
        "model": {
            "artifactKey": manifest.get("config", {}).get("datasetVersion") and artifact_dir.name,
            "runId": manifest.get("runId"),
            "modelSha256": manifest.get("config", {}).get("modelSha256"),
            "method": manifest.get("config", {}).get("algorithmVersion"),
            "featureSchemaVersion": manifest.get("config", {}).get("schema"),
            "datasetVersion": manifest.get("config", {}).get("datasetVersion"),
        },
        "split": {
            "preset": split.get("policy", {}).get("id"),
            "memberSha256": split.get("policy", {}).get("memberSha256"),
            "rule": split.get("rule"),
            "partition": "test",
            "partitionCount": len(test_ids),
            "partitionStart": split["partitions"]["test"].get("start"),
            "partitionEnd": split["partitions"]["test"].get("end"),
        },
        "samples": {
            "records": len(labels),
            "positives": positives,
            "negatives": negatives,
            "threshold": threshold,
        },
        "recomputed": {
            "confusion": {"tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn)},
            "accuracy": float(accuracy_score(labels, predicted)),
            "precision": float(precision_score(labels, predicted, zero_division=0)),
            "recall": float(recall_score(labels, predicted, zero_division=0)),
            "f1": float(f1_score(labels, predicted, zero_division=0)),
            "rocAuc": float(roc_auc_score(labels, scores)),
            "averagePrecision": float(average_precision_score(labels, scores)),
        },
        "declared": {
            "summaryRunId": summary.get("runId"),
            "confusion": artifact_confusion,
            "metrics": artifact_metrics,
        },
        "comparison": {
            "referencePredictionMaxAbsDiff": float(np.max(np.abs(scores - reference_scores))),
            "metricMaxAbsDiff": float(max(
                abs(result_value - declared_value)
                for result_value, declared_value in (
                    (float(accuracy_score(labels, predicted)), artifact_metrics["accuracy"]),
                    (float(precision_score(labels, predicted, zero_division=0)), artifact_metrics["precision"]),
                    (float(recall_score(labels, predicted, zero_division=0)), artifact_metrics["recall"]),
                    (float(f1_score(labels, predicted, zero_division=0)), artifact_metrics["f1"]),
                    (float(roc_auc_score(labels, scores)), artifact_metrics["rocAuc"]),
                    (float(average_precision_score(labels, scores)), artifact_metrics["averagePrecision"]),
                )
            )),
        },
        "apiEvaluation": None,
    }

    if api_evaluation:
        counts = api_evaluation.get("counts") or {}
        result["apiEvaluation"] = {
            "batchId": api_evaluation.get("batchId"),
            "modelId": (api_evaluation.get("model") or {}).get("modelId"),
            "runId": (api_evaluation.get("model") or {}).get("runId"),
            "datasetVersion": api_evaluation.get("datasetVersion"),
            "partition": api_evaluation.get("partition"),
            "splitPreset": api_evaluation.get("splitPreset"),
            "memberSha256": api_evaluation.get("memberSha256"),
            "threshold": api_evaluation.get("threshold"),
            "counts": counts,
            "confusion": api_evaluation.get("confusion"),
            "precision": api_evaluation.get("precision"),
            "recall": api_evaluation.get("recall"),
            "f1": api_evaluation.get("f1"),
            "matchesRecomputation": all((
                (api_evaluation.get("confusion") or {}).get("tp") == int(tp),
                (api_evaluation.get("confusion") or {}).get("fp") == int(fp),
                (api_evaluation.get("confusion") or {}).get("tn") == int(tn),
                (api_evaluation.get("confusion") or {}).get("fn") == int(fn),
                counts.get("positives") == positives,
                counts.get("negatives") == negatives,
            )),
        }
        api_accuracy = (
            (api_evaluation.get("confusion") or {}).get("tp", 0)
            + (api_evaluation.get("confusion") or {}).get("tn", 0)
        ) / max(1, sum((api_evaluation.get("confusion") or {}).values()))
        result["apiEvaluation"]["accuracy"] = api_accuracy
        result["apiEvaluation"]["accuracyMatches"] = math.isclose(
            api_accuracy, float(accuracy_score(labels, predicted)), rel_tol=0, abs_tol=1e-12)

    return result


def main():
    parser = argparse.ArgumentParser(description="复算冻结测试分区指标")
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--artifact-key", default="jit-current-v2-pooled-logistic-regression-l2-v1")
    parser.add_argument("--api-evaluation", type=Path,
                        default=ROOT / "acceptance_test/execution_records/metrics/api-evaluation.json")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "acceptance_test/execution_records/metrics/recomputation.json")
    args = parser.parse_args()

    artifact_dir = (args.artifact_root / args.artifact_key).resolve()
    if not (artifact_dir / "model.joblib").is_file():
        raise SystemExit(f"模型产物不存在：{args.artifact_key}")
    result = recompute(artifact_dir, _read_optional(args.api_evaluation))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
