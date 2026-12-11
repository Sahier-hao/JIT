# dataset-registry Specification

## ADDED Requirements

### Requirement: DSR-15 仓库首提交时间事实

仓库采集生成的描述文件 SHALL 在 `collection.repository` 中记录可选的首提交事实：最早根提交的 SHA、UTC 秒与 ISO 时间。该事实 MUST 来自固定 revision 的 Git 历史，MUST NOT 由样本窗口起点、当前时间或首条记录代替。旧描述文件没有该字段时 MUST 保持可读取与可训练，不得回填或推断；质量报告对缺失事实显示「未记录」。首提交事实 MUST NOT 改变版本命名、必需字段、标签、模型输入或既有分析结果。

#### Scenario: 新采集写入首提交事实

- **WHEN** 从仓库采集并登记数据版本
- **THEN** 描述文件记录最早根提交的 SHA、epoch 与时间

#### Scenario: 旧描述文件没有首提交事实

- **WHEN** 读取没有 `collection.repository.firstCommit*` 的旧版本
- **THEN** 校验与读取保持成功，质量报告将该检查标为 `not_recorded`

#### Scenario: 首提交事实不改变版本身份

- **WHEN** 比较加入首提交事实前后的同一采集结果
- **THEN** 数据集版本名、标签、字段与训练口径保持不变
