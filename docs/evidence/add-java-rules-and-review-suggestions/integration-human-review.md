# 审查建议接口六场景人工复核资料

- 变更：`add-java-rules-and-review-suggestions`
- 操作：`getRepositoryReviewSuggestions`
- 方法与路径：`GET /api/v1/repositories/{repositoryId}/commits/{commitId}/review-suggestions`
- 人工 OpenAPI SHA-256：`eb90589676c9267a03905f2396594590bd749bc312b76511f53c96aebab75990`
- 案例目录 SHA-256：`96d5d50f179ec9bd5a79f0396f547446c78aa51f42ce501114c077751094a5b6`
- 实测日期：2026-12-13
- 状态：待真人审核。本文件不代替审核人签署，也不修改变更前的既有审核结论。

## 运行环境

一次性 SQLite 数据库、临时产物根和进程内 TestClient；模型产物从仓库内已校验的 `baseline`、`jit-current-v2-pooled-logistic-regression-l2-v1`、`jit-current-v2-pooled-decision-tree-v1` 只读复制。夹具在固定分析 `syncId` 下生成 `linear-logodds-v1` 解释与 SZZ 缺陷类型，供正常路径使用。

## 六场景实测结果

| 场景 | 请求 | 实际状态 | 实际错误码 | 断言 | 结论 |
| --- | --- | ---: | --- | --- | --- |
| normal | 固定仓库、提交、`viewSyncId` | 200 | — | status、schema_fields | 通过 |
| missing_required | 移除必填 `viewSyncId` | 422 | `INPUT_INVALID` | status、error_envelope | 通过 |
| invalid_input | 非法 `repositoryId` | 404 | `REPOSITORY_UNKNOWN` | status、error_envelope | 通过 |
| boundary | 同一固定来源的边界请求 | 200 | — | status、schema_fields | 通过 |
| business_assertion | 同一固定来源的业务断言 | 200 | — | status、schema_fields | 通过 |
| concurrency_failure | 两个并发读取 | 200 | — | status、schema_fields | 通过 |

原始逐案例结果见 [integration-cases.jsonl](integration-cases.jsonl)。

复验命令（在工作树根目录执行）：

```powershell
$env:PYTHONPATH = "backend/.cache/deps;backend"
python backend/scripts/integration_delivery.py run-cases `
  --operation-id getRepositoryReviewSuggestions `
  --output <temp>/review-suggestions-cases.jsonl
```

真实结果：

```text
{
  "summary": {
    "cases": 6,
    "passed": 6,
    "failed": 0,
    "failures": []
  }
}
```

案例目录完整性：

```text
python backend/scripts/integration_delivery.py validate-cases --require-ready
{"passed": true, "problems": []}
```

## 审核人签署

- 审核人：________________
- 复核日期：________________
- 逐场景核对结论：________________
- 是否确认未修改既有审核结论：________________
- 备注：________________

未完成签署前，交付报告必须保持 `humanReviewComplete=false` 与 `passed=false`。
