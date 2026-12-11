## Why

SZZ 已经为每个修复提交保存 issue 标题、labels、提交说明和修复信号来源，但标签只有「是否缺陷引入」，没有「缺陷是什么类型」。审查者能看到某次提交被后续修复命中，却无法判断修复属于配置、数据库、GUI、网络、性能、权限/弃用、程序异常、安全还是测试代码。数据版本详情、分支分析提交详情和后续按类型复核都缺少这一层事实。

## What Changes

- 固定采用 Catolino et al. 2019《Not all bugs are the same》的 9 类缺陷类型，并增加「未分类」；分类体系、关键词表和规则版本 `defect-type-rules-v1` 写入代码与文档。
- 新增可解释的规则分类器 v1：信号优先级为 issue labels > issue 标题 > 修复提交说明；输出主类型、全部命中类型、命中信号、命中词和置信档（高/中/低/无）。离线或没有 token 时只用提交说明并如实标注。
- 修复提交上的类型沿 SZZ 证据传播给引入提交；同一引入提交可对应多个修复，分别保存类型与证据。
- 分类结果写入受哈希保护的 SZZ 类型旁车，作为数据版本清单的可选字段；旧数据集、CSV 导入和 Kamei 2013 ZIP 显示「无类型信息」。
- CSV 导入接受可选 `defect_type` 列，按固定体系校验；非法值整批报错。新采集与导出的 CSV 增加 `defect_types` 列。
- 缺陷类型是标签派生信息，绝不进入任何模型的入模特征；增加守卫测试。
- 数据版本详情的「SZZ 标签流程」增加类型分布，并可下钻到修复提交、命中信号和命中词；分支分析的提交详情与缺陷引入证据显示类型和置信档。

## Capabilities

### New Capabilities

- `defect-type-classification`：缺陷类型体系、可解释规则、旁车、证据传播、派生数据边界与抽样复核。

### Modified Capabilities

- `szz-flow-visualization`：流程面板增加类型分布与按类型下钻。
- `commit-risk-review`：提交详情与缺陷引入证据显示类型和置信档。
- `user-data-workspace`：CSV 导入校验 `defect_type`，导出 CSV 带 `defect_types`。
- `feature-schema-versioning`：缺陷类型不得进入任何 schema 的入模字段。
- `dataset-registry`：可选类型旁车的声明、校验与导出。
- `product-documentation`：参考论文与来源补充 Catolino et al. 2019，并说明分类边界。

## Impact

- 后端新增 `ml/defect_types.py`，扩展 SZZ 采集、数据集清单、目录库证据字段、CSV 导入与数据导出、SZZ 流程投影。
- 目录库新增前向迁移（提交证据类型字段与导入类型字段），升级前备份本机库。
- 前端新增类型分布、按类型下钻、提交详情类型标签和证据类型展示。
- 公开文档更新《参考论文与来源》与《缺陷标签与评估指标》；产品文档与验证证据同步更新。
- 不改变现有标签的正负判定、模型输入、默认模型或历史结果；旧数据按缺失类型显示。
