# Design

## Context

见 [proposal](proposal.md) 与 [code-semantic-features](specs/code-semantic-features/spec.md)。当前实现边界：

- `ml/semantic.py` 负责文本 sidecar → 嵌入表 + 元数据，`artifacts.build_run` 通过 `--embedding-dir` 读取；只支持离线 CLI，`Schema.semantic` 已声明编码器、维度、池化与截断长度。
- `visitor` 训练入口 `services/training_tasks.py` 与 `research/user_training.py` 已走通「用户训练 → 显式登记 → 私有模型」，但只支持 JITLine 与 DeepJIT 消息版。
- PR 试用评分 `services/sync.py::_run_pr_trial` 默认用 `kamei14-git-v3` 计算专家特征；这是当前 PR 试用的默认口径，不是本方法的冻结口径。
- 分支分析把提交分数写入 `repository_commit.risk NOT NULL`，解释、排序与分布都默认每行都有分数。
- 本机 `backend/.cache/author-repro/codebert-base-3b0952fe` 已通过 `author_repro/catalog.json` 校验，权重哈希与固定值一致。

## Goals / Non-Goals

**Goals:**

- 让语义方法成为普通用户可训练、可登记、可用于 PR 与含文本分支分析的真实模型。
- 编码器身份、文本截断、缓存与模型身份可追溯，缺文本与缺权重都显式失败。
- 三方案同口径并列，不自动择优；旧离线运行与旧研究包保持不变。

**Non-Goals:**

- 不下载或替换编码器，不训练新的编码器权重，不做词元级归因。
- 不改变 JITLine/DeepJIT/JIT-Fine/JIT-Smart 的评分口径与历史结果。
- 不为缺文本的数据补文本、补零向量或回退纯专家分。
- 不把语义模型接入单条数值预测接口。

## Decisions

### D1. 本机固定编码器与材料根目录

编码器固定为 `microsoft/codebert-base`、revision `3b0952feddeffad0063f274080e3c23d75e7eb39`、mean pooling、最大 256 token、768 维。权重只从 `author_repro/catalog.json` 的 `codebert-base` 材料读取，并按 `fileHashes.pytorch_model.bin` 校验；加载用 `RobertaTokenizer/RobertaModel.from_pretrained(local_files_only=True)`，并显式核对 `RobertaModel` 类型、hidden size 768 与 tokenizer 类型。材料缺失、哈希不符或类型不符都以领域错误拒绝，不自动下载、不换模型。

材料根目录默认 `backend`，新增环境变量 `JIT_AUTHOR_MATERIAL_ROOT` 指向只读共享根（例如仅准备一次的本机缓存）；作者复现各材料共用该根，默认行为不变。

### D2. 嵌入缓存键、原子发布与进度

缓存键为 SHA-256，覆盖：

- `cacheVersion`；
- 编码器 `model`、`revision`、`pytorch_model.bin` 哈希；
- 数据集身份（`datasetVersion`、manifest SHA-256、CSV SHA-256、文本 SHA-256）；
- 截断规则版本 `diff-bound-v1` 与最大长度/池化方式。

缓存目录位于训练产物根 `artifacts/embeddings/codebert/<key>`，复用 `semantic.py` 的 `embeddings.npy`/`ids.json`/`meta.json` 格式。构建写入临时目录，`load_embeddings` 校验通过后再原子改名发布；已存在且校验通过直接复用，校验失败时删除并按同一身份重建（不改变身份，不静默换编码器或文本）。编码按固定 batch 推进，回调报告已完成条数、总条数、已用时间与按最近批次估计的剩余时间；训练任务把进度写入任务记录。

### D3. 输入拼接与三方案

矩阵顺序固定为「14 个专家字段（按 schema 的 log1p 变换）| 768 维语义向量」。分类器两档：

- 逻辑回归：`C=1`、`lbfgs`、`max_iter=1000`、`random_state=2026`；
- MLP：`hidden_layer_sizes=(64,32)`、`alpha=1e-4`、`max_iter=200`、`random_state=2026`。

两者都复用 `Log1pColumns` 与 `ExpertStandardScaler`：只标准化专家块，语义块保持编码器原值。三方案分别用 `kamei14-git-v2`、`code-semantic-codebert-v1`、`kamei14-semantic-codebert-v1`，在同一 `split_records` 时间切分与同一测试成员上训练和评价；指标集为 `metric-set-v2`，报告 AP、ROC-AUC、Popt、Recall@20%LOC，并记录编码、逐方案训练与总耗时。测试结果只并列，不自动择优。

### D4. 用户语义训练包与登记

产物目录包含：

- `model.joblib`：融合方案的完整 sklearn `Pipeline`；
- `training-baseline.json`：训练分区专家字段均值与语义块均值，供解释使用；
- `package.json`：格式 `codebert-semantic-user-v1`、服务输入 schema `codebert-semantic-pr-v1`、离线特征 schema、编码器身份、截断规则、数据来源、三方案指标、样本计数、语言、解释口径与文件哈希。

