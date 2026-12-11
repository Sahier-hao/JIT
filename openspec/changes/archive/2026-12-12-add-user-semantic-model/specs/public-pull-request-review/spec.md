# public-pull-request-review Delta

## ADDED Requirements

### Requirement: PPR-15 语义融合模型的固定 patch 评分

已登记、启用且对当前账户可用的语义融合模型 SHALL 能对固定公开 PR 提交评分。评分 MUST 从固定 base/head 快照读取提交，按与该模型冻结方法一致的 `kamei14-git-v2` 特征计算专家输入，并从同一提交的固定 patch 按 `diff-bound-v1` 生成有界文本后编码；MUST NOT 使用 PR 试用默认的 v3 特征或另一编码器。模型身份 MUST 在请求、队列、重试和结果中保持，结果 SHALL 保存编码器 id、revision、权重哈希与截断规则版本。提交缺少可用文本时 MUST 标记未评分并显示「缺少代码文本」及数量，MUST NOT 写零分、MUST NOT 改为纯专家分、MUST NOT 自动更换模型。

#### Scenario: 对固定 PR 使用语义模型

- **WHEN** 用户在一个公开 PR 上选择本人登记的语义融合模型
- **THEN** 分析固定该 PR 的 base/head 与模型身份，用 v2 专家特征和固定 patch 文本评分
- **AND** 结果可重开并显示同一模型与编码器身份

#### Scenario: 提交没有可用文本

- **WHEN** 固定 PR 中某个提交的标题与有界 diff 都没有可用文本
- **THEN** 该提交显示未评分与「缺少代码文本」，并计入本次分析摘要
- **AND** 其他有文本的提交仍正常评分

#### Scenario: 重试保持模型身份

- **WHEN** 语义模型分析因来源暂时不可用失败后重试
- **THEN** 重试沿用原模型和原快照
- **AND** 不自动改用其他模型或纯专家模型

#### Scenario: 与文本无关的入口

- **WHEN** 用户在只能输入数值字段的单条预测入口选择语义模型
- **THEN** 系统拒绝并说明该模型需要代码文本
