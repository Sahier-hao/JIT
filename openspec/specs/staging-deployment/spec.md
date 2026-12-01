# staging-deployment Specification

## Purpose
维护者可将固定 JIT 平台版本部署到隔离测试实例，并核对应用、任务与已保存审查结果随数据库恢复后仍可读取。

## Requirements

### Requirement: 可校验的测试站点应用包

系统 SHALL 提供固定提交的生产前端、单后端运行代码和模型依赖的部署包。部署包 MUST 提供代码身份及逐文件 SHA-256 摘要，部署运行状态 MUST 保持在应用包外。

#### Scenario: 验证应用包完整性

- **WHEN** 维护者校验所选测试包
- **THEN** 工具检查文件清单和摘要并返回代码身份

#### Scenario: 恢复已有审查结果

- **WHEN** 维护者用同版本应用启动隔离数据库备份
- **THEN** 旧报告保留已有的 Git、模型与运行身份
