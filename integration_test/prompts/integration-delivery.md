# 提示词：集成测试逐接口可审计交付升级

## 基本信息

- 使用工具：Codex
- 模型：`deepseek-v4-pro`
- 生成范围：案例契约校验、OpenAPI 案例骨架、执行记录器、HAR 工具、来源清单和人工复核门禁
- 关联复核记录：`integration_test/review/review-template.json`

## 提示词原文

请把当前集成测试交付升级为逐接口可审计证明：每个 OpenAPI 操作必须有正常、缺参、非法参数、边界、业务断言和并发或故障六类独立案例；矩阵必须由实际执行结果生成，不能依赖业务域默认映射。真实前后端旅程必须保存脱敏 HAR 和可读请求响应记录。所有 AI 生成或修改的测试必须标注来源，归档原始提示词、模型输出摘要和人工修改记录。人工复核未完成时报告必须保持 `humanReviewComplete=false` 和 `passed=false`。统一生成 `integration_test/` 提交目录并通过 SHA-256 校验。

## 大模型输出摘要

模型实现了六场景案例目录、显式 operationId 映射、实际执行 JSONL、并发观测、矩阵生成、HAR 脱敏、来源扫描、人工复核门禁和统一提交包。模型没有代替真人填写审核结论。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-22；199 个 OpenAPI 操作逐项人工复核记录已签存于 `integration_test/review/review-template.json`，并补充 `core-demo.postman_collection.json` 及 `evidence/` 中的 `junit.xml` 与 3 份脱敏 HAR）
- 修改内容：已逐条核对 OpenAPI 请求夹具对每个操作的成功业务语义、错误码、边界值、并发或故障证据与核心业务断言覆盖，确认采纳并补充上述复核记录与证据文件（审核人：荀浩，2026-12-22）
- 弃用原因：无
