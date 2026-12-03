# 固定 PR 报告消费

## ADDED Requirements

### Requirement: IDC-10 固定 PR 提交分和覆盖

VS Code SHALL 读取有实际提交分的经典模型及研究模型固定 PR 报告，保留模型与运行身份，展示已评分与总提交数。报告有目标侧模型行证据时 SHALL 沿用固定行定位约束。

#### Scenario: 只有提交分
- **WHEN** 已保存分析只提供提交分
- **THEN** 扩展显示提交分及覆盖信息，行标记为空

#### Scenario: 部分覆盖和行定位
- **WHEN** 保存的模型行只有部分可定位到目标侧
- **THEN** 扩展在 Git HEAD 和行文本一致时只标记保存了目标侧位置的证据
