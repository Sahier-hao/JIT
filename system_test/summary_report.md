# 系统测试总结报告

> 文档状态：**定稿（2026-12-18；2026-12-22 按人工审核意见修订；2026-12-23 同步 SonarQube 重扫 48 条全量明细；2026-12-23 同步候选 `6aa850b6` 性能重跑结果；2026-12-23 完成安全发现整改/例外处置〔53 条 accepted-exception〕）**。
>
> 小组名称：厚积薄发
>
> 依据：《软件缺陷预测系统测试考核说明》第四章（系统测试）、`docs/测试计划.md`、`system_test/functional/`、`system_test/functional_supplement/`、`system_test/performance/`、`system_test/security/`。

## 1. 测试概述

- **被测系统**：JIT 缺陷预测与提交评审 Web 系统（前后端分离，本地部署）。
- **测试范围**：功能测试（功能点、功能组合、业务流、场景、异常处理及容错性）、服务端性能测试（负载、压力、瞬时并发）、前端性能测试（Lighthouse + 真实浏览器交互）、安全测试（SAST/DAST 与业务安全场景）、缺陷跟踪。
- **测试日期与基线**：
  - 功能测试：2026-12-16，基线 `main 4153caf6`；
  - 性能基线：2026-12-08，基线 `02d4ac8`（历史对比）；性能复核：2026-12-17（移动端首屏优化完成后，旧构建，历史对比）；性能重跑：2026-12-23 在候选 `main @ 6aa850b6` 隔离环境真实重跑并更新正式报告；
  - 安全：2026-12-18 已真实执行 SonarQube SAST 与 OWASP ZAP DAST（见第 5 节）。
- **测试环境**：Windows 11；Python 3.14、Node 24、Microsoft Edge（Playwright headless）/ Chrome 159.0.8154.113（2026-12-23 性能重跑；历史基线为 Chrome 158）+ Lighthouse 13.7.0；所有用例使用隔离 SQLite、模型副本、数据集副本与独立端口，不读写开发目录库与正式模型产物。

## 2. 测试方法与范围边界

- 功能测试使用隔离后端 + 生产/预览前端驱动 Edge 浏览器执行，按用例逐条记录实际输出、截图与耗时；补充套件与总套件均提供一键脚本。
- 性能测试使用 Locust（服务端负载/压力）、隔离并发脚本（同文件导入、同账号批量、多账号隔离）与 Lighthouse（前端三页两预设）、真实浏览器完整内容与交互计时；正式服务端/前端性能结果已于 2026-12-23 在候选 `main @ 6aa850b6` 隔离环境真实重跑并更新报告。
- 安全测试按课程要求包含 SonarQube SAST 与 OWASP ZAP DAST，已于 2026-12-18 在本地真实执行并产出报告、截图、provenance 与整改台账（`system_test/security/`）；2026-12-23 用相同工具与参数对同一提交重扫，补录 SonarQube 48 条全量明细与 2 张重扫截图（见第 5 节）；2026-12-23 负责人荀浩确认按原则 A 将 53 条安全发现收口为 accepted-exception（未修改产品代码、无 fixed）。
- 不纳入本轮范围（负责人确认，2026-12-23）：真实 DeepSeek 外部调用、真实 GitHub 网络限流与真实作者协作、VS Code 扩展宿主/VSIX 安装交互；真实用户走查（A11-6，课程考核未要求真实用户走查，可用性/界面已由自动化验收 AC-U-01～AC-U-05（桌面页面、窄屏、空状态与失败恢复、键盘可达性、文档中心）与功能测试覆盖）与移动端专项人工走查；真实 LAN 四客户端性能测试（保留本机回环重跑事实：单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条；未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险）。

## 3. 功能测试结果

### 3.1 总功能测试套件（FT-01～FT-45）

