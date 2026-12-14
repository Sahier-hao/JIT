## 1. 补齐剩余 OpenAPI 严格契约

- [x] 1.1 逐个对照 FastAPI 路由与真实服务实现，在 `docs/api/openapi.yaml` 补齐剩余 48 个操作的权限会话、路径/查询参数、请求体、成功响应、错误状态与下载/会话响应头，定义具名严格 schema。
- [x] 1.2 修正共享 schema 漂移：`GlobalErrorCode` 枚举与缩进、`SplitPreset`/`SplitPolicy`/`SplitPreview` 预设与准入字段、`DatasetQuality` 可选统计、`DatasetBuildTask*` 的 `withText`、`TrainingTaskView` 完整字段、`CalibrationEligibility` 分区计数与创建项目响应结构。
- [x] 1.3 清空 `docs/api/openapi-undocumented.txt` 操作项，运行 `check_openapi_paths.py` 确认代码 199 个操作全部进入人工契约且无缺失或过期清单项。

## 2. 派生契约、计数与文档

- [x] 2.1 重新生成 `docs/api/openapi.generated.yaml`、前端 API 类型与 `integration_test/cases/api-cases.json`，确认操作 199（业务 195、管理员认证 4）与案例 1194 一致。
- [x] 2.2 更新 `test_openapi_operation_inventory.py`、`integration_test/README.md`、`docs/当前产品.md`、`docs/README.md` 与 `docs/项目文件索引.md` 的计数和已知缺口说明。

## 3. 测试与证据

- [x] 3.1 增加静态契约测试与真实响应契约测试，覆盖剩余 48 个操作的请求结构、真实成功/错误响应、会话标头、二进制下载与权限/配额/状态错误。
- [x] 3.2 运行新增与受影响后端测试、OpenAPI/文档/集成案例检查、前端类型检查、lint、构建与单元测试，并在 `docs/evidence/complete-openapi-contract/` 保存脱敏命令输出与说明。
- [x] 3.3 记录真实环境限制：现有 `test_dataset_zip_import.py::test_published_training_replays_the_original_effort_scale` 在当前 Python 环境因缺少 `torch` 失败；前端全量并行测试中 `ProductWorkspace.test.tsx` 在负载下超时，单独复跑 8/8 通过。

## 4. 归档与交付

- [x] 4.1 运行 `openspec validate complete-openapi-contract --strict`，归档变更并同步 `product-documentation` 主规格。
- [x] 4.2 提交并推送到原分支 `docs-q4-doc-001-003`，更新原 PR #158 描述与证据；不合并、不代替真人签署。

## Workflow follow-up

- 集成测试报告仍需真人逐操作复核签署；自动化测试与证据不代签。
- 本机后端服务由维护者重启以加载当前分支；本次不停止任何正在运行的服务。
