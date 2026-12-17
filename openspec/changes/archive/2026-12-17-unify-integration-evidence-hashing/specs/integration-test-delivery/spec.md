## ADDED Requirements

### Requirement: ITD-09 契约与交付包文本摘要的 LF 口径

集成测试案例目录、矩阵、报告与提交清单中的文本文件 SHA-256 与 OpenAPI 契约 `sourceSha256` SHALL 按 LF 换行字节计算，使同一文本在 LF 与 CRLF 检出下得到相同摘要；二进制文件 MUST 按原始字节计算。人工契约与 FastAPI 生成快照 MUST 保持 LF 字节，导出工具 SHALL 写出 LF 换行。案例目录 MUST 从当前人工契约重新生成，MUST NOT 通过手工改写摘要掩盖契约或案例漂移。

#### Scenario: 同一内容跨换行摘要一致

- **WHEN** 同一文本文件分别以 LF 与 CRLF 换行保存
- **THEN** 集成交付工具计算的 SHA-256 相同
- **AND** 文本内容发生任何变化时 SHA-256 随之变化

#### Scenario: 合并后重新生成契约与案例

- **WHEN** 人工契约在合并后包含新增操作或严格 schema 补充
- **THEN** 前端生成类型、案例目录、矩阵、报告与提交清单由当前契约重新生成
- **AND** 案例目录除生成时间与 `sourceSha256` 外的结构不发生未说明变化

#### Scenario: 交付包冻结校验

- **WHEN** 对提交目录执行冻结校验
- **THEN** 文本文件摘要按 LF 口径一致，二进制截图与来源文件摘要一致
- **AND** 未登记、缺失、被修改或源码副本漂移均报告失败
