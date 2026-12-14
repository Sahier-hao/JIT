# multilanguage-jit-validation Specification

## Purpose
把七种语言的固定仓库输入、提交与文件语言、完整候选行、方法可用性和评价门槛组织成一张可核验矩阵，避免把数据存在误报成方法完成。

## Requirements

### Requirement: MLJ-01 七语言固定输入清单

系统 SHALL 为 Java、JavaScript、TypeScript、Python、C、C++、Go 分别登记至少一个固定公开仓库、revision、样本窗口、标签观察窗口、用途和来源哈希。JavaScript 与 TypeScript、C 与 C++ MUST 分开统计；清单 MUST 标明仓库是否曾参与过去观察，不能重新称为全新盲测。

#### Scenario: 读取语言输入清单

- **WHEN** 请求七语言矩阵输入
- **THEN** 每种语言返回仓库 URL、revision、窗口、用途、哈希、历史使用和当前可用状态

#### Scenario: 语言被合并

- **WHEN** 一个仓库同时含 JavaScript 和 TypeScript，或 C 和 C++
- **THEN** 提交和文件级统计分别保留两种语言，不合并成一个语言桶

#### Scenario: 使用已观察仓库

- **WHEN** 仓库曾参与训练或留出
- **THEN** 输入清单保存原用途，结果不得标为未见盲测

### Requirement: MLJ-02 提交和文件语言分离

数据描述 SHALL 同时记录提交涉及语言集合和文件路径到语言的映射，以及无法识别或混合文件的计数。仓库级语言标签 MUST 只作来源说明，MUST NOT 充当每个提交或每一行的语言。

#### Scenario: 混合语言提交

- **WHEN** 一个提交修改 Python 与 C++ 文件
- **THEN** 提交涉及语言包含两者，文件语言映射分别保留路径和语言

#### Scenario: 文件语言未知

- **WHEN** 扩展名无法映射或文件无扩展名
- **THEN** 该文件标为 `other` 并计数，不根据仓库主要语言猜测

### Requirement: MLJ-03 完整候选与行号映射

行级矩阵 SHALL 从固定 revision 的真实 diff 导出所有合格新增/修改行，保留提交、路径、侧别、新侧行号、文本和语言。正例证据不在候选总体中时 MUST 记为不可覆盖；删除行、二进制、生成文件、空白、缺失 diff 和无法映射 MUST 分别统计，MUST NOT 按文本相似度猜测 Git 行号。

#### Scenario: 导出真实候选

- **WHEN** 对固定仓库 revision 导出候选
- **THEN** 每一行包含真实路径与新侧行号，并可按提交和 SZZ 证据映射

#### Scenario: 正例无法覆盖

- **WHEN** SZZ 正例路径或行号不在候选总体
- **THEN** 该正例进入不可覆盖统计，不删除也不替换为其他行

#### Scenario: 删除侧与二进制

- **WHEN** diff 包含删除行或二进制文件
- **THEN** 分别计数且不生成新侧候选

### Requirement: MLJ-04 方法语言覆盖矩阵

矩阵 SHALL 为五方法×七语言逐格记录：材料、输入契约、依赖、真实数据小跑、作者协议、正式评价、提交输出、行级输出和阻塞。每个声明已运行的格 MUST 引用一个真实运行目录，运行清单 MUST 记录方法、语言、数据版本、`smokeType`、作者协议、材料哈希、运行标识、命令、切分、种子、环境和状态。没有运行目录的格 MUST 给出具体阻塞，MUST NOT 根据方法名或历史摘要推断为已运行。Kamei、DeepJIT 的行级栏 MUST 标明“方法不提供”；迁移版本 MUST 具独立身份，不能计入作者原结果。

#### Scenario: 查看已运行格

- **WHEN** 矩阵某格声明真实数据小跑或作者协议
- **THEN** 该格返回 `runId`、`smokeType`、`authorProtocol`、`materialHashes`、运行状态和指标文件身份
- **AND** 运行目录缺失、清单无效或材料哈希不符时该格不得标为已运行

#### Scenario: 方法不提供行级

- **WHEN** 查看 Kamei 或 DeepJIT
- **THEN** 行级栏明确为方法不提供，而不是缺数据或空结果

#### Scenario: 方法输入不兼容

- **WHEN** DeepJIT/JITLine/JIT-Fine/JIT-Smart 缺少对应语言的固定编码器或输入
- **THEN** 格子记录具体阻断阶段和复现条件，不借用其他方法结果

#### Scenario: 同一语言有多个状态

