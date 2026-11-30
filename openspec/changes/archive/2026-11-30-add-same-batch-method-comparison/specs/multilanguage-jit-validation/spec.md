# Spec Delta

## ADDED Requirements

### Requirement: MLJ-12 同批提交比较

系统 SHALL 在同一数据版本、同一测试成员和同一标签上并列可用方法的提交级结果。只有 `split.memberSha256`、测试记录数和测试正例数完全一致时，报告 MAY 标记 `sameMembers=true`；否则 MUST 输出差异并拒绝直接比较。比较 MUST 包含 AP、ROC-AUC、阈值 0.5 的精确率/召回率/F1、Recall@20%LOC、Popt、首个正例成本和混淆矩阵，MUST NOT 生成综合分或宣布最佳方法。作者权重推理、作者表变体和不同候选总体 MUST 单独报告，不进入同批比较。

#### Scenario: 同成员比较

- **WHEN** Kamei、DeepJIT 迁移版和 JITLine 迁移版使用相同 `memberSha256` 和测试规模
- **THEN** 报告并列三者的提交指标、运行标识、数据版本和迁移身份
- **AND** 不计算综合分，不标“最佳”

#### Scenario: 成员不一致

- **WHEN** 两个方法的成员指纹、测试记录数或测试正例数不同
- **THEN** 报告 `sameMembers=false`，列出差异字段并拒绝直接比较

#### Scenario: 作者权重结果

- **WHEN** DeepJIT 使用作者 OpenStack 权重推理，或 JITLine 使用作者表变体
- **THEN** 这些结果保留在作者/数据版本身份中，不进入同批提交比较

### Requirement: MLJ-13 同批行级比较身份

行级同批比较 SHALL 先在同一测试提交、同一候选总体和同一标签上建立行身份。作者表索引结果 MUST 通过固定 revision 的 `git show --unified=0` 映射到真实新侧 Git 行号，并输出 `commit/path/gitLine/side/text/label/mappingStatus`；无法唯一映射的行 MUST 标为 `ambiguous` 或 `unmatched`，MUST NOT 按文本相似度猜测。报告 MUST 同时给出共同可评分范围、完整覆盖、失败统计、`hitAtK` 与 `positiveRecallAtK` 的区别、tieRule、budgetScope 和 rounding。

#### Scenario: 行身份映射成功

- **WHEN** 作者表行能在固定 revision 的 diff 中唯一对齐
- **THEN** 输出真实 Git 行号、侧别、文本、标签和 `mappingStatus=matched`

#### Scenario: 映射失败

- **WHEN** 作者表行缺少对应文件、行号或文本不匹配
- **THEN** 标为 `ambiguous` 或 `unmatched` 并计入覆盖统计，不生成伪行号

#### Scenario: 不同候选总体

- **WHEN** 两个行级结果使用不同候选或标签状态
- **THEN** 报告声明不可直接排名，并分别给出共同可评分范围与完整覆盖
