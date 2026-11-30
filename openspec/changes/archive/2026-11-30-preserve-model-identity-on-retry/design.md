# Design

## Context

`analyzeOne(pr)` 对所有状态都调用 `analyzeProjectPR(repositoryId, pr.number, modelId, retry)`，其中 `modelId` 是组件属性，来自当前项目设置。`retry` 只影响后端是否复用失败任务，不携带原模型。PR 行已经显示 `pr.modelId`，因此前端有能力保留身份。

## Goals / Non-Goals

**Goals:**

- 单 PR 重试使用该 PR 的原模型。
- 原模型不可用时明确失败，不静默换模型。
- 用单元测试固定行为。

**Non-Goals:**

- 不修改后端重试语义；后端按传入 `modelId` 执行。
- 不改变批量重试；批量路径已固定原批次模型。
- 不改变新分析默认模型选择。

## Decisions

1. **目标模型 = 重试且 `pr.modelId` 存在时用 `pr.modelId`，否则用当前 `modelId`。**
2. **可用性检查使用 `models` 列表的 `usableModel`。** 原模型不在列表或不可用时，设置错误提示并返回，不提交请求。
3. **错误文案说明需要重新选择模型。** 不自动打开重新分析对话框，避免把“重试”变成另一种操作。

## Risks / Trade-offs

- 原模型被停用后用户必须多一步选择；这是有意的安全行为。
- `pr.modelId` 可能为空（历史记录）；此时保留现有行为，使用当前项目模型。

## Migration Plan

纯前端行为修正，无数据迁移。回滚只需恢复 `analyzeOne` 的模型选择。

## Open Questions

无。
