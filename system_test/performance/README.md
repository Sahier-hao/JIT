# Sprint 3 性能测试交付（2026-12-23 重跑）

测量日期：2026-12-23｜代码基线：`main` / `6aa850b6`（`6aa850b6eeee1f24862695051ab30fcd0b557ac4`，合并 PR #166 `phase3-integration-candidate`）。
本轮在隔离副本上真实重跑：`git archive 6aa850b6` 导出到 `<tmp>/perf-rerun/candidate`，只读补入仓库中已被忽略的数据文件 `backend/data/openstack/`；前端通过目录联接复用 `frontend/node_modules` 后用候选源码重新 `npm run build`。测试只读取候选数据，不修改仓库或交付包。本轮只使用本任务启动的隔离服务：临时 SQLite、临时模型副本、临时数据集登记目录、独立端口 `18080`，生产前端预览 `127.0.0.1:4174`。未停止、未写入现有开发服务与 `backend/storage/catalog.sqlite3`。

## 1. 测试对象与真实入口

| 用户路径 | 真实入口 | 本轮用法 |
|---|---|---|
| 登录 | `POST /api/user/login`，页面 `#/login?role=user` | 预置 6 个测试账户；负载用预发会话，避免同 IP 登录限流扭曲 |
| 数据导入 | `POST /api/v1/user/dataset-imports`（202 异步任务）→ `GET /api/v1/user/dataset-imports/{taskId}` | 固定 1,853 行 CSV，记录受理与到终态耗时 |
| 单条预测 | `POST /api/v1/user/prediction-batches/single`，来源 `dataset` 或 `manual` | 负载主操作；NFR-01 用 `manual` 合法特征 |
| 结果页 | `GET /api/v1/user/prediction-batches/{batchId}?limit&offset&sort` | 固定 1,853 条批次分页读取 |
| 历史列表 | `GET /api/v1/user/prediction-batches?limit=30` | 负载读操作 |

固定数据：`data/openstack-test-1853.csv`，由 `backend/artifacts/baseline/split.json` 的 test 分区 1,853 条与 `test-input.json`/`test-labels.json` 生成，SHA-256 `168daf1faf21f7c154c5fb110e79bce978c395aae18831bf56af0f87f9c6acc4`。每个测试账户各自拥有一份同名不同版本的数据和批次，避免跨账户串数据。

## 2. 隔离环境

| 项 | 值 |
|---|---|
| 临时根 | `<tmp>/jit-perf-rerun/env`（不进入仓库） |
| 数据库 | `<tmp>/jit-perf-rerun/env/catalog.sqlite3`（新建，未使用默认库） |
| 模型产物 | `<tmp>/jit-perf-rerun/env/artifacts`（`catalog-init` 从内置包解包，17 个 ready 模型） |
| 数据集登记 | `<tmp>/jit-perf-rerun/env/datasets`（OpenStack 基准 + 每个账户导入版本） |
| 后端 | `python -m jit_baseline.cli serve --port 18080`，单 worker |
| 前端 | 候选源码 `npm run build` + `vite preview` 端口 4174，`/api` 代理 18080 |
| 负载工具 | Locust 2.48.0（独立性能 venv，`<tmp>/jit-perf-rerun/venv`，含 psutil 7.2.2） |
| 浏览器 | Google Chrome 159.0.8154.113；Lighthouse 13.7.0（`chrome-launcher` 1.2.3；`<tmp>/jit-perf-rerun/node`）；Node 24.13.0；移动模拟 4G/4×CPU，桌面 1440×900 |
| 主机 | Windows 11，16 逻辑核，约 15.75 GiB 内存 |

完整创建命令：

```bash
backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py --root <tmp>/jit-perf-rerun/env --reset
cd backend
JIT_CATALOG_DATABASE=<tmp>/jit-perf-rerun/env/catalog.sqlite3 \
JIT_ARTIFACT_ROOT=<tmp>/jit-perf-rerun/env/artifacts \
JIT_DATASET_ROOT=<tmp>/jit-perf-rerun/env/datasets \
JIT_FRONTEND_PORT=4174 JIT_EXTRA_FRONTEND_PORTS=4174 \
backend/.venv/Scripts/python.exe -m jit_baseline.cli serve --port 18080
```

```bash
# 设置本轮一次性测试口令（不要复用真实账户口令）
export PERF_ADMIN_PASSWORD='<test-admin-password>'
export PERF_USER_PASSWORD='<test-user-password>'
backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py \
  --root <tmp>/jit-perf-rerun/env --base-url http://127.0.0.1:18080 --users 6
```

