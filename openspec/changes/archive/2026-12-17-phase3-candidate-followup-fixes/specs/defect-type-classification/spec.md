## MODIFIED Requirements

### Requirement: DTC-01 固定缺陷类型体系与规则版本

系统 SHALL 使用固定缺陷类型体系对修复提交分类：配置、数据库、GUI、网络、性能、权限/弃用、程序异常、安全、测试代码，另加未分类。体系、中英文名称、固定顺序、关键词表与规则版本 MUST 由代码与文档共同声明。新采集默认规则版本 MUST 为冻结的 `defect-type-rules-v1`；`defect-type-rules-v2` MUST 保留为需显式选择的可用版本，未获独立盲测收益证据前 MUST NOT 自动切换默认。v1 MUST 保留为可读历史版本，旧记录 MUST NOT 被删除、改写或重算；v2 MUST 仅在 v1 之上追加词条，分类 MUST NOT 改变缺陷是否引入的二元标签。体系来源 MUST 引用 Catolino et al. 2019《Not all bugs are the same》，NOT 把规则分类表述为该论文分类器的复现或人工确认。

#### Scenario: 查看类型体系

- **WHEN** 用户查看新采集数据版本的类型分布或公开文档
- **THEN** 可见 9 个固定类型与「未分类」，并显示默认规则版本 `defect-type-rules-v1`
- **AND** 文档说明 `defect-type-rules-v2` 需显式选择，未获独立收益证据前不自动切换

#### Scenario: 显式选择 v2 采集

- **WHEN** 采集命令显式指定 `defect-type-rules-v2`
- **THEN** 新写的类型记录与清单保存 `defect-type-rules-v2`，未指定的采集仍写 `defect-type-rules-v1`
- **AND** v2 仅在采集入口显式指定规则版本时用于新采集，不自动用于新采集

#### Scenario: 读取旧 v1 类型记录

- **WHEN** 数据版本的缺陷类型旁车由 `defect-type-rules-v1` 生成
- **THEN** 类型分布与记录显示 `defect-type-rules-v1`，不按 v2 重算或改写
- **AND** v1 历史版本保持可读，旧记录不删除、不改写、不重算

#### Scenario: v2 一致性词条不误判文档维护

- **WHEN** 文本为 `Keep documentation formatting consistent` 或 `Improve consistency of Javadoc`
- **THEN** v2 主类型为未分类，不产生信号
- **AND** 真实行为描述 `Ensure the consistency of the fields initial values` 或 `Inconsistent behaviour in key/value pairs` 仍按程序异常命中，信号词分别为 `consistency`、`inconsistent`

#### Scenario: 类型不改变标签

- **WHEN** 一个修复提交被归为任一类型或未分类
- **THEN** 其引入提交的正例标签、观察窗口和成熟状态保持不变

#### Scenario: v2 仅在 v1 未分类时使用追加词条

- **WHEN** 使用 v2 对文本分类
- **THEN** 先按 v1 判定，v1 已命中的文本保持原主类型、全部命中类型、信号与置信档
- **AND** v2 只在 v1 之上追加关键词，不删除或改写任何 v1 词条；只有 v1 未分类时才使用追加词条

#### Scenario: v2 一致性词条限定搭配与词形

- **WHEN** v2 的一致性词条参与分类
- **THEN** 仅当 `consistent`/`consistency`/`inconsistent`/`inconsistency` 直接修饰行为、字段、值、结果、输出、返回或状态时命中
- **AND** 不用裸词把文档格式或 Javadoc 维护判定为缺陷，信号词与命中文本的对应词形一致

### Requirement: DTC-06 人工标注评估、来源核验与独立盲测对照

系统 SHALL 提供缺陷类型评估命令，读取人工标注 CSV 并输出总体准确率、每类精确率与召回率、混淆矩阵和未分类占比；评估 MUST 只统计 `manualType` 非空行，报告样本总数、已标注数与未标注数，无已标注行时 MUST NOT 计算或声称准确率，MUST NOT 填写人工列或按标题推断人工类型。报告 MUST 区分规则声明与已核验来源，CSV 全部行声明同一规则且不与 `--rule` 冲突时才把该规则写入顶层 `rule` 并标记来源已核验；混合版本、缺声明、非法规则或冲突 MUST 拒绝并说明原因。

