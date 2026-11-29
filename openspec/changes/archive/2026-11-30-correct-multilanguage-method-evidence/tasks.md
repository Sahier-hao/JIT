# Tasks

## 1. 运行产物与矩阵派生

- [x] 1.1 新增多语言运行目录规范：`run.json`、`metrics.json`、`predictions.jsonl`、`environment.json`、`run.log`，行级运行追加 `line-predictions.jsonl`
- [x] 1.2 `multilang-evaluate` 从运行目录派生 35 格，缺失运行时输出具体 blocker，不再用方法名布尔值推断
- [x] 1.3 运行清单记录 `method`、`language`、`datasetVariant`、`smokeType`、`authorProtocol`、`materialHashes`、`runId`、`command`、`split`、`seed`、`environment` 和 `status`
- [x] 1.4 失败运行落盘并支持按相同材料与配置续跑，不覆盖非空运行目录

## 2. DeepJIT 语义纠正

- [x] 2.1 登记 DeepJIT 作者 OpenStack 运行，格改到 `python`，标 `messageOnly=true`、`codeLevelAuthorProtocol=false`
- [x] 2.2 DeepJIT `java` 格改为 `not-run`，blocker 说明没有 Java 作者数据或本地迁移运行
- [x] 2.3 在 blocker 中记录 OpenStack code 列占位串 `added _ code removed _ code`；作者权重不得用于真实代码推理
- [x] 2.4 若新增代码级迁移运行，使用本地真实 added/removed code，独立命名并标为 migration，不计入作者协议

## 3. JITLine 数据版本与行级指标来源

- [x] 3.1 JITLine 按 `jitfine-baseline`、`released-openstack`、`released-qt` 拆分运行身份；原 pickle 缺失只作为 Java 作者表变体的 blocker
- [x] 3.2 运行 released Qt 表并登记 `runId`、指标、行级预测和覆盖
- [x] 3.3 通用 `structure-v1`/`keyword-v1`/`file-order-v1`/random 指标改标 `lineMetricsSource=candidate-heuristic-baselines`、`methodOutput=false`
- [x] 3.4 JITLine/JIT-Fine/JIT-Smart 作者行级结果放 `authorLineMetrics`，保留表内索引与 `gitLine=null` 原因

## 4. 门槛、分类与证据

- [x] 4.1 四个门槛由代码读取并执行，低于门槛时 `formalEvaluation=false`、`evidenceLevel=exploratory`
- [x] 4.2 Go 行级因含正例提交不足标为 `exploratory`，保留真实指标
- [x] 4.3 24 个原 blocked 格按 smokeType `a/b/c` 重分类，并为每格写具体 blocker 或运行引用
- [x] 4.4 重新生成 `method-matrix.json`、`matrix.json`、`comparison.json`、`status.json`，重新冻结并校验证据
- [x] 4.5 更新多语言 README 与公开说明，区分真实运行、作者协议、迁移和探索性结论

## 5. 本地 adapter 解阻顺序

- [x] 5.1 先为 JavaScript/TypeScript 实现可运行的方法 adapter，并产出真实运行
- [x] 5.2 再为 Python 实现 adapter
- [x] 5.3 再为 C 实现 adapter
- [x] 5.4 C++/Go 只做探索性运行或明确样本不足，不宣称正式语言结论

## Workflow follow-up

- 归档后同步 `multilanguage-jit-validation`、`author-method-reproduction` 与
  `line-level-prediction` 主规格。
- 重新冻结证据并创建或更新对应 GitHub PR。
