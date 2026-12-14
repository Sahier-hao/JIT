## ADDED Requirements

### Requirement: PD-19 全部代码操作进入人工严格 OpenAPI 契约

人工 OpenAPI 契约 SHALL 收录全部 199 个代码操作（195 个业务操作与 4 个管理员认证操作），每个操作 MUST 声明权限会话、参数、请求体、成功响应、错误状态与必要的下载或会话响应头。已知缺口清单 MUST 为空，检查脚本 MUST NOT 通过放宽匹配、跳过操作或空壳 schema 规避缺口。

#### Scenario: 检查全部代码路由进入严格契约

- **WHEN** 维护者运行 `python backend/scripts/check_openapi_paths.py`
- **THEN** 检查通过且代码 199 个操作全部出现在人工契约中
- **AND** `docs/api/openapi-undocumented.txt` 不含任何待补录操作

#### Scenario: 校验权限、错误与下载契约

- **WHEN** 用户或管理员调用剩余活跃路由的未登录、越权、非法参数、状态冲突与下载场景
- **THEN** 人工契约声明对应的用户或管理员会话、错误状态码与 `SharedError` 结构
- **AND** 二进制下载声明媒体类型与 `Content-Disposition`，会话响应声明 HttpOnly 会话 cookie

#### Scenario: 校验派生契约与计数同步

- **WHEN** 维护者检查生成契约、前端 API 类型、集成案例清单与操作计数
- **THEN** `docs/api/openapi.generated.yaml`、前端生成类型与 `integration_test/cases/api-cases.json` 与人工契约一致
- **AND** 操作清单为 199 个操作、195 个业务操作、4 个管理员认证操作，集成案例为 1194 个

### Requirement: PD-20 真实响应契约验证与人工签署边界

真实响应契约测试 MUST 使用一次性数据库、临时数据集目录与受控替身调用实际 HTTP 路由，按人工契约校验新增操作的成功响应、错误信封、请求标识与二进制下载。机器测试与证据 MUST NOT 替代集成测试的真人复核签署。

#### Scenario: 校验活跃路由真实响应

- **WHEN** 契约测试在一次性环境中调用登录、会话、个人资料、模型列表、数据导入/清洗/导出、数据集构建、训练实验与任务、仓库管理、行级研究与 PR 静态规则路由
- **THEN** 每个真实响应符合人工契约声明的成功或错误 schema
- **AND** 错误响应包含与 `X-Request-Id` 一致的 `requestId`，下载响应包含声明的媒体类型与附件文件名

#### Scenario: 保留人工复核边界

- **WHEN** 自动化测试与证据生成完成
- **THEN** 集成测试报告继续区分机器检查通过与人工复核完成
- **AND** 自动化流程不填写审核人、不伪造签署，也不合并未获真人签署的变更
