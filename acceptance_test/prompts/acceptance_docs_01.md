# 提示词：文档、部署与 API 契约验收检查

## 基本信息

- 使用工具：Claude Code
- 使用日期：2026-12-10
- 关联文件：`acceptance_test/scripts/verify_docs_commands.py`、`acceptance_test/scripts/inventory_deliverables.py`、`acceptance_test/execution_records/docs/`

## 提示词原文

角色：部署人员与新用户，按文档实际做一次关键操作并盘点交付物。

背景：README 提供 `catalog-init`、`serve` 与 `scripts/dev.cmd` 启动方式；文档目录在 `docs/README.md`；OpenAPI 在 `docs/api/openapi.yaml`，已知缺口在 `docs/api/openapi-undocumented.txt`；课程要求单元、集成、系统、验收四类交付物。

任务：

1. 在 `backend/.cache` 下的独立目录实际执行 `catalog-init`，记录退出码、数据库版本、内置模型包与当前 schema 包状态。
2. 启动 `serve` 到独立端口，访问 `/api/health`，记录响应；不停止或占用默认开发服务。
3. 核对 README 的数据库迁移版本声明与代码 `VERSION` 是否一致。
4. 核对 `scripts/dev.cmd`/`dev.py` 是否包含前后端启动命令。
5. 运行 `check_docs_links.py` 与 `check_openapi_paths.py`，记录退出码和具体缺口。
6. 盘点四类测试交付物：单元测试代码/覆盖率/说明/提示词；集成用例/报告/联调/提示词；系统计划/用例/执行记录/Bug 清单/性能报告/SonarQube/ZAP/总结/提示词；验收方案/用例/执行记录/缺陷遗留/总结/提示词。输出存在/缺失与责任席位提示。
7. 只记录真实结果，不补造缺失文件；不修改产品代码或文档来“修复”检查。

输出：部署命令核对 JSON、文档链接检查 JSON、OpenAPI 路径检查 JSON、交付物盘点 JSON。

## 大模型输出摘要

- 部署命令：CLI 帮助、`catalog-init`（版本 51、内置 8 模型包完成）、`serve` 健康检查、一键开发脚本均通过；README 迁移版本“第 41 版”与代码 51 不一致（DOC-001）。
- 文档链接：1 处死链（DOC-003）。
- OpenAPI：2 条真实路由未进契约或已知缺口清单（DOC-002）。
- 交付物：单元 5/5、集成 4/4、系统 6/10、验收 1/6；缺 9 项（DOC-004）。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-22）
- 修改内容：已逐条核对无实质逻辑修改，确认采纳（审核人：荀浩，2026-12-22）
- 备注：文档修复由组员安排；AI 不直接改 README/OpenAPI 以规避“测试通过”的假象。
