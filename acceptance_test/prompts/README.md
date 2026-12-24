# AI 提示词归档与人工审核记录

> 本目录按课程 AI-R2 保存生成验收用例、脚本、检查清单使用的提示词原文、输出摘要和审核状态。
> 本目录 12 份提示词均为 `[AI生成]`；验收用例 24 条中 `[AI生成]` 19 条、`[手写]` 5 条（AC-D-01、AC-D-04、AC-DOC-03、AC-U-01、AC-U-02），验收方案与总结由组员手写。全部 12 份提示词及核心断言已由荀浩于 2026-12-22 完成人工审核（第 1–11 项 `已审核采纳`，第 12 项 `修改后采纳`）。核心断言按 AI-R4 已由组员逐条复核后签署。
> 2026-12-10 的 `*_01.md` 为第一阶段（旧候选 `7fd049bc`）提示词历史归档，保留以便追溯；本次第二阶段新增 `*_02.md`，实测基线为 `main 4153caf6`。

## 文件索引

| 文件 | 用途 | 关联交付物 | 人工审核状态 |
|---|---|---|---|
| `acceptance_task_01.md` | 第一阶段课程验收任务原始提示词（历史） | 第一阶段全部 | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_cases_01.md` | 第一阶段用例与追踪矩阵生成说明（历史） | `acceptance_cases.md`、`requirements_traceability.md` | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_e2e_01.md` | 第一阶段 Playwright 验收脚本生成说明（历史） | `frontend/e2e/acceptance/` | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_metrics_01.md` | 指标复算脚本生成说明 | `scripts/recompute_metrics.py` | 已审核采纳（核心断言；荀浩，2026-12-22） |
| `acceptance_docs_01.md` | 第一阶段文档/部署/契约检查生成说明（历史） | `scripts/verify_docs_commands.py`、`inventory_deliverables.py` | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_evidence_01.md` | 第一阶段证据脱敏打包说明（历史） | `docs/evidence/acceptance-test-20261210/` | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_task_02.md` | 第二阶段验收工具更新与文档回归原始任务 | 第二阶段全部 | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_tooling_02.md` | 第二阶段盘点与六类状态分类更新 | `deliverable_checks.py`、`inventory_deliverables.py`、`test_tooling.py` | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_e2e_02.md` | 第二阶段隔离环境与浏览器用例适配 | `acceptance_server.py`、`run_acceptance.mjs`、`data.spec.ts` | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_docs_02.md` | 第二阶段文档门禁与多版本只读对照 | `verify_docs_commands.py`、`compare_doc_gates.py` | 已审核采纳（核心文档门禁判定；荀浩，2026-12-22） |
| `acceptance_evidence_02.md` | 第二阶段脱敏证据打包 | `package_evidence.py`、`docs/evidence/acceptance-test-20261217/` | 已审核采纳（荀浩，2026-12-22） |
| `acceptance_consistency_01.md` | 交付包数字口径、验收状态与引用一致性核对（2026-12-22） | `交付包/README.md`、`acceptance_cases.md`/`.xlsx`、`defect_residual.md`、`requirements_traceability.md` | 修改后采纳（荀浩，2026-12-22） |

## 来源统计（验收测试）

| 来源 | 用例数 | 脚本/文档 | 说明 |
|---|---:|---|---|
| `[AI生成]` | 19 | 9 个脚本、5 份台账/说明（第二阶段更新；另有第一阶段提示词历史） | 本批 AI 生成用例，未做人工改写 |
| `[AI生成-人工修改]` | 0 | 0 | 尚未发生人工修改 |
| `[手写]` | 5 | — | AC-D-01、AC-D-04、AC-DOC-03、AC-U-01、AC-U-02；验收方案与总结由组员手写 |

## 人工审核记录

| 日期 | 审核人 | 范围 | 结论 | 修改点 |
|---|---|---|---|---|
| 2026-12-22 | 荀浩 | 第一阶段 `acceptance_{task,cases,e2e,metrics,docs,evidence}_01.md`（6 份） | 已审核采纳 | 逐条核对核心断言与指标口径，无实质逻辑修改 |
| 2026-12-22 | 荀浩 | 第二阶段 `acceptance_{task,tooling,e2e,docs,evidence}_02.md`（5 份） | 已审核采纳 | 逐条核对文档门禁判定与工具口径，无实质逻辑修改 |
| 2026-12-22 | 荀浩 | `acceptance_consistency_01.md` | 修改后采纳 | 交付包数字口径、验收状态与引用一致性核对 |
