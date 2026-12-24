# AI 提示词归档索引（系统测试）

| 文件 | 工具 | 日期 | 关联文件 | 内容摘要 | 人工审核 |
|---|---|---|---|---|---|
| `system_perf_task_01.md` | Claude Code | 2026-12-08 | `performance/` | 性能测试总任务：环境、三类服务端、前端、NFR-01、交付与人工边界 | 已审核采纳（荀浩，2026-12-22） |
| `system_perf_locust_01.md` | Claude Code | 2026-12-08 | `performance/scripts/locustfile.py`、`run_load.py`、`stress.py`、`burst.py` | Locust 负载/压力/并发脚本与断言 | 已审核采纳（荀浩，2026-12-22） |
| `system_perf_frontend_01.md` | Claude Code | 2026-12-08 | `performance/scripts/frontend_perf.mjs`、`frontend_interactions.mjs` | Lighthouse 两预设、资源/接口分析、真实交互耗时 | 已审核采纳（荀浩，2026-12-22） |
| `system_perf_nfr01_01.md` | Claude Code | 2026-12-08 | `performance/scripts/nfr01_models.py`、`nfr01_history.py`、`explanation_profile.py` | 每模型 200 次、1,853 条列表、解释拆分与 LAN 预跑 | 已审核采纳（荀浩，2026-12-22） |
| `system_perf_analysis_01.md` | Claude Code | 2026-12-08 | `performance/scripts/build_reports.py`、`export_evidence.py`、`performance/reports/analysis.md` | 汇总 Excel/HTML/PDF、曲线、缺陷初稿与脱敏证据 | 已审核采纳（荀浩，2026-12-22） |
| `functional_supplement_01.md` | Claude Code（T3 Code 子代理会话） | 2026-12-16 至 2026-12-17 | `functional_supplement/`（`scripts/`、`coverage_matrix.md`） | 第二阶段功能测试补充用例 FS-01～FS-13 与隔离自动化 | 已完成（审核人荀浩，2026-12-18 逐条复核，全部采纳） |
| `system_perf_trace_01.md` | Claude Code / DeepSeek V4.1 Flash | 2026-12-22 | `performance/traces/`（`trace-*.json`、`capture_trace_throttled.mjs`、`README.md`）、`performance/scripts/frontend_trace.mjs`、`performance/results/frontend/devtools-performance-*.png` | 三页 × 桌面/移动共 6 份 CDP trace 采集与 DevTools Performance 面板截图准备（6 张面板截图已补采） | 修改后采纳（荀浩，2026-12-22） |
| `system_security_triage_01.md` | Claude Code（T3 Code 子代理会话）/ DeepSeek V4.1 Flash | 2026-12-22（2026-12-23 补录） | `security/安全问题分级与处置.md`、`.xlsx`、`security/sonarqube-issues-full.json/.md`、`security/sonarqube-rescan-20261223-metadata.json`、`security/sonarqube-report.pdf`、`security/zap-report.html`、`security/remediation-ledger.json`、`security/screenshots/` | SonarQube 48 条与 ZAP 5 条告警的逐条分级、课程四级映射与处置建议（已人工审核；2026-12-23 同参数重扫补录 48 条全量明细并逐条分级，截图共 9 张，台账 53 条；2026-12-23 已按 accepted-exception 收口，见 `security_remediation_01.md`） | 修改后采纳（荀浩，2026-12-22） |
| `security_remediation_01.md` | Claude Code（T3 Code 子代理会话）/ DeepSeek V4.1 Flash | 2026-12-23 | `security/remediation-ledger.json`、`security/安全问题分级与处置.md`、`.xlsx`、`security/README.md`、`system_test/summary_report.md`、`test_plan.md`、`acceptance_test/acceptance_report.md`、`defect_residual.md`、`acceptance_plan.md`、`requirements_traceability.md`、`README.md`、`test_cases.xlsx`、`全部测试用例总览.xlsx` | 安全发现整改/例外处置收口：负责人荀浩确认按原则 A（不修改产品代码）将 53 条安全发现统一收口为 accepted-exception 并逐条填写例外理由，同步文档与工作簿并新增本提示词归档 | 已审核采纳（荀浩，2026-12-23） |
| `system_bug_list_01.md` | Claude Code / DeepSeek V4.1 Flash | 2026-12-22 | `bug_list.xlsx`、`bug_screenshots/` | 公共缺陷清单字段补全（课程严重级别、复现步骤、预期/实际结果、截图/证据、回归验证、字段来源）与性能缺陷 PERF-DEF-01/02 追加（8 张真实证据截图已补采并填入 L2–L9） | 修改后采纳（荀浩，2026-12-22） |
| `functional_suite_01.md` | Claude Code / DeepSeek V4.1 Flash（事后重构补写） | 2026-12-23 补写（原测试执行 2026-12-16） | `system_test/functional/`（`功能测试用例.xlsx`、`功能测试报告.md`、`defects.md`、`results/`、`scripts/`、`evidence/screenshots/`） | FT-01～FT-45 系统功能测试用例与自动化生成提示词（**事后重构补写，非原始原文**；原始会话提示词未保存） | 修改后采纳（荀浩，2026-12-23 要求补写并同意纳入） |

## 说明

- 本轮性能脚本与用例中，18 条用例为 `[AI生成]`、5 条为 `[手写]`，按考核规则在 `performance/test_cases.md` 逐条标注（明细见该文件）。
- 核心断言（模型身份、1,853 条数量、跨账号隔离）与缺陷复现已由荀浩于 2026-12-22 复核；8 张真实 Bug 证据截图已保存在 `system_test/bug_screenshots/`。
- 系统测试计划与总结由组员撰写；本目录只提供提示词与实测材料。
- `functional_supplement_01.md` 与 `functional_supplement/prompts/functional_supplement_01.md` 内容一致。
- FT-01～FT-45 原始会话提示词未保存（AI-R2 缺口如实保留）；已补写明确标注为事后重构的说明文件 `functional_suite_01.md`（2026-12-23），不冒充原始原文。
