# 概率校准集成用例人工复核记录（待签署）

- 变更：`add-model-probability-calibration`
- API 契约 SHA-256：`7a2b710ca011d701ecddac0094b3b0390750cbce706ae75fc964e2e817e6833f`
- 实测日期：2026-12-12
- 状态：机器断言已执行并全部通过；人工结论、审核人和签署待项目负责人确认后由主控补录。本文件不包含审核人签名，也不代替真人复核。
- 范围：`calibrateModel` 与 `calibrateUserModel` 各六个场景；其余 135 个操作的既有复核记录不在本次补录范围内。

## 环境与命令

集成夹具在一次性 SQLite 数据库、临时产物根和进程内 TestClient 中运行；未读取或修改正式数据库、正式服务、正式账号或已有模型产物。`backend/artifacts/baseline` 从主工作树的已校验产物只读复制，未覆盖已有文件。

最终定向复验覆盖冻结来源逐条校验、私有派生归属、错误信封和以派生身份为键的并发发布。下面的 12 条实测结果已在并发与 Platt 修复后逐条核对。

定向 12 条：

```text
python backend/scripts/integration_delivery.py run-cases \
  --operation-id calibrateModel --operation-id calibrateUserModel \
  --output <temp>/calibration-cases.jsonl
cases 12, passed 12, failed 0
```

生成器契约测试：

```text
python -m pytest backend/tests/test_integration_delivery.py --basetemp=<temp>/pytest-jit -q
7 passed

python -m ruff check backend/jit_baseline/integration_delivery.py \
  backend/scripts/integration_delivery.py backend/tests/test_integration_delivery.py
All checks passed!
```

完整 822 条与交付报告：

```text
PYTHONPATH=<temp>/deps python backend/scripts/integration_delivery.py run-cases \
  --output <temp>/cases.jsonl
cases 822, passed 822, failed 0
highRisk 110/110
```

```text
python backend/scripts/integration_delivery.py validate-provenance \
  --manifest integration_test/provenance/manifest.json
passed: true

python backend/scripts/integration_delivery.py report \
  --results <temp>/cases.jsonl \
  --provenance integration_test/provenance/manifest.json \
  --review integration_test/provenance/review/review-template.json \
  --json <temp>/report.json --markdown <temp>/report.md
machineChecksPassed: true
humanReviewComplete: false
humanReviewProblems: 复核缺少操作：calibrateModel；复核缺少操作：calibrateUserModel
```

报告中的六场景汇总均为 137 个操作通过、0 失败、0 缺失、0 跳过；两个校准操作的六场景全部为 `passed`。

完整运行使用临时目录中的 `python-multipart` 依赖，避免本机后端虚拟环境缺少该库时 `importDataset` 六个案例返回 500；未改动后端依赖声明。

## 实测结果

父模型夹具按场景隔离：成功与幂等场景复用同一个父模型。并发场景使用另一个尚未校准的父模型，确保两个 POST 真正执行。

