# Spec Delta

## ADDED Requirements

### Requirement: MLJ-14 仓库历史用途结构化

registry SHALL 为每个仓库记录 `priorUseClass`，取值为 `model-training`、`model-holdout`、`experiment-observed` 或 `fresh-unseen`，并可保留 `priorUse` 说明文字。加载 registry 时 MUST 校验枚举；inventory、状态摘要和门槛代码 MUST 从 `priorUseClass` 派生未见仓库资格，MUST NOT 用自由文本子串推断。

#### Scenario: 读取历史用途

- **WHEN** inventory 读取一个仓库
- **THEN** 返回其 `priorUseClass` 和说明文字
- **AND** 只有 `fresh-unseen` 计入 `unseenEligible`

#### Scenario: 未知取值

- **WHEN** registry 中的 `priorUseClass` 缺失或不在枚举内
- **THEN** registry 加载失败并报告具体仓库

### Requirement: MLJ-15 第二仓库准入与结论分层

新增第二仓库 SHALL 先通过数据准入：manifest 可加载、固定 revision 在本地仓库存在、许可证可复核、成熟标签协议可复核、SZZ 证据非空，并记录测试正例、含正例提交、候选行和仓库数四个门槛。prior-used 仓库 MAY 计入仓库数，但 MUST NOT 计入 fresh-unseen 仓库数。只有至少两个 fresh-unseen 且样本充足的仓库全部指标稳定优于文件顺序和随机基线时，系统 MAY 宣称 LLP-07 定位收益；否则 MUST 保留研究预览或单仓库限制。

#### Scenario: 第二仓库样本充足但已用于训练

- **WHEN** 仓库 A 已用于模型训练，仓库 B 为 fresh-unseen 且样本充足
- **THEN** 报告可以展示两仓库结果
- **AND** MUST 声明只有一个 fresh-unseen 仓库，LLP-07 未通过

#### Scenario: 第二仓库数据不完整

- **WHEN** manifest 无法加载、revision 不存在或许可证无法复核
- **THEN** 该仓库 MUST 不进入 registry
- **AND** 报告记录具体阻塞，不用其他仓库替代
