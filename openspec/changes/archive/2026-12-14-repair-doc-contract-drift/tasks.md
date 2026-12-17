## 1. 文档修正

- [x] 1.1 README 数据库版本改为第 57 版并写明迁移起点、前向升级与升级前备份。
- [x] 1.2 修复《项目文件索引》个人数据集段落的死链，改为当前清洗、导入、质量与 SZZ 文件。

## 2. OpenAPI 契约补录

- [x] 2.1 在 `docs/api/openapi.yaml` 增加用户数据列表、详情、明细与固定分析数据集、SZZ、导出 6 个操作及响应 schema。
- [x] 2.2 从 `docs/api/openapi-undocumented.txt` 移除已补录操作，运行 `check_openapi_paths.py` 确认无缺失、无过期清单项。
- [x] 2.3 重新生成 `docs/api/openapi.generated.yaml` 与前端 API 类型，更新操作计数和集成案例清单。

## 3. 验证与证据

- [x] 3.1 新增契约测试：静态断言新操作与 schema；用一次性数据集实际校验用户数据列表、详情、明细和固定分析数据集的真实响应。
- [x] 3.2 运行受影响后端测试、集成案例清单测试、OpenAPI 检查、文档链接检查、前端类型检查与构建，记录真实输出。
- [x] 3.3 在 `docs/evidence/repair-doc-contract-drift/` 保存修复前后命令输出与验证结果。

## 4. 归档与交付

- [x] 4.1 运行 `openspec validate --strict`，归档变更并同步主规格。
- [x] 4.2 提交、推送分支并创建独立 PR，描述附证据链接、验证命令与真实结果；不合并、不代签。

## Workflow follow-up

- 其余 48 个已知缺口保留在 `docs/api/openapi-undocumented.txt`，后续按能力逐项补严格 schema。
- 本机后端服务需由用户重启以加载当前代码；本变更不停止任何运行中的服务。
