# Proposal

## Why

PR 反复修改后，候选行的历史位置、当前版本位置和作业选用的模型必须能够分别复核。VS Code 也需要读取同一个固定结果。

## What Changes

- 从固定 Git 对象为表格 PR 模型生成无标签输入。
- 用 Git 差异映射保留未变化的原行，记录改写、删除及移动路径。
- 允许现有扩展导入固定 PR 报告，并在身份及代码一致时定位模型候选。

## Capabilities

### New Capabilities

### Modified Capabilities

- `public-pull-request-review` — 从固定父链采集表格输入和映射审查行。
- `ide-report-consumption` — 导入固定 PR 报告中的行级证据并核对工作树。

## Impact

影响 PR 同步输入、服务端行级结果、CLI 报告和 VS Code 导入。
