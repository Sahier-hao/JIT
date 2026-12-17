# Proposal

## Why

用户预测保存在调用 `predict_risks` 时捕获了所有 `BaselineError` 并统一包装为 `INPUT_INVALID`，导致 `INFERENCE_ERROR` 等服务错误被改写成 422 输入错误，而不是按 FIP-03/UME-07 返回 500。模型推理失败被误报为客户端可修正的输入问题，也可能诱导客户端重试或错误提示。

## What Changes

- 用户预测保存路径只把模型层的输入特征错误（`FEATURES_INVALID`、`INPUT_INVALID`、`INPUT_SCHEMA_MISMATCH`）转换为 422 `INPUT_INVALID`，保留字段定位消息。
- `INFERENCE_ERROR` 及其他非输入类 `BaselineError` 原样传播，经 HTTP 中间件返回 500，且不保存批次或预测记录。
- 保留合法输入保存批次、非法输入返回 422 的既有行为。
- 增加独立临时数据上的服务层与 HTTP 回归测试，覆盖推理失败 500、未保存批次、合法输入与非法输入。
- 补充 `docs/evidence/fix-prediction-inference-error-contract/` 中文可见证据，并在 `user-model-evaluation` 主规格中明确单条与批量预测的推理失败和输入错误状态码边界。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `user-model-evaluation`: UME-07 明确单条与批量用户预测在模型推理失败时返回 500 `INFERENCE_ERROR` 且不保存批次或记录；输入字段校验失败仍返回 422 且不保存，服务错误不得改写成输入错误。

## Impact

- 后端：`backend/jit_baseline/services/user_predictions.py` 的 `_save` 错误分类；`backend/tests/test_user_predictions.py` 新增回归测试。
- HTTP 契约：不新增错误码；`INFERENCE_ERROR` 恢复为 500，`INPUT_INVALID`/`INPUT_SCHEMA_MISMATCH` 保持 422。
- 数据与模型：不修改数据库结构、模型产物、正式库或其他工作区；回归测试使用一次性临时目录与独立 SQLite 数据库。
