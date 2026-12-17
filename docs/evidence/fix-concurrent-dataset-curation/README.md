# 并发数据集清洗派生修复证据

验证日期：2026-12-16。实现提交：`7f72e41f4e075aaf0ddd7e54aa3c76c7d4c3bf67`。基线：`4ecc9076`。

## 1. 根因

CI 复测（run `49401615575`）中 `deriveUserDatasetCuration-concurrency_failure` 在两次相同并发派生请求下返回 `[200, 503]`（`actualStatus=200`、`parallelStatuses=[200, 503]`）。

本地在未修改实现上复现并发派生：同一来源与配方的并发请求在 `datasets.register` 中争用固定临时文件名 `<version>.json.tmp`，两个线程同时写入或替换同名临时文件，在 Windows 上触发 `PermissionError`（WinError 32）或 `FileNotFoundError`（WinError 2），被包装为 `DATASET_UNAVAILABLE`（503）。派生 CSV、决策文件与标签状态旁车直接写入目标路径，写入中断会留下截断文件；用户派生在文件与描述文件发布后才检查个人版本名额，名额已满时返回 429 但留下无归属的派生版本。

## 2. 修复内容

- `backend/jit_baseline/ml/curation.py`：派生发布在进程内可重入锁内串行执行；派生 CSV、决策文件与标签状态旁车改用唯一临时文件加同目录硬链接原子发布，已有同内容文件幂等复用、不同内容拒绝覆盖，临时文件在成功或失败后清理。`derive` 支持在发布锁内在写入前检查并确认归属，发布失败时仅撤回本次新增的归属。
- `backend/jit_baseline/ml/datasets.py`：描述文件登记使用唯一临时文件加硬链接原子发布；并发登记同一版本只有一个请求返回 `created: true`，其余请求读取已发布内容并幂等复用，失败清理临时文件。
- `backend/jit_baseline/services/user_api.py`：用户派生在发布锁内于写文件前核对个人版本名额，名额已满返回 429 `QUOTA_EXCEEDED` 且不发布文件；由 SQLite 写事务在发布前核对名额与归属，防止导入任务抢占最后一个名额后留下无主版本。
- 新增 `backend/tests/test_curation_concurrency.py`：覆盖同一来源与配方并发（8 个并发请求 × 10 个配方）、用户隔离、写入中断恢复、登记失败恢复、名额拒绝与释放后重试、来源文件无损、唯一发布与临时文件清理、描述文件直接并发登记。
- 未修改 OpenAPI 契约、生成类型、前端界面、数据库迁移、集成案例断言、并发方式与脱敏逻辑。

## 3. 修复前后复现

[修复前回归输出](commands/curation-regression-before.txt)：在修复前实现上运行新增回归，`4 failed, 2 passed`，失败包含并发请求返回 503、写入中断返回 500 并留下未登记派生描述文件、名额拒绝后仍留下派生描述文件、并发登记全部报告 `created: true`。

[修复后回归输出](commands/curation-regression-after.txt)：`6 passed`。

## 4. 测试与检查

| 命令 | 真实结果 | 输出 |
| --- | --- | --- |
| 受影响后端测试（新增并发回归、清洗、数据集登记/共享/ZIP 导入/项目数据集、OpenAPI 数据与训练契约、集成交付） | 54 passed，exit=0 | [backend-tests.txt](commands/backend-tests.txt) |
| `ruff check` 变更文件与新增测试 | All checks passed，exit=0 | [ruff.txt](commands/ruff.txt) |
| `python backend/scripts/check_docs_links.py` | 通过，exit=0 | [docs-and-openapi.txt](commands/docs-and-openapi.txt) |
| `python backend/scripts/check_openapi_paths.py` | 199 操作全部在契约中，exit=0 | [docs-and-openapi.txt](commands/docs-and-openapi.txt) |
| `validate-cases --require-ready` 与 `validate-provenance` | passed=true，problems=[] | [validate-cases-provenance.txt](commands/validate-cases-provenance.txt) |

## 5. 集成复测

### 5.1 派生操作六场景重复执行

在实现提交上连续 5 次执行 `deriveUserDatasetCuration` 的全部六场景（正常、缺参、非法参数、边界、业务断言、并发或故障），每次均为 `cases=6, passed=6, failed=0, exit=0`，其中并发场景两次并发请求均返回 200 且收敛到同一派生版本。输出见 [integration-operation-repeat.txt](commands/integration-operation-repeat.txt)。

