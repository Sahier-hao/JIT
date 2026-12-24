# 提示词：前端性能 trace 采集与 DevTools Performance 面板截图准备

## 基本信息
- 使用工具：Claude Code / DeepSeek V4.1 Flash
- 使用日期：2026-12-22
- 关联文件：`system_test/performance/scripts/frontend_trace.mjs`、`交付包/system_test/performance/traces/`（`trace-*.json`、`capture_trace_throttled.mjs`、`README.md`）、`temp/gap-fill/perftrace-review.md`

## 提示词原文

> 脱敏说明：仅将本机绝对路径替换为 `<repo>` / `<tmp>`，其余为任务原文。

> Act as the implementation sub-agent for this task.
>
> 任务名：perftrace。先完整阅读 <repo>\temp\gap-fill\公共规则.md 并严格遵守（只能改 交付包/ 和写 temp/gap-fill/，禁止 git 写操作，不得停止他人服务）。再读 temp/test-footnotes/performance.md 和 footnoted.md 的“附录D”“附录H”。
>
> 缺口：课程要求前端性能每个页面（首页/登录页、数据上传页、预测结果展示页）保留 Lighthouse 报告和 Chrome DevTools Performance 面板截图；目前 Performance 面板截图和 trace 文件缺失（gaps.md:11、recheck/README.md:69）。截图属于需要人工在 DevTools 界面里采集的证据，你的目标是把一切准备好，让用户 10 分钟内能完成截图。
>
> 要做：
> 1. 找到仓库里的前端 trace 采集脚本（调研提到 frontend_trace.mjs）与性能复核时的启动方式（隔离端口如 18080/4174）。只读理解它如何启动后端/前端、用哪个数据库与模型、输出到哪。
> 2. 判断能否在不影响他人的前提下运行：必须使用一次性端口（避开 8000/4173 和任何已被占用端口，先检查端口占用）、临时数据库/模型副本、临时目录，脚本不得写入 Git 跟踪目录（若脚本默认输出到 docs/ 等受跟踪目录，用参数或环境变量改到 temp/gap-fill/perf/；做不到就不要运行）。若可以，运行它为三个页面各生成桌面与移动（4G/中端设备节流）的 Performance trace JSON，复制到 交付包/system_test/performance/traces/，并写 traces/README.md：生成命令、日期、页面、节流参数、文件对应关系、来源 [AI生成]（脚本执行由 AI 发起）。结束后确认你启动的进程全部退出。
> 3. 若无法安全运行，就不运行，写出用户手动生成的精确步骤。
> 4. 无论哪种情况，在审核清单里写“用户截图操作指南”：如何启动系统（隔离端口命令或 scripts\dev.cmd）、Chrome 打开哪个 URL、F12 → Performance → 设置 CPU 4x slowdown/Network Fast 4G → Record and reload → 截哪一屏（需能看到 FCP/LCP 标记与主线程火焰图）；或者在 Performance 面板“Load profile”载入你生成的 trace JSON 后截图；截图文件命名、放到 交付包/system_test/performance/ 的哪个目录、需要在哪个报告/表格里填上路径。
> 5. 不要声称截图已完成；不要修改已有 Lighthouse 数字。若生成了新的 trace，可在审核清单中给出 trace 里的 FCP/LCP 观察值，但注明“仅供参考，不替换正式报告数字”。按公共规则归档提示词到 交付包/system_test/prompts/system_perf_trace_01.md（重名递增）。

## 大模型输出摘要
- 只读检查 `frontend_trace.mjs`、`prepare_environment.py`、`provision.py`、`frontend_perf.mjs` 与前端 `vite.config.ts`；确认原脚本默认输出到 `system_test/performance/results/frontend`（受跟踪目录），可通过 `--out` 改到 `temp/gap-fill/perf/`，但原脚本无 CPU/网络节流，且受保护页为 hash 同文档跳转，无法产生登录/数据/结果三页的 FCP/LCP 硬导航标记。
- 在一次性临时目录 `<tmp>/jit-perf-trace-20261222` 新建隔离环境（`prepare_environment.py`，17 个 ready 模型），隔离端口后端 18180 + 前端预览 4274，`provision.py --users 1` 预置账号、1,853 行数据集与 1 个批次；运行仓库原 `frontend_trace.mjs`（输出到 `temp/gap-fill/perf/repo-script/`）以及增强脚本 `temp/gap-fill/perf/capture_trace_throttled.mjs`（硬导航 + 移动 412×823/DSF 1.75/CPU 4×/4G 150 ms RTT 1,638.4 kbps 下行 675 kbps 上行；桌面 1440×900/CPU 1×/不限速），生成 6 份 trace 到 `temp/gap-fill/perf/raw/`。
- 复制 6 份 trace JSON 与采集脚本到 `交付包/system_test/performance/traces/`，写 `traces/README.md`（生成命令、日期、页面、节流参数、文件对应关系、SHA-256、trace 内 FCP/LCP 观察值并注明仅供参考不替换正式报告数字、人工截图最短步骤、来源 `[AI生成]`）。
- 更新 `交付包/system_test/performance/gaps.md`、`evidence-README.md`、`README.md` 中关于 trace 位置与截图状态的表述（截图仍为待人工采集，未修改任何 Lighthouse 数字）。
- 采集结束后停止本次启动的后端与前端预览进程，清理临时环境；`git status` 无受跟踪文件改动。审核清单 `temp/gap-fill/perftrace-review.md` 写明用户截图操作指南、人工文档建议修改点与提示词索引行。

## 人工审核与修改记录
- 审核结果：修改后采纳（审核人：荀浩，2026-12-22）
- 修改内容：补采 Chrome DevTools Performance 面板截图（将 `performance/traces/` 的 6 份 trace 载入 DevTools Performance 面板截图，保存到 `performance/results/frontend/devtools-performance-*.png`），并同步更新 `performance/gaps.md`、`performance/evidence-README.md`、`performance/README.md` 与 `system_test/README.md` 中面板截图状态。
- 弃用原因：不适用
