# 剩余 OpenAPI 操作严格契约补齐证据

验证日期：2026-12-15。基线 `69edaa87`，分支 `docs-q4-doc-001-003`，工作区为 Q4 独立 worktree。

## 1. 修复前后

| 项目 | 修复前 | 修复后 |
| --- | --- | --- |
| 人工 OpenAPI 操作 | 151（业务 147、管理员认证 4） | 199（业务 195、管理员认证 4） |
| 已知缺口清单 | 48 项 | 0 项（`docs/api/openapi-undocumented.txt` 仅保留说明注释） |
| 人工契约组件 schema | 265 | 353 |
| 集成案例清单 | 906 个案例 | 1194 个案例（199 × 6） |
| 新增操作契约 | 48 个仅在缺口清单或缺失 schema | 48 个全部逐个对照真实路由与实现补齐 |
| 生成契约 / 前端 API 类型 | 与 151 操作契约一致 | 重新生成并与 199 操作契约一致 |

48 个新增操作清单见 [commands/operations-added.txt](commands/operations-added.txt)。新增操作覆盖：

- 普通用户账户：`GET /api/user/session`、`POST /api/user/register`、`POST /api/user/login`、`POST /api/user/logout`、`POST /api/user/password`、`GET/PATCH /api/v1/user/profile`、`POST /api/v1/user/github/link`、`GET /api/v1/user/models`。
- 用户数据：CSV/ZIP 导入、后台导入任务列表与详情、数据集导出、切分预览、用户清洗预览/派生、删除自有数据版本、数据集构建创建/分页/详情/取消/重试。
- 用户训练：训练实验创建/列表/详情/对比/登记，训练任务取消/重试。
- 管理员：训练实验创建/详情/对比，清洗预览/派生/对比/导出，数据集共享开关。
- 项目与平台：仓库 PATCH/DELETE、分析历史上报列表与删除、行级研究模型元数据与打分、PR 固定快照静态规则候选读取与执行、`GET /api/health`。

## 2. 共享 schema 修正

- `GlobalErrorCode`：修复原 YAML 缩进导致的合并枚举值，补齐运行时错误码，使所有 `SharedError` 响应码与真实错误表一致。
- `SplitPreset`、`SplitPolicy`、`SplitPreview`：覆盖 8 个注册预设与 `temporal-custom-*`，`SplitPolicy.admission` 按真实返回声明为字符串，`SplitPreview` 增加准入事实与真实成熟策略字段。
- `DatasetQuality`：补充可选的 `labelStatusCounts` 与 `defectType` 统计。
- `DatasetBuildTaskCreate` / `DatasetBuildTaskView`：补充 `withText`；项目创建与 PATCH 响应均声明为实际的项目视图结构。
- `TrainingTaskView` / `CalibrationEligibility`：补齐实验、归属、参数、训练历史、类别策略、校准资格分区计数等真实响应字段。
- `SplitPreset` 等 schema 修正同时让既有路由的真实响应符合严格契约。

## 3. 契约与真实响应测试

新增：

- `backend/tests/openapi_contract_support.py`：按 `docs/api/openapi.yaml` 校验状态码、响应 schema、请求 ID 与二进制下载媒体类型/附件头。
- `backend/tests/test_openapi_completed_contract.py`：静态断言 48 个操作、空缺口清单、严格 schema；真实调用健康检查、会话、注册/登录/退出/改密、个人资料、GitHub 关联成功与失败、模型列表（非空合成模型行）、仓库创建/重命名/选择视图/同步历史/删除、行级研究元数据与打分、PR 静态规则候选读取/执行/错误。
- `backend/tests/test_openapi_dataset_training_contract.py`：真实调用用户 CSV/ZIP 导入、后台导入任务、切分预览、清洗预览/派生、数据集导出、管理员清洗对比/导出、数据集共享、数据版本删除、数据集构建创建/运行/取消/重试、用户与管理员训练实验/对比/登记、训练任务取消/重试。

真实响应契约测试全部使用一次性 SQLite 目录库、临时数据集目录、受控 GitHub/收集/训练替身，不写入正式库、模型产物或数据集目录，不包含大体积公开数据集依赖。

## 4. 验证命令与真实结果

