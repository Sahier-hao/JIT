# Python 外部仓库评价

## Why

跨语言试用包已经可以处理 Python 输入。用未参与 pooled JITLine 训练的独立仓库检验提交排序与行证据覆盖，并留存能复跑的成员和模型身份。

## What Changes

- 固定两个 Python 仓库的 revision、样本窗口、成熟标签及现有试用权重。
- 保存模型共用的提交与行候选身份，逐仓库运行冻结权重，报告覆盖、同批指标和样本门槛。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `multilanguage-jit-validation` 增加固定外部试用包的同批评价。

## Impact

涉及离线评价工具和证据文档。登记目录和线上作业沿用现行流程。
