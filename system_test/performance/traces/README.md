# 前端性能 trace 文件（供 Chrome DevTools Performance 面板载入）

> 来源：[AI生成]（脚本执行由 AI 发起，2026-12-22）。
> 本目录只有 CDP trace JSON；Chrome DevTools Performance 面板截图已于 2026-12-22 由本机真实 Google Chrome 159.0.8154.113 DevTools Performance 面板载入本目录 trace 后采集完成（`[AI生成]`，位于 `../results/frontend/devtools-performance-*.png`，结果与 SHA-256 见第 6.1 节）。
> 本目录的 trace 观察值仅供参考，**不替换**正式报告中的 Lighthouse 数字。

## 1. 生成日期与代码状态

- 生成日期：2026-12-22
- 代码状态：仓库当前检出（分支 `fix/review-reliability-cn`，前端使用当时已构建的 `frontend/dist` 生产产物）
- 隔离环境：一次性临时目录 `<TMP>`（已清理），后端 `prepare_environment.py` 新建 SQLite 与模型副本，`provision.py --users 1` 预置 1 个测试账号、1,853 行数据集与 1 个完整预测批次；未接触默认数据库、默认服务或仓库受跟踪目录。

## 2. 页面与节流参数

| 页面 | URL（前端预览地址） | 桌面预设 | 移动预设（模拟 4G / 中端设备） |
|---|---|---|---|
| 登录页 | `/#/login?role=user` | 视口 1440×900、DSF 1、CPU 1×、不限速 | 视口 412×823、DSF 1.75、`isMobile`、CPU 4× 降速；网络 150 ms RTT、下行 1,638.4 kbps（约 205 KB/s）、上行 675 kbps（约 84 KB/s） |
| 数据上传页 | `/#/my-data` | 同上 | 同上 |
| 预测结果展示页 | `/#/my-predictions/<batchId>`（临时库预置批次） | 同上 | 同上 |

- 移动预设与 `system_test/performance/scripts/frontend_perf.mjs` 的 Lighthouse 移动预设（Moto G Power 类、4G、4× CPU）数值对应，但本目录使用的是 **CDP 真实限速 + CPU 降速 + 硬导航**，不是 Lighthouse 的模拟节流（Lantern），两者口径不同，数值不可直接横比。
- 每个页面均先登录（受保护页在同一浏览器上下文通过真实登录页登录后，新开页面直接打开目标 URL），使三个页面各自产生独立文档导航的 FCP / LCP 标记。
- trace 类别：`devtools.timeline,disabled-by-default-devtools.timeline,disabled-by-default-v8.cpu_profiler,blink.user_timing,loading,v8,netlog`；含主线程任务/脚本/样式布局火焰图事件与 FCP/LCP 标记。

## 3. 文件对应关系

| 文件 | 页面 | 预设 | 大小（字节） | SHA-256 |
|---|---|---|---:|---|
| `trace-login-desktop.json` | 登录页 | 桌面 | 858,847 | `fe33e82b447ff886159d06d3a65163aa680685c6a0db5c2d8d22688bc0d327f0` |
| `trace-login-mobile.json` | 登录页 | 移动 4G/4×CPU | 1,731,851 | `f55b938735902f62302fbfe4924d2a4cb61935e467328db60dd423edd5a9d65b` |
| `trace-data-desktop.json` | 数据上传页 | 桌面 | 2,847,319 | `858b885b3659214997c3285e64611a7d8a7db99a73cd95acea14b9878a817414` |
| `trace-data-mobile.json` | 数据上传页 | 移动 4G/4×CPU | 4,134,277 | `58757ca9953e93e05a261057368d7acb6ff2b3d77b646628de4fed605a57ca39` |
| `trace-results-desktop.json` | 预测结果展示页 | 桌面 | 2,591,185 | `b6ae4d3acc6099e18ad3727e2c2a49c01452f4295bc5f7f0891aa879e1e1e869` |
| `trace-results-mobile.json` | 预测结果展示页 | 移动 4G/4×CPU | 4,157,528 | `d404b6c329d508fdcc335f7a6573fc19c50d9d7da9cf57a95dc6414f10ac6409` |

