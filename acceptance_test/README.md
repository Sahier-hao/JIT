# 验收测试交付目录（第二阶段）

> 本目录是课程验收测试的**事实、用例、脚本与证据**，不是最终验收结论。
> 按课程 AI-R5，`acceptance_plan.md` 与 `acceptance_report.md` 必须由组员人工撰写并签署；本目录只提供撰写所需的数据、状态与链接，不代写、不代签。

## 目录

```
acceptance_test/
├── acceptance_cases.md              # 24 条验收用例台账（执行结果、证据、缺陷、来源）
├── requirements_traceability.md     # 需求 → 标准 → 用例 → 证据 → 缺陷矩阵
├── defect_residual.md               # 缺陷遗留、待确认判据、文档门禁与系统测试前置缺口
├── team_handoff.md                  # 组员撰写方案/总结所需事实与待办
├── README.md                        # 本文件
├── prompts/                         # AI 提示词归档与人工审核记录
├── scripts/
│   ├── run_acceptance.mjs           # 一键：生产构建 + 隔离环境 + Playwright + 指标复算 + 文档/盘点/版本对照
│   ├── acceptance_server.py         # 隔离后端：从仓库模型包恢复模型、独立 SQLite、固定数据集
│   ├── recompute_metrics.py         # 冻结测试分区独立复算
│   ├── verify_docs_commands.py      # README/CLI 部署步骤实际执行（DOC-001）
│   ├── deliverable_checks.py        # 只读文件树/提交树检查与分类规则
│   ├── inventory_deliverables.py    # 四类测试交付物盘点（六类状态 + 人工事项，DOC-004）
│   ├── compare_doc_gates.py         # 当前工作区与 #158/#161 的 DOC-001～004 只读对照
│   ├── package_evidence.py          # 脱敏证据打包与核验摘要
│   └── test_tooling.py              # 盘点/分类规则隔离自测
└── execution_records/               # 运行工作区（可重新生成，不直接作为持久证据）
```

Playwright 用例位于 `frontend/e2e/acceptance/`，配置为 `frontend/playwright.acceptance.config.ts`。

## 实测版本与环境

- 产品基线：`main` @ `4153caf6110af330ac66d7b30ce8118bcf90d640`；本次在 `acceptance-stage2-tooling-docs-regression` 工作区执行，改动仅涉及验收工具、用例、文档、OpenSpec 与证据，不包含未合入的 #158/#161 改动。
- 前端：`npm run build` 后用 `vite preview` 提供生产构建，端口 4283；不是 Vite dev。
- 后端：隔离 FastAPI，端口 4284；独立 SQLite、模型产物与数据集副本位于 `backend/.cache/acceptance-runtime/`，不写默认开发库。
- 模型：从仓库跟踪的内置模型包恢复 17 个模型（`jit-nine-models-v1.zip` 9 个六字段模型 + `jit-current-v2-models-v1.zip` 8 个 v2 模型）；冻结指标用例显式绑定 `kamei14-git-v2` 逻辑回归方法，不依赖默认候选或方法顺序。
- 数据：`jit-current-v2-pooled-2022-01-01_2024-12-25`（9,041 条，3,056 正例）；导入夹具 9 行（6 纳入/3 排除）。
- 浏览器：Microsoft Edge（Playwright Chromium 通道）；桌面 1440×900、窄屏 390×844。
- 账号：一次性临时库中的测试账号；不存在真实用户数据。

## 一键复跑

```bash
# 仓库根目录；会重新构建前端并启动隔离服务（默认端口 4283/4284，文档检查 4299）
node acceptance_test/scripts/run_acceptance.mjs

# 跳过构建（dist 已存在时）
node acceptance_test/scripts/run_acceptance.mjs --skip-build

# 工作区没有 backend/.venv 时可指定 Python
JIT_PYTHON=/path/to/python node acceptance_test/scripts/run_acceptance.mjs --skip-build
```

