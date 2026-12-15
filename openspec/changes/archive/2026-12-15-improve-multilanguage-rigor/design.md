# Design

## Context

2026-12-13 的三仓库端到端证据在原隔离根中完成，数据窗口为 Flask `2016-01-02–2024-11-27`、Axios `2024-01-02–2026-11-16`、Commons Lang `2022-01-30–2026-10-30`。测试正例分别为 15、14、17，均低于冻结门槛 20。JITLine 先过滤文本再按时间重新切分，其测试成员与全量切分不同，原表只能并排列出 94、45、260 条交集，不能把各方法 AP 当作同一批提交上的排名。固定 PR 中，Axios 的一个文档提交和 Commons Lang 的一个测试提交未评分，`coverageComplete=false`。

现有基础设施：

- `services/dataset_builds.py` 的 `DatasetBuildService` 与 `services/sync.py` 的 `SyncService` 使用 600 秒执行时限，超时后终止隔离进程；长窗口公开仓库构建会先于 600 秒完成不到，或刚好超过。
- `research/user_training.py` 的 JITLine 训练与 `research/semantic_training.py` 的语义训练都保存 `model.joblib`、包清单和冻结切分；`reports/evaluation_matrix.load_dataset` 可重建 CSV 记录、文本旁车由 `research/text_dataset.dataset_rows` 读取。
- `multilanguage_capabilities.json` 是算法库只读证据源，`multilanguage.py` 校验结构，`MultilanguageCapabilityPanel` 展示端到端分区。
- 隔离根可复用公开 Git 缓存副本，构建器在无 GitHub token 时只按关键词识别修复提交，不访问 issue API。
- 首轮统一交集复算脚本留在隔离临时目录并依赖临时路径配置，检出仓库无法直接复跑；需要把核心流程整理为参数化 CLI，并把模型身份与数据版本核对、真实切分互斥和可信产物校验固化到仓库中。

## Goals / Non-Goals

**Goals**

- 让三个仓库的测试正例都达到至少 30，同时在报告中保留原窗口和原结果。
- 在五种方法共同可评分的交集上重新报告四项指标，并给出固定种子、1000 次 bootstrap 区间和相对时间/随机顺序基线的配对比较。
- 固定 PR 的每个提交都触及非文档、非测试代码文件，提交评分覆盖完整。
- 把统一交集、区间和配对结论接入只读算法库证据和公开文档，保持模型选择不变。

**Non-Goals**

- 不新增方法、模型、可选模型或默认模型，不改变 `selectableModels=[]`。
- 不把单仓库仓库内结果写成跨项目泛化，不按结果调整窗口或挑选好看的数字。
- 不重建或改写正式库、正式服务、其他工作区和用户数据；不触碰 P6b 密钥、远端 PR 评论或合并状态。
- 不为达到显著性而修改模型、特征或阈值；区间重叠时如实写“无显著差异”。

## Decisions

### 1. 隔离根与扩大样本

新隔离根 隔离临时根，使用一次性普通账户、独立目录库、数据集目录、产物目录、端口 18893 和公开 Git 缓存副本。窗口按“能覆盖至少 30 个测试正例”事先固定：

- Python `pallets/flask` / `main`：`2010-01-01–2026-12-01`；
- JavaScript `axios/axios` / `v1.x`：`2019-01-01–2026-11-16`；
- Java `apache/commons-lang` / `master`：`2012-01-01–2026-10-30`。

实际结束日期受分支 HEAD 限制，构建结果以 manifest 记录的窗口和 revision 为准，每次运行开始前固定窗口。Commons Lang 首次用 2015 年起窗口重建，统一交集只有 27 个正例，低于预设的 30 个样本门槛；为满足样本量下限把起点前移到 2012-01-01，扩展后的窗口在重训前固定，未根据 AP、ROC-AUC 等指标再次调整。原 2026-12-13 证据目录不删除、不改写。

