# Design

## Context

`run_deepjit` 已支持全量训练：`max_train=None` 使用 11,973 条训练提交，batch 64 约 188 batch/epoch。现有 smoke 只跑 128 条 1 epoch，不能外推。JIT-Fine/JIT-Smart 使用 CodeBERT，CPU 上 50 epoch 不现实，但当前只有 smoke checkpoint。

## Goals / Non-Goals

**Goals:**

- 用真实单 epoch 耗时估算 DeepJIT 25 epoch CPU 成本。
- 在预算允许时完成 25 epoch 并登记为作者协议运行。
- 给出 JIT-Fine/JIT-Smart 可执行的 GPU runbook。
- 写清作者行标签和本地候选标签的差异。

**Non-Goals:**

- 不为 JIT-Fine/JIT-Smart 伪造 CPU 全量结果。
- 不改变作者代码、学习率或 epoch 数。
- 不把 smoke 运行标成作者协议。

## Decisions

1. **先跑 1 epoch 计时。** 记录开始/完成时间、训练样本、batch 数和 loss；用实测值估算 25 epoch。
2. **预算允许才跑 25 epoch。** 如果估算超过单次可接受窗口，保留 1 epoch 实测和阻塞，不启动不可完成的长跑。
3. **GPU runbook 是文档，不是结果。** JIT-Fine/JIT-Smart 保持 `hardwareBlocker`，runbook 给出 CUDA 环境、数据准备、50 epoch 命令和验收。
4. **标签差异单列。** 作者行标签是 JIT-Defect4J 的 file+idx 标签；本地候选是 Git 新侧行和 positive/unobserved，不能直接混合排名。

## Risks / Trade-offs

- CPU 25 epoch 可能耗时数小时；不阻塞其他任务，运行在后台并保留日志。
- GPU runbook 未在本机执行，只作为复现说明，不写成已验证。

## Migration Plan

新增运行和文档；不改数据。回滚删除新增运行目录和文档段落。

## Open Questions

DeepJIT 25 epoch 的实际时长由单 epoch 实测决定；如果超过预算，保留估算并记录 `hardwareBlocker` 或时间阻塞。
