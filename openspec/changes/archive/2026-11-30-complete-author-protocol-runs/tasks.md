# Tasks

- [x] 1.1 运行 DeepJIT 全量 1 epoch：11,973 样本、188 batch、5m11s
- [x] 1.2 估算 25 epoch 约 1h45m；本轮预算不允许，未启动长跑
- [x] 1.3 记录时间预算阻塞，明确不是 GPU 阻塞；fullProtocol=false
- [x] 2.1 写 GPU runbook；现有 smoke 保留 hardwareBlocker
- [x] 2.2 写清作者行标签与本地 positive/unobserved 差异
- [x] 3.1 冻结 DeepJIT 计时和 GPU runbook 证据

## Workflow follow-up

- 完成后归档并同步 `multilanguage-jit-validation` 主规格。
- 更新对应 GitHub PR，base=main。
