# 提示词：性能结果汇总、缺陷初稿与证据导出

## 基本信息
- 使用工具：Claude Code
- 使用日期：2026-12-08
- 关联测试文件：`scripts/build_reports.py`、`scripts/export_evidence.py`、`reports/analysis.md`、`defects.md`

## 提示词原文

> 把原始 Locust/资源采样/NFR/前端数据汇总成课程要求的材料：Excel 指标表、HTML/PDF 报告、吞吐/延迟/错误率曲线、CPU/内存时间序列、资源瀑布和交互耗时。按场景和接口列出样本数、平均、P95、P99、吞吐、错误率、CPU、内存。压力测试写清拐点判据、最后稳定档、失效表现、撤压恢复和瓶颈证据。前端对 LCP>2.5s 的页面拿具体资源、接口或主线程任务解释并给优化建议。缺陷按 ID、标题、级别、复现步骤、预期/实际结果、证据、状态记录，AI 初稿标注 `[AI生成]`，截图与核心断言留给人工。证据导出要脱敏：替换本机绝对路径，不复制会话 cookie、口令、数据库行或模型权重。

## 大模型输出摘要
- `build_reports.py` 生成 `server-performance-metrics.xlsx`、`frontend-performance-metrics.xlsx`、两张 HTML 报告、压力曲线、负载资源曲线、模型 P95 图和每页资源瀑布。
- `analysis.md` 记录负载、压力、并发、NFR-01、前端结论与优化建议。
- `defects.md` 记录 `PERF-DEF-01`（并发吞吐反降）与 `PERF-DEF-02`（v2 基线查询 5.6 秒）。
- `export_evidence.py` 仅复制脱敏证据到 `docs/evidence/sprint3-performance-20261208/`。

## 人工审核与修改记录
- 审核结果：已审核采纳（审核人：荀浩，2026-12-22）
- 修改内容：缺陷严重级别、根因与优化建议已复核；6 张真实 Chrome DevTools Performance 面板截图见 `../performance/results/frontend/devtools-performance-*.png`；8 张真实 Bug 证据截图见 `../bug_screenshots/`（含 `PERF-DEF-01-before-after.png`、`PERF-DEF-02-before-after.png`）。
- 弃用原因：无
