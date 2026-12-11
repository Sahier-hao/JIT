# 数据质量报告接口复核

荀浩于 2026-12-12 逐条核对本次新增的 12 条案例和核心业务断言，结论均为通过。签署记录保存在 `integration_test/provenance/review/review-template.json`。

成功响应同时核对数据版本、字段规范、报告版本 `dataset-quality-v1`、三个维度及质量检查。对比响应另核对来源版本和可用状态。错误响应同时核对 HTTP 状态、业务错误码和请求标识。

| 接口 | 场景 | 请求与核心断言 | 实测 |
| --- | --- | --- | --- |
| 客户端 | 正常 | 已登录的数据所有者读取自己的版本，报告身份和版本与请求一致 | 200 |
| 客户端 | 缺参 | 使用有效版本，但没有登录会话 | 401 `AUTH_REQUIRED` |
| 客户端 | 非法参数 | 已登录账户请求未登记的版本 | 404 `NOT_FOUND` |
| 客户端 | 边界 | 读取显式共享版本，以本人版本为对比来源 | 200，对比可用且来源正确 |
| 客户端 | 业务断言 | 尝试读取另一普通账户拥有的版本 | 403 `DATASET_FORBIDDEN` |
| 客户端 | 并发 | 同时读取本人同一数据版本两次 | 两次 200，报告身份及业务响应一致 |
| 管理端 | 正常 | 管理员会话读取有效版本，报告身份和版本与请求一致 | 200 |
| 管理端 | 缺参 | 使用有效版本，但没有管理员会话 | 401 `AUTH_REQUIRED` |
| 管理端 | 非法参数 | 管理员请求无效版本 | 404 `NOT_FOUND` |
| 管理端 | 边界 | 让版本与自身对比 | 422 `INPUT_INVALID` |
| 管理端 | 业务断言 | 管理员比较两个同字段规范的数据版本 | 200，对比可用且来源正确 |
| 管理端 | 并发 | 同时读取同一数据版本两次 | 两次 200，报告身份及业务响应一致 |

## 复跑

在 `backend/` 执行以下命令。案例执行使用一次性目录库和测试账户。

```text
python -X utf8 scripts/integration_delivery.py validate-cases --require-ready
python -X utf8 -m pytest tests/test_integration_delivery.py -q
python -X utf8 scripts/integration_delivery.py run-cases --operation-id getUserDatasetQualityReport --operation-id getAdminDatasetQualityReport --output <temp>/quality-cases.jsonl
```

目录覆盖 135 个操作和 810 条案例。目录覆盖与来源校验均通过，集成测试生成器 7 条测试通过，两接口的 12 条案例均通过。
