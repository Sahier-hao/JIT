# Design

## Context

P6a 的 `services/review_suggestions.py` 已定义 `rule` / `template` / `llm` 来源，`llm` 尚未实现。PR 固定快照保存在 `pr_snapshot`（含 base/head SHA、文件 patch、提交说明和公开仓库身份），静态规则结果保存在 `pr_candidate` / `pr_candidate_run`，行级排序由 `PullRequestReview.line_ranking` 从已保存的 `pr_model_evidence` 生成，提交级解释由 `RepositoryExplanationService` 读取 `repository_explanation`，缺陷类型来自 `commit_label_evidence`。

普通用户账户、会话和按用户隔离已有 `user_account` / `user_session`；`cryptography==46.0.3` 与 `httpx==0.28.1` 已在依赖中。系统没有公共 DeepSeek 密钥，也不应有。

约束：只对公开仓库；只能手动触发；不使用真实网络做自动化测试；旧数据不改写；数据库存储在升级前备份；测试使用一次性数据库、独立密钥文件目录和独立端口。

## Goals / Non-Goals

**Goals**

- 让每个用户安全地接入自己的 DeepSeek 密钥，明文不落库、不出接口、不进日志。
- 在服务端强制执行公开仓库、固定快照、手动触发和单请求并发边界。
- 生成结果可校验、可追溯、可复用，并明确标注“AI 生成、未验证”。
- 删除密钥、切换账户、主密钥丢失和 PR 新 head 等状态都有真实、可理解的降级表现。

**Non-Goals**

- 不提供平台公共密钥、不代付费用、不切换到 DeepSeek 以外的服务商。
- 不自动生成、不后台批量调用、不自动修改代码、不改变模型分数、不写远端 PR 或评论。
- 不发送私有仓库内容、账户信息、个人草稿、内部路径或任何令牌。
- 不实现流式输出、会话式追问、多轮代理或工具调用。
- 不把 AI 建议混入 `rule` / `template` 来源，不用模板文字冒充 AI 结果。

## Decisions

### 1. 用户密钥：Fernet + 独立主密钥，按用户一行

- 新表 `user_deepseek_key(username PRIMARY KEY, ciphertext, model, key_last4, created_at, updated_at, last_verified_at, last_verified_status)`，外键 `user_account(username) ON DELETE CASCADE`。
- 主密钥优先取 `JIT_SECRET_KEY`。值可以是合法 Fernet key，也可以是任意口令；后者用 SHA-256 派生 32 字节后转为 urlsafe base64。没有设置时读取 `JIT_SECRET_KEY_FILE`，默认 `backend/storage/jit-secret.key`（该目录已被 Git 忽略）；文件不存在时用 `Fernet.generate_key()` 生成并以 `0600` 写入。目录和文件都不在版本控制内。
- 不把主密钥写入数据库、日志、证据或接口。数据库备份只包含密钥密文和末 4 位。
- 解密失败（主密钥更换、文件丢失、密文损坏）不抛 500：状态接口返回 `configured=true, needsReentry=true`，生成请求返回 `DEEPSEEK_KEY_UNREADABLE` 并提示重新填写；不清空其他数据。
- 删除是物理 `DELETE`；已保存的 AI 建议不随密钥删除。
- 接口只返回 `configured`、`needsReentry`、`maskedKey`（`sk-…末4位`）、`model`、`lastVerifiedAt`、`lastVerifiedStatus`、固定 `baseUrl` 和可选模型列表；不返回完整密钥或完整密文。
- 管理端没有读取用户密钥的路由；管理员如需知道状态只能通过用户可见的“是否已接入”事实，不能解密。

### 2. 公开仓库核验：服务端实时/短期缓存，失败即拒绝

- 新表 `repository_public_state(owner, name, is_public, checked_at, payload_json, PRIMARY KEY(owner,name))`，只缓存成功读取的 `/repos/{owner}/{name}` 元数据。
- 每次生成前按快照的 `baseRepository` 读取缓存；缓存年龄超过 `JIT_GITHUB_METADATA_TTL_SECONDS`（默认 86400 秒）时重新读取。缓存不存在或已过期且重新读取失败时不使用旧值，直接拒绝。
- `private=true` 返回 `AI_PUBLIC_REPOSITORY_REQUIRED`；缺少 `private` 布尔值、请求失败或仓库无法确认返回 `AI_PUBLIC_REPOSITORY_UNVERIFIED`。错误信息不包含令牌、内部路径或原始响应。
- 前端可用性接口返回同样的状态以隐藏/禁用入口，但服务端生成接口仍独立复核，不能只靠前端。

### 3. 手动触发、固定输入与单在途请求

