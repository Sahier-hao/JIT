## ADDED Requirements

### Requirement: DSR-14 可选缺陷类型旁车

数据集清单 MAY 声明 `defectTypesFile`，记录类型旁车路径、SHA-256、记录数与规则版本。读取类型分布、证据明细或导出前 MUST 校验该文件存在且 SHA-256 匹配；不可读或不匹配 MUST 作为缺口报告，MUST NOT 回退到另一版本或推断类型。权威导出包 MUST 在存在类型旁车时一并导出，并纳入 `SHA256SUMS`。清单缺少该可选字段时 MUST 按「无类型信息」兼容读取。

#### Scenario: 导出带类型旁车

- **WHEN** 导出含 `defectTypesFile` 的数据集包
- **THEN** 包内包含类型旁车，清单路径改为包内文件名，`SHA256SUMS` 包含其校验值

#### Scenario: 类型旁车损坏

- **WHEN** 类型旁车缺失或校验不匹配
- **THEN** 导出或读取类型分布被拒绝并给出具体原因，不展示部分类型
