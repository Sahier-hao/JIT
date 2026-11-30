# Proposal

## Why

当前 35 格方法矩阵由代码里的方法分支和布尔值拼出，不是从真实运行产物派生。DeepJIT 的作者数据被记在 Java 格，但其 OpenStack 权重只消费提交消息，代码列是占位串；JITLine 的通用行级启发式被写进方法行级指标；四个样本门槛只有测试正例一项在代码里生效。继续用这张矩阵会同时高估作者协议完成度和行级方法能力。

## What Changes

- 每格必须引用一个真实运行目录；`run.json` 记录方法、语言、数据版本、smokeType、作者协议、材料哈希、运行标识和环境，`metrics.json`、`predictions.jsonl`、行级预测和日志随运行保存。失败也落盘，并支持按相同材料续跑。
- DeepJIT 作者格改到 OpenStack/Python，标 `messageOnly=true`；Java 格改为未运行；Python 格记录“作者数据存在但代码列是占位串”，作者权重只用于消息推理。代码级作者协议需要本地真实 added/removed code 的新迁移运行，单独命名。
- JITLine 按数据版本拆格：Java 使用 JIT-Defect4J 作者固定基线，Python 使用 released OpenStack 表，C++ 使用 released Qt 表；原 train/test/dict pickle 缺失只作为该数据的独立阻塞，不概括到所有语言。
- JITLine/JIT-Fine/JIT-Smart 的 `lineMetrics` 与候选启发式基线分离：通用结构/关键词/文件顺序分数标为 `candidate-heuristic-baselines` 且 `methodOutput=false`；作者行级结果放独立字段。
- 矩阵从运行产物派生，四道门槛（测试正例、含正例提交、候选行、仓库数）由代码执行。低于门槛的运行保留真实指标但标为探索性；Go 行级明确标为 `exploratory`。
- 24 个原 blocked 格按 smokeType 重分类：本地数据 adapter 可运行的真实小跑、作者输入/发布表运行、以及有具体依赖或样本阻塞的格。按 JavaScript、TypeScript、Python、C 的顺序解阻本地 adapter；C++、Go 只做探索性结论。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `multilanguage-jit-validation`: 矩阵来源、DeepJIT 语言与消息协议、JITLine 数据版本、行级指标来源、门槛执行和 smokeType 分类。
- `author-method-reproduction`: 作者权重只消费消息时的身份与边界、JITLine 数据版本身份、作者行级指标与通用启发式的分离。
- `line-level-prediction`: 行级指标必须标明来自方法输出还是候选启发式基线，并记录共同可评分范围。

## Impact

- 后端多语言评估、author-repro 运行清单、矩阵生成和证据冻结。
- `method-matrix.json`、`matrix.json`、`comparison.json`、`status.json` 与相关证据摘要。
- 不改变产品默认模型、发布资格、项目分析或用户可选模型；不修改历史数据集、v2 模型和既有运行产物。
