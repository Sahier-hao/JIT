# Verification

本目录记录 2026-11-29 `add-multilanguage-jit-validation` 的实际命令、退出码和已知失败。全量后端测试的 `--basetemp` 使用系统临时目录，避免测试生成的收益报告被 `docs/evidence` 扫描器误识别。

## 结果

| 检查 | 结果 | 日志 |
| --- | --- | --- |
| 受影响后端层 | 34 passed，exit 0 | `backend-targeted.log` |
| 后端全量 | 1,193 passed、8 failed、2 errors；失败为既有路径 | `backend-full-suite.log` |
| 前端全量单元测试 | 92 files / 730 tests passed | `frontend-unit.log` |
| 前端类型检查 | exit 0 | `frontend-typecheck.log` |
| 前端 lint | exit 0，保留仓库既有警告 | `frontend-lint.log` |
| 样式/模块检查 | exit 0 | `frontend-styles.log`、`frontend-modules.log` |
| 文档检查 | 16 passed | `frontend-docs-tests.log` |
| 前端生产构建 | exit 0 | `frontend-build.log` |
| OpenAPI 生成类型 | 一致 | `frontend-api-types-check.log` |
| OpenAPI 路由清单 | 157 个导出操作覆盖，人工契约差异保留清单 | `openapi-paths.log` |
| 文档相对链接 | README、AGENTS 和 docs 相对链接通过 | `docs-links.log` |
| OpenSpec | 变更与三份主规格 strict 通过；全量 47 passed、1 failed 为既有 `prediction-explanation` | `openspec-validation.log`、`openspec-main-specs.log`、`openspec-all-validation.log` |
| 多语言浏览器验收 | 匿名文档、搜索、稳定小节、算法库面板、混合语言 PR、桌面/390px 全部通过 | `browser-multilingual.log` |
| 现有文档浏览器验收 | 入口、离线文档、搜索、历史、业务帮助、工作单草稿全部通过 | `browser-docs.log` |

## 后端既有失败

全量后端 8 个失败、2 个错误的集合仍落在本轮未修改的路径：

- `test_end_to_end.py` 的 2 个 fixture setup 错误：测试数据 split 只含单一标签。
- `test_multi_project.py` 的 4 个失败：同一 split/成熟度夹具路径。
- `test_sprint2_unit_core.py` 的 2 个 split 测试：切分器既有契约与测试数据不一致。
- `test_verification_guard.py` 的 2 个失败：本机 `pwsh` 启动 WinError 1920。

前一轮阶段 1 的干净 HEAD 复现日志保留了同类 split 失败；本轮没有新增该路径的代码。`test_catalog_api` 的额外失败已确认由错误的 pytest basetemp 放置位置造成，移动临时目录后单测通过；干净全量结果不再包含该失败。

## 浏览器输入

浏览器验收使用隔离的脱敏夹具：

- 文档页：真实生产构建，匿名上下文，离线 API。
- 算法库：真实 `/api/v1/capabilities/multilanguage` 同构数据，不写入目录库。
- PR：脱敏的三文件 Python/TypeScript/C++ 夹具，提交分 0.820、Python 裸 `except` 候选、TypeScript 行级证据和两个未覆盖语言。
- 截图与 JSON 在 `browser/`；脚本为 `frontend/scripts/multilanguage-acceptance.mjs`。
