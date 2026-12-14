# defect-type-classification Specification

## Purpose

在 SZZ 的「是否缺陷引入」之外，为修复提交提供可解释、可追溯的缺陷类型，并沿证据传播到引入提交。类型采用 Catolino et al. 2019 的固定体系，只作为标签派生信息展示、导出和人工抽样复核，不改变二元标签，也不进入模型输入。

## Requirements

### Requirement: DTC-01 固定缺陷类型体系与规则版本

系统 SHALL 使用固定缺陷类型体系对修复提交分类：配置、数据库、GUI、网络、性能、权限/弃用、程序异常、安全、测试代码，另加未分类。体系、中英文名称、固定顺序、关键词表与规则版本 MUST 由代码与文档共同声明；新采集的当前规则版本 MUST 为 `defect-type-rules-v2`，`defect-type-rules-v1` MUST 保留为可读的历史版本。v2 MUST 只在 v1 之上追加关键词，MUST NOT 删除、改写或重算 v1 记录；v2 分类 MUST 先按 v1 判定，v1 已命中的文本 MUST 保持原主类型、全部命中类型、信号与置信档，只有 v1 未分类时才使用追加词条。分类 MUST NOT 改变缺陷是否引入的二元标签。体系来源 MUST 引用 Catolino et al. 2019《Not all bugs are the same》，NOT 把规则分类表述为该论文分类器的复现或人工确认。

#### Scenario: 查看类型体系

- **WHEN** 用户查看新采集数据版本的类型分布或公开文档
- **THEN** 可见 9 个固定类型与「未分类」，并显示规则版本 `defect-type-rules-v2`

#### Scenario: 读取旧 v1 类型记录

- **WHEN** 数据版本的缺陷类型旁车由 `defect-type-rules-v1` 生成
- **THEN** 类型分布与记录显示 `defect-type-rules-v1`，不按 v2 重算或改写

#### Scenario: 类型不改变标签

- **WHEN** 一个修复提交被归为任一类型或未分类
- **THEN** 其引入提交的正例标签、观察窗口和成熟状态保持不变

### Requirement: DTC-02 可解释分类与置信档

分类器 SHALL 按信号优先级依次尝试 issue labels、issue 标题、修复提交说明（标题与正文），第一个产生命中的信号层决定本次分类。输出 MUST 包含主类型、全部命中类型、命中信号、命中词和置信档；置信档 MUST 为 issue label 命中 `high`、issue 标题命中 `medium`、仅提交说明命中 `low`、没有命中 `none` 且主类型为未分类。离线、未配置 token 或 issue 查询失败时 MUST 只用提交说明并标注 issue 元数据不可用或缺失，MUST NOT 伪造 issue 标题或 labels。

#### Scenario: issue 标签命中

- **WHEN** 修复提交关联的 issue 快照 labels 含性能关键词
- **THEN** 主类型为性能，置信档为高，并保存命中的 label 文本与 issue 编号

#### Scenario: 只有提交说明

- **WHEN** 修复提交没有可用 issue 快照，提交说明含安全关键词
- **THEN** 主类型为安全，置信档为低，并标注 issue 元数据不可用

#### Scenario: 没有命中

- **WHEN** 三个信号层都没有命中任何类型关键词
- **THEN** 主类型为未分类，全部命中类型为空，置信档为无

### Requirement: DTC-03 修复提交类型旁车与证据传播

系统 SHALL 为每个修复提交保存一条类型记录，并在 SZZ 证据行上传播该修复提交的类型、主类型与置信档。类型记录 MUST 包含修复提交、标题、主类型、全部命中类型、置信档、命中信号与命中词、issue 引用、issue 元数据状态、规则版本与修复时间。类型记录 MUST 写入受 SHA-256 保护的 SZZ 类型旁车，清单 MUST 以可选字段声明旁车路径、校验值、记录数与规则版本。同一引入提交对应多个修复提交时 MUST 分别保存每条证据及其类型，MUST NOT 合并覆盖。缺失旁车的旧数据集 MUST 显示「无类型信息」，MUST NOT 用推断补齐。

#### Scenario: 多个修复指向同一引入提交

