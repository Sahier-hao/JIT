## MODIFIED Requirements

### Requirement: ITD-07 报告、来源与冻结证据

交付包 SHALL 生成统一的 `integration_test/` 提交目录，维护源与提交目录 MUST 可由同一命令重新生成并核对。每条正式测试 MUST 标注来源并汇总三类比例，AI 辅助材料 MUST 归档完整提示词、模型输出摘要、人工修改记录与工具信息；人工审核 MUST 由真人逐操作完成，未完成时报告保持 `humanReviewComplete=false` 与 `passed=false`，仅机器与人工均完成才可 `passed=true`。最终材料 SHALL 通过 SHA-256 冻结校验，缺失、被修改、未登记、旧提交或状态与机器结果不一致 MUST 失败。

#### Scenario: 来源可追溯

- **WHEN** 某集成测试由 AI 生成或修改
- **THEN** 用例级来源标记、文件汇总、提示词原文、模型输出摘要、人工修改记录和工具信息可以互相定位
- **AND** 缺失任一来源材料时交付失败
- **AND** 每条集成测试、E2E 用例和脚本中的正式测试标注 `[AI生成]`、`[AI生成-人工修改]` 或 `[手写]` 之一，每个测试文件汇总三类数量和比例，提示词归档不得只保留需求摘要

#### Scenario: 报告一致

- **WHEN** 审核报告与机器可读结果
- **THEN** 提交、环境、命令、当前 OpenAPI 操作数、操作数乘六的场景案例数和矩阵状态一致
- **AND** 旧提交、失败、跳过或未复核结果不冒充本次通过

#### Scenario: 人工复核未完成

- **WHEN** 任一操作或核心业务断言尚未由真人签署
- **THEN** 报告保持 `humanReviewComplete=false` 和 `passed=false`
- **AND** 不得用本地测试通过替代人工审核
- **AND** 签署信息缺失或审核人未确认时同样保持 `humanReviewComplete=false` 和 `passed=false`

#### Scenario: 人工复核完成

- **WHEN** 审核人完成当前 OpenAPI 全部操作的六场景复核和核心断言签署
- **THEN** 报告记录审核人、日期、六场景结论、核心业务断言修改、最终结论和对应案例
- **AND** 机器检查也全部通过时报告才可写 `passed=true`

#### Scenario: 统一提交目录

- **WHEN** 审核者打开 `integration_test/`
- **THEN** 中文 README、案例目录、测试与脚本、JUnit、JSON、Markdown 报告、HAR、请求响应记录、截图、AI 来源、人工复核和 SHA-256 清单均可在该目录定位

#### Scenario: 冻结校验

- **WHEN** 对最终提交目录执行证据校验
- **THEN** 每个文件 SHA-256 一致
- **AND** 缺失、被修改、未登记、绑定旧提交或报告状态与机器结果不一致均报告失败
