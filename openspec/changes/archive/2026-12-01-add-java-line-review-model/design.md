# Design

## Context

PR 文件视图已有固定快照、`pr_file_content` 缓存、按路径读取的 `line-evidence` 接口和行级面板。当前 `line-model-v1` 是只支持 JavaScript/TypeScript 的可移植系数模型，使用固定 patch 新侧行文本打分；接口不读完整源码，不写草稿，不改提交分。

Java 试点需要同一条链路，但可用的作者方法产物都不满足请求内按行打分：

- JITLine 的完整运行使用 JIT-Defect4J 作者表，行输出通过 LIME 词元权重聚合到作者表内的 `file/idx`，`gitLine=null`；其 `model.joblib` 是 pickle，且需要作者特征表与提交历史。
- JIT-Smart/JIT-Fine 有真实 CPU 小跑权重和 CodeBERT 依赖，行输出是 HAN 逐行分或注意力，训练样本只有 1 epoch 小跑；没有真实 Git 行身份。
- 作者表行号与 `commons-lang` 固定候选不是同一总体，不能直接合并排名。

因此本变更新增一个 Java 行级系数模型，使用与 JS/TS 模型相同的特征实现和请求内打分路径，并把方法能力差异作为证据字段展示。

## Goals / Non-Goals

### Goals

- 在固定 Java PR 快照上对真实新增/修改行给出排序、Git 行号、覆盖状态和行内特征贡献。
- 响应绑定模型标识、方法、产物哈希、训练摘要和语言覆盖，刷新后仍可核对同一身份。
- 行级证据与提交分、静态规则、个人草稿、默认模型完全分离。
- 明确记录 JITLine/JIT-Smart/JIT-Fine 的行级能力、候选身份和当前不可产品化原因。

### Non-Goals

- 不通过 LLP-07 定位收益门槛；不宣称审查节省、缺陷概率或自动决策。
- 不把行级模型登记到模型目录、不设为默认、不进入分支分析或 PR 自动分析。
- 不修改提交级模型、解释方法目录、历史分数或发布资格。
- 不在请求时读取完整源码、不使用作者表索引冒充 Git 行号、不跨语言回退模型。

## Decisions

### 1. 新模型采用与 `line-model-v1` 相同的可移植系数格式

训练输入为 `kamei14-git-v2-commons-lang` 固定 revision 的行样本：成熟 SZZ 正例 792 行，按同文件负例 1:1 抽样 792 行，共 336 个提交。特征只使用行内文本形态（行长、缩进、注释标记、控制流/赋值/比较/调用/成员/索引/标识符/数字字符）和语言项，不使用文件位置或提交级特征，因此请求只需固定 patch 新侧行文本。

`line-train` 以提交分组随机 20% 留出导出 `line-preview-model-v1` 系数 JSON；`positionFeatures=false`，`artifactSha256` 覆盖全部字段。产物提交到 `backend/research/line-model-java-v1.json`，与 `line-model-v1.json` 并列，不进入模型目录。

留出指标（同一仓库，提交分组）：ROC-AUC 0.7601、PR-AUC 0.7454、Brier 0.1974；测试正例 92、负例 111。该指标只说明链路可运行，不是跨仓库泛化证据。

### 2. 按语言选择冻结模型，而不是按请求参数任意选模型

后端维护语言到模型文件的固定映射：`java -> line-model-java-v1.json`，`javascript/typescript -> line-model-v1.json`。文件语言由固定 patch 的路径后缀解析；模型覆盖列表由产物自身声明。未覆盖语言返回 `unsupported-language`，不读取模型、不回退默认模型。

`line-evidence` 响应新增 `model` 对象（`id`、`name`、`method`、`version`、`artifactSha256`、`languages`、`training`、`metrics`、`limitations`）和 `attribution` 对象（`kind`、`label`、`unit`、`available`）。旧字段保持兼容，前端在缺少新字段时回退原展示。

### 3. 依据类型是契约，不是装饰

`attribution.kind` 取值：

- `log-odds`：逐行线性分解，贡献合计加截距等于原始 logit；当前 Java/JS/TS 模型使用。
- `token`：方法只提供词元级贡献；页面显示词元及其贡献，不把词元贡献加总成概率。
- `attention`：模型注意力权重；页面标为注意力，不称因果归因。
- `line-score`：方法只提供逐行分；页面显示排序分，解释明确不可用。
- `none`：没有方法输出，只有排序或不可用。

响应必须给出实际来源；某个方法只支持排序时，页面显示“解释不可用”，不渲染空贡献表，也不借用另一模型贡献。

### 4. 固定 patch 继续是唯一候选来源

候选来自固定 PR 快照的文件 patch 新侧；删除侧、二进制、不完整 patch、生成/测试路径和超限候选继续返回具体状态。重复文本保留独立 Git 行号；重命名沿用快照中的 `previousPath` 规则；混合语言逐文件判断，不使用仓库主语言。

### 5. 发布与验收边界

Java 模型只按研究预览交付。完整候选影子评估在 `commons-lang` 上进行，仓库与模型训练仓库相同，关系为 `training`，不计入未见仓库；当前可用 Java 仓库为 1 个，LLP-07 要求至少两个未见且样本充足的仓库，因此不宣称定位收益。JITLine/JIT-Smart/JIT-Fine 的既有真实运行保留原口径，不因本变更获得发布资格。

### 6. 同批比较只并列，不合成排名

提交级比较读取 `multilang-compare` 的真实运行，要求 `split.memberSha256`、测试记录数和测试正例数一致；本次证据覆盖 C、JavaScript、Python、TypeScript 的 Kamei 本地基线、DeepJIT 本地迁移和 JITLine 本地迁移，报告 AP、ROC-AUC、阈值 P/R/F1、Recall@20%LOC、Popt、IFA、混淆矩阵与运行标识，不计算综合分。

行级比较先由 `author-line-identity` 在固定 revision 上对每个提交执行 `git show --unified=0`，按同一文件和归一化文本匹配新侧新增行；唯一匹配写真实 `gitLine`，重复文本记 `ambiguous`，缺失记 `unmatched`，不做相似度猜测。`author-line-score` 只保留映射成功的行，按 `(commit, path, line)` 去重；`author-line-compare` 只在完全相同的键交集上并列，并给出共同提交、共同行键、标签不一致数和完整覆盖。`apache/ant-ivy` 的 10 个作者测试提交得到：三方法共同 2 个提交、304 条行键、30 条正例；JITLine 与 JIT-Smart 共同 10 个提交、536 条行键、82 条正例。JIT-Smart 在这些小样本上排序指标较高，但来自 1 epoch CPU 小跑，不构成作者协议或首发依据。

## Risks / Trade-offs

- 行内形态特征容量有限，可能偏向长行和特定语法；影子评估的 `Recall@1` 未稳定优于全部随机基线，页面必须继续标注研究排序。
- 同仓库留出会高估泛化；报告必须把 `relationshipToModel=training` 和“单一仓库”放在显著位置。
- 新模型增加一个产物和语言分支；若产物缺失或哈希不符，接口必须返回 `model-unavailable`，不能用 JS/TS 模型或提交分替代。
- 响应新增字段但不改提交分析路径；旧客户端忽略新字段仍能读取原有行排序。

## Migration Plan

- 新产物与代码同版本发布；已有 PR 快照、分析、解释和个人草稿不变。
- 回退时删除或停用新模型映射即可恢复“Java 未覆盖”，不删除历史结果；不修改数据库结构。
- 模型文件不写入目录库，不需要数据库迁移。