- 用例总数：**45**；通过 **45**；失败 **0**；通过率 **100%**。
- 分类：功能点测试 27（27 通过）、功能组合测试 1（1 通过）、业务流测试 4（4 通过）、场景测试 4（4 通过）、异常处理及容错性测试 9（9 通过）。
- 首轮发现并修复缺陷 **DEF-FT-01**（对应 `docs/缺陷记录.md` D-006）：单条预测缺少入模字段返回 `HTTP 503 FEATURES_INVALID`，已修复为 `HTTP 422 INPUT_SCHEMA_MISMATCH` 并保留字段定位；FT-35 / FT-36 / FT-43 及全量 45 条复测通过。
- 覆盖：普通用户/管理员账户与角色隔离、公开文档与算法库、项目登记与本地真实 Git 分支分析、提交解释、CSV 异步导入/明细/导出/质量评价/清洗、训练实验与模型登记、缺陷预测（单条/批量/无标签/冻结分区/评估/归因）、模型目录与共享、多账户隔离、网络故障恢复、PR 只读预览与个人审查工作单。
- 证据：`system_test/functional/功能测试用例.xlsx`、`功能测试报告.md`、`results/results.json`、`evidence/screenshots/`（20 张）；提示词说明见 `system_test/prompts/functional_suite_01.md`（2026-12-23 事后重构补写，非原始原文；原始提示词未归档的 AI-R2 缺口如实保留）。

### 3.2 功能补充测试（FS-01～FS-13）

- 用例总数：**13**；通过 **13**；失败 **0**；反向用例 9/13（**69.2%**）；重点用例 7 条；与 FT 合并反向用例 28/58（48.3%，不低于 30%）。
- 分类：功能点测试 5、异常处理及容错性测试 6、业务流测试 2。
- 补充覆盖：数据版本 20 个名额边界、训练切分与受控参数/并发配额、预测阈值 0/1 边界、无标签 CSV 边界与 20000 行上限、管理训练工作台与取消重试、模型停用历史与禁止静默替换、GitHub Check 发布边界、管理员多项目报告/模型详情、DeepSeek 密钥管理与 AI 修复建议（本地 MockTransport）、离线分析包与篡改拒绝。
- 证据：`system_test/functional_supplement/功能测试补充用例.xlsx`、`results/results.json`、`coverage_matrix.md`、`docs/evidence/functional-supplement-tests/`（8 张截图）。

### 3.3 缺陷记录（功能）

- 总功能套件发现 1 项（DEF-FT-01 / D-006），已修复并复测通过；
- 补充套件执行未发现新增产品缺陷；
- 公共缺陷台账 `docs/缺陷记录.md` 记录 6 条功能/运行缺陷（D-001、D-002、D-003、D-005、D-006、D-007，状态均为已修复/已加固）；`system_test/bug_list.xlsx` 共 8 条（上述 6 条 + 性能缺陷 PERF-DEF-01、PERF-DEF-02），含课程严重级别、复现步骤、预期/实际结果、截图/证据、回归验证、字段来源列与“说明”工作表，8 条缺陷的真实证据截图已补采到 `system_test/bug_screenshots/` 并填入 L2–L9。

## 4. 性能测试结果

> 本轮性能结果以 2026-12-23 在候选 `main @ 6aa850b6`（`6aa850b6eeee1f24862695051ab30fcd0b557ac4`）隔离环境真实重跑为准，正式报告 `system_test/performance/reports/` 已更新绑定；2026-12-08 基线 `02d4ac8` 与 2026-12-17 复核仅作历史对比。

### 4.1 服务端负载测试（10 并发 × 10 分钟）

| 指标 | 结果 |
|---|---|
| 正式负载 10 分钟 | 5,356 请求、8.94 req/s、总 P95 265.2 ms / P99 341.9 ms、错误率 0 |
| 单条预测 `POST /api/v1/user/prediction-batches/single` | 3,694 样本，平均 130.94 ms，P95 282.46 ms，P99 363.25 ms，错误率 0% |
| 结果页 `GET /api/v1/user/prediction-batches/{batchId}` | 1,113 样本，平均 60.59 ms，P95 147.37 ms，P99 210.95 ms，错误率 0% |
| 历史列表 `GET /api/v1/user/prediction-batches` | 549 样本，平均 50.71 ms，P95 122.14 ms，P99 165.77 ms，错误率 0% |
| 资源占用 | 进程 CPU 平均 52.71%、峰值 129.60%；RSS 平均 355.6 MiB、峰值 429.0 MiB；主机 CPU 平均 26.51%、峰值 91.5%；主机内存平均 76.02%、峰值 83.8% |
| 历史对比（2026-12-08 `02d4ac8`） | 4,850 请求、8.09 req/s、总 P95 587 ms、单条 P95 691 ms；本轮吞吐与延迟改善，但 RSS 峰值 429.0 MiB 高于旧记录 240 MiB，列为需关注项 |

