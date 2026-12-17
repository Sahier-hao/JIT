# Design

## Context

用户单条、项目分析、手工特征、无标签 CSV 与数据版本批量预测最终都通过 `UserPredictionService._save` 保存。保存前先调用 `ml.model.predict_risks` 生成风险；该方法对推理失败抛出 `BaselineError("INFERENCE_ERROR", ...)`，对特征矩阵输入问题抛出 `BaselineError("FEATURES_INVALID", ...)`。

当前 `_save` 捕获所有 `BaselineError` 并统一转换为 `BaselineError("INPUT_INVALID", f"模型无法使用整批特征：{exc}")`。HTTP 错误中间件据此返回 422，吞掉了 `INFERENCE_ERROR` 的 500 语义和原始错误类型。D-006（#161）把用户输入字段校验前移到 `_validate_prepared` 并改为 `INPUT_SCHEMA_MISMATCH`/`INPUT_INVALID`，因此到达 `predict_risks` 的合法输入通常只在模型推理失败时出错。

## Goals / Non-Goals

**Goals：**

- `INFERENCE_ERROR` 等服务错误从 `_save` 原样传播，HTTP 返回 500，且不保存批次或预测记录。
- 模型层仍报告的输入字段错误（`FEATURES_INVALID`、`INPUT_INVALID`、`INPUT_SCHEMA_MISMATCH`）保持 422 `INPUT_INVALID` 与字段定位消息。
- 合法输入仍保存批次；缺失字段、非数值、负数、CSV 缺列等非法输入仍返回 422 且不保存批次。

**Non-Goals：**

- 不修改 `predict_risks`、`feature_matrix`、全局错误中间件或其他服务的错误处理。
- 不更改成功响应结构、模型选择、风险计算、解释方法或既有批次数据。
- 不增加模型级重试、降级模型或静默替代。

## Decisions

### 1. 在 `_save` 使用输入错误白名单

新增模块常量 `INPUT_FEATURE_ERRORS = frozenset(("FEATURES_INVALID", "INPUT_INVALID", "INPUT_SCHEMA_MISMATCH"))`。`_save` 捕获 `BaselineError` 后，仅当 `exc.code` 属于该集合时把它包装为 `INPUT_INVALID` 并附带“模型无法使用整批特征”上下文；其余错误码直接 `raise`，保持原异常对象、消息、错误码与 cause 不变。

理由：`predict_risks` 可观察的输入相关错误码就是 `FEATURES_INVALID` 与 `INFERENCE_ERROR`；同时把既有 `INPUT_INVALID`/`INPUT_SCHEMA_MISMATCH` 纳入白名单，确保将来模型层或测试替身抛出的字段错误仍按 422 处理。采用白名单而非排除 `INFERENCE_ERROR`，可避免未知服务错误被误归为输入错误。

### 2. 不改变错误中间件映射

`core/api_errors.py` 已有 `STATUS["INFERENCE_ERROR"] = 500` 与消息“所选模型推理失败，未保存预测”，且不把内部细节放入响应正文；输入错误码 422 与消息保留逻辑也不变。修复只需让服务层保留错误码，HTTP 层即可恢复契约。

### 3. 保存前无写入，天然不留下部分批次

`_save` 在推理、归因、payload 构造全部完成后才在单个写事务中插入 `user_prediction_batch` 与 `user_prediction_record`。推理异常发生在任何数据库写入之前，因此无需额外回滚逻辑；回归测试直接核对两个表的行数不变。

### 4. 回归测试使用独立临时数据

测试复用 `prediction_fixture`：在 `tmp_path` 中复制冻结 `baseline` 模型与 `openstack-six-v1` 数据文件，创建一次性 SQLite 数据库和测试账户；HTTP 测试通过 `TestClient` 在进程内运行。推理失败通过替换 `catalog.load_model` 返回真实快照、仅将模型替换为 `predict_proba` 抛 `ValueError` 的替身来触发，使 `predict_risks` 真实走到 `INFERENCE_ERROR` 分支，而不触碰正式库、模型产物或其他工作区。

## Risks / Trade-offs

- [白名单遗漏未来输入错误码] → 现有输入校验在 `_validate_prepared` 已先返回 `INPUT_INVALID`/`INPUT_SCHEMA_MISMATCH`；模型层特征错误码为 `FEATURES_INVALID`，三者均已覆盖；新增非输入错误应默认原样传播而非被伪装成 422。
- [服务错误消息泄露内部细节] → HTTP 中间件对 `INFERENCE_ERROR` 只返回固定公开消息，不返回原始 detail；测试断言响应不包含替身异常文本。
- [测试替身绕过真实产物] → 替身只替换已加载快照的 pipeline 调用，仍经过真实 `predict_risks`、`feature_matrix`、保存逻辑与 HTTP 中间件；合法与非法输入请求使用未替换的真实模型产物。
