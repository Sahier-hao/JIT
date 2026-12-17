# 集成测试交付

本目录是可提交的集成测试交付包。仓库中的 OpenAPI、后端工具和真实 E2E 仍是维护源；打包命令会把同一提交的源码副本、执行结果、来源材料和人工复核记录统一放入本目录。

## 当前范围

- OpenAPI 当前生成 199 个操作：195 个业务操作和 4 个 admin 认证操作。
- 每个操作固定六类场景：正常、缺参、非法参数、边界、业务断言、并发或故障。
- 案例总数由契约动态计算，当前为 1194 个。
- 全部六场景使用一次性目录库、临时数据集目录与受控本地依赖执行；新增操作绑定真实夹具、状态前置与业务断言。
- 矩阵只接受实际执行结果，不再使用业务域默认映射。

## 快速复现

```powershell
Set-Location backend
.\.venv\Scripts\python.exe scripts\integration_delivery.py generate-cases
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-cases --require-ready
.\.venv\Scripts\python.exe scripts\integration_delivery.py run-cases --output ..\integration_test\evidence\case-results.jsonl
.\.venv\Scripts\python.exe scripts\integration_delivery.py build-matrix --results ..\integration_test\evidence\case-results.jsonl --output ..\integration_test\evidence\matrix.json
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-provenance --manifest ..\integration_test\provenance\manifest.json
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-review --review ..\integration_test\provenance\review\review-template.json
.\.venv\Scripts\python.exe scripts\integration_delivery.py report --results ..\integration_test\evidence\case-results.jsonl --provenance ..\integration_test\provenance\manifest.json --review ..\integration_test\provenance\review\review-template.json --json ..\integration_test\evidence\report.json --markdown ..\integration_test\evidence\report.md
```

真实 Playwright 旅程会把 API 请求写入 `docs/evidence/_run/network/`。脱敏并生成可读记录：

```powershell
Set-Location frontend
node scripts/sanitize-network-evidence.mjs
```

## 报告状态

机器测试通过和人工复核是两个独立状态：

- `machineChecksPassed`：案例矩阵、来源材料和网络证据均通过。
- `humanReviewComplete`：真人逐操作、逐场景和核心业务断言均已签署。
- `passed`：只有上述两项同时为 true 才为 true。

AI 不得代替审核人签署，也不得把本地测试通过写成正式交付完成。

## 目录

```text
integration_test/
├── README.md
├── cases/api-cases.json
├── tests/
├── scripts/
├── evidence/
│   ├── report.md
│   ├── report.json
│   ├── matrix.json
│   ├── case-results.jsonl
│   ├── har/
│   └── http/
├── provenance/
│   ├── manifest.json
│   ├── prompts/
│   ├── outputs/
│   └── review/
└── MANIFEST.json
```

## 人工复核

1. 运行 `generate-review` 生成逐操作清单。
2. 真人核对每个操作的六类请求、预期结果、错误码和业务断言。
3. 填写审核人、日期、每个场景结论和修改说明。
4. 重新运行报告门禁；未完成任一项时报告保持未通过。
