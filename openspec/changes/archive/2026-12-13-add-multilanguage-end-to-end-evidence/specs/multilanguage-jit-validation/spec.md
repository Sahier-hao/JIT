# multilanguage-jit-validation Specification

## ADDED Requirements

### Requirement: MLJ-16 端到端语言验收流程

系统 SHALL 保存一次从普通用户入口完成的非 Java 端到端验收证据，覆盖至少一个 Python 仓库和一个 JavaScript 仓库，并用一个 Java 仓库作为同协议对照。每个仓库的证据 MUST 来自真实流程：在「我的数据」从公开仓库构建含文本旁车的数据版本、读取质量评价、训练可用方法、显式登记模型、执行分支分析、对一个开放 PR 打分并读取行级排序、执行缺陷预测和预测评估。

证据 MUST 固定仓库 URL、分支、revision、数据窗口、manifest SHA-256、PR 编号、base/head SHA 和模型身份。数据 MUST 记录文本过滤前后的样本身份、成熟与未成熟数量、正例数、文本覆盖和截断情况。单仓库仓库内时间切分的结果 MUST 标为仓库内研究或探索性，MUST NOT 声明未见仓库泛化。

#### Scenario: 读取端到端证据

- **WHEN** 用户打开算法库的「多语言证据」
- **THEN** 页面显示本次验证的仓库、语言、样本与正例、文本身份和五种方法状态
- **AND** 仓库、revision、数据窗口、manifest 哈希和 PR 快照身份可核对

#### Scenario: 单仓库结果

- **WHEN** 某语言只有一个验证仓库
- **THEN** 报告标明仓库内时间切分和单仓库限制
- **AND** 不把该结果写成跨项目泛化

### Requirement: MLJ-17 端到端方法结果与真实失败

端到端证据 MUST 逐方法记录状态、冻结测试分区的 AP、ROC-AUC、Recall@20% LOC、Popt、训练耗时和失败原因；不可用或训练失败的方法 MUST 保留具体错误或阻塞原因，MUST NOT 用其他模型或另一数据版本替代。证据 MUST 区分采集降级与方法失败。

证据 SHALL 只进入只读能力摘要和公开文档，MUST NOT 进入 `selectableModels`、改变默认模型、发布资格或用户模型选择。

#### Scenario: 方法不可用

- **WHEN** 某仓库的语义方法因文本缺失或材料不可用而失败
- **THEN** 证据保留该方法的失败阶段和原因
- **AND** 其他方法继续运行，不用其他模型替代

#### Scenario: 证据进入模型选择

- **WHEN** 端到端证据出现在能力摘要或公开文档中
- **THEN** `selectableModels` 仍为空，默认模型和用户模型选择不变
