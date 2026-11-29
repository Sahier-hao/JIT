# Spec Delta

## ADDED Requirements

### Requirement: LLP-08 行级指标来源与候选身份

行级报告 SHALL 为每组指标记录 `lineMetricsSource`、`methodOutput`、候选身份和覆盖范围。方法自身输出 MUST 使用 `lineMetricsSource=method-output`；结构、关键词、文件顺序和随机基线 MUST 使用 `lineMetricsSource=candidate-heuristic-baselines` 且 `methodOutput=false`。作者表索引结果 MUST 使用独立字段并保留 `gitLine=null` 与原因；MUST NOT 与真实 Git 新侧行号候选合并成同一排行榜。

#### Scenario: 通用启发式

- **WHEN** 报告展示结构、关键词、文件顺序或随机打分
- **THEN** 每组指标标明来源为候选启发式基线且不是方法输出

#### Scenario: 作者表索引

- **WHEN** 作者数据只提供文件与表内行索引
- **THEN** 结果保留表索引身份和 `gitLine=null` 原因，不声明真实 Git 行定位

#### Scenario: 混合来源比较

- **WHEN** 两个行级结果的候选身份或来源不同
- **THEN** 报告声明不可直接排名，并分别给出共同可评分范围与完整覆盖
