# 剩余缺口与最短复现

> 本文件由 AI 生成初稿，供组员核对；未完成项不写成已完成。

| 项 | 状态 | 原因 | 最短复现/补测命令 |
|---|---|---|---|
| OpenAPI 文档与真实路由漂移 | 已记录 | `docs/api/openapi.yaml` 未列 `POST /api/v1/user/dataset-imports`，但代码与前端在用；`openapi.generated.yaml` 已包含 | 重新导出 OpenAPI 并核对用户导入/批次详情；本轮性能脚本按实际路由执行，不受影响 |
| `kamei14-git-v2` 8 个模型各 200 次 | 已完成（后续补测，2026-12-17 核验） | Sprint 3 基线 20 次/模型受 `PERF-DEF-02` 阻塞；PR #141 修复基线缓存与索引后完成 200 次/模型，P95 103.57–422.88 ms，8/8 通过、失败 0。原未跟踪 `models-v2-full-after.json` 与已提交 `docs/evidence/fix-nfr01-single-prediction-latency/nfr01-models-before-after.json` 逐模型一致 | 已核验原始文件与对比见 `docs/evidence/optimize-mobile-lcp-performance/performance-followup/`；复现命令保留：`python nfr01_models.py --samples 200 --models kamei14-git-v2 --label models-v2-full-after` |
| 移动端三页 LCP 超标（Sprint 3 基线） | 已优化并经复核修订复测（2026-12-17） | 相同隔离环境重测基线移动 LCP 中位数登录 3,258.42 ms、数据 4,742.50 ms、结果 4,623.08 ms；修订版（移除 LCP 观察器控制、预取限定同身份/路由/TTL、结果页首屏请求完整 50 条）三次中位数登录 933.89 ms、数据 2,254.12 ms、结果 2,392.30 ms，原始 CLS 全部为 0，桌面全部低于 2,500 ms；`contentCheck` 校验完整明细与 50 行分页全部通过。真实浏览器完整内容可交互中位：登录 218.1/207.7 ms、数据 1,228.0/1,269.5 ms、结果 876.2/893.2 ms（数据/结果较基线增加 0.17–0.5 秒） | 实现在 `frontend/`；同口径复测命令、原始指标、真实浏览器结果与截图见 `docs/evidence/optimize-mobile-lcp-performance-recheck/`；`frontend_repeat.mjs --runs 3` 与 `frontend_full_content.mjs --runs 3` |
| 4 个真实 LAN 客户端加载 1,853 条历史列表（桌面+移动两视口） | 待补测（缺口未关闭） | 本轮只有本机回环环境，无法代表 LAN 网络 | 本机回环预跑：单客户端 248 ms、4 客户端墙钟 1,875 ms、单客户端最大 836 ms，均完整取回 1,853 条；真实 LAN 在 4 台同网段机器上运行 `nfr01_history.py --clients 4`，浏览器用 `frontend_trace.mjs` / 手工打开结果页，记录交换机端口速率与 RTT |
| Chrome DevTools Performance 面板截图 | 待人工采集（缺口未关闭） | 自动化只能录制 CDP trace 与页面截图，无法稳定截取 DevTools 面板本身 | 打开 Chrome DevTools → Performance → 载入 `results/frontend/trace-*.json` 或重新录制 5 秒 → 截图；页面与 trace 已保留 |
| 系统测试计划/总结 | 待组员撰写（AI 不代写） | 考核要求人工撰写，AI 不代写结论 | 使用 `README.md`、`test_cases.md`、`results/` 与 `defects.md` 作为素材 |
| Bug 截图与核心断言复核 | 待人工 | 考核要求截图人工采集、核心断言人工复核 | 按 `defects.md` 复现；重点核对模型身份、1,853 条数量、跨账号 404 |
| 前端白屏/卡顿截图 | 部分完成 | 已有加载前后截图与 Lighthouse 胶片；未捕获真实白屏帧 | 在慢网/4×CPU 下重跑 `frontend_perf.mjs`，用 DevTools 录屏 |
| 压力测试数据库等待/队列证据 | 部分完成 | 已采集 CPU/内存与请求曲线；SQLite `busy_timeout`/写锁等待未单独埋点 | 在服务端开启 SQLite trace 或 `PRAGMA busy_timeout` 统计，复跑 `stress.py` |
| 每种模型 200 次的失败样本 | 已完成（见 models.json） | — | 失败样本保存在 `max`/`failureSamples` 字段；若为空则本轮无失败 |

## 一键复测顺序

```bash
# 1. 新临时环境
backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py --root D:/tmp/jit-perf-env --reset
# 2. 启动隔离后端（独立端口）
cd backend && JIT_CATALOG_DATABASE=D:/tmp/jit-perf-env/catalog.sqlite3 JIT_ARTIFACT_ROOT=D:/tmp/jit-perf-env/artifacts JIT_DATASET_ROOT=D:/tmp/jit-perf-env/datasets JIT_FRONTEND_PORT=4174 JIT_EXTRA_FRONTEND_PORTS=4174 .venv/Scripts/python.exe -m jit_baseline.cli serve --port 18080
# 3. 预置账户/数据/批次
backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py --root D:/tmp/jit-perf-env --base-url http://127.0.0.1:18080 --users 6
# 4. 按 README 第 3 节逐项运行
```
