## ADDED Requirements

### Requirement: UDW-09 CSV 缺陷类型列与导出

用户 CSV 导入 SHALL 接受可选 `defect_type` 列；非空值 MUST 为固定缺陷类型体系的键、中文名或英文名，空值表示未提供。任一非法值 MUST 使整批导入以 `DATA_INVALID` 失败，MUST NOT 跳过该行、改名或归入未分类。数据版本清单 SHALL 记录导入类型摘要及来源为 CSV。数据导出 CSV SHALL 保留 `defect_type` 或增加 `defect_types` 列；Kamei 2013 ZIP 与没有类型列的旧数据 MUST 显示「无类型信息」。

#### Scenario: 合法类型列

- **WHEN** 用户导入的 CSV 含 `defect_type` 列且值为体系内的键或名称
- **THEN** 导入成功，清单记录类型摘要，数据行保留规范化后的类型

#### Scenario: 非法类型列

- **WHEN** CSV 任一非空 `defect_type` 值不在体系内
- **THEN** 整批导入失败并指出值无效，不写入部分记录

#### Scenario: Kamei 2013 ZIP

- **WHEN** 用户导入 Kamei 2013 ZIP 或没有类型列的旧 CSV
- **THEN** 数据版本仍可查看与训练，类型状态显示「无类型信息」
