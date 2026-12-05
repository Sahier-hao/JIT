## ADDED Requirements

### Requirement: PPR-11 多语言研究试用证据

项目 PR 分析 SHALL 允许普通用户选择已启用且声明覆盖当前语言的已登记研究试用模型，并保存该次分析的固定快照、base/head、模型身份、运行身份和逐提交输出。JITLine SHALL 展示 LIME 词元贡献与目标侧 Git 行号；两个 DeepJIT 消息版 SHALL 只展示提交分；JIT-Fine SHALL 展示 CLS 注意力映射；JIT-Smart SHALL 展示 HAN 逐行分类分。经典数值模型在 PR 上 SHALL 只返回提交分，MUST NOT 伪造行证据。

C/C++ 头文件 SHALL 由本次固定改动的 `.c` 或 C++ 源文件后缀推断语言；两类源文件同时出现时 MUST NOT 猜测，MUST 保留 `header-language-ambiguous` 或 `header-language-unknown` 原因。未被模型声明覆盖的文件、输入截断、行映射歧义和缺少新增代码 MUST 分别显示实际原因。抓取连接中断 MUST 返回可重试的来源不可用状态，重试 MUST 沿用原模型和快照。

#### Scenario: 七种语言的普通用户入口

- **WHEN** 普通用户分别打开 Java、JavaScript、TypeScript、Python、C、C++ 和 Go 的固定公开 PR
- **THEN** 能选择声明覆盖该语言的研究试用模型并完成分析
- **AND** 刷新和历史重开读取同一 snapshot、modelId、runId、base/head、提交分和行证据

#### Scenario: C/C++ 头文件

- **WHEN** 固定提交同时包含 `.c` 或 C++ 源文件与 `.h` 文件
- **THEN** `.h` 按同一改动集的源文件后缀归入 C 或 C++
- **AND** 同时出现 C 与 C++ 源文件时头文件被明确标记为语言歧义，而不是静默跳过

#### Scenario: 混合语言 PR

- **WHEN** PR 同时包含模型声明语言和未声明语言的文件
- **THEN** 只有声明语言的文件进入提交或行证据，未声明文件保留 `unsupported-language` 等具体原因

#### Scenario: 消息版只输出提交分

- **WHEN** 用户选择 DeepJIT 消息版分析 PR
- **THEN** 结果展示提交分和提交说明输入，行证据为空并说明该版本不提供行输出

#### Scenario: 抓取失败与重试

- **WHEN** GitHub 读取发生连接级中断
- **THEN** 分析返回 `PR_SOURCE_UNAVAILABLE` 而不是伪造分数或切换模型
- **AND** 用户重试时沿用原模型和原快照
