## Why

验收发现三处文档与当前代码不一致：README 仍写数据库第 41 版，实际迁移已到第 57 版；《项目文件索引》指向已删除的清洗对话框；「我的数据」与固定分析的 6 个只读数据路由仍只在 OpenAPI 已知缺口清单中，没有进入人工严格契约。

## What Changes

- README 数据库版本改为当前 `catalog_storage.VERSION` 对应的第 57 版，并说明新库从第 1 版建起、旧库从已记录版本前向迁移、升级前自动备份。
- 把 `GET /api/v1/user/datasets`、`GET /api/v1/user/datasets/{version}`、`GET /api/v1/user/datasets/{version}/rows`、`GET /api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset`、`.../dataset/szz`、`.../dataset/export/{format}` 补进 `docs/api/openapi.yaml`，定义 `UserDataset`、`UserDatasetList`、`UserDatasetRows` 与 `ProjectAnalysisDataset` 响应结构，并从已知缺口清单移除。
- 重新生成 `docs/api/openapi.generated.yaml` 与前端 API 类型；同步 OpenAPI 操作总数、业务操作数与集成案例总数。
- 修复《项目文件索引》中的死链，改为当前清洗、导入、质量与 SZZ 文件。
- 增加契约测试：静态断言新操作与响应结构；用一次性数据集实际调用列表、详情、明细和固定分析数据集接口，按 OpenAPI schema 校验真实响应。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `product-documentation` 增加文档版本、相对链接与用户/项目数据路由契约必须与代码一致的要求。

## Impact

只涉及文档、人工与生成契约、前端生成类型、集成案例清单和契约测试；不改变接口行为、数据库迁移、模型、权限或正式数据。已知缺口清单中其余历史操作保持原状。
