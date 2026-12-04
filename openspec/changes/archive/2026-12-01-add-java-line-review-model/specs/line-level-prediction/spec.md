# Spec Delta

## MODIFIED Requirements

### Requirement: LLP-09 PR 文件的行级研究排序

PR 文件视图 SHALL 对当前冻结行级模型声明覆盖的语言，在当前固定快照的真实新增/修改行上提供只读研究排序；候选 MUST 来自完整 diff 的新侧行，MUST NOT 把删除行、整份源码或未覆盖语言凑入。排序只使用新增行文本与结构特征，MUST NOT 为生成排序实时读取完整文件。每条 MUST 显示路径、目标侧 Git 行号、代码和 0–1 研究排序分，并固定标注“研究排序，不是缺陷概率”；点击只定位到该行，MUST NOT 创建或修改个人草稿、提交级分数、默认模型或合并状态。页面 MUST 展示所用模型标识、方法、产物校验值、语言覆盖和候选来源。模型不可用、diff 不完整、候选超过上限、语言未覆盖或没有新增行时 MUST 显示原因，MUST NOT 用其他模型或提交级分数替代。

#### Scenario: 显示当前文件新增行排序

- **WHEN** 用户打开一个语言被冻结行级模型覆盖、且含新增/修改行的固定 PR 文件并选择「行级排序」
- **THEN** 只显示该文件真实新增/修改行，按研究模型排序分降序排列
- **AND** 固定说明研究排序不是缺陷概率
- **AND** 页面显示模型名称、方法、版本或产物哈希、语言覆盖与候选来源

#### Scenario: 点击定位

- **WHEN** 用户点击一条行级排序结果中的「在代码中定位」
- **THEN** 代码区定位到该目标侧 Git 行号
- **AND** 不创建或修改个人草稿、提交级分数和合并状态

#### Scenario: 不支持或不完整

- **WHEN** 文件语言不在当前行级模型覆盖范围、diff 不完整、候选超过上限或没有新增行
- **THEN** 显示具体原因，不把整份源码或其他分数当作行级结果

## ADDED Requirements

### Requirement: LLP-11 行级模型身份与按语言选择

系统 SHALL 为请求的固定对象按文件语言选择已冻结的行级研究模型，并在响应中绑定模型业务标识、方法、版本、产物 `artifactSha256`、声明语言、训练/留出摘要和限制。模型选择 MUST 由固定映射和产物声明共同决定；未覆盖语言 MUST 返回明确不可用状态，MUST NOT 回退其他语言模型、提交级模型、默认模型或历史缓存。模型文件缺失、结构无效或哈希不匹配 MUST 返回 `model-unavailable`，不生成行级排序。行级模型 MUST NOT 写入模型目录库或改变项目默认模型。

#### Scenario: Java 文件选择 Java 模型

- **WHEN** 固定 PR 文件路径解析为 Java，且 Java 行级模型产物校验通过
- **THEN** 响应绑定该 Java 模型标识、方法、版本和产物哈希，并只对该文件 patch 新侧行打分

#### Scenario: 语言未覆盖

- **WHEN** 文件语言没有对应的冻结模型，或产物声明的语言不包含该语言
- **THEN** 返回 `unsupported-language` 且候选行列表为空，不借用另一语言模型

#### Scenario: 产物损坏

- **WHEN** 模型文件缺失、结构无效或 `artifactSha256` 不匹配
- **THEN** 返回 `model-unavailable`，不生成排序，也不回退目录库模型或提交级分数

### Requirement: LLP-12 方法特定依据与展示边界

行级证据 SHALL 以 `attribution.kind` 标明依据类型：`log-odds`、`token`、`attention`、`line-score` 或 `none`，并给出可读标签、单位和是否可用。`log-odds` MUST 提供截距、原始 logit、前 3 个绝对贡献最大特征和其余贡献合计，使截距加全部贡献等于原始 logit；`token` MUST 提供词元和贡献，MUST NOT 把词元贡献加总为缺陷概率；`attention` MUST 标为注意力，不称因果归因；只有逐行分的方法 MUST 标为 `line-score` 并明确解释不可用；没有方法输出时 MUST 标为 `none`。页面 MUST 展示实际来源，MUST NOT 用排序分、其他方法贡献或静态规则补充缺失依据。

#### Scenario: 线性 log-odds 依据

- **WHEN** 响应包含 `attribution.kind=log-odds`
- **THEN** 页面显示前 3 个行内特征贡献、截距和其余贡献合计
- **AND** 固定说明“行级特征贡献，不是缺陷原因”

#### Scenario: 只有排序

- **WHEN** 方法只提供逐行排序分或没有可核对依据
- **THEN** 页面显示排序分并明确标注解释不可用
- **AND** 不渲染空贡献表，也不借用其他模型贡献

#### Scenario: 注意力依据

- **WHEN** 响应包含 `attribution.kind=attention`
- **THEN** 页面把权重标为注意力，不称因果解释或缺陷原因
