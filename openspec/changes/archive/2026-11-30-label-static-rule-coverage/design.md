# Design

## Context

`candidate.SUPPORTED_SUFFIXES` 只有 `.py`。`usePRCandidateChecks.fileResult` 在没有 coverage 时返回空 label，所以非 Python 文件在检查前不显示任何能力说明。后端 `PRReview.candidates` 把 `selected=min(20, 文件数)` 和 `totalFiles` 放进 coverage；前端 `parseCandidates` 只保留 `files` 和 `analyzerVersion`，把这两个字段丢掉。

## Goals / Non-Goals

**Goals:**

- 检查前说明静态规则的语言范围。
- 文件数超过 20 时明确标注未覆盖范围。
- 不把未覆盖文件读成无问题。

**Non-Goals:**

- 不扩大 20 文件上限。
- 不增加新的静态规则语言。
- 不改变候选去重、规则版本或保存逻辑。

## Decisions

1. **能力提示由文件后缀决定。** `fileResult` 返回 `supported`，非 `.py` 且无 coverage 时 label 为“仅支持 Python 文件”。
2. **覆盖字段透传。** `PRCandidates.coverage` 增加可选 `selected` 和 `totalFiles`，解析时保留。
3. **上限提示放在规则命中页签顶部。** 只有 `selected < totalFiles` 时显示，避免对正常单文件检查重复提示。
4. **提示文案明确“未覆盖文件不代表没有问题”。** 与现有的不完整范围提示保持一致。

## Risks / Trade-offs

- 单文件按需检查时 coverage 的 `selected=1`，但全局 `totalFiles` 可能很大；提示只在保存的全局 coverage 上显示，避免误导。
- 后缀判断与后端 `SUPPORTED_SUFFIXES` 需要同步；当前只有 `.py`。

## Migration Plan

纯前端展示修正，无数据迁移。

## Open Questions

未来增加静态规则语言时，需要把后缀列表提取为共享契约。
