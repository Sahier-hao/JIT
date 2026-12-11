# 集成测试交付报告

- 提交：`a3a33db5fe4a8628c01159993c5dfbf32b500212`
- OpenAPI SHA-256：`74c830aa1626f6f45e51d11a3337afe67535d04fe02779574cf648c67f7f2928`
- 操作数：133
- 业务操作：129
- admin 认证：4
- 六场景案例：798
- 高风险操作：106/106 完成
- 机器检查：通过
- 人工复核：未完成
- 最终状态：未通过

## 场景汇总

| 场景 | 通过 | 失败 | 缺失 | 跳过 |
| --- | ---: | ---: | ---: | ---: |
| normal | 133 | 0 | 0 | 0 |
| missing_required | 133 | 0 | 0 | 0 |
| invalid_input | 133 | 0 | 0 | 0 |
| boundary | 133 | 0 | 0 | 0 |
| business_assertion | 133 | 0 | 0 | 0 |
| concurrency_failure | 133 | 0 | 0 | 0 |

## 机器缺口

- 无

## 人工复核

- 复核缺少操作：uploadModelEvaluationReport
- 复核缺少操作：getModelLifecycle
- 复核缺少操作：updateModelLifecycle
- 复核缺少操作：getProjectCheckPublication
- 复核缺少操作：configureProjectCheckPublication
- 复核缺少操作：getUserDatasetSzzFlow
- 复核缺少操作：listUserReminderReads
- 复核缺少操作：markUserReminderReads
- 复核缺少操作：listUserReviewWorks
- 复核缺少操作：saveUserReviewWork
- 复核缺少操作：importUserReviewWorks

## 状态说明

本地机器检查通过不等于正式交付完成。人工复核未完成时，本报告必须保持未通过。
