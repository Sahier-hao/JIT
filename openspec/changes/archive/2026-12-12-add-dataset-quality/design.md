## Context

数据集清单已有 `quality` 汇总（原始/纳入行数、正例、空标签、字段缺失、排除原因），标签成熟度写入 `labeling` 与 `labelStatusFile`，完整 SZZ 写入 `labelEvidenceFile`、`collection.szz`、`collection.fixSignals` 与缺陷类型摘要，文本构建写入 `text` 旁车元信息。清洗页已有可排序规则、预览与不可变派生版本。当前缺少的是把这些逐提交事实按统一口径汇总成可核对的质量报告，也缺少从报告问题直接进入清洗预览的路径。

`parse_source` 是登记与训练的严格入口：重复提交、负数、缺失入模字段等会让整份 CSV 失败或被排除。质量报告如果复用该入口，就无法审计已登记文件被替换或未来外部来源中的同类问题。因此报告需要独立的容错读取器，但不能改变登记、训练和标签口径。

## Goals / Non-Goals

**Goals:**

- 为每个已登记数据版本按需生成只读报告 `dataset-quality-v1`，按描述文件 SHA-256 缓存。
- 三个维度使用稳定检查 id、可解释阈值、最多 10 个示例提交和参考来源。
- 报告事实只来自清单、CSV、受哈希保护的旁车与已保存的采集元数据，不重新运行 SZZ、不重新训练、不推断真实错标率。
- 能对应清洗规则的问题提供可执行的配方预填；派生版本可逐项对比来源版本。
- 用户端与管理端使用同一服务端实现和同一权限边界。

**Non-Goals:**

- 不修改 CSV、描述文件、旁车、目录库或派生版本；不写缓存文件到数据目录。
- 不把风险信号解释为真实错标率、缺陷率或模型质量结论。
- 不自动清洗、不自动生成派生版本、不自动改标签。
- 不为旧数据补造首提交时间、缺陷类型、文本旁车或标签成熟状态。
- 不新增数据库迁移，不改变现有 API 响应中的质量摘要。

## Decisions

### 1. 报告身份、状态与缓存

报告固定 `reportId = dataset-quality-v1`。顶层包含 `datasetVersion`、`manifestSha256`、`generatedAt`、`schemaName`、`source`（来源类型、原始/纳入/评估行数、证据来源）、`dimensions`、`checks`、`limitations` 与可选 `comparison`。

检查状态固定为 `pass`、`attention`、`problem`、`not_recorded`。前三者按阈值判断；输入事实缺失时使用 `not_recorded` 并在 `note` 说明缺口，不把缺失当成通过。维度状态取该维度最严重状态；全部 `not_recorded` 时维度为 `not_recorded`。

缓存键是「当前描述文件 SHA-256 + 对比描述文件 SHA-256」。服务进程内使用有界 LRU（16 项），不落盘。描述文件内容不变时报告字节一致；描述文件变化或 CSV/旁车被替换时，读取入口会按清单校验和重新计算或报告缺口。

### 2. 容错读取与数据口径

新增 `ml/dataset_quality.py` 中的容错 CSV 读取器：按清单字段定义映射来源列，逐行读取提交标识、作者时间、标签与入模字段，不因重复、负数、缺失或非法数值中止整份报告。读取器不写文件、不登记版本。

- 完整性、一致性、数值违规按原始 CSV 行统计，并在 `source.rawRows` 中给出总体；缺失字段比例使用原始行作分母，避免严格登记已把缺失行排除后看不到问题。
- 标签成熟、文本旁车与准确性检查使用纳入记录：优先 `labelStatusFile` 的 id 集合；发布者数据没有逐提交状态文件时按清单 cohort 规则判断纳入。
- 文本覆盖率读取文本旁车的 id 与 `truncated` 字段，并与纳入 id 求交；旁车不可读或校验不符时检查为 `not_recorded`。
- 派生版本清单没有 `collection` 时，报告读取 `curation.sourceVersion` 的来源清单与旁车，并在 `source.evidenceSource` 标明；来源被删除时准确性检查为 `not_recorded`。

### 3. 检查项与阈值

