# 提示词：前端 Sprint2 核心单元用例

## 基本信息

- 使用工具：OpenAI Codex
- 任务入口：`openspec-apply-change`
- change：`deliver-sprint2-unit-test-report`
- 使用日期：2026-11-26
- 关联测试文件：`frontend/src/lib/sprint2Core.test.ts`
- 关联清单：`docs/test-delivery/sprint2-unit-test/core-tests.json`、`docs/test-delivery/sprint2-unit-test/manual-review.json`

本文件记录交给 AI 编码工具、用于生成本轮前端新增测试的完整提示词。
它不是对隐藏系统提示、产品运行提示或第三方模型内部提示的归档。

## 提示词原文

```text
继续实现 OpenSpec change `deliver-sprint2-unit-test-report`。

只做 Sprint2 单次交付，不新增长期 PR 单元测试门禁。前端正式单元范围限定为不依赖
React 渲染、浏览器、真实 HTTP 或开发机存储的领域与契约纯函数。

为每个登记函数提供独立的正常、边界和异常用例，断言实际返回值、排序、错误结果
或解析状态。不得以只验证调用次数、对象存在或无意义真值替代业务断言。

使用 Node 环境运行快速套件，生成行覆盖率和分支覆盖率，并与机器清单、测试结果
一起生成可追溯报告。人工复核由项目负责人实际完成，AI 不得填写审核人或审核结论。
```

## 大模型输出摘要

- 新增 `frontend/src/lib/sprint2Core.test.ts`。
- 新增 `frontend/vitest.sprint2.config.ts` 与 `npm run test:unit:sprint2`。
- 未修改产品页面、API 客户端、状态管理或既有完整回归配置。
- AI 新增的每个正式用例名称均带 `[AI生成]` 标记。
- 用例到核心函数的映射：`docs/test-delivery/sprint2-unit-test/core-tests.json`。
- 人工审核记录：`docs/test-delivery/sprint2-unit-test/manual-review.json`。
- 2026-11-26 补充轮次新增风险分档、直方图、分档图、schema 与模型可用性断言的完整提示词见
  [`unit_test_sprint2_extension_01.md`](unit_test_sprint2_extension_01.md)。本轮新增用例
  仍标记为 `[AI生成]`，原 48 项核心函数已于 2026-11-26 由荀浩签署，扩展轮次已于 2026-12-22 由荀浩复核采纳；
  `#151` 的 `toCommit` 用例已于 2026-12-22 由荀浩确认为 `[AI生成-人工修改]`。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩；原 48 项核心函数 2026-11-26 签署，扩展轮次 2026-12-22 复核）
- 修改内容：已逐条核对核心断言与用例来源，无实质逻辑修改，确认采纳；`#151` 的 `toCommit` 用例确认为 `[AI生成-人工修改]`（审核人：荀浩，2026-11-26 / 2026-12-22）
- 弃用原因：无