### 2. 统一测试成员

全量方法（逻辑回归、随机森林、MLP、CodeBERT 语义逻辑回归）使用数据版本的 `temporal-70-15-15` 测试分区；JITLine 使用文本过滤后重新切分的测试分区。统一交集取两者按提交标识的交集，所有方法在该交集上重新计算 AP、ROC-AUC、Recall@20% LOC 和 Popt。交集为空、缺失任一方法或风险不是有限概率时明确失败，不补零、不替代方法。原始测试分区指标继续保留在报告中，两个口径不混用。

### 3. Bootstrap 区间与配对基线

- 区间：对交集内提交做有放回重采样，固定种子 `2026`、1000 次、95% 百分位区间；重复抽中的提交以 `id#copy` 保留，不合并。
- 指标：AP、ROC-AUC、Recall@20% LOC、Popt。方法指标沿用 `metric-set-v2` 的整提交预算和排序口径；基线按时间倒序（最新优先）和固定种子随机顺序排序，排序即基线分数。
- 配对比较：同一重采样内计算“方法减基线”的差值区间。模型与基线的边际区间有重叠时，结论只写“无显著差异”；不重叠且差值区间不包含 0 时才写优于或低于。
- 实现放在 `multilang_rigor.py` 的纯函数中，单元测试覆盖完美/反向排序、固定种子确定性、重叠判定、重复成员和非法输入。

### 4. 长窗口构建时限

`DatasetBuildService`、`SyncService` 与 `TrainingTaskService` 的构造参数继续支持显式 `timeout`；未传入时分别读取 `JIT_DATASET_BUILD_TIMEOUT`、`JIT_SYNC_TIMEOUT` 和 `JIT_TRAINING_TIMEOUT`，默认值仍为 600、600 和 1800 秒。取值必须是正整数，非法值在服务启动时明确失败。隔离验收设置 7200、3600 和 7200 秒，让超过默认时限但仍可完成的公开仓库构建和 CPU 训练真实跑完；正式部署不设置这些变量时行为不变。

### 5. 固定 PR 选择

在三个仓库的开放 PR 中，逐个检查每个提交的文件列表，只选择每个提交都至少触及一个非文档、非测试代码文件（`.py`、`.js`/`.ts`、`.java`）的 PR。文档、测试、CI、依赖清单提交可以同时存在，但每个提交必须另有代码文件。PR 的编号、base/head SHA 和提交评分覆盖写入证据；不为了覆盖完整而删改提交或伪造分数。

### 6. 证据接入

`multilanguage_capabilities.json` 的 `endToEndEvidence` 更新为本次窗口和模型结果，新增可选 `rigor` 对象（schema `multilanguage-jit-rigor-v1`）保存 bootstrap 设置、交集、逐方法区间和配对结论。后端校验 schema、交集计数、区间范围和固定的 1000 次/种子；缺失 `rigor` 时保持旧摘要兼容，存在但非法时明确失败。

前端客户端解析可选 `rigor`，面板在端到端分区内增加紧凑的统一交集块：交集成员/正例、AP 与 Recall@20% 的 95% 区间、相对时间顺序和随机顺序的结论。原有七语言摘要、方法说明、训练入口和模型选择不变。

### 7. 仓内复算 CLI 与可信产物校验

`backend/scripts/evaluate_rigor.py` 接收公开数据集 manifest、可信本地产物根目录、身份清单（schema `multilanguage-jit-q3-identities-v1`）、可选仓库 id、新的输出目录以及 bootstrap 种子/次数/切分预设；不读取账户、目录库或服务配置，也不依赖隔离临时根路径。身份清单作为信任锚，记录数据集版本、manifest SHA-256、revision、仓库地址和五个方法的 `modelId`、`runId`、`artifactKey`、模型文件 SHA-256。

