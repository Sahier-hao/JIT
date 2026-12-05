# Spec Delta

## ADDED Requirements

### Requirement: MRQ-05 研究模型发布评价报告

研究模型从 `candidate` 发布为 `released` SHALL 引用一份真实、可追溯的评价报告。报告 MUST 包含模型身份（`modelId`、`artifactRunId`、`modelSha256`）、评价协议、外部仓库与提交样本、语言覆盖、提交级 AP、Recall@20%LOC、Popt、适用时的行级指标、延迟、样本门槛、结论、审批人和生成时间。报告正文 SHALL 以规范化 JSON 和内容哈希存入目录库，读取时重新校验哈希与模型身份。

发布门槛 MUST 要求报告结论为 `qualified` 且样本门槛为已满足；报告缺失、身份不符、结构无效、结论为 `unqualified` / `insufficient-evidence` 或样本门槛未满足时 MUST NOT 发布。系统 MUST NOT 根据模型名称、训练成功、登记成功或其他模型报告推断发布资格；没有报告时模型卡 MUST 显示“未评估”，MUST NOT 显示“已通过”。

#### Scenario: 有真实合格报告时发布

- **WHEN** 管理员为候选研究模型上传或选择一份匹配模型身份、结论为 `qualified` 且样本门槛满足的报告并发布
- **THEN** 模型生命周期变为 `released`，审计记录关联该报告
- **AND** 模型卡显示报告结论、样本、指标、延迟和审批信息

#### Scenario: 没有报告发布

- **WHEN** 管理员在无报告时尝试发布研究模型
- **THEN** 请求以明确原因拒绝，生命周期保持原状态

#### Scenario: 报告身份或结论不匹配

- **WHEN** 报告引用的模型、产物哈希或结论与当前模型不一致，或样本门槛未满足
- **THEN** 报告和发布均被拒绝，不保存为已发布证据

#### Scenario: 未评估模型卡

- **WHEN** 研究模型没有任何评价报告
- **THEN** 模型卡显示“未评估”及原因，不显示合格、通过或伪造指标
