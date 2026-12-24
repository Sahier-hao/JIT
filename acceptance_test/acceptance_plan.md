# 验收测试方案

> 文档状态：**定稿（2026-12-18；2026-12-22 按人工审核意见修订）**。
>
> 小组名称：厚积薄发
>
> 依据：《软件缺陷预测系统测试考核说明》第五章（验收测试）、《2026-2027-1 软件开发与测试综合实训 项目要求》、`docs/产品需求文档.md`、`docs/当前产品.md`、`docs/测试计划.md`。

## 1. 验收概述

- **验收对象**：JIT 缺陷预测与提交评审 Web 系统（前后端分离；用户工作区、管理工作区、离线分析包与 CLI 报告等）。
- **验收性质**：系统测试通过后、正式交付前的最终确认，站在最终用户与验收方视角验证系统是否满足业务需求与验收标准。
- **验收依据与追踪**：需求 → 验收标准 → 用例 → 证据 → 缺陷的对应关系见 `acceptance_test/requirements_traceability.md`；用例台账与执行记录见 `acceptance_test/acceptance_cases.md`；缺陷与缺口见 `acceptance_test/defect_residual.md`。
- **候选版本**：
  - 产品基线：`origin/main` @ `6aa850b6`（2026-12-17 合并 PR #158–#168）
  - 整合验收执行基线（历史）：`phase3-integration-candidate` @ `984f5449`（已随 PR #166 合入 `origin/main`，证据包 `docs/evidence/acceptance-test-20261217-integrated/`）
  - 定稿验收基线：`main` @ `6aa850b6`（2026-12-18 完整重跑，`run-summary.json` generatedAt `2026-12-18T04:08:13Z`）；定稿证据包 `acceptance_test/execution_records/`（对应仓库 `docs/evidence/acceptance-test-20261218/`，含 `verification.json`、`MANIFEST.sha256` 与 functional/data/ui/metrics/docs/screenshots）
  - 若组员确认最终候选为其他提交，需在该候选上重新执行 `node acceptance_test/scripts/run_acceptance.mjs` 并重新打包证据。

## 2. 验收范围

### 2.1 纳入验收

| 验收类别 | 范围 | 对应用例 |
|---|---|---|
| 功能验收 | 注册/登录、数据导入与校验、模型选择与身份固化、单条与批量预测、结果展示与重开、导出、错误恢复、无标签 CSV、项目分支分析、用户训练与模型登记、文档中心与上下文帮助 | AC-F-01～AC-F-10、AC-U-05 |
| 数据验收 | 上传数据对账、界面/API/导出逐条一致、冻结测试分区评估、账户数据隔离 | AC-D-01～AC-D-04 |
| 用户界面验收 | 桌面页面完整性、390×844 窄屏可用性、空状态与失败恢复、键盘可达性 | AC-U-01～AC-U-04 |
| 指标复算 | 冻结测试分区独立复算模型指标，与产物指标及 API 评估对照 | AC-M-01 |
| 文档验收 | 部署说明可执行、OpenAPI 与真实路由一致、文档链接可解析、四类测试交付物齐备 | AC-DOC-01～AC-DOC-04 |

### 2.2 不纳入本方案

- 服务端性能、前端性能、SonarQube/ZAP 安全扫描与性能缺陷闭环由系统测试承担，本方案仅引用其结论作为验收前置证据。
- 真实 DeepSeek 外部调用、真实 GitHub 网络限流与真实作者协作、VS Code 扩展宿主/VSIX 安装与交互不在本轮自动化验收范围内，作为已知边界记录。
- 真实用户走查（A11-6）不纳入本轮范围（负责人确认，2026-12-23）：课程考核未要求真实用户走查；可用性/界面已由自动化验收 AC-U-01～AC-U-05（桌面页面、窄屏、空状态与失败恢复、键盘可达性、文档中心）与功能测试覆盖；不再将其列为未完成遗留或整改要求。

## 3. 验收标准与阈值

### 3.1 验收通过条件（依据考核说明 5.1）

| 条件 | 要求 |
|---|---|
| 功能验收 | 所有核心功能验收项 100% 通过；非核心功能验收项通过率 ≥90% |
| 缺陷预测准确性 | 使用标准测试数据集的预测准确率达到需求文档中规定的阈值 |
| 无致命/严重缺陷遗留 | 系统测试中发现的致命和严重级别 Bug 必须全部修复并回归验证通过 |
| 一般缺陷遗留 | 遗留的一般级别 Bug 不超过 3 个，且有明确修复计划和影响评估 |
| 文档完整 | 用户手册、API 文档、部署说明、全部测试交付物齐备 |
| 验收结论明确 | 给出“验收通过”或“验收不通过”的明确结论 |

### 3.2 模型指标口径

- 数据集：冻结测试分区 `test`，共 **1,358 条**（471 正例 / 887 负例），成员 SHA-256 `4147c223…`，切分预设 `temporal-70-15-15`。
- 阈值：0.50。
- 指标（复算与产物/API 完全一致）：

