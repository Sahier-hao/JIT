# 缺陷遗留评估与验收前置缺口

> 产品基线：`main` @ `4153caf6110af330ac66d7b30ce8118bcf90d640`；执行分支：`acceptance-stage2-tooling-docs-regression`。
> 本文件只记录本次验收实测、只读分支对照和已有系统测试证据中的真实缺口；未发现的项不编造。复测状态以实际证据为准，不把“已修复”写成“已关闭”。

## 一、本次验收发现（文档门禁与交付物）

| 编号 | 标题 | 严重度 | 影响 | 复现步骤 | 修复安排 | 复测状态 | 关联证据 |
|---|---|---|---|---|---|---|---|
| DOC-001 | README 数据库迁移版本写“第 41 版”，代码为 57 | 一般 | 部署人员按 README 核对会误判数据库版本；不影响运行 | 读 `README.md` 第 12 行；对比 `backend/jit_baseline/storage/catalog_storage.py` 的 `VERSION=57`（迁移至 `057_user_deepseek_ai_review.sql`）；运行 `acceptance_test/scripts/verify_docs_commands.py` | 文档负责人把 README 更新为第 57 版并说明建库起点、前向迁移与升级前备份 | 当前基线未修复；只读对照 #158 `abd22927` 已改为 57 版（DOC-001 静态通过），但 PR 未合入，不宣称当前完成 | [docs-commands.json](../docs/evidence/acceptance-test-20261217/docs/docs-commands.json)、[版本对照](../docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json) |
| DOC-002 | 当前基线 54 个代码操作仅在已知缺口清单，未进入严格人工契约 | 一般（契约完整性） | 集成方无法从人工 OpenAPI 契约发现这 54 个操作；`check_openapi_paths.py` 本身通过 | 运行 `backend/scripts/check_openapi_paths.py`（199 操作中人工契约 145、缺口清单 54）；查看 `docs/api/openapi-undocumented.txt` | 接口负责人按 #158 分支方式补齐严格契约并移除缺口清单，同时由真人完成新增操作复核 | 当前基线门禁通过但严格契约未补齐；#158 `abd22927` 只读对照为人工契约 199、缺口 0（DOC-002 通过），但未合入且集成人工复核缺 54 项待签 | [openapi-paths.json](../docs/evidence/acceptance-test-20261217/docs/openapi-paths.json)、[版本对照](../docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json) |
| DOC-003 | `docs/项目文件索引.md:731` 指向不存在的组件文件 | 轻微 | 文档目录导航出现死链，影响查阅体验 | 运行 `backend/scripts/check_docs_links.py`；或直接打开该行链接 | 文档负责人更新为当前真实文件或删除该条目 | 当前基线未修复；#158 `abd22927` 只读对照已修复（DOC-003 通过），但未合入 | [docs-links.json](../docs/evidence/acceptance-test-20261217/docs/docs-links.json)、[版本对照](../docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json) |
| DOC-004 | 四类测试交付物盘点未齐备：26 项中 9 present、7 historical、3 unmerged-branch、2 pending-signature、5 missing；9 项人工事项无完成记录 | 严重（交付完整性） | 课程验收“文档完整”条件不满足；多项系统测试与验收材料仍依赖未合入分支或人工完成 | 运行 `acceptance_test/scripts/inventory_deliverables.py --output ...`；缺失项：SonarQube/ZAP 报告、系统测试总结（人工）、验收方案（人工）、验收总结（人工）；功能测试仅存在于未合入 #161 分支且用例表缺来源列；补充测试仅存在于未合入分支且待人工审核；Bug 清单缺来源列；单元覆盖率/说明、集成用例/报告/联调截图、服务端/前端性能报告绑定旧版本；验收用例待人工复核 | 测试负责人补齐真实安全扫描与报告、按含来源列格式合入功能与补充测试、重跑或说明历史交付物绑定；C/D 人工撰写验收方案与总结；组员逐条复核签字 | 未关闭；当前基线不满足“文档完整”条件；未合入分支不计为完成 | [deliverables-inventory.json](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json)、[版本对照](../docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json) |

## 二、待确认判据（不是缺陷）

