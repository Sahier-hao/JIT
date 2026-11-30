# 静态规则能力与文件覆盖提示

本目录对应 OpenSpec 变更 `label-static-rule-coverage`。

## 修改

- `usePRCandidateChecks.fileResult` 在文件不是 `.py` 且尚未检查时返回“仅支持 Python 文件”，不再显示空白。
- `prReviewClient` 保留后端 coverage 的 `selected` 和 `totalFiles`。
- `ReviewCode` 在规则命中页签顶部显示“静态规则只检查了 20/35 个文件；未覆盖文件不代表没有问题”。

## 验证

- `LineRiskPanel.test.tsx` 3 passed，包含 20/35 文件上限提示。
- `tsc -b` 通过，exit 0。

## 文件

- `verification/tests.log`、`tests.exit`
- `verification/typecheck.log`、`typecheck.exit`