`provision.py` 通过公开 API 建立管理员、开放全部 ready 模型、注册 6 个测试账户、为每个账户导入固定数据并创建 1,853 条批次。口令只从 `PERF_ADMIN_PASSWORD` / `PERF_USER_PASSWORD` 环境变量读取，不写入脚本、上下文或证据。`context.json` 含临时会话 cookie，本次交付副本已脱敏，不进入仓库或长期证据。

前端构建方式：将 `frontend/node_modules` 目录联接到候选副本的 `frontend/node_modules`，在候选 `frontend/` 下执行 `npm run build`（耗时 1 分 50 秒，产物 `dist/index.html` 引用候选构建 `assets/index-CYMcOa_J.js`），再用 `vite preview --port 4174 --strictPort` 启动。

## 3. 执行命令

```bash
# 预热 2 分钟、正式负载 10 分钟（10 并发，任务比 70/20/10；Locust 由独立性能 venv 执行）
<tmp>/jit-perf-rerun/venv/Scripts/python.exe system_test/performance/scripts/run_load.py \
  --label warmup-10 --users 10 --spawn-rate 5 --duration 2m --context <tmp>/jit-perf-rerun/env/context.json --port 18080
<tmp>/jit-perf-rerun/venv/Scripts/python.exe system_test/performance/scripts/run_load.py \
  --label load-10 --users 10 --spawn-rate 5 --duration 10m --context <tmp>/jit-perf-rerun/env/context.json --port 18080

# 压力阶梯 5→10→…→50，每档 2 分钟，含 5 并发撤压恢复
<tmp>/jit-perf-rerun/venv/Scripts/python.exe system_test/performance/scripts/stress.py \
  --steps 5,10,15,20,25,30,40,50 --step-duration 2m --recovery-duration 2m \
  --context <tmp>/jit-perf-rerun/env/context.json --port 18080

# 瞬时并发：同文件导入 8、同账号单条 20、4 账号各 5
backend/.venv/Scripts/python.exe system_test/performance/scripts/burst.py --context <tmp>/jit-perf-rerun/env/context.json

# 异步导入受理/终态
backend/.venv/Scripts/python.exe system_test/performance/scripts/import_load.py --context <tmp>/jit-perf-rerun/env/context.json

# NFR-01：每个可用模型 200 次单条 JSON；1,853 条列表；解释耗时拆分
backend/.venv/Scripts/python.exe system_test/performance/scripts/nfr01_models.py --samples 200 --context <tmp>/jit-perf-rerun/env/context.json
backend/.venv/Scripts/python.exe system_test/performance/scripts/nfr01_history.py --context <tmp>/jit-perf-rerun/env/context.json
backend/.venv/Scripts/python.exe system_test/performance/scripts/explanation_profile.py --samples 30 --context <tmp>/jit-perf-rerun/env/context.json

# 前端：Lighthouse 三页 × 两预设 + 交互耗时
node system_test/performance/scripts/frontend_perf.mjs --base-url http://127.0.0.1:4174 \
  --context <tmp>/jit-perf-rerun/env/context.json --tool-node <tmp>/jit-perf-rerun/node \
  --frontend frontend --out system_test/performance/results/frontend
node system_test/performance/scripts/frontend_interactions.mjs --base-url http://127.0.0.1:4174 \
  --context <tmp>/jit-perf-rerun/env/context.json --frontend frontend \
  --out system_test/performance/results/frontend

# 汇总 Excel/HTML/曲线（隔离副本中仅将 build_reports.py 的环境文件路径改为本轮临时根 <tmp>/jit-perf-rerun/env）
backend/.venv/Scripts/python.exe system_test/performance/scripts/build_reports.py
```

本轮服务端阶段按上列顺序串行执行，退出码均为 0；各阶段耗时见交付目录 `logs/timeline.log`。前端测量在服务端结果生成后于同一临时根重新 `--reset`、只执行 `prepare_environment.py` + `provision.py` 的干净环境里重跑一次（不运行 `import_load`/`burst`），避免新增导入数据集影响数据页默认选中项；`results/frontend/` 与报告已更新为这次干净测量结果，服务端 `results/` 保持原样。

## 4. 指标算法