系统 SHALL 提供开发验证集划分与独立盲测对比命令：开发验证集按固定种子与 v1 记录冻结、开发集与验证子集互斥并保留历史产物，MUST NOT 表述为独立泛化证据；盲测样本在规则冻结后从另一未调参公开仓库固定 revision 与固定成员生成，排除历史已用与重复提交并先于对照提交，一次性重放 v1/v2、核对 v1 重放一致并报告覆盖率、类型分布、规则一致性与变更明细，MUST NOT 把覆盖率当准确率、伪造人工类型或据结果调整规则。

#### Scenario: 人工列全空

- **WHEN** 评估命令读取 60 行 `manualType` 全空的旧抽样 CSV
- **THEN** 报告样本总数 60、已标注 0、未标注 60、准确率为空并给出未计算原因，未分类占比只按规则输出统计

#### Scenario: 部分标注

- **WHEN** 评估命令读取只有部分行填写 `manualType` 的 CSV
- **THEN** 准确率与每类指标只使用已标注行，报告写明已标注数与未标注数，未分类作为一个类别参与混淆矩阵

#### Scenario: 旧 CSV 的规则声明不能冒充已核验

- **WHEN** 评估命令对没有 `rule` 列的旧 CSV 传入 `--rule defect-type-rules-v2`
- **THEN** 报告顶层 `rule` 为空，来源状态为 `declared`、已核验为否，`declaredRule` 记录命令行声明
- **AND** 不凭修改 `--rule` 把未核验预测声称为另一版规则

#### Scenario: 规则来源已核验与冲突拒绝

- **WHEN** 标注 CSV 的 `rule` 列全部为 `defect-type-rules-v1` 且未传入冲突的 `--rule`
- **THEN** 报告顶层 `rule` 为 `defect-type-rules-v1` 且来源标记为已核验
- **AND** 若同时传入 `--rule defect-type-rules-v2`，评估报错拒绝

#### Scenario: 留出集对比

- **WHEN** 用户对原留出集（现称开发验证集）执行 v1/v2 对比
- **THEN** 报告标注开发验证角色、提交数、v1 与 v2 各类型计数与未分类占比、迁移矩阵和 v1 重放一致性，注明不是独立留出集且不是准确率

#### Scenario: 留出集被污染或计数不一致

- **WHEN** 开发验证集文件与开发集重叠、计数不符或缺少固定 revision
- **THEN** 拒绝处理并说明具体原因，不输出部分指标

#### Scenario: 独立盲测对照

- **WHEN** 用户对规则冻结后固定 revision 与固定成员的盲测样本执行 v1/v2 对比
- **THEN** 报告样本数、排除历史与重复计数、v1 与 v2 分布、迁移、新增命中与信号、v1 重放一致性，且注明这不是准确率、未据结果调整规则

#### Scenario: 评估输入列与输出指标

- **WHEN** 评估命令读取至少含 `sha`、`manualType` 的人工标注 CSV
- **THEN** 规则主类型来自 `ruleResult` 或可选 `ruleType`，规则来源来自可选 `rule` 或 `ruleVersion` 列
- **AND** 输出总体准确率、每类精确率与召回率、混淆矩阵和未分类占比，不填写人工列或根据标题推断人工类型

#### Scenario: 规则列混合、缺失或非法

- **WHEN** CSV 内混用规则版本、部分行缺少规则声明、规则值非法，或 CSV 规则与 `--rule` 冲突
- **THEN** 评估拒绝并说明原因，不输出部分指标

#### Scenario: 开发验证集固定划分与历史保留

- **WHEN** 生成或审阅开发验证集划分与规则对比报告
- **THEN** 划分按固定种子与 v1 记录冻结，开发集与验证子集互斥，历史划分与审计产物保留
- **AND** 原 Commons CLI 36 条因在剔除 `bug` 候选时已被观察并参与规则选择，称为开发验证集而非独立留出集，报告不表述为独立泛化证据

#### Scenario: 独立盲测样本生成约束

- **WHEN** 生成规则冻结后的独立盲测样本并执行对比
- **THEN** 样本来自另一未用于调参的公开仓库固定 revision，成员固定、排除历史已用提交与重复提交，并先于对照运行提交
- **AND** 在该固定成员上一次性重放 v1/v2，先核对 v1 重放与冻结记录一致，报告覆盖率、类型分布、规则一致性与变更明细
- **AND** 没有人工标注时不得把覆盖率表述为准确率，不伪造人工类型，运行后不据结果回头调整规则
