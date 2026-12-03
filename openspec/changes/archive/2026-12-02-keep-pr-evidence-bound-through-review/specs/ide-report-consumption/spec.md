# Spec Delta

## ADDED Requirements

### Requirement: 导入固定 PR 的模型行级报告

扩展 SHALL 读取固定 PR 报告实际保存的模型及行证据。扩展 SHALL 在 Git 目标提交与当前 HEAD 一致，且目标代码行文本匹配时定位模型行。

#### Scenario: 旧报告对应编辑前版本
- **WHEN** 当前 HEAD 已切换或目标文件已编辑
- **THEN** 扩展保留报告的只读查看能力，并停止对应行的定位或标注
