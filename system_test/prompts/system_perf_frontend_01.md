# 提示词：前端 Lighthouse 与真实交互测量

## 基本信息
- 使用工具：Claude Code
- 使用日期：2026-12-08
- 关联测试文件：`scripts/frontend_perf.mjs`、`scripts/frontend_interactions.mjs`

## 提示词原文

> 用生产构建连接真实隔离后端，测登录页、登录后的数据上传页、已有真实批次的预测结果页。每个场景测桌面和移动模拟，记录浏览器、视口、CPU/网络限速、缓存和登录条件。每个页面至少一份 Lighthouse 报告和 Performance 面板材料，并确认受保护页面真的测到了目标内容，不是登录壳或空状态。汇总 FCP、LCP、TBT、CLS、TTFB、页面 Load，附 HTML/JSON、资源瀑布图和 Excel；记录 JS/CSS/图片体积、请求数、首屏顺序，标出串行、重复、超过 1 秒的接口；LCP>2.5s、CLS>0.1 要拿具体资源或主线程任务解释。另测上传确认到导入完成、开始预测到结果可见，业务可用时间与 Load 分开。

## 大模型输出摘要
- `frontend_perf.mjs`：Chrome + Playwright 登录态，Lighthouse 移动（4G/4×CPU）和桌面（1440×900/10Mbps）各一次；保存 HTML/JSON、网络请求、API 瀑布、指标摘要和页面截图。
- `frontend_interactions.mjs`：真实 UI 上传 3 次、批量预测 3 次，记录业务可见耗时和 API 响应。
- 受保护页使用真实登录会话与固定批次，不以公开页代替。

## 人工审核与修改记录
- 审核结果：已审核采纳（审核人：荀浩，2026-12-22）
- 修改内容：6 张真实 Chrome DevTools Performance 面板截图已采集，见 `../performance/results/frontend/devtools-performance-*.png`；核心断言与缺陷复现已由荀浩复核；8 张真实 Bug 证据截图见 `../bug_screenshots/`。
- 弃用原因：无
