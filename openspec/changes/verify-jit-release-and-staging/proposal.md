# Proposal

## Why

Java 研究模型已经能在真实 PR 运行，需要用独立仓库核验发布门槛，并让维护者可以重现部署和回退。

## What Changes

- 冻结两个 Java 仓库的 revision、标签窗口、模型版本和指标，复用仓库采集与模型推理。
- 交付可独立校验的生产前端与单后端测试部署包，验证隔离环境和目录库恢复。
- 在产品文档列明各语言的试用入口、解释范围和效果资格。
- 让新导入的兼容 CSV 按自身记录进入清洗，不受旧基准数据的固定日期限制。

## Capabilities

### New Capabilities

- `staging-deployment`: 维护者能够从固定代码构建、校验和恢复独立测试实例。

### Modified Capabilities

- `multilanguage-jit-validation`: 相同发布报告分别列出外部仓库评价和真实运行能力。
- `user-data-workspace`: 新导入的仓库特征 CSV 使用适用的纳入范围。

## Impact

涉及 Java 实验工具、部署脚本、用户文档和受保护的模型包准备流程。
