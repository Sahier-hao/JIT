# 缺陷遗留评估与验收前置缺口

> 产品基线：`main` @ `4153caf6110af330ac66d7b30ce8118bcf90d640`（2026-12-17 基线记录）；2026-12-18 定稿重跑基线：`main` @ `6aa850b6eeee1f24862695051ab30fcd0b557ac4`。
> 本文件只记录本次验收实测、只读分支对照和已有系统测试证据中的真实缺口；未发现的项不编造。复测状态以实际证据为准，不把“已修复”写成“已关闭”。
> **2026-12-23 最新状态**（依据 `execution_records/verification.json`、`execution_records/docs/deliverables-inventory.json`、`execution_records/docs/doc-gates-by-version.json`）：2026-12-18 在 `main @ 6aa850b6` 重跑验收 24 条用例（23 通过 / 1 不通过 AC-DOC-04），证据包 `acceptance_test/execution_records/`（对应仓库 `docs/evidence/acceptance-test-20261218/`）；单元覆盖率/说明已重跑重绑；SonarQube 与 OWASP ZAP 真实扫描已完成并 `verified`；服务端/前端性能测试报告已于 2026-12-23 在候选 `6aa850b6` 隔离环境重跑并更新绑定；交付物盘点 **present 26 / historical 0**（前后端联调截图/网络记录与服务端/前端性能测试报告均已于 2026-12-23 在候选 `6aa850b6` 重跑并绑定；验收执行记录已随 2026-12-18 证据绑定 `6aa850b6`）；人工事项 9 项 present 7 / pending-signature 1 / missing 1；安全扫描中 ZAP 5 条告警与 SonarQube 48 条问题已逐条分级并给出修复说明/建议（2026-12-23 同参数重扫导出 48 条全量明细并追加至台账，共 53 条）；2026-12-23 经负责人荀浩确认 53 条全部按 accepted-exception 收口（逐条填写例外理由，保留修复建议，未修改产品代码、无 fixed）；盘点脚本 security_authenticity_review 仍按固定口径记 pending-signature，待人工签核流程补记。
> **2026-12-17 整合候选记录（历史）**（`984f5449`，已随 #166 合入 `origin/main`）：DOC-001 / DOC-002 / DOC-003 已通过（README 迁移版本 57；严格契约 199 操作、缺口 0；文档死链已修复）；DOC-004 当时不通过（当时盘点 present 11、historical 5、pending-signature 5、directory-only 2、missing 3）。整合证据见仓库 `docs/evidence/acceptance-test-20261217-integrated/`（未打包）；下方正文保留 4153caf6 基线实测记录与 2026-12-18 定稿状态。

## 一、本次验收发现（文档门禁与交付物）