检查 id 与阈值集中定义在 `ml/dataset_quality.py`，文档 `docs/数据质量评价.md` 同步记录。阈值方向均为「越高越差」，`ratio` 为 `hits / total`。

| 维度 | 检查 id | 含义 | 注意 | 问题 |
| --- | --- | --- | --- | --- |
| 完整性 | `completeness.field_missing.<field>` | 入模字段在原始行中的缺失比例 | > 0 且 ≤ 5% | > 5% |
| 完整性 | `completeness.timestamp_missing` | 作者时间缺失或不可解析比例 | ≤ 1% | > 1% |
| 完整性 | `completeness.label_immature` | 未成熟标签占逐提交状态记录比例 | ≤ 10% | > 30% |
| 完整性 | `completeness.label_observation_unknown` | 观察状态未记录比例 | ≤ 5% | > 5% |
| 完整性 | `completeness.label_evidence_truncated` | 证据覆盖截断或未解析区间比例 | ≤ 1% | > 1% |
| 完整性 | `completeness.text_missing` | 文本旁车缺少纳入提交的比例 | ≤ 5% | > 20% |
| 完整性 | `completeness.text_truncated` | 文本记录截断比例 | ≤ 10% | > 10% |
| 一致性 | `consistency.duplicate_commit` | 重复提交标识行比例 | ≤ 0.1% | > 0.1% |
| 一致性 | `consistency.label_conflict` | 特征完全相同但标签冲突的行比例 | — | > 0 |
| 一致性 | `consistency.timestamp_after_cutoff` | 作者时间不早于采集截止的比例 | ≤ 1% | > 1% |
| 一致性 | `consistency.timestamp_before_first_commit` | 作者时间早于仓库首提交的比例 | ≤ 1% | > 1% |
| 一致性 | `consistency.value_negative` | 任入模数值为负的行比例 | — | > 0 |
| 一致性 | `consistency.nf_zero_la` | `nf=0` 但 `la>0` 的行比例 | — | > 0 |
| 一致性 | `consistency.entropy_bounds` | 熵不在 `[0, log2(nf)]` 的行比例 | ≤ 1% | > 1% |
| 一致性 | `consistency.ratio_bounds` | 二值/比例字段越界的行比例 | — | > 0 |
| 一致性 | `consistency.fix_field_mismatch` | `fix` 字段与 SZZ 修复集合不一致的行比例 | ≤ 15% | > 35% |
| 准确性 | `accuracy.fix_source_keyword` | 仅关键词识别的修复信号比例 | ≤ 30% | > 60% |
| 准确性 | `accuracy.entangled_fix` | 引入提交中 `la+ld` 超过 P99 或 500 的比例 | ≤ 5% | > 15% |
| 准确性 | `accuracy.fix_many_introductions` | 回溯出超过 10 个引入提交的修复比例 | ≤ 5% | > 5% |
| 准确性 | `accuracy.unclassified_defect` | 缺陷类型记录中未分类比例 | ≤ 20% | > 40% |

固定常量：`MAX_EXAMPLES = 10`、`MANY_INTRODUCTIONS = 10`、`ENTANGLED_MIN_CHURN = 500`、`P99_MIN_RECORDS = 100`。少于 100 条纳入记录时不用 P99，只按固定阈值。

### 4. 准确性只报风险

- 修复来源取 `collection.szz.fixSignals` 的 `issue`、`issueRef`、`keyword` 计数；缺失时从证据行的 `fixSource` 按唯一修复提交归并。`issue` 与 `issueRef` 合计为「issue 关联」。
- 超大提交按纳入记录的 `la+ld` 计算 P99；阈值取 `max(P99, 500)`。只对 SZZ 证据中的引入提交计数。
- 单个修复的引入提交数按唯一 `introducedCommit` 统计。
- 缺陷类型取 `collection.defectTypes` 或清单 `defectTypes` 摘要；没有类型旁车的旧数据显示 `not_recorded`。
- 报告不计算或展示「真实错标率」，不把风险比例与模型指标混在一起。

### 5. 清洗规则映射

只有语义等价时才提供 `cleaningRules`：