- **WHEN** 某方法完成真实小跑但未完成作者协议
- **THEN** 两个状态分别记录，不能用“已完成”笼统表示

### Requirement: MLJ-05 分层评价与可比性

提交级评价 SHALL 使用同一数据版本、同一测试成员、同一标签和同一阈值比较可用方法。行级评价 SHALL 使用同一候选总体，并同时报告共同可评分范围与完整范围。样本、成员、候选、语言或协议不一致时 MUST 声明不可直接排名。行级指标 MUST 标明来源：方法自身输出使用 `lineMetricsSource=method-output` 和 `methodOutput=true`；候选启发式或随机基线使用 `lineMetricsSource=candidate-heuristic-baselines` 和 `methodOutput=false`。作者表索引结果 MUST 作为独立字段报告，并保留 `gitLine=null` 与原因。

#### Scenario: 同成员提交比较

- **WHEN** 两个方法在同一语言测试成员上都有输出
- **THEN** 报告 AP、ROC-AUC、阈值指标和 effort-aware 指标，并声明成员一致

#### Scenario: 行级覆盖不同

- **WHEN** 深度方法截断部分候选行
- **THEN** 完整范围与共同可评分范围分开报告，并记录未覆盖原因

#### Scenario: 不同候选总体

- **WHEN** 两个行级方法使用不同候选或标签状态
- **THEN** 报告不可直接排名并列出差异，不计算统一最佳方法

#### Scenario: 启发式被当作方法输出

- **WHEN** 通用结构、关键词、文件顺序或随机分数被写入某方法的行级指标
- **THEN** 该指标必须标为候选启发式基线且 `methodOutput=false`，不得进入方法能力结论

### Requirement: MLJ-06 最小样本与语言结论

每种语言 SHALL 在查看测试结果前固定最少成熟正例、最少含正例提交、最少候选行和仓库来源门槛。四个门槛 MUST 由评价代码读取并执行，MUST NOT 只写在报告 JSON 中。低于门槛的结果 MUST 标为探索性；正式语言结论 MUST 说明证据覆盖和数据来源，MUST NOT 用宏平均掩盖不足语言。单仓库语言 MUST NOT 声明未见仓库泛化。

#### Scenario: 成熟正例不足

- **WHEN** 某语言测试正例低于冻结门槛
- **THEN** 保留真实运行和指标，但标为探索性，不宣称该语言支持

#### Scenario: 含正例提交或候选行不足

- **WHEN** 行级运行的含正例提交或候选行低于冻结门槛
- **THEN** `formalEvaluation=false`、`evidenceLevel=exploratory`，并在 `formalGate` 中写明未通过项

#### Scenario: 只有单仓库

- **WHEN** 某语言只有一个固定仓库
- **THEN** 报告说明无法做未见仓库泛化，不把仓库内结果称为跨项目证据

### Requirement: MLJ-07 可续跑证据

每次语言运行 SHALL 保存输入哈希、revision、切分成员、候选摘要、预测、日志、环境、覆盖和具体阻塞。失败语言或方法 MUST NOT 阻断其他格子；续跑 MUST 复用相同哈希材料并保留原失败记录。

#### Scenario: 单个语言失败

- **WHEN** 某语言采集、标签或模型失败
- **THEN** 该格失败原因可定位，其他语言继续运行

#### Scenario: 从已有产物续跑

- **WHEN** 相同材料和配置再次运行
- **THEN** 已完成阶段不重算或覆盖，只补缺失阶段

### Requirement: MLJ-08 只读能力摘要与发布边界

产品能力接口 SHALL 只返回脱敏的研究输入、方法能力、覆盖和证据等级，MUST NOT 返回本机路径、原始候选或私有仓库信息。没有真实登记、兼容且可加载的模型时，`selectableModels` MUST 为空；研究结果不得因出现在能力摘要或公开文章中而进入用户模型选择器，也不得改变现有默认模型。

#### Scenario: 读取多语言能力

- **WHEN** 用户或匿名页面读取多语言能力摘要
- **THEN** 响应包含七语言状态、方法提交/行级能力和限制，并明确当前没有发布合格的可选模型

#### Scenario: 研究摘要存在但模型未发布

- **WHEN** 某语言有真实仓库内指标但对应模型未登记或未通过发布资格
- **THEN** 该能力仍显示为研究/探索性，用户模型选择器中不出现该模型

#### Scenario: 摘要产物失效

- **WHEN** 能力摘要文件缺失或格式无效
- **THEN** 接口返回明确失败状态，页面保留失败说明和重试入口，不补造空结果

### Requirement: MLJ-09 公开文档的四种事实