| 编号 | 标题 | 严重度 | 影响 | 复现步骤 | 修复安排 | 复测状态 | 关联证据 |
|---|---|---|---|---|---|---|---|
| DOC-001 | README 数据库迁移版本写“第 41 版”，代码为 57 | 一般 | 部署人员按 README 核对会误判数据库版本；不影响运行 | 读 `README.md` 第 12 行；对比 `backend/jit_baseline/storage/catalog_storage.py` 的 `VERSION=57`（迁移至 `057_user_deepseek_ai_review.sql`）；运行 `acceptance_test/scripts/verify_docs_commands.py` | 文档负责人把 README 更新为第 57 版并说明建库起点、前向迁移与升级前备份 | 已修复并通过（`6aa850b6` 定稿：README 第 57 版 = 代码 `VERSION=57`，DOC-001 通过） | [docs-commands.json](execution_records/docs/docs-commands.json)、[版本对照](execution_records/docs/doc-gates-by-version.json)、[核验摘要](execution_records/verification.json) |
| DOC-002 | 当前基线 54 个代码操作仅在已知缺口清单，未进入严格人工契约 | 一般（契约完整性） | 集成方无法从人工 OpenAPI 契约发现这 54 个操作；`check_openapi_paths.py` 本身通过 | 运行 `backend/scripts/check_openapi_paths.py`（199 操作中人工契约 145、缺口清单 54）；查看 `docs/api/openapi-undocumented.txt` | 接口负责人按 #158 分支方式补齐严格契约并移除缺口清单，同时由真人完成新增操作复核 | 已修复并通过（`6aa850b6` 定稿：人工契约 199 操作、缺口 0，DOC-002 通过） | [openapi-paths.json](execution_records/docs/openapi-paths.json)、[版本对照](execution_records/docs/doc-gates-by-version.json)、[核验摘要](execution_records/verification.json) |
| DOC-003 | `docs/项目文件索引.md:731` 指向不存在的组件文件 | 轻微 | 文档目录导航出现死链，影响查阅体验 | 运行 `backend/scripts/check_docs_links.py`；或直接打开该行链接 | 文档负责人更新为当前真实文件或删除该条目 | 已修复并通过（`6aa850b6` 定稿：0 死链，DOC-003 通过） | [docs-links.json](execution_records/docs/docs-links.json)、[版本对照](execution_records/docs/doc-gates-by-version.json)、[核验摘要](execution_records/verification.json) |
| DOC-004 | 四类测试交付物盘点未齐备：26 项中 present 26、historical 0；9 项人工事项 present 7、pending-signature 1、missing 1 | 严重（交付完整性） | 课程验收“文档完整”条件不满足；交付物已全部为当前版本 present，安全真实性与整改确认、MET-01 门槛确认未在盘点中计为完成 | 运行 `acceptance_test/scripts/inventory_deliverables.py --output ...`；前后端联调截图/网络记录与服务端/前端性能测试报告均已于 2026-12-23 在候选 `6aa850b6` 重跑并绑定（present）；人工事项 pending-signature：安全报告真实性与整改人工确认；missing：验收准确率/召回率门槛确认（MET-01，已在 `acceptance_plan.md` 3.2 记录，盘点文件未计为 present） | 无剩余历史绑定需处理；安全整改/例外处置已于 2026-12-23 完成 53 条 accepted-exception 确认（荀浩；盘点脚本仍按固定口径记 pending-signature，未重跑盘点），MET-01 确认记录补录见验收报告；DOC-004 仍不通过 | 未关闭；DOC-004 不通过（`execution_records/verification.json`：`deliverablesPresent=26`、`deliverablesTotal=26`、`manualComplete=false`） | [deliverables-inventory.json](execution_records/docs/deliverables-inventory.json)、[版本对照](execution_records/docs/doc-gates-by-version.json)、[核验摘要](execution_records/verification.json) |

## 二、判据与确认记录（不是缺陷）

| 编号 | 事项 | 现状 | 需要组员决定 |
|---|---|---|---|
| MET-01 | 验收准确率/召回率门槛 | 冻结测试分区 1,358 条（471 正/887 负），阈值 0.50：Accuracy 72.90%、Precision 64.35%、Recall 49.04%、F1 55.66%、ROC-AUC 76.55%、AP 62.90%。正式 PRD 没有准确率门槛；课程举例“准确率≥80%”不是正式需求 | 已确认（验收人荀浩，2026-12-18）：采用冻结测试分区指标与 `jit-release-v1` 发布资格口径，accuracy 仅作诊断，不采用 80% 硬门槛；见 `acceptance_plan.md` 3.2。注：随包盘点文件仍将 `accuracy_threshold_decision` 记为 missing，需组员确认是否补录到盘点依据中 |
| MET-02 | `jit-release-v1` 与验收口径 | 内置 v2 模型包 8 个模型带发布资格报告，默认候选为 MLP；`jit-release-v1` 不使用 accuracy | 是否把发布资格作为验收证据之一（验收方案 3.2 已引用为模型效果证据）；不要用发布资格替代 MET-01 的验收门槛 |
| SCOPE-01 | 最终候选版本 | 2026-12-18 定稿在 `main 6aa850b6` 执行（PR #158–#168 已合并；`execution_records/verification.json` 的 `docGateVersionComparison` 显示 #158/#161 `mergedIntoHead=true`） | 组员确认最终候选；若更换候选，在新候选上重跑 `run_acceptance.mjs` 并重新打包证据 |
| MODEL-01 | 冻结指标绑定模型 | 当前 v2 包默认候选为 MLP，但冻结指标用例与 `recompute_metrics.py` 绑定 `kamei14-git-v2` 逻辑回归产物；验收用例已显式按 schema + method 选择该模型 | 组员确认验收准确性验证是否继续使用该逻辑回归产物，或另行指定候选模型与指标 |

