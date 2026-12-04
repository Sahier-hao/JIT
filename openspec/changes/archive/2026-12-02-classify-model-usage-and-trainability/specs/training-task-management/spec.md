# Spec Delta

## ADDED Requirements

### Requirement: TTM-09 用户训练方法与数据边界

用户训练 SHALL 只接受在平台内已实现的方法和受支持的数据规范。文本/代码方法以及未注册方法 MUST NOT 出现在用户可选方法列表，直接请求 MUST 被拒绝且 MUST NOT 创建训练任务。系统 MUST NOT 为缺少代码、提交说明或标签的数据补占位代码、全零特征或复制标签来生成训练产物。

#### Scenario: 查看数据规范的可训练方法
- **WHEN** 用户为 Git v2 数据版本读取训练方法
- **THEN** 只返回已实现的数值方法，不包含 JITLine、DeepJIT、JIT-Fine 或 JIT-Smart

#### Scenario: 直接提交文本方法
- **WHEN** 用户请求用文本/代码方法创建训练实验
- **THEN** 服务端拒绝请求并返回未注册方法，不创建任务或产物

#### Scenario: 数据缺少必需字段
- **WHEN** 数据集缺少训练所需的特征、代码或标签字段
- **THEN** 训练准入拒绝该数据，不补零、不复制标签、不以占位内容代替真实输入