### 4.2 压力测试（5→50 并发，每档 2 分钟）

- 8 档全部完成，未触发连续两档停止判据（`stoppedAtUsers: null`）；全程无 5xx、错误率 0。吞吐由 4.51 req/s（5 并发）升至 20.52 req/s（50 并发），单条 P95 由 220.31 ms 升至 2,023.84 ms（仍低于 5 秒停止阈值）；50 并发时进程 CPU 平均 201.83%、RSS 峰值 180.5 MiB，20/30/50 档单条 P99 出现 5,002.53 / 3,347.04 / 3,888.11 ms 尾延迟尖峰。
- 撤压回 5 并发 2 分钟：542 样本、4.57 req/s、单条 P95 178.54 ms、P99 226.93 ms、错误率 0。
- 历史对比：2026-12-08 基线在 15 并发出现拐点、25 档触发停止（20/25 档 P95 6.51/7.88 s）；本轮未复现旧拐点与停止。
- 性能缺陷 **PERF-DEF-01**（并发升高吞吐反降/尾延迟超 5 秒）与 **PERF-DEF-02**（v2 模型单条预测每次重算训练分区基线导致 P95 约 4.5 秒）已于 2026-12-09 修复并实测：10/20 并发吞吐 9.10/16.31 req/s，错误率 0；v2 八模型各 200 次单条预测 P95 103.57–422.88 ms（全部 ≤2,000 ms，失败 0）；模型分数最大绝对误差 1.11e-16（双精度噪声）。2026-12-17 已核验补测文件一致；2026-12-23 重跑再次验证（见 4.4）。

### 4.3 瞬时并发与异步导入

- 8 个同文件导入全部 202，复用 1 个任务（7 次复用），终态全部 `completed`；同账号 20 次单条预测全部 201、20 个不同批次、无重复、每批 1 条、模型身份一致；4 个账号 20 批次全部 201、无跨账号读取（本人 200、他人 404）。
- 异步导入（4 账户 × 2 轮，产品全局上限 4）：8 个任务全部 202→`completed`、每任务 1,853 行；受理平均 150.48 ms、P95 273.17 ms；到终态平均 2,028.27 ms、P95 3,360.92 ms；轮次墙钟 5,553.45 / 4,679.67 ms；错误 0。与历史基线（2026-12-08 `02d4ac8`：受理 P95 219 ms、终态 P95 1,840 ms）相比终态耗时升高，作为需关注项记录（全部完成、无错误）。

### 4.4 NFR-01 单模型与列表就绪

- 2026-12-23 重跑：17 个 ready 模型（9 个 `openstack-six-v1` + 8 个 `kamei14-git-v2`）各 200 次共 3,400 请求，失败 0、**17/17 通过**，P95 64.22–195.22 ms（六字段 9 模型 64.22–133.87 ms；v2 8 模型 66.43–195.22 ms，全部 ≤2 秒）；冷启动单列：常规模型 37.14–281.03 ms，`深度 · MLP · kamei14-git-v2` 首次冷启动 8,114.62 ms（预热后 P95 71.30 ms）。
- 历史：2026-12-08 基线 v2 8 模型各 20 次 P95 4,652–5,625 ms（`PERF-DEF-02` 阻塞）；PR #141 修复后 2026-12-17 核验 v2 8 模型各 200 次 P95 103.57–422.88 ms，8/8 通过、失败 0（证据在仓库 `docs/evidence/fix-nfr01-single-prediction-latency/` 与 `docs/evidence/optimize-mobile-lcp-performance/performance-followup/verification.json`）；2026-12-23 重跑未复现旧问题。
- 1,853 条列表：单客户端 230.58 ms（四页 81.05 / 52.69 / 58.30 / 31.85 ms），1,853 条唯一、批次/模型身份稳定；4 回环客户端墙钟 1,720.05 ms、最大 540.96 ms、平均 523.08 ms，全部完整取回；`/api/review-batch` 未登录 401（8.43 ms，管理员专用兼容入口）。真实 LAN 四客户端与两视口不纳入本轮范围（负责人确认，2026-12-23），保留本机回环重跑事实（单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条），未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险。
- 解释耗时（30 次/模型，进程内）：逻辑回归 · 六字段 推理 P95 0.50 ms、解释 P95 1.81 ms、带解释保存 P95 31.42 ms、无解释保存 P95 24.51 ms、平均开销 6.12 ms；FT-Transformer · openstack-six-v1 对应为 0.76 / 4.49 / 73.11 / 22.96 ms、平均开销 18.20 ms（较历史基线约 41–44 ms 下降）。单并发无排队；失败 0。

