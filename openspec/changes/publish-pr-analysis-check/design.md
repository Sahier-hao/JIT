## Context

- PR 分析完成的事实位于 `pr_updates` 的自动意图观察流程：当前快照与项目固定模型匹配时写入 `pr-analysis-ready` 事件，包含高分提交数、已评分提交数、总提交数、覆盖完整性和文件完整性。
- GitHub 访问当前使用服务器侧单一 token（`JIT_GITHUB_TOKEN` / `GITHUB_TOKEN` / `GH_TOKEN` 或 CLI 登录），只承诺公开仓库；私有仓库明确未开放。
- 后台发现依赖每五分钟轮询 `pr_watch`；没有 webhook，也没有 GitHub Check Run 或评论回写。
- 服务默认只监听 `127.0.0.1`，本机部署没有公网入口。

## Goals / Non-Goals

**Goals:**

- 在项目显式开启后，把当前固定快照的分析结论以中立形式回写 GitHub，团队无需回平台才能看到。
- 回写内容只包含模型身份、覆盖和未校准声明，不把模型分数写成缺陷结论，不影响合并。
- 私有仓库通过 GitHub App 安装授权，使用短期 token；项目绑定必须覆盖目标仓库。
- webhook 到位后减少发现延迟，轮询保留为降级路径。

**Non-Goals:**

- 不把 Check Run 设为 required，不产生 approve/request changes，不修改分支保护。
- 不自动修复、不评论具体代码行、不上传个人工作单或私有草稿。
- 不为所有项目默认开启；不替代现有站内提醒。
- 不在本变更内实现 GitHub App 的完整 OAuth 登录体系；只覆盖安装绑定与 token 铸造。

## Decisions

### 1. 发布形式：Check Run 优先，摘要评论降级

发布为 `POST /repos/{owner}/{repo}/check-runs`，`conclusion=neutral`，`status=completed`，`name=JIT 风险估计（未校准）`。Check 不进入 required checks，不阻塞合并。没有 `checks:write` 或组织禁用 Check 时，可降级为一条 PR 摘要评论（隐藏标记用于更新同一条），由项目设置决定是否允许降级。

### 2. 发布内容与边界

摘要仅包含：

- 模型名称、方法、短哈希或运行身份；
- 已评分提交 / 总提交、高分提交数、文件与提交覆盖是否完整；
- 分布规则标识；
- “模型分数未校准，不是已确认缺陷，不决定合并”的固定声明；
- 平台固定分析链接。

不包含源码片段、个人笔记、审查草稿、真实账号资料或私有仓库以外的数据。覆盖不完整时明确写“不能视为低风险结论”。

### 3. 幂等与更新

`external_id = jit:{repositoryId}:{number}:{headSha}:{modelSha256}:{snapshotId}`。同一 `external_id` 已存在时更新该 Check Run，不重复创建；评论降级使用隐藏标记查找并更新同一条。旧快照的完成不覆盖新 head 的 Check；只发布当前固定快照且 `isCurrent=true` 的结果。

### 4. GitHub App 与私有仓库授权

使用 GitHub App：

- 用户在账户设置安装 App 并选择仓库范围；
- 服务端保存 `installationId` 和可访问仓库集合；
- 项目绑定项目来源与安装；分析或发布前校验安装仍覆盖该仓库；
- 服务端用 App 私钥铸造有效期不超过 1 小时的 installation token，不保存用户长期 token；
- 公开仓库仍可使用现有服务器 token 读取，但写 Check 或评论必须走 App 安装，避免把写权限放进全局 token。

### 5. 所需 GitHub App 权限

仓库权限（最小集）：

- `Metadata: read`（必需）
- `Contents: read`（读取 PR diff 与文件）
- `Pull requests: read`（读取 PR 元数据；若只用 issues 评论可不需要写）
- `Checks: write`（创建/更新 Check Run，推荐主路径）
- `Issues: write`（仅摘要评论降级路径需要；可先不授予）

不申请 `Contents: write`、`Actions`、`Administration`、`Members` 或 `Webhooks` 管理权限。订阅事件：`pull_request`（opened、synchronize、reopened、closed）；如需基分支变化再订阅 `push`，默认不订阅。

### 6. Webhook 接收与部署

