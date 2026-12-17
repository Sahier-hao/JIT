# Tasks

## 1. 保存路径错误分类

- [x] 1.1 在 `UserPredictionService._save` 区分输入特征错误与服务错误：仅将 `FEATURES_INVALID`、`INPUT_INVALID`、`INPUT_SCHEMA_MISMATCH` 包装为 422 `INPUT_INVALID`。
- [x] 1.2 `INFERENCE_ERROR` 及其他非输入类 `BaselineError` 原样传播，保持错误码与异常身份不变，不保存批次或记录。
- [x] 1.3 保持合法输入保存批次与非法字段输入 422 的既有行为不变，不修改其他服务、全局错误映射或模型/数据产物。

## 2. 回归验证

- [x] 2.1 在独立临时目录库与模型副本上增加服务层测试，验证 `INFERENCE_ERROR` 原样传播且 `user_prediction_batch`、`user_prediction_record` 无新增行。
- [x] 2.2 增加服务层测试，验证模型层 `FEATURES_INVALID` 仍返回 `INPUT_INVALID` 且不保存批次。
- [x] 2.3 增加 HTTP 回归测试，验证合法手工输入 201 保存、缺失字段 422 不保存、批量与单条入口在推理失败时均返回 500 `INFERENCE_ERROR` 且批次与记录数不变、响应不泄露替身异常细节。
- [x] 2.4 运行 `tests/test_user_predictions.py` 与受影响预测接口测试（`tests/test_api.py`、`tests/test_json_prediction.py`），记录真实结果。
- [x] 2.5 将可见输出、验证命令与前后状态写入 `docs/evidence/fix-prediction-inference-error-contract/`。

## 3. 规格同步

- [x] 3.1 更新 `user-model-evaluation` 的 UME-07，明确单条与批量预测的推理失败 500 与输入错误 422 边界及不保存批次要求。
- [x] 3.2 归档本变更并把能力增量同步到 `openspec/specs/user-model-evaluation/spec.md`。
