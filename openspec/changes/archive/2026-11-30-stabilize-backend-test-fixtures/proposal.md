# Proposal

## Why

后端全量测试有 6 failed、2 errors，全部来自回归夹具假设过期，而不是产品路径回归：

- `test_multi_project` 的 20 条夹具只在 `(2, 17, 19)` 放正例，`temporal-70-15-15` 下验证或测试段只有一类标签。
- `test_sprint2_unit_core` 仍期望 `preset_view` 没有 `kind` 字段，并默认要求三个分区都有两类标签。
- `test_end_to_end` 的 8 条提交在默认 `temporal-70-15-15` 下测试段没有正例。

这些失败掩盖了真实回归信号，也让全量结果无法用于 Step 4 验收。

## What Changes

- 多项目夹具正例位置改为 `(2, 15, 19)`，让时间切分后的训练、验证、测试都覆盖两类标签。
- 切分边界测试显式传 `require_classes=False`；预设视图断言补 `kind="preset"`。
- 端到端夹具显式使用 `temporal-60-20-20`，与 8 条提交的标签分布匹配。
- 不改变产品代码、切分算法、默认预设或标签规则。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `verification-evidence`：回归夹具必须与当前切分预设和标签契约一致，不能用过期断言制造假失败。

## Impact

- 只修改 `backend/tests/test_multi_project.py`、`test_sprint2_unit_core.py`、`test_end_to_end.py`。
- 不改变运行时行为、数据或模型。
