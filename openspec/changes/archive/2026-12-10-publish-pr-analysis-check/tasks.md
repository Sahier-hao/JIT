# Tasks

## 1. 存储与迁移

- [x] 1.1 在当前 main 最大迁移编号之后新增迁移：项目 `publish_check` 配置、GitHub App 安装绑定、Check 发布记录（`external_id`、check_run_id、状态、尝试次数、最近错误）。
- [x] 1.2 迁移默认关闭所有项目发布，不改写现有 PR 分析、固定模型或事件。

## 2. GitHub App 与 Check 客户端

- [x] 2.1 只从服务端配置读取 App ID/私钥，铸造不超过 1 小时的 installation token；密钥不进数据库、日志或错误消息。
- [x] 2.2 实现创建/更新 Check Run 的客户端，`conclusion` 固定 `neutral`，`external_id = jit:{repositoryId}:{number}:{headSha}:{modelSha256}:{snapshotId}`。
- [x] 2.3 内容只含模型身份、评分覆盖、高分提交计数、未校准声明和平台链接；不含更细分档或行级结果。
- [x] 2.4 测试使用模拟 GitHub API 和假密钥，不调用真实仓库。

## 3. 开启权限与触发

- [x] 3.1 项目设置接口校验：当前账户为项目所有者、已关联 GitHub 账户、对仓库有 admin/write 权限。
- [x] 3.2 同一仓库同时最多一个 `publishCheck` 项目；第二个开启请求明确拒绝。
- [x] 3.3 开启必须二次确认，界面提示“模型名称和分数将公开显示在 GitHub”。
- [x] 3.4 只在后台自动分析使用 `pr_watch.model_id`、当前快照与模型匹配时发布；手动单条/批量不发布。
- [x] 3.5 关闭只停止后续发布，已发布 Check 保留。

## 4. 失败与重试

- [x] 4.1 发布失败不影响分析结果、分数或项目事件。
- [x] 4.2 临时失败按 1/5/15 分钟与 Retry-After 重试，最多 3 次。
- [x] 4.3 安装移除、仓库私有、权限不足或 Check 权限被拒时终止并显示原因，不无限重试。

## 5. 测试与证据

- [x] 5.1 后端测试覆盖权限校验、仓库唯一发布项目、幂等 external_id、内容边界、重试与终止。
- [x] 5.2 前端测试覆盖开启确认、关闭、冲突拒绝和状态显示。
- [x] 5.3 截图开启/关闭/冲突三态；保存模拟 GitHub API 的请求与响应片段。
- [x] 5.4 运行受影响后端测试、前端 typecheck/Vitest/build，并记录真实结果。
