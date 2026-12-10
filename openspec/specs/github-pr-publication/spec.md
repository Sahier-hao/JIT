# github-pr-publication Specification

## Purpose
定义项目所有者如何开启 GitHub Check 发布、发布哪些内容、如何保证幂等与失败边界，使 PR 分析结论以中立形式回写公开仓库且不影响合并。

## Requirements

### Requirement: GHP-01 项目开启与权限校验

项目 PR Check 发布 SHALL 由项目所有者在项目内显式开启，默认关闭。开启 MUST 同时满足：当前账户是项目所有者、已关联 GitHub 账户、该 GitHub 账户对项目仓库具有 `admin` 或 `write` 权限；服务端 MUST 自行校验，MUST NOT 信任客户端声明。同一仓库同时最多一个开启发布的项目，第二个开启请求 MUST 明确拒绝并说明已有发布项目。开启请求 MUST 携带二次确认，界面 MUST 提示“模型名称和分数将公开显示在 GitHub”。

#### Scenario: 有权限的所有者开启

- **WHEN** 项目所有者已关联 GitHub 账户且对仓库有 admin 或 write 权限，确认公开提示后开启
- **THEN** 项目保存开启状态和仓库绑定，后续自动分析可按规则发布

#### Scenario: 无权限或未关联账户

- **WHEN** 当前账户不是项目所有者、未关联 GitHub、权限不足或仓库为私有
- **THEN** 开启请求被拒绝并说明具体原因，不写入发布配置

#### Scenario: 同仓库第二个发布项目

- **WHEN** 同一仓库已有启用发布的项目，另一个项目尝试开启
- **THEN** 请求被拒绝并指出现有发布项目，不创建第二个发布配置

### Requirement: GHP-02 Check Run 内容与中立结论

发布 MUST 是 `conclusion=neutral`、`status=completed` 的 Check Run，名称固定为“JIT 风险估计（未校准）”。摘要 MUST 只包含模型名称、方法、版本或产物短哈希，已评分提交与总提交、高分提交计数、提交与文件覆盖状态、分布规则标识、固定声明“模型分数未校准，不代表已确认缺陷，不决定合并”和平台固定分析链接。摘要 MUST NOT 包含更细分档计数、单提交分数、行级结果、源码、个人笔记或审查草稿。Check MUST NOT 设为 required，MUST NOT 创建 approve/request changes 或改变合并状态。

#### Scenario: 完整覆盖的自动分析

- **WHEN** 后台自动分析完成且当前快照、项目固定模型匹配
- **THEN** 发布一个 neutral Check，内容只含模型身份、覆盖、高分计数、声明和平台链接

#### Scenario: 覆盖不完整

- **WHEN** 提交或文件覆盖不完整
- **THEN** Check 摘要明确写出覆盖不完整、不能视为低风险结论

#### Scenario: 不影响合并

- **WHEN** Check 发布成功或失败
- **THEN** PR 的合并状态、required checks 和分支保护均不改变

### Requirement: GHP-03 幂等与当前快照

同一 `headSha`、模型产物和快照 MUST 使用稳定 `external_id`；已存在同 `external_id` 的 Check MUST 更新原 Check，MUST NOT 重复创建。新 head、换模型或新快照 MAY 产生新 `external_id`。旧快照完成 MUST NOT 覆盖新 head 的 Check；只有当前固定快照且 `pr_watch.model_id` 匹配的结果可发布。

#### Scenario: 同一分析重跑

- **WHEN** 同一 head、模型和快照完成两次
- **THEN** 第二次更新同一个 Check Run，GitHub 上不出现两条重复 Check

#### Scenario: 新 head 到来

- **WHEN** PR 推送新 head，旧快照的分析随后完成
- **THEN** 旧结果不覆盖新 head 的 Check；新快照完成后创建或更新对应 Check

### Requirement: GHP-04 只对后台自动分析发布

发布 MUST 只由后台自动分析触发，且任务必须使用项目 `pr_watch.model_id`。手动单条预测、PR 批量分析、分支分析和其他模型 MUST NOT 触发发布。项目关闭开关后 MUST 停止后续发布，已存在的 Check MUST 保留。

#### Scenario: 手动分析

- **WHEN** 用户手动发起单条或批量 PR 分析
- **THEN** 不创建或更新 GitHub Check

#### Scenario: 关闭开关

- **WHEN** 项目所有者关闭发布
- **THEN** 后续自动分析不再发布，GitHub 上已有 Check 保留

### Requirement: GHP-05 失败、重试与权限终止

发布失败 MUST NOT 回滚或修改分析结果、分数、项目固定模型或站内事件。网络、5xx 和限流失败 SHALL 按 1/5/15 分钟和 `Retry-After` 重试，最多 3 次。安装被移除、仓库变为私有、权限不足、Check 权限被拒或 App 配置缺失时 MUST 终止发布并在项目内显示原因，MUST NOT 无限重试或改用其他 GitHub 凭据。

#### Scenario: 临时网络失败

- **WHEN** GitHub 返回网络错误、5xx 或限流
- **THEN** 按退避重试，分析结果保持不变

#### Scenario: 安装或权限失效

- **WHEN** App 安装被移除、仓库不在安装范围或权限不足
- **THEN** 停止发布并显示原因，不再自动重试

### Requirement: GHP-06 App 密钥与安装边界

GitHub App 私钥 MUST 只从服务端配置或受保护文件读取，MUST NOT 写入目录库、日志、错误消息、OpenAPI 或证据。服务端 MUST 使用短期 installation token，MUST NOT 保存用户长期 token。个人和组织安装 MAY 被支持，但只发布到公开仓库；私有仓库请求 MUST 拒绝。

#### Scenario: 私钥不落库

- **WHEN** 保存安装、发布记录或记录失败原因
- **THEN** 数据库、日志和证据中均不出现私钥或 installation token

#### Scenario: 私有仓库

- **WHEN** 项目仓库为私有
- **THEN** 开启或发布被拒绝，不申请额外权限
