# Design

## Context

`multilang-evaluate` 目前直接读取 registry，现场训练 Kamei 基线并计算候选启发式，再用 `_method_cell` 里的 `if method == ...` 分支生成 35 格。只有测试正例门槛在 `_commit_baseline` 里写死；含正例提交、候选行和仓库数门槛没有被读取。作者方法结果来自 `docs/evidence/add-author-method-reproduction/metrics-summary.json`，但运行目录没有方法×语言身份，DeepJIT 还被记在 Java。

## Goals / Non-Goals

**Goals:**

- 每个声明“已运行”的格子都能指向一个包含运行清单、指标、预测和环境的目录。
- 修正 DeepJIT、JITLine 的语言和数据版本身份。
- 把候选启发式基线从方法行级指标中分离。
- 在代码中执行冻结门槛，并让探索性与正式结论可区分。
- 保留失败运行和续跑能力。

**Non-Goals:**

- 不在本变更中重训 JIT-Fine/JIT-Smart 的 50 epoch 作者协议。
- 不为缺 GPU 的方法伪造完成状态。
- 不把不同成员或不同候选总体拼成排行榜。

## Decisions

1. **运行目录是矩阵唯一事实源。** 每次提交级或行级运行写入
   `backend/artifacts/multilang/runs/<language>/<method>/<runId>/`，至少包含
   `run.json`、`metrics.json`、`predictions.jsonl`、`environment.json` 和 `run.log`；
   行级运行追加 `line-predictions.jsonl`。`run.json` 固定 `method`、`language`、
   `datasetVariant`、`smokeType`、`authorProtocol`、`materialHashes`、`command`、
   `split`、`seed`、`environment` 和 `status`。矩阵只接受带有效 `run.json` 的引用；
   没有运行目录的格必须给出具体 `blocker`，不能凭方法名推断“已实现”。
2. **数据版本是方法身份的一部分。** JITLine 的 `jitfine-baseline`、
   `released-openstack`、`released-qt` 分别形成独立运行与格字段
   `datasetVariant`。原 pickle 缺失只写在 Java 作者表变体的 blocker，不复制到
   Python/C++ released 表。
3. **DeepJIT 消息协议单独标识。** OpenStack pickle 的 code 列全部是
   `added _ code removed _ code`，作者权重只消费消息。作者格固定为
   `language=python`、`authorProtocol=true`、`messageOnly=true`、
   `codeLevelAuthorProtocol=false`，并在 blocker 中给出占位串证据。Java 格为
   `not-run`。任何代码级作者协议声明必须来自新的迁移运行，不能复用该权重。
4. **行级指标分源。** 格子保留 `lineMetrics` 时必须有
   `lineMetricsSource` 和 `methodOutput`。通用结构/关键词/文件顺序/随机分数标为
   `candidate-heuristic-baselines`、`methodOutput=false`；JITLine/JIT-Fine/JIT-Smart
   的作者表输出放 `authorLineMetrics`，并保留 `lineUnit=author-table-index` 和
   `gitLine=null` 原因。
5. **门槛在派生时执行。** `minimumTestPositives` 用于提交运行；
   `minimumCommitsWithPositives` 与 `minimumCandidateLines` 用于行级运行；
   `minimumRepositoriesForGeneralization` 用于语言级泛化声明。门槛不通过时
   `formalEvaluation=false`，`evidenceLevel=exploratory`，原因写入 `formalGate`。
6. **smokeType 三档。** `a` 表示本地固定数据上的真实运行（Kamei 统一基线、本地
   adapter）；`b` 表示作者输入或作者发布表上的运行（DeepJIT 作者权重、JITLine
   作者表变体、JIT-Fine/JIT-Smart 作者数据小跑）；`c` 表示没有可运行输入或因
   样本/设备阻塞的格。`c` 格保留具体 `blocker`，不伪造指标。
7. **失败与续跑。** 运行开始即写 `run.json`；失败时写 `status=failed`、
   `failure.code`、`failure.message` 和日志。相同材料哈希、配置与命令生成相同
   `runId`；已完成的阶段不重算，缺失阶段继续，非空目录不静默覆盖。
8. **证据冻结只接受可读文本。** 结构化证据中出现 U+FFFD 或连续问号时冻结失败；
   证据目录用 `.gitattributes` 固定字节，避免换行归一化改变哈希。

## Risks / Trade-offs

- **现有运行目录不足** → 先登记已有 DeepJIT 作者运行，再为 Kamei 本地基线和
  JITLine released Qt 生成真实运行；没有运行的格保持 blocked。
- **单仓库语言** → 所有当前语言都达不到仓库数门槛，正式评价保持 false；这是
  预期结论，不通过补充仓库数量以外的方式绕过。
- **候选启发式仍有用** → 保留为独立基线，供行级方法比较，但不再冒充方法输出。
- **本地 adapter 扩大范围** → 只接受真实数据、真实训练和真实预测；adapter 结果
  使用独立方法版本，不改变作者协议格。

## Migration Plan

新增运行目录和矩阵字段是向后兼容的读取扩展；`method-matrix.json` 重新生成后，
旧的 `matrix.json` 别名同步更新。历史数据集、作者运行和 v2 模型不重写。失败运行
保留在原目录，不通过清理掩盖。

## Open Questions

无阻塞问题。JIT-Fine/JIT-Smart 的 50 epoch 作者协议仍由设备条件决定，记录为
后续运行，不在本变更中宣称完成。