## 三、系统测试遗留与验收前置缺口

| 编号 | 项 | 状态 | 影响 | 最短复现/补测 | 关联证据 |
|---|---|---|---|---|---|
| SYS-001 | NFR-01：v2 八模型各 200 次单条预测 | 已完成重跑并绑定（2026-12-23 `6aa850b6`，present） | 2026-12-23 在候选 `6aa850b6` 隔离环境重跑：17 个 ready 模型各 200 次共 3,400 请求、失败 0、17/17 通过，P95 64.22–195.22 ms（全部 ≤2 秒；v2 八模型 P95 66.43–195.22 ms，8/8 通过）；原 2026-12-08 `02d4ac8` 基线的 v2 20 次/模型 P95 4,652–5,625 ms（`PERF-DEF-02`）作为历史记录保留 | 已核验 `system_test/performance/results/nfr01/models.json`；复测命令见 `system_test/performance/gaps.md` | `system_test/performance/FINAL_REPORT.md`、`system_test/performance/results/nfr01/models.json`、[交付物盘点](execution_records/docs/deliverables-inventory.json) |
| SYS-002 | 移动端三页 LCP 均 >2.5 s | 已完成重跑并绑定正式报告（2026-12-23 `6aa850b6`，present）；结果页移动单次略高于 2.5 s 需关注 | 2026-12-23 在候选 `6aa850b6` 干净临时环境重跑：移动 LCP 登录 1,609.38 ms、数据 2,258.63 ms、结果 2,518.06 ms（结果页单次略高于 2.5 s 约 18 ms，建议多次复测确认）；桌面 262.86 / 629.66 / 617.11 ms，CLS 全 0，`contentCheck` 三页通过；历史 2026-12-17 复核三次中位 933.89 / 2,254.12 / 2,392.30 ms（均 <2,500 ms）保留在仓库 `docs/evidence/optimize-mobile-lcp-performance-recheck/` 作对比 | 复测见 `system_test/performance/README.md` 第 3 节与 `gaps.md` | `system_test/performance/reports/前端性能测试报告.pdf`（2026-12-23 `6aa850b6`）、`system_test/performance/results/frontend/summary.json`、`system_test/performance/gaps.md`、`system_test/summary_report.md` 4.5 节 |
| SYS-003 | 真实 LAN 四客户端 + 两视口性能测试 | 不纳入本轮范围（负责人确认，2026-12-23） | 保留本机回环重跑事实（单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条），未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险 | —（不纳入本轮范围） | `system_test/performance/gaps.md` |
| SYS-004 | SonarQube SAST 与 OWASP ZAP DAST 报告缺失 | 已完成（2026-12-18 真实扫描并 `verified`；2026-12-23 同参数重扫补录 SonarQube 48 条全量明细并逐条分级）；2026-12-23 整改/例外处置已完成（53 条 accepted-exception，荀浩确认） | SonarQube 48 条与 ZAP 5 条发现（台账共 53 条，2026-12-23 经负责人荀浩确认全部 accepted-exception）已逐条给出修复说明/建议与例外理由，未修改产品代码、无 fixed；业务安全场景由功能/验收用例部分覆盖 | 已按 `system_test/security/安全问题分级与处置.md` 第 3.2/4.2 节完成逐条例外确认并更新 `system_test/security/remediation-ledger.json`（53 条 accepted-exception；后续版本有修复与复验证据后再改 `fixed`）；离线核验器 `verify_security_evidence.py` 输出 ready=true | `system_test/security/sonarqube-report.pdf`、`system_test/security/sonarqube-issues-full.json/.md`、`system_test/security/zap-report.html`、`system_test/security/remediation-ledger.json`、`system_test/summary_report.md` 第 5 节 |
| SYS-005 | 系统功能测试用例与执行记录 | 已纳入交付包（FT 45/45 通过，已补来源列与重点列；原始提示词未归档） | 功能测试用例与结果齐备；FT-01～FT-45 原始提示词未归档（AI-R2 缺口如实保留）；已补写事后重构说明 `system_test/prompts/functional_suite_01.md`（非原始原文） | 原始提示词无法补造；事后重构说明已于 2026-12-23 补写，缺口与口径见 `system_test/summary_report.md` 第 7 节 | `system_test/functional/`、`system_test/test_cases.xlsx`、`system_test/prompts/functional_suite_01.md` |
| SYS-006 | 系统测试总结报告（人工撰写）缺失 | 已完成（`system_test/summary_report.md` 定稿并签署，2026-12-18） | 无（遗留事项见该报告第 7 节） | 组员核对第 1 节安全日期与性能/走查遗留表述 | `system_test/summary_report.md` |
| SYS-007 | Chrome DevTools Performance 面板截图 | 已完成（2026-12-22 已补采 6 张真实 Chrome DevTools Performance 面板截图，见 system_test/performance/results/frontend/devtools-performance-*.png） | 无（前端性能证据已含 CDP trace、页面截图与 DevTools Performance 面板截图） | —（无需补测，已于 2026-12-22 补采） | `system_test/performance/gaps.md`、`system_test/performance/results/frontend/devtools-performance-*.png` |
| SYS-008 | 系统功能补充测试（functional_supplement） | 已纳入交付包（FS-01～FS-13 13/13 Passed；人工复核已由荀浩 2026-12-18 确认） | 无（提示词已归档 `functional_supplement_01.md`） | 无 | `system_test/functional_supplement/`、`system_test/prompts/functional_supplement_01.md` |
| SYS-009 | 历史交付物版本绑定 | 已闭环：26 项交付物全部 present；前后端联调截图/网络记录与服务端/前端性能测试报告均已于 2026-12-23 在候选 `6aa850b6` 重跑并绑定 | 无（验收执行记录已随 2026-12-18 证据绑定 `6aa850b6`） | —（无需进一步处理） | [交付物盘点](execution_records/docs/deliverables-inventory.json)、[核验摘要](execution_records/verification.json) |
| SYS-010 | Bug 清单缺少“来源”列 | 已补齐（`system_test/bug_list.xlsx` 含来源列，盘点为 present） | 无 | 无 | `system_test/bug_list.xlsx`、`docs/缺陷记录.md` |
| GAP-01 | 真实用户走查（A11-6，非开发者参与者） | 不纳入本轮范围（负责人确认，2026-12-23） | 课程考核未要求真实用户走查；可用性/界面已由自动化验收 AC-U-01～AC-U-05（桌面页面、窄屏、空状态与失败恢复、键盘可达性、文档中心）与功能测试覆盖；盘点中 `real_user_walkthrough` 的 present 为演示走查文件名误匹配，不作为真实用户走查证据；不再列为未完成遗留或整改要求 | —（不纳入本轮范围） | `docs/测试计划.md` A11-6、[交付物盘点](execution_records/docs/deliverables-inventory.json) |
| GAP-02 | 验收方案与验收总结（人工撰写） | 已完成（`acceptance_plan.md`、`acceptance_report.md` 与 `system_test/summary_report.md` 定稿并签署，2026-12-18） | 无 | 组员核对人工文档与证据的一致性（见审核清单） | `acceptance_test/acceptance_plan.md`、`acceptance_test/acceptance_report.md`、`system_test/summary_report.md`、[核验摘要](execution_records/verification.json) |
| GAP-03 | 最终候选版本确认 | 定稿绑定 `main 6aa850b6`；最终候选需组员确认 | 证据绑定提交可能与最终候选不一致 | 组员确认后，在候选版本上执行 `node acceptance_test/scripts/run_acceptance.mjs` 并重新打包 | `execution_records/run-summary.json`、[核验摘要](execution_records/verification.json) |

