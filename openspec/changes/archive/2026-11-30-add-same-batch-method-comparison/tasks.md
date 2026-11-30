# Tasks

## 1. 同批提交比较

- [x] 1.1 新增同批提交比较模块，按 `memberSha256` 检查 Kamei、DeepJIT 迁移版和 JITLine 迁移版是否使用同一测试成员
- [x] 1.2 输出逐方法 AP、ROC-AUC、阈值 P/R/F1、Recall@20%LOC、Popt、IFA 和混淆矩阵，不生成综合分或排名
- [x] 1.3 对 JS/TS/Python/C 生成 `commit-comparison.json` 证据，并在矩阵/文档中引用
- [x] 1.4 作者权重、作者表变体和 released 表继续单独报告，不进入同批比较

## 2. 同批行级比较

- [x] 2.1 实现 Java 行身份 adapter：固定 revision 的 `git show --unified=0`，按 file+idx+text 对齐作者行
- [x] 2.2 输出 `commit/path/gitLine/side/text/label/mappingStatus`，统计 ambiguous/unmatched 与覆盖率
- [x] 2.3 统一 JITLine/JIT-Fine/JIT-Smart 的 scorer 输出为 `commitId/path/line/score/label`
- [x] 2.4 在同一测试提交、同一候选、同一标签上比较 Recall@1/5/10、MRR、首个正例行数、固定行预算召回和正例覆盖；三方法完整候选总体不同，报告只使用共同键并给出完整覆盖
- [x] 2.5 写清 `hitAtK`（至少命中一条）与 `positiveRecallAtK`（找回正例数）、tieRule、budgetScope 和 rounding

## 3. 其他语言与证据

- [x] 3.2 重新冻结证据并更新 README，报告共同可评分范围与完整覆盖

## 后续变更

- JS/TS/Python/C 行级比较移到 `add-cross-language-line-comparison`；本变更只完成 Java 作者行身份与共同键比较。
- C++/Go 样本不足，后续只做 exploratory。

## Workflow follow-up

- 归档后同步 `multilanguage-jit-validation` 主规格。
- 创建或更新对应 GitHub PR，base=main。
