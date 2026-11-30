# Spec Delta

## ADDED Requirements

### Requirement: MR-09 模型登记契约

模型详情 SHALL 返回 `language`、`applicableTasks`、`inputContract`、`artifactSha256`、`releaseStatus`、`releaseReportId` 和 `evidenceReport`。这些字段 MUST 来自已校验的模型产物或已有发布报告；没有显式语言或发布报告时 MUST 返回 null 或 `not-evaluated`，MUST NOT 猜测或把研究模型标为可发布。

#### Scenario: 读取已登记模型

- **WHEN** 管理员读取一个已登记模型详情
- **THEN** 返回适用任务、输入 schema、模型文件 SHA-256 和发布状态
- **AND** 既有模型身份、指标和 split 字段保持不变

#### Scenario: 没有发布报告

- **WHEN** 运行目录没有 `release-report.json`
- **THEN** `releaseStatus="not-evaluated"`、`releaseReportId=null`、`evidenceReport=null`
- **AND** 不把模型标为 release-qualified

#### Scenario: 语言未知

- **WHEN** 登记产物没有显式语言字段
- **THEN** `language=null`
- **AND** 不用仓库名或 schema 推断语言