- 响应时间：客户端从发出请求到收到完整响应的时间；`run_load.py` 记录每个请求的 `responseTimeMs`，P50/P95/P99 使用最近秩（nearest-rank）：升序第 `ceil(q/100*n)` 个。
- 吞吐：Locust 聚合 `Requests/s`；曲线同时用总样本/时长核对。
- 错误率：HTTP 状态 ≥400 或 Locust 断言失败 / 总请求。
- CPU/内存：`resource_sampler.py` 按监听端口定位本次服务进程，每秒采样进程 CPU（psutil 百分比，可超过 100% 表示多核合计）、RSS 和主机 CPU/内存。
- 异步导入：受理耗时 = POST 发出到 202；终态耗时 = POST 发出到任务 `completed/failed/interrupted`。
- 列表就绪：四个 500 条分页全部取回且批次/模型身份稳定、记录数=1,853、ID 唯一。
- NFR-01：每种模型预热 1 次（记为冷启动）后 200 次单条；P95 最近秩，阈值 2,000 ms；列表阈值 3,000 ms。

## 5. 结果与证据

本节数字全部来自本轮 2026-12-23 在 `6aa850b6` 上重新生成的原始结果（`results/` 与 `reports/`）。

### 5.1 负载测试（10 并发，70% 单条预测 / 20% 结果页 / 10% 历史）

| 阶段 | 样本 | 吞吐 | 总 P95 | 总 P99 | 单条预测 P95 | 单条预测 P99 | 错误率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 预热 2 分钟 | 1,008 | 8.54 req/s | 314.9 ms | 441.9 ms | 328.71 ms | 713.19 ms | 0% |
| 正式 10 分钟 | 5,356 | 8.94 req/s | 265.2 ms | 341.9 ms | 282.46 ms | 363.25 ms | 0% |

正式阶段的按接口结果：

| 接口 | 样本 | 平均 | P95 | P99 | 错误率 |
|---|---:|---:|---:|---:|---:|
| `POST /api/v1/user/prediction-batches/single` | 3,694 | 130.94 ms | 282.46 ms | 363.25 ms | 0% |
| `GET /api/v1/user/prediction-batches/{batchId}` | 1,113 | 60.59 ms | 147.37 ms | 210.95 ms | 0% |
| `GET /api/v1/user/prediction-batches` | 549 | 50.71 ms | 122.14 ms | 165.77 ms | 0% |

服务进程 CPU 平均 52.71%、峰值 129.60%（可超过 100% 表示多核合计）；RSS 平均 355.6 MiB、峰值 429.0 MiB；主机 CPU 平均 26.51%、峰值 91.5%，主机内存平均 76.02%、峰值 83.8%。原始逐请求计时、CPU/内存时间序列和 Locust HTML 见 `results/load-10/`。

与历史基线 `02d4ac8`（2026-12-08 旧 README 记录 8.09 req/s、总 P95 587 ms、单条 P95 691 ms）相比，本轮吞吐与延迟均有改善；服务进程 RSS 峰值（429.0 MiB）高于历史基线记录的 240 MiB，主机当时内存占用约 76%，作为需关注项记录。

### 5.2 压力测试

阶梯 5→50 共 8 档全部执行完成，未触发连续两档停止判据（`stoppedAtUsers: null`）；每档 2 分钟，无 5xx、错误率 0%。吞吐随并发从 4.51 req/s 增至 20.52 req/s，50 并发时单条 P95 2,023.84 ms，仍低于 5 秒停止阈值：

| 并发 | 样本 | 吞吐 req/s | 单条 P95 ms | 单条 P99 ms | 进程 CPU 平均% | RSS 峰值 MiB | 主机 CPU 平均% |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | 535 | 4.51 | 220.31 | 538.63 | 30.61 | 215.3 | 19.71 |
| 10 | 1,054 | 8.86 | 303.77 | 585.57 | 60.50 | 162.5 | 24.33 |
| 15 | 1,517 | 12.74 | 404.54 | 988.90 | 85.69 | 165.2 | 26.38 |
| 20 | 1,825 | 15.37 | 561.89 | 5,002.53 | 101.73 | 167.5 | 17.33 |
| 25 | 2,155 | 18.09 | 838.27 | 1,117.24 | 141.55 | 170.5 | 23.17 |
| 30 | 2,218 | 18.64 | 1,342.75 | 3,347.04 | 165.78 | 173.5 | 29.33 |
| 40 | 2,350 | 19.77 | 1,941.98 | 2,800.57 | 183.68 | 175.9 | 26.57 |
| 50 | 2,436 | 20.52 | 2,023.84 | 3,888.11 | 201.83 | 180.5 | 26.43 |

