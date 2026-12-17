# 移动端首屏 LCP 优化复核修订与完整内容实测证据（2026-12-17）

本目录是 `optimize-mobile-lcp-performance` 的复核修订版本证据，替代 `docs/evidence/optimize-mobile-lcp-performance/` 中的首屏 LCP v1 复测、截图、交互与脚本结果（原目录保留并已通过 `SUPERSEDED.md` 标记；其 `performance-followup/` 的 NFR-01/并发补测核验事实不变）。

代码身份：原基线 `4153caf6`；被替代的 v1 为 `30847766`；本目录对应分支 `phase2-mobile-lcp-optimization` 基于 `30847766` 的修订工作树。
测量环境：Windows 11、16 逻辑核、约 16 GiB 内存；Node 24.13.0、Python 3.14.2、Google Chrome 159.0.8154.59、Lighthouse 13.7.0；全新隔离临时根 `<PERF_ROOT>`（独立 SQLite、模型副本、数据集目录与 2 个一次性账户），后端端口 18082、生产前端预览端口 4176；未使用或停止正式数据、模型、服务。

## 1. 修订内容

1. **预取生命周期与身份绑定**：入口 HTML 不再把响应按路径永久保存在 `window.__jitProbes`，改为一次性 `window.__jitBootPrefetch` 种子，应用启动时接管并删除全局引用。会话预取只可消费一次；数据页/结果页私有预取必须在会话身份确认后、同一首屏导航与 10 秒 TTL 内消费一次。路由变化（导航、前进后退、hash 变化）、登录/注册/登出、换号、会话复核或过期时立即取消底层请求并丢弃预取；非 2xx、网络失败、过期或取消时返回空并回退常规请求，由服务端鉴权与接口契约决定结果。
2. **移除 LCP 指标控制**：删除 `lcp.ts` 与 `startLcpSettlement`/`useLcpSettled`；生产渲染与请求不再读取 PerformanceObserver、180 ms 或 2,500 ms 定时器。结果页入口和页面挂载时直接请求完整 50 条批次页（`limit=50&offset=0&sort=risk`），不再先请求 1 行摘要；逐行深度解析、结果表、结果边界与预测记录侧栏，以及数据页下方元数据、质量评价与 SZZ 面板、内置字体与后台工作区外设，均基于实际内容绘制完成并进入浏览器空闲后按自然分块挂载；表格与预测记录侧栏同帧就绪，避免侧栏位置移动造成 CLS。
3. **入口拆分**：保持轻量哈希路由、按路由懒加载与登录页入口内渲染；入口直接使用的 lucide 图标与运行时独立成组，其余页面图标随分块按需加载；数据页元数据拆为独立懒加载分块；预测结果解析拆分为批次摘要与逐行解析。
4. **回归测试**：新增预取身份/路由/TTL/失败/取消/HTML 脚本路径测试、App 级深链首屏预取测试、无 PerformanceObserver 的完整 50 行与数据明细测试，以及快速切批、取消、失败重试、前进后退、hash 变化与深链回归。
5. **测量加强**：Lighthouse `contentCheck` 扩展为校验数据页来源/质量/标签/文件明细、质量评价与 SZZ 内容，以及结果页完整 50 行、`1–50 / 1,853` 分页、结果边界与预测记录侧栏，并在重新加载页面后等待校验标记（最多 15 秒）；预设、限速与门槛未改。新增真实浏览器完整内容可见与可交互计时脚本，与 Lighthouse 模拟口径独立记录。

## 2. Lighthouse 模拟口径复测（移动 4G/4× CPU，桌面 1440×900/10 Mbps）

在相同隔离环境与同一生产构建流程下，分别构建原基线（`4153caf6`）与修订版前端，按原 `frontend_perf.mjs`/`frontend_repeat.mjs` 口径各运行 3 次取中位数。单位 ms；CLS 无量纲。

