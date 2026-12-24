# 需求追踪矩阵（需求 → 验收标准 → 用例 → 证据 → 缺陷）

> 产品基线：`main` @ `6aa850b6eeee1f24862695051ab30fcd0b557ac4`（2026-12-18 定稿重跑；2026-12-17 基线为 `4153caf6`）。
> 需求依据：`docs/当前产品.md`（当前行为的事实来源）、`docs/产品需求文档.md`（目标与历史状态）、`openspec/specs/`、`docs/测试计划.md`、课程考核说明（主目录只读参考，未纳入仓库）。
> 矩阵只把“当前产品已实现且本次可执行”的条目列为验收范围；PRD 中标注“待建/部分已有”或与当前实现冲突的条目单列在第三节，交组员确认。
> 证据列路径均相对于本目录 `execution_records/`（2026-12-18 随包证据包，对应仓库 `docs/evidence/acceptance-test-20261218/`）。

## 一、追踪矩阵

| 需求编号 | 需求／来源 | 验收标准（用户可观察） | 用例 | 证据 | 缺陷 | 核心/非核心 | 状态 |
|---|---|---|---|---|---|---|---|
| R-01 | 用户账户与登录（`当前产品` 用户工作区；课程核心流程） | 能注册、登录、退出；错误密码有可读提示；正确密码恢复 | AC-F-01 | `functional/login.json`、AC-F-01 截图 | — | 核心 | 通过 |
| R-02 | 数据导入与质量（`当前产品` 我的数据；PRD US-02/US-23） | 错误表头拒绝并说明原因；合法 CSV 可导入；原始/纳入/正例/排除可核对 | AC-F-02、AC-D-01 | `functional/import-dataset.json`、`data/upload-reconciliation.json` | — | 核心 | 通过 |
| R-03 | 模型选择与身份固化（PRD US-08；AGENTS“指定模型必须实际用于该次分析”） | 请求、响应、结果页、重开均使用用户选择的真实兼容模型，不静默替换 | AC-F-03、AC-F-08 | `functional/prediction-batch.json`、`functional/model-identity.json` | — | 核心 | 通过 |
| R-04 | 单条预测（PRD US-09；`当前产品` 缺陷预测） | 可从数据版本选行预测；同模型同数据与批量同分 | AC-F-04 | `functional/single-prediction.json` | — | 核心 | 通过 |
| R-05 | 批量预测与无标签 CSV（`当前产品` 缺陷预测） | 完整数据版本可批量出分；无标签 CSV 不伪造标签；缺字段整批失败并提示 | AC-F-03、AC-F-07 | `functional/prediction-batch.json`、`functional/unlabeled.json` | — | 核心 | 通过 |
| R-06 | 结果展示、刷新与历史重开（PRD US-11～US-15、US-23） | 结果表显示样本、分数、分类、真实标签；刷新与历史重开不重新推理且分数不变 | AC-F-05 | `functional/reopen.json` | — | 核心 | 通过 |
| R-07 | 结果导出（PRD US-22；课程“导出报告”） | 导出 CSV 可打开；行数、记录、分数、分类与界面/API 一致 | AC-F-06 | `functional/export.json`、`downloads/` | — | 核心 | 通过 |
| R-08 | 错误处理与恢复（PRD US-19、US-24；课程“异常恢复”） | 非法/缺字段输入有可读提示；更换输入或重试后可成功；不显示旧结果冒充成功 | AC-F-02、AC-F-07、AC-U-03 | 对应 JSON 与截图 | — | 核心 | 通过 |
| R-09 | 固定分区评估（PRD US-07；`当前产品` 预测评估） | 固定测试分区可评分；评估页显示阈值、混淆矩阵、Precision/Recall/F1；成员 SHA 与样本数可核对 | AC-D-03 | `data/frozen-partition.json`、`metrics/api-evaluation.json` | — | 核心 | 通过（显式绑定 `kamei14-git-v2` 逻辑回归） |
| R-10 | 数据一致性（课程数据验收） | 上传→预处理→预测→保存→导出全链路行数、标签、分数、模型、数据版本一致 | AC-D-01、AC-D-02 | `data/upload-reconciliation.json`、`data/consistency.json` | — | 核心 | 通过 |
| R-11 | 账户数据隔离（`当前产品` 用户之间不可见；课程数据验收） | 两个普通账户只能通过正常业务入口看到授权数据；直接访问他人版本/批次被拒绝 | AC-D-04 | `data/cross-account.json` | — | 核心 | 通过 |
| R-12 | 模型指标独立复算（课程“缺陷预测准确性验证”） | 用真实模型与已知标签独立复算混淆矩阵、Accuracy、Recall 等，与界面/API 对照 | AC-M-01 | `metrics/recomputation.json` | —（MET-01 已确认） | 核心 | 通过（数值一致；MET-01 已由验收人荀浩 2026-12-18 确认） |
| R-13 | 项目登记与分支分析（PRD US-25/US-26；`当前产品` 项目工作台） | 可登记项目、发起分支分析、产出具名模型的提交分数 | AC-F-09 | `functional/project-analysis.json` | — | 非核心 | 通过 |
| R-14 | 用户训练与模型登记（PRD US-06；`当前产品` 我的训练） | 可选数据与方法训练；成功后登记为本人模型并在模型库可见 | AC-F-10 | `functional/training-registration.json` | — | 非核心 | 通过 |
| R-15 | 桌面页面完整性（NFR-03；课程界面验收） | 范围内页面有标题与实质内容；无乱码；无页面级横向溢出；导航完整 | AC-U-01 | `ui/desktop-pages.json`、截图 | — | 核心 | 通过 |
| R-16 | 窄屏可用性（NFR-03；课程界面验收） | 390×844 下无横向溢出；关键操作可见；移动导航可用 | AC-U-02 | `ui/narrow-pages.json`、截图 | — | 核心 | 通过 |
| R-17 | 空状态、校验提示与失败恢复（课程界面验收） | 空状态可读；失败有提示；重试可恢复 | AC-U-03 | `ui/failure-recovery.json` | — | 核心 | 通过 |
| R-18 | 键盘可达性（NFR-03、A11-2） | 仅用键盘完成登录；对话框可开可关；焦点回到触发位置 | AC-U-04 | `ui/keyboard.json` | — | 核心 | 通过 |
| R-19 | 文档中心与上下文帮助（`当前产品` 公开文档） | 文档首页、文章、搜索、深链接、上下文帮助入口可用 | AC-U-05 | `ui/docs.json`、截图 | — | 非核心 | 通过 |
| R-20 | 部署说明可执行（课程文档验收） | README 的初始化、启动、健康检查命令实际可执行；版本声明与代码一致 | AC-DOC-01 | `docs/docs-commands.json` | DOC-001（已修复） | 文档门禁 | 通过（README 第 57 版 = 代码 `VERSION=57`） |
| R-21 | API 契约与真实路由一致（课程文档验收；`docs/api`） | 真实路由出现在 OpenAPI 或已知缺口清单 | AC-DOC-02 | `docs/openapi-paths.json` | — | 文档门禁 | 通过（199 操作全部进入人工契约、缺口 0） |
| R-22 | 文档链接可解析（课程文档验收） | 文档内相对链接目标存在 | AC-DOC-03 | `docs/docs-links.json` | DOC-003（已修复） | 文档门禁 | 通过（0 处死链） |
| R-23 | 四类测试交付物齐备（课程文档验收） | 单元/集成/系统/验收交付物按清单齐备且为当前版本证据 | AC-DOC-04 | `docs/deliverables-inventory.json`、`verification.json` | DOC-004 | 文档门禁 | 不通过（present 26 / historical 0；人工事项 7/1/1） |
| R-24 | 性能 NFR-01（产品 NFR；系统测试） | 推理 P95≤2s；列表就绪≤3s；负载/压力/并发与前端指标完整 | 未纳入本批验收 | `system_test/performance/FINAL_REPORT.md`、`system_test/performance/reports/`、`system_test/performance/results/`（正式报告已于 2026-12-23 在候选 `6aa850b6` 重跑并绑定） | SYS-001、SYS-002 已完成重跑并绑定（2026-12-23；结果页移动单次 LCP 2,518.06 ms 略高于 2.5 s 需关注）；SYS-003 真实 LAN 四客户端不纳入本轮范围，负责人确认，2026-12-23 | 范围待确认 | 正式性能报告已 2026-12-23 在候选 `6aa850b6` 重跑并绑定（present）；NFR-01 17/17 通过、负载/压力/并发与前端指标完整；结果页移动单次 LCP 2,518.06 ms 略高超 2.5 s（12-17 复核三次中位 2,392.30 ms 达标，建议多次复测）；真实 LAN 四客户端不纳入本轮范围（负责人确认，2026-12-23） |
| R-25 | 安全 NFR-04 与 SAST/DAST（产品 NFR；课程系统测试） | SonarQube 与 ZAP 报告齐备；越权/恶意上传/未授权访问有验证记录 | 未纳入本批验收 | `system_test/security/sonarqube-report.pdf`、`system_test/security/sonarqube-issues-full.json/.md`、`system_test/security/zap-report.html`、`system_test/security/remediation-ledger.json` | SYS-004（扫描已完成，2026-12-23 重扫补录 48 条全量明细并逐条分级；2026-12-23 按 accepted-exception 收口，荀浩确认） | 范围待确认 | 安全扫描已完成并 verified；48 条 SonarQube + 5 条 ZAP 已逐条分级并给出修复说明/建议，2026-12-23 经负责人荀浩确认全部按 accepted-exception 收口（逐条填写例外理由，保留修复建议，未修改产品代码、无 fixed）；盘点脚本 security_authenticity_review 仍按固定口径记 pending-signature；业务安全场景由功能/验收用例部分覆盖 |
| R-26 | 可靠性 NFR-02（产品 NFR） | 失败可定位、可重试、不显示旧成功；并发注册不重复 | AC-U-03 部分覆盖 | `ui/failure-recovery.json`、`system_test/performance/FINAL_REPORT.md` | — | 部分核心 | 部分通过；完整注入待系统测试 |
| R-27 | 课程核心业务闭环（考核说明 5.1） | 登录→上传→选模型→执行预测→查看结果→导出文件完整可走通 | AC-F-01～AC-F-08 | 对应 JSON 与截图 | — | 核心 | 通过 |
| R-28 | 需求范围确认（PRD 29 条故事 vs 当前产品） | 组员确认本次验收范围、历史状态与当前实现的差异 | 待组员确认 | 本文件第三节 | — | 范围门禁 | 待确认（SCOPE-01） |
| R-29 | 模型发布资格 `jit-release-v1`（产品规则，另列） | 每项目≥20 测试正例、AP 高于无信息基线、ROC-AUC≥0.65、宏平均 Recall@20%LOC 或 Popt 不低于时间/随机基线；人工批准 | 另列核验 | 模型包内 `release-report.json` | — | 另列 | `jit-current-v2-models-v1.zip` 8 个 v2 模型带资格报告；不等于验收准确率门槛 |

