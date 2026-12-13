# ai-review-suggestions Specification

## Purpose

让每个用户使用自己的 DeepSeek 密钥，在公开 GitHub 仓库的固定 PR 快照上手动生成针对可疑代码的修复建议；平台不提供公共密钥，建议明确标注为 AI 生成、未经验证。

## ADDED Requirements

### Requirement: AIRS-01 用户自带密钥与加密隔离

系统 SHALL 允许已登录用户在个人中心填写自己的 DeepSeek API Key，并选择 `deepseek-chat`（默认）或 `deepseek-reasoner`；base URL MUST 固定为 `https://api.deepseek.com`，MUST NOT 接受用户自定义地址。密钥 MUST 使用 Fernet 加密后按用户保存，主密钥取环境变量 `JIT_SECRET_KEY`，未设置时 MUST 从本机数据目录读取或生成一个不在版本控制内的密钥文件并限制文件权限。数据库 MUST 只保存密文和末 4 位。密钥明文 MUST NOT 返回前端、写入日志/审计/错误信息/证据；接口与日志 MUST NOT 包含完整密文。管理员 MUST NOT 能读取任何用户密钥，只能看到该用户是否已接入。删除密钥 MUST 物理删除密文；删除后已保存的 AI 建议 MUST 仍可查看。主密钥缺失、更换或密文损坏时，状态 MUST 显示“需要重新填写密钥”，MUST NOT 返回 500，MUST NOT 清空其他数据。

#### Scenario: 保存并读取接入状态

- **WHEN** 用户提交合法的 API Key 和模型
- **THEN** 服务端加密保存并只返回“已接入 · sk-…末 4 位 · 模型 · 最近验证时间”等脱敏状态
- **AND** 数据库行只含密文与末 4 位，响应正文不含明文或完整密文

#### Scenario: 测试连接

- **WHEN** 用户对已保存或刚填写的密钥执行“测试连接”
- **THEN** 服务端用最小请求访问 DeepSeek，并分别提示可用、密钥无效、余额不足、限流或服务不可用
- **AND** 测试不保存明文，不把供应商原始响应展示给前端

#### Scenario: 替换与删除

- **WHEN** 用户替换或删除密钥
- **THEN** 替换更新同一用户行，删除物理移除该行
- **AND** 已保存的 AI 建议和其他账户数据不受影响

#### Scenario: 主密钥丢失

- **WHEN** 环境主密钥或密钥文件与已保存密文不匹配
- **THEN** 接入状态显示需要重新填写密钥，生成请求返回明确错误
- **AND** 系统不清空密钥记录以外的数据，也不返回 500

#### Scenario: 跨账户隔离

- **WHEN** 账户 B 读取账户 A 的接入状态或 AI 建议
- **THEN** 账户 B 看不到账户 A 的密钥状态、请求或建议
- **AND** 管理员也不能读取用户密钥明文

### Requirement: AIRS-02 公开仓库服务端核验

系统 SHALL 在每次生成请求前核验该 PR 所属 GitHub 仓库为 public。核验 MUST 在服务端执行，前端隐藏或禁用入口 MUST NOT 替代服务端拒绝。系统 SHALL 使用已保存的仓库元数据，并在超过有效期后重新读取；私有、无法确认或读取失败 MUST 分别返回明确错误码与原因，MUST NOT 用旧值或猜测放行。发送内容 MUST 只来自公开仓库固定 PR 快照，MUST NOT 包含账户信息、个人草稿、私有反馈、内部路径或任何令牌。

#### Scenario: 公开仓库

- **WHEN** 固定快照所属仓库被确认 public
- **THEN** 请求可以进入输入组装和 DeepSeek 调用
- **AND** 响应和日志不出现仓库访问令牌或内部路径

#### Scenario: 私有仓库

- **WHEN** 仓库元数据为 private
- **THEN** 服务端拒绝并返回 `AI_PUBLIC_REPOSITORY_REQUIRED`
- **AND** 不发起 DeepSeek 调用

#### Scenario: 无法确认

