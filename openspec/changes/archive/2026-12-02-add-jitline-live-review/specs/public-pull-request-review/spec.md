# Spec Delta

## ADDED Requirements

### Requirement: 固定 Git 版本的 PR 推理证据

系统 SHALL 按快照保存推理证据并保证 Git 行号来自固定提交。对应快照侧行仍可精确验证时 SHALL 支持跳转，否则 SHALL 保留原提交位置和未映射状态。

#### Scenario: fork 的空缓存分析
- **WHEN** 用户在空缓存环境分析 fork PR
- **THEN** 系统尝试取得固定 base、head 及提交父链，结果归属该快照

#### Scenario: 模型访问受限
- **WHEN** 当前用户请求运行未获授权的模型
- **THEN** 系统拒绝请求且不创建任务
