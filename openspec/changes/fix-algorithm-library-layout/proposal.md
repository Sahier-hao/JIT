## Why

issue #130 的截图显示“算法库”在约 2253×1358 的窗口下，左侧方法列表与右侧详情发生堆叠：详情顶部被固定顶栏遮住，页面尾部的方法列表又覆盖后续“模型与入口”区域。根因是内容网格使用 `lg:min-h-[100dvh]` 和负下边距，同时侧栏 sticky 偏移只设为 `top-4`，没有为 56px 顶栏留出空间。

## What Changes

- 移除算法库网格的负下边距和整屏最小高度，让内容按正常文档流伸展。
- 把左侧 sticky 偏移改为顶栏高度加间距，并限制可用高度，使列表在自身容器内滚动。
- 为深链接参数区域增加与顶栏匹配的滚动外边距。
- 保持经典/深度分类、方法结构图、不可用原因、方法链接、“以此方法训练”和多语言证据。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `interface-presentation`：增加算法库双栏布局、sticky 偏移和内容不重叠要求。

## Impact

- 影响 `frontend/src/features/training/pages/AlgorithmLibraryPage.tsx`。
- 不改变算法目录接口、训练入口或方法证据。