## 二、覆盖统计

| 维度 | 数量 | 说明 |
|---|---:|---|
| 追踪需求条目 | 29 | 其中 27 条有验收用例或明确的未纳入理由 |
| 有对应用例的需求 | 23 | R-24/R-25/R-28 为范围/前置缺口，R-29 另列 |
| 核心功能需求 | 17 | 全部通过 |
| 非核心功能需求 | 3 | 全部通过 |
| 文档门禁需求 | 4 | 3 通过（DOC-001～DOC-003）、1 不通过（DOC-004） |
| 范围待确认 | 3 | 性能、安全、需求范围确认 |

## 三、需求、规格与实现的差异（交组员确认）

1. **PRD 历史状态与当前实现不一致**：`docs/产品需求文档.md` 仍把 CSV 批量预测、用户账户、训练入口等标为“待建/部分已有”，但 `docs/当前产品.md` 与本次实测显示这些能力已可用。按仓库约定，当前产品文档是事实来源；请组员确认以当前产品为验收基线，并安排更新 PRD 状态。
2. **准确率/召回率门槛没有正式定义**：PRD 第七章只要求“模型效果以真实结果和朴素对照报告，不编造精度或召回达标线”；课程举例“准确率≥80%”不是正式需求。本次实测冻结测试分区 Accuracy 72.90%、Recall 49.04%（阈值 0.50）。MET-01 已由验收人荀浩于 2026-12-18 确认（采用冻结测试分区指标与 `jit-release-v1` 发布资格口径，accuracy 仅作诊断，不采用 80% 硬门槛，见 `acceptance_plan.md` 3.2）。
3. **发布资格口径与验收口径不同**：`jit-release-v1` 使用 AP、ROC-AUC、Recall@20%LOC/Popt；当前内置包默认候选是 MLP 而非逻辑回归，逻辑回归指标仍需按用例显式绑定模型核对。不能用 `jit-release-v1` 合格替代验收准确率门槛，也不能用课程举例的 80% 反推模型发布不合格。
4. **NFR-04 历史状态过期**：PRD 写“认证方式待决、未部署或验证”，当前产品已有账户、PBKDF2、HttpOnly 会话和账户隔离；本次 AC-D-04 已实测隔离；安全扫描已于 2026-12-18 真实执行（SonarQube Quality Gate Passed，48 条问题；OWASP ZAP 5 条告警（Medium 2、Low 1、Informational 2）），报告与证据在 `system_test/security/`，2026-12-23 同参数重扫已导出 48 条全量明细并逐条分级；2026-12-23 经负责人荀浩确认 53 条发现全部按 accepted-exception 收口（逐条填写例外理由，保留修复建议，未修改产品代码、无 fixed）。
5. **README 版本漂移已修复**：2026-12-17 基线 README 写数据库迁移第 41 版，代码 `VERSION=57`（DOC-001）；`6aa850b6` 定稿已改为第 57 版，DOC-001 通过（`execution_records/docs/docs-commands.json`）。
6. **OpenAPI 覆盖现状**：`6aa850b6` 定稿代码 199 个操作全部进入人工契约（199 操作、缺口 0），`check_openapi_paths.py` 通过（DOC-002）；证据 `execution_records/docs/openapi-paths.json`。
7. **文档目录死链已修复**：2026-12-17 基线 `docs/项目文件索引.md:731` 死链已修复，DOC-003 通过（0 死链；`execution_records/docs/docs-links.json`）。
8. **系统测试前置缺口**：
   - 功能测试：交付包 `system_test/functional/` 含 FT-01～FT-45（45/45 Passed、20 张截图、已补来源列与重点列）；原始提示词未归档（AI-R2 缺口如实保留，见 `system_test/summary_report.md` 第 7 节）；已补写事后重构说明见 `system_test/prompts/functional_suite_01.md`（非原始原文）。
   - 补充测试：交付包 `system_test/functional_supplement/` 含 FS-01～FS-13（13/13 Passed、8 张截图），人工复核已由荀浩 2026-12-18 确认，提示词见 `system_test/prompts/functional_supplement_01.md`。
   - 安全：SonarQube 与 OWASP ZAP 真实报告与 provenance 已产出并 `verified`（2026-12-18）；2026-12-23 同参数重扫导出 SonarQube 48 条全量明细并逐条分级；48 条 SonarQube 与 5 条 ZAP 发现（台账共 53 条）均已给出修复说明/建议，2026-12-23 经负责人荀浩确认全部按 accepted-exception 收口（逐条填写例外理由，保留修复建议，未修改产品代码、无 fixed）。
   - 性能：正式服务端/前端报告已于 2026-12-23 在候选 `main @ 6aa850b6` 隔离环境重跑并更新绑定（计入 present）：负载 10 并发 10 分钟 5,356 请求 / 8.94 req/s / 总 P95 265.2 ms / 单条 P95 282.46 ms / 错误率 0；压力 5→50 全档完成、未触发停止判据（50 并发单条 P95 2,023.84 ms）；NFR-01 17/17 通过（P95 64.22–195.22 ms，失败 0）；前端移动 LCP 登录 1,609.38 / 数据 2,258.63 / 结果 2,518.06 ms（结果页单次略高于 2.5 s 约 18 ms，需关注；桌面 262.86 / 629.66 / 617.11 ms，CLS 全 0，`contentCheck` 三页通过，交互上传确认→完成中位 2,052 ms、开始预测→结果可见中位 784 ms）。2026-12-08 旧基线 `02d4ac8` 与 2026-12-17 复核（移动三次中位 933.89 / 2,254.12 / 2,392.30 ms）作为历史对比保留；`FINAL_REPORT.md` 明确是任务级汇报，不能代替课程系统测试总结；真实 LAN 四客户端不纳入本轮范围（负责人确认，2026-12-23）。
9. **交付物版本绑定**：26 项交付物已全部为当前版本 `present`（单元覆盖率/说明、集成报告、功能/补充/安全/验收用例 2026-12-18 定稿；服务端/前端性能测试报告与前后端联调截图/网络记录 2026-12-23 在候选 `6aa850b6` 重跑并绑定；验收执行记录已由 2026-12-18 证据包绑定 6aa850b6），无剩余 historical。
10. **候选版本**：2026-12-18 定稿在 `main 6aa850b6` 上执行（PR #158–#168 已合并）；最终候选版本仍需组员确认（SCOPE-01），若选择其他候选需重新运行并重新打包证据。
11. **导入 CSV 的标签可用性**：没有观察声明的导入数据，正例标签可作“已确认正例”，零标签为“未记录/不可用”，因此该批次不提供评估；这是当前产品的诚实边界，不是本次缺陷。
12. **缺陷台账来源列**：`docs/缺陷记录.md` 表头为编号/标题/优先级/状态/关联提交，没有“来源”列；`system_test/bug_list.xlsx` 已补“来源”列，交付物盘点中 Bug 清单为 `present`。