- 端点 `POST /api/v1/github/webhooks`，校验 `X-Hub-Signature-256`（HMAC-SHA256，密钥来自 `JIT_GITHUB_WEBHOOK_SECRET`），按 `X-GitHub-Delivery` 去重，校验 App 安装与仓库绑定后入队并快速返回 202。
- 只处理 `pull_request` 的 opened/synchronize/reopened/closed；closed 只更新状态，不安排新分析。
- 失败进入有界重试并记录；连续失败或未配置 webhook 时继续五分钟轮询。
- 部署要求：公网 HTTPS（有效证书）、反向代理到 `127.0.0.1` 服务、仅暴露 webhook 路径、请求体上限 1 MiB、速率限制、密钥轮换。GitHub 不提供稳定固定 IP，签名校验为主，可选企业级 IP allowlist。

**本机只监听回环地址的暴露面：** GitHub 无法直接访问 `127.0.0.1`。可选方案：

1. 反向代理/隧道（Cloudflare Tunnel、ngrok、企业网关）把公网 HTTPS 转到本机端口，仅暴露 webhook 路径；接受隧道供应商可见流量和公网可达的端点。
2. 保持五分钟轮询，不接 webhook；没有新增暴露面，但发现延迟保持现状。
3. 把服务部署到有公网入口的主机；需要额外的 TLS、防火墙、备份和运维责任。

推荐 1 用于需要低延迟的部署，2 作为默认；无论哪种都保留轮询降级。

### 7. 失败与开关

项目设置新增 `publishCheck`（默认关闭）和 `allowCommentFallback`（默认关闭）。只在自动分析完成且当前快照/模型匹配、覆盖完整时发布；发布失败记录到项目事件与审计，不使分析失败、不重试无限、不改模型或分数。手动单条/批量分析默认不自动回写；可在项目设置中显式允许手动分析发布。

## Migration Plan

1. 新增目录库字段/表：项目发布开关、GitHub 安装绑定、Check/评论发布记录（`external_id`、状态、最近错误、更新时间）。
2. 先实现 Check Run 发布与开关，保持默认关闭；用测试仓库验证中立结论和不阻塞合并。
3. 再接入 GitHub App 安装与私有仓库绑定；公开仓库保持现有读取路径。
4. 最后接入 webhook，保留轮询开关；部署文档补充 HTTPS 反向代理、密钥与轮换。
5. 回滚：关闭项目开关和 webhook，恢复轮询；已发布 Check 保留为历史事实，不删除。

## Risks / Trade-offs

- [Check 被误读为质量结论] → 固定 `neutral`、明确“未校准、不是缺陷、不决定合并”，文案不出现通过/失败或缺陷率。
- [私有仓库权限过大] → GitHub App 最小权限、按仓库安装、短期 token；不引入长期 PAT。
- [webhook 公网暴露] → 只暴露单个签名校验端点，限制请求体与速率，反向代理终止 TLS；不接受未签名请求。
- [重复或过期发布] → `external_id` 幂等，仅发布当前快照和当前模型；旧快照完成不覆盖新 head。
- [GitHub 限流或不可用] → 有界重试和事件记录，分析结果不受影响；降级轮询。
- [组织禁用 Check 或评论] → 项目可关闭降级；不伪造发布成功。

## 待确认决策

1. **发布形式**：Check Run（推荐）/ 摘要评论 / 两者都允许。推荐 Check Run，评论仅在 Check 不可用时降级。
2. **授权模型**：GitHub App 安装（推荐）/ OAuth App / 服务器 PAT。推荐 App，私有仓库必须按安装绑定。
3. **私有仓库范围**：仅用户个人安装 / 同时支持组织安装（推荐）/ 暂不支持私有仓库。
4. **webhook 部署**：公网 HTTPS 反向代理或隧道（推荐用于低延迟）/ 保持五分钟轮询（默认无新增暴露面）/ 迁移到公网主机。
5. **权限集合**：`Metadata read + Contents read + Pull requests read + Checks write`（推荐）；是否额外授予 `Issues write` 以允许评论降级。
6. **默认开关**：项目 `publishCheck` 默认关闭（推荐）；是否允许手动单条/批量分析发布（建议默认不允许，由项目显式开启）。
7. **发布内容**：模型身份 + 覆盖 + 高分计数 + 声明 + 平台链接（推荐）；是否包含分布规则以外的分档细节（建议不包含）。
