# Proposal

## Why

静态规则只支持 Python 文件，但审查侧栏在检查前对非 Python 文件显示空白，用户无法知道“不支持”而不是“没有命中”。后端每次最多选择 20 个文件分析，覆盖对象已经记录 `selected/totalFiles`，前端却丢弃这两个字段，超过 20 个文件时没有任何提示，容易把未覆盖读成无问题。

## What Changes

- 审查侧栏在检查前根据文件后缀显示“仅支持 Python 文件”，不再留空。
- 候选覆盖解析保留 `selected` 和 `totalFiles`；当 `selected < totalFiles` 时显示“静态规则只检查了 20/35 个文件；未覆盖文件不代表没有问题”。
- 增加前端测试覆盖文件上限提示。
- 不改变规则实现、20 文件上限或候选结果。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `public-pull-request-review`：静态规则必须预先说明语言能力，并标注未覆盖的文件范围。

## Impact

- 修改 `usePRCandidateChecks.ts`、`prReviewClient.ts`、`ReviewCode.tsx` 和测试。
- 不改变后端 API 字段；只读取已有 `selected/totalFiles`。
