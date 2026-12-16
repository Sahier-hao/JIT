# Sprint 3 性能测试交付

测量日期：2026-12-08｜代码基线：`feat/xai-batch-occlusion` / `02d4ac8` + 工作区未提交的模型生命周期改动（测试只读取，不修改）。
本轮只使用本任务启动的隔离服务：临时 SQLite、临时模型副本、临时数据集登记目录、独立端口 `18080`，生产前端预览 `127.0.0.1:4174`。未停止、未写入现有开发服务与 `backend/storage/catalog.sqlite3`。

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
| 临时根 | `D:/tmp/jit-perf-env`（不进入仓库） |
| 数据库 | `D:/tmp/jit-perf-env/catalog.sqlite3`（新建，未使用默认库） |
| 模型产物 | `D:/tmp/jit-perf-env/artifacts`（`catalog-init` 从内置包解包，17 个 ready 模型） |
| 数据集登记 | `D:/tmp/jit-perf-env/datasets`（OpenStack 基准 + 每个账户导入版本） |
| 后端 | `python -m jit_baseline.cli serve --port 18080`，单 worker |
| 前端 | `npm run build` + `vite preview` 端口 4174，`/api` 代理 18080 |
| 负载工具 | Locust 2.48.0（独立性能 venv，`D:/tmp/jit-perf-env/venv`） |
| 浏览器 | Google Chrome 158.0.8127.108；Lighthouse 13.7.0；Node 24.13.0；移动模拟 4G/4×CPU，桌面 1440×900 |

完整创建命令：

```bash
backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py --root D:/tmp/jit-perf-env
cd backend
JIT_CATALOG_DATABASE=D:/tmp/jit-perf-env/catalog.sqlite3 \
JIT_ARTIFACT_ROOT=D:/tmp/jit-perf-env/artifacts \
JIT_DATASET_ROOT=D:/tmp/jit-perf-env/datasets \
JIT_FRONTEND_PORT=4174 JIT_EXTRA_FRONTEND_PORTS=4174 \
backend/.venv/Scripts/python.exe -m jit_baseline.cli serve --port 18080
```

```bash
# 设置本轮一次性测试口令（不要复用真实账户口令）
export PERF_ADMIN_PASSWORD='<test-admin-password>'
export PERF_USER_PASSWORD='<test-user-password>'
backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py \
  --root D:/tmp/jit-perf-env --base-url http://127.0.0.1:18080 --users 6
```

`provision.py` 通过公开 API 建立管理员、开放全部 ready 模型、注册 6 个测试账户、为每个账户导入固定数据并创建 1,853 条批次。口令只从 `PERF_ADMIN_PASSWORD` / `PERF_USER_PASSWORD` 环境变量读取，不写入脚本、上下文或证据。

## 3. 执行命令

```bash
# 预热 2 分钟、正式负载 10 分钟（10 并发，任务比 70/20/10）
python system_test/performance/scripts/run_load.py --label warmup-10 --users 10 --spawn-rate 5 --duration 2m
python system_test/performance/scripts/run_load.py --label load-10 --users 10 --spawn-rate 5 --duration 10m

# 压力阶梯 5→10→…→50，每档 2 分钟，含 5 并发撤压恢复
python system_test/performance/scripts/stress.py --steps 5,10,15,20,25,30,40,50 --step-duration 2m --recovery-duration 2m

# 瞬时并发：同文件导入 8、同账号单条 20、4 账号各 5
backend/.venv/Scripts/python.exe system_test/performance/scripts/burst.py

# 异步导入受理/终态
backend/.venv/Scripts/python.exe system_test/performance/scripts/import_load.py

# NFR-01：每个可用模型 200 次单条 JSON；1,853 条列表；解释耗时拆分
backend/.venv/Scripts/python.exe system_test/performance/scripts/nfr01_models.py --samples 200
backend/.venv/Scripts/python.exe system_test/performance/scripts/nfr01_history.py
backend/.venv/Scripts/python.exe system_test/performance/scripts/explanation_profile.py --samples 30

# 前端：Lighthouse 三页 × 两预设 + 交互耗时
node system_test/performance/scripts/frontend_perf.mjs --base-url http://127.0.0.1:4174 \
  --context D:/tmp/jit-perf-env/context.json --tool-node D:/tmp/jit-perf-env/node \
  --frontend frontend --out system_test/performance/results/frontend
node system_test/performance/scripts/frontend_interactions.mjs --base-url http://127.0.0.1:4174 \
  --context D:/tmp/jit-perf-env/context.json --frontend frontend \
  --out system_test/performance/results/frontend

# 汇总 Excel/HTML/曲线
python system_test/performance/scripts/build_reports.py
```

