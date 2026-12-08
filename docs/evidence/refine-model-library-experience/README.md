# 我的模型双栏改造证据（issue #125）

## 改动

- “我的模型”改为左侧分组列表、右侧详情，窄屏纵向排列。
- 保留“我的”“研究”“开放”三组和数量，增加搜索。
- 详情展示用途、方法、参数、覆盖语言、任务、解释方式、生命周期和评价状态。
- 保留查看完整详情、去 PR 使用、v2 重训和打开训练数据。

## 改前 / 改后

- 改前：issue #125 截图 <https://github.com/Sahier-hao/JIT/issues/125>。
- 改后：`screenshots/models-desktop.png`、`screenshots/models-narrow.png`。

## 验证

- `npx playwright test --project=issues-acceptance --grep "model library"`：通过（`issues-acceptance` 项目 5 passed / 1.8m）。
- `npx vitest run src/features/models/pages/MyModelsPage.test.tsx src/app/userWorkspace.test.tsx`：18 passed。
- 首个非空分组自动选中，长名称截断，390px 无页面级横向滚动。
- 共享模型不显示打开训练数据动作；评价状态按选中模型读取。
