# 算法库布局修复证据（issue #130）

## 根因

外层网格使用 `lg:min-h-[100dvh]` 和 `lg:-mb-14`，左侧 sticky 只设置 `top-4`。固定顶栏高 56px，滚动时详情顶部被顶栏覆盖，负下边距又让后续区域滑到 sticky 列表下方。

## 修复

- 移除负下边距和整屏最小高度。
- 左侧 sticky 改为 `top-20`（5rem）和 `h-[calc(100dvh-6rem)]`。
- 参数区域使用 `scroll-mt-24`。

## 改前 / 改后

- 改前：issue #130 截图 <https://github.com/Sahier-hao/JIT/issues/130>。
- 改后：`screenshots/algorithms-wide.png`、`screenshots/algorithms-narrow.png`。

## 验证

- `npx playwright test --project=issues-acceptance --grep "algorithm library"`：通过（`issues-acceptance` 项目 5 passed / 1.8m）。
- 2253×1358 下详情顶部不低于顶栏底部；滚动到页尾后“以此方法训练”和已登记研究模型仍可用。
- 390×844 下无页面级横向滚动；typecheck、lint、styles、build 通过。
