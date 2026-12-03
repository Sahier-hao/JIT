# 测试站点固定报告恢复验收

## Why

平台已经提供固定报告下载及个人模型结果权限，需要在生产构建的测试实例恢复一致性备份后，核对原有报告、Git 与模型身份以及账户间的访问差异。

## What Changes

- 增加测试站点恢复工具对固定报告和 CLI 分析包的校验。
- 支持用已有普通账户与另一测试账户分别检查个人模型结果，记录恢复前后状态。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `staging-deployment` 为固定报告和个人结果权限提供可重复的恢复验收。

## Impact

涉及隔离测试站点验收工具、运维说明与验收记录。
