# user-accounts Specification

## ADDED Requirements

### Requirement: UAC-04 用户级外部 AI 服务凭据

系统 SHALL 在个人中心为已登录用户提供自己的 DeepSeek 接入状态、密钥填写/替换、模型选择和物理删除。凭据 MUST 按用户隔离并加密保存，明文 MUST NOT 返回前端、写入日志、审计或证据；管理员 MUST NOT 能读取用户密钥，只能看到该用户“是否已接入”。主密钥不可用时 MUST 显示需要重新填写，MUST NOT 影响账户登录、个人工作单或其他数据。删除凭据 MUST NOT 删除该用户已保存的 AI 建议。

#### Scenario: 查看接入状态

- **WHEN** 用户打开个人中心
- **THEN** 只看到自己的“已接入/未接入”、末 4 位、模型、最近验证时间或重新填写提示
- **AND** 看不到完整密钥或完整密文

#### Scenario: 管理员边界

- **WHEN** 管理员查看用户管理信息
- **THEN** 不能读取或解密任何用户的 DeepSeek 密钥
- **AND** 用户状态不因管理员操作而泄露明文

#### Scenario: 删除凭据

- **WHEN** 用户删除自己的 DeepSeek 密钥
- **THEN** 密钥行被物理删除，接入状态变为未接入
- **AND** 已保存的 AI 建议仍按原账户可读
