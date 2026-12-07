## Context

`ProjectActivity.tsx` 同时提供顶栏 `NotificationEntry` 和全量 `ProjectEvents`，共用本地已读状态和事件分页。事件对象只有 kind、title、message、createdAt、modelId、snapshotId、syncId 等固定引用。

## Goals / Non-Goals

**Goals:**

- 让用户先看到事件类型、标题和时间，再决定是否打开固定来源。
- 顶栏与全量页使用同一图标、色调、未读和动作语义。
- 长文本、窄屏和分页不破坏布局。

**Non-Goals:**

- 不新增服务端已读、通知偏好或推送。
- 不改变事件 kind、跳转身份或权限。

## Decisions

### 1. 事件类型映射

按 kind 映射 `GitPullRequest`、`GitBranch`、`Activity`、`ShieldCheck`、`CircleAlert` 等图标和 accent/teal/amber/rose 色调；未知 kind 回退到 Bell，不隐藏事件。

### 2. 顶栏摘要与全量页分组

顶栏只显示最近 5 条，标题和消息最多两行；全量页按本地日期分组，显示“今天/昨天/日期”和组内条数。日期分组只影响展示，不改变服务端倒序和分页。

### 3. 未读与动作

未读使用圆点、字重和浅色背景，不只依赖颜色；单条“标为已读”和“本页标为已读”保留。跳转按钮在快照或分析存在时写“查看固定来源”，否则写“查看项目”。

### 4. 长文本与窄屏

标题和正文使用 `overflow-wrap:anywhere`；顶栏消息两行截断，全量页完整展示。操作区在窄屏换行到正文下方，避免挤压标题。

## Risks / Trade-offs

- [全量页分组增加滚动高度] → 保留分页和固定 20 条上限。
- [两类视图重复代码] → 共用 kind 映射、图标和动作标签，不复制业务规则。
- [模型 UUID 可读性差] → 只显示前 12 位并保留完整值在 `title`，不作为主信息。

## Migration Plan

无数据迁移；已读存储键和事件接口保持不变。回滚时恢复旧列表渲染即可。
