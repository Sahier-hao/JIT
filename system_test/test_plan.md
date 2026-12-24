# JIT 系统测试计划（课程）

> 版本：v2.0（课程系统测试计划）｜基线：`main @ 6aa850b6`（2026-12-18）｜状态：定稿（2026-12-18；2026-12-22 按人工审核意见修订）
>
> 小组名称：厚积薄发
>
> 依据：《软件缺陷预测系统测试考核说明》第四章（系统测试）、`docs/当前产品.md`、`docs/产品需求文档.md`、`system_test/summary_report.md`、`system_test/performance/`、`system_test/security/`。测试资产与结果以下文所列随包文件及仓库 `docs/evidence/` 冻结证据为准。

## 一、测试目标与范围

### 1.1 测试目标

- 验证 JIT 缺陷预测与提交评审 Web 系统（React 前端 + FastAPI/SQLite 后端 + scikit-learn/PyTorch 模型推理）从登录、数据上传、缺陷预测、结果展示、历史查询到报告导出的端到端功能；
- 验证系统在预期负载、压力、瞬时并发与前端首屏/交互场景下的性能表现；
- 验证静态（SonarQube）与动态（OWASP ZAP）安全扫描结果及越权、未授权访问等业务安全场景；
- 按课程缺陷管理规范记录并跟踪缺陷至闭环；
- 为验收测试提供功能、性能与安全前置证据。

### 1.2 测试范围

| 类别 | 范围 | 对应资产 |
|---|---|---|
| 功能测试 | 登录注册、数据导入与质量评价、模型选择与身份固化、单条/批量预测、结果展示与导出、无标签 CSV、项目登记与分支分析、用户训练与模型登记、缺陷预测评估、模型目录与共享、多账户隔离、网络故障恢复、PR 只读预览与审查工作单 | FT-01～FT-45、FS-01～FS-13 |
| 服务端性能 | 负载（10 并发 × 10 分钟）、压力阶梯（5→50 并发）、瞬时并发与异步导入 | PERF-01～PERF-23 中的服务端项 |
| 前端性能 | 登录页、数据上传页、预测结果展示页的 Lighthouse（桌面/移动模拟）与真实浏览器交互耗时；Chrome DevTools Performance trace 与面板截图 | PERF-01～PERF-23 中的前端项 |
| 安全测试 | SonarQube SAST、OWASP ZAP DAST、业务安全场景（越权/未授权访问/恶意或异常输入） | 安全测试用例 9 项 |
| 缺陷管理 | 功能/运行缺陷与性能缺陷记录、严重级别、复现步骤、截图/证据与回归验证 | `system_test/bug_list.xlsx` |

**核心端到端链路**：登录 → 上传数据集 → 选择模型 → 批量预测 → 结果展示与重开 → 导出 CSV（对应验收用例 AC-F-01～AC-F-06）。

**不纳入本轮范围**：真实 DeepSeek 外部调用、真实 GitHub 网络限流与真实作者协作、VS Code 扩展宿主/VSIX 安装交互；真实用户走查（A11-6，不纳入本轮范围，负责人确认，2026-12-23；课程考核未要求真实用户走查，可用性/界面已由自动化验收 AC-U-01～AC-U-05（桌面页面、窄屏、空状态与失败恢复、键盘可达性、文档中心）与功能测试覆盖）；真实 LAN 四客户端性能测试（不纳入本轮范围，负责人确认，2026-12-23；保留本机回环重跑事实：单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条，未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险）。

## 二、测试环境与工具版本

| 项 | 内容 |
|---|---|
| 操作系统 | Windows 11 |
| 后端运行时 | Python 3.14；隔离 FastAPI（独立 SQLite、模型产物副本、数据集副本，不写默认开发库） |
| 前端运行时 | Node 24；React + TypeScript + Vite（生产构建 `vite preview`） |
| 浏览器 | Microsoft Edge（Playwright Chromium 通道）/ Chrome 159.0.8154.113（2026-12-23 性能重跑；历史基线 Chrome 158） |
| 单元测试 | pytest（后端）；Vitest 5.1.1（前端，v8 覆盖率） |
| 系统功能测试 | Node + Playwright 脚本（共享/补充套件，自动起停隔离后端与前端预览） |
| 性能测试 | Locust 2.48.0（服务端负载/压力）；并发脚本（瞬时并发/异步导入/NFR-01）；Lighthouse 13.7.0（前端三页两预设）；CDP trace 采集（`performance/traces/capture_trace_throttled.mjs`） |
| 安全测试 | SonarQube Community Build 26.12.0.136340（MQR 模式）＋ SonarScanner CLI 7.1.0.4889；OWASP ZAP 2.17.1 |
| 数据与模型 | 冻结数据集 `jit-current-v2-pooled-2022-01-01_2024-12-25`（9,041 条，3,056 正例）；冻结测试分区 1,358 条（471 正 / 887 负）；内置模型包恢复的 17 个模型（9 个六字段模型 + 8 个 `kamei14-git-v2` 模型） |
| 账号与数据隔离 | 一次性临时 SQLite/模型副本/数据集副本；测试账号为临时库内账号，不含真实用户数据 |

