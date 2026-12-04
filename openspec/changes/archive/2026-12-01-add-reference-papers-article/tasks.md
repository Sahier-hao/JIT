# Tasks

## 1. 参考论文文章

- [x] 1.1 新增 `frontend/content/docs/articles/references.md`，按提交级方法、数据与标签、语义模型与特征、评价口径、延伸阅读分组，逐篇写完整引用、原文链接、本项目参考点和当前边界；用 `npm run check:docs` 验证文章结构与小节标识
- [x] 1.2 在 `frontend/src/features/docs/catalog.ts` 登记 `references` 文章（背景知识组，顺序 10，`常见问题` 顺延为 11），并用现有文档测试验证 slug 唯一、分组非空、内部链接可达

## 2. 搜索与入口

- [x] 2.1 在 `frontend/src/features/docs/docsContent.ts` 增加「参考论文」「参考文献」「论文来源」等搜索同义词，并在 `docsContent.test.ts` 验证「参考论文」优先返回 `references`
- [x] 2.2 在 `frontend/src/features/training/pages/AlgorithmLibraryPage.tsx` 页头增加「论文与来源」文档链接，指向 `#/docs/references?section=commit-level-methods`；在 `algorithmLibraryPage.test.tsx` 验证链接地址且不影响方法选择

## 3. 文档说明与内容边界

- [x] 3.1 更新 `docs/当前产品.md` 的公开文档说明，记录《参考论文与来源》的入口、分组和「论文列出不等于模型可选」边界
- [x] 3.2 在 `frontend/content/docs/articles/multilanguage-capabilities.md` 的相关阅读中增加本文章链接，并用文档测试验证链接小节存在

## 4. 验证

- [x] 4.1 运行 `cd frontend && npm run check:docs && npm run typecheck`，确认文档测试、类型检查通过
- [x] 4.2 运行 `cd frontend && npm run build`，确认参考论文文章进入生产构建且无构建错误
- [x] 4.3 在浏览器打开 `#/docs/references`，核对匿名可读、右侧目录、DOI/arXiv 外链新标签页和 390px 无页面横向滚动；用 `algorithmLibraryPage.test.tsx` 验证算法库「论文与来源」入口地址

## Workflow follow-up

- 实现与验证完成后归档变更，并将 delta 规格同步到主规格。
- 按仓库约定创建或更新对应 PR，保持工作区其他未提交改动不在该 PR 中。
