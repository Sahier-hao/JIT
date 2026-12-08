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
# 后端：账号隔离、修订冲突、导入、提醒已读、非法载荷
backend/.venv/Scripts/python.exe -m pytest tests/test_review_works.py -q
8 passed

# OpenAPI 契约与操作计数
backend/.venv/Scripts/python.exe -m pytest tests/test_openapi.py tests/test_openapi_operation_inventory.py -q
32 passed

# 前端类型检查
cd frontend && npm run typecheck
exit 0

# 前端审查工作台、同步、冲突与通知
npx vitest run src/features/reviews src/features/projects/components/ProjectActivity.test.tsx
Test Files 13 passed (13), Tests 50 passed (50)

# 真实浏览器：同账号跨浏览器、断网恢复、冲突选择、账户隔离
npx playwright test --config playwright.regression-pr.config.ts --project=pr-account --grep "同账号跨浏览器"
1 passed (55.9s)
```

## 界面证据

- `cross-browser-sync.png`：第二个浏览器上下文用同一账户登录后读取到 `跨设备笔记`，工作单与服务端一致。
- `offline-restore-conflict.png`：断网编辑 `离线笔记` 后恢复网络时的同步状态；本机文本仍在个人笔记中，服务端已通过后续轮询确认收到该文本。该轮同时出现了并发保存的冲突提示，界面保留两边内容。
- `conflict-choice.png`：两个浏览器先后保存后展示「本机草稿 · 第一浏览器更新」与「服务端版本 · 第二浏览器更新」，并提供「保留本机并覆盖服务端」「使用服务端版本」。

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
| 断网编辑后恢复同步 | Playwright 断网旅程 + 服务端轮询 `离线笔记`；`offline-restore-conflict.png` |
| 旧本地数据显式导入 | 后端 `test_import_is_explicit_and_never_overwrites`；`PersonalWorks` 导入入口仍要求预览确认 |
| 乐观并发与冲突选择 | 后端过期修订 409；`reviewSync.test.ts`；`conflict-choice.png` |

## 未解决项

- 旧本地数据的导入截图未单独采集；导入链路由后端测试和既有导入组件覆盖，界面入口沿用「导入本机旧工作单」预览确认。
- 迁移编号为 052（接在阶段 2 的 051 之后）；已在旧库副本上验证前向迁移与重复执行幂等。
- 工作单载荷上限 2 MiB；超过时返回 413，本地副本保留。
