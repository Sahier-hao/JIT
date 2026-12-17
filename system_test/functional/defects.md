# JIT 功能测试缺陷记录

测试日期：2026-12-16　代码基线：`main 4153caf6`

本次功能测试首轮发现 1 项缺陷（DEF-FT-01），已修复并完成回归复测；当前 45 条功能用例全部通过。缺陷按 `docs/测试计划.md` 的缺陷记录规范记录，项目缺陷台账对应 `docs/缺陷记录.md` 的 D-006。

## DEF-FT-01 预测特征输入错误返回 HTTP 503，与输入错误 422 的接口契约不一致

| 项 | 内容 |
|---|---|
| 关联用例 | FT-36（首轮失败/修复后通过）、FT-35（修复后通过）、FT-43（修复后通过） |
| 被测需求编号 | FIP-02 / 全局错误码表 `INPUT_INVALID`、`INPUT_SCHEMA_MISMATCH` |
| 优先级 | 一般（接口契约与可观测性；无数据损坏） |
| 处理状态 | 已修复，已回归复测通过 |
| 关联修改 | `backend/jit_baseline/services/user_predictions.py`、`backend/jit_baseline/services/user_api.py`、`backend/jit_baseline/core/api_errors.py`、`backend/tests/test_user_predictions.py`、`docs/缺陷记录.md`（D-006） |

### 现象（修复前）

普通用户提交单条预测，手工特征缺少入模字段时，HTTP 返回：

- 状态码：`503 Service Unavailable`
- 响应体：`{"error":{"code":"FEATURES_INVALID","message":"第 1 条记录 缺少入模字段：nd, nf, ent, la, ld","requestId":"…"}}`
- 行为：请求被拒绝，未保存预测批次（这部分正确）。

### 期望

按 `openspec/specs/feature-input-prediction/spec.md` 的 FIP-02 与 `docs/全局错误码表.md`：

- 存在额外字段、缺字段、非数值、非有限值或负值时返回 `422 INPUT_INVALID` 或 `INPUT_SCHEMA_MISMATCH` 并定位字段，不保存成功批次；
- `FEATURES_INVALID` 是模型 CLI 错误码（HTTP 列标注“无HTTP”），不应由用户预测 HTTP 接口返回 503。

### 复现条件

1. 使用隔离服务启动（`frontend/e2e/server.py`，独立 SQLite/模型副本）并注册普通用户；
2. 从 `GET /api/v1/user/prediction-models` 取任一 `openstack-six-v1` 模型 `modelId`；
3. 请求：

```http
POST /api/v1/user/prediction-batches/single
Content-Type: application/json

{
  "modelId": "<上一步 modelId>",
  "threshold": 0.5,
  "source": {
    "kind": "manual",
    "features": {"ns": 1},
    "recordId": "status-row"
  }
}
```

- 修复前：`HTTP 503`，`code=FEATURES_INVALID`，`message` 列出缺少 `nd, nf, ent, la, ld`；预测批次总数不变。
- 修复后：`HTTP 422`，`code=INPUT_SCHEMA_MISMATCH`，`message=第 1 条记录 缺少入模字段：nd, nf, ent, la, ld`；预测批次总数不变。

### 根因

- 用户预测服务把输入校验错误抛成模型层错误码 `FEATURES_INVALID`；
- `backend/jit_baseline/core/api_errors.py` 的 `STATUS` 映射未包含 `FEATURES_INVALID`，被 `STATUS.get(code, 503)` 兜底为 503；
- 错误中间件仅对 `FEATURES_INVALID` 等少数码保留具体消息；改为输入错误码后需要同时让 `INPUT_INVALID`/`INPUT_SCHEMA_MISMATCH` 保留字段定位消息。

### 修复内容

1. `services/user_predictions.py`：
   - `_feature_vector` 的非对象、未声明字段、缺少字段、非数值、非有限数值改为 `INPUT_SCHEMA_MISMATCH`；负数改为 `INPUT_INVALID`（并给出字段名）；
   - 无标签 CSV 表头缺少/多余入模列改为 `INPUT_SCHEMA_MISMATCH`，数据行缺字段/非数值改为 `INPUT_INVALID`；
   - 模型无法使用整批特征时改抛 `INPUT_INVALID`；
2. `services/user_api.py`：项目分析来源缺少入模特征改抛 `INPUT_INVALID`；
3. `core/api_errors.py`：错误中间件对 `INPUT_INVALID`、`INPUT_SCHEMA_MISMATCH` 保留领域错误的具体消息（原来只保留 `FEATURES_INVALID` 等），确保响应消息定位缺少字段；
4. 前端 `frontend/src/lib/requestState.ts` 已把 `INPUT_INVALID`/`INPUT_SCHEMA_MISMATCH` 归类为字段输入错误，界面标题同步显示“需要修正输入或重新选择”。

### 防复发测试

- 新增 `backend/tests/test_user_predictions.py::test_user_prediction_invalid_features_return_422_without_batch`：覆盖手工缺字段、非数值、负数、无标签 CSV 缺列四种输入，断言 `HTTP 422`、错误码、字段定位消息与批次总数不变；
- 原服务层断言更新为新的输入错误码；
- 执行命令（在 `backend` 下）：
  `.venv/Scripts/python.exe -m pytest tests/test_user_predictions.py tests/test_api_route_coverage.py tests/test_api.py -q`
  结果：**22 passed**（65.75s）。

### 功能回归复测

修复后按原隔离环境重跑全部功能测试：

- 主套件：**43/43 Passed**；
- PR 功能套件：**2/2 Passed**；
- 合并：**45/45 Passed，Failed 0，通过率 100%**；
- 关键复测实际输出（见 `results/results.json`）：
  - FT-35：`HTTP 422，INPUT_SCHEMA_MISMATCH`，消息“第 1 条记录 缺少入模字段：nd, nf, ent, la, ld”，批次总数保持 0；
  - FT-36：`HTTP 422 INPUT_SCHEMA_MISMATCH`，消息定位缺少字段，批次总数保持 0；
  - FT-43：`HTTP 422，INPUT_SCHEMA_MISMATCH`，消息“第 1 条记录 的字段 ns 不是数值”，批次总数保持 0。

## 非缺陷观察

- 测试环境 `backend/.venv` 初始缺少 `requirements.txt` 中的 `PyJWT`、`cryptography`、`javalang`，导致隔离后端启动报 `ModuleNotFoundError`。已按 `requirements.txt` 补齐依赖后继续测试，不属于产品功能缺陷。
- 其余用例未发现数据损坏、越权、半成品写入或页面不可用问题。