撤压回 5 并发 2 分钟：542 样本、4.57 req/s、单条 P95 178.54 ms、错误率 0。详见 `results/stress/summary.json` 与 `reports/charts/stress-curve.png`、`stress-resources.png`。历史基线（2026-12-08 `02d4ac8`）在 15 并发出现拐点并在 25 档停止；本轮候选在同一脚本/同一停止判据下完整跑完 5→50。

### 5.3 并发、导入与 NFR-01

- 瞬时并发：8 个同文件导入全部 202、复用 1 个任务（7 次复用）、终态全部 `completed`；同账号 20 次单条全部 201、20 个不同批次、每批 1 条、模型身份一致；4 账号 20 次全部 201、20 个不同批次、owner 200 / 其他账号 404，无跨账号读取、无错误。详见 `results/burst/report.json`。
- 异步导入（4 账户 × 2 轮，产品全局上限 4）：8 个任务全部 202→`completed`、每任务 1,853 行；受理平均 150.48 ms、P95 273.17 ms；到终态平均 2,028.27 ms、P95 3,360.92 ms；两轮墙钟 5,553.45 / 4,679.67 ms。与历史基线（2026-12-08 `02d4ac8`：受理 P95 219 ms、终态 P95 1,840 ms）相比终态耗时偏高，但无错误、全部完成，作为需关注项记录。详见 `results/import-load/report.json`。
- NFR-01 单模型：17 个 ready 模型（9 个 `openstack-six-v1` + 8 个 `kamei14-git-v2`）各 200 次，共 3,400 请求，失败 0，17/17 达标；P95 范围 64.22–195.22 ms（全部 ≤2 秒）。冷启动 37.14–8,114.62 ms 单列，其中 `深度 · MLP · kamei14-git-v2` 首次冷启动 8,114.62 ms，预热后 P95 71.30 ms。历史基线中 v2 八模型因每次请求重算训练分区基线导致 P95 4.65–5.63 秒的问题在本候选上未复现，8/8 达标。详见 `results/nfr01/models.json` 与 `models.csv`。
- NFR-01 列表与解释：`results/nfr01/history.json`：单客户端 4 页取完 230.58 ms（分页 81.05/52.69/58.30/31.85 ms），1,853 条、ID 唯一、批次/模型身份稳定；4 个回环客户端并发墙钟 1,720.05 ms、最大 540.96 ms、全部完整；旧 `/api/review-batch` 兼容入口返回 401（8.43 ms，仅管理员可用）。解释拆分（30 次/模型，进程内）：逻辑回归 · 六字段 推理 P95 0.50 ms、解释 P95 1.81 ms、带解释保存 P95 31.42 ms、无解释保存 P95 24.51 ms、平均解释开销 6.12 ms；FT-Transformer · openstack-six-v1 对应为 0.76 / 4.49 / 73.11 / 22.96 ms，平均解释开销 18.20 ms。真实 LAN 四客户端与两视口不纳入本轮范围（负责人确认，2026-12-23）；保留本机回环预跑事实（单客户端 230.58 ms、4 回环客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条），未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险。

### 5.4 前端

移动模拟 4G/4×CPU，桌面 1440×900/10 Mbps；2026-12-23 在 `6aa850b6` 隔离副本上、干净临时环境（仅 `prepare_environment.py` + `provision.py`，未运行 `import_load`/`burst`）中重测（Lighthouse 13.7.0，单次测量）：

| 页面 | 预设 | FCP | LCP | TBT | CLS | TTFB | Load | 分数 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 登录 | 桌面 | 262.86 | 262.86 | 0 | 0 | 3 | 123 | 1.00 |
| 登录 | 移动 | 1,609.38 | 1,609.38 | 172.5 | 0 | 16 | 141 | 0.97 |
| 数据 | 桌面 | 264.33 | 629.66 | 0 | 0 | 2 | 86 | 1.00 |
| 数据 | 移动 | 928.31 | 2,258.63 | 410.42 | 0 | 3 | 125 | 0.89 |
| 结果 | 桌面 | 260.05 | 617.11 | 0 | 0 | 2 | 96 | 1.00 |
| 结果 | 移动 | 926.03 | 2,518.06 | 206 | 0 | 3 | 97 | 0.94 |