| 命令 | 真实结果 | 输出 |
| --- | --- | --- |
| `python backend/scripts/check_openapi_paths.py` | 通过，代码 199 个操作均在人工契约中，exit=0 | [openapi-paths.txt](commands/openapi-paths.txt) |
| `python backend/scripts/openapi_operation_inventory.py` | 199 操作，195 业务操作，4 管理员认证操作，158 高风险 | [inventory.txt](commands/inventory.txt) |
| `python backend/scripts/check_docs_links.py` | 通过 | [docs-links.txt](commands/docs-links.txt) |
| `python backend/scripts/integration_delivery.py validate-cases --require-ready` | passed=true，problems=[] | [cases-validate.txt](commands/cases-validate.txt) |
| `python backend/scripts/integration_delivery.py validate-provenance --manifest integration_test/provenance/manifest.json` | passed=true，problems=[] | [cases-provenance.txt](commands/cases-provenance.txt) |
| 受影响后端契约与回归测试（新增契约测试、OpenAPI 静态测试、操作清单、集成案例、路由错误覆盖、数据集构建、仓库管理、PR 审查、行级研究与数据集 ZIP 导入等） | 114 passed, exit=0 | [backend-tests.txt](commands/backend-tests.txt) |
| `test_dataset_zip_import.py`（排除依赖 `torch` 的既有训练复放用例） | 10 passed, 1 deselected, exit=0 | [backend-dataset-import-tests.txt](commands/backend-dataset-import-tests.txt) |
| `npm run check:api-types && npm run typecheck` | 类型一致，typecheck 通过，exit=0 | [frontend-types.txt](commands/frontend-types.txt) |
| `npm run lint` | 通过，仅保留既有 react-hooks / set-state-in-effect 警告，exit=0 | [frontend-lint.txt](commands/frontend-lint.txt) |
| `npm run build` | 构建成功，exit=0 | [frontend-build.txt](commands/frontend-build.txt) |
| `npm test` | 全量并行运行 106 文件通过 / 1 文件超时（825 用例通过、2 用例在负载下等待超时）；单独复跑 `ProductWorkspace.test.tsx` 8/8 通过 | [frontend-tests.txt](commands/frontend-tests.txt) |
| `openspec validate complete-openapi-contract --strict` + 归档 | 变更有效，已归档为 `2026-12-15-complete-openapi-contract` 并同步 `product-documentation` 主规格（新增 PD-19、PD-20） | [openspec.txt](commands/openspec.txt) |

环境限制说明：

- 本机当前 Python 解释器未安装 `torch`，既有测试 `test_dataset_zip_import.py::test_published_training_replays_the_original_effort_scale` 在加载 `ml/deep.py` 时 `ModuleNotFoundError: No module named 'torch'`；新增契约测试不依赖 `torch` 且全部通过。未修改该依赖或测试。
- 前端全量并行测试在 jsdom 负载下 `ProductWorkspace.test.tsx` 两个用例等待超时；该文件单独复跑 8/8 通过。本次前端仅重新生成 API 类型文件，未改运行时代码。
- 集成测试人工复核仍为未签署状态；本次不填写审核人、不代签、不合并 PR。

## 5. 文档与数据库

- `README.md` 数据库版本沿用第 57 版说明（本次无数据库迁移）。
- 更新 `docs/当前产品.md`、`docs/README.md`、`docs/项目文件索引.md`、`integration_test/README.md` 的操作、案例计数与已知缺口状态。
- 归档 OpenSpec 变更位于 `openspec/changes/archive/2026-12-15-complete-openapi-contract/`，主规格 PD-19、PD-20 已同步到 `openspec/specs/product-documentation/spec.md`。

## 6. 集成案例真实执行修复（2026-12-15，基线 `b133488a`）

PR #158 的 key CI（run `49346764734`、job `151856640101`）在 `Integration test delivery audit` 失败：`run-cases` 1194 条案例中 1085 通过、109 失败。失败覆盖 48 个 OpenAPI 新增操作以及 6 个前序文档修复新增操作（共 54 个，清单见 [operations-followup.txt](commands/operations-followup.txt)），同时暴露并修复了 4 处服务端缺陷：

- `POST /api/admin/curation/preview`、`POST /api/admin/curation/derive`：非字符串 `datasetVersion` 会触发 `TypeError` 并返回 500；现在校验请求体并返回 422 `INPUT_INVALID`。
- `GET /api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset/szz`：非法 `offset` 因 `RequestError` 构造参数错误返回 500；现在返回 422 `INPUT_INVALID`。
- 并发导入内容相同的 CSV：发布、登记与归属写入存在竞态，第二个请求返回 503；现在串行发布并复用同一版本。
- 并发删除同一用户数据版本：归属检查存在竞态，第二个请求返回 403；现在串行删除并返回 404。

54 个新增操作的六场景补齐了专属夹具、状态隔离与业务断言：

