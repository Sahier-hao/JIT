# 文件导读：recompute_metrics.py —— 冻结测试分区指标独立复算（AC-M-01）
# 用途：不启动应用服务，直接用 joblib 加载 model.joblib 对冻结测试输入重新打分，
#       再用 scikit-learn 独立计算混淆矩阵与 Accuracy / Precision / Recall / F1 /
#       ROC-AUC / Average Precision 共 6 项指标，并与产物声明指标、参考预测分数、
#       界面验收保存的 API 评估 JSON（阈值 0.50）逐项对照。
# 对应验收项：AC-M-01（冻结测试分区独立复算），并为 AC-D-03 的评估计数提供旁证。
# 依赖：joblib、numpy、scikit-learn。
# 运行方式（仓库根目录）：
#   backend/.venv/Scripts/python.exe acceptance_test/scripts/recompute_metrics.py \
#       --artifact-root backend/.cache/acceptance-runtime/artifacts \
#       --output acceptance_test/execution_records/metrics/recomputation.json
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
# 仓库根目录；默认的 API 评估输入与复算输出路径都基于它拼接。
sys.path.insert(0, str(ROOT / "backend"))
# 沿用验收脚本的统一约定把 backend 加入模块搜索路径；本脚本复算只依赖 joblib/numpy/sklearn，不导入后端代码。


def _load(path):
# 读取 UTF-8 JSON 文件（产物目录中的 manifest/summary/metrics/split 等）。
    return json.loads(path.read_text(encoding="utf-8"))


def _read_optional(path):
# 读取可选 JSON：文件不存在返回 None，不当作错误。
    path = Path(path)
    return _load(path) if path.is_file() else None


def _value(metric):
# metrics.json 中指标可能是裸数字，也可能是 {"value": 数值} 结构，这里统一取出数值。
    if isinstance(metric, dict):
        return metric.get("value")
    return metric


