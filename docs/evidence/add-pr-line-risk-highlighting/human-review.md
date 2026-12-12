# PR 范围行级排序分档集成用例实测记录

- 变更：`add-pr-line-risk-highlighting`
- 全量复跑工作树基线：`246fc01dfe9a6500342a9b8ac117af66ad26459c`，包含接口集成修复
- OpenAPI 契约 SHA-256：`d4ddc36f5a861a70eab038bd60312a38f937d1ef77038ce93b3cc97574d97390`
- 实测日期：2026-12-12
- 荀浩于 2026-12-12 逐条核对候选 `c18342a3e2cbc7b46cf219cd8d77618978e45703` 的 6 个场景，确认全部通过并授权代录。

## 范围与数据

- 范围：仅 `getPRLineRanking` 六场景。其余操作沿用既有结论。
- 一次性数据目录：`<temp>`，包含 `before.jsonl`、`after-2.jsonl`、`actual.json`、`full.jsonl`、`full.log`、`matrix.json`、`report.json`、`report.md`。
- 环境：共享只读后端工作树、一次性 SQLite 数据库、临时产物根与进程内 TestClient；`python-multipart` 由工作树外的临时依赖目录提供。未读写正式数据库、正式服务、正式账号或已有模型产物。

## 固定夹具与真实性

- 成功与并发：第二份固定 PR 快照，两个 TypeScript 文件的真实 patch（`src/alpha.ts` 6 行、`src/beta.ts` 4 行），由真实 `PullRequestReview.refresh` 构建。
- 业务边界：第三份固定 PR 快照，`lib/gamma.ts` 2 行可评分，`lib/delta.ts` 为删除文件，`lib/epsilon.ts` 的 `additions` 与 patch 不一致（`patchComplete=false`）；后两者不进入分母。
- 行级证据：`build_line_evidence` 使用仓库内冻结的 `line-model-v1`（`sha256=271a6c6b590796660fe350580c20ec886f3f29a6b0f1af8cc83752add5598123`）从固定 patch 计算逐行 log-odds 分数，再通过真实 `sync.create` 与 `sync.complete(model_evidence=...)` 保存；未替换 API，未手写行分数或运行输出。
- 能力边界：复用已完成但没有 `pr_model_evidence` 的普通 PR 分析。
- 断言：`line_ranking_contract` 按冻结规则从响应自身重算 PR 总分母、档位、并列组、跨文件计数与固定新增行，不调用服务端排序实现。

## 定向六条

```text
PYTHONPATH=<deps> <venv-python> backend/scripts/integration_delivery.py run-cases \
  --operation-id getPRLineRanking --output <temp>/after-2.jsonl
cases 6, passed 6, failed 0
```

补齐前同一命令为 `cases 6, passed 2, failed 4`：成功、能力边界、业务边界与并发四条仍请求通用分支同步，均返回 404。

主控完成服务授权接线后，在同一未变动 HEAD 与当前工作树复跑一次定向六条（`<temp>/after-3.jsonl`），仍为 `cases 6, passed 6, failed 0`。

| 场景 | 请求 | 期望 | 实际 | 核心断言 | 结果 |
| --- | --- | ---: | ---: | --- | --- |
| normal | 两文件固定快照 + 对应行级运行 | 200 | 200 | `schema=pr-line-ranking-v1`；快照、基准、目标、运行与模型身份等于固定夹具；`model.modelId/method/sha256/releaseState`；规则常量；`population` 为 10 行、前 10% 1 行、10%–30% 2 行、其余 7 行；两个文件分别 6/4 行；跨文件计数之和等于总母数；真实并列组 `tieGroupSize=2`；全部行在该 patch 新增行内 | 通过 |
| missing_required | 快照存在但缺少 `syncId` | 422 | 422 | 错误信封含请求 id；`error.code=INPUT_INVALID` | 通过 |
| invalid_input | 快照存在、运行 UUID 未知 | 404 | 404 | 错误信封含请求 id；`error.code=NOT_FOUND` | 通过 |
| boundary | 已完成但没有行级证据的普通分析 | 409 | 409 | 错误信封含请求 id；`error.code=LINE_RANKING_UNAVAILABLE` | 通过 |
| business_assertion | 含删除与 patch 不完整文件的固定快照 | 200 | 200 | 总母数 2 行、前 10% 1 行、其余 1 行；`lib/gamma.ts` 2 行 `scored`；`lib/delta.ts` 状态 `deleted`、0 行；`lib/epsilon.ts` 状态 `patch-incomplete`、0 行；排除文件不进入分母 | 通过 |
| concurrency_failure | 同一成功请求两个线程并发 | 200 | 200、200 | 两个响应体 SHA-256 相同；`parallelObservations=2`；无副作用；成功身份、母数与分档断言同 normal | 通过 |

## 实测响应摘要

成功（两文件、10 行有效行分）：

