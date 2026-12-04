## Why

系统的方法、数据和评价口径来自多篇 JIT 论文，但原文链接、复现状态和使用边界目前分散在复现说明、多语言证据与作者复现目录中。用户和维护者难以在一个稳定位置回答「这个系统参考了哪些论文、分别用在哪里、哪些只是离线复现」。

## What Changes

- 新增公开文档《参考论文与来源》（`#/docs/references`），按提交级方法、数据与标签、语义模型与特征、评价口径、延伸阅读分组。
- 每篇论文给出完整题名、作者、出处、DOI 或 arXiv 链接，并说明本项目实际参考点和当前边界。
- 明确区分「直接进入当前链路」「离线复现」「背景与延伸」三种关系；论文被列出不等于对应模型已登记或可选。
- 算法库页头增加「论文与来源」入口，直达该文章的提交级方法小节。
- 更新文档发布清单、文档搜索同义词、单元测试、当前产品说明和相关阅读链接。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `product-documentation`: 新增公开参考论文文章的要求，覆盖文章位置、引用信息、使用边界、算法库入口和搜索可达性。

## Impact

- 前端：`frontend/content/docs/articles/references.md`、`frontend/src/features/docs/catalog.ts`、`frontend/src/features/docs/docsContent.ts`、`frontend/src/features/training/pages/AlgorithmLibraryPage.tsx` 及相关测试。
- 文档：`docs/当前产品.md` 的公开文档说明。
- 不修改后端接口、模型选择、默认模型或任何论文复现产物。
