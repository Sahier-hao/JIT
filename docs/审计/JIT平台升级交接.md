# JIT 平台升级交接

## 实施顺序

- [x] A：JITLine 读取固定 Git 提交，在 Java PR 生成并保存试用结果，核对离线数值及从空缓存重开的结果。
- [x] B：复用模型、数据、训练与登记流程，验证 DeepJIT、JIT-Fine、JIT-Smart 的已有产物与新输入。
- [x] C：固定 PR 输入和行证据，核对快照更新、历史隔离与 IDE 消费。
- [x] D：完成两个外部 Java 仓库效果核验、CLI 与 VS Code 消费、本机 HTTPS 部署和回滚。已授权远程站点与独立成员验收仍待提供。

## 起点

- 远端 `main` 为 `da70d8f15de5aad37c40bbbd50ac9511de75d47e`，包含 PR #106。现有工作树起点为 `351d65c7de342485bd0a869ebae07a64072a2cd1`，与远端 `main` 的内容一致。
- Windows Git 默认 Schannel 调用返回 `SEC_E_NO_CREDENTIALS`。本轮用 `git -c http.sslBackend=openssl ls-remote origin refs/heads/main` 成功核对远端。
- 本机发现 JITLine 全量模型、DeepJIT 本地 25 epoch 模型、JIT-Fine/JIT-Smart 对齐试跑权重。各自仍需独立核验输入、运行环境、评价与分发条件。
- 同批实验分支的提交标识与 `main` 不同。采用逐文件及接口核对，现有 PR #106 的比较实现和证据以 `main` 为基准。
- `feat/add-same-batch-method-comparison` 的作者矩阵修正有与 `main` 等价补丁；两条实验分支的其他提交有不同补丁身份。`main` 已存提交同批表、真实行映射结果、成员摘要和作者共同候选报告，沿用这些文件。采用已校验的 DeepJIT 25 epoch checkpoint，重做在线接口与登记能力核验。

## 验收记录

- [JITLine Java 试用](../evidence/add-jitline-live-review/README.md)记录 #1892 冷启动、模型摘要、审核行锚、账户和历史结果。
- A 分支 `feat/jitline-live-review`，提交 `88e704ec6517a963ddd9bbd36d6d8409a8ed3eb5`，已创建 [PR #107](https://github.com/Sahier-hao/JIT/pull/107)。
- [四个登记试用模型与仓库训练](../evidence/add-registered-research-pr-trials/README.md)汇总 B 的运行和浏览器证据。B 分支 `feat/registered-research-pr-trials`，提交 `e6e5e12cf065d3d9453407e2295c0d40bd0d4140`，[PR #108](https://github.com/Sahier-hao/JIT/pull/108)。
- B 阶段已在 Apache Commons Lang 的完整 Git 历史上走通普通用户 API。数据构建 `d3351b7a-4ea4-410d-bef8-8ec48bd928a9` 保留 2,372/2,498 个样本，97 个 SZZ 正例。逻辑回归和决策树两项训练均成功，登记逻辑回归 `e4613bed-9114-4a6d-bd05-ff1ba303e9da`，分支分析 `1acb3c05-8cea-444e-a435-64e5821a0514` 使用该模型完成。第二个账号不能读数据任务与训练，也不能选择该个人模型。验收用公开仓库的本地副本和隔离 API，训练页面闭环尚待单独核对。
- 同一真实提交 `4639a959443d74e9d8f797595280d5dfb124394c` 在四个试用登记版本及独立 CPU 探针上完成。两个 CodeBERT 版本使用固定训练集缩放。效果发布仍需独立测试仓库。
- 本机目录库的一致性副本从 45 升至 46。模型、作业、快照、用户记录数逐项一致，`integrity_check` 为 `ok`，迁移自动生成可读的 45 版备份。
- C 分支 `feat/pr-revision-evidence-and-ide`，提交 `b0e7ab0336ef9022b95b930a46f5c10f991b4ce4`，[PR #109](https://github.com/Sahier-hao/JIT/pull/109)。[固定版本与 IDE 验收](../evidence/keep-pr-evidence-bound-through-review/README.md)保存 Commons Text #798 的冷缓存评分和两条 VS Code 宿主记录。
- D 分支 `feat/jit-release-evidence-and-staging` 从 C 开始，交付于 [PR #110](https://github.com/Sahier-hao/JIT/pull/110)。部署和恢复演练使用应用提交 `86172215fb0d29330ca2c1c92f995fb4fbc80696`。完整用户训练页面、迁移回退和发布判断见 [Java 外部核验与测试部署](../evidence/verify-jit-release-and-staging/README.md)。
- Checkstyle 的后台运行已完成。SZZ 回溯达到 3,600 秒预算，213 个 Java 提交中观测到 11 个正例，只有一个提交可做行级诊断。[受限诊断记录](../evidence/verify-jit-release-and-staging/checkstyle-metrics.json)
- 回归修复分支 `test/stabilize-platform-regression`，提交 `b8500444f715495d7715b4e31ee2dd6ffe59ae96`，[PR #111](https://github.com/Sahier-hao/JIT/pull/111)。后端全量 1,226 项通过，复验账户、跨版本草稿与 390 像素顶栏。[回归记录](../evidence/stabilize-platform-regression/README.md)
- 模型权限修复分支 `fix/authorize-pr-analysis-retry`，应用提交 `789e092f2f35333f750db7b76929f3ed89b3ea65`。单条重试和批次保留原模型，应用层按当次账户过滤个人任务和模型提醒。最终应用包已通过 HTTPS 备份恢复演练。[权限与恢复证据](../evidence/enforce-pr-analysis-model-access/README.md)

## 后续验收条件

- 测试域名、授权主机和独立成员就绪后，部署归档应用包并由成员用自己的账号添加公开仓库，选未分析过的 PR，完成冷缓存、记录证据、更新后复核与回退。
- 后续如需用 Checkstyle 核验正式门槛，使用现有冻结 revision，在可承担长时间回溯的环境复跑，核对覆盖完整和正例量后再评判 MRQ 与 LLP-07。
- 研究模型的完整作者训练、跨语言兼容权重和公开分发许可分别补齐后，再配置相应语言的试用登记和固定仓库评价。
- 当前工作区为公开 PR。私有仓库需部署可证明的独立账户授权并隔离既有历史；测试手动、自动、批量、缓存回读和凭据撤销后再开放。
