# Design

## Context

`multilang-evaluate` 已为 Kamei、DeepJIT 迁移版、JITLine 迁移版生成运行目录，并在 JS/TS/Python/C 上使用同一个 `temporal-70-15-15` 切分。三条运行的 `split.memberSha256` 相同，但现有 `comparison.json` 只声明不可排名，没有给出同批指标的并列表。行级作者结果仍是表内索引，不能与真实 Git 行号候选直接比较。

## Goals / Non-Goals

**Goals:**

- 在同一数据版本、同一测试成员、同一标签上并列三个提交级方法的指标。
- 把成员一致性变成可执行检查，而不是文字声明。
- 为行级同批比较定义身份映射和失败统计。

**Non-Goals:**

- 不把作者 OpenStack/作者表结果混入同批比较。
- 不在缺少 Java 项目仓库时伪造行号映射。
- 不生成跨语言宏平均或统一排行榜。

## Decisions

1. **同批身份以 `split.memberSha256` 为准。** 只有成员指纹、测试记录数和测试正例数完全一致时才输出 `sameMembers=true`；否则输出差异字段并拒绝比较。
2. **指标并列不排序。** 报告逐方法列出 AP、ROC-AUC、阈值 0.5 的 P/R/F1、Recall@20%LOC、Popt、IFA 和混淆矩阵；不计算综合分，不标“最佳”。
3. **迁移身份显式。** 每个方法记录 `datasetVariant`、`runId`、`migration`、`authorProtocol` 和 `methodVersion`；DeepJIT 本地迁移和 JITLine 本地迁移不能写成作者协议。
4. **作者结果单独报告。** DeepJIT 作者消息推理、JITLine 作者表变体和 released 表不在同批比较中；它们的成员不同，保留在 `comparison.json` 的差异说明里。
5. **行级身份 adapter。** 对作者测试提交在固定 revision 执行 `git show --unified=0`，按路径收集新侧行号与文本，与作者 `file+idx+text` 对齐；输出 `commit/path/gitLine/side/text/label/mappingStatus`。失配标 `ambiguous` 或 `unmatched`，并统计覆盖率。没有固定仓库时不产生映射。
6. **行级比较只在完全相同的键上并列。** 三个方法的作者输出先统一为 `commitId/path/line/score/label`，再取 `(commit, path, line)` 交集；补不齐的行不进入共同指标。JIT-Fine 行表没有文件列，不能借用 JIT-Smart 的 `idx` 推断路径，必须在提交全部文件中按文本唯一匹配。

## Risks / Trade-offs

- **本地迁移不是作者协议** → 报告明确 `migration=true`，不能据此宣称原作者方法性能。
- **单仓库** → 同批比较只说明该仓库该 revision，不声明跨项目泛化。
- **行级映射依赖外部仓库** → 仓库缺失时保留阻塞；不把表索引改名为 Git 行号。

## Migration Plan

新增比较报告是只读派生，不修改运行目录、数据集或模型。行级 adapter 作为独立模块接入，失败运行落盘。

## Open Questions

Java 行身份 adapter 已获取 `ant-ivy`、`commons-io`、`commons-compress`、`commons-math` 的固定仓库，`commons-lang` 使用本地缓存裸克隆。当前同批比较只使用 `ant-ivy` 的 10 个作者测试提交；三方法完整候选总体仍不同，共同范围只有 2 个提交（三方法）或 10 个提交（JITLine/JIT-Smart），因此报告只使用共同键并给出完整覆盖。JS/TS/Python/C 的行级比较移到后续 `add-cross-language-line-comparison`；当前只有 Java 作者行输出。
