# 第二阶段功能测试补充证据（functional-supplement-v1）

- 对应 OpenSpec 变更：`add-functional-supplement-tests`（已归档为 `openspec/changes/archive/2026-12-17-add-functional-supplement-tests`）
- 测试版本：`functional-supplement-v1`
- 被测产品基线：`main 4153caf6`（不包含 PR #161 的未合入改动）
- 测试日期：2026-12-16 至 2026-12-17
- 来源：全部补充用例 `[AI生成]`；原始提示词见 `prompts/functional_supplement_01.md`；人工审核与签署 **pending**（未代签）

## 1. 范围与与 #161 的去重依据

只读核查 PR #161（`fix/prediction-input-error-contract`，提交 `c8d57841`）的 `system_test/functional/` 全部文件：45 条 FT 用例、README、报告、缺陷记录、2 个执行脚本、结果 JSON/Markdown/日志与 20 张截图（1440/390 视口）。#161 的 45/45 条全部通过，并记录 DEF-FT-01（D-006，由 #161 修复，本分支未包含该未合入修复）。本补充套件**不修改、不复制其文件，也不依赖该修复**，只针对其未覆盖的高价值缺口在 `system_test/functional_supplement/` 以独立编号 FS-01 ~ FS-13 补充。

#161 原表没有课程要求的“来源”列、逐条重点标记列，目录内也没有功能测试提示词归档；`coverage_matrix.md` 如实标注“未标注”，不替其补写。缺口对照与完整矩阵见 [coverage_matrix.md](coverage_matrix.md)。

| 缺口 | #161 覆盖情况 | 补充编号 |
|---|---|---|
| 数据版本 20 个名额上限、共享不占名额、删除恢复 | FT-15 仅导入 1 个版本；FT-37 仅非法 CSV | FS-01 |
| 训练切分/未知预设/参数/用户上限/活动实验并发配额 | FT-38 仅 70/20/20 合计 110% 被拒 | FS-02 |
| 预测阈值 0/1 边界与非法阈值 | FT-21/FT-28 只用 0.5 | FS-03 |
| 无标签 CSV 空文件/表头/编码/重复标识/标签列/20000 行边界 | FT-22 仅 2 行合法 CSV；FT-28 缺列提示 | FS-04 |
| 管理训练工作台列表/详情/取消/重试与未授权访问 | FT-30 仅导航；FT-24/40 仅用户训练 API | FS-05、FS-06 |
| 模型停用历史保留、默认模型不可停用与禁止静默替换 | FT-19 仅列表消失/恢复；FT-39 不存在模型 | FS-07 |
| GitHub Check 发布默认关闭、权限与确认边界 | 未覆盖 | FS-08 |
| 管理员多项目实验报告只读与模型详情收益 | FT-30 未打开报告详情 | FS-09 |
| DeepSeek 密钥安全与 AI 修复建议 | 报告明确未纳入 | FS-10、FS-11 |
| 离线分析包、CLI 报告与篡改/身份不一致拒绝 | 未覆盖 | FS-12、FS-13 |

## 2. 验证命令与真实结果

完整命令输出见 [verification.txt](verification.txt)。

```powershell
node system_test/functional_supplement/scripts/run_core.mjs       # 8 passed / 0 failed
node system_test/functional_supplement/scripts/run_preview.mjs    # 5 passed / 0 failed
python system_test/functional_supplement/scripts/build_report.py  # 13 cases, 13 passed, 0 failed
openspec validate add-functional-supplement-tests --strict        # valid
openspec archive add-functional-supplement-tests -y               # archived as 2026-12-17-add-functional-supplement-tests
openspec validate system-functional-test-delivery --type spec --strict  # valid
```

最终执行摘要：

```text
[done] core 共 8 条，通过 8，失败 0
[done] preview 共 5 条，通过 5，失败 0
{"cases": 13, "passed": 13, "failed": 0, "reverseRatio": 0.6923}
```

