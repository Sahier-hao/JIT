# Spec Delta

## ADDED Requirements

### Requirement: 真实模型行级输出单位

系统 SHALL 按当次模型的真实解释类型显示行输出，并记录候选输入的覆盖或截断。

#### Scenario: 阅读不同方法的结果
- **WHEN** 审查者阅读 JIT-Fine、JIT-Smart 或 DeepJIT 消息模型的历史运行
- **THEN** 系统分别呈现注意力、行分类分或只有提交分的输入范围，并可读回相同固定模型身份
