## Why

`defect-type-rules-v1` 在 Apache Commons CLI 的 90 个修复提交中留下 78 个未分类（86.7%），且没有可复跑的准确率评估与独立留出对照。当前环境没有 `JIT_GITHUB_TOKEN`，无法按 Q1 第 1 项重新采集 issue 元数据；人工标注 CSV 也尚未填写。需要先固定一份不参与规则调整的留出集，再基于开发集做有依据的 v2 扩充，并交付标注完成后可直接计算准确率的脚本。

## What Changes

- 新增规则版本机制：`defect-type-rules-v1` 冻结保留，`defect-type-rules-v2` 只追加经开发集核对的关键词，且只对 v1 未分类文本生效；新采集默认 v2，旧类型旁车按记录自身版本只读展示，不重算。
- 新增 `defect-type-evaluate`：读取人工标注 CSV，只统计已标注行，输出准确率、每类 precision/recall、混淆矩阵与未分类占比；人工列为空时明确不计算准确率。
- 新增 `defect-type-split` 与 `defect-type-compare`：按固定种子分层冻结留出集，并在留出提交上重放 v1/v2，报告覆盖率、类型分布与规则一致性；可选接入人工标注。
- 记录 token 阻塞、开发集分析、v2 依据与留出对照结果，更新缺陷类型文档和公开文档。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `defect-type-classification`：规则版本 v2 与 v1 冻结、评估脚本、留出集对比。
- `product-documentation`：参考论文与来源文章说明 v2 规则版本和 v1 历史保留。

## Impact

涉及后端规则模块、采集旁车版本记录、数据集流程展示的规则版本、CLI 与测试、缺陷类型文档与公开文档。不新增数据库迁移；不修改正式库、已登记数据集、模型或人工标注 CSV；不写入任何 GitHub 凭据。