- **WHEN** 同一引入提交被两个修复提交命中，且两个修复被归为不同类型
- **THEN** 该提交的证据列表保留两条记录，分别显示各自的类型与置信档

#### Scenario: 旁车校验失败

- **WHEN** 类型旁车不可读或 SHA-256 与清单不一致
- **THEN** 不展示部分类型分布，显示校验失败的缺口

#### Scenario: 旧数据集

- **WHEN** 数据版本没有类型旁车或类型摘要
- **THEN** 流程面板显示「无类型信息」，不展示零计数分布

### Requirement: DTC-04 派生数据边界与导出

缺陷类型 SHALL 是标签的派生信息，MUST NOT 进入任何模型 schema 的入模字段（`in_model_names`）、模型输入或训练特征。新采集的 CSV MAY 增加 `defect_types` 列用于导出与核对；该列 MUST NOT 被当作 schema 字段。数据导出 CSV SHALL 保留或增加 `defect_types` 列；类型列缺失的旧数据集 MUST 明确显示无类型信息。系统 MUST 有自动化测试守住类型列不属于任何入模字段。

#### Scenario: 训练字段不含类型

- **WHEN** 检查任一已注册 schema 的入模字段或任一采集记录的模型输入
- **THEN** 不包含缺陷类型、主类型、置信档或 `defect_types` 列

#### Scenario: 导出带类型列

- **WHEN** 用户导出新采集的数据集 CSV
- **THEN** CSV 含 `defect_types` 列，值为该提交证据类型的固定键聚合；没有证据时留空

### Requirement: DTC-05 分层抽样复核

系统 SHALL 支持从修复提交类型记录中按类型分层导出抽样表，列 MUST 至少包含 `sha`、`title`、`ruleResult` 和留空的 `manualType`。抽样 MUST 如实反映规则输出；在人工标注完成前 MUST NOT 计算或声称分类准确率，MUST NOT 自动填写人工类型。

#### Scenario: 导出待标注样本

- **WHEN** 管理员对一组修复提交执行类型抽样导出
- **THEN** 得到按类型分层的 CSV，`manualType` 为空，规则结果来自已保存的类型记录

### Requirement: DTC-06 人工标注评估与冻结留出集对比

系统 SHALL 提供缺陷类型评估命令，读取人工标注 CSV（至少含 `sha`、`manualType`，规则主类型来自 `ruleResult` 或可选 `ruleType`），输出总体准确率、每类精确率与召回率、混淆矩阵和未分类占比。评估 MUST 只统计 `manualType` 非空的行，并同时报告样本总数、已标注数与未标注数；没有任何已标注行时 MUST NOT 计算或声称准确率。评估 MUST NOT 填写人工列或根据标题推断人工类型。系统 SHALL 提供留出集划分与规则对比命令：留出集 MUST 在规则调整前按固定种子冻结，MUST 与开发集互斥；v2 与 v1 的对比 MUST 在该留出集上重放，并报告覆盖率、类型分布、规则一致性与 v1 重放核对结果；没有人工标注时 MUST NOT 把覆盖率表述为准确率。

#### Scenario: 人工列全空

- **WHEN** 评估命令读取 60 行 `manualType` 全空的抽样 CSV
- **THEN** 报告样本总数 60、已标注 0、准确率为空并给出未计算原因，未分类占比只按规则输出统计

#### Scenario: 部分标注

- **WHEN** 评估命令读取只有部分行填写 `manualType` 的 CSV
- **THEN** 准确率与每类指标只使用已标注行，报告写明已标注数与未标注数，未分类作为一个类别参与混淆矩阵

#### Scenario: 留出集对比

- **WHEN** 用户对冻结留出集执行 v1/v2 对比
- **THEN** 报告留出提交数、v1 与 v2 的各类型计数和未分类占比、v1→v2 迁移矩阵与 v1 重放一致性，并注明这不是准确率

#### Scenario: 留出集被污染或计数不一致

- **WHEN** 留出集文件与开发集重叠、计数不符或缺少固定 revision
- **THEN** 拒绝对比并说明具体原因，不输出部分指标
