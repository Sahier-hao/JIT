# 单 PR 重试保留模型身份

本目录对应 OpenSpec 变更 `preserve-model-identity-on-retry`。

## 修改

`ProjectPullRequests.analyzeOne` 在失败重试时优先使用 `pr.modelId`，不再使用当前项目模型的 `modelId`。如果原模型已不在可用模型列表，前端阻止提交并提示使用“重新分析”显式选择模型；不会自动回退到默认模型。

批量重试路径保持不变：`retry_batch` 已经固定原批次 `modelId`。

## 验证

- `ProjectPullRequests.test.tsx` 17 passed，包含：
  - 失败 PR 记录 `model-original`、当前项目模型 `model-new` 时，重试请求体为 `{modelId: "model-original", retry: true}`。
  - 原模型 `model-disabled` 不可用时，显示“原模型已不可用”提示，分析请求数为 0。
- `tsc -b` 通过，exit 0。

## 文件

- `verification/tests.log`、`tests.exit`
- `verification/typecheck.log`、`typecheck.exit`
