# Spec Delta

## ADDED Requirements

### Requirement: 兼容用户 CSV 按其记录时间导入

系统 SHALL 按所选字段规范及通用仓库清洗阈值导入用户的普通 CSV，并在数据版本清单中记录实际纳入窗口和来源。已登记的历史版本 MUST 保留原清单与结果。

#### Scenario: 导入近期采集的仓库特征

- **WHEN** 用户上传包含有效近期提交的兼容 CSV
- **THEN** 数据资产保留符合字段和清洗阈值的行，并使用 CSV 里的提交时间与标签来源
