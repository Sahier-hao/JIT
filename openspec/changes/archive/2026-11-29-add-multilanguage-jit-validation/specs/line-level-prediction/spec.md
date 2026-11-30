# Spec Delta

## ADDED Requirements

### Requirement: LLP-10 多语言完整候选定位评估

行级评价 SHALL 支持声明覆盖的语言，并在每个语言上使用固定 revision 的真实完整候选、成熟 SZZ 证据和真实 Git 行号。报告 MUST 分语言、仓库和候选覆盖列出 Recall@1/5/10、MRR、首个正例行、行预算召回、随机与文件顺序基线；不满足最少含正例提交或候选门槛时 MUST 标为探索性。

#### Scenario: 单语言评估

- **WHEN** 某语言的候选和标签达到冻结门槛
- **THEN** 在该语言的完整候选上报告行级指标和基线

#### Scenario: 候选不可覆盖

- **WHEN** 正例无法映射到新侧候选
- **THEN** 记录不可覆盖数并从共同可评分范围排除，不伪造行

#### Scenario: 样本不足

- **WHEN** 某语言含正例提交或候选不足
- **THEN** 保留探索结果，不宣称定位收益