| 页面 | 预设 | 基线 LCP 原始三次 → 中位数 | 修订版 LCP 原始三次 → 中位数 | 基线 / 修订版 CLS 中位数 | 修订版 TBT 中位数 | 修订版分数中位数 |
|---|---|---:|---|---:|---:|---:|
| 登录 | 移动 | 3,258.42 / 3,261.84 / 3,172.59 → 3,258.42 | 941.12 / 913.04 / 933.89 → **933.89** | 0 / 0 | 122.50 | 0.99 |
| 登录 | 桌面 | 724.52 / 821.15 / 739.37 → 739.37 | 259.15 / 279.06 / 253.89 → **259.15** | 0 / 0 | 0 | 1 |
| 数据 | 移动 | 4,931.76 / 4,447.69 / 4,742.50 → 4,742.50 | 2,254.12 / 2,376.67 / 2,251.95 → **2,254.12** | 0 / 0 | 290.51 | 0.93 |
| 数据 | 桌面 | 1,185.10 / 1,214.49 / 1,251.65 → 1,214.49 | 611.75 / 612.20 / 693.34 → **612.20** | 0 / 0 | 0 | 1 |
| 结果 | 移动 | 4,683.92 / 4,623.08 / 4,535.45 → 4,623.08 | 2,389.66 / 2,392.30 / 2,408.91 → **2,392.30** | 0 / 0 | 290.50 | 0.92 |
| 结果 | 桌面 | 1,166.51 / 1,124.79 / 1,079.09 → 1,124.79 | 637.11 / 656.74 / 619.35 → **637.11** | 0 / 0 | 0 | 1 |

- 修订版三页移动 LCP 中位数均低于 2,500 ms（全部 9 次原始移动 LCP 均低于 2,500 ms），桌面端全部低于 2,500 ms；CLS 中位数与修订版原始 CLS 均为 0；基线数据页 run2 CLS 为 0.01（中位数 0）。
- 修订版 `contentCheck` 全部场景通过：数据页校验 `我的数据 / 导入数据集 / perf-history-1853-u1 / 可用于训练 / 来源与元数据 / 数据质量 / 标签与限制 / 文件与谱系 / 质量评价 / 标签冲突 / SZZ 标签流程 / 这个版本来自 CSV 导入或旧数据`；结果页校验 `预测记录 / perf-history-1853-u1 / 结果边界 / 1–50 / 1,853`、`tbody` 行数 50 与 `预测记录` 侧栏标题；登录页校验 `登录工作区 / 账户名 / 密码`。
- 修订版请求数与首屏后按需分块增加（移动/桌面请求：登录 11、数据 77、结果 72），关键传输字节下降：登录 183,840（基线 308,721）、数据 368,341（基线 418,375）、结果 367,538（基线 391,657）。
- 原始数据：`lighthouse/medians-baseline.json`、`lighthouse/medians-fixed.json`、`runs/baseline/`、`runs/fixed/`；修订版 run1 的 6 份 Lighthouse HTML/JSON 报告在 `lighthouse/fixed/`。
- 与旧 v1 证据的关系：旧 v1 的移动 LCP 中位数（935.65 / 2,213.55 / 2,057.41 ms）来自 LCP 观察器控制渲染与 `limit=1` 摘要，存在预取复用与指标控制问题；本表为移除控制、首屏即请求完整 50 条后的同环境复测结果，旧目录已标记被替代。

## 3. 真实浏览器完整内容可见与可交互时间（独立于 Lighthouse 模拟）

口径：`frontend_full_content.mjs` 使用 Playwright 驱动本机真实 Chrome 无头浏览器，**不做 Lighthouse 模拟网络限速与 CPU 降速**；移动视口 412×823/DSF 1.75，桌面 1440×900；每次使用全新浏览器上下文，认证页面注入一次性测试账户 Cookie；在页面内以 `requestAnimationFrame` 记录从导航开始到完整内容可见与主要控件可交互的时间，并在计时后实际执行一次交互验证。每个场景 3 次取中位数，单位 ms。

完整内容判定：数据页要求标题、训练准入、来源与元数据、质量评价、标签冲突内容与 SZZ 内容全部可见，且 `数据明细`、`用于训练`、`导入数据集` 按钮可用；结果页要求完整 50 行结果、分页 `1–50 / 1,853`、结果边界与预测记录侧栏可见，且搜索框、排序、阈值滑块、解释按钮与分页下一页可用；登录页要求表单字段与提交按钮可见可用。

