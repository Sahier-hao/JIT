# Spec Delta

## ADDED Requirements

### Requirement: MC-23 研究模型生命周期与发布审计

模型目录 SHALL 为每个已登记模型保存 `trial`、`candidate` 或 `released` 生命周期，并与启用、共享和默认策略分别保存。既有研究模型升级后 SHALL 保持 `trial`，既有仓库分析模型 SHALL 保持 `released`；迁移 MUST NOT 改写模型身份、产物、历史分析或已保存默认。

生命周期变更 MUST 由管理员显式执行并写入审计，记录操作者、前后状态、关联评价报告和原因。`trial` 与 `candidate` MUST NOT 设为默认；`released` 研究模型 MUST 只用于 PR 任务，MUST NOT 成为仓库分析默认。生命周期只对 PR 试用模型开放，正常仓库分析模型 MUST NOT 被标记为 `trial` 或 `candidate`。

模型列表、模型身份、模型卡和用户模型列表 SHALL 返回 `lifecycleState`；未记录生命周期的旧响应 MUST NOT 被界面推断为已发布。

#### Scenario: 升级既有目录

- **WHEN** 既有目录库升级到当前版本
- **THEN** 已登记研究模型显示 `trial`，仓库分析模型显示 `released`
- **AND** 模型 ID、产物校验值、默认、启停、共享和历史结果保持不变

#### Scenario: 试用或候选设为默认

- **WHEN** 管理员尝试把 `trial` 或 `candidate` 模型设为默认
- **THEN** 请求以明确原因拒绝，原默认不变

#### Scenario: 已发布研究模型设为默认

- **WHEN** 管理员尝试把 `released` 研究模型设为仓库分析默认
- **THEN** 请求因仓库输入 schema 不兼容被拒绝
- **AND** 该模型仍可在已启用、已开放的 PR 任务中被选择

#### Scenario: 回退生命周期

- **WHEN** 管理员把已发布研究模型回退为候选或试用
- **THEN** 状态和审计记录更新，现有 PR 分析结果和项目固定模型保持不变

#### Scenario: 当前默认模型回退

- **WHEN** 管理员尝试把当前默认模型改为非 `released` 状态
- **THEN** 请求拒绝，默认模型和生命周期均不改变
