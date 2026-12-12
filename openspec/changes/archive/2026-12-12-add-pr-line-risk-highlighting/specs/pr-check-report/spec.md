# Spec Delta

## ADDED Requirements

### Requirement: PCR-09 分析包与报告中的行级排序块

当固定 PR 分析保存了行级模型证据时，分析包和 JSON 报告 SHALL 携带可选 `lineRanking` 块，包含固定快照、分析、模型与解释身份，PR 范围母数、三档计数、逐行路径/目标侧行号/分数/名次/档位，以及文件状态与不可排名原因。该块 MUST 与已保存证据和快照身份一致，内容哈希 MUST 覆盖它；不一致时 MUST 拒绝导出或生成报告。没有行级证据的分析 MUST 保持原有分析包结构，旧分析包和不含该块的报告 MUST 继续可读。Markdown 报告 SHOULD 显示档位计数，但 MUST NOT 把研究排序写成缺陷概率或合并结论。

#### Scenario: 含行级证据的导出

- **WHEN** 分析保存了有效行级模型证据
- **THEN** 分析包和 JSON 报告包含与快照、分析、模型一致的 `lineRanking`
- **AND** 内容哈希覆盖该块

#### Scenario: 旧分析包

- **WHEN** 分析包或报告不含 `lineRanking`
- **THEN** 现有解析、身份校验、报告和退出码行为保持不变
- **AND** 不因缺少该块拒绝旧输入

#### Scenario: 行级排序身份不一致

- **WHEN** 排序块的快照、分析、模型或解释身份与报告不一致
- **THEN** 导出或报告生成明确失败
- **AND** 不输出不完整的排序块或改用其他分析
