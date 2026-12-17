# 证据：修复用户预测输入错误的 HTTP 状态码与字段定位（DEF-FT-01 / D-006）

日期：2026-12-16｜代码基线：`main 4153caf6`｜修复分支：`fix/prediction-input-error-contract`

## 改动范围

- `backend/jit_baseline/services/user_predictions.py`：用户预测的手工特征校验、CSV 表头/行校验、整批特征失败不再抛模型层 `FEATURES_INVALID`，改为 `INPUT_SCHEMA_MISMATCH` / `INPUT_INVALID`；缺失/未知字段、非数值、非有限值、负数均定位字段。
- `backend/jit_baseline/services/user_api.py`：项目分析来源缺少入模特征时改为 `INPUT_INVALID`。
- `backend/jit_baseline/core/api_errors.py`：`INPUT_INVALID`、`INPUT_SCHEMA_MISMATCH` 保留领域错误的具体字段定位消息。
- `backend/tests/test_user_predictions.py`：更新原断言，并新增 HTTP 级回归测试 `test_user_prediction_invalid_features_return_422_without_batch`。
- `docs/缺陷记录.md`：新增 D-006（已修复）。
- `system_test/functional/`：功能测试用例、脚本、结果、截图与缺陷记录（首轮发现该缺陷，修复后全量复跑）。
- `frontend/src/lib/requestState.ts` 无需修改：`INPUT_INVALID` / `INPUT_SCHEMA_MISMATCH` 已有字段输入错误映射。

## 前后状态（API 可见输出）

请求：

```http
POST /api/v1/user/prediction-batches/single
Content-Type: application/json

{
  "modelId": "<openstack-six-v1 模型>",
  "threshold": 0.5,
  "source": {
    "kind": "manual",
    "features": {"ns": 1},
    "recordId": "status-row"
  }
}
```

修复前（首轮功能测试记录，FT-36 失败）：

```text
HTTP 503
{"error":{"code":"FEATURES_INVALID","message":"第 1 条记录 缺少入模字段：nd, nf, ent, la, ld","requestId":"…"}}
```

修复后（本轮复测，FT-35/FT-36/FT-43 通过）：

```text
FT-35: HTTP 422 INPUT_SCHEMA_MISMATCH：第 1 条记录 缺少入模字段：nd, nf, ent, la, ld；批次总数保持 0
FT-36: HTTP 422 INPUT_SCHEMA_MISMATCH：第 1 条记录 缺少入模字段：nd, nf, ent, la, ld；预测批次总数保持 0
FT-43: HTTP 422 INPUT_SCHEMA_MISMATCH：第 1 条记录 的字段 ns 不是数值；批次总数保持 0
```

说明：请求被拒绝且不保存批次的既有正确行为保持不变；变化的是 HTTP 状态码、错误码和字段定位消息符合 FIP-02 与 `docs/全局错误码表.md`。该修复为 API 错误契约与文本调整，页面无新增界面元素；功能测试相关界面证据位于 `system_test/functional/evidence/screenshots/`。

## 验证命令与真实结果

```powershell
# 后端定向回归（详见 backend-tests.txt）
cd backend
.venv/Scripts/python.exe -m pytest tests/test_user_predictions.py tests/test_api_route_coverage.py tests/test_api.py -q --tb=short
# 结果：22 passed in 74.16s

# 功能测试全量复跑（详见 functional-retest.txt 与 system_test/functional/results/results.json）
node system_test/functional/scripts/run_functional.mjs      # 43 passed / 0 failed
node system_test/functional/scripts/run_functional_pr.mjs   # 2 passed / 0 failed（合并后 45/45）
```

本轮结果：功能测试 **45/45 Passed，Failed 0，通过率 100%**；首轮失败的 FT-36 及关联 FT-35、FT-43 复测通过。

## 持久证据清单

- [backend-tests.txt](backend-tests.txt)：后端定向回归实际终端输出（22 passed）
- [functional-retest.txt](functional-retest.txt)：修复后功能测试结果摘要与关键用例实际输出
- [system_test/functional/defects.md](../../../system_test/functional/defects.md)：DEF-FT-01 首轮现象、根因、修复与复测记录
- [system_test/functional/功能测试用例.xlsx](../../../system_test/functional/功能测试用例.xlsx)：45 条用例表、统计与缺陷记录页
- [system_test/functional/功能测试报告.md](../../../system_test/functional/功能测试报告.md)：修复后功能测试报告
- [system_test/functional/results/results.json](../../../system_test/functional/results/results.json)：逐条实际输出（FT-35/36/43 在列）
- [docs/缺陷记录.md](../../缺陷记录.md)：项目缺陷台账 D-006
- 界面截图：[system_test/functional/evidence/screenshots/](../../../system_test/functional/evidence/screenshots/)（功能测试覆盖的 20 张截图）