- 每次运行使用一次性 SQLite 目录库、复制后的临时数据集目录，以及受控本地 GitHub/DeepSeek/训练/同步/构建替身，不访问正式库、真实第三方账号或服务。
- 账户、资料、密码、GitHub 关联按场景使用独立账户，校验响应字段、会话状态、PBKDF2 密码轮换与持久化；注册、登录、退出、改密、并发冲突分别验证具体状态与错误码。
- 删除、清洗派生、共享、导入、构建、训练实验/任务使用独立夹具与独立场景状态，校验错误码、幂等复用、并发身份一致与终态；二进制下载校验媒体类型、附件名与 ZIP 必要/禁止成员。
- 行级研究模型校验模型身份、排序与贡献结构；PR 候选校验规则命中、路径与持久化；固定分析数据集/SZZ/导出校验身份、字段、ZIP 成员与错误信封。
- 未删除任何案例、未降低状态门槛、未用 `validate-cases` 代替执行。

验证结果（基于本次工作区修改，结果绑定基线 `b133488a`）：

| 命令 | 真实结果 | 输出 |
| --- | --- | --- |
| `python backend/scripts/integration_delivery.py validate-cases --require-ready` | passed=true，problems=[] | [cases-validate.txt](commands/cases-validate.txt) |
| `python backend/scripts/integration_delivery.py validate-provenance --manifest integration_test/provenance/manifest.json` | passed=true，problems=[] | [cases-provenance.txt](commands/cases-provenance.txt) |
| `python backend/scripts/integration_delivery.py run-cases --output integration_test/evidence/case-results.jsonl` | 1194 passed / 0 failed，exit=0（新增 54 操作共 324 条全通过） | [integration-cases-run.txt](commands/integration-cases-run.txt) |
| `python backend/scripts/integration_delivery.py build-matrix --results integration_test/evidence/case-results.jsonl --output integration_test/evidence/matrix.json` | passed=true，199 操作 / 1194 案例，exit=0 | [integration-matrix.txt](commands/integration-matrix.txt) |
| `python backend/scripts/integration_delivery.py report ...` | machineChecksPassed=true，machineProblems=0，humanReviewComplete=false，humanReviewProblems=54，exit=1（人工复核阻塞） | [integration-report.txt](commands/integration-report.txt) |
| 受影响后端测试（OpenAPI 契约、项目数据集、操作清单、集成目录、ZIP 导入；排除缺 torch 的既有训练复放） | 62 passed，1 deselected，exit=0 | [retest-backend-tests.txt](commands/retest-backend-tests.txt) |
| `openspec validate product-documentation --strict` | Specification 'product-documentation' is valid | [openspec-followup.txt](commands/openspec-followup.txt) |
| `python backend/scripts/check_openapi_paths.py` | 通过（199 操作） | [openapi-paths.txt](commands/openapi-paths.txt) |
| `python backend/scripts/check_docs_links.py` | 通过 | [docs-links.txt](commands/docs-links.txt) |

人工复核阻塞：`integration_test/provenance/review/review-template.json` 仍保留 145 个既有操作的真人签署记录；本次新增的 54 个操作等待真人复核签署，未代签、未修改等待签字的复核记录。机器检查通过后，`report` 仍因 `humanReviewComplete=false`（54 个新增操作缺少复核结论）返回 exit=1，CI key 任务的完整通过仍需真人完成这 54 个操作的复核签署。主规格新增 PD-22 记录真实夹具执行、并发证据与签署边界要求。

## 7. 独立执行与待复核清单

[54 个操作的空白复核清单](pending-review-54.json) 由 `generate-review` 生成，按操作 ID 排除原有的 145 项。清单包含 324 个待核对场景及预期断言，未填写任何审核人或结论。请勿用这份增量清单覆盖原始签署文件。

在修复提交 `fd62e217` 上按第 6 节的命令独立执行，六类场景各 199 条通过，0 失败、0 缺失、0 跳过。交付包使用这一轮实际执行记录。签名在断言后转成 SHA-256 摘要，避免并发响应带入本机文件地址。逐条比对确认签名数量与去重数量不变，状态码、断言结果保持原值。重新构建矩阵后机器问题 0 项，待人工复核 54 项，报告退出码 1。仅缺少人工复核时仍保留该退出码。

- 导出修正后执行 `python backend/scripts/integration_delivery.py run-cases --operation-id listDatasets --operation-id listUserDatasets --output <临时目录>/recheck.jsonl`，12 条通过。核查全部并发签名为 64 位十六进制摘要，未发现本机文件地址。
- `python backend/scripts/integration_delivery.py verify-package` 返回 `{"passed": true, "problems": []}`。
- 在 backend 目录执行 `python -m pytest tests/test_integration_delivery.py tests/test_openapi_dataset_training_contract.py tests/test_project_datasets.py tests/test_dataset_zip_import.py -q`，33 项通过，包含训练回放。单独复跑 XLSX 行数超限用例，响应为 413，openpyxl 关闭写入流时有警告。