公开文档 SHALL 分别说明论文验证过、作者方法复现过、在目标语言测过和产品里可选择四种事实，并使用固定小节标识、中文搜索和脱敏的混合语言 PR 示例。文档 MUST 说明未覆盖语言、方法不提供行级、单仓库限制和未通过门槛，保留既有公开入口、搜索词与深链接。

#### Scenario: 用户搜索语言支持

- **WHEN** 用户搜索“多语言”“支持哪些语言”或“行级排序”
- **THEN** 搜索结果能打开多语言能力文章或相关既有小节，并显示真实证据等级

#### Scenario: 混合语言 PR 示例

- **WHEN** 用户阅读 Python/TypeScript/C++ 混合示例
- **THEN** 文档分别说明提交分、行级研究覆盖、静态规则、归因和未覆盖语言，不把缺失排序当作低风险

#### Scenario: 研究结果与产品可选

- **WHEN** 文档展示七语言真实指标
- **THEN** 同一页面明确该结果不等于产品可选模型，也不等于默认模型变更

### Requirement: MLJ-10 运行产物与失败续跑

每次语言或方法运行 SHALL 在开始后立即写入运行目录，成功与失败都保留 `run.json`、`metrics.json`（若已产生）、`predictions.jsonl`（若已产生）、`environment.json` 和日志。失败运行 MUST 记录失败阶段、错误码和消息；相同材料哈希、配置和命令 MUST 生成相同运行标识。重复运行 MUST 复用已完成阶段，MUST NOT 静默覆盖非空运行目录。

#### Scenario: 运行失败

- **WHEN** 某语言或方法在预处理、训练或评价阶段失败
- **THEN** 该格保留 `status=failed`、失败阶段、错误码和日志，其他格继续运行

#### Scenario: 从已有产物续跑

- **WHEN** 使用相同材料与配置再次运行
- **THEN** 已完成阶段不重算，只补缺失阶段，并保留原失败记录

#### Scenario: 运行目录非空

- **WHEN** 目标运行目录已存在且非空
- **THEN** 系统拒绝覆盖并返回明确错误，不删除已有证据

### Requirement: MLJ-11 smokeType 与证据等级

每个方法语言格 SHALL 记录 `smokeType`：`a` 为本地固定数据上的真实运行，`b` 为作者输入或作者发布表上的运行，`c` 为没有可运行输入或受样本、设备、依赖阻塞的格。`smokeType=c` 的格 MUST 给出具体 `blocker`，MUST NOT 输出伪造指标。探索性结果 MUST 与正式评价分开标记，MUST NOT 把 `a/b` 运行自动写成正式语言结论。

#### Scenario: 本地真实运行

- **WHEN** 方法在本项目固定数据上完成预处理、训练、预测和评价
- **THEN** 该格标 `smokeType=a`，并保留运行与指标身份

#### Scenario: 作者输入运行

- **WHEN** 方法使用作者权重、作者表或作者固定划分完成运行
- **THEN** 该格标 `smokeType=b`，并记录数据版本和作者协议完成度

#### Scenario: 阻塞格

- **WHEN** 方法缺少对应语言输入、编码器、权重、设备或样本
- **THEN** 该格标 `smokeType=c` 并写明阻塞阶段与可复现条件

### Requirement: MLJ-12 同批提交比较

系统 SHALL 在同一数据版本、同一测试成员和同一标签上并列可用方法的提交级结果。只有 `split.memberSha256`、测试记录数和测试正例数完全一致时，报告 MAY 标记 `sameMembers=true`；否则 MUST 输出差异并拒绝直接比较。比较 MUST 包含 AP、ROC-AUC、阈值 0.5 的精确率/召回率/F1、Recall@20%LOC、Popt、首个正例成本和混淆矩阵，MUST NOT 生成综合分或宣布最佳方法。作者权重推理、作者表变体和不同候选总体 MUST 单独报告，不进入同批比较。

#### Scenario: 同成员比较

- **WHEN** Kamei、DeepJIT 迁移版和 JITLine 迁移版使用相同 `memberSha256` 和测试规模
- **THEN** 报告并列三者的提交指标、运行标识、数据版本和迁移身份
- **AND** 不计算综合分，不标“最佳”

#### Scenario: 成员不一致

- **WHEN** 两个方法的成员指纹、测试记录数或测试正例数不同
- **THEN** 报告 `sameMembers=false`，列出差异字段并拒绝直接比较

#### Scenario: 作者权重结果

- **WHEN** DeepJIT 使用作者 OpenStack 权重推理，或 JITLine 使用作者表变体
- **THEN** 这些结果保留在作者/数据版本身份中，不进入同批提交比较