## 三、测试策略与资产汇总

### 3.1 分层策略

- **单元层**：针对 48 个核心函数及增量分支边界的快速单元测试，不挂 React 组件、不访问网络、不使用真实数据。
- **集成层**：对 199 个 OpenAPI 操作按正常、缺参、非法参数、边界、业务断言、并发或故障六类场景生成并执行 1194 个接口案例；核心链路另有前后端真实浏览器联调。
- **系统功能层**：隔离后端 + 生产/预览前端驱动 Edge 浏览器执行 FT/FS 套件，按用例逐条记录实际输出、截图与耗时，覆盖反向/异常与边界场景。
- **性能层**：服务端负载/压力/瞬时并发由 Locust 与隔离脚本执行；前端 Lighthouse 三页两预设、真实浏览器完整内容与交互计时、CDP trace。
- **安全层**：SonarQube 静态扫描与 OWASP ZAP 动态扫描，结果逐条映射为课程四级（阻断/严重/一般/提示），中高危给出修复说明或例外理由。
- **验收前置**：需求 → 验收标准 → 用例 → 证据 → 缺陷的追踪见 `acceptance_test/requirements_traceability.md`。

### 3.2 资产与实测结果汇总

| 测试层 | 规模 | 实测结果（2026-12-18 基线；性能为 2026-12-23 重跑） | 证据位置 |
|---|---|---|---|
| 单元测试 | 190 个测试函数（后端 137 + 前端 53；参数化展开 228 条：后端 175 + 前端 53）；来源：`[AI生成]` 189、`[AI生成-人工修改]` 1（#151 前端 `toCommit 保留未评分状态与原因`，2026-12-22 经负责人荀浩确认）、`[手写]` 0 | 后端 175/175、前端 53/53 通过；行覆盖 84.62% / 96.26%，分支覆盖 75.52% / 83.24% | `unit_test/coverage_report/`、`unit_test/tests/` |
| 集成测试 | 199 操作 × 6 场景 = 1194 案例 | 机器检查通过（六场景 199/199，高风险 162/162）；人工复核完成（荀浩，2026-12-18） | `integration_test/report.md`、`integration_test/review/` |
| 系统功能测试 | FT 45 条 + FS 13 条 = 58 条（反向用例 FS 9/13 = 69.2%，与 FT 合并 28/58 = 48.3%，不低于 30%）；重点用例已标注 | FT 45/45、FS 13/13 通过；FT 首轮缺陷 DEF-FT-01（D-006）已修复复测通过 | `system_test/functional/`、`system_test/functional_supplement/`、`system_test/test_cases.xlsx` |
| 服务端性能 | 负载、压力、瞬时并发三类（2026-12-23 在候选 `6aa850b6` 重跑） | 负载 10 并发 10 分钟 5,356 请求 / 8.94 req/s / 总 P95 265.2 ms / P99 341.9 ms / 单条 P95 282.46 ms / 错误率 0%（进程 CPU 平均 52.71%、RSS 峰值 429.0 MiB）；压力 5→50 全档完成、未触发停止判据（吞吐 4.51→20.52 req/s，50 并发单条 P95 2,023.84 ms、无 5xx，撤压 5 并发 P95 178.54 ms）；并发 8 次同文件导入复用 1 任务、20 次单条预测均 201、4 账号无跨账号读取；异步导入 8 个任务全部完成、每任务 1,853 行，受理 P95 273.17 ms、到终态 P95 3,360.92 ms（需关注） | `system_test/performance/results/`、`system_test/performance/reports/` |
| 前端性能 | 登录/数据/结果三页 × 桌面/移动两预设；Lighthouse 13.7.0；交互耗时（2026-12-23 在候选 `6aa850b6` 干净环境单次重跑） | 移动 LCP 1,609.38 / 2,258.63 / 2,518.06 ms（结果页单次略高于 2.5 s 约 18 ms，需关注；登录/数据低于 2,500 ms），桌面 262.86 / 629.66 / 617.11 ms，CLS 全 0，移动 TBT 172.5 / 410.42 / 206 ms，`contentCheck` 三页通过；交互：上传确认→完成可见中位 2,052 ms、开始批量预测→结果可见中位 784 ms；历史对比：2026-12-08 基线移动 2,671 / 4,812 / 4,119 ms；2026-12-17 复核移动中位 933.89 / 2,254.12 / 2,392.30 ms（证据在仓库） | `system_test/performance/results/frontend/`、`system_test/performance/reports/` |
| NFR-01 单模型与列表就绪 | 17 个 ready 模型（9 个 `openstack-six-v1` + 8 个 `kamei14-git-v2`）各 200 次；1,853 条列表 | 2026-12-23 重跑：17/17 通过、失败 0，P95 64.22–195.22 ms（六字段 64.22–133.87 ms、v2 66.43–195.22 ms，全部 ≤2 s）；冷启动 37.14–281.03 ms（MLP v2 首次 8,114.62 ms 单列、预热后 P95 71.30 ms）；列表单客户端 230.58 ms、4 回环客户端墙钟 1,720.05 ms（最大 540.96 ms）；解释平均开销 6.12 ms（逻辑回归六字段）/ 18.20 ms（FT-Transformer openstack） | `system_test/performance/results/nfr01/`（2026-12-23）；历史：`docs/evidence/fix-nfr01-single-prediction-latency/`、`docs/evidence/sprint3-performance-20261208/` |
| 安全测试 | SonarQube SAST + OWASP ZAP DAST，共 9 条安全测试用例 | SonarQube：Quality Gate Passed（MQR），48 条问题（BLOCKER 1 / CRITICAL 11 / MAJOR 33 / MINOR 3；BUG 7 / VULNERABILITY 7 / CODE_SMELL 34；MQR Security 7 / Reliability 40 / Maintainability 21），Coverage 0.0%、Duplication 0.8%；2026-12-23 同工具同参数重扫导出 48 条全量明细（`sonarqube-issues-full.json/.md`、脱敏元数据），计数与旧报告逐项一致，旧 PDF 第 4 条行号确认为 deepjit.py:246；48 条已逐条分级（阻断 1、严重 11、一般 33、提示 3）并给出修复说明/建议。ZAP：2.17.1，5 条告警（Medium 2、Low 1、Informational 2，各 1 实例，全部被动扫描）；整改台账 53 条（5 条 ZAP + 48 条 SonarQube）2026-12-23 已按 accepted-exception 收口（荀浩确认，保留修复建议，未改产品代码、无 fixed） | `system_test/security/`、`system_test/security/screenshots/`（9 张） |
| 缺陷管理 | 8 条（D-001、D-002、D-003、D-005、D-006、D-007 + PERF-DEF-01、PERF-DEF-02） | 6 条功能/运行缺陷已修复/已加固；2 条性能缺陷已修复并由荀浩复核（2026-12-22）；8 条真实证据截图已补采到 `system_test/bug_screenshots/` 并填入 L2–L9 | `system_test/bug_list.xlsx`（含“说明”工作表）、`docs/缺陷记录.md` |
| 验收前置 | 24 条验收用例 | 23 通过 / 1 不通过（AC-DOC-04：26 项 present 26 / historical 0；人工事项 9 项 present 7 / pending-signature 1 / missing 1） | `acceptance_test/execution_records/verification.json` |