| 编号 | 事项 | 现状 | 需要组员决定 |
|---|---|---|---|
| MET-01 | 验收准确率/召回率门槛 | 冻结测试分区 1,358 条（471 正/887 负），阈值 0.50：Accuracy 72.90%、Precision 64.35%、Recall 49.04%、F1 55.66%、ROC-AUC 76.55%、AP 62.90%。正式 PRD 没有准确率门槛；课程举例“准确率≥80%”不是正式需求 | 是否采用 80%、其他阈值，或不以 accuracy 作为验收门槛；决定后写入验收方案并由组员签字 |
| MET-02 | `jit-release-v1` 与验收口径 | 内置 v2 模型包 8 个模型带发布资格报告，默认候选为 MLP；`jit-release-v1` 不使用 accuracy | 是否把发布资格作为验收证据之一；不要用发布资格替代 MET-01 的验收门槛 |
| SCOPE-01 | 最终候选版本 | 本次在 `main 4153caf6` 产品基线上执行；#158 `abd22927` 与 #161 `c8d57841` 均未合入 | 组员确认最终候选；若选择合入后的版本，在新候选上重跑 `run_acceptance.mjs` 并重新打包证据 |
| MODEL-01 | 冻结指标绑定模型 | 当前 v2 包默认候选为 MLP，但冻结指标用例与 `recompute_metrics.py` 绑定 `kamei14-git-v2` 逻辑回归产物；验收用例已显式按 schema + method 选择该模型 | 组员确认验收准确性验证是否继续使用该逻辑回归产物，或另行指定候选模型与指标 |

## 三、系统测试遗留与验收前置缺口

| 编号 | 项 | 状态 | 影响 | 最短复现/补测 | 关联证据 |
|---|---|---|---|---|---|
| SYS-001 | NFR-01：v2 八模型各 200 次单条预测 | 已跟踪性能报告为旧基线 | 已跟踪 `system_test/performance/` 报告绑定 2026-12-08 `02d4ac8`，盘点标为历史记录；当前版本未重跑性能报告 | 在当前候选隔离环境按 `system_test/performance/README.md` 重测并更新报告绑定 | `system_test/performance/FINAL_REPORT.md`、[交付物盘点](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json) |
| SYS-002 | 移动端三页 LCP 均 >2.5 s | 旧基线未修复 | 移动网络首屏体验不达标；课程前端性能指标不满足 | 重新跑 Lighthouse，按 `system_test/performance/reports/analysis.md` 优化入口 JS 与首屏全局上下文 | `system_test/performance/reports/前端性能测试报告.pdf`（历史基线） |
| SYS-003 | 真实 LAN 四客户端 + 两视口未测 | 未执行 | NFR-01 的“4 个 LAN 客户端”证据只有本机回环，不能代表局域网 | 在 4 台同网段机器运行 `nfr01_history.py --clients 4`，记录交换机端口速率与 RTT；浏览器两视口手工打开结果页 | `system_test/performance/gaps.md` |
| SYS-004 | SonarQube SAST 与 OWASP ZAP DAST 报告缺失 | 未执行 | 课程系统测试安全项无对应交付；无法证明中高危已分级 | 按课程要求跑 SonarQube、ZAP，导出 PDF/HTML，放置 `system_test/security/` 与 `docs/evidence/security/`（含 provenance 与截图），逐条分级并记录修复或例外理由；补越权/恶意上传/未授权访问业务场景 | [交付物盘点](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json)；未合入分支 `security-evidence-archive-ledger` `67e1baa5` 仅有离线核验器与空整改台账，无真实报告 |
| SYS-005 | 系统功能测试用例与执行记录 | 仅在未合入 PR #161 分支，且用例表缺来源列 | 当前基线没有系统功能测试交付；#161 分支 45/45 通过、20 张截图，但 `功能测试用例.xlsx` 无“来源”列且未签署，不计为当前完成 | 负责人在当前基线合入或重做含来源列的功能测试用例/执行记录并完成人工复核 | [版本对照](../docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json)、`#161 c8d57841` 分支 `system_test/functional/` |
| SYS-006 | 系统测试总结报告（人工撰写）缺失 | 未完成 | 课程要求人工撰写系统测试总结；`FINAL_REPORT.md` 明确只是任务级汇报 | 由组员基于 `docs/测试计划.md`、性能报告、缺陷记录与功能/补充测试人工撰写 `system_test/summary_report.md` | `system_test/performance/FINAL_REPORT.md` 首段 |
| SYS-007 | Chrome DevTools Performance 面板截图缺失 | 部分完成 | 前端性能报告只有 CDP trace 与页面截图，缺 DevTools 面板本身 | 打开 DevTools → Performance → 载入/重录并截图 | `system_test/performance/gaps.md` |
| SYS-008 | 系统功能补充测试（functional_supplement） | 仅在未合入分支且待人工审核 | 未合入分支 `functional-supplement-test-gaps` `a02c9e38` 有 FS-01～FS-13、8 张截图与结果（13/13 Passed），但 `humanReview` 为 pending，未合入 | 负责人完成人工复核签署并合入当前基线 | [交付物盘点](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json)、分支 `functional-supplement-test-gaps` |
| SYS-009 | 历史交付物版本绑定 | 单元覆盖率/说明、集成用例/报告/联调、性能报告绑定旧提交或旧契约 | 盘点标为 `historical`，不能代表当前基线；#158 分支集成报告绑定 199 操作但人工复核缺 54 项待签且未合入 | 组员决定是否在当前版本重跑集成/性能/单元交付或补充旧交付物与当前基线的对应说明；按 #158 方式补齐严格契约并由真人签署 | [交付物盘点](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json) |
| SYS-010 | Bug 清单缺少“来源”列 | 待补 | 课程要求 Bug 清单含来源标注；当前 `docs/缺陷记录.md` 表头无来源列 | 组员补充来源列/来源标注 | `docs/缺陷记录.md`、[交付物盘点](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json) |
| GAP-01 | 真实用户走查（A11-6，非开发者参与者） | 未执行 | 课程要求邀请未参与开发的同学实操，记录人数、完成情况、耗时、卡点；AI 不能代替 | 组员邀请 1–3 名未参与开发的同学，按 AC-F-01～AC-F-07 走一遍，记录实际结果 | `docs/测试计划.md` A11-6、[交付物盘点](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json) |
| GAP-02 | 验收方案与验收总结（人工撰写） | 未完成 | 课程明确规定不可由 AI 直接生成；当前只有事实包与用例台账 | 组员基于 `acceptance_test/team_handoff.md` 亲自撰写 `acceptance_plan.md` 与 `acceptance_report.md`，并签署结论 | `acceptance_test/team_handoff.md`、[交付物盘点](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json) |
| GAP-03 | 最终候选版本确认 | 待确认 | 证据绑定 `main 4153caf6` 产品基线；若换候选需重跑 | 组员确认后，在候选版本上执行 `node acceptance_test/scripts/run_acceptance.mjs` 并重新打包 | `run-summary.json`、[版本对照](../docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json) |

