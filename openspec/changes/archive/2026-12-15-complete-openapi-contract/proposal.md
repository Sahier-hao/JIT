## Why

Q4 首次交付只补录了 6 个用户/项目数据只读路由，`docs/api/openapi-undocumented.txt` 仍保留 48 个操作，其中包含登录与账户、个人资料、数据导入、清洗、训练实验与任务、数据集构建、模型列表、行级研究、PR 静态规则与仓库管理等活跃用户与管理员路由。这些操作缺少人工严格契约，生成契约、前端类型和集成案例清单无法完整反映当前产品行为；同时既有部分共享 schema 与真实响应存在漂移（如错误码枚举缩进、切分预设、训练任务字段与创建项目响应）。

## What Changes

- 逐个对照真实 FastAPI 实现，在 `docs/api/openapi.yaml` 补齐剩余 48 个操作的严格 OpenAPI 契约：声明权限会话、路径与查询参数、请求体、响应结构、错误状态码、会话 cookie 与下载响应头，不使用空壳或宽泛对象替代真实字段。
- 修正被新路由暴露的既有共享 schema 漂移：`GlobalErrorCode` 枚举与缩进、`SplitPreset`/`SplitPolicy`/`SplitPreview` 的预设、准入策略与 `admission` 字段、`DatasetQuality` 可选字段、`DatasetBuildTaskCreate`/`DatasetBuildTaskView` 的 `withText`、`TrainingTaskView` 的完整任务字段与训练历史/类别策略、`CalibrationEligibility` 分区计数以及创建项目的响应结构。
- 清空 `docs/api/openapi-undocumented.txt` 的操作项，保持 `check_openapi_paths.py` 不放宽检查：缺失或过期清单项仍失败。
- 从人工契约重新生成 `docs/api/openapi.generated.yaml`、前端 API 类型与 `integration_test/cases/api-cases.json`，同步操作与案例计数、文档入口说明和 OpenSpec 主规格。
- 增加真实响应契约测试：使用一次性数据库、临时数据集目录和受控服务依赖，校验认证、个人资料、模型、数据导入/清洗/导出、数据集构建、训练实验与任务、仓库管理、行级研究与 PR 静态规则的真实 JSON、错误信封与二进制下载响应。
- 保留集成测试人工复核边界：自动化只提供机器检查与证据，不代替真人签署。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `product-documentation`：增加全部代码操作进入人工严格契约、已知缺口清单清零、派生契约同步与真实响应校验的要求。

## Impact

只涉及文档、人工与生成契约、前端生成类型、集成案例清单、契约测试与规格；不改变任何接口运行时行为、数据库迁移、模型、权限规则或正式数据。剩余 48 项清零后人工契约覆盖 199 个操作（195 个业务操作与 4 个管理员认证操作）。
