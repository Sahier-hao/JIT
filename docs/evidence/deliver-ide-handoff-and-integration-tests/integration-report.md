# 集成测试前后端联调复核报告（2026-12-23）

- 提交：`6aa850b6eeee1f24862695051ab30fcd0b557ac4`（`main`，PR #166 合并后候选）
- 复核日期：2026-12-23
- 环境：Windows 11、Node v24.13.0、Python 3.14.2、Playwright 1.64（`msedge` 渠道）；候选源码由 `git archive 6aa850b6` 导出到隔离副本，使用独立临时 SQLite、模型副本、数据集与隔离端口。
- 说明：原 2026-11-25 旧契约联调报告保留在 `integration-report-20261125.md`（绑定 `bf2f42eaec0b`，旧 99 操作口径）；本报告为 2026-12-23 在候选 `6aa850b6` 上对现行 199 操作契约重新执行三条真实浏览器联调旅程后的复核结果。

## 结果汇总

| 项目 | Spec | 结果 | 耗时（进程 / 用例） |
|---|---|---:|---:|
| predictions | `e2e/prediction-workflows.spec.ts` | 1 passed（0 failed / 0 skipped） | 208s / 11.6s |
| training-evaluation | `e2e/training-model-evaluation.spec.ts` | 1 passed | 227s / 32.8s |
| guided-evidence | `e2e/guided-model-review-evidence.spec.ts` | 1 passed | 128s / 59.2s |

三次运行 Playwright JSON 统计均为 `expected=1, skipped=0, unexpected=0, flaky=0`，无重试。

## 证据索引

- 浏览器结果：`20261223/browser-results-predictions.json`、`20261223/browser-results-training-evaluation.json`、`20261223/browser-results-guided.json`；根目录 `browser-results.json` 为本轮 predictions 结果副本（旧 2026-11-25 结果保留为 `browser-results-20261125.json`）。
- 截图：`20261223/screenshots/` 共 11 张（1440/390/1280 视口与 guided 三张）；文件清单与 SHA-256 见 `20261223/summary.md`。
- 网络证据：`20261223/har/` 3 份脱敏 HAR 共 150 条记录、`20261223/http/` 3 份可读 HTTP JSONL、`20261223/network-manifest.json`。
- 身份字段：predictions `runId=4fa0d3f0-b5a5-4b71-b292-3e8974cc52b7`；training-evaluation `runId=ba3bca2e-61ec-446e-92b8-61af242d274f`；guided-evidence `runId=ace39895-7a38-4948-bd16-6cc5ca6a12a6`。

## 范围与限制

- 本报告只复核三条真实前后端浏览器联调旅程，不重复生成旧 99 操作矩阵的其余历史结果；旧矩阵证据保留在本目录历史文件中。
- E2E 运行工作区与候选源码已隔离，未读写开发库与正式服务；端口 18824/18825、18830/18831、18860/18861 及默认 8000/4173 已释放。
