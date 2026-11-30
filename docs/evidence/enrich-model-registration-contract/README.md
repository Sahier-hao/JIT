# 模型登记契约补全

本目录对应 OpenSpec 变更 `enrich-model-registration-contract`。

## 修改

模型详情新增字段，全部来自已校验产物或已有发布报告：

| 字段 | 来源 |
| --- | --- |
| `language` | payload 的显式 `language`；没有时为 null，不猜测 |
| `applicableTasks` | feature schema 兼容性：`repository-analysis` 或 `offline-benchmark` |
| `inputContract` | feature schema、JSON 预测支持和阈值 |
| `artifactSha256` | 登记时校验的模型文件 SHA-256（payload `sha256`） |
| `releaseStatus` | `release-report.json` 的 status；没有时为 `not-evaluated` |
| `releaseReportId` | 发布报告 ID；没有时为 null |
| `evidenceReport` | `release-report.json`；没有时为 null |

不改变模型选择、默认模型、路由或既有字段。

## 验证

- 模型详情测试：3 passed，覆盖普通模型、无发布报告、发布报告存在和已保存目录读取。
- `test_catalog_api.py` + `test_model_packages.py` 全量：49 passed。

## 文件

- `verification/tests.log`、`tests.exit`
