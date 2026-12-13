# 审查建议接口六场景人工复核资料

- 变更：`add-java-rules-and-review-suggestions`
- 操作：`getRepositoryReviewSuggestions`
- 方法与路径：`GET /api/v1/repositories/{repositoryId}/commits/{commitId}/review-suggestions`
- OpenAPI SHA-256：`eb90589676c9267a03905f2396594590bd749bc312b76511f53c96aebab75990`
- 案例目录 SHA-256：`b7f3abeb0bdc1bffbcea7b87173d92c7668b91d6bd86e458f87af738f44393a3`
- 逐案例结果绑定的提交：`81d14a61760034dc4d5a03def2ac8e19b1e16eb8`
- 实测日期：2026-12-13
- 状态：荀浩已逐条核对，6 个场景全部通过。

## 运行环境与夹具

一次性 SQLite 数据库、临时产物根和进程内 TestClient；模型产物从仓库内已校验的 `baseline`、`jit-current-v2-pooled-logistic-regression-l2-v1`、`jit-current-v2-pooled-decision-tree-v1` 只读复制。

- 固定分析（normal、missing_required、invalid_input、concurrency_failure）：真实服务先按 `linear-logodds-v1` 和默认 `occlusion-mean-v1` 生成并保存解释。省略 `method` 时，接口按已保存方法顺序读取遮挡均值解释。
- 无解释降级（boundary）：同一固定分析中的相邻提交没有已保存解释，响应仍为 200，并明确返回 `not-generated` 与 `EXPLANATION_NOT_GENERATED`。
- 受控 SZZ 文件证据（business_assertion）：仓库内数据集没有标签证据文件，因此只在一次性临时库中，为一条真实 OpenStack 正例提交补两条 `ReviewHandler.java` 证据（性能，high/medium）和一条 `CleanHandler.java` 证据（安全，low），并建立独立项目与固定分析。解释仍由真实服务生成并保存。该夹具不写入正式库，也不替换服务端生成、保存或读取路径；同一提交其他文件的证据用于验证 `path` 过滤。

## 六场景实测结果

| 场景 | 请求 | 实际状态 | 实际错误码 | 核心断言 | 结论 |
| --- | --- | ---: | --- | --- | --- |
| normal | 固定分析，省略 `method` | 200 | — | 身份字段与请求一致；`explanation.status=supported`，方法为已保存的 `occlusion-mean-v1`、单位 `probability`；模板建议的字段、本次值、基线、贡献和方向等于保存解释中绝对值最大的 Kamei 贡献；`suggestionSources` 三项与版本固定；提交级 `defectTypes.status=no-evidence` | 通过 |
| missing_required | 移除必填 `viewSyncId` | 422 | `INPUT_INVALID` | 错误码正确，消息非空，正文 requestId 与响应头一致 | 通过 |
| invalid_input | `method=not-a-registered-method` | 422 | `EXPLANATION_METHOD_UNKNOWN` | 未注册方法不回退，消息非空，正文 requestId 与响应头一致 | 通过 |
| boundary | 同一固定分析中无已保存解释的相邻提交 | 200 | — | `explanation.status=not-generated`、`reasonCode=EXPLANATION_NOT_GENERATED`、`suggestions=[]`；身份字段一致，读取不生成解释 | 通过 |
| business_assertion | 独立固定分析，`method=linear-logodds-v1`，`path=ReviewHandler.java` | 200 | — | 解释方法 `linear-logodds-v1`、单位 `logit`；文件级 `defectTypes.status=available`，性能 ×2、置信度 high、两条修复提交；同一提交 `CleanHandler.java` 的安全证据被路径过滤；建议来源为 `template` | 通过 |
| concurrency_failure | 两次并发读取 normal 请求 | 200 / 200 | — | 两次响应 SHA-256 相同；`repository_explanation`、`repository_commit`、`repository_sync` 行数前后一致（3/6/10），未发现新增或删除记录 | 通过 |

两次并发请求的响应正文 SHA-256 都是 `e1c6d86c05cdeee396dbaa485aaf3cb7fe5c37f2fff21c9def7c26f9e99810c6`。行数核对不能单独排除原地更新。

原始逐案例结果见 [integration-cases.jsonl](integration-cases.jsonl)。

普通读取的建议取自已保存解释。新增行数为 2，贡献为负。模板请审查者核对新增代码，没有断言提交过大。

```json
{
  "explanation": {"status": "supported", "method": "occlusion-mean-v1", "unit": "probability"},
  "suggestions": [{
    "source": "template",
    "feature": "la",
    "featureLabel": "新增行数",
    "value": 2,
    "baseline": 77.44238089745069,
    "delta": -0.102156,
    "direction": "decreases",
    "explanationMethod": "occlusion-mean-v1"
  }],
  "defectTypes": {"status": "no-evidence", "scope": "commit", "types": [], "evidenceCount": 0}
}
```

按文件读取的实际缺陷类型（节选）：

```json
{
  "path": "src/main/java/demo/ReviewHandler.java",
  "defectTypes": {
    "status": "available",
    "scope": "file",
    "path": "src/main/java/demo/ReviewHandler.java",
    "types": [{
      "type": "performance",
      "label": "性能",
      "count": 2,
      "confidence": "high",
      "confidenceLabel": "高",
      "fixCommits": [
        "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
        "ffffffffffffffffffffffffffffffffffffffff"
      ]
    }],
    "evidenceCount": 2
  }
}
```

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

全量案例与矩阵：

```text
python backend/scripts/integration_delivery.py run-cases --output <temp>/integration-cases.jsonl
{"summary": {"cases": 834, "passed": 834, "failed": 0, "failures": []}}

python backend/scripts/integration_delivery.py build-matrix --results <temp>/integration-cases.jsonl --output <temp>/matrix.json
{"passed": true, "operations": 139, "cases": 834, "problems": []}
```

全量运行使用共享虚拟环境；`importDataset` 六条案例依赖仓库已声明、但共享虚拟环境未安装的 `python-multipart`，本次从一次性依赖目录补充后运行，未修改共享环境。

来源核对：

```text
python backend/scripts/integration_delivery.py validate-provenance --manifest integration_test/provenance/manifest.json
{"passed": true, "problems": []}

python -m pytest backend/tests/test_integration_delivery.py -q
7 passed
```

同一工作树的相关回归：

```text
python -m pytest backend/tests/test_review_suggestions.py `
  backend/tests/test_repository_explanation.py `
  backend/tests/test_pr_request_model_access.py -q
53 passed
```

## 真人复核记录

荀浩于 2026-12-13 逐条核对了[送审版本的六个场景](https://github.com/Sahier-hao/JIT/blob/52c8268260e9f8065aa85222e3c103e63dc1b8e8/docs/evidence/add-java-rules-and-review-suggestions/integration-human-review.md)，确认全部通过并授权代录。此次复核仅涉及 `getRepositoryReviewSuggestions`，原有 138 项审核结论未变。
