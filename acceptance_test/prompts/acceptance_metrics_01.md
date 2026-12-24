# 提示词：模型指标独立复算

## 基本信息

- 使用工具：Claude Code
- 使用日期：2026-12-10
- 关联文件：`acceptance_test/scripts/recompute_metrics.py`、`acceptance_test/execution_records/metrics/recomputation.json`

## 提示词原文

角色：独立评估者，不复用应用服务的指标代码。

背景：已登记模型 `jit-current-v2-pooled-logistic-regression-l2-v1` 的产物目录含 `manifest.json`、`summary.json`、`metrics.json`、`split.json`、`test-input.json`、`test-labels.json`、`reference-predictions.json`。冻结测试分区为 `temporal-70-15-15` 的 test 部分，1,358 条。

任务：

1. 用 joblib 加载 `model.joblib`，按 `test-input.json` 的 14 维特征与记录 ID 重新打分。
2. 用 scikit-learn 从 `test-labels.json` 的真实标签和复算分数计算：混淆矩阵、Accuracy、Precision、Recall、F1、ROC-AUC、Average Precision；阈值固定 0.50。
3. 与产物 `metrics.json` 声明值逐项对照，记录最大绝对差；与 `reference-predictions.json` 逐条对照，记录最大绝对差。
4. 读取界面验收保存的 `metrics/api-evaluation.json`，对照 API 的混淆矩阵、样本数、正负例数和 Accuracy。
5. 输出 JSON：模型身份（runId、modelSha256、method、schema、datasetVersion）、分区（预设、成员 SHA-256、起止、样本数）、正负例、阈值、复算值、声明值、差异、API 对照。
6. 不写本机绝对路径；不重新训练；不修改模型或数据。

输出：可重复执行的 Python 脚本与复算 JSON。

## 大模型输出摘要

复算结果：参考预测最大差 0；六项指标最大差 0；API 混淆矩阵与计数一致。Accuracy 72.90%、Precision 64.35%、Recall 49.04%、F1 55.66%、ROC-AUC 76.55%、AP 62.90%。验收阈值未在正式 PRD 定义，交组员确认（MET-01）。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-22；核心断言）
- 修改内容：已逐条核对无实质逻辑修改，确认采纳（审核人：荀浩，2026-12-22）
- 备注：分区成员 SHA-256、样本数、正负例数与阈值已由荀浩核对；验收门槛由人工确认（MET-01）。
