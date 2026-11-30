# Design

## Context

`ModelCatalog.detail` 已能从校验过的 preferred run 读取 payload、metrics、split 和 schema。payload 含 `sha256`（模型文件哈希）和 `featureSchemaVersion`；运行目录可能含 `release-report.json`。这些信息没有出现在模型详情里。

## Goals / Non-Goals

**Goals:**

- 详情直接回答模型任务、输入、语言、产物和发布状态。
- 所有字段来自已校验产物或已有报告，不新建第二套元数据。
- 研究模型仍不可选。

**Non-Goals:**

- 不推断训练数据语言；没有显式语言时返回 null。
- 不生成发布报告，不改变 release 资格。
- 不修改数据库 schema 或模型选择器。

## Decisions

1. **`applicableTasks` 从 schema 兼容性派生。** 仓库分析 schema 返回 `["repository-analysis"]`；离线 schema 返回 `["offline-benchmark"]`；不兼容返回空列表。
2. **`language` 读取 payload 的显式 `language`，没有则为 null。** 不用仓库名或 schema 猜测语言。
3. **`artifactSha256` 使用 payload `sha256`。** 这是登记时校验的模型文件哈希。
4. **`releaseStatus` 读取 `release-report.json` 的 `status`；缺失时为 `not-evaluated`。** `releaseReportId` 同源；`evidenceReport` 为相对文件名。
5. **`inputContract` 返回 feature schema、JSON 预测支持和阈值。** 不复制完整 schema 定义。

## Risks / Trade-offs

- 旧运行没有 release 报告时显示 `not-evaluated`，不会被误读为已发布。
- `language=null` 如实表示登记产物没有语言元数据；不填猜测值。

## Migration Plan

只增加响应字段，前向兼容。回滚删除字段即可。

## Open Questions

未来训练任务可在 manifest 写入显式 language；当前不补造。
