# 组员撰写验收方案与总结所需材料（第二阶段）

> 按课程 AI-R5，`acceptance_plan.md` 与 `acceptance_report.md` **必须由组员人工撰写**，AI 不能代写结论。本文件只列事实、数据、状态、链接和待办，供组员直接引用或核对；不构成验收方案或验收总结。

## 一、组员必须亲自完成的事项

| 事项 | 产出 | 说明 |
|---|---|---|
| 确认最终候选版本 | 在验收方案中写明 commit / 分支 | 本次实测产品基线 `main` @ `4153caf6`；验收工具分支 `acceptance-stage2-tooling-docs-regression` 不改变产品代码；#158 `abd22927` 与 #161 `c8d57841` 未合入。若选其他候选，先重跑脚本 |
| 确认验收范围 | 验收方案“范围”一节 | 本批 29 条追踪需求中 23 条有对应用例；R-24/R-25/R-28 为范围/前置缺口；PRD 历史状态与当前实现的差异见 `requirements_traceability.md` 第三节 |
| 确认准确率/召回率门槛 | 验收方案“判据”一节并签字 | 当前实测 Accuracy 72.90%、Recall 49.04%（阈值 0.50）；正式 PRD 无门槛（MET-01）；当前 v2 默认候选为 MLP，冻结指标绑定逻辑回归产物（MODEL-01） |
| 撰写验收方案 | `acceptance_test/acceptance_plan.md` | 必须人工撰写：验收概述、范围与不纳入项、验收标准与阈值、环境与版本、人员角色、进度、风险与前置条件 |
| 撰写系统测试总结 | `system_test/summary_report.md` | 必须人工撰写；`system_test/performance/FINAL_REPORT.md` 明确只是任务级汇报，不能替代 |
| 执行/见证真实用户走查 | 走查记录 | 邀请 1–3 名未参与开发的同学，按 AC-F-01～AC-F-07 操作；记录人数、完成情况、耗时、卡点（A11-6） |
| 复核核心断言 | 在 `acceptance_cases.md` 第三节逐条签字 | 模型身份、单/批同分、精度容差、测试分区指标与模型绑定、账户隔离、训练产物归属 |
| 复核功能测试与补充测试 | 审核记录 | #161 功能测试 45 条与补充测试 FS-01～FS-13 均在未合入分支且待人工审核；#161 用例表还缺“来源”列；合入前需补齐并签署 |
| 提供真实安全扫描报告 | SonarQube PDF + ZAP HTML/证据/provenance | 当前只有未合入的 `security-evidence-archive-ledger` 脚手架与空整改台账，不含真实报告 |
| 决定文档与历史交付物处理 | 整改清单 | DOC-001、DOC-003、DOC-004、SYS-001/002/003/005/008/009/010 未关闭；历史单元/集成/性能交付物需决定重跑或补充绑定说明 |
| 撰写验收总结 | `acceptance_test/acceptance_report.md` | 必须人工撰写并签署结论：执行汇总、逐项结果、指标、缺陷遗留、文档完整性、结论（通过/不通过）、整改要求 |

## 二、可直接引用的事实

### 版本与环境

- 产品基线：`main` @ `4153caf6110af330ac66d7b30ce8118bcf90d640`；执行分支：`acceptance-stage2-tooling-docs-regression`（验收工具/文档/证据改动）。
- 前端生产构建（`npm run build`）+ `vite preview`（端口 4283）；后端隔离 FastAPI（端口 4284）；独立 SQLite；从仓库模型包恢复 17 个模型；数据副本位于 `backend/.cache/acceptance-runtime/`。
- 执行日期：2026-12-17（本地时间）；浏览器 Edge（Playwright Chromium 通道）；视口 1440×900、390×844。
- 模型：`jit-nine-models-v1.zip` 9 个六字段模型 + `jit-current-v2-models-v1.zip` 8 个 v2 模型；冻结指标显式选择 `kamei14-git-v2` 逻辑回归（`logistic-regression-l2-v1`），复算产物 `jit-current-v2-pooled-logistic-regression-l2-v1`。

### 用例执行汇总

| 类别 | 总数 | 已执行 | 通过 | 不通过 | 未执行 |
|---|---:|---:|---:|---:|---:|
| 功能验收 | 10 | 10 | 10 | 0 | 0 |
| 数据验收 | 4 | 4 | 4 | 0 | 0 |
| 界面验收 | 5 | 5 | 5 | 0 | 0 |
| 指标复算 | 1 | 1 | 1 | 0 | 0 |
| 文档验收 | 4 | 4 | 1 | 3 | 0 |
| 合计 | 24 | 24 | 21 | 3 | 0 |

