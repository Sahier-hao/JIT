# Spec Delta

## ADDED Requirements

### Requirement: PR 试用模型能力及开启状态

登记模型 SHALL 保存支持的语言、任务、输入与解释类型。试用包 SHALL 经清单与权重校验后通过现有停用及共享策略供兼容 PR 使用。

#### Scenario: 表格入口选择代码模型
- **WHEN** 用户在表格预测入口提交需要代码或消息的模型
- **THEN** 系统返回输入不兼容

#### Scenario: 试用包尚未开启
- **WHEN** 用户尝试使用已停用或未开放的研究模型
- **THEN** 系统拒绝启动该模型