## 四、只读分支对照（2026-12-17 历史记录）

> 下表为 2026-12-17 在 `4153caf6` 基线上的只读对照（历史记录）。`execution_records/verification.json` 的 `docGateVersionComparison` 显示 `#158 abd22927` 与 `#161 c8d57841` 均已随 `6aa850b6` 合入（`mergedIntoHead=true`、`unmerged=false`）。

| 目标 | 分支 | DOC-001 | DOC-002 | DOC-003 | DOC-004 | 说明 |
|---|---|---|---|---|---|---|
| `#158 abd22927` | `docs-q4-doc-001-003` | 通过（静态：README 57 = 代码 57） | 通过（人工契约 199、缺口 0） | 通过（死链已修复） | 不通过 | 当时未合入；集成报告 `humanReviewComplete=false`，缺 54 个操作人工复核；无系统功能测试/安全报告/验收人工文档；未在分支上启动服务，DOC-001 为静态核对 |
| `#161 c8d57841` | `fix/prediction-input-error-contract` | 不通过（README 41 ≠ 代码 57） | 通过（契约 145 + 缺口 54） | 不通过（`docs/项目文件索引.md:731` 死链） | 不通过 | 当时未合入；功能测试真实结构被识别（45 条、20 截图），但用例表缺“来源”列；安全报告与人工文档仍缺；无 `acceptance_test/` |