- 合计：**13/13 Passed，0 Failed**；功能点测试 5、异常处理及容错性测试 6、业务流测试 2。
- 场景性质：正常 4、异常 6、边界 3；反向用例 **9/13（69.2%）**；重点标记 7 条；全部 `[AI生成]`。
- 与 #161 合并核算反向用例：**28/58（48.3%）**，不低于 30%（#161 按其用例描述归并，口径见覆盖矩阵）。
- 隔离环境：核心段端口 19120/19121（`frontend/e2e/server.py` + Vite）；预览段端口 19130/19131（`backend/tests/project_review_preview.py` + Vite）；均使用一次性目录库、模型/数据集副本与随机测试账户；预览临时根目录在运行结束清理。
- 外部服务：GitHub 响应受控、DeepSeek 使用预览测试服务内置 `MockTransport`（`/__test/seed-deepseek`）与固定假密钥；未访问真实外部服务、未使用真实密钥。
- 产品缺陷：本次 13 条全部通过，无新增产品缺陷（见 [defect_reproductions.md](defect_reproductions.md)）；未修改产品源码、公共缺陷台账或 #161 分支。

## 3. 可见证据

### 3.1 界面截图（真实无头 Edge，1440×900，脱敏）

| 用例 | 截图 | 说明 |
|---|---|---|
| FS-05 | [admin-training-detail-1440.png](screenshots/admin-training-detail-1440.png) | 管理训练任务详情：成功状态、AP/ROC-AUC 指标、数据版本与业务运行标识 |
| FS-06 | [admin-training-retry-1440.png](screenshots/admin-training-retry-1440.png) | 重试后的任务详情：已取消终态、错误码 TRAINING_CANCELLED 与父任务标识 |
| FS-09 | [admin-multi-project-report-1440.png](screenshots/admin-multi-project-report-1440.png) | 管理员多项目实验报告详情：只读声明、项目与四种口径指标 |
| FS-09 | [admin-model-detail-1440.png](screenshots/admin-model-detail-1440.png) | 管理员模型详情：“审查收益”表与模型身份/指标 |
| FS-10 | [ai-no-key-1440.png](screenshots/ai-no-key-1440.png) | 未接入 DeepSeek 时 AI 修复建议面板的接入提示与入口 |
| FS-10 | [deepseek-key-masked-1440.png](screenshots/deepseek-key-masked-1440.png) | 个人中心保存后仅显示“已接入 · sk-…4321 · deepseek-chat”脱敏状态 |
| FS-11 | [ai-suggestion-1440.png](screenshots/ai-suggestion-1440.png) | 受控 Mock 响应生成的 AI 建议：未验证标识、模板版本、目标行与 token 用量 |
| FS-12 | [offline-export-1440.png](screenshots/offline-export-1440.png) | PR 只读预览的风险摘要与“下载分析”入口 |

### 3.2 接口/CLI 可见输出（节选自 results.json / results.md）

