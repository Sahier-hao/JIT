# product-documentation Specification

## ADDED Requirements

### Requirement: PD-17 多语言端到端验证说明

公开文档的《多语言能力与证据》文章 SHALL 增加本次端到端验证小节，分别说明验证过的仓库、语言、固定 revision、数据窗口、数据来源与文本覆盖、五种方法状态与测试指标、开放 PR 的提交分与行级覆盖、预测评估结果、耗时和失败点。文章 MUST 区分「论文验证过」「作者方法复现过」「在目标语言测过」和「产品里可选择」四种事实，并说明本次没有新增可选模型或默认模型。

文章 MUST 说明 Python `pallets/flask`、JavaScript `axios/axios` 和 Java `apache/commons-lang` 都是单仓库仓库内时间切分，不能声明未见仓库泛化；axios 使用缩短窗口的原因、无 token SZZ 的降级和其结果边界 MUST 如实写出。方法失败、指标不可用或行级无贡献时 MUST 保留原因，MUST NOT 用其他模型结果或漂亮数字替代。

#### Scenario: 搜索多语言证据

- **WHEN** 用户搜索“多语言”“端到端”或“支持哪些语言”
- **THEN** 搜索结果打开多语言能力文章并定位到端到端验证小节
- **AND** 小节显示真实证据等级和限制

#### Scenario: 读取方法结果

- **WHEN** 用户查看文章中的方法结果
- **THEN** 每个仓库分别列出五种方法的状态和可用指标
- **AND** 失败方法与未覆盖语言显示具体原因

#### Scenario: 产品可选与验证结果

- **WHEN** 文章展示三仓库指标
- **THEN** 同一小节明确这些结果不等于产品可选模型或新的默认模型
- **AND** 不把单仓库结果写成跨项目泛化
