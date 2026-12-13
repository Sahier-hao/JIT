# DeepSeek 密钥与 AI 修复建议接口六场景复核资料

- 变更：`add-user-deepseek-review-suggestions`
- 操作：`getUserDeepSeekSettings`、`saveUserDeepSeekKey`、`deleteUserDeepSeekKey`、`testUserDeepSeekKey`、`createUserAiReviewRequest`、`listUserAiReviewRequests`
- 实测日期：2026-12-13
- 实现提交：`56550ce3`
- 状态：机器检查 36/36 通过；真人复核待完成，未代签。

## 运行环境与夹具

- 一次性 SQLite 数据库、临时产物根、独立后端端口与 `httpx.MockTransport` 假 DeepSeek。
- 固定测试密钥只在测试进程内使用；响应、日志和本文件不包含明文密钥。
- 公开与私有仓库各一份固定 PR 快照；公开快照含一条 `java-empty-catch` 规则命中。
- `createUserAiReviewRequest` 的假响应包含一条目标行建议和一条越界行，用于验证丢弃数。

## 六场景结果

### listUserAiReviewRequests

| 场景 | 实际状态 | 错误码 | 核心断言 | 结论 |
| --- | ---: | --- | --- | --- |
| normal | 200 | — | status; ai_review_list_contract; no_plaintext_key | 通过 |
| missing_required | 422 | INPUT_INVALID | status; error_envelope; error_code | 通过 |
| invalid_input | 404 | NOT_FOUND | status; error_envelope; error_code | 通过 |
| boundary | 200 | — | status; ai_review_list_contract; no_plaintext_key | 通过 |
| business_assertion | 200 | — | status; ai_review_list_contract; no_plaintext_key | 通过 |
| concurrency_failure | 200 | — | status; ai_review_list_contract; no_plaintext_key; parallel_requests; no_side_effect | 通过 |

### createUserAiReviewRequest

| 场景 | 实际状态 | 错误码 | 核心断言 | 结论 |
| --- | ---: | --- | --- | --- |
| normal | 202 | — | status; ai_review_contract; no_plaintext_key | 通过 |
| missing_required | 422 | INPUT_INVALID | status; error_envelope; error_code | 通过 |
| invalid_input | 422 | INPUT_INVALID | status; error_envelope; error_code | 通过 |
| boundary | 409 | AI_PUBLIC_REPOSITORY_REQUIRED | status; error_envelope; error_code | 通过 |
| business_assertion | 202 | — | status; ai_review_completed; no_plaintext_key | 通过 |
| concurrency_failure | 202 | — | status; ai_review_single_request; no_plaintext_key; parallel_requests | 通过 |

### deleteUserDeepSeekKey

| 场景 | 实际状态 | 错误码 | 核心断言 | 结论 |
| --- | ---: | --- | --- | --- |
| normal | 200 | — | status; deepseek_key_deleted; no_plaintext_key | 通过 |
| missing_required | 401 | AUTH_REQUIRED | status; error_envelope; error_code | 通过 |
| invalid_input | 401 | AUTH_REQUIRED | status; error_envelope; error_code | 通过 |
| boundary | 200 | — | status; deepseek_key_deleted; no_plaintext_key | 通过 |
| business_assertion | 200 | — | status; deepseek_key_deleted; no_plaintext_key | 通过 |
| concurrency_failure | 200 | — | status; deepseek_key_deleted; no_plaintext_key; parallel_requests | 通过 |

### getUserDeepSeekSettings

| 场景 | 实际状态 | 错误码 | 核心断言 | 结论 |
| --- | ---: | --- | --- | --- |
| normal | 200 | — | status; deepseek_settings_contract; no_plaintext_key | 通过 |
| missing_required | 401 | AUTH_REQUIRED | status; error_envelope; error_code | 通过 |
| invalid_input | 404 | NOT_FOUND | status; error_envelope; error_code | 通过 |
| boundary | 200 | — | status; deepseek_availability_contract; no_plaintext_key | 通过 |
| business_assertion | 200 | — | status; deepseek_settings_contract; deepseek_availability_contract; no_plaintext_key | 通过 |
| concurrency_failure | 200 | — | status; no_plaintext_key; parallel_requests; no_side_effect | 通过 |

### saveUserDeepSeekKey

| 场景 | 实际状态 | 错误码 | 核心断言 | 结论 |
| --- | ---: | --- | --- | --- |
| normal | 200 | — | status; deepseek_settings_contract; no_plaintext_key | 通过 |
| missing_required | 401 | AUTH_REQUIRED | status; error_envelope; error_code | 通过 |
| invalid_input | 422 | INPUT_INVALID | status; error_envelope; error_code | 通过 |
| boundary | 422 | INPUT_INVALID | status; error_envelope; error_code | 通过 |
| business_assertion | 200 | — | status; deepseek_settings_contract; deepseek_key_persisted; no_plaintext_key | 通过 |
| concurrency_failure | 200 | — | status; deepseek_settings_contract; deepseek_key_single_row; no_plaintext_key; parallel_requests | 通过 |

### testUserDeepSeekKey

| 场景 | 实际状态 | 错误码 | 核心断言 | 结论 |
| --- | ---: | --- | --- | --- |
| normal | 200 | — | status; deepseek_test_contract; no_plaintext_key | 通过 |
| missing_required | 401 | AUTH_REQUIRED | status; error_envelope; error_code | 通过 |
| invalid_input | 422 | INPUT_INVALID | status; error_envelope; error_code | 通过 |
| boundary | 200 | — | status; deepseek_test_contract; no_plaintext_key | 通过 |
| business_assertion | 200 | — | status; deepseek_test_contract; deepseek_test_persisted; no_plaintext_key | 通过 |
| concurrency_failure | 200 | — | status; deepseek_test_contract; no_plaintext_key; parallel_requests | 通过 |

原始逐案例结果见 [integration-cases.jsonl](integration-cases.jsonl)。

## 复验命令

```powershell
python backend/scripts/integration_delivery.py run-cases `
  --operation-id getUserDeepSeekSettings --operation-id saveUserDeepSeekKey `
  --operation-id deleteUserDeepSeekKey --operation-id testUserDeepSeekKey `
  --operation-id createUserAiReviewRequest --operation-id listUserAiReviewRequests `
  --output <temp>/p6b-cases.jsonl
```

真实结果：

```text
cases 36, passed 36, failed 0
```

案例目录完整性：

```text
python backend/scripts/integration_delivery.py validate-cases --require-ready
{"passed": true, "problems": []}
```

## 重复点击的并发复验

首次远端集成中，两次创建均返回 202，但单请求断言失败。为确保测到的是生成中的重复点击，模拟服务在两次创建均返回后才放行生成结果。若两次请求都实际调用模型，断言仍会失败。

复核时请核对两次响应中的请求 ID 相同，只有一次复用，另一次为新建。两次均来自模型建议服务，模拟上游调用计数只增加 1，最终状态为 completed。一次性库中执行全部 36 个场景后，额外重复此案例 19 次，共 55 次通过，其中并发创建 20 次全部通过。额外重复不计入正式案例总数。

## 真人复核

尚未由真人对六个操作逐条核对或签署。请复核人按上表逐场景检查请求、状态、错误码、断言与原始 JSONL，完成后记录姓名、日期和结论；在此之前保持待审核状态。
