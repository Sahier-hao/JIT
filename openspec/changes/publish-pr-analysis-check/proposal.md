## Why

PR 分析结果目前只在 JIT 平台内可见，团队仍需回到平台查看；后台分析默认每五分钟轮询一次，新 PR 或新 head 的结论有延迟。把结论以中立 Check Run 或摘要评论回写到 GitHub，可以让审查者在工作现场看到模型身份、覆盖范围和“未校准、不代表缺陷”的声明，同时不改变合并判断。私有仓库还需要一条可审计的 GitHub 授权路径，而不是把长期 token 放进服务器或浏览器。

## What Changes

- 项目显式开启后，PR 分析完成且为当前固定快照、模型身份匹配、覆盖完整时，向 GitHub 发布 `neutral` 结论的 Check Run；无 Check 权限时可选摘要评论。内容包含模型身份、分数覆盖、未校准声明和平台链接，不阻塞合并。
- 新增 GitHub App 安装授权：按用户或组织安装，服务端用短期 installation token 读取仓库和写 Check；私有仓库项目必须绑定覆盖该仓库的安装。
- 新增 webhook 接收端点处理 `pull_request` 事件，签名校验、delivery 去重、入队后异步分析；保留轮询作为降级路径。
- 明确所需 GitHub App 权限、私有仓库授权路径，以及本机只监听回环地址时的部署与暴露面要求。
- 列出需要产品负责人拍板的权限和暴露面决策，确认后再实现。

## Capabilities

### New Capabilities

- `github-pr-publication`：定义 PR 分析结论回写 GitHub 的形式、内容、幂等、失败边界和权限边界。

### Modified Capabilities

- `project-pr-tracking`：增加分析完成后的发布动作、项目级开关和 webhook 驱动力。

## Impact

影响项目 PR 设置、PR 后台分析与事件、GitHub App 授权、webhook 部署、OpenAPI 和运维文档。默认不开启发布；不改变模型分数、审查工作单、合并状态或现有轮询行为。webhook 需要公开 HTTPS 入口，本机回环部署需反向代理或隧道并接受相应暴露面。