```json
{
  "schema": "pr-line-ranking-v1",
  "model": {
    "modelId": "line-model-v1",
    "method": "linear-logodds-line-v1",
    "name": "JavaScript / TypeScript 行级研究模型",
    "sha256": "271a6c6b590796660fe350580c20ec886f3f29a6b0f1af8cc83752add5598123",
    "releaseState": "trial"
  },
  "rule": {
    "id": "pr-line-tier-v1",
    "population": "fixed-patch-head-added-lines",
    "topPercent": 10,
    "elevatedPercent": 30,
    "ties": "same-score-lowest-qualifying-tier"
  },
  "population": {"scoredLines": 10, "top": 1, "elevated": 2, "baseline": 7, "allTied": false},
  "files": [
    {"path": "src/alpha.ts", "status": "scored", "scoredLines": 6, "patchComplete": true},
    {"path": "src/beta.ts", "status": "scored", "scoredLines": 4, "patchComplete": true}
  ],
  "lines": [
    {"path": "src/alpha.ts", "line": 4, "score": 0.5594, "rank": 1, "tier": "top", "tieGroupSize": 1},
    {"path": "src/beta.ts", "line": 3, "score": 0.5101, "rank": 2, "tier": "elevated", "tieGroupSize": 1},
    {"path": "src/beta.ts", "line": 2, "score": 0.4424, "rank": 3, "tier": "elevated", "tieGroupSize": 1},
    {"path": "src/alpha.ts", "line": 3, "score": 0.3731, "rank": 4, "tier": "baseline", "tieGroupSize": 1},
    {"path": "src/alpha.ts", "line": 6, "score": 0.2748, "rank": 9, "tier": "baseline", "tieGroupSize": 2},
    {"path": "src/beta.ts", "line": 4, "score": 0.2748, "rank": 9, "tier": "baseline", "tieGroupSize": 2}
  ]
}
```

业务边界（排除文件）：

```json
{
  "population": {"scoredLines": 2, "top": 1, "elevated": 0, "baseline": 1, "allTied": false},
  "files": [
    {"path": "lib/delta.ts", "status": "deleted", "reasonCodes": ["deleted"], "scoredLines": 0},
    {"path": "lib/epsilon.ts", "status": "patch-incomplete", "reasonCodes": ["patch-incomplete"], "scoredLines": 0, "patchComplete": false},
    {"path": "lib/gamma.ts", "status": "scored", "scoredLines": 2, "patchComplete": true}
  ]
}
```

错误语义：

```text
409 {"error":{"code":"LINE_RANKING_UNAVAILABLE","message":"这次分析没有可排序的行级模型结果，请选择带行级证据的分析"}}
422 {"error":{"code":"INPUT_INVALID","message":"请求格式或字段值无效"}}
404 {"error":{"code":"NOT_FOUND","message":"指定资源不存在"}}
```

并发：两个真实并发 GET 均为 200，响应体 SHA-256 均为
`1a6ffecc5b454b3dd947061b8b44c64865596cf04d13a0bcbc444b63a83e883a`。

## 生成器契约与独立校验

```text
python -m pytest backend/tests/test_integration_delivery.py -q --basetemp=<temp>/pytest-jit
7 passed

python -m ruff check backend/jit_baseline/integration_delivery.py \
  backend/scripts/integration_delivery.py backend/tests/test_integration_delivery.py
All checks passed!
```

`line_ranking_problems` 的负向校验已覆盖：交换两行档位、篡改 `scoredLines` 总母数、篡改单文件计数、把排序行移出固定 patch 新增行、篡改文件状态，均被拒绝。

## 全量 828 与交付状态

```text
PYTHONPATH=<deps> <venv-python> backend/scripts/integration_delivery.py run-cases \
  --output <temp>/full.jsonl
cases 828, passed 828, failed 0
```

```text
build-matrix: operations 138, cases 828, problems []
validate-provenance: passed true, problems []
report: highRisk 111/111, machineChecksPassed true, humanReviewComplete false
humanReviewProblems: ["复核缺少操作：getPRLineRanking"]
final passed: false
```

签署前，六类场景各通过 138 条，机器检查无缺口。上方报告仅缺 `getPRLineRanking` 的真人复核。现已在[复核记录](../../../integration_test/provenance/review/review-template.json)追加该接口的 6 条结论，原有 137 个接口的结论及历史记录均保留。

## 限制

- 固定 PR 元数据与 patch 由确定性测试远端提供；快照构建、行级打分、证据保存与排序均由真实服务代码执行，未调用真实 GitHub。
- 行级模型是仓库内冻结的研究模型，分数是 log-odds 研究排序，不是缺陷概率，也不改变提交级结论。
- 六条用例在共享管理员会话下执行。普通用户可见性由 `test_pr_request_model_access.py::test_pr_line_ranking_respects_private_model_visibility` 独立验证。所属用户可读取，另一账号首次及撤回共享后均返回 403，共享时返回同一结果。成功响应为 `Cache-Control: no-store`。
- 本地全量执行后调整了服务授权，定向复跑 6 条均通过。随后[候选 c18342a 的 CI](https://github.com/Sahier-hao/JIT/actions/runs/48988535559/job/150677520361) 复跑 828 条全部通过，当时仅缺上述真人复核。
- 已独立回读 828 条交付报告，并在身份绑定、不可用分支和排名规则补丁后复跑六场景，全部通过。集成交付包源码副本及清单已重新生成，`verify-package` 通过。
- 既有 137 个接口的人工复核条目已保留。
