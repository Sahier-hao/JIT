## ADDED Requirements

### Requirement: PPT-08 项目级 Check 发布开关

项目 SHALL 提供 `publishCheck` 开关，默认关闭。开关只对项目所有者开放，并受 GitHub 账户关联、仓库 admin/write 权限、公开仓库和同仓库唯一发布项目约束。开启时 MUST 二次确认并显示“模型名称和分数将公开显示在 GitHub”。发布只由使用 `pr_watch.model_id` 的后台自动分析在当前固定快照完成时触发；手动单条和批量分析 MUST NOT 触发。关闭开关 MUST 停止后续发布，MUST NOT 删除已发布 Check，也 MUST NOT 改写项目固定模型或历史分析。

#### Scenario: 项目开启

- **WHEN** 项目所有者完成权限校验并确认公开提示
- **THEN** 项目保存发布开关，后续后台自动分析按当前固定模型发布 Check

#### Scenario: 项目关闭

- **WHEN** 项目所有者关闭发布
- **THEN** 后续自动分析不再发布，已有 Check 与历史分析保持不变

#### Scenario: 自动模型身份

- **WHEN** 后台自动分析使用项目 `pr_watch.model_id` 完成
- **THEN** Check 使用该模型身份；管理员默认模型变化不替换已保存的自动模型