### 4.5 前端性能测试

- 2026-12-23 在候选 `6aa850b6` 干净临时环境（仅 `prepare_environment.py` + `provision.py`，未运行 `import_load`/`burst`）中重跑（Lighthouse 13.7.0，单次测量；移动模拟 4G/4×CPU，桌面 1440×900/10 Mbps）：
  - 移动 LCP：登录 **1,609.38 ms**、数据 **2,258.63 ms**、结果 **2,518.06 ms**（结果页单次测量略高于 2.5 s 门槛约 18 ms，需关注并建议多次复测确认）；
  - 桌面 LCP：登录 **262.86 ms**、数据 **629.66 ms**、结果 **617.11 ms**（均低于 2.5 s）；
  - CLS 全部为 0；移动 TBT 172.5 / 410.42 / 206 ms（桌面 0 ms）；移动 FCP 1,609.38 / 928.31 / 926.03 ms；桌面 FCP 262.86 / 264.33 / 260.05 ms；得分 0.97 / 0.89 / 0.94（移动）、1.00 / 1.00 / 1.00（桌面）；
  - `contentCheck` 三页全部通过：登录 3 项标记、数据页 12 项标记、结果页 50 行分页完整（`1–50 / 1,853`）。
- 交互耗时（真实浏览器，3 次，生产构建）：上传确认中位 50 ms（50/53/47 ms），确认到导入完成可见中位 2,052 ms（2,086/2,052/2,000 ms）；开始预测中位 668 ms（887/640/668 ms），到结果页记录可见中位 784 ms（996/784/774 ms）。
- 历史对比：2026-12-08 基线移动 LCP 2,671 / 4,812 / 4,119 ms（均超标）、桌面 579 / 1,125 / 935 ms；2026-12-17 旧构建优化复核（3 次 Lighthouse 中位数）移动 LCP 登录 933.89 ms、数据 2,254.12 ms、结果 2,392.30 ms（均低于 2,500 ms），桌面 259.15 / 612.20 / 637.11 ms，CLS 全 0；复核证据保留在仓库 `docs/evidence/optimize-mobile-lcp-performance-recheck/`（未打包）。2026-12-22 已在 `system_test/performance/traces/` 生成 6 份 CDP trace（`[AI生成]`），并在 `system_test/performance/results/frontend/` 保留 6 张 `devtools-performance-*.png` 面板截图（基于 2026-12-22 旧构建 trace，不替换 2026-12-23 正式报告 Lighthouse 数字）。
- 证据：`system_test/performance/results/`、`system_test/performance/reports/`（服务端/前端 HTML + PDF、Excel、11 张图表、`analysis.md`）。

## 5. 安全测试结论

