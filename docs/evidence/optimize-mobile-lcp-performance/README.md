# 移动端首屏 LCP 优化与性能任务核验证据（2026-12-17）

代码基线：主目录基线测量对应 `4153caf6`（优化前工作树）；优化后为变更 `optimize-mobile-lcp-performance` 的生产构建。
测量环境：Windows 11、16 逻辑核、约 16 GiB 内存；Node 24.13.0、Google Chrome 159.0.8154.59、Lighthouse 13.7.0；隔离临时 SQLite、模型副本、数据集目录与独立端口（后端 18081、生产前端预览 4175）；未使用或停止正式数据、模型、服务。

## 1. 原因定位

- 首屏入口与工作区外壳包含完整路由、Radix 下拉/弹层、选项卡、通知、账户、活跃任务、项目列表与个人中心运行时；登录页、数据页和结果页共享这份较大入口脚本与分块。
- 首屏同步下载并切换仓库内置 Inter 字体（48.6 KB），与入口脚本争抢移动带宽。
- 数据页/结果页首屏同时请求全局上下文（项目事件、提醒、导入任务、构建任务、训练实验、仓库列表等）和页面自己的只读接口；结果页还直接获取 50 条完整结果（约 40.6 KB）后才渲染首屏摘要。
- 数据页首屏提交包含完整来源元数据、质量评价与 SZZ 流程；结果页首屏提交包含 50 行结果表、结果边界与预测记录侧栏，布局与脚本成本高。
- 结果页首屏 API 与页面分块在入口脚本执行后才开始请求，移动模拟下形成串行网络延迟。

## 2. 已实施优化

1. 入口与工作区拆分：新增轻量 `HashRouterProvider` 替代完整路由库；登录页保持入口内同帧渲染；工作区外壳、通知、外观偏好、活跃任务、移动导航、账户菜单、最近项目、个人中心、结果表、结果边界与说明对话框改为首屏后或交互时加载。
2. 首屏数据并行预取：`index.html` 在解析阶段预取 `/api/user/session`、数据页 `/api/v1/user/datasets?scope=usable` 与结果页 `.../prediction-batches/{id}?limit=1&offset=0&sort=risk`；`apiClient` 按精确 GET 路径消费一次预取响应，非 200 或网络失败回退常规请求。
3. 结果页两阶段加载：首屏用最小分页批次摘要渲染批次卡、阈值摘要与限制说明；LCP 稳定后再取完整 50 条结果，并让结果表、结果边界与预测记录侧栏在表格加载完成后挂载，避免布局偏移。
4. LCP 稳定后再执行非关键工作：忽略加载占位候选，在最后一个有意义 LCP 候选后 180 ms（兜底 2.5 秒）启用内置 Inter，并挂载首屏下方元数据、质量评价、SZZ 流程、后台入口、导入任务查询与预测记录侧栏。
5. 依赖瘦身与按需加载：拆分 `sessionClient`、`datasetClient`、`predictionText`、`PredictionSetup`、`PredictionResultsTable`、`PredictionExplanationOverlay`、`RecentProjects`、`ProjectBuildDialog` 等；拆分仓库 API 客户端与 `LegacySync`；以保持 tab 角色/状态/样式的 `light-tabs` 移除首屏 Radix 选项卡依赖；以 `WithQuery` 延迟加载 TanStack Query 上下文。
6. 指标门槛、页面入口、权限、错误处理与所有既有功能保持不变；未修改后端、模型或数据。

## 3. 同口径复测结果

固定基线、预设与脚本均未改动；优化前后各运行 3 次，以下为原始 LCP 与中位数（单位 ms，CLS 无量纲）。

| 页面 | 预设 | 基线 LCP 原始三次 | 基线 LCP 中位数 | 优化后 LCP 原始三次 | 优化后 LCP 中位数 | 变化 |
|---|---|---:|---:|---:|---:|---:|
| 登录 | 移动 | 3,197.57 / 3,230.52 / 3,307.89 | 3,230.52 | 941.20 / 911.67 / 935.65 | 935.65 | -71.0% |
| 登录 | 桌面 | 778.95 / 771.48 / 762.25 | 771.48 | 265.11 / 268.72 / 261.81 | 265.11 | -65.6% |
| 数据 | 移动 | 4,702.75 / 4,694.99 / 4,612.30 | 4,694.99 | 2,213.55 / 2,244.75 / 2,208.39 | 2,213.55 | -52.9% |
| 数据 | 桌面 | 1,268.55 / 1,239.94 / 1,180.46 | 1,239.94 | 601.98 / 633.23 / 654.31 | 633.23 | -48.9% |
| 结果 | 移动 | 4,433.79 / 4,449.58 / 4,416.83 | 4,433.79 | 2,056.15 / 2,095.03 / 2,057.41 | 2,057.41 | -53.6% |
| 结果 | 桌面 | 1,172.47 / 1,066.77 / 1,165.29 | 1,165.29 | 810.58 / 904.77 / 792.47 | 810.58 | -30.4% |

补充中位数指标：

