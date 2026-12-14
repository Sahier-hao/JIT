## Context

当前代码通过 FastAPI 暴露 199 个操作，人工 OpenAPI 已有 151 个严格契约操作，已知缺口清单保留 48 个。剩余操作横跨 `/api/user/*`、`/api/v1/user/*`、`/api/admin/*`、`/api/v1/research/*`、`/api/v1/pr-snapshots/*`、`/api/v1/repositories/*`、`/api/v1/training-experiments/*` 以及 `/api/health`。它们共享统一的 `SharedError` 错误信封、`UserSession`/`AdminSession` cookie 边界、`X-Request-Id` 与 `Cache-Control: no-store` 中间件，并包含 JSON、204 无内容和 ZIP 下载等响应类型。

`check_openapi_paths.py` 以路径形状比较代码路由与人工契约，允许已知缺口清单但拒绝缺失和过期清单项；`openapi_operation_inventory.py` 从人工契约计算操作清单；前端类型与集成案例清单都由人工契约派生。既有若干共享 schema 与当前实现不一致，若只追加 48 个操作会把错误结构继续传递到生成类型与案例中。

## Goals / Non-Goals

**Goals**

- 199 个代码操作全部进入人工严格契约，`openapi-undocumented.txt` 操作项为空，路径检查在缺失、过期或清单残留时失败。
- 剩余 48 个操作的权限、参数、请求、响应、错误与下载/会话头与真实实现一致，并有真实响应契约测试。
- 修正被新契约引用或暴露的共享 schema 漂移，不降低既有 schema 的严格性。
- 生成契约、前端类型、集成案例清单、计数、文档与规格保持一致；人工签署边界保持不变。

**Non-Goals**

- 不修改接口业务行为、权限规则、数据库迁移、模型产物或正式数据。
- 不把既有历史或脱敏文档全部重写；不替代集成测试的人工复核签署。
- 不新增集成测试案例语义执行框架之外的新运行器；仅刷新契约派生的案例目录并保持现有校验规则。

## Decisions

### 1. 按真实服务实现逐项定义严格 schema

每个新增操作从对应路由函数、服务层返回值和错误映射逐项提取字段、可空性、枚举、上限与错误码；对分页、上传、后台任务与下载分别声明查询参数、二进制请求体、任务状态与 `application/zip` + `Content-Disposition` 响应。对复杂但真实存在的嵌套结构定义具名 schema（如 `CurationPreview`、`CurationStats`、`TrainingExperiment`、`TrainingExperimentComparison`、`UserDatasetBuildTaskView`、`ResearchLineModelMetadata`、`ResearchLineModelScore`、`PRCandidates`、`LineModelIdentity`、`SplitPreview` 准入事实），避免用空对象或 `additionalProperties: true` 作为顶层兜底。

### 2. 共享契约修正与新增 schema 一并完成

`GlobalErrorCode` 枚举补齐全部运行时错误码并修复原 YAML 缩进导致的合并字符串；`SplitPreset` 覆盖 8 个注册预设及自定义比例标识，`SplitPolicy` 的 `admission` 按真实返回改为字符串，`SplitPreview` 纳入 `DatasetAdmission` 与可空的成熟策略字段；`DatasetQuality` 补充标签状态与缺陷类型可选统计；`DatasetBuildTask*` 与 `TrainingTaskView` 补齐实现已返回字段；创建项目响应改为与 `PATCH` 相同的项目视图结构。所有修正只让契约更接近真实响应。

### 3. 以一次性环境做真实响应校验

新增契约测试通过临时目录中的一次性 SQLite 目录库、临时数据集目录、受控 GitHub/收集/训练替身与真实 FastAPI `TestClient` 调用端点；对每个新操作使用 `jsonschema` 校验真实响应、错误信封与请求 ID，对下载检查媒体类型与 `Content-Disposition`。测试不依赖被 `.gitignore` 排除的大体积公开数据集，也不写入正式库或产物目录。

### 4. 派生文件与证据重新生成

运行 `export_openapi.py`、`npm run types:api` 与 `integration_delivery.py generate-cases` 更新生成契约、前端类型和 1194 个集成案例；更新 `test_openapi_operation_inventory.py`、`integration_test/README.md`、`docs/当前产品.md`、`docs/README.md` 与 `docs/项目文件索引.md` 的计数和说明。证据保存在 `docs/evidence/complete-openapi-contract/`，只包含脱敏命令输出与前后状态。

## Risks / Trade-offs

- [真实响应字段随实现演化] → 契约测试使用真实服务响应校验，未来新增字段会被严格 schema 暴露并需要同步更新契约。
- [既有测试依赖被 `.gitignore` 排除的 `openstack.csv`] → 新测试全部使用自建小数据集与临时夹具，不依赖该文件；受影响既有测试在具备数据的环境中另行复跑。
- [严格 schema 对旧数据或可选字段过紧] → 对实现中存在多形态的字段（如训练历史、集合来源、成熟策略协议）使用有界联合类型或可空字段，仍保留顶层必填与拒绝未知字段。
- [集成案例数量增长到 1194] → 仍由人工契约动态生成，机器校验与真人复核继续分离；不自动代签。

## Migration Plan

无数据库迁移。更新文档、人工/生成契约、前端生成类型、集成案例清单、契约测试、证据与 OpenSpec 规格；回滚时回退这些文件即可。