def recompute(artifact_dir, api_evaluation):
# 核心复算函数：输入产物目录与可选的 API 评估 JSON，返回可写入 recomputation.json 的字典。
# 输出只包含仓库相对标识（产物目录名、提交哈希等），不写本机绝对路径。
    manifest = _load(artifact_dir / "manifest.json")
    summary = _load(artifact_dir / "summary.json")
    metrics = _load(artifact_dir / "metrics.json")
    split = _load(artifact_dir / "split.json")
    test_input = _load(artifact_dir / "test-input.json")
    test_labels = _load(artifact_dir / "test-labels.json")
    reference = _load(artifact_dir / "reference-predictions.json")
    # 读入冻结测试分区的输入特征、真实标签、参考预测分数，以及产物声明指标与分区信息。

    records = test_input["records"]
    labels_by_id = {item["id"]: int(item["label"]) for item in test_labels}
    reference_by_id = {item["id"]: float(item["risk"]) for item in reference}
    # 以样本 id 为键建立标签与参考分数索引，后文按 split.json 中 test 分区的顺序对齐。
    test_ids = list(split["partitions"]["test"]["ids"])
    # 成员校验：标签集合与参考预测集合都必须与 split.json 的 test 分区完全一致，
    # 防止分区被替换或漏行后仍然算出“看似合理”的指标。
    if set(labels_by_id) != set(test_ids):
        raise SystemExit("测试标签成员与 split.json 的 test 分区不一致")
    if set(reference_by_id) != set(test_ids):
        raise SystemExit("参考预测成员与 split.json 的 test 分区不一致")

    ordered = [next(item for item in records if item["id"] == record_id) for record_id in test_ids]
    # 按 test_ids 顺序排列特征矩阵与标签向量，保证与训练/评估时的行顺序一致。
    matrix = np.asarray([item["features"] for item in ordered], dtype=float)
    labels = np.asarray([labels_by_id[record_id] for record_id in test_ids], dtype=int)
    # 加载训练好的模型（joblib），predict_proba[:, 1] 取“有缺陷（正类）”的概率作为风险分。

    model = joblib.load(artifact_dir / "model.joblib")
    scores = np.asarray(model.predict_proba(matrix)[:, 1], dtype=float)
    # scores 是本次独立复算得到的连续风险分；reference_scores 是产物生成时保存的参考分。
    reference_scores = np.asarray([reference_by_id[record_id] for record_id in test_ids], dtype=float)
    # 参考分数用于核对当前环境重新打分与产物生成时完全一致（正常应小于 1e-12）。

    threshold = float(metrics.get("threshold", 0.5))
    # 判定阈值：优先读取产物 metrics.json 中记录的阈值，缺省为 0.50。
    predicted = (scores >= threshold).astype(int)
    # 分数 >= 阈值 判为预测正类（1），否则为负类（0）；分类指标都基于这个阈值化结果。
    tn, fp, fn, tp = confusion_matrix(labels, predicted, labels=[0, 1]).ravel()
    # 混淆矩阵四格（sklearn 固定返回顺序 TN, FP, FN, TP；labels=[0, 1] 保证两行两列都存在）：
    #   TP 真阳性 = 真实有缺陷且预测达到阈值；FP 假阳性 = 真实无缺陷却预测达到阈值；
    #   TN 真阴性 = 真实无缺陷且预测未达到阈值；FN 假阴性 = 真实有缺陷却预测未达到阈值。
    positives = int(labels.sum())
    negatives = int(len(labels) - positives)
    # 真实标签口径的正负样本数：正例 = 标签之和，负例 = 总数 - 正例。

    artifact_confusion = metrics.get("confusion") or {}
    # 产物声明值：accuracy 由声明混淆矩阵的 (tp + tn) / 总数推算，其余 5 项直接取 metrics.json。
    artifact_metrics = {
        "accuracy": (artifact_confusion.get("tp", 0) + artifact_confusion.get("tn", 0))
        / max(1, sum(artifact_confusion.values())),
        "precision": _value(metrics.get("precision")),
        "recall": _value(metrics.get("recall")),
        "f1": _value(metrics.get("f1")),
        "rocAuc": _value(metrics.get("rocAuc")),
        "averagePrecision": _value(metrics.get("averagePrecision")),
    }

    # 6 项复算指标（全部由 sklearn 基于真实标签 labels 与本脚本重新计算的分数得到）：
    #   Accuracy          = (TP + TN) / (TP + FP + TN + FN)，整体判对的比例；
    #   Precision         = TP / (TP + FP)，预测为有缺陷的样本中真正有缺陷的比例（零除按 0）；
    #   Recall            = TP / (TP + FN)，真实有缺陷的样本中被找出的比例（零除按 0）；
    #   F1                = 2 * Precision * Recall / (Precision + Recall)，精确率与召回率的调和平均；
    #   ROC-AUC           = roc_auc_score(labels, scores)，用连续风险分衡量排序能力，与阈值无关；
    #   Average Precision = average_precision_score(labels, scores)，PR 曲线下面积（AP）。
    # 输出分为 recomputed（本脚本复算）、declared（产物声明）、comparison（两者的最大绝对差）。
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
        # 两种最大绝对差都期望为 0（数值误差级别），用来判断声明指标与复算是否一致。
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
        # 如果界面验收保存了 API 评估 JSON（默认路径见 main），后面会填充与 API 结果的对照。
    }

    if api_evaluation:
        # 与界面调用 /evaluation 接口得到的评估结果对照：基于同一阈值 0.50 的混淆矩阵与计数。
        counts = api_evaluation.get("counts") or {}
        # 复制 API 评估中的批次、模型、分区、阈值与混淆矩阵等字段，便于人工逐项核对。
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
            # 逐项比对：TP/FP/TN/FN 四格与正负样本计数都必须与独立复算完全相等。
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
        # API 的 accuracy 同样由混淆矩阵推算，并与复算 accuracy 以 1e-12 绝对容差比较。
        result["apiEvaluation"]["accuracy"] = api_accuracy
        result["apiEvaluation"]["accuracyMatches"] = math.isclose(
            api_accuracy, float(accuracy_score(labels, predicted)), rel_tol=0, abs_tol=1e-12)

    return result


def main():
# 命令行入口：解析参数 → 检查产物存在 → 执行复算 → 写出并打印结果 JSON。
    parser = argparse.ArgumentParser(description="复算冻结测试分区指标")
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--artifact-key", default="jit-current-v2-pooled-logistic-regression-l2-v1")
    parser.add_argument("--api-evaluation", type=Path,
                        default=ROOT / "acceptance_test/execution_records/metrics/api-evaluation.json")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "acceptance_test/execution_records/metrics/recomputation.json")
    args = parser.parse_args()
    # 默认读取 acceptance_test/execution_records/metrics/api-evaluation.json，
    # 默认输出到 acceptance_test/execution_records/metrics/recomputation.json。

    artifact_dir = (args.artifact_root / args.artifact_key).resolve()
    if not (artifact_dir / "model.joblib").is_file():
        raise SystemExit(f"模型产物不存在：{args.artifact_key}")
    # 执行复算；api-evaluation.json 不存在时传 None，只做产物自身的复算与对照。
    result = recompute(artifact_dir, _read_optional(args.api_evaluation))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
