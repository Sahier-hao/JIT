# AI 提示词归档索引（Sprint 3 性能测试）

| 文件 | 工具 | 日期 | 关联文件 | 内容摘要 | 人工审核 |
|---|---|---|---|---|---|
| `system_perf_task_01.md` | Claude Code | 2026-12-08 | `system_test/performance/` | 性能测试总任务：环境、三类服务端、前端、NFR-01、交付与人工边界 | 待复核 |
| `system_perf_locust_01.md` | Claude Code | 2026-12-08 | `scripts/locustfile.py`、`run_load.py`、`stress.py`、`burst.py` | Locust 负载/压力/并发脚本与断言 | 待复核 |
| `system_perf_frontend_01.md` | Claude Code | 2026-12-08 | `scripts/frontend_perf.mjs`、`frontend_interactions.mjs` | Lighthouse 两预设、资源/接口分析、真实交互耗时 | 待复核 |
| `system_perf_nfr01_01.md` | Claude Code | 2026-12-08 | `scripts/nfr01_models.py`、`nfr01_history.py`、`explanation_profile.py` | 每模型 200 次、1,853 条列表、解释拆分与 LAN 预跑 | 待复核 |
| `system_perf_analysis_01.md` | Claude Code | 2026-12-08 | `scripts/build_reports.py`、`export_evidence.py`、`reports/analysis.md` | 汇总 Excel/HTML/PDF、曲线、缺陷初稿与脱敏证据 | 待复核 |

## 说明

- 本轮性能脚本与用例均由 AI 生成，按考核规则在 `performance/test_cases.md` 标注 `[AI生成]`。
- 核心断言（模型身份、1,853 条数量、跨账号隔离）与缺陷复现需组员逐条复核；Bug 截图由人工采集。
- 系统测试计划与总结由组员撰写；本目录只提供提示词与实测材料。
