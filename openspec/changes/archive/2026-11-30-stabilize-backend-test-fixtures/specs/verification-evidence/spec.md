# Spec Delta

## ADDED Requirements

### Requirement: VER-09 回归夹具与切分契约一致

后端回归夹具 SHALL 使用当前切分预设和标签契约构造数据。需要两类标签的分区测试 MUST 在夹具中分布正例，或显式关闭类检查；预设视图断言 MUST 包含当前公开字段。夹具过期导致的失败 MUST 修复夹具，MUST NOT 通过放宽产品默认行为来消除。

#### Scenario: 多项目时间切分

- **WHEN** 20 条夹具记录按 `temporal-70-15-15` 切分
- **THEN** 训练、验证、测试都包含正例和负例
- **AND** 不使用单类分区触发 `SPLIT_INVALID`

#### Scenario: 只验证时间戳分组

- **WHEN** 测试目标是同一时间戳不跨分区
- **THEN** 可以显式传 `require_classes=False`
- **AND** 不改变产品默认的类检查