- 脱敏：trace 元数据中的 Chrome 用户配置目录与浏览器安装路径已替换为 `<temp-profile>`、`<chrome>` 占位符，不影响在 DevTools 中载入；已检查不含会话 Cookie、口令等敏感信息。
- `capture_trace_throttled.mjs`：本次实际使用的采集脚本（`[AI生成]`），基于仓库 `system_test/performance/scripts/frontend_trace.mjs` 增加硬导航与 CDP 节流；仓库原脚本也按原参数运行过（无节流、受保护页为 hash 同文档跳转），其结果仅保留在临时目录，未放入交付包。

## 4. 生成命令（PowerShell，`<TMP>` 为一次性临时目录，已清理）

```powershell
# 工作目录：仓库根；准备一次性隔离环境（不触碰默认数据库与受跟踪目录）
backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py --root <TMP>

# 窗口 1：隔离后端（端口 18180，前端允许来源端口 4274）
Set-Location backend
$env:JIT_CATALOG_DATABASE = '<TMP>/catalog.sqlite3'
$env:JIT_ARTIFACT_ROOT = '<TMP>/artifacts'
$env:JIT_DATASET_ROOT = '<TMP>/datasets'
$env:JIT_FRONTEND_PORT = '4274'
$env:JIT_EXTRA_FRONTEND_PORTS = '4274'
.venv/Scripts/python.exe -m jit_baseline.cli serve --port 18180

# 窗口 2：前端生产构建预览（端口 4274，/api 代理到 18180）
Set-Location frontend
$env:JIT_FRONTEND_PORT = '4274'
$env:JIT_API_PROXY_TARGET = 'http://127.0.0.1:18180'
npm run preview

# 窗口 3：预置账号/数据/批次，再采集 trace
$env:PERF_ADMIN_PASSWORD = '<一次性管理员口令>'
$env:PERF_USER_PASSWORD  = '<一次性测试用户口令>'
backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py --root <TMP> --base-url http://127.0.0.1:18180 --users 1
node 交付包/system_test/performance/traces/capture_trace_throttled.mjs --base-url http://127.0.0.1:4274 --context <TMP>/context.json --frontend frontend --out temp/gap-fill/perf/raw
```

采集完成后已停止本次启动的后端与前端预览进程，并清理临时环境。

## 5. trace 内 FCP / LCP 观察值（仅供参考，不替换正式报告数字）

口径：解析 trace 事件，取首个 `firstContentfulPaint` 与最后一个 `largestContentfulPaint::Candidate` 相对主文档 `navigationStart` 的时间差（毫秒，单次运行，当前 HEAD，真实 CDP 节流；与 Lighthouse 13.7.0 模拟节流、三轮中位数的正式口径不同）。

| 页面 | 预设 | FCP 观察值（ms） | LCP 观察值（ms） |
|---|---|---:|---:|
| 登录页 | 桌面 | 382.11 | 382.11 |
| 登录页 | 移动 4G/4×CPU | 1,714.17 | 1,714.17 |
| 数据上传页 | 桌面 | 154.37 | 746.01 |
| 数据上传页 | 移动 4G/4×CPU | 866.56 | 1,899.91 |
| 预测结果展示页 | 桌面 | 106.63 | 514.96 |
| 预测结果展示页 | 移动 4G/4×CPU | 1,050.59 | 2,167.26 |

> 正式报告已更新为 2026-12-23 在候选 `6aa850b6` 上的重跑结果（见 `../README.md` 与 `../reports/`）；本目录 trace 为 2026-12-22 在旧构建上采集，上表仅说明本目录 trace 对应的实际加载过程，不替换正式报告数字。

## 6. 人工采集 Performance 面板截图（已完成，2026-12-22；步骤保留供复核/复现）

> 状态：本节步骤已于 2026-12-22 在真实 Chrome DevTools Performance 面板执行完成（`[AI生成]`，结果见第 6.1 节）；以下步骤保留作为人工复核与复现路径。本机 Chrome 159.0.8154.113 中该按钮显示为 **Load trace…**（旧版为 Load profile）。