运行结束会更新 `execution_records/`，并执行：

```bash
python acceptance_test/scripts/recompute_metrics.py --artifact-root backend/.cache/acceptance-runtime/artifacts
python acceptance_test/scripts/verify_docs_commands.py --runtime backend/.cache/acceptance-runtime/docs-check --output acceptance_test/execution_records/docs/docs-commands.json
python backend/scripts/check_docs_links.py
python backend/scripts/check_openapi_paths.py
python acceptance_test/scripts/inventory_deliverables.py --output acceptance_test/execution_records/docs/deliverables-inventory.json
python acceptance_test/scripts/compare_doc_gates.py --output acceptance_test/execution_records/docs/doc-gates-by-version.json ...
```

盘点工具自测：

```bash
python acceptance_test/scripts/test_tooling.py
```

## 证据打包

```bash
python acceptance_test/scripts/package_evidence.py
```

输出 `docs/evidence/acceptance-test-20261217/`，含截图、导出文件、用例 JSON、指标复算、文档检查、交付物盘点、多版本对照、机器可读 `verification.json` 与 `MANIFEST.sha256`；已去除本机绝对路径，不复制 trace、日志、临时数据库和模型权重。

## 交付物盘点分类

`inventory_deliverables.py` 对 26 项四类交付物输出六类状态，并单列 9 项人工事项：

- `present`：真实内容且绑定当前产品基线；
- `pending-signature`：真实内容已存在，但缺来源列、待人工复核/签署或待人工确认；
- `historical`：真实文件绑定旧提交/旧 OpenAPI 契约（例如覆盖率报告、旧集成报告与旧性能报告）；
- `unmerged-branch`：当前工作区没有，仅存在于未合入分支（记录分支、提交与分支内问题）；
- `directory-only`：空目录、占位文件或只有脚手架/说明；
- `missing`：缺失。

`#161 c8d57841` 的 `system_test/functional` 真实结构（用例 xlsx、报告 md、`results/results.json`、`evidence/screenshots/`）会按实际结构识别；`system_test/functional_supplement` 与安全材料（`system_test/security`、`docs/evidence/security` 的 SonarQube/ZAP 报告与 provenance）按同样规则区分。只有全部交付物 `present` 且全部人工事项完成时 DOC-004 才通过。

## 结果概览（2026-12-17 实测）

- 24 条验收用例全部执行：21 通过、3 不通过、0 未执行。
- 浏览器与复算用例 20/20 通过（功能 10、数据 4、界面 5、指标复算 1）；核心功能 17/17、非核心 3/3。
- 文档门禁：DOC-001 不通过（README 写第 41 版，代码 `VERSION=57`）；DOC-002 通过（199 个代码操作均在人工契约 145 或已知缺口清单 54 中）；DOC-003 不通过（`docs/项目文件索引.md:731` 死链 1 处）；DOC-004 不通过（交付物盘点存在历史、未合入、待签与缺失项，见 `docs/deliverables-inventory.json` 与 `defect_residual.md`）。
- 模型指标：冻结测试分区 1,358 条，阈值 0.50，Accuracy 72.90%、Recall 49.04%、ROC-AUC 76.55%、AP 62.90%；独立复算与产物/API 完全一致；验收门槛待组员确认（MET-01）。
- 只读对照（未合入，不宣称完成）：`#158 abd22927`（`docs-q4-doc-001-003`）DOC-001/002/003 通过（严格契约 199 操作、缺口 0；集成人工复核仍缺 54 项待签）、DOC-004 不通过；`#161 c8d57841`（`fix/prediction-input-error-contract`）DOC-001/003/004 不通过、DOC-002 通过，功能测试证据仅存在于分支且用例表缺“来源”列。
- 最终候选版本、准确率/召回率门槛、是否先修复文档缺口与安全扫描缺失，由组员确认并写入人工验收方案；本目录不代写结论。
