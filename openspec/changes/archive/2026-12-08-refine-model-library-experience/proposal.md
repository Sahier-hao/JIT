## Why

issue #125 显示“我的模型”页面把每个模型堆成整宽卡片，模型多时需要长距离滚动，用途、版本、生命周期和评价状态混在卡片内，浏览与选中体验弱于“我的数据”。用户希望复用“我的数据”的列表加详情结构。

## What Changes

- 将“我的模型”改为左侧分组列表、右侧详情的双栏结构，窄屏纵向重排。
- 保留“我的”“研究”“开放”三组，显示数量并支持搜索。
- 列表显示模型名、方法、特征口径、状态和生命周期；详情显示用途、方法、参数、覆盖语言、任务、解释方式、生命周期、共享状态和评价状态。
- 保留“查看完整详情”“去 PR 使用”“用 v2 口径重训”“打开训练数据”等既有动作。
- 账号只有一组、多组、空列表、加载失败和长模型名均有明确状态。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `model-catalog`：增加用户模型库的分组浏览、详情与评价状态展示要求。

## Impact

- 影响 `frontend/src/features/models/pages/MyModelsPage.tsx` 及其测试、`frontend/src/app/userWorkspace.test.tsx`。
- 不改变模型接口、权限、模型选择器或训练流程。
