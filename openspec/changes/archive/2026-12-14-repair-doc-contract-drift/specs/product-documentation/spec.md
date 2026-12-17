## ADDED Requirements

### Requirement: PD-18 文档版本、链接与数据路由契约一致性

README SHALL 以 `backend/jit_baseline/storage/catalog_storage.py` 的当前迁移版本声明数据库版本，并 MUST 说明新库建库起点、旧库前向迁移方式与升级前备份行为。文档中的仓库内相对链接 MUST 指向当前存在的文件或目录。

人工 OpenAPI 契约 SHALL 收录当前产品文档描述、前端已使用的用户数据列表、版本详情、数据明细，以及固定分析的数据集、SZZ 流程与导出操作。生成 OpenAPI、前端 API 类型与集成案例清单 MUST 由该人工契约重新生成并保持一致；真实响应 MUST 符合声明的响应结构。尚未收录的历史操作 MUST 保留在已知缺口清单中，MUST NOT 用宽泛 schema 冒充严格契约。

#### Scenario: 读取数据库版本

- **WHEN** 开发者阅读 README 的当前默认口径
- **THEN** 数据库版本与 `catalog_storage.VERSION` 一致
- **AND** 能读到新库从第 1 版建起、旧库从已记录版本前向迁移、升级前自动备份

#### Scenario: 检查文档链接

- **WHEN** 维护者运行 `python backend/scripts/check_docs_links.py`
- **THEN** README、AGENTS 与当前 docs 的相对链接均可解析
- **AND** 索引不再指向已删除的组件

#### Scenario: 校验用户数据路由契约

- **WHEN** 已登录用户读取本人数据列表、版本详情或数据明细
- **THEN** 真实响应符合 `docs/api/openapi.yaml` 中对应操作声明的结构
- **AND** 分页上限与版本可见性保持服务端原有行为

#### Scenario: 校验固定分析数据路由契约

- **WHEN** 用户读取固定成功分析引用的数据集、SZZ 流程或导出文件
- **THEN** 响应符合人工契约，且不包含本机路径
- **AND** 生成契约、前端类型与集成案例计数与人工契约一致

#### Scenario: 查看已知缺口

- **WHEN** 维护者运行 `python backend/scripts/check_openapi_paths.py`
- **THEN** 代码路由全部在人工契约或已知缺口清单中
- **AND** 清单只保留本次范围之外的操作