- **SonarQube 静态扫描（SAST）**：2026-12-18 使用 SonarQube Community Build 26.12 对 `backend` 与 `frontend/src`（SCM revision `6aa850b6`，820 个源文件）执行真实扫描；Quality Gate **Passed**（MQR）。48 条问题（BLOCKER 1 / CRITICAL 11 / MAJOR 33 / MINOR 3；BUG 7 / VULNERABILITY 7 / CODE_SMELL 34；MQR 维度 Security 7 / Reliability 40 / Maintainability 21）、7h 51min effort、Coverage 0.0%（未导入单测覆盖率报告）、Duplicated Lines Density 0.8%。2026-12-23 用相同 SonarQube Community Build 26.12.0.136340 + SonarScanner 7.1.0.4889、相同排除规则对同一提交 `6aa850b6` 重扫，经 `/api/issues/search` 导出 **48 条全量明细**（`system_test/security/sonarqube-issues-full.json/.md`、脱敏元数据 `sonarqube-rescan-20261223-metadata.json`；重扫日志索引 900 个文件——427 Python + 402 前端等，旧记录 820 个源文件为旧扫描口径），总数、severity、type、MQR 维度与工时与旧报告口径逐项一致；旧 PDF 中遮挡的第 4 条行号确认为 `deepjit.py:246`；旧 PDF 筛选栏 `Blocker 1 / High 12 / Medium 37 / Low 8 / Info 0`（合计 58）在逐条 API 数据中未复现，以逐条导出数据为准并如实注明。旧 2026-12-18 报告 `system_test/security/sonarqube-report.pdf` 与 2 张原始截图保留；仓库侧截图与 `provenance.json` 位于分支 `test/course-evidence-dec18@09c15094` 的 `docs/evidence/security/sonarqube/`（未随包打包）；9 张安全证据截图（SonarQube 4 张：原始 2 张 + 重扫 2 张；ZAP 5 张）已导出到 `system_test/security/screenshots/`；48 条逐条分级整理见 `system_test/security/安全问题分级与处置.md/.xlsx`（`[AI生成]` 底稿，已人工审核；2026-12-23 经负责人荀浩确认按原则 A 将 48 条 SonarQube 与 5 条 ZAP 共 53 条发现统一收口为 accepted-exception〔已接受例外〕并逐条填写例外理由，保留修复建议；未修改产品代码、无 fixed）。
- **OWASP ZAP 动态扫描（DAST）**：2026-12-18 使用 OWASP ZAP 2.17.1 对本地运行的 `http://127.0.0.1:4173` 前端与 `http://127.0.0.1:8000` 后端执行爬取与被动/主动扫描（主动扫描设 90 秒上限后停止）。报告共 5 条告警：Medium 2 条（Content Security Policy Header Not Set ×1、Missing Anti-clickjacking Header ×1）、Low 1 条（X-Content-Type-Options Header Missing ×1）、Informational 2 条（Suspicious Comments ×1、Modern Web Application ×1），全部来自被动扫描（报告按类型汇总表自身计数异常：行合计 16、XCTO 6，以 `Alert Counts by Risk and Confidence` 与 `Alerts` 章节的 5 条为准）。报告 `system_test/security/zap-report.html`；仓库侧 5 张截图与 `provenance.json` 位于分支 `test/course-evidence-dec18@09c15094` 的 `docs/evidence/security/zap/`（未随包打包）。
- 整改台账 `system_test/security/remediation-ledger.json` 已登记 **53 条**发现：5 条 ZAP 发现（一般 2、提示 3）与 48 条 SonarQube 发现（`sonar-001`～`sonar-048`，按课程四级：阻断 1、严重 11、一般 33、提示 3），2026-12-23 经负责人荀浩确认全部由 open 收口为 accepted-exception（已接受例外），阻断/严重/一般条目均带修复说明（remediation）并逐条补充例外理由（exception_reason），保留后续修复建议；本轮未修改产品代码、未复扫，无 fixed（后续有修复与复验证据后再改 `fixed`）。
- 离线核验：`verify_security_evidence.py` 在含仓库 `docs/evidence/security/`（分支 `test/course-evidence-dec18@09c15094`）的工作区输出 `sonarqube: verified`、`zap: verified`、`ready: true`，退出码 0；核验依赖该目录的 `provenance.json` 与截图，交付包内单独运行因缺该目录会显示未核实。
- **业务安全场景**（功能/验收用例已覆盖部分）：管理员接口登录要求与角色隔离（FT-05）、普通用户/管理员互不冒充（FT-04/FT-05）、账户数据隔离与越权访问拒绝（FT-32、AC-D-04：他人版本 403、批次 404）、非法/缺字段/超大输入整批拒绝且不保存半成品（FT-35～FT-39、FS-04）、DeepSeek 密钥脱敏与跨账户隔离（FS-10）、GitHub Check 发布默认关闭与所有者确认（FS-08）。
- **结论**：SonarQube SAST 与 OWASP ZAP DAST 均已真实执行并产出可核验报告与证据；ZAP 发现 2 类中危（CSP 与防点击劫持响应头缺失）及低危/提示项，已登记整改台账；SonarQube 质量门禁通过但仍存在中高危代码问题，48 条已于 2026-12-23 重扫导出全量明细并逐条分级（已给出修复说明/建议）；2026-12-23 经负责人荀浩确认 53 条发现全部按 accepted-exception 收口（逐条填写例外理由，保留修复建议，未修改产品代码、无 fixed）。