- 核心功能：17/17 通过（100%）。
- 非核心功能：3/3 通过（100%）。
- 文档门禁：1/4 通过（DOC-002）；DOC-001、DOC-003、DOC-004 不通过。

### 核心业务闭环证据

| 环节 | 实测 | 证据 |
|---|---|---|
| 登录/注册 | 注册成功；错误密码提示“账户名或密码不正确”；正确密码恢复 | `functional/login.json`、AC-F-01 截图 |
| 数据上传 | 错误表头被拒；合法 CSV 登记 1 个版本：原始 9 行、纳入 6 行、正例 3；三类排除各 1 | `functional/import-dataset.json`、AC-F-02 截图 |
| 选择模型 | 选定“逻辑回归 · 六字段”；请求与响应 `modelId`（`5b608a1c…`）与 `runId` 相同 | `functional/prediction-batch.json` |
| 执行预测 | 批量 6 条；首行 0.0200；单条同记录 0.0200（API 全精度 0.0199805318…） | `functional/prediction-batch.json`、`functional/single-prediction.json` |
| 查看结果 | 刷新前后 0.0200；刷新期间预测 POST 0 次；历史重开成功 | `functional/reopen.json` |
| 导出文件 | 6 行；表头含记录/分数/分类/标签/6 特征；与 API 最大差 3.70e-9（8 位小数） | `functional/export.json`、`downloads/` |
| 异常恢复 | 缺列 CSV 提示“CSV 缺少入模字段：ld”；换文件成功；无标签批次不提供评估 | `functional/unlabeled.json` |
| 模型身份 | 非默认决策树模型 `0dbe0a1a…`；请求/响应/结果/重开一致 | `functional/model-identity.json` |
| 项目分析 | 本地 7 条提交全部分析出分；模型为 `kamei14-git-v2`（本次为 FT-Transformer） | `functional/project-analysis.json` |
| 训练登记 | 逻辑回归训练成功；登记模型 `mine=true`；切分 `temporal-70-15-15` | `functional/training-registration.json` |

### 数据对账与指标

- 导入数据：原始 9 / 原始正例 4 / 纳入 6 / 正例 3；排除 `noAddedLines=1`、`tooMuchChurn=1`、`tooManyFiles=1`；CSV SHA-256 `6155f38b…`。
- 三方一致：界面 4 位小数与 API 差 0；导出 8 位小数与 API 最大差 3.70e-9。
- 冻结测试分区：1,358 条（471 正 / 887 负），成员 SHA-256 `4147c223…`，预设 `temporal-70-15-15`。
- 阈值 0.50：TP 231 / FP 128 / TN 759 / FN 240；Accuracy 72.90%、Precision 64.35%、Recall 49.04%、F1 55.66%、ROC-AUC 76.55%、AP 62.90%。
- 独立复算：参考预测最大差 0；六项指标最大差 0；API 混淆矩阵与计数一致；Accuracy 对照一致。
- `jit-release-v1`：内置 v2 模型包带 8 份发布资格报告，默认候选为 MLP；该口径不使用 accuracy。

### 界面与文档

- 桌面 9 个路由：标题与实质内容可见；无 `U+FFFD` 乱码；无页面级横向溢出。
- 390×844 6 个页面：无横向溢出；“导入数据集”“开始批量预测”可见；移动导航可用。
- 键盘：Tab/Enter 完成登录；Enter 打开导入对话框；Esc 关闭；焦点回到“导入数据集”。
- 文档中心：四组入口齐全；“完成第一次 PR 审查”可打开；搜索“召回”1 条结果；`#/docs/reading-results?section=commit-score` 深链接可定位；顶栏文档入口新标签页打开。
- 文档门禁：DOC-002 通过（199 操作 = 人工契约 145 + 缺口清单 54）；DOC-001 失败（README 41 vs 代码 57）；DOC-003 失败（`docs/项目文件索引.md:731` 死链）；DOC-004 失败（盘点见下）。

### 交付物盘点结果