### Requirement: MLJ-13 同批行级比较身份

行级同批比较 SHALL 先在同一测试提交、同一候选总体和同一标签上建立行身份。作者表索引结果 MUST 通过固定 revision 的 `git show --unified=0` 映射到真实新侧 Git 行号，并输出 `commit/path/gitLine/side/text/label/mappingStatus`；无法唯一映射的行 MUST 标为 `ambiguous` 或 `unmatched`，MUST NOT 按文本相似度猜测。报告 MUST 同时给出共同可评分范围、完整覆盖、失败统计、`hitAtK` 与 `positiveRecallAtK` 的区别、tieRule、budgetScope 和 rounding。

#### Scenario: 行身份映射成功

- **WHEN** 作者表行能在固定 revision 的 diff 中唯一对齐
- **THEN** 输出真实 Git 行号、侧别、文本、标签和 `mappingStatus=matched`

#### Scenario: 映射失败

- **WHEN** 作者表行缺少对应文件、行号或文本不匹配
- **THEN** 标为 `ambiguous` 或 `unmatched` 并计入覆盖统计，不生成伪行号

#### Scenario: 不同候选总体

- **WHEN** 两个行级结果使用不同候选或标签状态
- **THEN** 报告声明不可直接排名，并分别给出共同可评分范围与完整覆盖

### Requirement: 外部仓库结果与产品试用边界可查

效果报告 SHALL 分开记录固定外部仓库的提交级结果、行级排序指标和真实 PR 运行覆盖，并保留 revision、成员摘要和模型身份。产品文档 MUST 说明已开放试用的任务和语言。

#### Scenario: 未达到发布门槛

- **WHEN** 试用模型已产生新提交结果但 MRQ 或 LLP 检查未达标
- **THEN** 文档标出实际试用入口和仍缺的发布证据

### Requirement: MLJ-14 外部试用包共同成员和未评分行

外部评价 SHALL 在评分前保存仓库 revision、标签窗口、成员、候选和试用权重摘要。报告 SHALL 区分每个方法的提交与行语义、完整候选与共同可评分范围。完整范围中的未评分正例 MUST 保留在分母，不能记为模型命中。

#### Scenario: 比较冻结权重
- **WHEN** 对两个外部仓库运行冻结试用包
- **THEN** 每份结果保留仓库、成员、候选、模型和观察完整度，只有共同成员可并列比较

#### Scenario: 模型未给正例打分
- **WHEN** 候选正例被截断、无法映射或无模型分
- **THEN** 完整范围的命中数不包含该行，且报告该行仍属于候选范围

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

### Requirement: MLJ-16 端到端语言验收流程

系统 SHALL 保存一次从普通用户入口完成的非 Java 端到端验收证据，覆盖至少一个 Python 仓库和一个 JavaScript 仓库，并用一个 Java 仓库作为同协议对照。每个仓库的证据 MUST 来自真实流程：在「我的数据」从公开仓库构建含文本旁车的数据版本、读取质量评价、训练可用方法、显式登记模型、执行分支分析、对一个开放 PR 打分并读取行级排序、执行缺陷预测和预测评估。

证据 MUST 固定仓库 URL、分支、revision、数据窗口、manifest SHA-256、PR 编号、base/head SHA 和模型身份。数据 MUST 记录文本过滤前后的样本身份、成熟与未成熟数量、正例数、文本覆盖和截断情况。单仓库仓库内时间切分的结果 MUST 标为仓库内研究或探索性，MUST NOT 声明未见仓库泛化。

#### Scenario: 读取端到端证据

- **WHEN** 用户打开算法库的「多语言证据」
- **THEN** 页面显示本次验证的仓库、语言、样本与正例、文本身份和五种方法状态
- **AND** 仓库、revision、数据窗口、manifest 哈希和 PR 快照身份可核对

#### Scenario: 单仓库结果

- **WHEN** 某语言只有一个验证仓库
- **THEN** 报告标明仓库内时间切分和单仓库限制
- **AND** 不把该结果写成跨项目泛化

### Requirement: MLJ-17 端到端方法结果与真实失败

端到端证据 MUST 逐方法记录状态、冻结测试分区的 AP、ROC-AUC、Recall@20% LOC、Popt、训练耗时和失败原因；不可用或训练失败的方法 MUST 保留具体错误或阻塞原因，MUST NOT 用其他模型或另一数据版本替代。证据 MUST 区分采集降级与方法失败。

证据 SHALL 只进入只读能力摘要和公开文档，MUST NOT 进入 `selectableModels`、改变默认模型、发布资格或用户模型选择。

