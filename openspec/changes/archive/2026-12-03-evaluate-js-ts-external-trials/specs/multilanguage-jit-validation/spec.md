# 多语言外部试用评价

## ADDED Requirements

### Requirement: MLJ-15 外部语言取样和批量评价

外部评价 SHALL 根据固定协议选定单独语言与仓库，保留候选来源和提交身份。样本上限触发时 MUST 使用与标签和模型分数无关的固定时间取样。批量评价 SHALL 保存每个模型的独立状态和失败原因。

#### Scenario: JavaScript 与 TypeScript 分别冻结
- **WHEN** 维护者分别准备 JavaScript 与 TypeScript 仓库
- **THEN** 候选按文件语言选择，汇总按语言分别核验仓库门槛

#### Scenario: 样本超过上限
- **WHEN** 具有目标候选的提交数超过协议上限
- **THEN** 工具以固定时间秩取样，报告入样前、锁定和最终输入人数

#### Scenario: 一个模型批量运行失败
- **WHEN** 某个冻结模型无法评分
- **THEN** 该模型记录失败，其他模型继续，汇总保持各自状态