- 26 项交付物：9 `present`、7 `historical`、3 `unmerged-branch`、2 `pending-signature`、5 `missing`、0 `directory-only`。完整清单见 `docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json`。
- `historical`（绑定旧版本）：覆盖率报告、单元测试说明与来源统计（提交 `420696fa`）、接口测试用例集/脚本、接口测试报告（旧契约 122/145 操作 vs 当前 145/199）、前后端联调截图/网络记录（`bf2f42ea`）、服务端/前端性能测试报告（`02d4ac8`）。
- `unmerged-branch`：系统功能测试用例与执行记录（仅 PR #161 `c8d57841`，45/45 与 20 截图，但用例表缺来源列）；系统功能补充测试（仅分支 `functional-supplement-test-gaps` `a02c9e38`，13/13 与 8 截图，humanReview pending）。
- `pending-signature`：Bug 清单（`docs/缺陷记录.md` 缺来源列）、验收用例（全部 `[AI生成]`，核心断言待组员复核签字）。
- `missing`：SonarQube 报告、OWASP ZAP 报告（只有未合入安全脚手架分支，无真实报告）、系统测试总结（仅任务级 `FINAL_REPORT.md`）、验收方案、验收总结。
- 人工事项 9 项：4 missing、3 pending-signature、1 unmerged-branch、1 historical；未完成人工方案/总结、安全真实性确认、真实用户走查与门槛确认。

### 只读分支对照（未合入）

- `#158 abd22927`（`docs-q4-doc-001-003`）：DOC-001 通过（静态 57=57）、DOC-002 通过（严格契约 199、缺口 0）、DOC-003 通过、DOC-004 不通过（无系统功能测试/安全报告/验收材料，集成报告缺 54 项人工复核）；`unmerged=true`，`claimComplete=false`。
- `#161 c8d57841`（`fix/prediction-input-error-contract`）：DOC-001 不通过（41 vs 57）、DOC-002 通过（145+54）、DOC-003 不通过（731 死链）、DOC-004 不通过（功能测试缺来源列且分支未合入，安全/人工仍缺）；`unmerged=true`，`claimComplete=false`。

## 三、证据索引

- 用例台账：`acceptance_test/acceptance_cases.md`
- 需求矩阵：`acceptance_test/requirements_traceability.md`
- 缺陷与缺口：`acceptance_test/defect_residual.md`
- 持久证据：`docs/evidence/acceptance-test-20261217/`
  - 截图：`screenshots/`
  - 导出 CSV：`downloads/`
  - 用例 JSON：`functional/`、`data/`、`ui/`
  - 指标复算：`metrics/recomputation.json`
  - 文档检查：`docs/docs-commands.json`、`docs/docs-links.json`、`docs/openapi-paths.json`
  - 交付物盘点：`docs/deliverables-inventory.json`
  - 多版本对照：`docs/doc-gates-by-version.json`
  - 运行摘要：`run-summary.json`
  - 机器核验清单：`verification.json`
  - 校验清单：`MANIFEST.sha256`
- 系统测试证据：`system_test/performance/`（历史基线）、未合入分支 #161/#158 与 `functional-supplement-test-gaps`、`security-evidence-archive-ledger`。
- 复跑命令：`node acceptance_test/scripts/run_acceptance.mjs`；工具自测 `python acceptance_test/scripts/test_tooling.py`。

## 四、待组员决定的问题（建议在验收方案中逐条写结论）

1. 最终候选版本采用当前 `main 4153caf6`，还是先合入 #158/#161 后再验收？若换候选，是否接受重跑并替换本批证据？
2. 验收准确率/召回率门槛采用多少？是否采用课程举例 80%、产品 `jit-release-v1` 口径，或两者并列？冻结指标是否继续绑定 `kamei14-git-v2` 逻辑回归产物（当前默认候选为 MLP）？
3. 文档与交付物缺口 DOC-001/DOC-003/DOC-004、SYS-004～006/008～010 是先补齐再验收，还是记录为遗留并附整改计划？
4. 历史单元/集成/性能交付物是当前版本重跑，还是保留历史记录并补充与当前基线的对应说明？
5. 功能测试（#161）与补充测试（`functional-supplement-test-gaps`）由谁补齐来源列、完成人工复核并合入？安全扫描由谁提供真实报告？
6. 真实用户走查由谁组织、邀请几人、何时完成？记录放在哪个证据目录？

## 五、AI 使用边界

- 本目录的用例、脚本、证据整理均为 `[AI生成]`；人工审核状态为“待组员逐条审核”。来源与提示词见 `prompts/`。
- 核心断言（模型身份、同分、精度容差、测试分区指标与模型绑定、账户隔离、训练产物归属）需组员按 AI-R4 逐条复核并签字。
- `acceptance_plan.md`、`acceptance_report.md`、`system_test/summary_report.md` 与最终“通过/不通过”结论必须由组员人工撰写；AI 不代写、不代替签署。本次已遵守：未创建上述人工文档，未修改 `system_test/`、生产代码、其他工作区或正式数据。