| 页面 | 预设 | 基线完整内容可交互中位数（原始三次） | 修订版完整内容可交互中位数（原始三次） | 修订版可交互就绪中位数 | 交互验证 |
|---|---|---:|---:|---:|---|
| 登录 | 移动 | 371.0（349.9 / 386.1 / 371.0） | **218.1**（288.8 / 182.2 / 218.1） | 218.1 | 填写用户名 3/3 通过 |
| 登录 | 桌面 | 346.6（321.6 / 346.6 / 385.9） | **207.7**（202.7 / 224.8 / 207.7） | 207.7 | 填写用户名 3/3 通过 |
| 数据 | 移动 | 766.3（764.1 / 796.7 / 766.3） | **1,228.0**（1,234.0 / 1,228.0 / 969.0） | 717.7 | 打开数据明细 3/3 通过 |
| 数据 | 桌面 | 823.3（823.3 / 819.2 / 871.0） | **1,269.5**（1,285.2 / 1,269.5 / 1,235.5） | 734.5 | 打开数据明细 3/3 通过 |
| 结果 | 移动 | 708.3（708.3 / 623.9 / 710.6） | **876.2**（902.2 / 876.2 / 854.2） | 876.2 | 翻页到 `51–100 / 1,853` 且 50 行 3/3 通过 |
| 结果 | 桌面 | 640.6（603.5 / 640.6 / 681.5） | **893.2**（893.2 / 887.2 / 915.3） | 893.2 | 翻页到 `51–100 / 1,853` 且 50 行 3/3 通过 |

- 数据页/结果页完整内容较基线增加约 0.17–0.5 秒，这是自然分块与首屏绘制后挂载下方详情、质量/SZZ 与结果表的取舍；但主要控件可交互时间数据页 718–735 ms、结果页 876–893 ms，完整内容全部在 1.3 秒内可见并可用，所有交互验证通过。登录页较基线更快。
- 原始逐次数据：`full-content/medians-baseline.json`、`full-content/medians-fixed.json`、`full-content/summary-baseline.json`、`full-content/summary-fixed.json`；run1 截图在 `full-content/screenshots/`。
- 该口径与第 2 节 Lighthouse 模拟口径独立记录：Lighthouse 数值来自其模拟节流模型，不能与真实浏览器本地墙钟时间直接横比。

## 4. 交互耗时回归与浏览器冒烟

- 交互耗时（生产构建 + 隔离后端，3 次）：上传确认 → “已完成”且数据可见中位 **2,113 ms**（受理中位 58 ms，3 次状态 202）；开始批量预测 → 结果记录可见中位 **793 ms**（创建中位 720 ms，3 次状态 201）。详见 `interactions/interactions.json` 与截图 `interactions/`。
- 浏览器冒烟（真实 1,853 条批次与隔离数据，`smoke/smoke-result.json`）：结果表 50 行、分页 `1–50 / 1,853`、翻页 `51–100 / 1,853` 50 行、结果边界与预测记录侧栏可见；数据页标题、质量评价、标签冲突与 SZZ 内容可见；数据明细、导入数据集、从仓库构建、特征解释对话框、账户菜单、外观偏好、站内提醒与移动导航均打开正常；无过滤后控制台/页面错误（唯一 404 为既有 `/favicon.ico` 缺失）。截图在 `smoke/screenshots/`。

## 5. 构建、静态检查与测试

- `npm run build`：通过（`tsc -b && vite build`；入口 `index-Q6hrqMgJ.js` 292.19 KB 原始 / 89.44 KB gzip；`icons-core` 22.07 KB / 8.18 KB gzip；`icons` 10.26 KB / 3.36 KB gzip；CSS 129.08 KB / 22.57 KB gzip）。
- `npx tsc -b`、`npm run check:styles`、`npm run check:modules`、`npm run lint`：全部退出码 0（lint 仅既有/拆分文件警告，无错误）；记录在 `verification/build-and-checks.txt`。
- 新增回归：`bootPrefetch.test.ts`（14 条）、`predictionFirstScreen.test.tsx`（4 条）、`dataFirstScreen.test.tsx`（2 条）、`firstScreenNavigation.test.tsx`（4 条）、`bootPrefetchApp.test.tsx`（1 条）；覆盖首屏真实入口脚本路径、身份/路由/TTL/非 2xx/网络失败/取消/过期回退、无性能观察器的完整 50 行与数据明细、快速切批丢弃旧响应与中止旧请求、失败重试、前进后退与深链。
- 全量前端测试（最终代码复跑）：112 个测试文件、852 条测试全部通过，耗时 510.51 s，退出码 0；结果见 `verification/vitest.txt`。

## 6. 未完成缺口（如实保留）