- 字段缺失 → `drop-missing`（该字段）。
- 重复提交 → `drop-duplicates`。
- 作者时间晚于采集截止 → `keep-date`，结束日为截止前一日。
- 作者时间早于首提交 → `keep-date`，开始日为首提交日。
- 负值 → 每个越界字段一条 `min-value: 0`。
- 二值/比例越界 → 对应字段的 `keep-range`。

标签冲突、`nf=0` 但有新增行、熵越界、`fix` 与 SZZ 差异、准确性风险不提供规则，因为现有规则不能精确表达其条件。报告只给 `version: 2` 的规则数组；前端预填后仍必须预览，生成按钮在预览前保持禁用。

### 6. 对比来源版本

`GET .../quality-report?compareTo=<sourceVersion>` 在返回当前报告的同时返回 `comparison`：来源版本、来源描述文件 SHA-256、逐检查的 `sourceHits`、`sourceRatio`、`sourceStatus`、`deltaHits`、`deltaRatio` 与维度汇总。两个版本 schema 不同时不逐项比较，返回 `available: false` 与原因。对比只读取两份报告，不重新执行清洗。

### 7. 界面

用户端数据版本详情在来源与元数据之后增加「质量评价」区：三个维度卡片，默认先列问题与注意项，通过项折叠；未记录项显示原因。每项可展开查看阈值、最多 10 个示例提交和参考来源。存在清洗规则时显示「用此规则预览清洗」，跳转 `#/my-data/clean?version=...&recipe=...`。

清洗页解码 `recipe` 参数，按当前数据 schema 校验后预填步骤；非法或不属于当前 schema 的规则被丢弃，没有有效规则时使用默认步骤。生成按钮只有在重新预览后才可用。派生版本存在 `curation.sourceVersion` 时显示「对比来源版本」，按检查展示命中数与比例变化。

管理端数据集详情嵌入同一报告组件；「用此规则预览清洗」打开已有的管理端清洗对话框并预填 JSON 配方。管理端路由要求管理员会话，用户端路由要求数据可见性，两者不共享前端权限判断。

### 8. 首提交时间事实

仓库采集在 `collection.repository` 增加可选 `firstCommitSha`、`firstCommitEpoch`、`firstCommitTime`，由 `git rev-list --max-parents=0 --timestamp <pinned>` 取最早根提交。旧清单没有该字段时检查为 `not_recorded`。该字段只用于质量检查，不改版本命名、标签或模型输入。

### 9. 不新增目录库迁移

报告完全从文件事实计算，没有需要持久化的新表或列。缓存只在服务进程内，重启后按需重算。缺陷类型、标签状态与文本旁车继续通过现有清单和旁车读取。

## Risks / Trade-offs

- [P99 在小样本上不稳定] → 少于 100 条纳入记录时只使用固定阈值 500，并在检查说明中写明。
- [`fix` 字段与 SZZ 的语义本来就不同] → 同时报告两个方向的差异，阈值放宽，并在文档中说明关键词字段不等于 SZZ 修复集合。
- [派生版本可能失去来源证据] → 通过 `curation.sourceVersion` 回退读取来源清单；来源删除后显示 `not_recorded`，不猜测。
- [容错读取可能掩盖真正的格式错误] → 只用于质量报告；登记、训练和标签入口继续使用严格解析器。报告对无法解析的行显式计数。
- [报告计算会读大文件] → 只在请求时计算，按清单 SHA 缓存；示例最多 10 条，文本旁车流式读取，不把整表返回浏览器。
- [缓存与清单更新] → 缓存键包含清单内容哈希；清单变化必然重新计算。进程内缓存有界，不淘汰磁盘数据。
- [旧数据缺少事实] → 首提交、缺陷类型、文本旁车、标签成熟状态缺失时统一显示「未记录」和具体原因，不补造。

## Migration Plan

1. 无数据库迁移；目录库版本保持不变。
2. 新采集清单增加可选 `collection.repository.firstCommit*` 字段，旧清单校验保持兼容，不回填。
3. 新路由只读；回滚旧代码时无需清理数据，报告缓存随进程退出消失。
4. 测试使用一次性数据库、临时数据集目录与独立端口，不停止其他会话的服务。
