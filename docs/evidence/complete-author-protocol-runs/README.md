# 作者协议运行与硬件边界

本目录对应 OpenSpec 变更 `complete-author-protocol-runs`。

## DeepJIT 全量 CPU 计时

| 项 | 值 |
| --- | --- |
| 训练样本 | 11,973 |
| 正例 | 1,464 |
| batch | 64 |
| batch/epoch | 约 188 |
| epoch | 1 |
| 设备 | CPU |
| 运行开始 | 2026-11-30T04:20:03Z |
| epoch 完成 | 2026-11-30T04:24:13Z |
| 运行完成 | 2026-11-30T04:25:14Z |
| 总墙钟 | 5 分 11 秒 |
| 25 epoch 估算 | 约 1 小时 45 分钟 |
| 状态 | `fullProtocol=false`，时间预算阻塞，不是 GPU 阻塞 |

该运行在训练集上评估，AP 0.2516、ROC-AUC 0.7322，只用于确认全量路径和耗时，不能当成测试集性能或 25 epoch 作者协议结果。

## JIT-Fine / JIT-Smart

本机无 CUDA，50 epoch 未执行。`docs/作者方法复现.md` 新增 GPU runbook，包含环境、数据、命令、验收和禁止事项；现有 smoke 运行保留 `hardwareBlocker`，不升级身份。

## 标签差异

作者行标签是 JIT-Defect4J 的 `file/idx/text` 标签；本项目候选是真实 Git 新侧行与 `positive/unobserved` 状态。两者不能混合排名；需要比较时先经 `author-line-identity` 映射并只使用共同键。

## 文件

- `deepjit-cpu-timing.json`：脱敏计时摘要、材料哈希和阻塞。
- `verification/deepjit-train-full-1.log`：1 epoch 训练日志。