### 3.3 执行方式

- 测试运行均使用隔离后端、一次性临时 SQLite/模型副本/数据集副本与独立端口，不读写默认开发库与正式模型产物；脚本在结束后停止本次启动的进程并清理临时环境。
- 系统功能与验收测试命令（仓库根目录执行，维护源在仓库对应目录）：

```powershell
# 系统功能主套件 FT-01～FT-45（隔离服务自动起停）
node system_test/functional/scripts/run_functional.mjs
# 功能补充套件核心部分与离线预览/篡改包检查
node system_test/functional_supplement/scripts/run_core.mjs
node system_test/functional_supplement/scripts/run_preview.mjs
# 验收测试（含 Playwright 浏览器验收 19 条等）
node acceptance_test/scripts/run_acceptance.mjs --skip-build
```

## 四、人员分工与进度

### 4.1 人员分工

| 角色 | 姓名 | 职责 |
|---|---|---|
| 测试负责人 / 用例设计 | 荀浩 | 确认测试范围、策略、阈值口径与最终结论，组织测试执行 |
| 测试执行 | 荀浩 | 执行功能、性能、安全与验收测试，维护执行记录与证据 |
| 报告撰写 | 荀浩 | 撰写系统测试计划、系统测试总结报告与验收文档 |
| 审核 / 复核 | 荀浩 | 按 AI-R3/AI-R4 复核核心断言与来源标注并签署；#151 来源确认（2026-12-22） |

