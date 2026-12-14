## MODIFIED Requirements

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

## ADDED Requirements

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
