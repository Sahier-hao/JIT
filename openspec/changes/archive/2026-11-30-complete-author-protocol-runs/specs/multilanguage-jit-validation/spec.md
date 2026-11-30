# Spec Delta

## ADDED Requirements

### Requirement: MLJ-17 作者协议运行与硬件边界

作者协议运行 SHALL 记录真实训练样本、batch 数、epoch、耗时、设备和输出来源。CPU 可行性 MUST 用实测单 epoch 估算，MUST NOT 未测就写成 GPU 阻塞。不能完成的协议 MUST 记录具体 `hardwareBlocker` 或时间阻塞，并提供可执行 GPU runbook；smoke 运行 MUST NOT 标为作者协议完成。作者行标签与本地 positive/unobserved 候选 MUST 分开报告。

#### Scenario: DeepJIT 25 epoch

- **WHEN** 全量训练单 epoch 完成
- **THEN** 报告记录样本数、batch 数、单 epoch 耗时和 25 epoch 估算
- **AND** 预算允许时运行 25 epoch，否则记录具体阻塞

#### Scenario: JIT-Fine/JIT-Smart 50 epoch

- **WHEN** 本机没有 GPU
- **THEN** 运行保持 smoke 身份并记录 `hardwareBlocker`
- **AND** 文档给出 GPU 环境、数据、命令和验收，不写成已复现
