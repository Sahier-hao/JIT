# AI 提示词归档与人工审核记录

> 本目录按课程 AI-R2 保存生成验收用例、脚本、检查清单使用的提示词原文、输出摘要和审核状态。
> 所有内容当前为 `[AI生成]`；人工审核状态统一为“待组员逐条审核”。核心断言按 AI-R4 需组员逐条复核后才可签署。
> 2026-12-10 的 `*_01.md` 为第一阶段（旧候选 `7fd049bc`）提示词历史归档，保留以便追溯；本次第二阶段新增 `*_02.md`，实测基线为 `main 4153caf6`。

## 文件索引

| 文件 | 用途 | 关联交付物 | 人工审核状态 |
|---|---|---|---|
| `acceptance_task_01.md` | 第一阶段课程验收任务原始提示词（历史） | 第一阶段全部 | 待组员审核 |
| `acceptance_cases_01.md` | 第一阶段用例与追踪矩阵生成说明（历史） | `acceptance_cases.md`、`requirements_traceability.md` | 待组员审核 |
| `acceptance_e2e_01.md` | 第一阶段 Playwright 验收脚本生成说明（历史） | `frontend/e2e/acceptance/` | 待组员审核 |
| `acceptance_metrics_01.md` | 指标复算脚本生成说明 | `scripts/recompute_metrics.py` | 待组员审核（核心断言） |
| `acceptance_docs_01.md` | 第一阶段文档/部署/契约检查生成说明（历史） | `scripts/verify_docs_commands.py`、`inventory_deliverables.py` | 待组员审核 |
| `acceptance_evidence_01.md` | 第一阶段证据脱敏打包说明（历史） | `docs/evidence/acceptance-test-20261210/` | 待组员审核 |
| `acceptance_task_02.md` | 第二阶段验收工具更新与文档回归原始任务 | 第二阶段全部 | 待组员审核 |
| `acceptance_tooling_02.md` | 第二阶段盘点与六类状态分类更新 | `deliverable_checks.py`、`inventory_deliverables.py`、`test_tooling.py` | 待组员审核 |
| `acceptance_e2e_02.md` | 第二阶段隔离环境与浏览器用例适配 | `acceptance_server.py`、`run_acceptance.mjs`、`data.spec.ts` | 待组员审核 |
| `acceptance_docs_02.md` | 第二阶段文档门禁与多版本只读对照 | `verify_docs_commands.py`、`compare_doc_gates.py` | 待组员审核（核心判定） |
| `acceptance_evidence_02.md` | 第二阶段脱敏证据打包 | `package_evidence.py`、`docs/evidence/acceptance-test-20261217/` | 待组员审核 |

## 来源统计（验收测试）

| 来源 | 用例数 | 脚本/文档 | 说明 |
|---|---:|---|---|
| `[AI生成]` | 24 | 9 个脚本、5 份台账/说明（第二阶段更新；另有第一阶段提示词历史） | 本批全部由 Claude Code 生成；未做人工改写 |
| `[AI生成-人工修改]` | 0 | 0 | 尚未发生人工修改 |
| `[手写]` | 0 | 0 | 验收方案与总结必须由组员手写，不在本目录 |

## 人工审核记录（待填）

| 日期 | 审核人 | 范围 | 结论 | 修改点 |
|---|---|---|---|---|
| — | — | — | 待组员审核 | — |
