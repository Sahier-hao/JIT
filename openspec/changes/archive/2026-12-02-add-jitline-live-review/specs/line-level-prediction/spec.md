# Spec Delta

## ADDED Requirements

### Requirement: Java PR 上的 JITLine 试用推理

系统 SHALL 为可用的 JITLine Java 试用模型从已固定的提交与父链生成输入。服务 SHALL 保存实际模型标识、权重与解释配置的摘要、提交分、改动行分和词元贡献。输入、产物或历史不完整时 SHALL 返回原因。

#### Scenario: 新提交没有缺陷标签
- **WHEN** 审查者为兼容 Java PR 运行已开放的 JITLine 模型
- **THEN** 提交评分和 LIME 排序可基于真实改动生成，结果以试用身份展示

#### Scenario: 权重停用后重开
- **WHEN** 已完成运行的模型停用后审查者重开原运行
- **THEN** 系统返回该运行已保存的模型身份及证据
