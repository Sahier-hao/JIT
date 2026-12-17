# user-model-evaluation Specification

## MODIFIED Requirements

### Requirement: UME-07 模型、特征与批次身份一致性

单条与批量 SHALL 只使用本人可见、已启用、ready 且 schema 兼容的已登记模型，并 MUST 使用同一推理函数和特征顺序。同一模型、同一数据经两个入口得到的分数 MUST 完全一致。缺失字段、schema 不匹配、非有限数值或未知字段 MUST 整条或整批失败，MUST NOT 补零、跳过或静默替换模型。

模型推理异常、输出数量不符或风险不在有限 [0,1] 内时，系统 MUST 返回 500 `INFERENCE_ERROR` 且不保存预测批次或记录，MUST NOT 将服务错误改写为 422 输入错误。输入字段校验失败 MUST 返回 422 `INPUT_INVALID` 或 `INPUT_SCHEMA_MISMATCH` 且不保存预测批次或记录，MUST NOT 归类为推理失败。

#### Scenario: 两个入口同分

- **WHEN** 同一模型和同一条数据分别通过单条与批量入口预测
- **THEN** 两个入口返回完全一致的分数

#### Scenario: 字段缺失

- **WHEN** 输入缺少任一入模字段
- **THEN** 请求失败并指出缺失字段，不保存部分结果

#### Scenario: 非有限数值

- **WHEN** 输入包含 NaN、Infinity 或非数值字段
- **THEN** 整条或整批请求失败，不生成分类或告警

#### Scenario: 模型不在可见范围

- **WHEN** 请求使用他人未共享、停用、未 ready 或 schema 不兼容的模型
- **THEN** 服务端拒绝请求，MUST NOT 改选默认模型

#### Scenario: 模型推理失败

- **WHEN** 模型对合法输入推理时抛出异常、输出数量不符或风险不在有限 [0,1] 内
- **THEN** 请求返回 500 `INFERENCE_ERROR`
- **AND** 不保存预测批次或预测记录，不返回风险、演示值或其他模型结果

#### Scenario: 输入字段校验失败

- **WHEN** 单条或批量输入缺少字段、包含未知字段、非数值、非有限值或负值
- **THEN** 请求返回 422 并定位字段
- **AND** 不保存预测批次或预测记录，MUST NOT 返回推理失败