- **真实 LAN 四客户端 + 桌面/移动两视口**加载 1,853 条历史列表仍待组员补测；本轮为本机隔离环境与移动/桌面模拟/真实浏览器本地口径，不代表真实 LAN 或生产容量。
- **Chrome DevTools Performance 面板人工截图**仍待组员采集；本轮提供 Lighthouse HTML/JSON、页面截图、真实浏览器完整内容结果与本地 CDP trace 运行材料，不把它们写成人工面板截图。
- **课程系统测试计划/总结、Bug 截图与核心断言人工复核**由组员完成，本证据不代写、不代签。
- 与基线相比，数据/结果页真实浏览器完整内容时间因自然分块与绘制后挂载增加约 0.17–0.5 秒（仍低于 1.3 秒）；若后续需进一步降低完整内容墙钟时间，可评估后端 API 压缩或更细的分块预取，本轮未修改后端接口或压缩配置。

## 7. 复现命令

```bash
# 1. 新隔离环境（端口按本机空闲端口替换）
backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py --root <PERF_ROOT>
cd backend && JIT_CATALOG_DATABASE=<PERF_ROOT>/catalog.sqlite3 \
  JIT_ARTIFACT_ROOT=<PERF_ROOT>/artifacts JIT_DATASET_ROOT=<PERF_ROOT>/datasets \
  JIT_FRONTEND_PORT=4176 JIT_EXTRA_FRONTEND_PORTS=4176 \
  .venv/Scripts/python.exe -m jit_baseline.cli serve --port 18082

# 2. 预置一次性账户与固定 1,853 条数据（口令只通过环境变量传入）
export PERF_ADMIN_PASSWORD='<disposable-admin-password>'
export PERF_USER_PASSWORD='<disposable-user-password>'
backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py \
  --root <PERF_ROOT> --base-url http://127.0.0.1:18082 --users 2

# 3. 生产构建与原基线构建（基线由 4153caf6 的 frontend 源构建于临时目录）
cd frontend && npm ci && npm run build
JIT_FRONTEND_PORT=4176 JIT_API_PROXY_TARGET=http://127.0.0.1:18082 npm run preview

# 4. 同口径三轮 Lighthouse 复测
node system_test/performance/scripts/frontend_repeat.mjs \
  --base-url http://127.0.0.1:4176 --context <PERF_ROOT>/context.json \
  --tool-node <PERF_TOOL_ROOT>/node --frontend frontend \
  --out <PERF_ROOT>/results/lighthouse-fixed --runs 3

# 5. 真实浏览器完整内容可见与可交互三轮测量
node system_test/performance/scripts/frontend_full_content.mjs \
  --base-url http://127.0.0.1:4176 --context <PERF_ROOT>/context.json \
  --frontend frontend --out <PERF_ROOT>/results/full-content-fixed \
  --label fixed --runs 3

# 6. 交互回归、浏览器冒烟与前端检查
node system_test/performance/scripts/frontend_interactions.mjs --base-url http://127.0.0.1:4176 \
  --context <PERF_ROOT>/context.json --frontend frontend --out <PERF_ROOT>/results/interactions
cd frontend && npm run build && npx tsc -b && npm run check:styles && npm run check:modules && npm run lint && npm test
```

## 8. 目录与脱敏

- `lighthouse/`：基线/修订版三轮中位数原始汇总与修订版 run1 Lighthouse HTML/JSON。
- `runs/`：基线/修订版逐次 summary 与 run1 场景摘要。
- `full-content/`：真实浏览器完整内容可见与可交互三轮原始/中位数与 run1 截图。
- `interactions/`、`smoke/`：交互耗时回归与浏览器冒烟结果及截图。
- `verification/`：构建、类型、样式、模块边界、lint 与全量测试输出。
- `scripts/`：本次使用的测量与回归脚本副本（路径占位符；默认 Chrome 路径可用 `CHROME_PATH` 覆盖）。
- 脱敏说明：不包含 API Key、会话 Cookie、数据库行、模型权重、私有仓库数据或本机绝对路径；路径以 `<REPO>`、`<PERF_ROOT>`、`<PERF_TOOL_ROOT>`、`<BASELINE_BUILD>`、`<USER_HOME>`、`<CHROME_PATH>` 占位。截图中的 `perf-user-1`、`perf-history-1853-u1` 与临时导入文件名为一次性隔离测试数据；测量口令仅通过环境变量传入，未写入任何文件。
