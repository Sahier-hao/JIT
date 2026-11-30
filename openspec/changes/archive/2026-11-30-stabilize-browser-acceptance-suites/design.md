# Design

## Context

Playwright 的 `acceptance` 项目用 `testIgnore: dedicatedSpecs` 排除需要专用服务的 spec。`dedicatedSpecs` 列出了多数专用套件，但漏了 `guided-model-review-evidence.spec.ts`（独立 18860 服务）和 `training-model-evaluation.spec.ts`（`training-evaluation` 项目/夹具）。acceptance 运行因此产生两个假失败。

## Goals / Non-Goals

**Goals:**

- 让每个 spec 只在匹配的服务和夹具下运行。
- 让 acceptance 结果只代表共享隔离服务。
- 保留专用套件的独立运行入口。

**Non-Goals:**

- 不删除专用 spec。
- 不修改 18860 服务或 training-evaluation 夹具。
- 不把未运行套件写成通过。

## Decisions

1. **按 spec 所需服务归类。** 18860 和 training-evaluation 专用夹具的 spec 加入 `dedicatedSpecs`。
2. **专用套件继续独立运行。** `guided-evidence` 由 `playwright.regression-pr.config.ts` 运行；`training-evaluation` 由 `test:e2e:training-evaluation` 运行。
3. **验收报告分开。** acceptance 只报告共享套件通过数；专用套件结果单独记录。

## Risks / Trade-offs

- acceptance 覆盖的 spec 变少，但结果更可信；专用套件仍有独立入口。
- 以后新增专用 spec 必须同步 `dedicatedSpecs`。

## Migration Plan

纯配置修改，无迁移。

## Open Questions

无。
