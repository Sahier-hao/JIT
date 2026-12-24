# 系统测试交付总览

> 四类测试总览见交付包根目录 `README.md`（相对路径 `../README.md`）。

JIT 缺陷预测系统系统测试的目录索引与当前状态，结论与签署见 `summary_report.md`。

## 目录结构

```text
system_test/
├── README.md                  # 本文件
├── test_plan.md               # 系统测试计划（课程版 v2.0，2026-12-18 定稿、2026-12-22 修订；原 2026-10-13 开发期内容见附录“历史参考”）
├── test_cases.xlsx            # 汇总用例表（8 个工作表：功能测试用例 45、统计与说明、缺陷记录、测试分类说明、证据索引、补充用例 13、性能测试用例 23、安全测试用例 9）
├── summary_report.md          # 系统测试总结报告（2026-12-18，撰写/审核：荀浩）
├── bug_list.xlsx              # 公共缺陷清单（8 条：D-001、D-002、D-003、D-005、D-006、D-007、PERF-DEF-01、PERF-DEF-02；含课程字段与“说明”工作表，新增内容 [AI生成]；8 张截图已填入 L2–L9）
├── bug_screenshots/           # 8 条 Bug 的真实证据截图（已人工采集）
├── prompts/                   # 提示词归档与索引（README.md 为索引；性能 5 份、trace 1 份、功能补充 1 份、功能主套件事后重构补写 1 份、安全分级 1 份、安全整改 1 份、Bug 清单 1 份，共 11 份）
├── functional/                # 总功能套件 FT-01～FT-45（45/45 通过，2026-12-16，基线 main 4153caf6）
│   ├── 功能测试用例.xlsx
│   ├── 功能测试报告.md、defects.md
│   ├── results/               # results.json、results.md、运行日志
│   ├── evidence/screenshots/  # 20 张界面截图
│   └── scripts/               # run_functional.mjs、run_functional_pr.mjs、build_report.py
├── functional_supplement/     # 补充套件 FS-01～FS-13（13/13 通过，基线 main 4153caf6）
│   ├── 功能测试补充用例.xlsx、coverage_matrix.md、defect_reproductions.md
│   ├── results/、evidence/screenshots/（8 张）
│   └── scripts/、prompts/functional_supplement_01.md
├── performance/               # 服务端与前端性能测试（负载/压力/并发/NFR-01/Lighthouse）
│   ├── FINAL_REPORT.md、README.md、defects.md、gaps.md、evidence-README.md、test_cases.md
│   ├── reports/               # 服务端/前端 HTML、PDF、Excel、图表、analysis.md
│   ├── results/               # 2026-12-23 重跑的 Locust、逐请求 JSONL、Lighthouse、NFR-01；results/frontend/devtools-performance-*.png 为 2026-12-22 采集的 6 张 DevTools 面板截图
│   ├── traces/                # 6 份 CDP trace 与采集脚本（[AI生成]，已载入 DevTools 截图）
│   └── scripts/、data/
└── security/                  # 安全扫描真实报告、证据核验与整改台账
    ├── sonarqube-report.pdf、zap-report.html、sonarqube-issues-full.json/.md、sonarqube-rescan-20261223-metadata.json（2026-12-23 重扫补录 48 条全量明细）
    ├── 安全问题分级与处置.md、安全问题分级与处置.xlsx（[AI生成] 底稿，已人工审核；2026-12-23 重扫补录 SonarQube 48 条全量明细并逐条分级；2026-12-23 整改/例外处置完成：53 条均 accepted-exception（荀浩确认），未改产品代码、无 fixed）
    ├── screenshots/           # 9 张安全证据截图（SonarQube 4 张：原始 2 张 + 重扫 2 张；ZAP 5 张）
    ├── expected-materials.json、remediation-ledger.json（53 条发现：5 条 ZAP + 48 条 SonarQube，2026-12-23 均为 accepted-exception，荀浩确认，无 fixed）
    ├── README.md
    ├── scripts/verify_security_evidence.py
    └── tests/test_verify_security_evidence.py
```

## 当前状态

