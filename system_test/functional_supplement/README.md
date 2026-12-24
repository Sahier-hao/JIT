# JIT 第二阶段功能测试补充套件

测试版本：`functional-supplement-v1`
被测基线：`main 4153caf6`（当前分支，不包含 PR #161 的未合入改动）
测试日期：2026-12-16 至 2026-12-17

本目录按第二阶段功能测试增量要求，在只读核查 PR #161（`c8d57841`）的 `system_test/functional/` 全套 FT-01 ~ FT-45、脚本、结果与截图后，只针对确有缺口的高价值场景补充独立编号用例 **FS-01 ~ FS-13**。与 PR #161 并存，不修改、不复制其分支与成果，也不依赖其未合入的 DEF-FT-01 修复。

## 交付物

| 文件 | 说明 |
|---|---|
| [功能测试补充用例.xlsx](功能测试补充用例.xlsx) | 13 条补充用例完整字段（需求、类型、场景性质、反向/重点、前置、输入、步骤、预期、实际、结果、证据、来源、脚本）、统计、覆盖矩阵与缺口对照 |
| [coverage_matrix.md](coverage_matrix.md) | FT-01 ~ FT-45 与 FS-01 ~ FS-13 覆盖矩阵、去重依据、反向比例核算、人工待办 |
| [results/results.json](results/results.json) | 机器可读执行结果（逐条实际输出、耗时、证据路径、环境与版本） |
| [results/results.md](results/results.md) | 执行结果与逐条实际输出摘要 |
| [evidence/screenshots/](evidence/screenshots/) | 脱敏浏览器截图证据（8 张，1440×900） |
| [prompts/functional_supplement_01.md](prompts/functional_supplement_01.md) | AI 来源说明、原始提示词与人工复核待办 |
| [scripts/run_core.mjs](scripts/run_core.mjs) | 核心隔离段自动化：FS-01 ~ FS-08（端口 19120 / 19121） |
| [scripts/run_preview.mjs](scripts/run_preview.mjs) | 持续审查预览隔离段自动化：FS-09 ~ FS-13（端口 19130 / 19131） |
| [scripts/supplement_lib.mjs](scripts/supplement_lib.mjs) | 公共运行库（进程管理、HTTP、结果记录、脱敏截图） |
| [scripts/build_report.py](scripts/build_report.py) | 汇总结果并生成 JSON / Markdown / Excel / 覆盖矩阵 |
| [defect_reproductions.md](defect_reproductions.md) | 本次执行发现的产品缺陷复现记录（本次无新增缺陷） |

## 结果摘要

- 补充用例：**13** 条，**13 Passed / 0 Failed**；功能点测试 5、异常处理及容错性测试 6、业务流测试 2。
- 场景性质：正常 4、异常 6、边界 3；反向用例 **9/13（69.2%）**；重点标记 **7** 条。
- 与 #161 合并核算反向用例：**28/58（48.3%）**，不低于 30% 的口径见 `coverage_matrix.md`。
- 来源：全部 `[AI生成]`；核心业务断言、截图真实性与最终采纳已由审核人荀浩于 2026-12-18 逐条复核确认。。
- 范围与去重：#161 的 45 条全部通过（含 20 张截图）；补充用例只覆盖其未覆盖的配额/边界、管理训练工作台、模型停用历史、GitHub Check 边界、管理员报告/模型详情、DeepSeek 密钥与 AI 建议、离线报告与篡改拒绝。逐项对照见 `coverage_matrix.md`。
- 产品缺陷：本次执行未发现新增产品缺陷；详细边界与复现说明见 `defect_reproductions.md`。未修改产品源码或公共缺陷台账。

## 运行方式

前置条件（与仓库现有测试约定一致）：

- Windows PowerShell 7 / Node.js；`frontend/node_modules` 已安装；
- `backend/.venv` 已安装 `backend/requirements.txt` 依赖；
- 端口 `19120/19121`（核心段）与 `19130/19131`（预览段）空闲；
- 两段均只使用一次性临时目录库、模型副本、数据集副本与一次性账户，不读写开发目录 `backend/storage/catalog.sqlite3`；预览段临时根目录在清理时删除。

```powershell
# 1) 核心隔离段（FS-01 ~ FS-08，约 75 秒）
node system_test/functional_supplement/scripts/run_core.mjs

# 2) 持续审查预览隔离段（FS-09 ~ FS-13，约 85 秒）
node system_test/functional_supplement/scripts/run_preview.mjs

# 3) 生成汇总结果、覆盖矩阵与 Excel
python system_test/functional_supplement/scripts/build_report.py
```

