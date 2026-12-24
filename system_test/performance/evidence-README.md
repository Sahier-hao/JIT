# Sprint 3 性能测试证据（2026-12-23 重跑）

测量日期：2026-12-23｜代码基线：`main` / `6aa850b6`（`6aa850b6eeee1f24862695051ab30fcd0b557ac4`，合并 PR #166 `phase3-integration-candidate`）。
环境：Windows 11、16 逻辑核、约 15.75 GiB；隔离 SQLite、17 个 ready 模型副本、独立端口 18080；候选源码重新构建的生产前端预览 4174；Python 3.14.2、Node 24.13.0、Locust 2.48.0、Google Chrome 159.0.8154.113 + Lighthouse 13.7.0。
固定数据：OpenStack test 分区 1,853 条，SHA-256 `168daf1faf21f7c154c5fb110e79bce978c395aae18831bf56af0f87f9c6acc4`。

## 关键结果

| 项 | 结果 |
|---|---|
| 负载 10 并发 10 分钟 | 5,356 请求、8.94 req/s、总 P95 265.2 ms / P99 341.9 ms、单条 P95 282.46 ms、错误率 0；进程 CPU 平均 52.71%、RSS 峰值 429.0 MiB；主机内存平均 76.02% |
| 压力 5→50 | 8 档全部完成、未触发停止判据（`stoppedAtUsers: null`）；吞吐 4.51→20.52 req/s；50 并发单条 P95 2,023.84 ms（<5 秒阈值）、无 5xx；撤压 5 并发 P95 178.54 ms、错误率 0 |
| 瞬时并发 | 8 个同文件导入复用 1 个任务（7 次复用）；同账号 20 批次唯一；4 账号 20 批次无跨账号读取（本人 200、他人 404） |
| 异步导入 | 8 个任务全部完成、每任务 1,853 行；受理 P95 273.17 ms；到终态 P95 3,360.92 ms；错误 0 |
| NFR-01 单模型 | 17 个 ready 模型（9 个 `openstack-six-v1` + 8 个 `kamei14-git-v2`）×200 次共 3,400 请求，失败 0、17/17 通过，P95 64.22–195.22 ms（全部 ≤2 秒）；冷启动 37.14–8,114.62 ms 单列（MLP v2 首次 8,114.62 ms，预热后 P95 71.30 ms） |
| NFR-01 列表 | 单客户端 230.58 ms；4 回环客户端墙钟 1,720.05 ms、最大 540.96 ms（均完整取回 1,853 条）；真实 LAN 四客户端与两视口不纳入本轮范围（负责人确认，2026-12-23），保留本机回环预跑事实，未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险 |
| 前端移动 LCP | 登录 1,609.38 ms、数据 2,258.63 ms、结果 2,518.06 ms（结果页单次略高于 2.5 秒约 18 ms）；桌面 262.86 / 629.66 / 617.11 ms；CLS 均为 0；`contentCheck` 三页通过（数据页 12 标记、结果页 50 行分页） |
| 前端交互 | 上传确认→导入完成可见中位 2,052 ms（确认中位 50 ms）；开始预测中位 668 ms→结果可见中位 784 ms |

## 目录

- `performance/README.md`：环境、命令、指标算法与结果摘要（2026-12-23 重跑）。
- `performance/test_cases.md`：用例与 `[AI生成]` / `[手写]` 标注、人工复核状态。
- `performance/gaps.md`：剩余缺口与最短复测命令。
- `performance/defects.md`：`PERF-DEF-01`（并发吞吐反降）、`PERF-DEF-02`（v2 基线查询）。
- `performance/results/`：2026-12-23 重跑的 Locust CSV/HTML、逐请求 JSONL、CPU/内存 CSV、压力阶梯、并发、导入、NFR、Lighthouse HTML/JSON、页面截图、交互耗时；`results/frontend/` 同时保留 2026-12-22 的 6 张 DevTools Performance 面板截图（`devtools-performance-*.png`）。
- `performance/reports/`：服务端/前端 HTML + PDF、Excel 指标表、压力/资源/模型/瀑布图、`analysis.md`。
- 历史证据（仓库维护源，未随包打包）：2026-12-08 基线 `02d4ac8` 脱敏副本 `docs/evidence/sprint3-performance-20261208/`；2026-12-17 移动端首屏优化复核 `docs/evidence/optimize-mobile-lcp-performance-recheck/`；NFR-01/并发修复 `docs/evidence/fix-nfr01-single-prediction-latency/`。旧 2026-12-08 结果仅作历史基线对比，当前正式结果为 2026-12-23 在 `6aa850b6` 上的重跑结果。

## 限制

- 单机隔离环境、单 worker、本机回环或本机模拟网络；不代表多机生产容量或真实 LAN（真实 LAN 四客户端与两视口不纳入本轮范围，负责人确认，2026-12-23）。
- 需关注项：结果页移动端单次 LCP 2,518.06 ms 略高于 2.5 秒（约 18 ms，建议多次复测确认）；服务进程 RSS 峰值 429.0 MiB、主机内存平均 76.02%；异步导入终态 P95 3,360.92 ms 较历史基线 1,840 ms 升高（8/8 完成、无错误）。
- 系统测试计划与总结、Bug 截图、核心断言人工复核由组员完成；本目录不替代这些人工交付。
- DevTools Performance 面板截图已完成（2026-12-22，`[AI生成]`，基于 2026-12-22 旧构建采集的 trace）：在本机真实 Google Chrome 159.0.8154.113 的 DevTools Performance 面板依次载入 `performance/traces/` 下 6 份真实 CDP trace 后截取（非自绘；每张均可见顶部时间轴与 FCP/LCP 标记、Main 线程火焰图及底部 Summary），保存为 `performance/results/frontend/devtools-performance-<page>-<preset>.png`（2400×1500，共 6 张，SHA-256 见下表）；这些截图与 trace 不替换 2026-12-23 正式报告的 Lighthouse 数字，页面截图仅保留在本地运行结果，不进入脱敏证据。

| 文件（`performance/results/frontend/`） | 尺寸 | 字节数 | SHA-256 |
|---|---|---|---:|---|
| `devtools-performance-login-desktop.png` | 2400×1500 | 145,594 | `231f16ccfbf3c583b005dcd3371967db5369bc592d50b7691701e198ca44ec1c` |
| `devtools-performance-login-mobile.png` | 2400×1500 | 161,337 | `6e81cbb1a31580205bfe9374ff1d710970fff24f73ab6695738d9c4b7df46393` |
| `devtools-performance-data-desktop.png` | 2400×1500 | 180,188 | `afee4ce1d07f7f84c6188e78f56c1b7cf12af88eb85e575f93cf51fa9980eb21` |
| `devtools-performance-data-mobile.png` | 2400×1500 | 215,163 | `818ee66b8810ab487a287c719a478bd4514e88d1831ce238be07213383eb9463` |
| `devtools-performance-results-desktop.png` | 2400×1500 | 180,369 | `df1c91d13dbace53e43ab25a7844aca1b4b8ca75e7b0a10ada36af328a3f6585` |
| `devtools-performance-results-mobile.png` | 2400×1500 | 232,077 | `4cb4412014312fa9ed59d10f3f2fdcd38aa7c5edf6af785710dae6433c6e28c2` |