说明：分支对照详见 `execution_records/docs/doc-gates-by-version.json`（12-18 定稿口径见 `execution_records/verification.json` 的 `docGateVersionComparison`）。

## 五、统计

- 本次验收发现产品功能缺陷：0 条（19 条浏览器用例、1 条指标复算、4 条文档检查均按实际执行；修正了验收用例自身对 v2 默认模型的错误假设，属于测试脚本适配，不是产品缺陷）。
- 文档门禁问题：4 条（DOC-001～004）；DOC-001～DOC-003 已修复并通过（2026-12-18 定稿），DOC-004 仍不通过（present 26 / historical 0，人工事项 present 7 / pending-signature 1 / missing 1）。
- 判据与确认记录：MET-01 已由验收人荀浩于 2026-12-18 确认；MET-02、MODEL-01 与 SCOPE-01 记录见上表。
- 系统测试前置缺口：SYS-004、SYS-005 与 GAP-03 仍有遗留（SYS-004 安全扫描完成、2026-12-23 同参数重扫补录 48 条全量明细并逐条分级；2026-12-23 经负责人荀浩确认 53 条按 accepted-exception 收口，盘点脚本人工确认仍为 pending-signature）；SYS-001、SYS-002 已于 2026-12-23 在候选 `6aa850b6` 完成性能重跑并绑定正式报告（present）；SYS-009 已于 2026-12-23 完成（前后端联调截图/网络记录重跑绑定，26 项交付物全部 present）；SYS-003（真实 LAN 四客户端）与 GAP-01（真实用户走查 A11-6）不纳入本轮范围（负责人确认，2026-12-23）；SYS-006、SYS-007、SYS-008、GAP-02 已完成；SYS-010 已补齐。
- 按课程验收通过条件逐项看：
  - 核心功能 100% 通过：满足（17/17）。
  - 非核心功能通过率 ≥90%：满足（3/3，100%）。
  - 预测指标满足人工确认的需求门槛：满足（MET-01 口径已由验收人荀浩于 2026-12-18 确认；冻结测试分区指标与独立复算见验收报告）。
  - 致命/严重缺陷全部修复并复测通过：本次验收无产品功能缺陷；DOC-004 属交付完整性严重缺口，未关闭。
  - 一般遗留缺陷 ≤3 且有影响评估和修复计划：DOC-001、DOC-003 已修复通过；剩余一般项见 SYS 表（SYS-004 安全整改确认（已按 accepted-exception 收口，荀浩 2026-12-23）、SYS-005 原始提示词缺口、SYS-009 联调截图历史绑定、GAP-03 最终候选确认等），均有影响与修复计划，仍需组员决定是否先修复；SYS-001、SYS-002 已完成重跑绑定（2026-12-23）；SYS-003 不纳入本轮范围（负责人确认，2026-12-23），SYS-007 已完成。
  - 文档齐备：**不满足**（DOC-004 不通过：交付物 26 项全部 present，但人工事项 pending-signature 1 / missing 1）。
  - 验收结论明确：已由组员撰写并签署（验收通过，荀浩，2026-12-18）。
