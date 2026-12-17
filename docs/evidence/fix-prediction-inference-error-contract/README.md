# 证据：修复用户预测保存路径把推理失败包装成 422 输入错误

日期：2026-12-17｜代码基线：`origin/main 29c1df35`（含 #161 / `c8d57841`）｜修复分支：`fix-predict-risks-baseline-error`

## 改动范围

- `backend/jit_baseline/services/user_predictions.py`：`_save` 调用 `predict_risks` 时仅将模型层的输入特征错误（`FEATURES_INVALID`、`INPUT_INVALID`、`INPUT_SCHEMA_MISMATCH`）包装为 422 `INPUT_INVALID`；`INFERENCE_ERROR` 及其他非输入类 `BaselineError` 原样传播，经 HTTP 中间件返回 500，不保存批次或记录。
- `backend/tests/test_user_predictions.py`：新增 3 个回归测试，使用独立临时目录库、复制到临时目录的模型产物与数据集，验证：
  - 服务层 `INFERENCE_ERROR` 原样传播且 `user_prediction_batch`、`user_prediction_record` 无新增行；
  - 模型层 `FEATURES_INVALID` 仍返回 `INPUT_INVALID` 且不保存批次；
  - HTTP 层合法手工输入 201 保存、缺失字段 422 不保存、批量与单条入口在推理失败时均返回 500 `INFERENCE_ERROR`，响应不包含替身异常文本，批次与记录数不变。
- `openspec/changes/fix-prediction-inference-error-contract/` 与 `openspec/specs/user-model-evaluation/spec.md`：在 UME-07 明确单条与批量预测的推理失败 500、输入错误 422 及不保存批次边界，并按 OpenSpec 归档同步。

## 根因与处理

修复前 `_save` 的 `except BaselineError` 把 `predict_risks` 抛出的任何领域错误都改写为 `BaselineError("INPUT_INVALID", f"模型无法使用整批特征：{exc}")`，导致 `INFERENCE_ERROR` 被 HTTP 层映射为 422，违反 FIP-03/UME-07。

修复后使用白名单 `INPUT_FEATURE_ERRORS = frozenset(("FEATURES_INVALID", "INPUT_INVALID", "INPUT_SCHEMA_MISMATCH"))`：只有输入特征错误保留 422 输入错误语义与字段上下文；其余错误直接重新抛出，原异常对象、错误码和消息不变。推理发生在任何数据库写入之前，因此不会留下部分批次。

## API 可见输出（修复后）

由 [verify_api_output.py](verify_api_output.py) 在一次性临时目录、独立 SQLite 数据库与复制的冻结模型/数据副本上运行，完整输出见 [api-output.txt](api-output.txt)：

```text
[非法输入] POST /api/v1/user/prediction-batches/single
  HTTP 422
  error={"code": "INPUT_SCHEMA_MISMATCH", "message": "第 1 条记录 缺少入模字段：nd, nf, ent, la, ld", "requestId": "…"}
  批次总数 before=0 after=0
[合法输入] POST /api/v1/user/prediction-batches/single
  HTTP 201
  format=user-prediction-batch-v1 mode=single sourceKind=single-manual records=1 featureSchemaVersion=openstack-six-v1
  批次总数 before=0 after=1
[推理失败·批量] POST /api/v1/user/prediction-batches
  HTTP 500
  error={"code": "INFERENCE_ERROR", "message": "所选模型推理失败，未保存预测", "requestId": "…"}
  响应含内部异常细节: False
[推理失败·单条] POST /api/v1/user/prediction-batches/single
  HTTP 500
  error={"code": "INFERENCE_ERROR", "message": "所选模型推理失败，未保存预测", "requestId": "…"}
  批次总数 before_failure=1 after_failure=1
[持久化核对] 该账户批次数=1，合法批次记录数=1
```

修复前同一路径的实际回归结果（改动前运行新增用例）：`2 failed, 1 passed in 14.86s`——服务层断言发现抛出的是被包装的新 `BaselineError('模型无法使用整批特征：无法生成标签 1 的模型风险')`；HTTP 批量推理失败返回 `422` 而非 `500`。

本次为 API 错误契约修复，无用户可见界面改动；等价可见输出为上述 HTTP 状态、响应片段与批次计数前后状态。

## 验证命令与真实结果

在仓库 `backend/` 目录下使用实际 Python 解释器与独立 `--basetemp` 执行：

```powershell
python -m pytest tests/test_user_predictions.py -q --tb=short --basetemp=D:/tmp/pytest-jit
# 结果：13 passed in 56.48s（见 pytest-user-predictions.txt）

python -m pytest tests/test_api.py tests/test_json_prediction.py -q --tb=short --basetemp=D:/tmp/pytest-jit
# 结果：41 passed in 76.61s（见 pytest-related.txt）

PYTHONPATH=. python ../docs/evidence/fix-prediction-inference-error-contract/verify_api_output.py
# 结果：退出码 0，输出见 api-output.txt

python -m ruff check jit_baseline/services/user_predictions.py tests/test_user_predictions.py
# 结果：仅报告修改文件内 3 处既有问题（user_predictions.py:1026 未使用变量，tests/test_user_predictions.py:231、656 既有导入顺序）；本次改动行无新增告警，未改动无关代码。
```

## 持久证据清单

- [api-output.txt](api-output.txt)：独立临时数据上的 HTTP 状态、响应片段、批次总数与持久化计数
- [verify_api_output.py](verify_api_output.py)：生成上述输出的可复跑隔离脚本（仅使用临时目录，不写正式库或本机产物）
- [pytest-user-predictions.txt](pytest-user-predictions.txt)：用户预测定向回归实际终端输出（13 passed）
- [pytest-related.txt](pytest-related.txt)：全局预测 JSON/API 相关回归实际终端输出（41 passed）