## 4. 指标算法

- 响应时间：客户端从发出请求到收到完整响应的时间；`run_load.py` 记录每个请求的 `responseTimeMs`，P50/P95/P99 使用最近秩（nearest-rank）：升序第 `ceil(q/100*n)` 个。
- 吞吐：Locust 聚合 `Requests/s`；曲线同时用总样本/时长核对。
- 错误率：HTTP 状态 ≥400 或 Locust 断言失败 / 总请求。
- CPU/内存：`resource_sampler.py` 按监听端口定位本次服务进程，每秒采样进程 CPU（psutil 百分比，可超过 100% 表示多核合计）、RSS 和主机 CPU/内存。
- 异步导入：受理耗时 = POST 发出到 202；终态耗时 = POST 发出到任务 `completed/failed/interrupted`。
- 列表就绪：四个 500 条分页全部取回且批次/模型身份稳定、记录数=1,853、ID 唯一。
- NFR-01：每种模型预热 1 次（记为冷启动）后 200 次单条；P95 最近秩，阈值 2,000 ms；列表阈值 3,000 ms。

## 5. 结果与证据

### 5.1 负载测试（10 并发，70% 单条预测 / 20% 结果页 / 10% 历史）

| 阶段 | 样本 | 吞吐 | 总 P95 | 总 P99 | 单条预测 P95 | 单条预测 P99 | 错误率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 预热 2 分钟 | 811 | 6.78 req/s | 1,796 ms | 2,493 ms | 1,989 ms | 2,583 ms | 0% |
| 正式 10 分钟 | 4,850 | 8.09 req/s | 587 ms | 1,150 ms | 691 ms | 1,400 ms | 0% |

正式阶段的按接口结果：

| 接口 | 样本 | 平均 | P95 | P99 | 错误率 |
|---|---:|---:|---:|---:|---:|
| `POST /api/v1/user/prediction-batches/single` | 3,417 | 291 ms | 691 ms | 1,400 ms | 0% |
| `GET /api/v1/user/prediction-batches/{batchId}` | 961 | 73 ms | 184 ms | 341 ms | 0% |
| `GET /api/v1/user/prediction-batches` | 472 | 50 ms | 102 ms | 132 ms | 0% |

服务进程 CPU 平均 98.1%（单核口径，可超过 100%）、峰值 382.7%；RSS 平均 190 MB、峰值 240 MB；主机 CPU 平均 55.5%、峰值 99.7%。原始逐请求计时、CPU/内存时间序列和 Locust HTML 见 `results/load-10/`。

### 5.2 压力测试

阶梯 5→25，每档 2 分钟。吞吐峰值 8.34 req/s（10 并发）；最后稳定档为 10 并发（单条 P95 582 ms，≤2 秒），15 并发为拐点（P95 3.83 秒），20/25 档 6.51/7.88 秒，连续触发 P95>5 秒判据后停止；无 5xx。撤压回 5 并发 2 分钟：4.39 req/s、P95 354 ms、错误率 0。详见 `results/stress/summary.json` 与 `reports/charts/stress-curve.png`、`stress-resources.png`。

### 5.3 并发、导入与 NFR-01