| 页面 | 预设 | 基线 FCP / TBT / CLS / 分数 / 请求数 / 传输字节 | 优化后 FCP / TBT / CLS / 分数 / 请求数 / 传输字节 |
|---|---|---|---|
| 登录 | 移动 | 930.60 / 188.50 / 0 / 0.9 / 25 / 308,721 | 935.65 / 60.50 / 0 / 1 / 9 / 184,873 |
| 登录 | 桌面 | 264.83 / 0 / 0 / 1 / 25 / 308,721 | 265.11 / 0 / 0 / 1 / 9 / 184,873 |
| 数据 | 移动 | 925.11 / 430 / 0 / 0.73 / 57 / 418,375 | 933.04 / 310.50 / 0 / 0.92 / 72 / 363,224 |
| 数据 | 桌面 | 271.90 / 15 / 0 / 0.97 / 57 / 418,375 | 272.49 / 0 / 0 / 1 / 72 / 363,224 |
| 结果 | 移动 | 933.60 / 394.53 / 0 / 0.73 / 47 / 391,657 | 928.21 / 302.50 / 0 / 0.92 / 70 / 369,814 |
| 结果 | 桌面 | 273.49 / 37 / 0 / 0.98 / 47 / 391,657 | 270.29 / 0 / 0 / 1 / 91 / 379,474 |

- 所有场景 `contentCheck` 均为通过（登录表单、“我的数据/导入数据集/固定数据名”、预测记录与固定数据名均实际出现）。
- 优化后三页移动 LCP 中位数均低于 2,500 ms，桌面端全部低于 2,500 ms；Lighthouse JSON 原始 CLS 为 0–0.00137（汇总脚本保留两位小数显示为 0，均远低于 0.1 门槛）。
- 请求数在数据/结果页增加来自首屏后按需加载的后台与页面分块；首屏完成的关键传输字节减少（移动端数据页 418,375 → 363,224，结果页 391,657 → 369,814，登录页 308,721 → 184,873）。
- 原始逐次指标：`medians-baseline.json`、`medians-after.json`、`runs/baseline/run{1,2,3}/summary.json`、`runs/after/run{1,2,3}/summary.json`。
- 优化后 Lighthouse HTML/JSON 报告（run1，三页移动/桌面）：`lighthouse/after/`；baseline 与 after 的页面截图：`screenshots/baseline/`、`screenshots/after/`。

## 4. 交互与副作用回归

- `frontend_interactions.mjs`（生产构建、真实隔离后端，3 次）：上传确认 → “已完成”且数据可见中位 2,094 ms（基线报告 2,073 ms）；开始批量预测 → 结果记录可见中位 1,465 ms（基线报告 1,517 ms）。6 个上传/预测状态分别为 202/201，详见 `interactions/interactions.json` 与 `verification/interactions-summary.json`。
- 浏览器冒烟（`smoke/smoke-result.json`，真实 1,853 条批次）：结果表渲染 50 行、分页 `1–50 / 1,853`、结果边界与预测记录侧栏可见；懒加载的数据明细、从仓库构建、导入数据集、特征归因、个人中心、外观偏好与移动导航均正常打开；控制台唯一 404 为仓库既有 `/favicon.ico` 缺失，与本次改动无关。
- 冒烟截图：`screenshots/smoke/`（数据页/结果页桌面、数据页/结果表移动、构建对话框、个人中心、外观偏好、特征归因、移动导航）。
- 受控视图与既有流程保持：账户菜单、站内提醒、外观偏好、移动导航、结果表排序/分页/搜索/阈值、预测设置选项卡、导入/构建/删除/明细对话框均保留在三类页面及工作区中。

## 5. 构建、静态检查与测试

- `npm run build`：通过（`tsc -b && vite build`；入口 `index-Cr8Qxf37.js` 321.01 KB 原始 / 98.33 KB gzip；CSS 129.08 KB / 22.57 KB gzip）。
- `npm run check:styles`：通过（4 个样式表、3 个入口导入、0 个待迁移 Mantine 引用）。
- `npm run check:modules`：通过（390 个源码文件、1 个应用入口、基础层无业务反向依赖；守卫更新为检查唯一的 App 根组件）。
- `npm run lint`（oxlint）：退出码 0，仅有既有/新拆文件的警告，无错误。
- `npm test`（vitest run，最终代码）：107 个测试文件、827 条测试全部通过，耗时 566.34 秒；`predictionPage.test.tsx` 的结果表断言改为等待懒加载结果表出现。
- 记录：`verification/build-and-checks.txt`、`verification/vitest.txt`。

## 6. 性能任务补测核验（主目录未跟踪文件 vs 已提交证据）

核验对象：主目录未跟踪的 `system_test/performance/results/nfr01/models-v2-full-after.json`、`models-v2-full-after.csv`、`after2-load-10/`、`after2-load-20/`（以及中间运行 `after-load-*`、`after-warmup`、`smoke-after`），与已提交 `docs/evidence/fix-nfr01-single-prediction-latency/nfr01-models-before-after.json`、`load-concurrency-before-after.json` 逐项对照。脱敏结果与核验结论见 `performance-followup/verification.json`。

