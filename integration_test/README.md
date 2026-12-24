# 集成测试交付

> 四类测试总览见交付包根目录 `README.md`（相对路径 `../README.md`）。

本目录是可提交的集成测试交付包。仓库中的 OpenAPI、后端工具和真实 E2E 仍是维护源；打包命令会把同一提交的源码副本、执行结果、来源材料和人工复核记录统一放入本目录。

## 当前状态（2026-12-18）

- 契约：199 个操作（195 业务 + 4 admin 认证），每操作 6 类场景共 1194 个案例。
- 机器检查：**通过**（`machineChecksPassed=true`；六场景 199/199 通过，高风险操作 162/162 通过）。
- 人工复核：**完成**（审核人荀浩，`reviewedAt=2026-12-18`；199 操作 × 6 场景结论均为 `accepted`，`coreAssertionsReviewed=true`）。
- 最终状态：**通过**（`passed=true`）；证据见 `report.md`（仓库维护源为 `integration_test/evidence/report.md` / `report.json`；gitHead `984f5449`，OpenAPI SHA-256 `7bbce0a8…` 与当前 `main @ 6aa850b6` 一致）。
- 来源统计：[AI生成] 955、[AI生成-人工修改] 0、[手写] 239
- 前后端联调复核（2026-12-23，候选 `6aa850b6`）：三条 Playwright E2E 旅程 predictions / training-evaluation / guided-evidence 均 1 passed，产出 11 张截图与 150 条脱敏 HAR 记录；证据见 `screenshots/` 与 `evidence/`（旧 2026-12-17 9 张截图已由本轮候选重跑证据替换）。

## 当前范围

- OpenAPI 当前生成 199 个操作：195 个业务操作和 4 个 admin 认证操作。
- 每个操作固定六类场景：正常、缺参、非法参数、边界、业务断言、并发或故障。
- 案例总数由契约动态计算，当前为 1194 个。
- 全部六场景使用一次性目录库、临时数据集目录与受控本地依赖执行；新增操作绑定真实夹具、状态前置与业务断言。
- 矩阵只接受实际执行结果，不再使用业务域默认映射。

## 快速复现

### 现场演示 / 快速校验（推荐，不覆盖冻结证据）

```powershell
Set-Location backend
# 1. 集成测试工具自身的 9 条单元测试（预期 9 passed）
.\.venv\Scripts\python.exe -m pytest tests\test_integration_delivery.py -v --basetemp=..\.cache\sprint2-unit\pytest-int-tmp
# 2. 校验 1194 条接口案例契约完整（预期 passed: true）
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-cases --require-ready
# 3. 校验来源清单（预期 passed: true）
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-provenance --manifest ..\integration_test\provenance\manifest.json
# 4. 校验交付包里的 199 操作人工复核记录（预期 passed: true）
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-review --review ..\交付包\integration_test\review\review-template.json
# 5a. 只跑 1 个接口 createPrediction（6 条场景，普通 PowerShell 预期 6/6 passed，含并发 [201, 201]；结果写入 temp/ 不碰正式报告）
.\.venv\Scripts\python.exe scripts\integration_delivery.py run-cases --operation-id createPrediction --output ..\temp\demo-predict.jsonl
# 5b. 连跑 3 个核心接口（用户登录 + 导入数据集 + 创建预测，共 18 条，适合现场演示）
.\.venv\Scripts\python.exe scripts\integration_delivery.py run-cases --operation-id userLogin --operation-id importDataset --operation-id createPrediction --output ..\temp\demo-core.jsonl
# 5c. 只跑前 30 条快速体验
.\.venv\Scripts\python.exe scripts\integration_delivery.py run-cases --limit 30 --output ..\temp\demo-30.jsonl
# 5d. 全跑全部 199 个接口（全部 1194 条，耗时较长；输出到 temp/ 不覆盖冻结证据）
.\.venv\Scripts\python.exe scripts\integration_delivery.py run-cases --output ..\temp\demo-all-1194.jsonl
```

常用 `operationId` 速查（完整 199 个见 `postman/接口测试用例.xlsx` 的 `operationId` 列）：