- **WHEN** 元数据缺少 public/private 事实，或读取失败、超时、被限流
- **THEN** 服务端拒绝并返回 `AI_PUBLIC_REPOSITORY_UNVERIFIED`
- **AND** 不使用过期缓存放行

### Requirement: AIRS-03 手动触发与固定快照输入

系统 SHALL 只在用户明确点击「AI 修复建议」时创建请求，MUST NOT 后台自动调用。入口 SHALL 位于 PR 只读详情和个人工作单的文件 Diff，可对规则命中、行级排序行或选中代码段/行范围触发。每个用户同一时间 MUST 最多一个进行中的请求；重复点击同一上下文 SHALL 返回同一请求，不同上下文在忙碌时 MUST 返回明确忙碌状态。输入 MUST 固定包含：文件路径与语言、目标行范围、可疑行前后的 Diff 片段（单次最多约 200 行 / 12k 字符，超出截断并记录）、规则命中、行级排序靠前的行、提交说明、模型解释主要贡献项，以及在可用时该文件历史缺陷类型。不得读取工作树、草稿或快照外内容。提示词模板版本 MUST 为 `fix-suggest-v1` 并计算 prompt 哈希。发送前界面 SHALL 告知将把以上公开代码片段发送到 DeepSeek。

#### Scenario: 从规则命中触发

- **WHEN** 用户对某个已保存规则命中点击「AI 修复建议」
- **THEN** 请求只包含固定快照中该文件与目标行附近的片段、规则命中和其他固定上下文
- **AND** 不包含账户、草稿、私有反馈、内部路径或令牌

#### Scenario: 从行级排序或选中代码段触发

- **WHEN** 用户对行级高亮行或选定行范围触发
- **THEN** 请求绑定该固定快照、文件、侧别和行范围
- **AND** 行范围非法或文件不属于快照时明确拒绝

#### Scenario: 输入截断

- **WHEN** 可疑行前后的 Diff 超过约 200 行或 12k 字符
- **THEN** 系统截断并记录截断事实与实际输入行范围
- **AND** 界面显示建议只基于截断片段

#### Scenario: 单在途与重复点击

- **WHEN** 用户已有进行中的请求并再次点击同一上下文
- **THEN** 返回同一个请求而不是创建第二条记录
- **AND** 不同上下文返回忙碌状态，不并行调用 DeepSeek

#### Scenario: 未接入密钥

- **WHEN** 用户尚未接入密钥就点击入口
- **THEN** 界面引导去个人中心接入，服务端不发起调用

### Requirement: AIRS-04 输出校验与展示

系统 SHALL 使用 httpx 调用 DeepSeek 的 OpenAI 兼容 `/chat/completions`，开启 JSON 输出模式，并要求返回 `suggestions[] = {line, problem, suggestion, patch?, risk}`。服务端 MUST 校验结构；行号不在本次输入范围内的条目 MUST 丢弃并返回丢弃数；单项字段非法 MUST 丢弃；整体解析失败 MUST 返回明确错误且 MUST NOT 展示原始乱文本。前端 MUST 按纯文本和代码块渲染，防止 XSS。每张建议卡 MUST 标注“AI 生成 · DeepSeek · <模型名> · 未验证”。系统 MUST NOT 自动修改代码、改变分数、写远端 PR/评论或影响合并状态。

#### Scenario: 合法响应

- **WHEN** DeepSeek 返回可解析的 JSON 且条目字段与行号合法
- **THEN** 服务端保存并通过接口返回建议
- **AND** 界面显示模型、模板版本和“未验证”标识

#### Scenario: 行号越界

- **WHEN** 部分条目行号不在输入范围
- **THEN** 这些条目被丢弃，响应包含丢弃数
- **AND** 合法条目仍可查看

#### Scenario: 整体解析失败

- **WHEN** 响应不是合法 JSON 或顶层结构错误
- **THEN** 请求标记失败并返回固定错误码
- **AND** 界面不显示原始响应文本

#### Scenario: 渲染安全

