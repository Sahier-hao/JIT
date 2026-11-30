# Spec Delta

## ADDED Requirements

### Requirement: MLJ-16 能力摘要生成与证据绑定

多语言能力摘要 SHALL 由 `multilang-evaluate` 报告和 registry 生成，MUST 记录评价报告与状态证据的 SHA-256。加载时 MUST 重新计算并校验哈希；不匹配、路径越界或缺少证据时 MUST 拒绝服务。`selectableModels` MUST 从发布登记派生，每个条目 MUST 有 release 资格和证据哈希；研究结果 MUST NOT 自动进入可选模型。

#### Scenario: 证据变化

- **WHEN** 能力文件记录的证据哈希与当前 `status.json` 不一致
- **THEN** 加载失败并报告证据漂移
- **AND** API 不返回旧能力摘要

#### Scenario: 没有发布模型

- **WHEN** 发布登记中没有 release-qualified 模型
- **THEN** `selectableModels` 为空
- **AND** 研究模型仍不可选

#### Scenario: 非发布模型

- **WHEN** 发布登记条目缺少 release 资格或证据哈希
- **THEN** 能力加载失败，不把该模型暴露给前端
