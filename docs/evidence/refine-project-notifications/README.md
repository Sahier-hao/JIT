# 站内提醒重构证据（issue #127）

## 改动

- 事件类型增加图标、色调和简称；PR、分支、分析成功与分析失败可直接区分。
- 顶栏最近提醒显示最近 5 条，包含类型、时间、标题、摘要和未读状态。
- 全量页按日期分组，保留分页、刷新、本页已读和单条已读。
- 模型与固定版本只显示短标识，长文本换行，窄屏操作区下移。

## 改前 / 改后

- 改前：issue #127 截图 <https://github.com/Sahier-hao/JIT/issues/127>。
- 改后：`screenshots/notifications-desktop.png`、`screenshots/notifications-popover.png`、`screenshots/notifications-narrow.png`。

## 验证

- `npx vitest run src/features/projects/components/ProjectActivity.test.tsx`：4 passed。
- `npx playwright test --project=issues-acceptance --grep "notifications keep"`：通过（`issues-acceptance` 项目 5 passed / 1.8m）。
- 单条已读写入 `jit:project-events:read:v1`，刷新后保留；顶栏与全量页共用同一映射和跳转。