- **WHEN** 建议文本包含 HTML、脚本或 Markdown 链接
- **THEN** 前端按纯文本/代码块显示，不执行 HTML 或脚本
- **AND** 不自动应用 patch

### Requirement: AIRS-05 持久化、复用与账户切换

系统 SHALL 按当前账户保存 AI 请求与建议，绑定 PR 快照 base/head SHA、文件、目标行范围、模型名、模板版本、prompt 哈希、response 哈希、token 用量和创建/完成时间。刷新后 MUST 直接读取已保存结果；重新生成 MUST 新增记录且 MUST NOT 覆盖旧记录。PR 产生新 head 后，旧建议 MUST 标记为“基于旧版本”。删除密钥后已保存建议 MUST 仍可查看。用户 SHALL 能把某条建议加入个人问题草稿，草稿 MUST 保留“AI 生成”来源、模型、时间和原始固定 SHA 证据链接。切换账户后，旧账户的密钥状态、请求和建议 MUST 立即撤下。

#### Scenario: 刷新读取

- **WHEN** 用户刷新页面或重新打开同一固定快照
- **THEN** 已保存建议按账户和快照回读，不重新调用 DeepSeek

#### Scenario: 重新生成

- **WHEN** 用户再次生成同一目标
- **THEN** 新增一条请求记录，旧记录仍可查看
- **AND** 新记录拥有自己的 prompt/response 哈希和 token 用量

#### Scenario: 旧版本

- **WHEN** PR 已有新 head，用户查看旧快照的已保存建议
- **THEN** 建议标记为“基于旧版本”
- **AND** 不把旧建议混入新快照

#### Scenario: 加入草稿

- **WHEN** 用户把建议加入问题草稿
- **THEN** 草稿保留 AI 来源、模型、时间和固定 SHA 证据链接
- **AND** 不自动修改代码或提交远端

#### Scenario: 切换账户

- **WHEN** 同一浏览器切换到另一个账户
- **THEN** 旧账户的密钥状态、请求和建议立即不可见
- **AND** 新账户从自己的数据开始读取

### Requirement: AIRS-06 失败处理与证据边界

系统 SHALL 设置默认 60 秒超时，`deepseek-reasoner` 可放宽到 120 秒。401、402、429、5xx 和超时 MUST 分别给出明确提示；401 MUST 提示去个人中心更新密钥。系统 MUST NOT 自动连续重试、切换到其他服务商、降级为其他模型或用模板建议冒充 AI 结果。自动化测试 MUST 使用 httpx MockTransport 或等价本地假响应，MUST NOT 调用真实 DeepSeek；测试用密钥 MUST 为固定假值，且测试 MUST 断言响应、日志和证据不含明文。真实调用证据 MUST 只在执行环境提供 `JIT_DEEPSEEK_TEST_KEY` 时生成；缺失时 MUST 如实报告阻塞，MUST NOT 伪造响应截图。

#### Scenario: 密钥无效

- **WHEN** DeepSeek 返回 401
- **THEN** 请求失败并提示去个人中心更新密钥
- **AND** 不自动重试、不切换服务商

#### Scenario: 余额、限流与服务不可用

- **WHEN** DeepSeek 返回 402、429 或 5xx
- **THEN** 分别显示余额不足、限流或服务不可用
- **AND** 请求记录保留错误码和完成时间，建议列表不出现伪造结果

#### Scenario: 超时

- **WHEN** 调用超过 60 秒（reasoner 超过 120 秒）
- **THEN** 请求标记超时失败
- **AND** 不继续在后台重复调用

#### Scenario: 测试隔离

- **WHEN** 自动化测试运行 AI 建议链路
- **THEN** 全部使用 MockTransport 或本地假响应，不访问真实 DeepSeek
- **AND** 响应、日志和证据中不出现测试密钥明文

#### Scenario: 缺少真实测试密钥

- **WHEN** 执行环境没有 `JIT_DEEPSEEK_TEST_KEY`
- **THEN** 验证记录明确区分模拟链路与真实调用阻塞
- **AND** 不生成或引用伪造的真实响应截图