## 6. Bug 汇总

| 编号 | 标题 | 严重级别/优先级 | 状态 | 证据 |
|---|---|---|---|---|
| D-001 | 既有模型 pickle 引用已删除符号 | 高 | 已修复 | `docs/缺陷记录.md` |
| D-002 | 方法依赖未安装时 `environment()` 未归类异常 | 中 | 已修复 | `docs/缺陷记录.md` |
| D-003 | 加速设备产物本机不可加载（同类风险，未实际发生） | 中 | 已加固 | `docs/缺陷记录.md` |
| D-005 | PR 批量分析在模型不可用时静默替换 | 中 | 已修复 | `docs/缺陷记录.md` |
| D-006 / DEF-FT-01 | 预测特征输入错误返回 503 `FEATURES_INVALID` | 一般 | 已修复并复测通过 | `system_test/functional/defects.md`、`docs/缺陷记录.md` |
| D-007 | 预测保存时把推理失败包装为 422 | 一般 | 已修复 | `docs/缺陷记录.md` |
| PERF-DEF-01 | 并发升高后单条预测吞吐反降、尾延迟超 5 秒 | 严重 | 已修复（荀浩已复核，2026-12-22） | `system_test/performance/defects.md` |
| PERF-DEF-02 | v2 单条预测每次重算训练分区基线 | 严重 | 已修复（荀浩已复核，2026-12-22） | `system_test/performance/defects.md` |

## 7. 遗留问题与限制

| 类别 | 问题 | 状态/处理 |
|---|---|---|
| 安全测试 | SonarQube 48 条问题（BLOCKER 1 / CRITICAL 11 / MAJOR 33 / MINOR 3；MQR Security 7 / Reliability 40 / Maintainability 21；2026-12-23 同参数重扫已导出全量明细并逐条分级）与 ZAP 5 条告警（台账分级一般 2/提示 3），53 条均已按 accepted-exception 收口（荀浩，2026-12-23） | 报告与证据已完成并核验；53 条例外理由与修复建议见整改台账与安全问题分级与处置.md/.xlsx（未修改产品代码，无 fixed；盘点脚本 security_authenticity_review 仍按固定口径记 pending-signature） |
| 性能报告 | 正式服务端/前端性能报告已于 2026-12-23 在候选 `6aa850b6` 重跑并更新绑定（present）；需关注：结果页移动单次 LCP 2,518.06 ms 略高于 2.5 s（约 18 ms）、服务进程 RSS 峰值 429.0 MiB、异步导入终态 P95 3,360.92 ms 较旧基线升高 | 建议多次复测确认移动结果页稳定性；其余指标与 2026-12-08 历史基线 `02d4ac8`、2026-12-17 复核对比见第 4 节 |
| 前端性能 | 6 份 CDP trace 在 `performance/traces/`（2026-12-22），DevTools Performance 面板截图在 `performance/results/frontend/devtools-performance-*.png`（2026-12-22，不替换 2026-12-23 正式报告数字）；真实 LAN 四客户端 + 两视口不纳入本轮范围（负责人确认，2026-12-23），保留本机回环重跑事实（单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条），未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险 | 不纳入本轮范围（负责人确认，2026-12-23） |
| 功能测试 | #161 原功能测试用例表缺少原始提示词归档（已补来源列与重点列） | 原始提示词未归档（AI-R2 缺口如实保留）；已补写事后重构说明见 `system_test/prompts/functional_suite_01.md`（非原始原文） |
| 缺陷闭环 | PERF-DEF-01/02 已由荀浩复核确认（2026-12-22），截图已补采并填入 `bug_list.xlsx` L2–L9 | 已闭环 |
| 用户走查 | 真实用户走查（A11-6）不纳入本轮范围（负责人确认，2026-12-23）；课程考核未要求真实用户走查，可用性/界面已由自动化验收 AC-U-01～AC-U-05（桌面页面、窄屏、空状态与失败恢复、键盘可达性、文档中心）与功能测试覆盖；盘点中 `real_user_walkthrough` 的 present 为演示走查文件名误匹配，不作为真实用户走查证据 | 不纳入本轮范围，不再列为未完成遗留或整改要求 |
| 文档 | 本报告已定稿并签署；性能报告与前后端联调截图/网络记录均已完成 2026-12-23 候选 `6aa850b6` 重跑并绑定（present），26 项交付物全部 present | —（版本绑定已闭环） |