| Accuracy | Precision | Recall | F1 | ROC-AUC | AP |
|---:|---:|---:|---:|---:|---:|
| 72.90% | 64.35% | 49.04% | 55.66% | 76.55% | 62.90% |

- **MET-01（验收人确认）**：正式 PRD 未定义 accuracy 硬门槛，课程举例“准确率 ≥80%”不是正式需求。验收口径（验收人荀浩，2026-12-18 确认）：以冻结测试分区指标与 `jit-release-v1` 发布资格（AP、ROC-AUC、Recall@20%LOC/Popt；该模型发布报告 `qualified=true`，宏平均 Popt 0.9077 高于时间 0.5955 / 随机 0.4993）作为模型效果证据，**accuracy 仅作诊断，不作为 80% 硬门槛**。
- 独立复算：joblib 加载冻结模型产物 → 对 `test-input.json` 重新打分 → scikit-learn 复算，参考预测最大差 0，六项指标最大差 0。

### 3.3 判定方式

- 每条验收用例标注“通过”或“不通过”，不使用“部分通过/待定”。
- 核心业务断言按课程 AI-R4 由组员逐条复核并签字；验收用例来源标注见 `acceptance_test/acceptance_cases.md`。
- 文档门禁作为验收前置条件，由 `acceptance_test/scripts/inventory_deliverables.py`、`verify_docs_commands.py`、`check_openapi_paths.py`、`check_docs_links.py` 检查。

## 4. 验收环境与人员

### 4.1 验收环境

| 项 | 值 |
|---|---|
| 前端 | 生产构建 `npm run build` + `vite preview`（默认端口 4283；2026-12-18 定稿重跑使用端口 4483，见 `execution_records/run-summary.json`），非开发服务器 |
| 后端 | 隔离 FastAPI（默认端口 4284；2026-12-18 定稿重跑使用端口 4484，文档门禁命令使用 4499），独立 SQLite、模型产物副本、数据集副本，不写默认开发库 |
| 模型 | 仓库内置模型包恢复的 17 个模型（9 个六字段模型 + 8 个 `kamei14-git-v2` 模型） |
| 数据 | 冻结数据集 `jit-current-v2-pooled-2022-01-01_2024-12-25`（9,041 条，3,056 正例）；导入夹具 9 行（6 纳入 / 3 排除） |
| 浏览器 | Microsoft Edge（Playwright Chromium 通道），桌面 1440×900、窄屏 390×844 |
| 账号 | 一次性临时库中的测试账号，不含真实用户数据 |
| 机器 | Windows 11；Python 3.14、Node 24；隔离临时根由验收脚本创建与清理 |

### 4.2 人员角色

| 角色 | 姓名 | 职责 |
|---|---|---|
| 验收负责人 | 荀浩 | 确认验收范围、阈值口径与最终结论，组织验收 |
| 验收执行/测试负责人 | 荀浩 | 执行验收用例、复算指标、维护执行记录 |
| 文档/流程负责人 | 荀浩 | 核对文档门禁、交付物盘点与证据打包 |
| 审核/复核人 | 荀浩 | 按 AI-R3/AI-R4 复核核心断言并签字 |

> 复核记录：集成测试复核已由荀浩于 2026-12-18 完成（199 操作）；功能测试（FT/FS）与验收用例核心断言复核记录见对应交付文档。

## 5. 验收进度安排

| 阶段 | 内容 | 时间 | 状态 |
|---|---|---|---|
| 1 | 验收用例与执行记录（24 条，19 条浏览器用例 + 1 条指标复算 + 4 条文档门禁） | 2026-12-17 | 已完成 |
| 2 | 缺陷与交付物盘点、文档门禁核对、证据打包 | 2026-12-17 | 已完成（DOC-004 未通过） |
| 3 | 复核记录、来源列与 Bug 清单补齐 | 2026-12-18 | 已完成 |
| 4 | 三份人工文档定稿与签署（本文件、验收总结、系统测试总结） | 2026-12-18 | 已完成 |
| 5 | 安全扫描（SonarQube/ZAP，2026-12-18 真实执行并核验；2026-12-23 同参数重扫补录 SonarQube 48 条全量明细并逐条分级）与验收前置缺口复核；DOC-004 仍不通过（交付物 26 项全部 present；人工事项按盘点口径 present 7 / pending-signature 1 / missing 1；整改台账 53 条已于 2026-12-23 经荀浩确认按 accepted-exception 收口；前后端联调与性能报告均已 2026-12-23 在候选 `6aa850b6` 重跑绑定），最终结论已签署（验收通过） | 2026-12-18（2026-12-23 补录） | 已完成（遗留见 `acceptance_report.md` 第 7 节） |

## 6. 风险与前置条件

