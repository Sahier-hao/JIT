# Spec Delta

## ADDED Requirements

### Requirement: 外部仓库结果与产品试用边界可查

效果报告 SHALL 分开记录固定外部仓库的提交级结果、行级排序指标和真实 PR 运行覆盖，并保留 revision、成员摘要和模型身份。产品文档 MUST 说明已开放试用的任务和语言。

#### Scenario: 未达到发布门槛

- **WHEN** 试用模型已产生新提交结果但 MRQ 或 LLP 检查未达标
- **THEN** 文档标出实际试用入口和仍缺的发布证据
