# 作者协议运行与硬件边界

本目录对应 OpenSpec 变更 `complete-author-protocol-runs`。

## DeepJIT 全量 25 epoch（CPU）

| 项 | 值 |
| --- | --- |
| 训练样本 | 11,973 |
| 正例 | 1,464 |
| batch | 64 |
| batch/epoch | 188 |
| epoch | 25（作者 `main.py` 默认） |
| 设备 | CPU |
| 运行开始 | 2026-11-30T05:58:17Z |
| 最后 epoch 完成 | 2026-11-30T07:43:07Z |
| 运行完成 | 2026-11-30T07:44:00Z |
| 总墙钟 | 6,343 秒（1 小时 45 分 43 秒） |
| 训练耗时 | 6,290 秒；单 epoch 平均 251.6 秒（199.2–282.8） |
| 预测耗时 | 52.6 秒 |
| 模型 | 29,721,823 字节，SHA-256 `59cf594cba29b57ebd87fb3b199af05f8460e8de92ccdd1f94a1eef32f5de17b` |

训练 loss 从 0.685198 降到 0.604448，最低 0.598397（epoch 21）。

训练集指标（阈值 0.5）：AP 0.2945、ROC-AUC 0.7613、Precision 0.1872、Recall 0.8989、F1 0.3099；混淆矩阵 tp 1,316 / fp 5,713 / tn 4,796 / fn 148。该运行在训练集上打分，不能当作泛化性能。

本地 25 epoch checkpoint 在作者 OpenStack 测试表（1,331 条、163 正例）上的独立推理：AP 0.2376、ROC-AUC 0.7442、Precision 0.1930、Recall 0.9141、F1 0.3187；tp 149 / fp 623 / tn 545 / fn 14，IFA 3。作者发布权重的同一测试表结果为 AP 0.2506、ROC-AUC 0.7511，但全部输出低于 0.5，固定阈值下 Precision 未定义、Recall 为 0，因此只比较 AP/AUC。

25 epoch 计划与作者 `num_epochs=25`、`batch_size=64` 一致，CPU 实测与单 epoch 估算的 1 小时 45 分钟一致。仍记 `fullProtocol=false`：作者 OpenStack 代码列全部是占位串 `added _ code removed _ code`，模型实际只消费提交消息，25 epoch 计划完成不等于代码级作者协议复现。

## 单 epoch 计时基线

| 项 | 值 |
| --- | --- |
| 训练样本 | 11,973 |
| batch | 64 |
| epoch | 1 |
| 运行开始 | 2026-11-30T04:20:03Z |
| epoch 完成 | 2026-11-30T04:24:13Z |
| 运行完成 | 2026-11-30T04:25:14Z |
| 总墙钟 | 5 分 11 秒 |
| 25 epoch 估算 | 约 1 小时 45 分钟 |

该运行在训练集上评估，AP 0.2516、ROC-AUC 0.7322，只用于确认全量路径和耗时；实际 25 epoch 为 1 小时 45 分 43 秒。

## JIT-Fine / JIT-Smart

本机无 CUDA，50 epoch 未执行。`docs/作者方法复现.md` 新增 GPU runbook，包含环境、数据、命令、验收和禁止事项；现有 smoke 运行保留 `hardwareBlocker`，不升级身份。

## 标签差异

作者行标签是 JIT-Defect4J 的 `file/idx/text` 标签；本项目候选是真实 Git 新侧行与 `positive/unobserved` 状态。两者不能混合排名；需要比较时先经 `author-line-identity` 映射并只使用共同键。

## 文件

- `deepjit-cpu-25-epoch.json`：25 epoch 计时、loss、训练/测试指标、材料与模型哈希。
- `verification/deepjit-train-full-25.log`：25 epoch 训练日志。
- `verification/deepjit-train-full-25-test.log`：本地 checkpoint 测试推理日志。
- `deepjit-cpu-timing.json`：1 epoch 计时、材料哈希和当时的阻塞记录。
- `verification/deepjit-train-full-1.log`：1 epoch 训练日志。
