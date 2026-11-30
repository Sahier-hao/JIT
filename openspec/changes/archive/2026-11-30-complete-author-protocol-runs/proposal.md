# Proposal

## Why

DeepJIT、JIT-Fine、JIT-Smart 的完整作者协议仍标为未完成。DeepJIT 的 25 epoch 训练在 CPU 上是否可行没有实测，容易被误写成 GPU 阻塞；JIT-Fine/JIT-Smart 的 50 epoch 和 CodeBERT 微调确实需要 GPU，但没有可执行 runbook。作者行标签与本地 positive/unobserved 的差异也需要在同一处说明。

## What Changes

- 对 DeepJIT 全量 11,973 条训练数据跑 1 epoch，记录耗时和 batch 数，估算 25 epoch CPU 时间。
- 如果单 epoch 时间和总预算允许，运行 25 epoch 并把运行目录登记为作者协议运行；否则保留实测估算和明确阻塞，不伪造完成。
- 为 JIT-Fine/JIT-Smart 增加 `hardwareBlocker` 和 GPU runbook：环境、数据、命令、输出、验收和禁止事项。
- 说明作者行标签与本地 positive/unobserved 的差异，不把两者混成同一候选总体。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `multilanguage-jit-validation`：作者协议运行必须有实测耗时、硬件边界和可复现命令。

## Impact

- 可能新增 DeepJIT 运行目录和证据；不修改作者数据、权重或已有运行。
- 更新作者方法文档和证据；不改变产品默认模型。
