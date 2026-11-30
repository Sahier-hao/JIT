# Spec Delta

## ADDED Requirements

### Requirement: RCL-33 提交与文件语言构成

仓库采集 SHALL 在数据描述中保存提交涉及语言集合、文件路径到语言的映射，以及无法识别语言的文件数。语言 MUST 依据每个文件路径判断，MUST NOT 只用仓库主要语言或扩展名猜测未识别文件；混合语言提交 MUST 保留全部涉及语言。

#### Scenario: 混合语言提交

- **WHEN** 提交同时修改 JavaScript 和 TypeScript 文件
- **THEN** 描述文件记录两种提交涉及语言，并保留每个路径的独立语言

#### Scenario: 未知文件语言

- **WHEN** 文件扩展名不在语言映射内
- **THEN** 文件标为 `other` 并计数，不按仓库语言补猜

#### Scenario: 旧描述缺少语言

- **WHEN** 读取旧数据集描述且没有语言字段
- **THEN** 保持原文并显示“未记录”，不回填或改写旧哈希