## 8. 结论与建议

- **功能测试**：FT 45/45 + FS 13/13 全部通过，功能点/组合/业务流/场景/异常五类覆盖完整，首轮发现的 DEF-FT-01 已修复复测通过；功能测试结论为**通过**。
- **性能测试**：服务端负载、压力、瞬时并发三类与前端 Lighthouse/交互测试已于 2026-12-23 在候选 `main @ 6aa850b6` 隔离环境真实重跑并更新正式报告（present）：负载 5,356 请求 / 8.94 req/s / 总 P95 265.2 ms / 单条 P95 282.46 ms / 错误率 0；压力 5→50 全档完成、未触发停止判据（50 并发单条 P95 2,023.84 ms、撤压 5 并发 P95 178.54 ms）；NFR-01 17/17 通过（P95 64.22–195.22 ms，失败 0）；移动 LCP 登录 1,609.38 / 数据 2,258.63 / 结果 2,518.06 ms（结果页单次略高于 2.5 s 约 18 ms，需关注；12-17 复核三次中位 2,392.30 ms 达标，建议多次复测确认；桌面 262.86 / 629.66 / 617.11 ms，CLS 全 0，`contentCheck` 三页通过）；交互上传确认→完成中位 2,052 ms、开始预测→结果可见中位 784 ms；PERF-DEF-01/02 修复在重跑中未复现。需关注服务进程 RSS 峰值 429.0 MiB 与异步导入终态 P95 3,360.92 ms 较旧基线升高。性能结论为**主体通过**（正式报告已绑定当前候选）；6 份 CDP trace 与 DevTools Performance 面板截图保留（2026-12-22）；真实 LAN 四客户端性能测试不纳入本轮范围（负责人确认，2026-12-23），不作为待补项或整改要求。
- **安全测试**：SonarQube SAST 与 OWASP ZAP DAST 已于 2026-12-18 真实执行并核验（`verified`），Quality Gate Passed；ZAP 5 条告警（Medium 2、Low 1、Informational 2，全部来自被动扫描）与 SonarQube 48 条问题（2026-12-23 同参数重扫导出全量明细 `sonarqube-issues-full.json/.md` 并逐条分级：阻断 1、严重 11、一般 33、提示 3）均已给出修复说明/建议；2026-12-23 经负责人荀浩确认 53 条发现全部按 accepted-exception 收口（逐条填写例外理由，保留修复建议；未修改产品代码、无 fixed）；业务安全场景另有功能/验收用例覆盖。
- **综合结论**：功能测试通过、性能主体通过（正式报告已于 2026-12-23 在候选 `6aa850b6` 重跑并绑定）、安全扫描已完成并核验，53 条安全发现已按 accepted-exception 收口（荀浩，2026-12-23；未修改产品代码、无 fixed，修复建议保留）；系统测试整体结论为**通过**，安全修复建议与遗留事项见第 7 节。
- **证据索引**：
  - 功能：`system_test/functional/`、`system_test/functional_supplement/`、`docs/evidence/functional-supplement-tests/`
  - 性能：`system_test/performance/`（2026-12-23 重跑）、`system_test/performance/results/`、`system_test/performance/reports/`、`system_test/performance/traces/`；历史对比：`docs/evidence/sprint3-performance-20261208/`、`docs/evidence/optimize-mobile-lcp-performance-recheck/`、`docs/evidence/fix-nfr01-single-prediction-latency/`
  - 安全：`system_test/security/`、`system_test/security/安全问题分级与处置.md/.xlsx`、`system_test/security/sonarqube-issues-full.json/.md`、`system_test/security/sonarqube-rescan-20261223-metadata.json`、`system_test/security/screenshots/`、`docs/evidence/security/`（仓库维护源：`docs/evidence/security/sonarqube/`、`zap/`；`docs/evidence/security-evidence-archive-ledger/` 为历史脚手架）
  - 缺陷：`docs/缺陷记录.md`、`system_test/bug_list.xlsx`、`system_test/bug_screenshots/`

## 9. 签署

撰写人：荀浩　日期：2026-12-18

审核人：荀浩　日期：2026-12-18

修订：荀浩　日期：2026-12-22