# Proposal

## Why

单个 PR 分析状态为失败时，`ProjectPullRequests.analyzeOne` 用当前项目的 `modelId` 重新提交，而不是该 PR 上次使用的 `pr.modelId`。项目默认模型变化后，点击“重试”会静默换模型，违反“模型身份必须贯穿请求、任务、重试和结果”的产品约束。批量重试路径已经固定原批次模型，单 PR 路径没有。

## What Changes

- 单 PR 重试优先使用 `pr.modelId`；只有该 PR 没有记录模型时才使用当前项目模型。
- 如果 `pr.modelId` 已不在可用模型列表中，阻止重试并提示用户显式重新选择模型；不自动回退到默认模型。
- 增加前端测试覆盖“重试沿用原模型”和“原模型不可用时阻止提交”。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `public-pull-request-review`：单个 PR 的重试必须保留原模型身份；不可用时显式重选。

## Impact

- 修改 `frontend/src/features/projects/components/ProjectPullRequests.tsx` 和对应测试。
- 不改变后端 API、批量重试、默认模型或已有分析结果。
