# Spec Delta

## MODIFIED Requirements

### Requirement: AMR-06 统一评估与比较边界

提交级与行级报告 MUST 记录指标定义、测试成员、标签和样本量。工具 MUST 分开报告“已知含正例提交内的排序”和“筛查提交后能否抓到正例”；行级报告 MUST 区分 Top-K 命中与固定行预算找回的正例数，并说明并列与预算取整规则。行级指标 MUST 标明来源：方法自身输出与候选启发式基线 MUST 分字段，启发式基线 MUST 标 `methodOutput=false`。作者表索引结果 MUST 保留 `gitLine=null` 与原因，MUST NOT 与真实 Git 行号候选合并成同一排行榜。

#### Scenario: 提交级评估

- **WHEN** 多个方法在同一测试成员和标签上评估
- **THEN** 报告包含 AP、ROC-AUC、阈值精确率与召回率，以及声明的行预算指标
- **AND** 数据、成员或协议不一致时不生成统一排名

#### Scenario: 行级评估

- **WHEN** 行级方法在含正例提交上评估
- **THEN** 报告 Recall@1/5/10、MRR、首个正例检查行数、预算召回与基线
- **AND** 完整候选、共同可评分范围和不可覆盖行分别统计

#### Scenario: 启发式基线

- **WHEN** 行级指标来自通用结构、关键词、文件顺序或随机打分
- **THEN** 该指标标为候选启发式基线，不属于任何作者方法输出

## ADDED Requirements

### Requirement: AMR-08 作者权重的消息协议边界

当作者数据或权重的输入只包含提交消息、代码列为占位串或不可用时，运行 MUST 记录 `messageOnly=true`、`codeLevelAuthorProtocol=false`，并在 blocker 中给出可核验的占位证据。该类运行 MAY 标为作者权重推理，MUST NOT 标为代码级作者协议复现，MUST NOT 把作者权重用于真实代码输入或据此宣称代码表示能力。

#### Scenario: 代码列不可用

- **WHEN** 作者 pickle 的代码字段全部是固定占位串
- **THEN** 运行清单标记消息协议，作者格记录 `messageOnly=true`，不生成代码级结论

#### Scenario: 代码级迁移

- **WHEN** 使用本地真实 added/removed code 重新构造输入并训练
- **THEN** 该运行获得独立迁移版本和运行标识，MUST NOT 计入作者原协议结果

### Requirement: AMR-09 作者数据版本身份与缺失划分

每个作者运行 MUST 记录 `datasetVariant` 及其来源、划分规则和缺失材料。作者原始划分缺失 MUST 只阻塞该数据版本，MUST NOT 概括为该方法在所有语言或所有数据版本上不可运行。重建划分 MUST 标明重建规则，并与作者固定划分分开报告。

#### Scenario: 原始划分缺失

- **WHEN** JITLine 的 train/test/dict pickle 不在发布记录中
- **THEN** 只有使用该原始划分的运行被阻塞，released 表重建运行仍可独立运行和报告

#### Scenario: 多数据版本

- **WHEN** 同一方法使用 JIT-Defect4J、released OpenStack 或 released Qt 表
- **THEN** 每个版本拥有独立 `datasetVariant`、运行标识、指标和覆盖说明

#### Scenario: 重建划分

- **WHEN** 使用 released 表按时间重建 80/20 切分
- **THEN** 报告明确 `authorOriginalSplit=false` 和重建规则，不称为作者原划分复现