| 编号 | 事项 | 影响 | 处理建议 |
|---|---|---|---|
| MET-01 | 准确率/召回率门槛已由验收人确认 | 口径见第 3.2 节（验收人荀浩，2026-12-18） | 已在第 3.2 节记录 |
| DOC-004 | 四类交付物盘点未齐备（随包 `verification.json`：present 26 / historical 0；人工事项 9 项 present 7 / pending-signature 1 / missing 1） | 不满足“文档完整”条件 | 2026-12-23 复核：验收执行记录已随 2026-12-18 证据包绑定 6aa850b6；服务端/前端性能测试报告与前后端联调截图/网络记录已于 2026-12-23 在候选 `6aa850b6` 重跑并绑定，26 项交付物全部 present；剩余人工事项 pending-signature 1（安全报告真实性与整改人工确认；整改台账 53 条已于 2026-12-23 经荀浩确认按 accepted-exception 收口，盘点脚本仍按固定口径记 pending-signature，未重跑盘点）、missing 1（验收准确率/召回率门槛确认 MET-01 补录） |
| SYS-004 | SonarQube/ZAP 扫描报告缺失（12-17 时状态） | 系统测试安全项无法得分，验收前置证据不足 | 2026-12-18 真实扫描已完成并 `verified`；2026-12-23 同参数重扫导出 SonarQube 48 条全量明细并逐条分级；台账共 53 条（5 条 ZAP + 48 条 SonarQube），2026-12-23 经负责人荀浩确认全部按 accepted-exception 收口（逐条填写例外理由，保留修复建议，未修改产品代码、无 fixed） |
| SYS-009 | 历史交付物版本绑定 | 已闭环（26 项交付物全部 present） | 单元覆盖率/说明、集成报告、验收用例 2026-12-18 绑定；服务端/前端性能报告与前后端联调截图/网络记录 2026-12-23 在候选 `6aa850b6` 重跑并绑定；验收执行记录已随 2026-12-18 证据包绑定 |
| SYS-003/SYS-007 | 真实 LAN 四客户端性能测试不纳入本轮范围（负责人确认，2026-12-23）；保留本机回环重跑事实（单客户端 230.58 ms、4 客户端墙钟 1,720.05 ms、最大 540.96 ms，均完整取回 1,853 条），未在 4 台同网段真实 LAN 机器上复测，不再列为待补/遗留/风险；Chrome DevTools Performance 面板截图已基于 `system_test/performance/traces/` 的 6 份 trace 于 2026-12-22 补采（`performance/results/frontend/devtools-performance-*.png`） | 不纳入本轮范围（负责人确认，2026-12-23），不列为待补/遗留/风险 | 不纳入本轮范围（负责人确认，2026-12-23） |
| GAP-01 | 真实用户走查（A11-6）不纳入本轮范围（负责人确认，2026-12-23）；课程考核未要求真实用户走查，可用性/界面已由自动化验收 AC-U-01～AC-U-05（桌面页面、窄屏、空状态与失败恢复、键盘可达性、文档中心）与功能测试覆盖；盘点中 `real_user_walkthrough` 的 present 为演示走查文件名误匹配，不作为真实用户走查证据 | 不纳入本轮范围（负责人确认，2026-12-23），不列为未完成遗留或整改要求 | 不纳入本轮范围（负责人确认，2026-12-23） |
| SCOPE-01 | 最终候选版本尚未由组员确认 | 证据绑定提交可能与最终候选不一致 | 当前定稿绑定 `main @ 6aa850b6`（PR #158–#168 已合并）；确认候选，若更换则在最终候选重跑并重新打包 |

## 7. 验收执行方式与证据

```bash
# 一键复跑：生产构建 + 隔离环境 + Playwright + 指标复算 + 文档检查
node acceptance_test/scripts/run_acceptance.mjs

# 指标独立复算
python acceptance_test/scripts/recompute_metrics.py --artifact-root <隔离模型根> --output acceptance_test/execution_records/metrics/recomputation.json

# 文档与交付物门禁
python backend/scripts/check_docs_links.py
python backend/scripts/check_openapi_paths.py
python acceptance_test/scripts/inventory_deliverables.py --output acceptance_test/execution_records/docs/deliverables-inventory.json

# 脱敏证据打包
python acceptance_test/scripts/package_evidence.py
```

- 用例台账与逐条结果：`acceptance_test/acceptance_cases.md`
- 需求追踪矩阵：`acceptance_test/requirements_traceability.md`
- 缺陷与缺口评估：`acceptance_test/defect_residual.md`
- 脱敏证据包：`acceptance_test/execution_records/`（对应仓库 `docs/evidence/acceptance-test-20261218/`，候选 `main @ 6aa850b6`；含 `verification.json`、`run-summary.json`、`MANIFEST.sha256` 与 functional/、data/、ui/、metrics/、docs/、screenshots/、downloads/）；12-17 历史证据 `docs/evidence/acceptance-test-20261217-integrated/` 仅保存在仓库，未随包打包

## 8. 签署

撰写人：荀浩　日期：2026-12-18

验收负责人：荀浩　日期：2026-12-18

修订：荀浩　日期：2026-12-22