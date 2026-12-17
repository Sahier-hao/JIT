## Why

第三阶段候选分支 `phase3-integration-candidate` 的整合验证暴露出三项需要收口的问题：

- `backend/tests/test_model_policy.py` 的 v7 升级用例从最新版手工删表模拟 v7，遗留了 052/057 迁移创建且仍引用 `user_account`、`pr_snapshot` 的表，在 SQLite 3.50.4 下重放迁移 013 时误报 `no such table: main.user_account`；真实 v7 库按 1~7 迁移重建后升级没有该错误。
- 课程单元测试交付清单未登记 #151 新增的前端用例 `toCommit 保留未评分状态与原因`；当前后端核心范围分支覆盖率为 68.28%，低于 70% 目标。
- `openspec validate --specs --strict` 有 4 个规格共 5 条 Requirement 正文超过 500 字符；这些文本包含示例与边界细节，结构上应放入对应 Scenario，而不是放宽校验。

## What Changes

- 将 `test_model_policy.py` 的 v7 升级夹具改为仅执行真实历史迁移 1~7 建立 v7 库，并写入由实际登记产生的模型、运行位置、注册事件、管理员与同步历史数据；保留两次升级、原数据与默认模型、管理员与同步历史全部断言，并补充外键与完整性校验。
- 为课程单元测试增加独立增量清单 `core-tests-increment.json`，按用例记录来源与场景，不修改既有 48 个核心函数清单与已签署人工复核记录；#151 未标注用例按现有证据登记为 `handwritten` 并保留待复核；新增 15 个后端分支边界用例函数（展开 31 条），只追加新清单项并将人工复核保持在 `pending`。
- 将 `defect-type-classification`、`frontend-performance`、`integration-test-delivery`、`prediction-explanation` 中 5 条过长的 Requirement 拆分：保留全部语义、Requirement 编号与已有 Scenario，将示例、字段清单、边界条件迁移到新增或既有 Scenario，使 Requirement 正文不超过 500 字符且 strict 校验通过。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `defect-type-classification`：DTC-01 与 DTC-06 的 Requirement 正文精简，细节语义移入新增场景。
- `frontend-performance`：FP-04 的 Requirement 正文精简，Lighthouse 内容校验与性能任务文档要求移入新增场景。
- `integration-test-delivery`：ITD-07 的 Requirement 正文精简，来源材料、人工复核记录字段、目录内容与状态一致性移入对应场景。
- `prediction-explanation`：PEX-13 的 Requirement 正文精简，贡献单位取值范围、完整表格与摘要边界移入对应场景。

## Impact

仅涉及候选分支的测试夹具、课程单元测试清单/校验/报告脚本与 OpenSpec 规格文本；不修改产品运行代码、数据库迁移文件、API 契约、模型、数据集、历史冻结证据、已有签署或正式库。
