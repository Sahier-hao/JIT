# Spec Delta

## ADDED Requirements

### Requirement: 固定快照的经典提交评分与行号映射

系统 SHALL 从已固定 PR 提交的父链产生兼容的表格评分输入。系统 SHALL 使用 Git 版本差异映射保留的行，并标出无法定位的原提交位置。

#### Scenario: 同文件后续增删和重命名
- **WHEN** 较早提交中的候选行经过后续 PR 改动
- **THEN** 可验证的保留行显示目标路径和行号，改写和删除的行保留原位置与原因
