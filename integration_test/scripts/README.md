# 集成测试脚本

本目录保存集成测试交付包使用的两个脚本；维护源分别位于 `backend/scripts/integration_delivery.py`（复用 `backend/jit_baseline/integration_delivery.py`）与 `frontend/scripts/sanitize-network-evidence.mjs`。

## 文件

| 文件 | 用途 |
|---|---|
| `integration_delivery.py` | 集成测试主工具：生成/校验六场景案例、执行 1194 案例、构建矩阵、生成人工复核清单、校验来源与复核、生成报告、打包与校验交付包 |
| `sanitize-network-evidence.mjs` | 把 Playwright 录制的 HAR 脱敏并转换为可读请求/响应 JSONL，默认读取 `docs/evidence/_run/network`，输出到 `integration_test/evidence/` 的 `har/`、`http/` 与 `network-manifest.json` |

## integration_delivery.py 子命令

`generate-cases`、`validate-cases`、`run-cases`、`build-matrix`、`generate-review`、`validate-provenance`、`validate-review`、`report`、`package`、`verify-package`。

## 常用命令

在 `backend/` 目录执行：

```powershell
# 生成并校验案例契约
.\.venv\Scripts\python.exe scripts\integration_delivery.py generate-cases
.\.venv\Scripts\python.exe scripts\integration_delivery.py validate-cases --require-ready

# 执行案例并生成矩阵与报告
.\.venv\Scripts\python.exe scripts\integration_delivery.py run-cases --output ..\integration_test\evidence\case-results.jsonl
.\.venv\Scripts\python.exe scripts\integration_delivery.py build-matrix --results ..\integration_test\evidence\case-results.jsonl --output ..\integration_test\evidence\matrix.json
.\.venv\Scripts\python.exe scripts\integration_delivery.py report --results ..\integration_test\evidence\case-results.jsonl --provenance ..\integration_test\provenance\manifest.json --review ..\integration_test\provenance\review\review-template.json --json ..\integration_test\evidence\report.json --markdown ..\integration_test\evidence\report.md
```

在 `frontend/` 目录脱敏网络证据：

```powershell
node scripts/sanitize-network-evidence.mjs
node scripts/sanitize-network-evidence.mjs <HAR目录> <输出目录>
```

`run-cases` 支持 `--limit` 与 `--operation-id` 定向执行，返回非 0 表示存在失败案例。完整流程见 `integration_test/README.md`。