| `operationId` | 对应接口 | 说明 |
|---|---|---|
| `userLogin` | `POST /api/user/login` | 普通用户登录 |
| `adminLogin` | `POST /api/admin/login` | 管理员登录 |
| `importDataset` | `POST /api/v1/datasets/import` | 导入数据集 |
| `listModels` | `GET /api/v1/models` | 查询模型列表 |
| `createPrediction` | `POST /api/v1/predictions` | 创建预测 |
| `createPredictionBatch` | `POST /api/v1/prediction-batches` | 创建批量预测批次 |

### Postman 核心接口演示集（可直接导入一键运行）

`postman/core-demo.postman_collection.json` 是 Postman Collection v2.1 的可运行核心集，按顺序串联 11 个请求：健康检查 → 注册一次性演示普通用户 → 登录并保存会话 → 获取用户可用模型列表并提取 `modelId` → 合法单条预测并保存 `batchId` → 查询批次详情并断言 `risk` 位于 `[0,1]` → 缺字段 422 → 非法负值 422 → 查询历史批次列表并核对 `batchId` → 退出登录 → 未认证访问受保护接口 401。每个请求的 Tests 脚本含真实 `pm.test(...)` 业务断言，描述以 `来源：[AI生成]` 或 `来源：[手写]` 开头（8 条 [AI生成]、3 条 [手写]）；`demoUsername`、`demoPassword` 默认为非真实占位值，注册请求的预请求脚本每次运行自动覆盖为唯一随机用户名与强口令，`modelId`、`batchId` 由脚本从响应提取。

运行前提：目标后端有至少一个 `state=ready`、已启用、已共享且 `featureSchemaVersion=openstack-six-v1` 的模型（管理端将模型设为对普通用户共享；内置模型默认未共享）。

导入与一键运行步骤：

1. 启动后端（如 `scripts\dev.cmd`，或 `backend\.venv\Scripts\python.exe -m jit_baseline.cli serve --port 8000`），确认 `http://127.0.0.1:8000/api/health` 返回 200。
2. 打开 Postman → `File` → `Import` → 选择本目录 `postman/core-demo.postman_collection.json`。
3. 在 Collection 的 Variables 页确认 `baseUrl` 默认 `http://127.0.0.1:8000`（如服务在隔离端口则改为对应地址）。
4. 右键集合选择 `Run collection`（或按顺序点击请求），保持全部 11 个请求勾选后点击 `Run`。会话 Cookie 由 Postman Cookie Jar 自动保存，无需手工复制令牌。
5. 预期 11 个请求状态码依次为 `200 / 201 / 200 / 200 / 201 / 200 / 422 / 422 / 200 / 204 / 401`，所有 `pm.test` 断言通过（绿色）。

说明：`postman/integration-delivery.postman_collection.json` 的全量 199 操作 × 6 场景 = 1194 条仍是契约模板（955 条 [AI生成]、239 条 [手写]；请求含 `{{fixture:...}}` 等外部夹具变量，且多数请求依赖测试前置夹具，不能直接用 Collection Runner 顺序跑通）；可直接跑通的核心演示集是 `core-demo.postman_collection.json`，完整用例由 `scripts/integration_delivery.py run-cases` 执行。

### 前后端真实浏览器联调（Playwright，自动起停隔离前后端）

无需提前启动 `dev.cmd`，脚本会用独立临时数据库与隔离端口自动拉起前后端，跑完自动关停：

```powershell
Set-Location frontend
# 1. 弹窗直观演示（最推荐给老师看：真实 Edge 窗口自动登录、点预测、核对结果）
$env:JIT_FRONTEND_PORT='18825'; $env:JIT_SERVICE_PORT='18824'; $env:JIT_E2E_PREDICTION_MODE='1'
npx playwright test --project=predictions --headed

# 2. 后台静默跑 3 条联调脚本（不弹窗，跑完预期各 1 passed）
# 2a. 预测流程联调（隔离端口 18824/18825）
npm run test:e2e:predictions
# 2b. 训练与模型评估联调（隔离端口 18830/18831）
npm run test:e2e:training-evaluation
# 2c. 引导式审查与 PR/提交行级证据联调
npm run test:e2e:guided-evidence
```

运行截图与抓包写入仓库 `docs/evidence/_run/`；已留档的 11 张联调截图在本目录 `screenshots/`（2026-12-23 候选 `6aa850b6` 重跑，三条 E2E 全部 1 passed）；脱敏 HAR、可读 HTTP JSONL、browser-results 与 network-manifest 见 `evidence/`。

