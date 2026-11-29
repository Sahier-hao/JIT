# Spec Delta

## MODIFIED Requirements

### Requirement: MLJ-04 方法语言覆盖矩阵

矩阵 SHALL 为五方法×七语言逐格记录：材料、输入契约、依赖、真实数据小跑、作者协议、正式评价、提交输出、行级输出和阻塞。每个声明已运行的格 MUST 引用一个真实运行目录，运行清单 MUST 记录方法、语言、数据版本、`smokeType`、作者协议、材料哈希、运行标识、命令、切分、种子、环境和状态。没有运行目录的格 MUST 给出具体阻塞，MUST NOT 根据方法名或历史摘要推断为已运行。Kamei、DeepJIT 的行级栏 MUST 标明“方法不提供”；迁移版本 MUST 具独立身份，不能计入作者原结果。

#### Scenario: 查看已运行格

- **WHEN** 矩阵某格声明真实数据小跑或作者协议
- **THEN** 该格返回 `runId`、`smokeType`、`authorProtocol`、`materialHashes`、运行状态和指标文件身份
- **AND** 运行目录缺失、清单无效或材料哈希不符时该格不得标为已运行

#### Scenario: 方法不提供行级

- **WHEN** 查看 Kamei 或 DeepJIT
- **THEN** 行级栏明确为方法不提供，而不是缺数据或空结果

#### Scenario: 方法输入不兼容

- **WHEN** DeepJIT/JITLine/JIT-Fine/JIT-Smart 缺少对应语言的固定编码器或输入
- **THEN** 格子记录具体阻断阶段和复现条件，不借用其他方法结果

#### Scenario: 同一语言有多个状态

- **WHEN** 某方法完成真实小跑但未完成作者协议
- **THEN** 两个状态分别记录，不能用“已完成”笼统表示

### Requirement: MLJ-05 分层评价与可比性

提交级评价 SHALL 使用同一数据版本、同一测试成员、同一标签和同一阈值比较可用方法。行级评价 SHALL 使用同一候选总体，并同时报告共同可评分范围与完整范围。样本、成员、候选、语言或协议不一致时 MUST 声明不可直接排名。行级指标 MUST 标明来源：方法自身输出使用 `lineMetricsSource=method-output` 和 `methodOutput=true`；候选启发式或随机基线使用 `lineMetricsSource=candidate-heuristic-baselines` 和 `methodOutput=false`。作者表索引结果 MUST 作为独立字段报告，并保留 `gitLine=null` 与原因。

#### Scenario: 同成员提交比较

- **WHEN** 两个方法在同一语言测试成员上都有输出
- **THEN** 报告 AP、ROC-AUC、阈值指标和 effort-aware 指标，并声明成员一致

#### Scenario: 行级覆盖不同

- **WHEN** 深度方法截断部分候选行
- **THEN** 完整范围与共同可评分范围分开报告，并记录未覆盖原因

#### Scenario: 不同候选总体

- **WHEN** 两个行级方法使用不同候选或标签状态
- **THEN** 报告不可直接排名并列出差异，不计算统一最佳方法

#### Scenario: 启发式被当作方法输出

- **WHEN** 通用结构、关键词、文件顺序或随机分数被写入某方法的行级指标
- **THEN** 该指标必须标为候选启发式基线且 `methodOutput=false`，不得进入方法能力结论

### Requirement: MLJ-06 最小样本与语言结论

每种语言 SHALL 在查看测试结果前固定最少成熟正例、最少含正例提交、最少候选行和仓库来源门槛。四个门槛 MUST 由评价代码读取并执行，MUST NOT 只写在报告 JSON 中。低于门槛的结果 MUST 标为探索性；正式语言结论 MUST 说明证据覆盖和数据来源，MUST NOT 用宏平均掩盖不足语言。单仓库语言 MUST NOT 声明未见仓库泛化。

#### Scenario: 成熟正例不足

- **WHEN** 某语言测试正例低于冻结门槛
- **THEN** 保留真实运行和指标，但标为探索性，不宣称该语言支持

#### Scenario: 含正例提交或候选行不足

- **WHEN** 行级运行的含正例提交或候选行低于冻结门槛
- **THEN** `formalEvaluation=false`、`evidenceLevel=exploratory`，并在 `formalGate` 中写明未通过项

#### Scenario: 只有单仓库

- **WHEN** 某语言只有一个固定仓库
- **THEN** 报告说明无法做未见仓库泛化，不把仓库内结果称为跨项目证据

## ADDED Requirements

### Requirement: MLJ-10 运行产物与失败续跑

每次语言或方法运行 SHALL 在开始后立即写入运行目录，成功与失败都保留 `run.json`、`metrics.json`（若已产生）、`predictions.jsonl`（若已产生）、`environment.json` 和日志。失败运行 MUST 记录失败阶段、错误码和消息；相同材料哈希、配置和命令 MUST 生成相同运行标识。重复运行 MUST 复用已完成阶段，MUST NOT 静默覆盖非空运行目录。

#### Scenario: 运行失败

- **WHEN** 某语言或方法在预处理、训练或评价阶段失败
- **THEN** 该格保留 `status=failed`、失败阶段、错误码和日志，其他格继续运行

#### Scenario: 从已有产物续跑

- **WHEN** 使用相同材料与配置再次运行
- **THEN** 已完成阶段不重算，只补缺失阶段，并保留原失败记录

#### Scenario: 运行目录非空

- **WHEN** 目标运行目录已存在且非空
- **THEN** 系统拒绝覆盖并返回明确错误，不删除已有证据

### Requirement: MLJ-11 smokeType 与证据等级

每个方法语言格 SHALL 记录 `smokeType`：`a` 为本地固定数据上的真实运行，`b` 为作者输入或作者发布表上的运行，`c` 为没有可运行输入或受样本、设备、依赖阻塞的格。`smokeType=c` 的格 MUST 给出具体 `blocker`，MUST NOT 输出伪造指标。探索性结果 MUST 与正式评价分开标记，MUST NOT 把 `a/b` 运行自动写成正式语言结论。

#### Scenario: 本地真实运行

- **WHEN** 方法在本项目固定数据上完成预处理、训练、预测和评价
- **THEN** 该格标 `smokeType=a`，并保留运行与指标身份

#### Scenario: 作者输入运行

- **WHEN** 方法使用作者权重、作者表或作者固定划分完成运行
- **THEN** 该格标 `smokeType=b`，并记录数据版本和作者协议完成度

#### Scenario: 阻塞格

- **WHEN** 方法缺少对应语言输入、编码器、权重、设备或样本
- **THEN** 该格标 `smokeType=c` 并写明阻塞阶段与可复现条件
