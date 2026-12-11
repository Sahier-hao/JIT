# 设计：案例生成与运行夹具

## 生成器

`backend/jit_baseline/integration_delivery.py` 的 `build_case_skeleton` 继续从 OpenAPI 动态生成全部操作与六场景。`_operation_request_override` 为无法从 schema 推出有效业务负载的操作提供显式模板：

- `saveUserReviewWork`：请求 `work` 取运行夹具中的完整工作单（`key`、`owner`、`name`、`number`、`interest`、`revision`、`latestSnapshotId`、`viewedSnapshotId`、`rounds`），并携带 `force=true`。同一进程内该操作会被正常、业务断言和并发场景各执行一次；不带 `force` 时第二次保存必然命中乐观并发冲突，无法验证成功路径。
- `importUserReviewWorks`：`works` 使用同一工作单夹具，验证导入与去重语义。
- `uploadModelEvaluationReport`：`report` 取运行夹具中身份与当前登记模型一致的完整评价报告；报告哈希由服务端按正文重算。
- `updateModelLifecycle`：请求 `state=trial`，即试用态模型的幂等写入。

其余新操作可由 OpenAPI 骨架直接生成：路径参数使用 `{{fixture:...}}`，请求体使用 schema 必填字段。

## 运行夹具

`backend/scripts/integration_delivery.py` 的 `_seed_extended_fixtures` 在隔离数据库中：

1. 登记一行 PR 试跑模型：`model_version` 状态 `ready`、`lifecycle_state=trial`、`featureSchemaVersion=jitline-git-java-v1`，并写入对应的 `experiment_run`、`run_location` 和 `dataset_version`。生命周期和评估报告只接受该 schema 族；集成测试不携带真实训练产物，夹具只替代模型包文件，状态机、报告结构校验、哈希与持久化仍由真实服务代码执行。夹具在 `payload.limitations` 中明确标注不代表真实训练产物。
2. 构造与夹具模型身份一致的评估报告：模型身份（`modelId`、`artifactRunId`、`modelSha256`）来自夹具行，样本、指标、门槛、结论满足 `validate_report` 的完整结构。
3. 把集成仓库的 `owner_user_id` 设为发起用户账户，并写入 `github_login`，使 Check 发布的“项目所有者”权限路径可执行；发布开关仍默认关闭，案例验证关闭写入与管理视图。
4. 提供 `reviewWorkKey` / `reviewWork` 夹具，供保存与导入案例复用。

## 断言

`_evaluate` 的 `state_transition` 状态字段补充 `lifecycleState`、`eventIds`、`revision`。这三个字段是相应接口真实持久化状态的响应键；补充只放宽可识别字段集合，不放宽状态码、错误信封、业务身份或并发一致性断言。

## 人工复核

`generate-review` 会生成 133 个操作的清单，但本 Change 不填写、不覆盖 `review-template.json` 的签署内容。报告因此保持 `humanReviewComplete=false`，CI 的 report 步骤仍以非零退出，直到真人完成 11 个新操作的六场景复核。该状态是交付契约要求，不是机器检查回归。

## 验证

- `generate-cases`：133 操作、129 业务操作、4 admin 认证操作、798 案例。
- `validate-cases --require-ready`：0 问题。
- `validate-provenance`：0 问题。
- `run-cases` 全量：798 通过、0 失败。
- `report`：`machineChecksPassed=true`、`machineProblems=0`、`humanReviewComplete=false`、`humanReviewProblems=11`（仅缺新操作签署）。
- `backend/tests/test_integration_delivery.py`：7 通过。