- v2 八模型各 200 次：8 个模型的样本数、失败数与 P95 与已提交证据逐模型一致（P95 103.57–422.88 ms，8/8 通过 ≤2,000 ms，失败 0，共 1,600 次请求）。
- 10/20 并发：`after2-load-10` 1,088 请求、0 错误、9.10 req/s、P95 220 ms；`after2-load-20` 1,949 请求、0 错误、16.31 req/s、P95 500 ms；与已提交证据一致。
- `after-load-10/20`、`after-warmup` 与 `v2-smoke-after` 为正式 `after2` 前的中间运行；已提交证据采用 `after2` 的最终值，未把中间值混入结论。
- 已同步 `system_test/performance/FINAL_REPORT.md`、`README.md`、`gaps.md`、`defects.md`、`reports/analysis.md` 中的任务事实；`docs/evidence/sprint3-performance-20261208/` 历史冻结证据保持不变。

## 7. 未完成缺口（如实保留）

- **真实 LAN 四客户端 + 桌面/移动两视口**加载 1,853 条历史列表仍待组员补测；本轮环境为本机回环与移动模拟，不能代表真实 LAN。
- **Chrome DevTools Performance 面板人工截图**仍待组员采集；本轮保留 Lighthouse HTML/JSON、CDP trace（本地运行）与页面截图，不把它写成人工面板截图。
- **课程系统测试计划/总结、Bug 截图与核心断言人工复核**由组员人工完成；本证据目录与代码不改写、不代写这些人工文档。
- 三页复测为本机隔离环境与 Lighthouse 移动/桌面模拟；不代表生产容量或真实网络。
- 可选后续项：结果页完整 50 条响应约 40.6 KB 仍为未压缩 JSON，后端若启用压缩可进一步降低传输；本轮按范围未改后端。

## 8. 复现命令

```bash
# 1. 隔离环境（端口按本机空闲端口替换；窗口 A）
backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py --root <PERF_ROOT>
cd backend && JIT_CATALOG_DATABASE=<PERF_ROOT>/catalog.sqlite3 \
  JIT_ARTIFACT_ROOT=<PERF_ROOT>/artifacts JIT_DATASET_ROOT=<PERF_ROOT>/datasets \
  JIT_FRONTEND_PORT=4175 JIT_EXTRA_FRONTEND_PORTS=4175 \
  .venv/Scripts/python.exe -m jit_baseline.cli serve --port 18081

# 2. 账户与固定 1,853 条数据（窗口 B，一次性测试口令只从环境变量读取）
export PERF_ADMIN_PASSWORD='<disposable-admin-password>'
export PERF_USER_PASSWORD='<disposable-user-password>'
backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py \
  --root <PERF_ROOT> --base-url http://127.0.0.1:18081 --users 2

# 3. 生产构建与预览（窗口 B）
cd frontend && npm ci && npm run build
JIT_FRONTEND_PORT=4175 JIT_API_PROXY_TARGET=http://127.0.0.1:18081 npm run preview

# 4. 同口径重复三次并汇总中位数（窗口 C）
cd <repo>
node system_test/performance/scripts/frontend_repeat.mjs \
  --base-url http://127.0.0.1:4175 --context <PERF_ROOT>/context.json \
  --tool-node <PERF_ROOT>/node --frontend frontend \
  --out system_test/performance/results/frontend-lcp-after --runs 3

# 5. 交互回归与冒烟
node system_test/performance/scripts/frontend_interactions.mjs --base-url http://127.0.0.1:4175 \
  --context <PERF_ROOT>/context.json --frontend frontend \
  --out system_test/performance/results/frontend-lcp-after

# 6. 前端检查与测试
cd frontend && npm run build && npm run check:styles && npm run check:modules && npm run lint && npm test
```

## 9. 目录

- `medians-baseline.json` / `medians-after.json`：优化前后各 3 次原始指标与中位数。
- `runs/baseline/`、`runs/after/`：逐次完整 summary 与场景摘要（已去敏路径）。
- `lighthouse/after/`：优化后 run1 的三页移动/桌面 Lighthouse HTML/JSON。
- `screenshots/`：优化前后页面截图与冒烟截图。
- `interactions/`、`smoke/`、`verification/`：交互回归、冒烟与构建/静态检查/测试输出。
- `performance-followup/`：主目录补测文件脱敏副本与逐项核验结论。
- `scripts/`：本次使用的测量与回归脚本副本（路径占位符；默认 Chrome 路径可用 `CHROME_PATH` 覆盖）。

## 10. 脱敏说明

证据不包含 API Key、会话 Cookie、数据库行、模型权重、私有仓库数据或本机绝对路径；路径以 `<REPO>`、`<PERF_ROOT>`、`<USER_HOME>`、`<CHROME_PATH>` 占位。截图中的 `perf-user-1` 与临时数据集名为一次性隔离环境测试数据。测量口令仅通过环境变量传入，未写入任何文件。
