# 模型输出摘要

- 生成 114 个 OpenAPI 操作、六类场景共 684 个案例骨架。
- 案例主键使用 `(operationId, scenario, caseId)`，不使用业务域默认覆盖。
- 执行器输出状态、requestId、错误码、业务标识、断言摘要和并发观测。
- 提供 PLAYWRIGHT HAR 录制、脱敏 HAR 与请求响应 JSONL。
- 提供 AI 来源清单和人工复核门禁。

机器输出不能替代真人审核结论。

## P6b 增量

DeepSeek V4.1 Flash 补充只读接口并发核对的负例，覆盖缺少表、多余表和相等子集。更新后的契约共 145 个操作、870 个案例。保存个人密钥的业务场景省略模型，验证默认值为 deepseek-chat。
