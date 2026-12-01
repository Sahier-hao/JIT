# Proposal

## Why

PR 文件阅读区的行级排序当前只覆盖 JavaScript/TypeScript，Java 试点 PR 打开后只能看到“语言未覆盖”，无法验证改动行排序、Git 行定位和依据展示。现有 JITLine/JIT-Smart/JIT-Fine 是方法复现产物：JITLine 的行输出来自作者表索引的 LIME 归因，没有真实 Git 行号；JIT-Smart/JIT-Fine 只有 CPU 小跑，且依赖 CodeBERT 权重。它们都不能直接作为按固定 PR patch 请求内打分的产品行级模型。

本变更交付一个可移植、可按请求打分的 Java 行级排序模型，并把它接入真实 PR 文件视图。模型来自 `commons-lang` 固定 revision 的成熟 SZZ 行标签，导出为无 pickle 的系数 JSON；排序分固定标注为研究排序，不是缺陷概率。提交级评分、解释、默认模型和模型目录不因本变更改变。

## What Changes

- 新增 `line-model-java-v1` 研究行级模型：输入为固定 patch 新侧新增/修改行文本，输出 0–1 研究排序分和行内特征 `log-odds` 贡献；产物带 `artifactSha256`，不写目录库、不登记为可选模型。
- 行级证据按文件语言选择冻结模型：Java 使用新模型，JavaScript/TypeScript 继续使用 `line-model-v1`；响应绑定 `modelId`、方法、产物哈希、训练/留出摘要和覆盖状态。未声明语言不匹配任何模型，不静默换用其他模型。
- PR 文件视图的「行级排序」展示模型名称、方法、版本/哈希、语言覆盖、候选来源（固定 patch 新侧）和 Git 行号；点行定位到目标侧真实行号，展开查看该模型实际提供的依据。
- 证据契约区分 `log-odds`、`token`、`attention`、`line-score` 和 `none`。当前 Java/JS/TS 模型是 `log-odds`；只输出排序、没有可核对依据的方法显示“解释不可用”，不把排序分说成缺陷概率或解释。
- 同条件记录 JITLine、JIT-Smart、JIT-Fine 的材料、运行身份和行级能力；它们的行输出仍按作者表索引/注意力/逐行分单独报告，不与真实 Git 行候选合并排名。
- 新增同批比较证据：提交级按相同 `memberSha256` 并列 Kamei、DeepJIT 迁移版和 JITLine 迁移版；行级先通过固定 revision diff 把作者表索引映射到真实 Git 新侧行号，只在完全相同的 `(commit, path, line)` 上并列，不补齐、不排名。
- LLP-07 门槛不因本变更通过：当前 Java 只有一个已观察仓库，完整候选影子评估只作研究预览证据，不宣称定位收益。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `line-level-prediction`: 行级研究模型按语言覆盖 Java；证据绑定模型身份、Git 行号、覆盖状态和方法特定依据；影子门槛结论保持未通过。
- `public-pull-request-review`: PR 文件视图提供与提交分、静态规则分离的行级研究排序入口，展示模型版本与依据，不改变提交风险。
- `multilanguage-jit-validation`: 同批提交比较要求相同成员指纹；行级同批比较要求作者表索引映射到真实 Git 行号并只在共同键上并列。

## Impact

- 后端：行级模型产物、语言选择、证据响应字段和接口测试；不改变提交级模型、目录库或默认模型。
- 前端：PR 阅读区行级面板展示模型身份、覆盖、Git 行号和依据；更新契约解析与组件测试。
- 文档与证据：新增 Java 行级模型训练、完整候选影子评估和候选方法能力盘点报告；不修改历史模型与既有分析。