1. 用 Chrome 打开任意本地空白页（例如 `about:blank`），按 `F12` 打开 DevTools → 切到 **Performance** 面板。
2. 点击面板左上角的 **Load profile**（向上箭头图标；Chrome 159 显示为 **Load trace…**），选择本目录的 `trace-*.json`（6 份分别对应 3 页 × 桌面/移动）。
3. 载入后等待火焰图渲染完成：顶部可见 **FCP / LCP** 标记（图中会显示 `FCP`、`LCP` 标签）与时间轴，下方 Main 线程为火焰图；确认页面标题/URL 与文件名一致。
4. 截取整个 Performance 面板（需同时包含顶部时间轴与 FCP/LCP 标记、Main 线程火焰图、底部 Summary），保存为 `交付包/system_test/performance/results/frontend/devtools-performance-<login|data|results>-<desktop|mobile>.png`（与现有 `screenshot-*.png`、`trace-screenshot-*.png` 同目录）。
5. 严禁自绘或伪造面板截图；第 6.1 节的 6 张截图来自真实 Chrome DevTools Performance 面板渲染（通过 DevTools 页面 CDP 依次载入 trace 并 `Page.captureScreenshot` 截取，未做像素修改）。

若需自己录制（不载入 trace）：按 `system_test/performance/README.md` 启动服务后，在目标页面 F12 → Performance → 齿轮设置 **CPU: 4× slowdown**、Network 选 **Fast 4G**（移动）→ 点 ● Record 后刷新页面等待约 5 秒 → Stop → 截图。

## 6.1 面板截图采集结果（已完成，2026-12-22）

- 采集方式：本机真实 Google Chrome 159.0.8154.113，`--remote-debugging-port` + 临时独立 profile；打开 DevTools（Performance 面板），对每个 trace 点击 **Load trace…** 并通过 CDP 喂入对应 `trace-*.json`，等待火焰图与 Summary 渲染完成后对 DevTools 页面目标 `Page.captureScreenshot`（视口 1600×1000 CSS，DSF 1.5 → 2400×1500 PNG）。全部 6 张均由真实 Chrome CDP 截取，未使用任何自绘、拼图或页面截图替代；`[AI生成]`。
- 查看状态：每张均可见顶部时间轴与 `FCP` / `LCP` 绿色标记、Main 线程火焰图（含 `Nav` / `DCL` 等标记）、底部 Summary（Range 与 Rendering/System/Scripting/Loading/Painting/Total）及左侧 Insights（LCP/CLS）。`login-desktop` 在载入后按 `s` 缩小 2 次以让 FCP/LCP 标记进入可见范围（底部 Summary 显示 `Range: 0 ms – 634 ms`）；其余 5 张为 DevTools 载入后的默认范围。面板 Summary 的 Range 是 DevTools 视图范围，FCP/LCP 标记是 trace 观察值，均不替换正式 Lighthouse 数字。

| 文件（`../results/frontend/`） | 对应 trace | 面板 Summary Range | 尺寸 | 字节数 | SHA-256 |
|---|---|---|---:|---:|---|
| `devtools-performance-login-desktop.png` | `trace-login-desktop.json` | 0 ms – 634 ms | 2400×1500 | 145,594 | `231f16ccfbf3c583b005dcd3371967db5369bc592d50b7691701e198ca44ec1c` |
| `devtools-performance-login-mobile.png` | `trace-login-mobile.json` | 0 ms – 2.48 s | 2400×1500 | 161,337 | `6e81cbb1a31580205bfe9374ff1d710970fff24f73ab6695738d9c4b7df46393` |
| `devtools-performance-data-desktop.png` | `trace-data-desktop.json` | 0 ms – 1.60 s | 2400×1500 | 180,188 | `afee4ce1d07f7f84c6188e78f56c1b7cf12af88eb85e575f93cf51fa9980eb21` |
| `devtools-performance-data-mobile.png` | `trace-data-mobile.json` | 0 ms – 4.80 s | 2400×1500 | 215,163 | `818ee66b8810ab487a287c719a478bd4514e88d1831ce238be07213383eb9463` |
| `devtools-performance-results-desktop.png` | `trace-results-desktop.json` | 0 ms – 1.13 s | 2400×1500 | 180,369 | `df1c91d13dbace53e43ab25a7844aca1b4b8ca75e7b0a10ada36af328a3f6585` |
| `devtools-performance-results-mobile.png` | `trace-results-mobile.json` | 0 ms – 4.19 s | 2400×1500 | 232,077 | `4cb4412014312fa9ed59d10f3f2fdcd38aa7c5edf6af785710dae6433c6e28c2` |

- 校验：6 个文件均为合法 PNG（魔数 `89 50 4E 47 0D 0A 1A 0A`），尺寸 2400×1500，字节数 145,594–232,077（均 > 50 KB）；像素统计非白占比 14.4%–25.4%，亮度标准差 20.8–27.3，采样颜色数 518–799（非空白/非纯色）；人工逐张查看确认面板内容真实完整。
