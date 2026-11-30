# 参考论文与来源文章

本目录记录 `add-reference-papers-article` 的实现范围与验证结果，不包含论文原文、作者数据或模型产物。

## 范围

- 新增公开文章 `#/docs/references`，按提交级方法、数据与标签、语义模型与特征、评价口径、延伸阅读分组。
- 更新文档发布清单、搜索同义词、算法库页头入口和相关阅读链接。
- 未修改后端接口、模型选择、默认模型、发布资格或任何复现产物。

## 论文信息核对

文章内 12 篇论文的题名、作者、出处、卷期页码和 DOI/arXiv 于 2026-11-30 通过出版方页面、DBLP、arXiv 和 ACM DOI 页面核对。每条同时给出稳定 DOI 或 arXiv 地址，避免只依赖会议网页。

## 验证

| 检查 | 结果 |
| --- | --- |
| `cd frontend && npm run check:docs` | 3 个测试文件、16 项通过 |
| `cd frontend && npx vitest run src/features/training/algorithmLibraryPage.test.tsx` | 4 项通过；页头链接地址为 `#/docs/references?section=commit-level-methods` |
| `cd frontend && npm run typecheck` | 通过 |
| `cd frontend && npm run build` | 通过；仅保留既有 chunk 体积和动态导入提示 |

生产预览的浏览器检查：

- 匿名打开 `#/docs/references`，页面标题、左侧章节、正文和右侧本页目录均可见。
- 正文 15 个 DOI/arXiv 链接均带 `target="_blank"`。
- 390px 视口下 `scrollWidth` 与 `clientWidth` 同为 375，页面无横向滚动；宽表格只在自身容器内滚动。
- 控制台仅有 `favicon.ico` 404 和离线预览的 `/api/user/session` 502，均与文章内容无关。

算法库页头入口由上述单元测试验证。该预览未启动后端，未在浏览器中打开需要登录的算法库页面。
