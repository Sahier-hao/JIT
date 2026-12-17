## ADDED Requirements

### Requirement: ATD-07 整合后的证据绑定与 LF 摘要核对

验收交付物盘点 SHALL 以 LF 字节的 OpenAPI SHA-256 核对集成案例目录与报告。仅变更 `integration_test/`、`docs/evidence/`、`acceptance_test/`、`openspec/` 与契约导出工具等测试与证据路径的提交 MUST 视为非产品代码变更，绑定同一产品提交的覆盖率、集成报告与验收执行证据 MUST 保持当前绑定；产品代码或运行行为变化时旧证据 MUST 仍标为 `historical`。验收证据包的文本文件 SHA-256 清单 MUST 按 LF 字节计算。

#### Scenario: 测试证据提交后绑定保持

- **WHEN** 在固定产品代码提交上运行验收并打包证据，随后只提交集成交付目录、证据目录或验收工具更新
- **THEN** 验收盘点对绑定该产品提交的验收执行记录保持 `present`
- **AND** 未改变产品代码的集成报告保持与当前 OpenAPI 摘要一致

#### Scenario: 产品代码变化后的旧证据

- **WHEN** 当前候选相对证据绑定提交修改了产品代码或接口行为
- **THEN** 盘点将旧覆盖率、性能或验收执行证据标为 `historical`
- **AND** 不使用历史签署或历史运行结果冒充当前版本完成

#### Scenario: 验收证据包跨平台校验

- **WHEN** 在 Windows 与 LF 检出环境校验同一份验收证据包
- **THEN** 文本证据按 LF 字节得到相同 SHA-256
- **AND** 二进制截图与导出文件按原始字节校验一致
