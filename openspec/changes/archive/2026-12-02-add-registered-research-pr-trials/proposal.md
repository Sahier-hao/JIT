# Proposal

## Why

已保留的 DeepJIT、JIT-Fine 和 JIT-Smart 权重可以读取真实提交。现有试用目录需要为它们表达不同输入、任务与解释。

## What Changes

- 登记可校验的三个方法试用包，复用 PR 队列、启停和分享权限。
- 在 PR 审查展示提交消息模型、JIT-Fine 注意力、JIT-Smart 行分和实际覆盖。
- 给出经典表格模型从真实 Git 数据构建到项目使用的验证结果。

## Capabilities

### New Capabilities

### Modified Capabilities

- `model-catalog` — 为 PR 试用模型声明输入、语言和任务。
- `line-level-prediction` — 保存和阅读注意力与逐行分类分。

## Impact

影响研究模型部署、PR 任务、浏览器结果和 CLI 报告。
