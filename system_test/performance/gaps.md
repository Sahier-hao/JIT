# 剩余缺口与最短复现

> 本文件由 AI 生成初稿，供组员核对；未完成项不写成已完成。

| 项 | 状态 | 原因 | 最短复现/补测命令 |
|---|---|---|---|
| OpenAPI 文档与真实路由漂移 | 已记录 | `docs/api/openapi.yaml` 未列 `POST /api/v1/user/dataset-imports`，但代码与前端在用；`openapi.generated.yaml` 已包含 | 重新导出 OpenAPI 并核对用户导入/批次详情；本轮性能脚本按实际路由执行，不受影响 |
| `kamei14-git-v2` 8 个模型各 200 次 | 已完成（2026-12-23 在候选 `6aa850b6` 重跑 17/17 通过；历史补测 2026-12-17 核验） | Sprint 3 基线 20 次/模型受 `PERF-DEF-02` 阻塞；PR #141 修复基线缓存与索引后完成 200 次/模型，2026-12-17 核验 P95 103.57–422.88 ms、8/8 通过、失败 0。2026-12-23 重跑 17 个 ready 模型各 200 次共 3,400 请求，失败 0、17/17 通过，P95 64.22–195.22 ms（v2 八模型 66.43–195.22 ms，全部 ≤2 秒）。原未跟踪 `models-v2-full-after.json` 与已提交 `docs/evidence/fix-nfr01-single-prediction-latency/nfr01-models-before-after.json` 逐模型一致 | 当前结果见 `results/nfr01/models.json`、`models.csv`（2026-12-23）；历史核验见 `docs/evidence/optimize-mobile-lcp-performance/performance-followup/`；复现命令保留：`python nfr01_models.py --samples 200 --models kamei14-git-v2 --label models-v2-full-after` |
| 移动端三页 LCP 超标（Sprint 3 基线） | 已完成重跑并绑定正式报告（2026-12-23）；结果页移动单次略高于 2.5 s 需关注 | 2026-12-23 在候选 `6aa850b6` 干净临时环境重跑（Lighthouse 13.7.0，单次）：移动 LCP 登录 1,609.38 ms、数据 2,258.63 ms（均低于 2,500 ms）、结果 2,518.06 ms（单次略高于 2,500 ms 约 18 ms，建议多次复测确认稳定性）；桌面 LCP 262.86 / 629.66 / 617.11 ms；移动 TBT 172.5 / 410.42 / 206 ms、CLS 全 0；`contentCheck` 三页通过（数据页 12 标记、结果页 50 行分页 `1–50 / 1,853`）。历史对比：2026-12-08 基线移动 2,671 / 4,812 / 4,119 ms；2026-12-17 旧构建复核三次中位 933.89 / 2,254.12 / 2,392.30 ms（均 <2,500 ms） | 当前结果见 `results/frontend/`、`reports/前端性能测试报告.pdf`；历史复核证据见 `docs/evidence/optimize-mobile-lcp-performance-recheck/`；复测命令 `frontend_perf.mjs` 或 `frontend_repeat.mjs --runs 3` |
| 4 个真实 LAN 客户端加载 1,853 条历史列表（桌面+移动两视口） | 不纳入本轮范围（负责人确认，2026-12-23） | 未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险 | 保留本机回环重跑事实：单客户端 230.58 ms、4 回环客户端墙钟 1,720.05 ms、单客户端最大 540.96 ms，均完整取回 1,853 条；不再列为待办项 |
| Chrome DevTools Performance 面板截图 | 已完成（2026-12-22，`[AI生成]`） | —（已由本机真实 Google Chrome 159.0.8154.113 的 DevTools Performance 面板载入 6 份真实 trace 后截取；非自绘、非伪装；trace 与面板截图基于 2026-12-22 旧构建，不替换 2026-12-23 重跑的 Lighthouse 数字） | 输出 6 张 `results/frontend/devtools-performance-{login,data,results}-{desktop,mobile}.png`（2400×1500；文件名、字节数与 SHA-256 见 `evidence-README.md`）；采集记录与复现步骤见 `traces/README.md` 第 6.1 节 |
| 系统测试计划/总结 | 已完成（`system_test/test_plan.md` 与 `summary_report.md`，2026-12-18 定稿、2026-12-22 修订、2026-12-23 同步性能重跑） | 由组员撰写；AI 不代写结论 | 使用 `README.md`、`test_cases.md`、`results/` 与 `defects.md` 作为素材 |
| Bug 截图与核心断言复核 | 已完成（2026-12-22 荀浩复核核心断言；8 张真实截图见 `system_test/bug_screenshots/`） | 考核要求截图人工采集、核心断言人工复核，已满足 | 按 `defects.md` 复现；重点核对模型身份、1,853 条数量、跨账号 404 |
| 前端白屏/卡顿截图 | 部分完成 | 已有加载前后截图与 Lighthouse 胶片；未捕获真实白屏帧 | 在慢网/4×CPU 下重跑 `frontend_perf.mjs`，用 DevTools 录屏 |
| 压力测试数据库等待/队列证据 | 部分完成 | 已采集 CPU/内存与请求曲线；SQLite `busy_timeout`/写锁等待未单独埋点 | 在服务端开启 SQLite trace 或 `PRAGMA busy_timeout` 统计，复跑 `stress.py` |
| 每种模型 200 次的失败样本 | 已完成（见 `results/nfr01/models.json`） | — | 2026-12-23 重跑 3,400 请求失败 0；失败样本保存在 `max`/`failureSamples` 字段；若为空则本轮无失败 |

## 一键复测顺序

```bash
# 1. 新临时环境
backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py --root <tmp>/jit-perf-env --reset
# 2. 启动隔离后端（独立端口）
cd backend && JIT_CATALOG_DATABASE=<tmp>/jit-perf-env/catalog.sqlite3 JIT_ARTIFACT_ROOT=<tmp>/jit-perf-env/artifacts JIT_DATASET_ROOT=<tmp>/jit-perf-env/datasets JIT_FRONTEND_PORT=4174 JIT_EXTRA_FRONTEND_PORTS=4174 .venv/Scripts/python.exe -m jit_baseline.cli serve --port 18080
# 3. 预置账户/数据/批次
backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py --root <tmp>/jit-perf-env --base-url http://127.0.0.1:18080 --users 6
# 4. 按 README 第 3 节逐项运行
```
