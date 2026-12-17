# 第三阶段候选整合收口验证证据（phase3-candidate-followup）

本目录记录候选分支 `phase3-integration-candidate` 上一轮收口的真实验证结果，起点提交为 `b4fec5135bfce7c135b8ab4cc2913ff5784d8649`，仅更新 PR #166 草稿分支。产品运行代码、历史迁移 SQL、API 契约、正式库与历史冻结证据均未改动；因此未重复执行产品未变化时的全量性能与浏览器套件。

## 1. 复现前后与结果

### 1.1 v7 升级测试（`backend/tests/test_model_policy.py`）

- **修复前复现**：原用例从最新版手工删表模拟 v7，保留了 052/057 等迁移创建且仍引用 `user_account`/`pr_snapshot` 的 8 张表（`ai_review_request`、`ai_review_suggestion`、`pr_model_evidence`、`repository_commit_unscored`、`repository_public_state`、`review_reminder_read`、`review_work`、`user_deepseek_key`）。在 SQLite 3.50.4 重放迁移 013 的 `DROP TABLE pr_snapshot` 时报 `sqlite3.OperationalError: no such table: main.user_account`，`initialize()` 将其映射为 `STORAGE_UNAVAILABLE`。
- **归因**：仅删除上述 8 张额外表后同一手动夹具可重放 8~57；用真实历史迁移 1~7 构造的 v7 库可正常升级，证明是测试夹具残留后续外键依赖，而非迁移缺陷。
- **修复后**：用 `MIGRATIONS[:7]` 的真实历史 SQL 建立 v7 库，写入实际登记产生的模型/运行/事件行、管理员 `keep-admin` 与历史 `repository_sync` 记录。保留原有断言并增加外键/完整性检查：连续两次 `initialize()` 升级后默认模型为 `min(first, second)`、模型数量与 ID 集合不变、`model_version` 既有列与 `registration_event` 全行不变、新增 `owner_user_id` 为空、管理员与历史同步保留、`PRAGMA foreign_key_check` 为空、`PRAGMA integrity_check` 为 `ok`。
- **验证**：`pytest tests/test_model_policy.py -q` → `20 passed in 109.19s`，exit=0。

### 1.2 课程单元测试清单与覆盖率

- **#151 用例来源核查**：`frontend/src/lib/sprint2Core.test.ts::toCommit 保留未评分状态与原因` 由提交 `20d41577`（PR #151，作者 Sahier-hao）新增；该用例标题无 `[AI生成]` 标记，提交信息、PR 与证据目录均无 AI 提示词归档。在独立增量清单登记为 `unconfirmed` 并标注待负责人确认，未补造 AI 来源或提示词，未改写既有 48 项人工签署。
- **修复前**：`validate_sprint2_unit_inventory --require-sources` 因上述用例未分类返回 exit=1；后端核心范围 144 passed，行覆盖 `629/780 = 80.64%`，分支 `198/290 = 68.28%`。
- **修复后**：
  - 新增独立增量清单 `docs/test-delivery/sprint2-unit-test/core-tests-increment.json`（16 项：15 个后端新增测试函数 + #151 用例）及待复核记录 `manual-review-increment.json`；校验器与报告支持合并增量清单，既有基础清单与 `manual-review.json` 保持原样。
  - 后端追加 15 个测试函数（参数化展开 31 条；新增 `[AI生成]` 标记与提示词归档 `prompts/backend-sprint2-unit-branch-increment.md`），覆盖 `evaluate` 输入校验与 Popt 未定义边界、自定义切分比例与分区拒绝、`prediction_input` 模型/身份/提交/数据集版本/整数溢出校验。
  - 后端：`175 passed in 7.84s`，exit=0；行覆盖 `660/780 = 84.62%`（≥80%），分支 `219/290 = 75.52%`（≥70%）。
  - 前端：`53 passed`，exit=0；行覆盖 `103/107 = 96.26%`，分支 `149/179 = 83.24%`。
  - 清单校验：结构检查通过，`validate_sprint2_unit_inventory --require-sources` 因 #151 来源待确认返回 exit=1；基础 48 个核心函数与 174 条基础测试节点不变，增量 16 项全部登记并保持 `manualReview.status=pending`。
  - 历史冻结包 `unit_test/`、`docs/evidence/deliver-sprint2-unit-test-report/` 与既有人工签署未改写。

### 1.3 OpenSpec strict 规格校验

- **修复前**：`npx openspec validate --specs --strict --no-interactive` → `59 passed, 4 failed (63 items)`，5 条警告均为 Requirement 正文超过 500 字符：DTC-01（686）、DTC-06（907）、FP-04（515）、ITD-07（540）、PEX-13（544）。
- **修复方式**：创建独立 OpenSpec change `phase3-candidate-followup-fixes`（spec-driven，含 proposal/design/tasks/delta specs），保留全部语义、Requirement 编号与既有 Scenario，将示例、列名、字段约束、记录字段与边界条件移入新增或扩展 Scenario 后归档为 `2026-12-17-phase3-candidate-followup-fixes`，由归档流程同步主规格并保留归档历史；未放宽校验或删除场景。
- **修复后**：5 条 Requirement 正文长度为 DTC-01 398、DTC-06 487、FP-04 287、ITD-07 293、PEX-13 275（均 ≤500）。`npx openspec validate --specs --strict --no-interactive` → `63 passed, 0 failed (63 items)`，exit=0；`npx openspec validate --all --no-interactive` → `63 passed, 0 failed`，exit=0。