| 编号 | 结果 | 实际可见输出摘要 |
|---|---|---|
| FS-01 | Passed | 限额 20；连续登记 20 个自有版本，共享版本保持 3 个；第 21 个任务失败 `QUOTA_EXCEEDED`，自有版本保持 20；删除 1 个后恢复为 20。 |
| FS-02 | Passed | 默认切分 `temporal-70-15-15` 可用；4 类非法切分与 6 类非法训练请求返回预期错误码且未新增实验；活动 MLP 实验存在时第 2 个实验 429 `QUOTA_EXCEEDED`；取消后终态 `cancelled`。 |
| FS-03 | Passed | 阈值 0 的批次 `flagged=12/12`，阈值 1 的批次 `flagged=0`；7 类非法阈值/缺参请求 422 `INPUT_INVALID`，批次总数保持 2。 |
| FS-04 | Passed | 6 类非法无标签 CSV 均 422 `INPUT_INVALID`；20001 行 413 `PREDICTION_TOO_LARGE`；20000 行 201 并保存 20000 条记录。 |
| FS-05 | Passed | 匿名与普通用户访问训练任务 401 `AUTH_REQUIRED`；管理员任务最终 `succeeded`（`gaussian-naive-bayes-v1`，数据版本 `model-evaluation-labeled-2020-09-13_2022-03-20`），详情展示 AP/ROC-AUC 与运行身份；返回列表清除旧详情，刷新恢复。 |
| FS-06 | Passed | 原任务取消终态 `cancelled`；重试进入新任务且父任务为原任务，保留 `mlp-v1/epochs=200` 与数据版本；重试任务再次取消，原任务保持 `cancelled`。 |
| FS-07 | Passed | 停用默认模型 409 `DEFAULT_MODEL_REQUIRED` 且状态不变；停用非默认模型后可选列表移除，新预测 409 `MODEL_DISABLED`、批次总数不变；旧批次仍可读原模型身份与分数；恢复启用后同输入同分。 |
| FS-08 | Passed | 新项目默认关闭；非所有者/匿名开启 403 `CHECK_PUBLICATION_FORBIDDEN`；缺确认 409 `CHECK_PUBLICATION_CONFIRM_REQUIRED`；非法/越权字段 422 `INPUT_INVALID`；未关联 GitHub 账户 409 `GITHUB_CONNECTION_REQUIRED`；最终未开启且无发布记录。 |
| FS-09 | Passed | 匿名管理报告接口 401 `AUTH_REQUIRED`；管理员读取真实报告（5 种方法、4 种口径、4 个项目）与只读边界；页面刷新保持同一报告；模型详情显示“审查收益”与“模型分数”。 |
| FS-10 | Passed | 未接入生成请求 409 `DEEPSEEK_KEY_REQUIRED`；短密钥/未知模型/自定义地址 422 `INPUT_INVALID`；保存后状态脱敏且固定 baseUrl；另一账户未接入；管理员访问用户密钥接口 401；响应与日志未检出明文密钥。 |
| FS-11 | Passed | 生成记录 `source=llm`、`verified=false`、`fix-suggest-v1`、`totalTokens=200`、目标行 14；刷新后建议可见且请求仍为 1 条；删除密钥后已保存建议仍可读；提交级接口未返回 `llm` 来源。 |
| FS-12 | Passed | 下载 `jit-pr-3-ac680048e782-bundle.json`（`jit-pr-check-bundle-v1`），快照/head/模型身份与上下文一致，提交 1 条、`personalDataIncluded=false`；CLI 退出码 0 生成 `jit-pr-check-v1` 报告（覆盖 1/25），未加载模型。 |
| FS-13 | Passed | 分数篡改包 CLI 退出码 4，`{"error": "INPUT_INVALID", "message": "分析包内容哈希不匹配"}`；模型身份不一致且重算哈希的包退出码 3，`{"error": "IDENTITY_MISMATCH", "message": "分析包中的模型身份不一致"}`；均未生成报告文件。 |

## 4. 仍需人工或外部环境（不计入自动化通过）

1. 人工逐条复核补充用例的核心业务断言、截图真实性与来源比例并完成签署；测试计划/总结不代写、不代签。
2. 真实 DeepSeek 调用（需 `JIT_DEEPSEEK_TEST_KEY`）与真实 401/402/429/超时行为；当前仅本地 MockTransport，不伪造真实响应截图。
3. 真实 GitHub App 权限与公开仓库 GitHub Check 发布；当前只验证未配置外部凭据时的开启/拒绝边界。
4. VS Code 扩展宿主/VSIX 安装与交互；当前验证离线分析包与 CLI 报告消费。
5. 管理员实验运行台账 UI 操作、研究模型生命周期发布审批/回退、真实 GitHub 限流/作者协作、真实用户走查与移动端专项。
6. #161 原表来源/重点/功能测试提示词缺失只做核查记录，未改其分支与文件。

## 5. 文件索引

- [results.json](results.json) / [results.md](results.md)：13 条逐条实际输出、耗时、证据与版本信息
- [coverage_matrix.md](coverage_matrix.md)：FT-01~45 与 FS-01~13 覆盖矩阵、反向比例、去重对照与人工边界
- [功能测试补充用例.xlsx](功能测试补充用例.xlsx)：补充用例表、统计、覆盖矩阵与缺口对照
- [prompts/functional_supplement_01.md](prompts/functional_supplement_01.md)：AI 来源、原始提示与待人工复核记录
- [defect_reproductions.md](defect_reproductions.md)：产品缺陷复现记录（本次无新增缺陷）
- [verification.txt](verification.txt)：最终命令与真实终端输出
- 自动化与源文件：`system_test/functional_supplement/`（`scripts/`、`results/`、`evidence/screenshots/`、`coverage_matrix.md`）