移动端 LCP 登录 1,609.38 ms、数据 2,258.63 ms、结果 2,518.06 ms：登录与数据页低于 2.5 秒，结果页略高于 2.5 秒（超出约 18 ms）；桌面多页 LCP 262.86 / 629.66 / 617.11 ms 均达标；CLS 全部为 0。相比历史基线（2026-12-08 `02d4ac8` 记录：移动 LCP 登录 2,671 ms、数据 4,812 ms、结果 4,119 ms；桌面 579 / 1,125 / 935 ms），本轮候选 LCP、TBT 均明显下降，但结果页移动端本次单次测量略越过 2.5 秒门槛，建议多次复测确认稳定性。2026-12-17 在旧构建上的优化复核（3 次 Lighthouse 中位数）移动 LCP 为登录 933.89 ms、数据 2,254.12 ms、结果 2,392.30 ms，桌面 259.15 / 612.20 / 637.11 ms，原始 CLS 全部为 0；该复核证据保留在仓库 `docs/evidence/optimize-mobile-lcp-performance-recheck/`（未随包打包），仅作历史对比，不替代本轮正式报告数字。

`contentCheck`：三页全部通过——登录、数据、结果页 `pass:true`，无缺失标记；数据页命中全部 12 个标记（含 `来源与元数据`、`数据质量`、`标签与限制`、`文件与谱系`、`质量评价`、`标签冲突`、`SZZ 标签流程` 等），结果页 50 行分页完整（`1–50 / 1,853`）。此前在按 README 顺序先跑 `import_load.py` 的环境中，数据页曾因默认选中新导入数据集、且 `DatasetMetadata` 位于首屏外使用 `content-visibility: auto` 导致未滚动读取 `innerText` 缺标记而出现 `pass:false`；本次重置环境后仅预置固定数据（默认选中 `perf-history-1853-u1`），该现象已消除，`results/frontend/` 与报告已全部替换为本次干净结果。

交互耗时（真实浏览器，3 次，生产构建）：上传确认中位 50 ms（50/53/47 ms），确认到导入完成可见中位 2,052 ms（2,086/2,052/2,000 ms）；开始预测中位 668 ms（887/640/668 ms），到结果页记录可见中位 784 ms（996/784/774 ms）。原始指标、Lighthouse HTML/JSON、截图与交互数据见 `results/frontend/`，汇总见 `reports/前端性能测试报告.html` 与 `.pdf`、`reports/frontend-performance-metrics.xlsx`；服务端汇总见 `reports/服务端性能测试报告.html` 与 `.pdf`、`reports/server-performance-metrics.xlsx`。

`results/frontend/` 同时保留 2026-12-22 采集的 6 张 DevTools Performance 面板截图 `devtools-performance-{login,data,results}-{desktop,mobile}.png`（2400×1500，`[AI生成]`；文件名、字节数与 SHA-256 见 `evidence-README.md`）与 `traces/` 下 6 份 CDP trace（采集步骤见 `traces/README.md`）；这些 trace 与面板截图来自 2026-12-22 旧构建，仅说明实际加载过程，不替换本轮 2026-12-23 的 Lighthouse 数字。2026-12-08 基线脱敏副本保留在 `docs/evidence/sprint3-performance-20261208/`（未随包打包）。

本轮执行时间线：`logs/timeline.log`。服务端阶段：预热 124 s、负载 602 s、压力 1,103 s、burst 36 s、导入 12 s、NFR-01 模型 235 s、列表 4 s、解释 11 s、前端 Lighthouse 104 s、交互 16 s、报告 9 s；其中压力首次执行在 `stress-015` 中途因外部会话重启中断，已清理不完整结果后从头完整重跑，最终服务端结果/性能数字来自 10:54:04—11:12:26 的完整运行并保持不变。随后 11:29:14—11:30:34 重新 `--reset` 临时环境并只执行 prepare_environment + provision，11:30:53—11:32:18 完成干净前端测量（Lighthouse 68 s、交互 16 s），之后重新生成报告与 PDF（`logs/frontend-clean.log`、`logs/prepare.log`、`logs/provision.log`）。

## 6. AI 与人工边界

- 本目录 23 条用例中 18 条 `[AI生成]`、5 条 `[手写]`（明细见 `test_cases.md`），核心断言与缺陷复现已由荀浩于 2026-12-22 人工复核（见 `test_cases.md`）。
- 测试计划与总结由组员撰写；本目录只提供实测材料、复现命令和待人工判断清单。
- Bug 截图、核心断言复核由组员完成（2026-12-22 荀浩复核）；真实 LAN 四客户端与两视口不纳入本轮范围（负责人确认，2026-12-23）；其余未完成项在 `gaps.md` 列出最短复现命令。
