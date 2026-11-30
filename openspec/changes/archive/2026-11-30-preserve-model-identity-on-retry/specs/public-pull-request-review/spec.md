# Spec Delta

## ADDED Requirements

### Requirement: PRR-09 单 PR 重试保留模型身份

单个 PR 重新分析或重试时，系统 SHALL 使用该 PR 上次记录的模型标识；只有该标识不存在时才使用当前项目模型。若原模型已不可用，系统 MUST 阻止提交并要求用户显式选择模型，MUST NOT 静默回退到默认模型或当前项目模型。

#### Scenario: 重试沿用原模型

- **WHEN** 一个失败 PR 记录 `modelId=model-a`，当前项目模型为 `model-b`
- **THEN** 点击重试提交 `model-a`
- **AND** 不使用 `model-b`

#### Scenario: 原模型不可用

- **WHEN** 失败 PR 的 `modelId` 已不在可用模型列表
- **THEN** 前端阻止提交并提示重新选择模型
- **AND** 不发送分析请求