| 操作 | 场景 | 父模型夹具 | 期望 | 实际 | 核心业务断言 | 结果 |
| --- | --- | --- | ---: | ---: | --- | --- |
| calibrateModel | normal | `integration-reader` 所有的私有决策树模型（管理员发起） | 201 | 201 | `created=true`；`model.calibration.parentModelId` 与 `calibration.parentModelId` 等于请求父模型；派生模型 `ownerUserId` 仍为 `integration-reader`；`format=probability-calibration-v1`；`method∈{platt,isotonic}`；候选数 ≥2；验证/测试记录数 ≥100；Brier 在 [0,1]；测试前后报告均为 `computed`；派生 `modelId`、`runId`、校准器哈希与前后 log loss 非空；`state=ready`；`isDefault=false` | 通过 |
| calibrateModel | missing_required | 同上（未登录） | 401 | 401 | 错误信封包含请求 id；`error.code=AUTH_REQUIRED` | 通过 |
| calibrateModel | invalid_input | 不存在的模型 UUID | 404 | 404 | `error.code=NOT_FOUND` | 通过 |
| calibrateModel | boundary | PR 研究试用包（无冻结验证/测试分区） | 422 | 422 | `error.code=CALIBRATION_UNAVAILABLE` | 通过 |
| calibrateModel | business_assertion | 与 normal 相同父模型 | 200 | 200 | `created=false`；派生身份仍绑定该父模型且 `ownerUserId` 不变；方法、报告与候选断言同 normal | 通过 |
| calibrateModel | concurrency_failure | 未校准的独立父模型 | 200/201 | 200、201 | 两个真实并发 POST 均成功；两个响应的 `model.modelId`、父模型 id、校准器哈希完全一致；目录中该父模型只有一个持久派生身份 | 通过 |
| calibrateUserModel | normal | 用户本人所有的独立父模型 | 201 | 201 | 同管理员 normal 的派生身份、报告与候选断言；派生模型 `ownerUserId` 为当前用户，不成为默认模型 | 通过 |
| calibrateUserModel | missing_required | 同上（未登录） | 401 | 401 | `error.code=AUTH_REQUIRED` | 通过 |
| calibrateUserModel | invalid_input | 不存在的模型 UUID | 404 | 404 | `error.code=NOT_FOUND` | 通过 |
| calibrateUserModel | boundary | 另一账户 `integration-outsider` 的私有父模型 | 403 | 403 | 跨账户权限边界：`error.code=MODEL_FORBIDDEN` | 通过 |
| calibrateUserModel | business_assertion | 与 normal 相同父模型 | 200 | 200 | `created=false`；派生身份仍绑定该父模型 | 通过 |
| calibrateUserModel | concurrency_failure | 未校准的独立用户父模型 | 200/201 | 200、201 | 两个真实并发 POST 均成功；派生 `modelId`、父模型 id、校准器哈希一致；目录中只有一个持久派生身份 | 通过 |

重启前后多次定向复跑均得到 12/12 通过，并发实际状态在 `201、200` 与 `200、201` 之间变化，断言均通过。

## 核心断言复核要点

1. 成功创建：`created=true`，派生模型身份明确绑定请求父模型，派生模型所有者与父模型一致（管理员发起私有模型校准时也不改归属），校准格式、方法、候选、验证/测试样本门槛、Brier、前后报告状态、校准器哈希、`state` 与 `isDefault` 均由真实响应断言。
2. 幂等重试：同一父模型的第二次请求返回 `created=false`，仍绑定同一父模型，不重新拟合或静默替换模型。
3. 错误语义：未登录 `AUTH_REQUIRED`（401）、未知模型 `NOT_FOUND`（404）、不可校准 `CALIBRATION_UNAVAILABLE`（422）、另一账户私有模型的跨账户 `MODEL_FORBIDDEN`（403）逐项断言，不只看状态码。
4. 真实并发：执行器用两个线程同时发出 POST；成功响应共享同一派生身份，并回读模型目录确认该父模型只有一个持久派生模型。未再使用只读语义的 `no_side_effect`。
5. 夹具隔离：normal 与 business_assertion 使用同一父模型验证重试。concurrency_failure 使用独立且尚未校准的父模型，覆盖首次登记。

## 限制与待办

1. 人工签署：本记录只提供实测结果与复核要点，审核人、结论和日期需由项目负责人确认后由主控代录；当前不得作为已完成人工复核的证据。
2. 旧复核记录：`integration_test/provenance/review/review-template.json` 覆盖 135 个操作，缺少 `calibrateModel` 与 `calibrateUserModel`。交付报告因此保持 `humanReviewComplete=false`，需在用户授权后补录这两个操作。
3. 交付包源码副本和清单已刷新，`verify-package` 通过。
4. 补充并发回归使用不同的有效 joblib 压缩方式，确认序列化字节不同时也只登记一个派生模型、发布一个目录。