- 功能测试：总套件 45/45、补充套件 13/13 通过；总套件首轮缺陷 DEF-FT-01（D-006）已修复并复测。总套件原始提示词未归档（AI-R2 缺口如实保留）；已补写事后重构说明见 `prompts/functional_suite_01.md`（非原始原文，见 `summary_report.md` 第 7 节）。`bug_list.xlsx` 已补课程字段（复现步骤、预期/实际结果、截图/证据等，新增列与“说明”工作表为 `[AI生成]` 底稿，已人工审核）；8 条缺陷的真实证据截图已补采到 `bug_screenshots/` 并填入 L2–L9。
- 性能测试：服务端与前端均已完成，正式报告（`performance/reports/`）已于 2026-12-23 在候选 `main @ 6aa850b6` 隔离环境真实重跑并更新绑定：负载 10 并发 10 分钟 5,356 请求 / 8.94 req/s / 总 P95 265.2 ms / 单条 P95 282.46 ms / 错误率 0；压力 5→50 全档完成、未触发停止判据（50 并发单条 P95 2,023.84 ms、撤压 5 并发 P95 178.54 ms、无 5xx）；NFR-01 17/17 通过（P95 64.22–195.22 ms，失败 0）；移动 LCP 登录 1,609.38 / 数据 2,258.63 / 结果 2,518.06 ms（结果页单次略高于 2.5 s 约 18 ms，需关注；桌面 262.86 / 629.66 / 617.11 ms，CLS 全 0，`contentCheck` 三页通过）；交互上传确认→完成中位 2,052 ms、开始预测→结果可见中位 784 ms。历史对比：2026-12-08 基线 `02d4ac8` 与 2026-12-17 复核（`docs/evidence/optimize-mobile-lcp-performance-recheck/`，未打包）保留；1,853 条列表真实 LAN 四客户端性能测试不纳入本轮范围（负责人确认，2026-12-23），保留本机回环重跑事实（单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条），未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险；6 份 CDP trace 在 `performance/traces/`，6 张 DevTools Performance 面板截图在 `performance/results/frontend/devtools-performance-*.png`（2026-12-22，不替换正式报告 Lighthouse 数字）。
- 安全测试：2026-12-18 已完成真实 SonarQube SAST（Quality Gate Passed，48 条问题：BLOCKER 1 / CRITICAL 11 / MAJOR 33 / MINOR 3；BUG 7 / VULNERABILITY 7 / CODE_SMELL 34；MQR Security 7 / Reliability 40 / Maintainability 21；Coverage 0.0%、Duplication 0.8%）与 OWASP ZAP DAST（报告共 5 条告警：Medium 2、Low 1、Informational 2，全为被动扫描；详见 `security/zap-report.html` 的 Alert Counts by Risk and Confidence）；2026-12-23 用相同 SonarQube Community Build 26.12.0.136340 + SonarScanner 7.1.0.4889 与相同排除规则对同一提交 6aa850b6 重扫，已导出 48 条全量明细（`security/sonarqube-issues-full.json/.md` 与脱敏元数据 `sonarqube-rescan-20261223-metadata.json`），计数与旧报告口径逐项一致，旧 PDF 第 4 条行号确认为 `deepjit.py:246`；报告、9 张安全证据截图（`security/screenshots/`）与离线核验材料在 `security/`，逐条分级与处置建议见 `security/安全问题分级与处置.md/.xlsx`（[AI生成] 底稿，已人工审核；48 条已逐条分级并给出修复说明/建议；2026-12-23 经负责人荀浩确认 53 条全部按 accepted-exception 收口并逐条填写例外理由，保留修复建议，未修改产品代码、无 fixed；盘点脚本 security_authenticity_review 仍按固定口径记 pending-signature，待人工签核流程补记），整改台账已登记 53 条发现（5 条 ZAP + 48 条 SonarQube，全部 accepted-exception）。业务安全场景由功能/验收用例部分覆盖。
- 综合结论：见 `summary_report.md`（功能通过、性能主体通过且正式报告已于 2026-12-23 重跑绑定当前候选、安全扫描已完成并核验，53 条安全发现已按 accepted-exception 收口（2026-12-23 荀浩确认，未修改产品代码、无 fixed；盘点脚本 security_authenticity_review 仍按固定口径记 pending-signature），安全修复建议见报告第 7 节）。
- 其他证据（仓库维护源，未打包）：`docs/evidence/sprint3-performance-20261208/`（历史基线）、`docs/evidence/optimize-mobile-lcp-performance-recheck/`（历史复核）、`docs/evidence/functional-supplement-tests/`、`docs/evidence/security/`（zap/、sonarqube/，离线核验依赖其 provenance 与截图）、`docs/evidence/security-evidence-archive-ledger/`（历史脚手架）。