### 全量重跑与报告门禁

> 注意：下列命令会覆写仓库 `integration_test/evidence/` 下的冻结证据；且仓库侧 `validate-review` 需已同步 199 操作的复核记录（未合入 2026-12-18 证据分支时请改用上方指向交付包 `review-template.json` 的校验命令）。

```powershell
Set-Location backend
.\.venv\Scripts\python.exe scripts\integration_delivery.py generate-cases
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-cases --require-ready
.\.venv\Scripts\python.exe scripts\integration_delivery.py run-cases --output ..\integration_test\evidence\case-results.jsonl
.\.venv\Scripts\python.exe scripts\integration_delivery.py build-matrix --results ..\integration_test\evidence\case-results.jsonl --output ..\integration_test\evidence\matrix.json
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-provenance --manifest ..\integration_test\provenance\manifest.json
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-review --review ..\integration_test\provenance\review\review-template.json
.\.venv\Scripts\python.exe scripts\integration_delivery.py report --results ..\integration_test\evidence\case-results.jsonl --provenance ..\integration_test\provenance\manifest.json --review ..\integration_test\provenance\review\review-template.json --json ..\integration_test\evidence\report.json --markdown ..\integration_test\evidence\report.md
```

真实 Playwright 旅程会把 API 请求写入 `docs/evidence/_run/network/`。脱敏并生成可读记录：

```powershell
Set-Location frontend
node scripts/sanitize-network-evidence.mjs
```

## 报告状态

机器测试通过和人工复核是两个独立状态：

- `machineChecksPassed`：案例矩阵、来源材料和网络证据均通过。
- `humanReviewComplete`：真人逐操作、逐场景和核心业务断言均已签署。
- `passed`：只有上述两项同时为 true 才为 true。

AI 不得代替审核人签署，也不得把本地测试通过写成正式交付完成。

## 目录

```text
integration_test/
├── README.md                         # 本文件
├── report.md                         # 集成测试交付报告（199 操作 × 6 场景 = 1194 案例）
├── provenance-manifest.json          # 来源清单（12 个测试函数全部 [AI生成]）
├── evidence/                         # junit.xml、har/（3 份脱敏 HAR：guided-evidence、predictions、training-evaluation）、http/、browser-results-*.json、network-manifest.json、summary-rerun-20261223.md
├── postman/                          # api-cases.json（199 操作 × 6 场景 = 1194 案例）、接口测试用例.xlsx（可读版）、integration-delivery.postman_collection.json（1194 契约模板：955 条 [AI生成]、239 条 [手写]）、core-demo.postman_collection.json（11 请求可运行核心演示集：8 条 [AI生成]、3 条 [手写]）+ README
├── prompts/                          # AI 提示词归档（integration-delivery.md、integration_postman_demo_01.md）与契约副本 openapi.yaml
├── review/                           # review-template.json（199 操作 × 6 场景人工复核 accepted）、pending-operations.md
├── screenshots/                      # 前后端联调截图 11 张（2026-12-23 候选 6aa850b6 重跑）
├── scripts/                          # integration_delivery.py、sanitize-network-evidence.mjs + README
└── tests/                            # 后端/端到端测试源副本 + README
```

> 交付包按课程布局整理；仓库维护源 `integration_test/` 另有 `cases/`、`evidence/`、`provenance/` 与 `MANIFEST.json`。交付包 `evidence/` 已包含 `junit.xml`、`har/` 下 3 份 `.sanitized.har`（2026-12-23 候选 `6aa850b6` 重跑）、`http/` 下 3 份可读 HTTP JSONL、`browser-results-*.json`、`network-manifest.json` 与 `summary-rerun-20261223.md`；`case-results.jsonl`、`matrix.json` 仍只保存在仓库 `integration_test/evidence/`，未随包复制。`prompts/openapi.yaml` 为仓库 `docs/api/openapi.yaml` 的契约副本，完整提示词索引与审核记录见 `prompts/integration_postman_demo_01.md`。下方“快速复现”命令在仓库维护源目录执行。

## 人工复核

1. 运行 `generate-review` 生成逐操作清单。
2. 真人核对每个操作的六类请求、预期结果、错误码和业务断言。
3. 填写审核人、日期、每个场景结论和修改说明。
4. 重新运行报告门禁；未完成任一项时报告保持未通过。
