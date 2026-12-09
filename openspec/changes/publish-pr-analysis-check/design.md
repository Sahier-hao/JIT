## Context

- 后台自动分析在 `pr_updates` 中按项目 `pr_watch.model_id` 轮询，完成当前快照后写入 `pr-analysis-ready` 事件，事件已包含高分提交数、已评分数、总提交数和覆盖完整性。
- 项目已有所有者账户、GitHub 账户关联和公开仓库限制；私有仓库不在本变更范围。
- 当前没有 GitHub Check Run、评论回写或 webhook；服务只监听回环地址，继续使用五分钟轮询。
- GitHub 访问目前使用服务器侧只读 token；写 Check 需要新的 App 安装授权。

## Goals / Non-Goals

**Goals:**

- 项目所有者显式开启后，后台自动分析完成时向 GitHub 发布中立 Check Run。
- 开启前校验所有者 GitHub 账户和仓库 admin/write 权限；同一仓库只允许一个发布项目。
- 内容固定、可审计、幂等，不阻塞合并，不把模型分数写成缺陷结论。
- 发布失败可重试但不影响分析；权限或安装失效时停止并显示原因。

**Non-Goals:**

- 不做 webhook、不做评论、不写 PR 行级评论或文件。
- 不支持私有仓库，不申请 `Contents: write`、`Issues: write`、`Actions` 或 `Administration` 权限。
- 不对手动单条/批量分析发布，不改变项目固定模型和分数。
- 不把 Check 设为 required，不修改分支保护。

## Decisions

### 1. 只发布 neutral Check Run

调用 `POST /repos/{owner}/{repo}/check-runs`，`name=JIT 风险估计（未校准）`，`status=completed`，`conclusion=neutral`。不使用 `success`/`failure`/`action_required`，不创建 review、不 approve/request changes、不写评论。Check 不进入 required checks。

### 2. 幂等与更新

`external_id = jit:{repositoryId}:{number}:{headSha}:{modelSha256}:{snapshotId}`。同一 `external_id` 已存在时调用 `PATCH /check-runs/{id}` 更新标题、摘要和 `completed_at`，不新建。新 head 或换模型产生新 `external_id`；旧快照完成不覆盖新 head。只有 `isCurrent=true` 且 `pr_watch.model_id` 匹配的结果发布。

### 3. 开启权限与仓库唯一发布项目

只有满足全部条件的项目所有者可开启：

- 当前登录账户是项目所有者；
- 账户已关联 GitHub 账户；
- 该 GitHub 账户对仓库有 `admin` 或 `write` 权限（服务端读取仓库权限校验）；
- 该仓库尚无其他启用 `publishCheck` 的项目。

同一仓库第二个项目开启时明确拒绝并说明已有发布项目。开启请求必须携带二次确认标记；界面固定显示“模型名称和分数将公开显示在 GitHub”。

### 4. 触发范围

只对后台自动分析发布：任务必须使用项目 `pr_watch.model_id`，且当前固定快照与模型身份匹配。手动单条预测、PR 批量分析和分支分析不发布。关闭开关只停止后续发布，已存在的 Check 保留。

### 5. 发布内容

摘要只包含：

- 模型名称、方法、版本或产物短哈希；
- 已评分提交 / 总提交、高分提交数、提交与文件覆盖是否完整；
- 分布规则标识；
- “模型分数未校准，不代表已确认缺陷，不决定合并”的固定声明；
- 平台固定分析链接。

不包含更细分档计数、单提交分数、行级结果、源码、个人笔记或审查草稿。覆盖不完整时写明不能视为低风险结论。

### 6. GitHub App 授权

- 允许个人账户和组织账户安装 App；项目只支持公开仓库，私有仓库启用的请求拒绝。
- App 仓库权限仅 `Metadata: read`、`Pull requests: read`、`Checks: write`；不申请 `Contents` 写、`Issues`、`Actions`、`Administration`、`Members`。
- 服务端保存安装 ID 与可访问仓库；铸造有效期不超过 1 小时的 installation token。
- App 私钥只从服务端配置/文件读取，不写入目录库、日志、错误消息、OpenAPI 或证据；测试使用固定假密钥和模拟 GitHub API。
- 安装被移除、仓库不在安装范围或权限不足时停止发布，在项目内记录明确原因，不无限重试。

### 7. 失败与重试

发布失败不回滚分析结果、不改变分数或事件。网络、5xx、限流按现有 1/5/15 分钟与 `Retry-After` 重试，最多 3 次；401/403 权限不足、安装移除、仓库私有或 Check 权限被拒时标记为终止并显示原因，不再自动重试。所有尝试写入项目事件/审计，内容不含 token。

### 8. 迁移与存储

在当前 main 最大迁移编号之后新增迁移：

- 项目发布配置：`publish_check`、仓库标识、开启人、开启时间；
- GitHub App 安装绑定：账户、安装 ID、账户类型（个人/组织）、仓库范围；
- Check 发布记录：`external_id`、check_run_id、状态、最近错误、尝试次数、更新时间。

测试使用一次性数据库和模拟 GitHub API，不调用真实仓库。

## Migration Plan

1. 新增迁移，默认所有项目 `publish_check=0`；不改写现有 PR 分析或项目固定模型。
2. 部署 GitHub App 配置（App ID、私钥、公开仓库限制），先以测试仓库验证权限校验和 Check 内容。
3. 前端项目页增加开关、权限校验和二次确认；关闭时停止后续发布。
4. 回滚：关闭开关并移除 App 配置；已发布 Check 保留在 GitHub，不删除；轮询和分析不受影响。

## Risks / Trade-offs

- [Check 被误读为质量结论] → 固定 neutral、固定未校准声明、不出现通过/失败或缺陷率。
- [公开模型名称与分数] → 开启前二次确认；只发布模型身份和聚合覆盖，不发布代码或草稿。
- [权限校验依赖 GitHub] → 校验失败则不允许开启；安装失效时停止并显示原因。
- [重复或过期 Check] → `external_id` 幂等，只发布当前快照/模型；旧快照不覆盖新 head。
- [App 私钥泄露] → 只从服务端配置读取，不落库、不入日志/证据；测试用假密钥和模拟 API。
- [同一仓库多项目重复发布] → 服务端唯一约束和明确拒绝。
