# 分支分析结果隔离验收

应用工作树基于 `3da620fa550f206c86f7805549b214e88d4264cc`，沿用既有数据库结构，无迁移。验收使用隔离 SQLite，复制自 `.cache/jit-upgrade/user-flow-run` 的数据库、产物和数据集；API 与前端分别监听 `127.0.0.1:18788`、`127.0.0.1:18789`，浏览器为 Edge headless。临时数据库和模型包位于忽略的 `.cache`，不进入 Git。

## 双账户页面

固定分支分析 `11983791-9e8c-4562-9143-54da2236dd69` 绑定个人模型 `f48b27f4-0361-47cf-8644-75f6d5d7ebe1`，提交 `4c63a720535736560ec6ff4fe7a55f789dd15fc4`，共 299 条评分行。

| 检查 | 结果 |
| --- | --- |
| 所有者读取固定结果 | 299 行；趋势视图 280 行；数据集与 ZIP 导出 200 |
| 另一账户读取项目 | 分支作业 0 条、趋势来源 0 个；页面显示无可用结果 |
| 另一账户直接访问 | 固定作业、数据集、ZIP 导出、对比、趋势视图与趋势提交均返回 403 `MODEL_FORBIDDEN` |
| 同浏览器切换账户 | 固定地址提示“该模型未对当前账户开放”，299 行不再显示 |
| 管理员开放模型 | 另一账户刷新后固定趋势 200，固定页面恢复 299 行 |
| 管理员撤销开放 | 固定趋势 403，刷新后重新拒绝 |
| 管理员读取个人结果 | 200 |

原始输出见 [browser-results.json](browser-results.json)。

## 自动化复验

- 后端定向：116 项通过，覆盖 `test_pr_request_model_access.py`、`test_project_trends.py`、`test_openapi.py`、`test_openapi_operation_inventory.py`、`test_repository_sync.py`。
- 后端全量：1243 项通过。首次全量在基线提交上暴露 `test_model_sharing_controls_user_visibility_and_requires_admin` 仍发送缺少 `strategy` 的请求：模型授权移到输入校验之后，先返回 422。补齐 `strategy: generic-model` 后，该用例继续校验未开放模型的 403 `MODEL_FORBIDDEN`，全量复跑通过。
- 前端全量：736 项通过（93 个文件）；`npm.cmd run typecheck` 与 `npm.cmd run check:api-types` 通过。并发运行全量时，项目工作区两处显式 5 秒等待先于页面懒加载完成；按套件全局 10 秒上限对齐后全量复跑通过，断言内容未改。
- `openspec validate isolate-branch-analysis-results --strict` 通过。

```powershell
$env:PYTHONUTF8 = '1'
backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider `
  --basetemp=D:/tmp/pytest-jit-isolate-full backend/tests
backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider `
  --basetemp=D:/tmp/pytest-jit-isolate-target backend/tests/test_pr_request_model_access.py `
  backend/tests/test_project_trends.py backend/tests/test_openapi.py `
  backend/tests/test_openapi_operation_inventory.py backend/tests/test_repository_sync.py
Set-Location frontend
npm.cmd run test
npm.cmd run typecheck
npm.cmd run check:api-types
```

浏览器验收先在 `.cache/jit-upgrade/branch-acl-browser` 运行 `serve.py` 启动隔离 API，再用 `JIT_FRONTEND_PORT=18789 JIT_API_PROXY_TARGET=http://127.0.0.1:18788 npm.cmd run dev` 启动前端，最后运行 `node browser.mjs`。脚本使用 `journey-owner`、`journey-other` 两个普通账户和独立的 `isolated-audit-admin` 管理员会话。