登记沿用 `ModelCatalog` 的 PR 试用路径，模型身份包含清单哈希与所有者；登记后模型归属当前账户、默认不共享、不设默认。点击「登记」是唯一发布动作，训练成功不自动登记。

### D5. PR 与分支评分

- PR：固定 base/head 快照，按提交计算 v2 专家特征（不使用 v3 默认），并从该提交的固定 patch 生成有界 diff 文本；文本构建复用 `collect._bound_patch` 的 `diff-bound-v1` 规则（每文件 80 行、每提交 8KB、跳过二进制），文本为「提交标题 + 有界 diff」，与训练侧一致。编码后按融合模型评分。
- 分支：当所选模型为语义服务 schema 时，采集显式带文本旁车；评分从文本旁车逐提交取文本并编码。采集与登记的数据版本保留 `text` 声明。
- 缺少可用文本（标题与 diff 都为空、或文本旁车没有该提交）的提交写为「未评分」，原因 `缺少代码文本`，并计入分析摘要；未评分不写零分、不进入分布、不参与风险排序、不回退专家-only 预测。模型身份在请求、作业、重试和结果中保持不变。

### D6. 服务输入 schema 与兼容

语义服务使用独立 schema `codebert-semantic-pr-v1`，其声明关联离线 `kamei14-semantic-codebert-v1`、编码器身份与截断规则。独立的服务 schema 避免把离线登记模型误送进 PR 试用路由，也避免把 PR 试用包误当成可加载的 `Snapshot`。旧 `kamei14-semantic-codebert-v1` 离线运行与旧 `code-semantic-codebert-v1` 运行继续按原 schema 校验与比较。

### D7. 分支存储的无分数表示

已评分的 `repository_commit` 保持 `risk NOT NULL` 与既有解释外键不变；未评分提交写入独立的 `repository_commit_unscored` 表（同一 `sync_id`、提交标识、时间与变更元数据，另存 `score_reason`）。这样旧查询、旧排序、旧解释和历史分数完全不受影响，未评分也永远不会被误读为 0 分。列表与单条详情按两张表合并读取，未评分行排在已评分行之后；分布、平均风险、高分占比和趋势只读取已评分表。迁移只新增表和训练进度列，不重建既有表、不复制既有行；一次性库验证新增表、旧评分与解释外键。

### D8. 解释

对语义融合模型：

- 基线 = 训练分区专家均值 + 训练分区语义均值；
- 语义块贡献 = 风险(当前专家, 当前语义) − 风险(当前专家, 语义均值)；
- 专家贡献 = 风险(当前专家, 语义均值) − 风险(专家逐项遮挡, 语义均值)；
- 输出一项「代码语义（768 维整体）」与逐专家项，总和等于相对基线的风险差。

不输出词元级归因；解释结果注明「语义块整体替换」口径。离线 `Snapshot` 语义运行同样按此口径，旧模型没有语义均值时不伪造，显示不可用原因。

## Risks / Trade-offs

- [1037 条训练样本、782 维输入在 CPU 上编码与训练耗时较长] → 固定 batch、单线程、缓存复用；训练页显示编码进度与预计剩余时间，实测耗时写入证据。
- [语义块整体替换的基线可能远离分布] → 只作为敏感度诊断，文档与结果明确不是因果或词元归因。
- [PR 提交 patch 与训练侧 `git log --patch` 的上下文行不同] → 统一用 `--unified=0` 与 `_bound_patch`，并在测试里对同一提交比对文本哈希。
- [旧库升级重建表可能影响解释外键] → 迁移在一次性库验证旧值、外键、排序与证据；升级前自动备份本机库。
- [部分提交没有文本导致覆盖不完整] → 明确显示未评分数量与原因，不用零分填补，不改变已有评分。
- [v3 默认 PR 口径与本方法 v2 冻结口径并存] → 语义路由显式固定 v2，测试守住不得读取 v3 特征。

## Migration Plan

1. 新增 `JIT_AUTHOR_MATERIAL_ROOT` 说明与本地材料校验；不改变默认材料路径。
2. 新增目录库迁移：可空风险、评分状态与原因；升级前备份，一次性库验证旧值/外键/排序/证据。
3. 发布语义训练方法与缓存；旧研究方法、旧离线运行与历史结果不动。
4. 启用 PR/分支语义评分；缺文本写未评分。
5. 回退：停止选择语义模型即可；新迁移保留旧列语义，旧代码不读取新列也能继续查询已评分行。

## Resolved Questions

- 编码器只用本机已校验材料，不下载、不换模型；材料根可通过 `JIT_AUTHOR_MATERIAL_ROOT` 指向只读共享目录。
- 语义服务 schema 独立于离线 schema，避免路由歧义与静默替换。
- 三方案不自动择优；融合方案是登记与服务的模型，另两方案只作为并列证据。