## 常用命令

以下命令在仓库根目录执行（交付包只含测试交付物；脚本与维护源保留在仓库）：

```powershell
# 安全离线核验器与权限测试（无需启动服务，可直接跑绿）
# 1. 安全材料离线核验器自身的合成测试（预期 21 passed）
backend\.venv\Scripts\python.exe -m pytest system_test\security\tests -v --basetemp=.cache\sprint2-unit\pytest-sec-verify
Set-Location backend
# 2. 管理员工作区与接口权限控制测试（越权/未登录拦截，预期 11 passed）
.\.venv\Scripts\python.exe -m pytest tests\test_admin_workspace.py tests\test_admin_route_security.py -v --basetemp=..\.cache\sprint2-unit\pytest-sec-auth
Set-Location ..

# 浏览器端到端功能脚本（自动起停隔离服务）
# 0. 单条弹窗直观演示 FS-05（真弹 Edge 窗口：401 权限拦截 + 管理员训练任务列表与详情页；用完自动清掉环境变量）
$env:HEADED='1'; $env:SUPPLEMENT_ONLY='FS-05'; node system_test/functional_supplement/scripts/run_core.mjs; Remove-Item Env:HEADED,Env:SUPPLEMENT_ONLY -ErrorAction SilentlyContinue
# 1. 主功能套件 FT-01～FT-45（覆盖登录、上传、预测、历史、报告导出等主流程；会刷新仓库 system_test/functional/results/，不会改交付包；如需弹窗看 45 条全程操作，运行前先执行 $env:HEADED='1'）
node system_test/functional/scripts/run_functional.mjs
# 2. 功能补充套件核心部分（异常/边界 CSV、阈值边界、越权等）
node system_test/functional_supplement/scripts/run_core.mjs
# 3. 功能补充套件离线预览/篡改包检查
node system_test/functional_supplement/scripts/run_preview.mjs

# 一键打开系统测试可视化报告（答辩直接展示，无需重跑；若“交付包”已改名为小组名，替换开头目录名）
start 交付包\system_test\performance\reports\服务端性能测试报告.html
start 交付包\system_test\performance\reports\前端性能测试报告.html
start 交付包\system_test\security\zap-report.html
start 交付包\system_test\security\sonarqube-report.pdf

# 安全证据离线核验（需在含仓库 docs/evidence/security/ 的 2026-12-18 证据工作区执行才返回 verified、退出码 0）
backend\.venv\Scripts\python.exe system_test\security\scripts\verify_security_evidence.py --format text
```

### 性能测试命令（PowerShell）

#### A. 现场演示推荐（依赖已预装在 `.cache\perf-venv`，一行命令直接跑）

```powershell
# 1. 一键实跑后端压测（自动起停隔离后端，10 并发 20 秒 Locust + 瞬时并发，跑完弹出新报告）
.cache\perf-venv\Scripts\python.exe 交付包\system_test\performance\run_demo.py --duration 20s --with-burst
start temp\perf-demo\locust-report.html

# 2. 一键打开 Locust 实时压测仪表盘（自动起后端并弹 http://127.0.0.1:8089，点 Start 实时看曲线，按 Ctrl+C 自动收尾）
.cache\perf-venv\Scripts\python.exe 交付包\system_test\performance\run_demo.py --web

# 3. 打开现成可视化报告与 Excel 指标表（在仓库根目录执行；若“交付包”已改名为小组名，替换开头目录名）
start 交付包\system_test\performance\reports\服务端性能测试报告.html
start 交付包\system_test\performance\reports\前端性能测试报告.html
start 交付包\system_test\performance\reports\frontend-performance-metrics.xlsx

# 4. 零代码手跑 Lighthouse（先起服务 .\scripts\dev.cmd）
#    Chrome 打开 http://127.0.0.1:4173 → 按 F12 → 切到 Lighthouse → 选 Mobile 或 Desktop → 点 Analyze page load

# 5. 载入 6 份现成 CDP trace 看主线程火焰图与 FCP/LCP 标记（无需起服务）
#    Chrome 打开 about:blank → 按 F12 → 切到 Performance → 点左上角 Load profile → 选择：
#    交付包/system_test/performance/traces/trace-{login,data,results}-{desktop,mobile}.json
```

