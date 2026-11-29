# Proposal

## Why

方法矩阵已经能说明每个方法在哪些语言上真实运行，但还没有回答同一批测试提交上的直接比较问题。Kamei 本地基线、DeepJIT 迁移版和 JITLine 迁移版现在都能在同一数据版本、同一时间切分和同一标签上运行；若继续只并列不同成员的结果，就无法区分方法差异与成员差异。

## What Changes

- 新增同批提交比较：按语言读取 Kamei、DeepJIT 迁移版和 JITLine 迁移版的真实运行，要求 `memberSha256` 与测试分区规模一致，并列 AP、ROC-AUC、阈值精确率/召回率/F1、Recall@20%LOC、Popt 和首个正例成本。
- 比较报告只并列，不排序、不宣布最佳方法；成员或标签不一致时明确拒绝直接比较。
- 作者权重推理、作者表行级结果和不同候选总体继续单独报告，不混入同批比较。
- 新增行级同批比较的契约：作者表索引必须通过 Java 行身份 adapter 映射到固定 revision 的真实 Git 行号后，才可与本项目候选比较；映射失败计入 `ambiguous/unmatched`，不按文本相似度猜行号。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `multilanguage-jit-validation`: 新增同批提交比较与行级同批比较的成员、候选和身份要求。

## Impact

- 后端新增多语言同批比较模块与 CLI/证据导出。
- 证据目录新增 `commit-comparison.json`；不改变产品默认模型、发布资格或用户模型选择。
- 行级 Java 行身份 adapter 需要作者测试提交所在的固定项目仓库；仓库缺失时报告具体阻塞，不生成伪映射。
