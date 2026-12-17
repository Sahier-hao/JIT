## Context

`backend/jit_baseline/storage/catalog_storage.py` 以 `VERSION = MIGRATIONS[-1][0]` 声明当前数据库版本，迁移列表已到 `057_user_deepseek_ai_review.sql`；README 仍写第 41 版。`docs/项目文件索引.md` 保留已删除的 `DatasetCurationDialog.tsx`。`docs/api/openapi-undocumented.txt` 有 54 个已知缺口，其中「我的数据」列表、详情与明细，以及固定分析数据集、导出和 SZZ 流程路由属于当前产品文档明确描述、前端已使用的只读能力。

人工 OpenAPI 是严格响应契约，生成契约与前端类型都由它派生；集成案例清单按人工契约动态生成，测试会校验操作数、业务操作数与案例数。数据库初始化对旧库按 `schema_migration` 记录顺序前向迁移，并在升级前复制备份。

## Goals / Non-Goals

**Goals**

- README 的数据版本、迁移起点与备份行为与当前实现一致。
- 当前产品文档描述的用户与项目数据只读路由进入严格契约，并有真实响应校验。
- 相对文档链接全部可解析，索引列出当前文件而不是已删除文件。
- 生成契约、前端类型和集成案例计数与人工契约一致。

**Non-Goals**

- 不补录已知缺口清单中的其余历史或管理端操作。
- 不改变任何接口行为、权限、数据库结构、模型或正式数据。
- 不重写历史证据或已合并变更的文档。

## Decisions

### 1. 数据库版本以 `catalog_storage.VERSION` 为准

README 写第 57 版及 `057_user_deepseek_ai_review.sql`，并说明新库从第 1 版按序建到当前版本、旧库从 `schema_migration` 记录版本起前向补齐、`catalog-init` 升级前自动留存独立备份。该描述直接对应 `initialize()` 与 `_backup_before_upgrade()`，不手写迁移清单。

### 2. 只补录与当前用户可见数据流程直接相关的 6 个操作

选择标准是「当前产品文档明确描述且前端已消费的只读数据路由」：本人与共享数据列表、版本详情、数据明细、固定分析数据集、其 SZZ 流程与导出。其余 48 个已知缺口（账户注册登录、导入任务、训练、管理端清洗等）不在本次范围，继续保留在清单中，避免用宽泛 schema 冒充严格契约。

新增 `UserDataset`、`UserDatasetList`、`UserDatasetRows`、`ProjectAnalysisDataset`；SZZ 复用既有 `DatasetSzzFlow`；导出声明 ZIP 与 XLSX 两种二进制响应。嵌套的来源、质量、标签观察与清洗结构按实际可空性声明，不补造字段。

### 3. 重新生成派生文件并加契约测试

运行 `export_openapi.py`、`npm run types:api` 与集成案例生成器，更新 `docs/api/openapi.generated.yaml`、`frontend/src/lib/api-generated/` 与 `integration_test/cases/api-cases.json`。新增测试同时检查静态结构和真实响应：使用一次性目录库注册数据集后调用用户数据接口，使用固定分析夹具调用项目数据集与 SZZ 接口，按 `components` 组合校验。

### 4. 索引死链以当前文件替换

删除 `DatasetCurationDialog.tsx` 行，改为当前清洗编辑器、预览、步骤、结果栏和导入状态文件，并补齐质量、SZZ、清洗契约等已存在模块。

## Risks / Trade-offs

- [响应结构后续变化未同步契约] → 新增真实响应 schema 测试；其他操作仍由既有契约测试覆盖。
- [新 schema 对可空字段判断错误] → 用列表、详情、明细和项目数据夹具实际调用校验；字段按服务端显式返回集合声明。
- [操作数变化影响集成案例清单] → 用生成器重建清单并运行集成交付测试，保留历史证据不动。
- [剩余已知缺口仍未进入严格契约] → 在 PR 与证据中写明剩余数量与范围，不宣称已全部补齐。

## Migration Plan

无数据库迁移。更新 README、人工/生成契约、前端生成类型、集成案例清单、文件索引与测试；回滚时回退这些文件即可。