### 5.2 全量 1194 条案例、矩阵与报告

在实现提交 `7f72e41f` 上实际执行全量集成案例：

- `run-cases`：1194 passed / 0 failed，exit=0；六类场景各 199 passed / 0 failed；并发案例 `deriveUserDatasetCuration-concurrency_failure` 状态为 `[200, 200]`，结果记录的 `gitHead` 均为 `7f72e41f4e075aaf0ddd7e54aa3c76c7d4c3bf67`。输出见 [integration-cases-run.txt](commands/integration-cases-run.txt)。
- `build-matrix`：`passed=true`，199 操作、1194 案例、`problems=[]`，exit=0。输出见 [integration-matrix.txt](commands/integration-matrix.txt)。
- `report`：`machineChecksPassed=true`、`machineProblems=0`、`humanReviewComplete=false`、`humanReviewProblems=54`、`passed=false`，exit=1（仅人工复核未完成）。输出见 [integration-report.txt](commands/integration-report.txt)。

并发响应仅导出状态与 SHA-256 签名摘要（见 `integration_test/evidence/case-results.jsonl` 中并发案例的 `parallelBodySha256`、`parallelBusinessSignatures`、`parallelIdentitySignatures`、`parallelEffectSignatures`）；全量证据不含本机绝对路径。人工复核记录 `integration_test/provenance/review/review-template.json` 和增量待审清单保持未签署状态，未代签、未修改等待签字的记录。

### 5.3 交付包哈希

- `package`：`fileCount=41`，`sourceRunId=0b39a141cfda290d79263fe2b4dedb41eacf4666fa45d0e1511651e13657eca9`，`MANIFEST.gitHead=7f72e41f4e075aaf0ddd7e54aa3c76c7d4c3bf67`。
- `integration_test/MANIFEST.json` SHA-256：`e1ed43b4892a91d2239077292b08f60e14573dd95a8434f3e614670287c996b3`。
- `verify-package`：`passed=true`，`problems=[]`，exit=0。输出见 [package-verify.txt](commands/package-verify.txt)。

## 6. 范围与限制

- 派生发布锁为进程内锁，适用于本机单进程服务；跨进程同一版本登记由唯一临时文件与硬链接不可覆盖语义兜底。
- 真实存储故障仍返回 503 `DATASET_UNAVAILABLE`；本次修复的是并发竞态触发的错误，不放宽断言、不屏蔽 503、不通过客户端重试掩盖。
- 未修改共享错误码映射与 OpenAPI 契约；集成测试人工复核仍需真人完成 54 个新增操作的签署，交付报告保持未通过。
- 未停止或重启运行中的本机服务，未修改正式目录库、正式数据集、模型产物或其他工作区。

## 追补验证（2026-12-17）

临时目录与独立数据库上的接口结果如下。竞争场景在派生通过预检查后插入另一条导入归属，模拟最后一个名额被占用。

```text
GET …/dataset/szz?offset=-1 → HTTP 422 INPUT_INVALID，字段 offset
GET …/dataset/szz?limit=0 → HTTP 422 INPUT_INVALID，字段 limit
GET …/dataset/szz?limit=51 → HTTP 422 INPUT_INVALID，字段 limit
POST …/curation/derive（导入占用最后一个名额）→ HTTP 429 QUOTA_EXCEEDED，新增文件 0，新增登记 0
释放名额后重试 → HTTP 200，created=True，归属数 1
相同请求再次提交 → HTTP 200，created=False，归属数 1
validate-cases --require-ready → exit=0
validate-provenance --manifest integration_test/provenance/manifest.json → exit=0
verify-package → exit=0
```

在 `backend` 下执行 `python -m pytest tests/test_project_datasets.py tests/test_curation_concurrency.py -q`，19 项通过，含依赖弃用和工作簿清理警告。`python -m pytest tests/test_integration_delivery.py tests/test_integration_delivery_report.py -q` 另有 11 项通过。

交付包沿用提交 `984f5449` 的 1194 条执行结果，与当前 199 个操作的契约摘要一致。本次重新生成报告展示与交付清单，保留原始执行提交、结果和签署。54 个操作仍需人工复核，报告最终状态为未通过。