### 1.4 #166 CI 机器失败核实

- PR #166 最新 CI（运行 `49961742380`，head `b4fec513`，workflow Continuous regression）`key` job 失败；失败步骤只有 `Integration test delivery audit`。
- 该步骤中 `run-cases` 通过（`cases=1194, passed=1194, failed=0`）；`report` 输出 `passed=false, machineChecksPassed=true, humanReviewComplete=false, machineProblems=0, humanReviewProblems=54`，退出码 1。
- 结论：机器检查通过，失败仅由 54 项人工复核未完成触发；按“仅人工复核则保留”原则未修改门禁、未代签。`full` job 仅在 schedule/workflow_dispatch 运行，本次 PR 事件为 skipped；`key` 后续前端/扩展步骤因上一步失败而 skipped（非失败）。

### 1.5 后端全量 pytest（作者夹具与 torch 环境）

- **命令**：`cd backend && .venv/Scripts/python.exe -m pytest -q --basetemp=<TMP>/pytest-jit-full-p3`
- **结果**：`1639 passed, 2 skipped, 4 warnings in 1665.54s (0:27:45)`，exit=0。
- **环境**：只读作者夹具 `backend/.cache/author-repos` 已就位，PyTorch `2.14.1+cpu` 可用；`test_author_repro.py` 与深度模型测试均未跳过，`test_model_policy.py` 全量通过。
- **真实跳过原因**：
  - `tests/test_catalog_api.py:552`：隔离工作树没有正式目录库 `backend/storage/catalog.sqlite3`（真实数据集尚未导入），未复制或改写正式库，按既有条件跳过。
  - `tests/test_deepseek_secrets.py:294`：`POSIX permissions only`，Windows 平台不运行 POSIX 目录/密钥权限用例。
- **说明**：4 warnings 为既有 openpyxl `WriteOnlyWorksheet` 关闭告警（`PytestUnraisableExceptionWarning`），非本次失败；测试全程使用一次性 basetemp。

## 2. 命令与输出（清单中的本机路径已相对化）

- [`commands/v7-fixture.txt`](commands/v7-fixture.txt)：v7 夹具复现、归因与修复后验证摘要。
- [`commands/unit-inventory.txt`](commands/unit-inventory.txt)、[`commands/unit-frontend.txt`](commands/unit-frontend.txt)、[`commands/coverage.txt`](commands/coverage.txt)：清单校验与两端课程单元测试/覆盖率真实输出。
- [`commands/openspec-specs.txt`](commands/openspec-specs.txt)：strict 与非 strict 规格校验真实输出。
- [`commands/ci-166.txt`](commands/ci-166.txt)：PR #166 CI 步骤状态与失败日志摘要。
- [`commands/backend-full.txt`](commands/backend-full.txt)：后端全量 pytest 真实结果与跳过原因。
- [`commands/meta.txt`](commands/meta.txt)：版本、提交、范围与隔离说明。

## 3. 范围、跳过与限制

- 本次只改测试夹具、课程单元测试/清单/校验/报告脚本、OpenSpec 规格与归档、证据文档；未改产品运行代码与 API/数据库/模型行为，未重跑全量性能、浏览器验收与集成交付套件（沿用既有 `phase3-integration-candidate` 证据）。
- 原验收证据 `docs/evidence/acceptance-test-20261217-integrated/`（64 项 MANIFEST）、`docs/evidence/acceptance-test-20261217/` 及全部既有签署保持原样；未连接正式库、其他服务或他人资料。
- 人工复核边界：#151 用例来源待确认，未计入手写；本轮 16 项增量均为 `pending`，未由 AI 代签；既有 48 个核心函数复核状态不变。
- 环境：Windows 11 10.0.26300、Python 3.14.2、PyTorch 2.14.1+cpu、SQLite 3.50.4、pytest 9.1.1、coverage 7.17.3、Node v24.13.0、npm 11.6.2、OpenSpec CLI 1.14.1。
- 限制：`openspec validate --specs --strict` 全量通过；`openspec validate --archived` 仍对 8 个既有历史归档报告未完成任务（非本次变更，未改动其归档内容）。全量性能与浏览器套件以既有整合证据为准，不在本次产品未变化时重复执行。

## 追加验证（2026-12-17，提交 `da805630`）

合入主分支的预测错误处理和本轮修复后，在 `backend` 下运行 `python -m pytest tests/test_project_datasets.py tests/test_curation_concurrency.py tests/test_integration_delivery_report.py tests/test_integration_delivery.py tests/test_user_predictions.py -q`，使用独立临时目录，43 项通过，6 个警告涉及依赖弃用和工作簿清理。名额竞争时的 429 响应、零新增登记和释放后重试记录见[派生接口输出](../fix-concurrent-dataset-curation/README.md)。

使用 `PYTHONIOENCODING=utf-8` 重新执行文档链接与 OpenAPI 检查，[两条命令的文本输出](commands/docs-utf8.json)均可读，退出码均为 0。原始验收包按原始字节校验 64/64，整合包按文本 LF、二进制原字节校验 64/64。两包中的历史命令输出原样保留。

`python backend/scripts/integration_delivery.py verify-package` 返回 `{"passed": true, "problems": []}`。报告取自 `984f5449` 的历史执行数据，重新排版后列出全部 54 项人工复核缺口。高风险操作 162/162 为机器通过，人工复核未完成，最终状态仍为未通过。本轮未重跑 1194 个集成场景，未更改任何签署。
