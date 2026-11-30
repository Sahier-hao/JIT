# 后端回归夹具修复

本目录对应 OpenSpec 变更 `stabilize-backend-test-fixtures`。

## 修改

- `test_multi_project`：正例位置从 `(2, 17, 19)` 改为 `(2, 15, 19)`，20 条记录在 `temporal-70-15-15` 下三个分区都覆盖两类标签。
- `test_sprint2_unit_core`：只验证同一时间戳整组不跨分区的测试显式传 `require_classes=False`；预设视图断言补 `kind="preset"`。
- `test_end_to_end`：8 条提交的端到端链路显式使用 `temporal-60-20-20`，避免默认 70/15/15 测试段无正例。

只改测试，不改产品代码、默认预设或切分算法。

## 验证

- 三个问题文件：153 passed，exit 0。
- 后端全量：**1222 passed, 0 failed, 0 errors**（17:06），exit 0。

## 文件

- `verification/targeted.log`、`targeted.exit`
- `verification/full-suite.log`、`full-suite.exit`