> 其余组员分工以 `docs/团队分工.md` 为准；本计划与凭证不代签其他成员姓名。

### 4.2 进度安排与状态

| 阶段 | 内容 | 时间 | 状态 |
|---|---|---|---|
| 1 | 系统功能主套件 FT-01～FT-45（45/45 通过）与补充套件 FS-01～FS-13（13/13 通过） | 2026-12-16（基线 `main 4153caf6`） | 已完成 |
| 2 | 性能基线：服务端负载/压力/瞬时并发、NFR-01、前端 Lighthouse（2026-12-08 `02d4ac8`） | 2026-12-08 至 2026-12-10 | 已完成（历史基线，保留作对比） |
| 3 | 移动端首屏优化复核（2026-12-17，旧构建，移动三次中位 LCP 均低于 2.5 s） | 2026-12-17 | 已完成（历史复核，证据保留在仓库；正式报告由 2026-12-23 重跑更新） |
| 4 | SonarQube SAST 与 OWASP ZAP DAST 真实扫描、报告与 provenance | 2026-12-18 | 已完成（2026-12-23 整改/例外处置完成：53 条 accepted-exception，荀浩确认） |
| 5 | 安全分级与处置底稿、Bug 清单字段补全与截图、DevTools trace 与面板截图、提示词归档 | 2026-12-22 | 已完成（见 `security/安全问题分级与处置.md/.xlsx`、`bug_list.xlsx`、`performance/traces/`、`performance/results/frontend/devtools-performance-*.png`） |
| 6 | 系统测试总结报告定稿与签署、验收测试定稿重跑（`main @ 6aa850b6`） | 2026-12-18；2026-12-22 按人工审核意见修订 | 已完成 |
| 7 | SonarQube 同参数重扫导出 48 条全量明细，逐条补录分级、台账与安全证据 | 2026-12-23 | 已完成（见 `security/sonarqube-issues-full.md/.json`、`安全问题分级与处置.md/.xlsx`、`remediation-ledger.json` 53 条） |
| 8 | 性能重跑与报告更新（服务端/前端，候选 `main @ 6aa850b6`） | 2026-12-23 | 已完成（正式报告绑定 `6aa850b6`，present；结果见 `performance/results/`、`performance/reports/`） |
| 9 | 安全发现整改/例外处置收口（53 条，原则 A 不修改产品代码）与提示词归档 | 2026-12-23 | 已完成（53 条全部 accepted-exception，荀浩确认，无 fixed；见 `security/安全问题分级与处置.md/.xlsx`、`remediation-ledger.json`、`prompts/security_remediation_01.md`） |

## 五、风险与应对

