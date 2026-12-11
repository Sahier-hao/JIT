# 集成测试交付：补齐全部 API 操作案例

## 问题

`main` 的 Continuous regression 中，“集成测试交付审计”卡在 `validate-cases --require-ready`：

- 案例目录仍是 2026-12-04 生成的 122 个操作、732 个案例；
- 当前 OpenAPI 有 133 个操作，11 个后续新增操作没有六场景案例；
- 校验器按契约漂移要求正确失败，CI 无法进入 `run-cases` 与报告门禁。

修复前输出见 `validate-before.txt`（13 条问题：2 条计数漂移 + 11 个操作各缺六场景）。

## 改动

- 重新生成 `integration_test/cases/api-cases.json`：133 个操作 × 6 场景 = 798 个案例，`sourceSha256` 绑定当前 `docs/api/openapi.yaml`。
- 生成器为审查工作单、工作单导入、评估报告、生命周期补充显式请求模板。
- 集成运行夹具登记 PR 试跑模型、与其身份一致的评估报告、仓库所有者与 GitHub 登录、工作单数据。
- 业务断言的状态字段补充 `lifecycleState`、`eventIds`、`revision`。
- 同步 `integration_test/scripts/integration_delivery.py` 与 `integration_test/tests/backend/support/integration_delivery.py`，README 计数更新为 133 操作 / 798 案例。

## 验证命令与真实结果

```powershell
python backend/scripts/integration_delivery.py generate-cases
python backend/scripts/integration_delivery.py validate-cases --require-ready
python backend/scripts/integration_delivery.py validate-provenance --manifest integration_test/provenance/manifest.json
python backend/scripts/integration_delivery.py run-cases --output integration_test/evidence/case-results.jsonl
python backend/scripts/integration_delivery.py report --results integration_test/evidence/case-results.jsonl --provenance integration_test/provenance/manifest.json --review integration_test/provenance/review/review-template.json --json integration_test/evidence/report.json --markdown integration_test/evidence/report.md
```

| 步骤 | 结果 |
| --- | --- |
| `generate-cases` | 133 操作、129 业务操作、4 admin 认证操作、798 案例 |
| `validate-cases --require-ready` | `passed: true`，0 问题（`validate-after.txt`） |
| `validate-provenance` | `passed: true`，0 问题（`validate-provenance.txt`） |
| `run-cases` 全量 | 798 通过、0 失败（`run-cases-summary.json`、`case-results.jsonl`） |
| `report` | `machineChecksPassed: true`、`machineProblems: 0`、`humanReviewComplete: false`、`humanReviewProblems: 11`（`report.json`） |
| `pytest tests/test_integration_delivery.py` | 7 passed（`pytest.txt`） |

## 人工复核状态

11 个新增操作尚未由真人复核签署：`uploadModelEvaluationReport`、`getModelLifecycle`、`updateModelLifecycle`、`getProjectCheckPublication`、`configureProjectCheckPublication`、`getUserDatasetSzzFlow`、`listUserReminderReads`、`markUserReminderReads`、`listUserReviewWorks`、`saveUserReviewWork`、`importUserReviewWorks`。

按 ITD-07，报告保持 `humanReviewComplete=false`、`passed=false`；本变更不修改、不覆盖 `review-template.json` 中既有 122 个操作的签署记录，也不代替审核人签署。

## 文件

- `validate-before.txt`：修复前 13 条校验问题
- `validate-after.txt`：修复后 0 问题
- `validate-provenance.txt`：来源清单校验通过
- `case-results.jsonl`：798 个案例的实际执行结果
- `run-cases-summary.json`：通过/失败汇总
- `report.json`：交付报告（机器检查 0 问题，人工复核待签 11 项）
- `pytest.txt`：集成交付单元测试输出