- 瞬时并发：8 个同文件导入复用 1 个任务（7 次复用），终态全部完成；同账号 20 次单条全部 201、20 个不同批次、每批 1 条；4 账号 20 次无跨账号读取（本人 200、他人 404）。详见 `results/burst/report.json`。
- 异步导入（4 账户 × 2 轮，产品全局上限 4）：受理 P95 219 ms，到终态 P95 1,840 ms，全部完成、每任务 1,853 行。6 账户同时提交时 2 个返回 `QUOTA_EXCEEDED`，属产品队列上限。详见 `results/import-load/report.json`。
- NFR-01 单模型：9 个 `openstack-six-v1` 模型各 200 次，失败 0，P95 144–321 ms，全部 ≤2 秒；冷启动 183–4,719 ms 单列。8 个 `kamei14-git-v2` 模型在 Sprint 3 各采 20 次，P95 4,652–5,625 ms，原因是每次请求重算训练分区基线，作为 `PERF-DEF-02` 记录在 `results/nfr01/models.json`。后续 PR #141 修复后已完成 v2 八模型各 200 次补测：P95 103.57–422.88 ms，8/8 通过、失败 0；2026-12-17 核验原始补测文件与已提交证据一致，见 `docs/evidence/fix-nfr01-single-prediction-latency/` 与 `docs/evidence/optimize-mobile-lcp-performance/performance-followup/verification.json`。
- NFR-01 列表与解释：`results/nfr01/history.json`、`explanation.json`；LAN 四客户端与两视口待补测。

### 5.4 前端

移动模拟 4G/4×CPU，桌面 1440×900/10 Mbps：

| 页面 | 预设 | FCP | LCP | TBT | CLS | TTFB | Load | 分数 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 登录 | 桌面 | 250 | 579 | 0 | 0 | 3 | 85 | 1.00 |
| 登录 | 移动 | 914 | 2,671 | 267 | 0 | 13 | 126 | 0.91 |
| 数据 | 桌面 | 256 | 1,125 | 22 | 0 | 2 | 120 | 0.98 |
| 数据 | 移动 | 919 | 4,812 | 486 | 0 | 1 | 103 | 0.70 |
| 结果 | 桌面 | 263 | 935 | 0 | 0 | 3 | 68 | 0.99 |
| 结果 | 移动 | 928 | 4,119 | 280 | 0 | 2 | 106 | 0.81 |

以上为 Sprint 3 基线：移动端三页 LCP 均超过 2.5 秒，CLS 全部为 0。后续首屏优化经复核修订（2026-12-17）在相同隔离环境重新实测基线与修订版生产构建：移动 LCP 中位数为登录 933.89 ms、数据 2,254.12 ms、结果 2,392.30 ms，原始 CLS 全部为 0；桌面中位数 259.15 / 612.20 / 637.11 ms；`contentCheck` 加强为校验数据/结果页完整明细与 50 行分页后全部通过。真实浏览器（非 Lighthouse 模拟限速）完整内容可交互中位时间：登录 218.1/207.7 ms（移动/桌面）、数据 1,228.0/1,269.5 ms、结果 876.2/893.2 ms（数据/结果较基线慢约 0.17–0.5 秒，因自然分块与绘制后挂载下方详情；主要控件可交互 717.7–893.2 ms）。交互回归上传确认到完成中位 2,113 ms、开始预测到结果可见中位 793 ms。原始指标、中位数、Lighthouse 报告、真实浏览器结果、截图与命令见 `docs/evidence/optimize-mobile-lcp-performance-recheck/`；上一版 v1 证据保留在 `docs/evidence/optimize-mobile-lcp-performance/` 并已标记被替代。

重复测量命令（保持原预设与门槛）：

```bash
node system_test/performance/scripts/frontend_repeat.mjs --base-url http://127.0.0.1:4175 \
  --context <PERF_ROOT>/context.json --tool-node <PERF_ROOT>/node \
  --frontend frontend --out system_test/performance/results/frontend-lcp-recheck --runs 3
node system_test/performance/scripts/frontend_full_content.mjs --base-url http://127.0.0.1:4175 \
  --context <PERF_ROOT>/context.json --frontend frontend \
  --out system_test/performance/results/full-content-fixed --label fixed --runs 3
```

基线详见 `results/frontend/`（Lighthouse HTML/JSON、页面截图、瀑布、交互耗时、CDP trace）与 `reports/前端性能测试报告.html`；脱敏副本在 `docs/evidence/sprint3-performance-20261208/`。

脱敏副本在 `docs/evidence/sprint3-performance-20261208/`（Sprint 3 历史基线保留）。

## 6. AI 与人工边界

- 本目录用例均标注 `[AI生成]`，人工复核状态见 `test_cases.md`。
- 测试计划与总结由组员撰写；本目录只提供实测材料、复现命令和待人工判断清单。
- Bug 截图、核心断言复核、LAN 客户端复测由组员完成；未完成的项在 `gaps.md` 列出最短复现命令。