`reports/rigor_identity.py` 负责读取身份清单与可信路径/摘要工具，`reports/rigor_artifacts.py` 在调用任何 `joblib.load` 前完成全部校验：各方法产物目录必须位于可信根目录内、不带路径穿越或符号链接；经典产物核对 manifest、release-report、split.json、source.json 与 summary 中的方法、数据版本、schema、指标口径、模型哈希与切分成员；JITLine 与语义产物核对包清单、源语言文本成员哈希、分区计数、文件摘要与嵌入表身份，并核对语义嵌入表与可训练记录集合一致。`reports/rigor_reproduction.py` 用 `split_records` 重算全量切分与 JITLine 文本过滤切分，确认训练/验证/测试两两无交集且时间边界不交叉，统一交集与两类训练/验证分区均无交集，评分覆盖必须精确等于交集成员；缺失、哈希不匹配、数据版本或切分不一致均明确失败。CLI 写出 `rigor.json` 与 `verification.json`，输出目录非空时拒绝覆盖；`reports/rigor_reproduction.py` 仅返回脱敏的事实摘要，不输出本机路径。测试用小型合成数据集与五类真实产物夹具覆盖成功复算、拒绝覆盖、模型损坏、元数据不匹配、缺失产物、身份缺损、路径穿越与切分交集/时间交叉。使用既有隔离产物只读复算三仓 15 组方法，60 个指标点估计与区间、120 项配对比较与已提交证据逐项一致，结果保存在 `docs/evidence/improve-multilanguage-rigor/recomputation-check.json`。

### 8. 人工 OpenAPI 严格契约与旧报告兼容

`docs/api/openapi.yaml` 是人工维护的严格公共响应契约；此前 `MultilanguageEvidenceRepository` 只声明到 `limitations`，缺少真实响应中的可选 `rigor` 对象。现在为仓库证据增加可选可空的 `rigor` 引用，并完整声明 `multilanguage-jit-rigor-v1` 的 bootstrap 设置、统一交集计数与成员哈希、逐方法指标/区间/时间与随机顺序配对比较/摘要、时间与随机顺序基线、仓库元数据、模型身份映射与标签映射。所有层级对象均设置 `additionalProperties: false`，不修改证据 JSON 或能力摘要数据，不伪造或删减区间与结论。

旧报告缺少 `rigor` 或显式写为 `null` 时保持兼容；新增的契约测试使用独立 JSON Schema 校验逻辑，对真实 HTTP 响应和当前证据做正向校验，并覆盖额外字段、缺失必填嵌套字段、非法结论、越界指标和错误 bootstrap 设置等反例。前端生成类型从人工契约重新生成；规格同步到归档 delta 与主规格。

## Migration Plan

无数据库迁移。正式库和正式服务不写入；隔离目录库由 `CatalogStorage.initialize()` 新建，证据目录为新增文件，旧证据和旧能力摘要字段保持可读。

## Risks / Trade-offs

- 长窗口增加训练和编码耗时：Flask 语义编码在 CPU 上需要约十分钟量级，三个仓库串行执行；超时或失败保留真实原因，不用其他方法替代。
- 时间顺序基线的“最新优先”与业务审查顺序一致，但与 Popt 的密度排序口径不同；报告分别说明排序规则，不把基线的 Popt 当作模型方法的 Popt。
- 测试正例达到 30 仍只是单仓库仓库内证据，不能证明未见仓库泛化；文档继续标注限制。
- 无 token 的 SZZ 使用关键词兜底，正例率可能偏离完整 issue 关联；该降级单独记录，不归因于方法失败。
- 统一交集会比全量测试集小，方法指标与原始表不可直接逐项比较；报告并列展示两个口径和交集大小。
- 复算 CLI 的信任锚是调用方提供的身份清单与可信本地产物根目录；哈希校验阻止加载不匹配或未列出的模型，但不对已经通过哈希锚定的可信产物提供沙箱隔离。身份清单缺失、重复方法或字段无效时直接拒绝。
