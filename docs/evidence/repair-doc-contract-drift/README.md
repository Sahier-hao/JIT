# 文档漂移与 OpenAPI 缺口修复证据

验证日期：2026-12-14。基线 `4153caf6`，分支 `docs-q4-doc-001-003`。

## 1. 修复前后

| 项目 | 修复前 | 修复后 |
| --- | --- | --- |
| README 数据库版本 | 第 41 版（`041_dataset_sharing.sql`） | 第 57 版（`057_user_deepseek_ai_review.sql`），并写明建库起点、前向迁移与升级前备份 |
| 文档相对链接 | 1 处死链：`docs/项目文件索引.md` 指向已删除的 `DatasetCurationDialog.tsx` | 0 处，检查通过 |
| 人工 OpenAPI 操作 | 145（业务 141） | 151（业务 147） |
| 已知缺口清单 | 54 项 | 48 项 |
| 用户/项目数据路由契约 | 6 个操作仅在缺口清单 | 6 个操作进入人工契约，含真实响应 schema |
| 生成契约与前端类型 | 旧计数 | 与人工契约一致，集成案例 906 个 |

修复前文档链接输出见 [docs-links-before.txt](commands/docs-links-before.txt)；修复前 OpenAPI 检查输出与缺口计数见 [openapi-before.txt](commands/openapi-before.txt)。

## 2. 修复后检查

- `python backend/scripts/check_openapi_paths.py`：通过，代码 199 个操作均在人工契约或已知缺口清单中。输出见 [openapi-after.txt](commands/openapi-after.txt)。
- `python backend/scripts/check_docs_links.py`：通过。输出见 [docs-links-after.txt](commands/docs-links-after.txt)。
- `python backend/scripts/openapi_operation_inventory.py`：151 个操作，其中 147 个业务操作、4 个 admin 认证操作。输出见 [inventory-after.txt](commands/inventory-after.txt)。

## 3. 契约与测试

新增的 6 个操作：

- `GET /api/v1/user/datasets`
- `GET /api/v1/user/datasets/{version}`
- `GET /api/v1/user/datasets/{version}/rows`
- `GET /api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset`
- `GET /api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset/szz`
- `GET /api/v1/repositories/{repositoryId}/analyses/{syncId}/dataset/export/{format}`

新增 `UserDataset`、`UserDatasetList`、`UserDatasetRows`、`ProjectAnalysisDataset`；SZZ 复用 `DatasetSzzFlow`。契约测试同时检查静态操作定义和真实响应：用一次性目录库导入两个数据版本后校验列表、详情、明细；用固定分析夹具校验项目数据集和 SZZ 响应。

后端受影响测试：

```text
40 passed, 2 warnings in 69.20s
```

输出见 [backend-tests.txt](commands/backend-tests.txt)。

前端：

```text
Test Files  107 passed (107)
Tests       827 passed (827)
OpenAPI 生成类型与 docs/api/openapi.yaml 一致。
typecheck、lint、build 通过
```

输出见 [frontend-suite.txt](commands/frontend-suite.txt)。

说明：`backend/tests/test_openapi.py` 中依赖 `backend/data/openstack/openstack.csv` 的 11 个既有用例在当前新工作区报 `SOURCE_UNAVAILABLE`，原因是该大文件被 `.gitignore` 排除、没有复制到新工作区；新增契约测试不依赖该文件并已通过。

## 4. OpenSpec

```text
Change 'repair-doc-contract-drift' is valid
```

变更位于 `openspec/changes/repair-doc-contract-drift/`，归档后同步 `product-documentation` 主规格。

## 5. 已知缺口范围

本次只补录当前产品文档明确描述、前端已使用的用户与项目数据只读路由。其余 48 个历史或管理端操作继续保留在 `docs/api/openapi-undocumented.txt`，没有用宽泛 schema 冒充严格契约。

## 6. 旧工作区清理

逐个核对九个旧工作区的 HEAD、PR 状态、上游、未提交改动和进程占用。九个工作区均已合入或确认内容进入 `main`，跟踪文件干净，没有进程使用；分支全部保留。

| HEAD | 分支 | 合入依据 | 产物归档 | 结果 |
| --- | --- | --- | --- | --- |
| `dd2ca36b` | `codex/multi-method-explanations-ui` | PR #79 已合并，HEAD 是 `origin/main` 祖先 | 无忽略产物 | 已移除 |
| `e01c2d6a` | `feat/consolidate-jit-platform-upgrade` | PR #122 已合并，HEAD 是 `origin/main` 祖先 | 3 个文件，4,454,173 字节 | 已移除 |
| `589a779e` | `feat/research-model-lifecycle` | PR #133 已合并，HEAD 是 `origin/main` 祖先 | 6 个文件，4,464,304 字节 | 已移除 |
| `a680cb06` | `feat/issues-125-131-closeout` | PR #139 已合并，HEAD 是 `origin/main` 祖先 | 2,725 个文件，2,130,808,457 字节 | 已移除；`git worktree remove` 因长路径失败后清理已注销残留目录 |
| `b80971db` | `test/sprint3-performance` | PR #140 已合并，HEAD 是 `origin/main` 祖先 | 1 个文件，1,063 字节 | 已移除 |
| `d5e17010` | `feat/szz-label-flow-visualization` | PR #138 关闭，说明内容并入已合并的 #139；SZZ 路由与主规格已在 `main` | 无忽略产物 | 已移除 |
| `5f9b3ba7` | `feat/issues-ui-navigation-and-lists` | PR #137 关闭，说明内容并入已合并的 #139 | 无忽略产物 | 已移除 |
| `1efe736b` | `fix/xai-ide-line-evidence-closeout` | PR #136 关闭，说明内容并入已合并的 #139 | 无忽略产物 | 已移除 |
| `0dfaf6b7` | `codex/pr-review-delivery` | PR #83 已合并，HEAD 是 `origin/main` 祖先 | 25 个文件，8,374,476 字节 | 已移除 |

归档按 `~/.t3/jit-worktree-archives/<分支>-<短哈希>/` 保存，每个目录含 `archive-manifest.json`，逐文件记录大小与 SHA-256；已重新计算并核对全部条目，坏项为 0。`node_modules`、`.venv` 链接、`__pycache__`、`.pytest_cache` 和 `frontend/dist` 属于可重建缓存，不归档。主工作区、Q1/Q3 工作区、运行中的服务和正式库未改动。
