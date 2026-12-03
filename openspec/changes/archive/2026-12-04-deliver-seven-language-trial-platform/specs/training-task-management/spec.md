## ADDED Requirements

### Requirement: TTM-09 普通用户研究方法训练

普通用户 SHALL 能在包含文本旁车和成熟标签的 kamei14-git-v2 数据版本上训练 JITLine 与 DeepJIT 消息版。训练 MUST 使用固定时间切分、真实提交标签和验证/测试分区指标；JITLine MUST 使用真实新增代码，DeepJIT 消息版 MUST 使用真实提交说明和固定作者代码占位输入。训练成功 MUST NOT 自动登记模型；用户 MUST 显式登记后才能在选择器中使用。样本不足、缺少文本、摘要不符或切分无效 MUST 返回具体失败原因，MUST NOT 生成占位或全零特征的可用模型。

#### Scenario: 在自建文本数据上训练 JITLine
- **WHEN** 用户选择含文本的 kamei14-git-v2 数据并选择 JITLine
- **THEN** 任务返回训练、验证和测试分区指标，以及训练语言与数据规模
- **AND** 训练完成后模型保持未登记，等待用户显式登记

#### Scenario: 在自建文本数据上训练 DeepJIT 消息版
- **WHEN** 用户选择同一数据和 DeepJIT 消息版
- **THEN** 任务使用真实提交说明完成 CPU 训练并返回逐 epoch 损失与分区指标
- **AND** 结果标明不读取代码文本、不提供行级输出

#### Scenario: 数据没有文本旁车
- **WHEN** 用户对只有数值字段的版本选择研究方法
- **THEN** 方法显示不可用及缺少文本的原因，服务端拒绝创建任务

#### Scenario: 训练失败不产生模型
- **WHEN** 文本缺失、正负样本不足或切分无效
- **THEN** 任务以失败结束并保留具体原因，模型库不出现该次训练的模型
