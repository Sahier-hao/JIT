# Proposal

## Why

PR #161 的 `system_test/functional/` 已交付 FT-01 ~ FT-45 与执行证据，但只读核查发现第二阶段功能测试仍缺少若干高价值增量：自有数据版本 20 个名额边界、训练切分与受控参数/活动实验配额、预测阈值与无标签 CSV 边界、管理员训练工作台与取消重试、模型停用后的历史保留、GitHub Check 发布权限边界、管理员多项目实验报告、DeepSeek 密钥安全与 AI 修复建议、离线分析包与 CLI 报告及篡改拒绝。同时 #161 用例表没有课程要求的“来源”列和逐条重点标记列，目录内也没有功能测试提示词归档。

这些增量需要以独立编号、独立隔离环境和真实执行证据补充，与 #161 并存且不依赖其未合入的 DEF-FT-01 修复，不能把只读核查结果冒充为已覆盖，也不能改写或复制队友成果。

## What Changes

- 在 `system_test/functional_supplement/` 增加 FS-01 ~ FS-13 独立编号补充用例、可执行自动化脚本与真实执行证据，保持与 PR #161 的 `system_test/functional/` 并存。
- 增加按需求、正常/异常/边界、反向比例、重点标记、来源与去重依据整理的覆盖矩阵，以及补充用例 Excel、结果 JSON/Markdown 与脱敏截图。
- 增加第二阶段补充测试的独立能力规格（`system-functional-test-delivery`），明确隔离执行、版本标识、AI 来源与提示词归档、人工复核边界和缺陷复现边界。
- 不修改产品源码、模型/数据产物、公共缺陷台账、人工测试计划/总结或 #161 分支。

## Capabilities

### New Capabilities

- `system-functional-test-delivery`: 规定第二阶段功能测试补充套件与 #161 并存的编号、覆盖矩阵、隔离自动化、真实证据、来源/提示词与人工边界。

### Modified Capabilities

无。本变更只增量交付测试与验证规格，不改变现有产品行为或其他测试交付能力的既有要求。

## Impact

- 测试与证据：`system_test/functional_supplement/`（脚本、用例表、结果、截图、覆盖矩阵、提示词归档）与 `docs/evidence/functional-supplement-tests/`。
- 规格：`openspec/specs/system-functional-test-delivery/spec.md`（归档后同步）。
- 运行环境：一次性临时目录库、模型副本、数据集副本、独立端口 19120/19121 与 19130/19131、一次性账户；GitHub 与 DeepSeek 均使用本地受控响应/MockTransport，不访问正式服务或外部网络。
- 限制：真实 DeepSeek 调用、真实 GitHub App/Check 发布、VS Code 扩展宿主、管理员实验运行 UI、研究模型发布生命周期与人工复核仍需人工环境完成；本变更不代签。
