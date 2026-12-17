## Context

v1 规则把分类限制在 issue labels、issue 标题和修复提交说明三个信号层，新采集在无 token 时只有提交说明可用。Commons CLI 固定 revision `620582c3` 的 90 个修复提交中，v1 只分类 12 个；开发集 54 个里有 47 个未分类。未分类样本大部分是 Javadoc、拼写、Checkstyle、PMD、编译警告和构建徽章等维护性改动，不属于 Catolino 的 9 类体系；少量是 `doesn't display`、字段初值一致性、`pom.xml` 版本等可核对的功能或配置缺陷。人工标注列仍为空，因此本变更不声称准确率。

## Goals / Non-Goals

**Goals**

- 保留 v1 结果，提供可并存的 v2 规则版本，新采集使用 v2。
- 提供只统计已标注行的评估脚本，输出准确率、每类指标、混淆矩阵和未分类占比。
- 在任何 v2 调整之前冻结独立留出集，并在留出集上对比 v1/v2。
- 记录 token 缺失的阻塞，给出可复跑的采集、划分、评估与对比命令。

**Non-Goals**

- 不计算或声称准确率；人工标注未完成。
- 不重新采集带 token 的 issue 元数据。
- 不修改正式目录库、已登记数据集、模型或人工标注 CSV。
- 不把 Javadoc、构建、代码风格等维护性改动强行归入 9 类体系。

## Decisions

1. **规则注册表与版本冻结。** `KEYWORDS_V1` 保持原表；`KEYWORDS_V2` 只在其后追加。每条类型记录保存产生它的 `rule`，摘要与展示优先取记录自身版本；新采集与缺失记录回退到当前版本 `defect-type-rules-v2`。旧 v1 旁车不重算，清单校验接受两个已知版本。
2. **先冻结留出集。** `defect-type-split` 按 v1 主类型是否未分类分层，层内以 `sha256('<seed>:<sha>')` 排序抽取 40%。划分文件只含 SHA、v1 主类型、seed、比例和来源，先生成并提交（`a034ee17`），之后才分析开发集。调整规则期间不读取留出提交的说明文本。
3. **v2 只补 v1 未分类文本，且只追加开发集可核对的高精度词条。** 分类时先按 v1 判定；v1 已命中的文本保持原主类型、全部命中类型、信号与置信档，只有 v1 未分类时才使用追加词条。新增 `does not display`、`not displayed`、`consisten(cy|t)`（程序异常）与 `pom.xml`、`GitHub Actions`（配置）。每个词条在开发集有命中提交，且在开发集中未命中 v1 已分类提交。通用 `bug` 被拒绝：它会覆盖 issue 标题的具体类型，并在留出集命中 SpotBugs 工具输出与 `bug fix release` 发布准备；Javadoc、拼写、Checkstyle、PMD、raw types 等也不追加。证据见 `docs/evidence/improve-defect-type-coverage/`。
4. **评估口径。** `defect-type-evaluate` 从 `ruleResult` 或可选 `ruleType` 取规则主类型；`manualType` 为空的行不进入准确率、每类指标和混淆矩阵。未分类作为独立类别参与指标；未分类占比同时报告全部行和已标注行。没有已标注行时 `available=false`、`accuracy=null`，并写明样本数。
5. **留出对比口径。** `defect-type-compare` 从固定 revision 的本地仓库读取留出提交说明，用同一输入重放 v1/v2，先核对重放 v1 与冻结记录一致；不一致时拒绝对比，避免把 issue 信号缺失误归因为 v2。报告同时给出冻结 v1 分布、同输入 v1 重放分布和 v2 分布，迁移矩阵与新增命中词基于同输入重放。报告明确这是覆盖率与规则一致性，不是准确率；有标注时才附加已标注留出行的指标。留出提交必须位于固定 revision 历史内。

## Risks / Trade-offs

- **留出集没有新增覆盖。** 最终 v2 的 4 个词条在 36 条留出提交上没有命中，v2 与 v1 的留出分布相同。这说明开发集的 `doesn't display`、一致性、`pom.xml`、GitHub Actions 模式没有在该留出样本复现，不能据此宣称总体提升。
- **通用词被排除。** `bug` 能提高覆盖率但在留出集产生两条误报；排除后 v2 更保守，覆盖提升有限。
- **缺少 issue 元数据。** 无 token 时 `CommandLine` 行为类提交（如 `fix for CLI-325`）只有编号，无法从文本判断类型；带 token 重采是后续阻塞项。
- **人工标注缺失。** 无法评估 precision/recall 或验证新增词条是否正确；评估脚本已就绪，标注完成后只需运行命令。

## Migration Plan

无数据库迁移。已有 v1 旁车、清单和分数保持不变；读取时按记录 `rule` 展示 v1。新采集写 `defect-type-rules-v2` 旁车与清单声明。回滚只需停止使用 v2 命令；旧数据不受影响。
