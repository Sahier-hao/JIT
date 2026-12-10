## Why

PR 后台分析完成后，结论只在 JIT 平台内可见。项目所有者需要在 GitHub 的 PR 页面直接看到模型身份、评分覆盖和“未校准、不代表缺陷”的声明，同时不让模型分数影响合并判断。实现只发布中立 Check Run，不做 webhook，继续五分钟轮询，保持本机回环部署不变。

## What Changes

- 项目新增 `publishCheck` 开关，默认关闭；只有项目所有者关联了 GitHub 账户且对仓库有 admin 或 write 权限时才能开启；同一仓库同时最多一个发布项目。
- 开启时二次确认，明确提示“模型名称和分数将公开显示在 GitHub”。
- 只有后台自动分析使用项目 `pr_watch.model_id` 完成时才发布；手动单条和批量分析不发布。
- 发布为 `conclusion=neutral` 的 Check Run，内容包含模型身份、评分覆盖、高分提交计数、未校准声明和平台链接；不包含更细分档指标或行级结果。
- 同一 head_sha、模型和快照使用 `external_id` 幂等；重新分析更新同一个 Check Run。
- 使用 GitHub App 授权，允许个人和组织安装，只发布到公开仓库；权限仅 `Metadata read`、`Pull requests read`、`Checks write`；私钥只放服务端配置。
- 发布失败不影响分析；临时失败沿用 1/5/15 分钟重试和 Retry-After；安装被移除或权限不足时停止发布并显示原因。
- 不实现 webhook，继续现有五分钟轮询；不改变本机只监听回环地址的部署。

## Capabilities

### New Capabilities

- `github-pr-publication`：定义 Check Run 的开启权限、触发条件、内容、幂等、失败与密钥边界。

### Modified Capabilities

- `project-pr-tracking`：增加项目级 Check 发布开关、自动分析触发与仓库唯一发布项目约束。

## Impact

影响项目设置、PR 后台分析完成事件、GitHub App 安装绑定、目录库迁移、OpenAPI 和前端项目页。模型分数、审查工作单和合并状态不变；默认不发布，未开启项目无任何 GitHub 写入。