说明：

- `run_core.mjs` 使用 `frontend/e2e/server.py`（启用 `JIT_E2E_PREDICTION_MODE=1` 与 `JIT_E2E_TRAINING_EVALUATION_MODE=1`）启动隔离后端，前端使用 Vite 开发服务。
- `run_preview.mjs` 使用 `backend/tests/project_review_preview.py` 的临时目录、真实 Git 夹具与真实模型推理，GitHub 响应受控，DeepSeek 使用该测试服务内置的本地 `MockTransport`（`/__test/seed-deepseek`），**不访问真实 DeepSeek、GitHub 或外部网络**。
- 可临时设置 `SUPPLEMENT_ONLY=FS-03,FS-11` 只执行指定编号用于调试；正式结果由完整套件重跑生成。
- 运行期临时目录 `_run/` 与运行日志不进入版本控制，也不属于归档证据；证据为 `results/`、`evidence/screenshots/` 与 `docs/evidence/functional-supplement-tests/` 中的冻结快照。

## 覆盖与边界

已覆盖（详见 `coverage_matrix.md` 第 3~4 节）：

- 数据版本 20 个名额边界、共享版本不占名额、超限拒绝与删除恢复（FS-01）。
- 训练切分/未知预设/比例越界、未知方法、未声明/越界/超用户上限参数、5 方法配额与活动实验并发拒绝（FS-02）。
- 预测阈值 0/1 边界与 7 类非法阈值/缺参拒绝（FS-03）。
- 无标签 CSV 空文件、仅表头、非 UTF-8、重复标识、标签列、空表头与 20000/20001 行边界（FS-04）。
- 管理训练任务列表/详情/返回清理/刷新恢复与未授权访问边界（FS-05）；取消、显式重试、父任务保留与二次取消（FS-06）。
- 默认模型停用拒绝、非默认模型停用后新预测拒绝、旧批次保留与恢复后同输入同分（FS-07）。
- GitHub Check 发布默认关闭、非所有者/匿名/缺确认/非法字段/未关联账户拒绝边界（FS-08）。
- 管理员多项目实验报告只读核查与模型收益详情（FS-09）。
- DeepSeek 未接入拒绝、密钥格式/固定地址边界、脱敏保存、跨账户与管理员隔离、日志明文检查（FS-10）。
- AI 修复建议生成、刷新复用、删除密钥保留建议、提交级建议不混入 `llm`（FS-11）。
- 固定 PR 离线分析包下载、身份核对与 CLI 只读报告（FS-12）；篡改内容与模型身份不一致拒绝生成报告（FS-13）。

仍需人工/外部环境（不计入自动化通过）：

1. 人工逐条复核核心业务断言、截图与来源比例，完成审核记录与签署；测试计划/总结不代写。
2. 真实 DeepSeek 调用（需环境变量 `JIT_DEEPSEEK_TEST_KEY`）与真实供应商 401/402/429/超时行为；当前仅本地 MockTransport。
3. 真实 GitHub App 权限与公开仓库 GitHub Check 发布；当前仅验证未配置外部凭据时的开启/拒绝边界。
4. VS Code 扩展宿主/VSIX 安装与交互；当前仅验证离线分析包与 CLI 报告消费。
5. 管理员实验运行台账 UI 操作、研究模型生命周期发布审批/回退、真实 GitHub 限流/作者协作；真实用户走查与移动端专项不纳入本轮范围（负责人确认，2026-12-23；课程考核未要求真实用户走查，可用性/界面已由自动化验收 AC-U-01～AC-U-05 与功能测试覆盖）。
6. #161 原表缺少来源列/重点列/功能测试提示词归档的问题只做如实核查记录，未修改其分支与文件；2026-12-23 已补写明确标注为事后重构的说明 `system_test/prompts/functional_suite_01.md`（非原始原文，原始提示词未保存的事实不变）。

## 证据与版本

- 测试版本标识：`functional-supplement-v1`；产品基线 `main 4153caf6`。
- 持久证据快照：`docs/evidence/functional-supplement-tests/`（含本套件结果、覆盖矩阵、截图、命令与真实输出摘要及冻结清单）。
- 截图均为无头 Edge 真实页面截图，仅包含一次性随机测试账户与本地夹具；不含密钥明文、私有仓库数据、数据库行、模型权重或本机绝对路径。
