# 用户导航改造证据（issue #126）

## 改动

- 侧栏收敛为“审查”“数据”“模型”“评估与预测”四组。
- 移除“缺陷预测”和“模型评估”的重复 Gauge 图标，分别使用 `ScanSearch` 与 `ChartNoAxesCombined`。
- 当前页使用强调色、浅色底、左侧强调条和 `aria-current="page"`。
- 复用 #135 的卡片式侧栏、分组标题分隔线和最近项目首字母字形。

## 改前 / 改后

- 改前：issue #126 截图 <https://github.com/Sahier-hao/JIT/issues/126>。
- 改后：`screenshots/navigation-desktop.png`、`screenshots/navigation-narrow.png`。

## 验证

- `npx playwright test --project=issues-acceptance --grep "navigation keeps"`：通过（`issues-acceptance` 项目 5 passed / 1.8m）。
- 覆盖桌面四组、唯一图标、窄屏弹出导航、`#/my-models` 与 `#/notifications` 深链接、前进后退和活动项。
- 图标名称记录：`navigation-icons.json`。
- 前端 `typecheck`、`lint`、`check:styles`、`check:modules` 和构建通过。
