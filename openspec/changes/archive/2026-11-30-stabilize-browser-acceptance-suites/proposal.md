# Proposal

## Why

`acceptance` 项目用共享的隔离服务（默认 4173/8000）运行未列出的 spec。`guided-model-review-evidence.spec.ts` 属于 `playwright.regression-pr.config.ts` 的 18860 专用服务，`training-model-evaluation.spec.ts` 属于 `training-evaluation` 专用夹具；两者被 acceptance 误跑后分别报 `ECONNREFUSED 18860` 和缺少 `model-evaluation-labeled` 数据集。失败是套件隔离错误，不是产品回归，但会让浏览器验收结果不可信。

## What Changes

- 把 `guided-model-review-evidence.spec.ts` 和 `training-model-evaluation.spec.ts` 加入 `dedicatedSpecs`，从 acceptance 排除。
- 两个 spec 继续由各自的专用配置/项目运行。
- 重新运行 acceptance，记录真实通过数；不把被排除的专用套件写成已通过。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `verification-evidence`：浏览器验收套件必须与服务端口和夹具隔离一致。

## Impact

- 只修改 `frontend/playwright.config.ts` 和验收证据。
- 不改变产品代码、路由或测试断言。
