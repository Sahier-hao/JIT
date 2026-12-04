# Proposal

## Why

项目页省略模型的重试会改用当前默认模型，绕开固定快照已经用过的模型。个人模型的任务也可能出现在其他账户可读的批次、任务、提醒或浏览器缓存中。

## What Changes

- 单条重试、批次重试继续使用原模型，创建任务前验证模型权限。
- 在快照、项目、批次与通用任务入口统一限制个人模型相关结果和操作。
- 普通项目页面切换账户时重新读取 PR 任务。桌面可直接打开证据和问题侧栏。

## Capabilities

### New Capabilities

### Modified Capabilities

- `public-pull-request-review`：明确同一快照的重试条件及个人模型结果可见范围。

## Impact

影响公开 PR 分析、同步详情和项目提醒的 API，以及普通项目审查页面。