#### B. 如需完整重跑后端压测 / 并发 / 前端 Lighthouse（不覆盖正式报告）

> 前置依赖：Locust 2.48.0、psutil、httpx 已预装在本机 `.cache\perf-venv`（换新电脑时才需重新 `python -m venv .cache\perf-venv` 并 `pip install locust==2.48.0 psutil httpx`）；前端自动脚本需另建临时 Node 目录安装 `lighthouse@13.7.0 chrome-launcher`。下面用 `.cache/perf-demo` 作一次性临时目录（不会碰默认数据库与开发服务）。

```powershell
# 1. 准备一次性隔离环境（新 SQLite、模型副本、固定数据集）
backend\.venv\Scripts\python.exe system_test\performance\scripts\prepare_environment.py --root .cache\perf-demo

# 2. 窗口 1：启动隔离后端（单 worker，端口 18080）
Set-Location backend
$env:JIT_CATALOG_DATABASE = '..\.cache\perf-demo\catalog.sqlite3'
$env:JIT_ARTIFACT_ROOT = '..\.cache\perf-demo\artifacts'
$env:JIT_DATASET_ROOT = '..\.cache\perf-demo\datasets'
$env:JIT_FRONTEND_PORT = '4174'
$env:JIT_EXTRA_FRONTEND_PORTS = '4174'
.\.venv\Scripts\python.exe -m jit_baseline.cli serve --port 18080

# 3. 窗口 2：构建并启动前端生产预览（端口 4174，代理到 18080）
Set-Location frontend
npm run build
$env:JIT_FRONTEND_PORT = '4174'
$env:JIT_API_PROXY_TARGET = 'http://127.0.0.1:18080'
npm run preview

# 4. 窗口 3（仓库根目录）：预置 6 个测试账号与 1,853 行数据集/批次（口令自行填临时值）
$env:PERF_ADMIN_PASSWORD = '<临时管理员口令>'
$env:PERF_USER_PASSWORD = '<临时测试用户口令>'
backend\.venv\Scripts\python.exe system_test\performance\scripts\provision.py --root .cache\perf-demo --base-url http://127.0.0.1:18080 --users 6

# 5. 跑后端负载 / 压力 / 瞬时并发（新 label 避免覆盖已有结果）
# 5a. 负载测试（已预装在 .cache\perf-venv；这里用 1m 演示，按原 10 分钟复现就把 1m 改成 10m）
.cache\perf-venv\Scripts\python.exe system_test\performance\scripts\run_load.py --label demo-1m --users 10 --spawn-rate 5 --duration 1m --context .cache\perf-demo\context.json
# 5b. 压力阶梯测试（5→10→15→20→25→30→40→50，每档 2 分钟 + 撤压恢复）
.cache\perf-venv\Scripts\python.exe system_test\performance\scripts\stress.py --steps 5,10,15,20,25,30,40,50 --step-duration 2m --recovery-duration 2m --context .cache\perf-demo\context.json
# 5c. 瞬时并发测试（仓库自带 venv 即可跑：8 次同文件导入 + 20 次单条 + 4 账号各 5 次）
backend\.venv\Scripts\python.exe system_test\performance\scripts\burst.py --context .cache\perf-demo\context.json

# 6. 跑前端自动 Lighthouse 脚本（结果输出到 temp/perf-demo-frontend）
node system_test\performance\scripts\frontend_perf.mjs --base-url http://127.0.0.1:4174 --context .cache\perf-demo\context.json --tool-node <装有lighthouse的目录> --frontend frontend --out temp\perf-demo-frontend
```
