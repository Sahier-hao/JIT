# 让集成案例覆盖当前全部 API 操作

## 背景

`main` 的 Continuous regression 在“集成测试交付审计”步骤失败。当前 OpenAPI 有 133 个操作，但 `integration_test/cases/api-cases.json` 仍是 122 个操作、732 个案例（2026-12-04 生成），校验器因此报出“操作总数与当前 OpenAPI 不一致”“案例总数必须等于操作数乘六”，并逐条列出 11 个操作缺少六类场景：

- 审查工作单与提醒已读：`saveUserReviewWork`、`listUserReviewWorks`、`importUserReviewWorks`、`listUserReminderReads`、`markUserReminderReads`
- GitHub Check 发布：`configureProjectCheckPublication`、`getProjectCheckPublication`
- 模型生命周期与发布评价：`getModelLifecycle`、`updateModelLifecycle`、`uploadModelEvaluationReport`
- 用户数据集 SZZ 流程：`getUserDatasetSzzFlow`

这些操作是在 122 操作快照之后新增的；OpenAPI、实现和前端已交付，但案例目录没有同步。校验器本身按 ITD-01/ITD-02 的契约漂移要求正确失败。

## 变更

1. 重新生成案例目录：133 个操作 × 6 场景 = 798 个案例，`sourceSha256` 绑定当前 OpenAPI。
2. 为需要真实服务端状态的新操作补充生成器请求模板与运行夹具：
   - 审查工作单使用结构完整的 `work` 负载，保存时使用 `force` 以避免同一次运行内重复保存触发乐观并发冲突；
   - 提醒已读、生命周期、Check 发布把持久化字段纳入业务断言的状态字段；
   - 集成数据库登记一行结构完整的 PR 试跑模型夹具，供生命周期与评估报告接口验证状态机与报告校验；
   - 集成仓库归属到发起请求的用户账户，使“项目所有者管理 Check 发布”的权限路径可以被执行。
3. 同步 `integration_test/` 交付包中的脚本副本，更新 README 的操作与案例计数。

## 影响

- 机器检查从 11 个操作缺场景降为 0 个问题，798 个案例全部实际执行通过。
- 人工复核仍缺 11 个新操作的签署；报告保持 `humanReviewComplete=false`、`passed=false`。AI 不代替审核人签署，Change 不把该状态写成已通过。
- 不改变任何产品接口、错误码或默认模型；夹具只用于隔离的集成测试数据库。