#### Scenario: 方法不可用

- **WHEN** 某仓库的语义方法因文本缺失或材料不可用而失败
- **THEN** 证据保留该方法的失败阶段和原因
- **AND** 其他方法继续运行，不用其他模型替代

#### Scenario: 证据进入模型选择

- **WHEN** 端到端证据出现在能力摘要或公开文档中
- **THEN** `selectableModels` 仍为空，默认模型和用户模型选择不变

### Requirement: MLJ-18 统一测试成员与统计区间

多方法提交级比较 SHALL 先建立“所有参与方法都能评分”的同一测试成员交集，并在该交集上重新报告 AP、ROC-AUC、Recall@20% LOC 和 Popt。原始测试分区结果 MUST 继续保留；统一交集结果 MUST 与原始结果并列展示，并写明交集记录数、正例数、成员哈希和未进入交集的原因。交集为空或任一方法缺少成员时 MUST 明确失败，MUST NOT 用零分、其他方法或另一数据版本替代。

每个指标 SHALL 报告固定种子、1000 次提交级有放回 bootstrap 的 95% 置信区间。报告 SHALL 同时给出相对时间倒序基线和固定种子随机顺序基线的配对差值区间。模型与基线的边际区间有重叠时，结论 MUST 只写“无显著差异”；不重叠且配对差值区间不包含 0 时才 MAY 写优于或低于。重复抽中的提交 MUST 以副本保留，MUST NOT 因重复标识被合并。

#### Scenario: 读取统一交集结果

- **WHEN** 五种方法在同一数据版本上完成训练和评分
- **THEN** 报告显示统一交集的记录数、正例数、成员哈希和五个方法的四项指标
- **AND** 原始测试分区指标仍可单独读取，两个口径不被混用

#### Scenario: 区间重叠

- **WHEN** 某方法的指标区间与基线区间重叠
- **THEN** 该指标对基线的结论为“无显著差异”
- **AND** 即使点估计方向看起来更好或更差，也不写成显著优于或低于

#### Scenario: 交集或成员缺失

- **WHEN** 某个方法没有测试成员，或各方法没有共同可评分提交
- **THEN** 评价明确失败并指出缺失方法或空交集
- **AND** 不生成零分、替代方法或伪造区间

### Requirement: MLJ-19 扩大样本与长窗口构建

三个固定仓库的验证 SHALL 在查看结果前固定更长的时间窗口，使每个仓库的冻结测试正例达到至少 30。实际结束日期受分支 HEAD 限制时，证据 MUST 记录实际窗口、revision、样本、正例、成熟与未成熟数量；未达到 30 的仓库 MUST 保留真实结果并写明缺口，MUST NOT 通过修改切分比例、替换样本或选择好看窗口来凑数。

长窗口构建 SHALL 记录实际耗时和时限处理。构建与分支分析执行时限 MAY 通过环境变量覆盖，默认值 MUST 保持 600 秒；超过默认时限但可完成的公开仓库构建 MUST 在证据中说明使用的显式时限，MUST NOT 把超时中断写成成功。

#### Scenario: 测试正例达到门槛

- **WHEN** 某仓库扩大窗口后的冻结测试分区包含至少 30 个正例
- **THEN** 证据记录窗口、revision、样本和正例，并把该结果标为仓库内研究而不是探索性样本不足

#### Scenario: 长窗口超过默认时限

- **WHEN** 构建或分支分析超过默认 600 秒
- **THEN** 使用显式覆盖的时限继续执行，或保留超时失败原因
- **AND** 证据写明实际时限、耗时和是否完成

### Requirement: MLJ-20 固定 PR 全覆盖

端到端证据的固定 PR SHALL 选择每个提交都至少触及一个非文档、非测试代码文件的公开 PR。证据 MUST 记录 PR 编号、base/head SHA、提交总数、已评分提交数和行级覆盖；提交评分覆盖不完整时 MUST 标为不完整并写明未评分提交，MUST NOT 删除提交、改写文件列表或把未评分写成分数。

#### Scenario: 全部提交触及代码

- **WHEN** 固定 PR 的每个提交都至少修改一个代码文件
- **THEN** 提交评分覆盖完整，证据显示已评分提交数等于提交总数
- **AND** 文档、测试或 CI 文件可以同时存在，但不作为该提交被评分的唯一原因

#### Scenario: 覆盖不完整

- **WHEN** 某个提交只修改文档、测试或 CI 文件
- **THEN** 该提交保留为未评分并写明原因
- **AND** 该 PR 不被写成全覆盖证据
