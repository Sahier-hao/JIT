## ADDED Requirements

### Requirement: FSV-05 缺陷类型不进入模型输入

缺陷类型、主类型、置信档与 `defect_types` 列 MUST NOT 成为任何具名 schema 的字段或入模特征。CSV 解析 MAY 读取可选类型列用于标签派生与展示，但 MUST NOT 把它加入 `metrics`、`features` 或 `in_model_names()`。训练、预测与解释 MUST 只使用 schema 声明的入模字段。

#### Scenario: 检查入模字段

- **WHEN** 查询任一已注册 schema 的入模字段
- **THEN** 不包含缺陷类型相关字段

#### Scenario: 导入带类型列的 CSV

- **WHEN** 导入同时含 Kamei 特征列和 `defect_type` 列的 CSV
- **THEN** 训练特征仍只来自 schema 声明，类型列只进入标签派生与展示