| 编号 | 风险 / 缺口 | 影响 | 应对 |
|---|---|---|---|
| R-01 | 真实 LAN 四客户端加载 1,853 条列表（不纳入本轮范围，负责人确认，2026-12-23） | 保留本机回环重跑事实：单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条；未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险 | 不纳入本轮范围（负责人确认，2026-12-23），不作为风险项或整改要求 |
| R-02 | 真实用户走查（A11-6，不纳入本轮范围，负责人确认，2026-12-23） | 课程考核未要求真实用户走查；可用性/界面已由自动化验收 AC-U-01～AC-U-05（桌面页面、窄屏、空状态与失败恢复、键盘可达性、文档中心）与功能测试覆盖；盘点中 `real_user_walkthrough` 的 present 为演示走查文件名误匹配，不作为真实用户走查证据 | 不纳入本轮范围（负责人确认，2026-12-23），不再列为未完成遗留或整改要求 |
| R-03 | FT-01～FT-45 原始提示词未归档（AI-R2 缺口如实保留） | 来源追溯不完整 | 已补写事后重构说明 `system_test/prompts/functional_suite_01.md`（2026-12-23，非原始原文）；在 `summary_report.md` 第 7 节与提示词索引如实记录，不补造历史提示词原文 |
| R-04 | SonarQube 48 条问题中高危整改未闭环（2026-12-23 同参数重扫已导出 48 条全量明细并逐条分级；2026-12-23 经负责人荀浩确认按原则 A 全部收口为 accepted-exception，未修改产品代码） | 阻断 1、严重 11、一般 33、提示 3 共 48 条已记录例外理由，修复建议保留待后续版本实施 | 按 `安全问题分级与处置.md` 第 3.2 节保留修复说明与复验路径；后续版本修复并复扫取得真实证据后再改 `fixed` |
| R-05 | ZAP 5 条告警（Medium 2、Low 1、Informational 2）与 SonarQube 48 条发现已按 accepted-exception 收口（荀浩，2026-12-23） | 本地回环演示与代码风格/非安全上下文例外已确认，修复建议保留 | 后续版本按台账 remediation 实施修复与复验后更新状态（无复验证据不标 `fixed`） |
| R-06 | PERF-DEF-01/02 已修复；人工复核已确认（荀浩，2026-12-22） | 已闭环 | Bug 截图已补采，复现步骤已人工验证确认 |
| R-07 | 历史交付物版本绑定 | 已闭环：26 项交付物全部 present（前后端联调截图/网络记录与性能报告 2026-12-23 在候选 `6aa850b6` 重跑绑定；验收执行记录 2026-12-18 绑定） | —（无需进一步处理） |
| R-08 | 最终候选版本尚未由组员确认（SCOPE-01） | 证据绑定提交可能与最终候选不一致 | 当前定稿绑定 `main @ 6aa850b6`（PR #158–#168 已合并）；若更换候选需重跑并重新打包 |
| R-09 | 模型测试集 Accuracy 72.90%，低于课程举例的 80% | 可能被质疑预测准确性 | 按 MET-01 口径说明：PRD 未设 accuracy 硬门槛，采用冻结分区指标与 `jit-release-v1` 发布资格（`qualified=true`，宏平均 Popt 0.9077 高于时间 0.5955 / 随机 0.4993）；若评委坚持 80% 门槛则如实承认未达标 |
| R-10 | ZAP 主动扫描设 90 秒上限后停止；SonarQube Community Build 不扫 SQL 注入/XSS | 动态扫描覆盖有限 | 在报告与答辩中如实说明扫描范围与限制，不把被动扫描结果描述为主动扫描成果 |

## 六、缺陷管理规范

- 缺陷统一登记在 `system_test/bug_list.xlsx` 的“Bug清单”工作表（含“说明”工作表记录映射规则与口径），字段包括：Bug ID、标题、课程严重级别（致命/严重/一般/轻微）、复现步骤、预期结果、实际结果、截图/证据、回归验证、状态、来源标注。
- 严重级别映射：原“高”→ 严重、原“中”→ 一般、原“一般”→ 轻微、性能原“严重”→ 严重；未使用“致命”。D-004 原始记录已查明位于未合并本地分支 `codex/sprint3-verification-closeout` 的提交 `c2f55f32`（2026-11-26，`docs/缺陷记录.md:10,12-20`，内容为“浏览器验收用例完成后 Playwright 进程不退出，当前轮 JSON reporter 缺失”），该分支未合入 `main`，主线随后新增 D-005；不补造 D-004 行，分支未合并的具体原因无文字说明、不推断。
- 状态口径：新建 → 处理中 → 已修复（关联提交/证据）→ 已复核/已关闭；`PERF-DEF-01/02` 已由荀浩复核（2026-12-22）并关闭。
- Bug 截图必须为人工采集的真实证据（`system_test/bug_screenshots/`）；复现步骤需人工按步骤验证确认；未复跑项注明证据来源，不把已有证据摘录写成新执行结果。
- 公共缺陷台账 `docs/缺陷记录.md` 与 `system_test/functional/defects.md`、`system_test/performance/defects.md` 为仓库维护源。

## 七、交付物清单