## 四、只读分支对照（未合入，不宣称完成）

| 目标 | 分支 | DOC-001 | DOC-002 | DOC-003 | DOC-004 | 说明 |
|---|---|---|---|---|---|---|
| `#158 abd22927` | `docs-q4-doc-001-003` | 通过（静态：README 57 = 代码 57） | 通过（人工契约 199、缺口 0） | 通过（死链已修复） | 不通过 | 未合入；集成报告 `humanReviewComplete=false`，缺 54 个操作人工复核；无系统功能测试/安全报告/验收人工文档；未在分支上启动服务，DOC-001 为静态核对 |
| `#161 c8d57841` | `fix/prediction-input-error-contract` | 不通过（README 41 ≠ 代码 57） | 通过（契约 145 + 缺口 54） | 不通过（`docs/项目文件索引.md:731` 死链） | 不通过 | 未合入；功能测试真实结构被识别（45 条、20 截图），但用例表缺“来源”列；安全报告与人工文档仍缺；无 `acceptance_test/` |

说明：分支对照详见 `docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json`。`#158`/`#161` 均未合入当前产品基线，本文件不把其通过项算作当前版本通过。

## 五、统计

- 本次验收发现产品功能缺陷：0 条（19 条浏览器用例、1 条指标复算、4 条文档检查均按实际执行；修正了验收用例自身对 v2 默认模型的错误假设，属于测试脚本适配，不是产品缺陷）。
- 文档门禁问题：4 条（DOC-001～004），其中 DOC-002 门禁通过但严格契约仍有 54 项缺口；DOC-004 为严重（交付完整性）。
- 待确认判据：3 条（MET-01、MET-02、MODEL-01）＋ 1 条范围确认（SCOPE-01）。
- 系统测试前置缺口：10 条（SYS-001～010）＋ 真实走查与人工报告 2 条（GAP-01、GAP-02）＋ 版本确认 1 条（GAP-03）。
- 按课程验收通过条件逐项看：
  - 核心功能 100% 通过：满足（17/17）。
  - 非核心功能通过率 ≥90%：满足（3/3，100%）。
  - 预测指标满足人工确认的需求门槛：**未满足/未确认**（MET-01 未签字）。
  - 致命/严重缺陷全部修复并复测通过：本次验收无产品功能缺陷；DOC-004、SYS-004、SYS-005 属交付完整性严重缺口，未关闭。
  - 一般遗留缺陷 ≤3 且有影响评估和修复计划：DOC-001、DOC-003、SYS-002、SYS-003 等一般项超过 3 条；均有影响与修复计划，仍需组员决定是否先修复。
  - 文档齐备：**不满足**（DOC-001、DOC-003、DOC-004、SYS-004～006、SYS-008～010、GAP-02）。
  - 验收结论明确：由组员撰写并签署。