- 只提供用户显式 `POST` 创建请求；没有定时器、后台批处理或页面加载自动调用。
- 新表 `ai_review_request` 保存 `username`、`snapshot_id`、`repository_id`、PR 编号、base/head SHA、`path`、`side`、`start_line`、`end_line`、模型、模板版本、`prompt_sha256`、状态、错误码/消息、`response_sha256`、token 用量、丢弃数、创建/完成时间。
- `CREATE UNIQUE INDEX ... ON ai_review_request(username) WHERE status='running'` 保证同一用户最多一个进行中请求。重复点击同一上下文时返回既有请求；不同上下文在忙碌时返回 `AI_REQUEST_BUSY`。
- 工作线程在进程内执行一次 httpx 调用；服务启动时把遗留 `running` 标记为 `AI_REQUEST_INTERRUPTED`，退出时停止线程池。结果不依赖内存，进程重启后仍可读取已完成记录。
- 输入只从固定快照读取：`pr_snapshot` 的 patch、提交说明，`pr_candidate` 的规则命中，`pr_model_evidence` 的行级排序，`repository_explanation` 的主要贡献项，`commit_label_evidence` 的文件缺陷类型。代码片段最多 200 行 / 12000 字符；超出时截断并在请求元数据中记录 `snippetTruncated`、实际行范围和字符数。没有 patch 或文件不属于快照时拒绝，不读取工作树。
- 模板 `fix-suggest-v1` 存在代码中，包含固定系统指令和字段顺序；prompt 哈希为发送文本的 SHA-256。请求视图在发送前告知“将把以上公开代码片段发送到 DeepSeek”，不包含密钥。
- 目标行范围限制：`startLine <= endLine`，均在快照 head 侧可定位范围；Base 侧仅用于规则命中定位，默认入口为 head。输入范围之外的建议行会被丢弃。

### 4. 输出校验与持久化

- 使用 `httpx` 的 `POST /chat/completions`，`response_format={"type":"json_object"}`，`temperature=0.2`，`max_tokens=2048`，不设置流式。请求头只含 `Authorization: Bearer <用户密钥>` 和 `Content-Type`；base URL 固定，不跟随重定向。
- 默认超时 60 秒；`deepseek-reasoner` 使用 120 秒。连接、读取、写入、连接池超时均设置，超时映射 `AI_TIMEOUT`。
- 解析响应正文为 JSON，要求顶层 `suggestions` 数组；每项 `line` 整数、`problem`/`suggestion` 非空字符串、`risk` 属于 `low|medium|high`、`patch` 可选字符串。结构不合法整体返回 `AI_RESPONSE_INVALID`；单项字段不合法或行号不在输入范围时丢弃并累计 `droppedCount`，不回显原始响应。
- `ai_review_suggestion(id, request_id, ordinal, line, problem, suggestion, patch, risk)` 保存已校验条目；request 保存 `response_sha256`、`prompt_tokens`、`completion_tokens`、`total_tokens`。不保存完整 prompt/response 原文，避免重复保存公开代码和潜在敏感内容。
- 读取按账户和快照过滤；请求视图包含 `isOldVersion`：当快照 head 与该项目该 PR 的最新快照 head 不同时标记“基于旧版本”。旧记录不删除、不覆盖。
- 加入草稿由前端写入个人工作单，问题对象保留 `ai` 元数据（请求 id、模型、时间、快照、文件、行号、模板版本）和 GitHub 固定 SHA 证据链接；服务端不写草稿。

### 5. 失败与隐私边界

- 401 → `DEEPSEEK_KEY_INVALID`（提示去个人中心更新），402 → `DEEPSEEK_BALANCE_INSUFFICIENT`，429 → `DEEPSEEK_RATE_LIMITED`，5xx → `DEEPSEEK_SERVICE_UNAVAILABLE`，超时 → `AI_TIMEOUT`，网络/协议错误 → `AI_SERVICE_UNAVAILABLE`。
- 不自动重试、不切换服务商、不降级调用其他模型；模板建议继续独立可用，但不会出现在 AI 建议列表中。
- 错误消息使用固定中文文案，不拼接底层异常或原始响应。日志只记录 requestId、状态、耗时、token 用量和错误码，不记录密钥、完整密文、Authorization 头或请求正文。
- 接口响应、错误体、审计事件和测试证据扫描不得包含明文密钥；测试用固定假密钥并断言其不出现在响应和日志中。

## Risks / Trade-offs

- [主密钥文件丢失或更换] → 状态显示“需要重新填写密钥”，生成被拒绝；用户重新保存即可，不需要清空其他数据。运维文档说明迁移/换机影响。
- [公开仓库元数据缓存过期后 GitHub 不可用] → 拒绝生成而不是用旧值冒险；用户可以稍后重试，代码阅读和模板建议不受影响。
- [DeepSeek 输出不稳定或结构非法] → 服务端严格校验并丢弃越界条目；整体非法时不展示原始文本，避免 XSS 和误导。
- [异步请求在进程退出时中断] → 启动时标记 `AI_REQUEST_INTERRUPTED`，保留请求记录和错误原因；用户可手动重新生成。
- [固定 patch 截断导致上下文不足] → 界面显示截断范围和“仅基于此片段”的边界；不读取工作树或私有内容补全。
- [单用户单在途限制可能影响连续操作] → 前端在请求进行中禁用重复触发并显示当前请求；不同目标返回明确忙碌状态。
- [费用和隐私由用户自行承担] → 个人中心、发送前提示和公开文档都明确说明发送内容、费用归属和“未验证”边界。

## Migration Plan

- 新增迁移 `057_user_deepseek_ai_review.sql`，创建 `user_deepseek_key`、`repository_public_state`、`ai_review_request`、`ai_review_suggestion` 及索引；只新增表和索引，不修改旧表。
- 升级前按 `docs/运维与升级.md` 备份 `backend/storage/catalog.sqlite3`；部署时设置或不设置 `JIT_SECRET_KEY`。未设置时首次使用密钥接口会在 `backend/storage` 生成密钥文件。
- 旧 PR 快照、分析、解释、规则结果和模板建议保持只读；旧数据没有 AI 记录时列表为空，不补造。
- 回滚时回退代码并恢复升级前数据库；密钥文件可保留但旧代码不读取。不要在旧代码上运行新版本数据库。

## Open Questions

无。