| 交付物 | 交付包路径 | 说明 |
|---|---|---|
| 系统测试计划 | `system_test/test_plan.md` | 本文件 |
| 系统测试用例文档 | `system_test/test_cases.xlsx` | 8 个工作表：功能测试用例 45、统计与说明、缺陷记录、测试分类说明、证据索引、补充用例 13、性能测试用例 23、安全测试用例 9（含来源标注） |
| 功能测试执行记录 | `system_test/functional/`、`system_test/functional_supplement/` | 用例表、报告、results、截图（20 + 8 张） |
| Bug 清单 | `system_test/bug_list.xlsx`、`system_test/bug_screenshots/` | 8 条缺陷与 8 张真实证据截图 |
| SonarQube 静态扫描报告 | `system_test/security/sonarqube-report.pdf`、`system_test/security/sonarqube-issues-full.json/.md`、`system_test/security/sonarqube-rescan-20261223-metadata.json`、`system_test/security/screenshots/` | PDF 报告（2026-12-18 原始）；2026-12-23 同参数重扫 48 条全量明细与脱敏元数据；截图共 4 张（连同 ZAP 共 9 张）；provenance 在仓库 `docs/evidence/security/sonarqube/` |
| OWASP ZAP 动态扫描报告 | `system_test/security/zap-report.html`、`system_test/security/2026-12-18-ZAP-Report-/`、`system_test/security/screenshots/` | HTML 报告与资源目录；截图 5 张；provenance 在仓库 `docs/evidence/security/zap/` |
| 安全分级与整改 | `system_test/security/安全问题分级与处置.md`、`.xlsx`、`remediation-ledger.json` | 逐条分级、课程四级映射、处置建议与整改台账（53 条：5 条 ZAP + 48 条 SonarQube，全部 accepted-exception，荀浩 2026-12-23 确认） |
| 服务端性能测试报告 | `system_test/performance/reports/`、`system_test/performance/results/` | 负载/压力/并发报告、指标表、原始结果（2026-12-23 候选 `6aa850b6` 重跑） |
| 前端性能测试报告 | `system_test/performance/reports/前端性能测试报告.pdf`、`system_test/performance/results/frontend/`、`system_test/performance/traces/` | 2026-12-23 重跑的 Lighthouse 报告（HTML/JSON）与交互记录；6 份 CDP trace 与 6 张 `devtools-performance-*.png` 面板截图（2026-12-22，不替换正式报告数字） |
| 系统测试总结报告 | `system_test/summary_report.md` | 人工撰写，2026-12-18 定稿、2026-12-22 修订签署 |
| AI 提示词归档 | `system_test/prompts/` | 11 份提示词与索引（功能主套件事后重构补写 1 份、功能补充 1 份、性能 5 份、trace 1 份、安全分级 1 份、安全整改 1 份、Bug 清单 1 份）；FT-01～FT-45 原始提示词未归档（AI-R2 缺口如实保留），已补写事后重构说明 `functional_suite_01.md`（非原始原文） |

> 验收测试交付物（`acceptance_test/`）、单元测试（`unit_test/`）与集成测试（`integration_test/`）见交付包根目录 `README.md` 与各目录说明。

## 八、签署

撰写人：荀浩　日期：2026-12-18

审核人：荀浩　日期：2026-12-18

修订：荀浩　日期：2026-12-22

## 附录：历史参考（2026-10-13 开发期测试计划要点）

以下为仓库 `docs/测试计划.md` v1.0 基线稿（2026-10-13，所属 change `establish-test-plan-and-nfr-evidence`）的开发期内容摘要，仅作过程追溯，不代表课程系统测试范围与当前资产：

- 2026-10-14 新后端增量测试入口为 `test_catalog_storage.py`、`test_team_access.py`、`test_model_catalog.py`、`test_catalog_api.py`、`test_json_prediction.py`；`catalog_system_evidence.py` 检查并发登记与两模型各 200 次预测；证据冻结至 `docs/evidence/register-existing-models-and-predict-json/`。
- 2026-10-16 模型预测工作台（change `connect-model-prediction-workbench`）MPW-01～MPW-11 验证映射与 `npm run test:e2e:acceptance` 隔离入口。
- 2026-10-29 项目持续审查增量：`test_pr_review.py`、`test_project_trends.py`、`test_pr_updates.py`、`test_repository_overview.py` 等后端测试，`frontend/e2e/project-workspace.spec.ts` 隔离 E2E（2026-10-30 记录：后端 600 通过、前端 42 文件 329 项通过）。
- 2026-10-13 口径的 NFR-1 易用性/无障碍检查项 A11-1～A11-6（A11-6 真实用户走查当时标“Sprint 3 待补，不编造”；该项已确认不纳入本轮范围，负责人确认，2026-12-23）、NFR-2 本机链路基线 PERF-1/PERF-2（`backend/scripts/perf_baseline.py`、`frontend/scripts/`）。
- 历史证据冻结约定：运行工作区 `docs/evidence/_run/`；归档由 `python -m jit_baseline.cli freeze-evidence docs/evidence/<change>` 显式冻结并附 `verification.json`；训练阈值与多方法解释的冻结证据位于仓库 `docs/evidence/review-model-training-results-and-explanations/README.md`。
