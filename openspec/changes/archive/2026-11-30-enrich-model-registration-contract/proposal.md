# Proposal

## Why

模型详情只返回通用运行字段，缺少语言、适用任务、输入契约、发布证据报告和产物哈希。管理员无法从模型登记处判断“这个模型能做什么、产物是哪一个、是否通过发布资格”，只能回看运行目录。研究模型是否可选也没有在详情里形成明确边界。

## What Changes

- 模型详情增加 `language`、`applicableTasks`、`inputContract`、`evidenceReport`、`artifactSha256`、`releaseStatus`、`releaseReportId`。
- `applicableTasks` 从 feature schema 兼容性派生：仓库分析、离线基准或不可用。
- `artifactSha256` 使用登记时已校验的模型文件 SHA-256；`evidenceReport` 指向运行目录中的 `release-report.json`。
- `releaseStatus` 读取已有发布报告；没有报告时为 `not-evaluated`，不伪造资格。
- 不改变模型选择、默认模型、API 路由或既有字段。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `model-catalog`：登记详情必须说明语言、任务、输入契约、产物哈希和发布证据。

## Impact

- 修改 `backend/jit_baseline/ml/catalog.py` 和模型详情测试。
- 只增加响应字段；不迁移数据库、不改变已有模型身份。
