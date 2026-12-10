# 审查工作单服务端持久化证据

日期：2026-12-09。分支：`feat/review-work-server-persistence`。OpenSpec：`persist-review-work-server-side`。

## 结论

- 工作单、问题草稿、新旧轮次、阅读进度和关注状态按登录账户保存到服务端；同一账户跨浏览器读取同一份工作单。
- 保存使用服务端修订号做乐观并发；过期保存返回 409，界面展示本机与服务端两边内容，由用户选择保留哪一份。
- 断网时本地保存并保留待同步队列，恢复网络后自动推送；本机 `离线笔记` 已实测同步到服务端。
- 站内提醒已读按账户写入服务端；本地乐观缓存与服务端集合合并。
- 旧全局工作单仍需显式导入；导入接口跳过已存在工作单，不覆盖较新修订。

## 验证命令与真实结果

```bash
# 后端全量
backend/.venv/Scripts/python.exe -m pytest -q --basetemp=D:/tmp/pytest-jit
1 failed, 1329 passed, 4 warnings in 1089.98s (0:18:09)
# 唯一失败为既有 SZZ 路由覆盖用例，已在干净 origin/main 复现；见 pytest-full.txt

# 针对性：账号隔离、修订冲突、导入、提醒已读、迁移与 OpenAPI
backend/.venv/Scripts/python.exe -m pytest tests/test_review_works.py   tests/test_catalog_storage.py   tests/test_model_policy.py::test_upgrade_from_v7_preserves_models_and_history_and_sets_initial_default   tests/test_openapi.py tests/test_openapi_operation_inventory.py -q
54 passed

# 前端类型检查与构建
cd frontend && npm run typecheck && npm run build
exit 0

# 前端审查工作台、同步、冲突与通知
npx vitest run src/features/reviews src/features/projects/components/ProjectActivity.test.tsx
Test Files 13 passed (13), Tests 50 passed (50)

# 真实浏览器全量：账户隔离、跨版本证据、跨浏览器同步、旧数据导入
JIT_VITE_BYPASS_LOCK=1 JIT_REGRESSION_API_PORT=18862 JIT_REGRESSION_WEB_PORT=18863   npx playwright test --config playwright.regression-pr.config.ts --project=pr-account
4 passed (1.5m)
```

迁移 052 在旧库副本（version 51，model 17、预测批次 19,802）上执行：

```text
version 52
review_work、review_reminder_read 创建
review_work_user 索引创建
重复执行 exit 0，version 仍为 52，既有数据不变
```

完整输出见 `migration-052.txt`。

## 界面证据

- `cross-browser-sync.png`：第二个浏览器上下文用同一账户登录后读取到 `跨设备笔记`，工作单与服务端一致。
- `offline-sync.png`：断网编辑 `离线笔记` 后恢复网络时的同步状态；本机文本仍在个人笔记中，服务端已通过后续轮询确认收到该文本。该轮同时出现了并发保存的冲突提示，界面保留两边内容。
- `conflict-choice.png`：两个浏览器先后保存后展示「本机草稿 · 第一浏览器更新」与「服务端版本 · 第二浏览器更新」，并提供「保留本机并覆盖服务端」「使用服务端版本」。
- `import-prompt.png`：检测到本机旧工作单，展示目标账户、条目与「已有工作单，0 处差异」预览，等待确认。
- `import-complete.png`：确认后显示「已导入 1 个工作单；服务端新建 0、已存在 1；原旧数据保留在浏览器中」。
- `import-rejected.png`：旧数据格式无效时显示「工作单备份格式无效。原数据未修改。」，不写入任何内容。

## API 可见输出

`api-transcript.txt` 为临时数据库、两个测试账户的真实响应摘要：

- A 保存修订 1、2 成功；以修订 1 再保存返回 409 `REVIEW_WORK_CONFLICT`，服务端保持修订 2。
- B 初次读取为空列表，不能看到 A 的工作单。
- B 显式导入后得到自己的修订 1；A 重新登录仍看到自己的修订 2 内容。
- B 标记提醒已读后只有 B 读取到该已读项；A 的提醒已读列表为空。

## 覆盖的验收项

| 验收项 | 证据 |
|---|---|
| 两个浏览器上下文同账号状态一致 | `cross-browser-sync.png`；Playwright 旅程 |
| 切换账号不串数据 | 后端 `test_work_is_scoped_to_the_authenticated_account`；既有账户旅程用例 |
| 断网编辑后恢复同步 | Playwright 断网旅程 + 服务端轮询 `离线笔记`；`offline-sync.png` |
| 旧本地数据显式导入 | 后端 `test_import_is_explicit_and_never_overwrites`；`import-prompt.png`、`import-complete.png`、`import-rejected.png` |
| 乐观并发与冲突选择 | 后端过期修订 409；`reviewSync.test.ts`；`conflict-choice.png` |

## 未解决项

- 迁移编号为 052（接在阶段 2 的 051 之后）；已在旧库副本上验证前向迁移与重复执行幂等。
- 工作单载荷上限 2 MiB；超过时返回 413，本地副本保留。
- `docs/当前产品.md`、`docs/PR审查使用指南.md`、`docs/产品需求文档.md`、`docs/项目代码导读.md` 已删除“仅保存在当前浏览器”的过时描述。
