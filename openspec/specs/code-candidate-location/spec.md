# code-candidate-location Specification

## Purpose
让审查者看到与固定代码版本绑定、可复核的静态分析候选位置，并明确其与模型风险、缺陷概率和自动修复的区别。

## Requirements

### Requirement: CCL-01 候选位置与证据

系统 SHALL 为固定 PR 快照生成候选位置，每条 MUST 绑定基准或目标侧、文件路径、行号、规则标识、规则版本、消息和可复核证据。候选 MUST 来自实际执行的分析器或固定规则；分析器需要完整文件内容时，MUST 先取得该侧固定 SHA 的内容。分析器不可用、文件不支持、内容未取得或读取失败时 MUST 明确说明，MUST NOT 生成示例位置或猜测行号。

#### Scenario: 生成候选位置

- **WHEN** 对一个固定快照的已取得内容执行受支持的静态分析
- **THEN** 每条候选包含侧别、路径、行号、规则标识与版本、消息和证据，并绑定该快照

#### Scenario: 内容未取得

- **WHEN** 快照只有补丁、完整文件内容尚未取得
- **THEN** 候选状态为未分析并说明原因，不生成候选或猜测行号

#### Scenario: 分析器不可用

- **WHEN** 分析器缺失、版本不兼容或文件无法读取
- **THEN** 返回明确原因和覆盖范围，不生成候选或伪造位置

#### Scenario: 从命中位置查看源码

- **WHEN** 用户在 PR 预览或工作单检查当前文件，或重开同一固定版本
- **THEN** Diff 中存在的候选行 SHALL 在对应行号处显示标记，点击可查看命中证据与修复建议
- **AND** 点击 Diff 范围外的候选 SHALL 读取相同快照和侧别的源码并跳到原行，超过可读范围时说明原因

### Requirement: CCL-02 与模型风险分离

候选位置 MUST 作为独立线索展示，MUST NOT 被换算成行级缺陷概率、提交分数或 PR 整体风险；模型分数也 MUST NOT 被表述为候选位置。两者同时存在时 MUST 分别标注来源、版本和覆盖范围。

#### Scenario: 同时展示两类线索

- **WHEN** 同一 PR 既有模型提交分数又有静态候选位置
- **THEN** 页面分别显示两类线索及各自来源，不合并成单一风险值

#### Scenario: 候选位置缺少模型分数

- **WHEN** 某文件只有候选位置而没有模型分数
- **THEN** 页面保留候选位置并说明模型未覆盖，不把缺失分数当作低风险

### Requirement: CCL-03 人工确认与证据保留

审查者 SHALL 能对候选位置标记确认、驳回或暂缓，并 MUST 填写理由。状态变化 MUST 保留原候选、证据、版本和理由；系统 MUST NOT 因新提交、新分数或候选消失自动解决人工判断。

#### Scenario: 驳回候选

- **WHEN** 审查者把一条候选标记为驳回并填写理由
- **THEN** 原候选和证据保留，状态为驳回，后续轮次仍可核对

#### Scenario: 新版本不自动解决

- **WHEN** 作者推送新提交或重新分析
- **THEN** 原人工判断保持，新轮次单独记录候选变化

### Requirement: CCL-04 覆盖范围与不支持内容

系统 SHALL 记录实际分析的文件、跳过的文件、支持的语言和规则版本。二进制、生成文件、超大文件或不支持的语言 MUST 明确标记为未覆盖，MUST NOT 计为无候选或无缺陷。

#### Scenario: 部分文件未分析

- **WHEN** 快照中有二进制或不支持语言的文件
- **THEN** 覆盖说明列出未分析文件和原因，候选结果不声称覆盖全部文件

#### Scenario: 多个文件的检查结果可恢复

- **WHEN** 用户依次检查同一固定版本的多个文件，然后切换页面或重开该版本
- **THEN** 文件列表 SHALL 恢复各文件的覆盖结果并区分规则命中、无命中和未覆盖
- **AND** 新版本的覆盖和可疑行 MUST 使用该新版本独立的检查结果

### Requirement: CCL-05 不自动修复

首版 MUST NOT 自动生成或应用修复补丁。若后续提供修复建议，MUST 单独标注为建议，MUST 在隔离环境验证并由用户明确确认后才能使用，MUST NOT 把建议表述为已修复或已通过测试。

#### Scenario: 没有修复建议

- **WHEN** 审查者打开一条候选位置
- **THEN** 页面只显示位置、证据和人工处理入口，不显示自动补丁或已修复结论

### Requirement: CCL-06 针对性修复建议

系统 SHALL 为语义明确的规则候选提供针对性修复建议，包含问题证据、建议修改位置、修改理由与必要的人工确认项。建议 MUST 因规则而异，MUST NOT 把不同规则统一替换成另一个不等价实现。系统 MUST NOT 自动修改源码、自动提交修复、自动评论 PR 或把建议表述为已修复或已通过测试；只有在语义明确且上下文充分时 MAY 提供可核对的前后示例或补丁预览。

#### Scenario: 可变默认参数建议

- **WHEN** 候选规则为可变默认参数
- **THEN** 建议说明共享状态风险并给出以 `None` 为默认、在函数体内创建可变的示例

#### Scenario: 裸 except 建议

- **WHEN** 候选规则为裸 except
- **THEN** 建议说明吞掉异常的风险并给出指明具体异常类型的示例

#### Scenario: eval/exec 建议

- **WHEN** 候选规则为 eval 或 exec
- **THEN** 建议要求核对输入来源并给出不执行字符串的替代方向，不统一替换成另一个动态执行函数

#### Scenario: 不自动修复

- **WHEN** 用户查看修复建议
- **THEN** 源码、工作单结论和远端 PR 保持不变，应用修改需要用户自行确认

### Requirement: CCL-07 建议加入问题草稿

审查者 SHALL 能把一条候选及其建议加入既有问题或结论草稿，并复用确认、驳回、暂缓与恢复能力。草稿条目 MUST 记录候选绑定的快照、侧别、路径、行号、规则版本和建议摘要；重复分析 MUST NOT 重复堆叠同一候选，MUST 保留已有的人工判断。

#### Scenario: 加入草稿

- **WHEN** 审查者把候选建议加入问题草稿
- **THEN** 草稿条目记录候选身份与建议摘要，可继续编辑、确认、驳回、暂缓或恢复
- **AND** 草稿中的证据 SHALL 可点击返回候选绑定的原版本、侧别、文件与行号

#### Scenario: 重复分析

- **WHEN** 对同一快照重复执行候选分析
- **THEN** 相同候选不重复生成草稿条目，已有判断保持不变

#### Scenario: 快照更新

- **WHEN** PR 快照更新后原候选不再出现
- **THEN** 原草稿条目与其行号保持原快照引用，不静默迁移到新行

### Requirement: CCL-PRV 只读预览直接分析候选

PR 只读预览 SHALL 允许对当前快照的受支持文件直接执行静态候选分析并展示候选、证据、建议与覆盖原因，不需要先创建个人工作单。候选结果 MUST 仍属共享分析事实，MUST NOT 混入个人判断。

#### Scenario: Python 文件候选
- **WHEN** 用户在只读预览中对 Python 文件点击“检查当前文件”
- **THEN** 显示候选位置、规则、证据和修复建议，不创建个人草稿

#### Scenario: 不支持语言
- **WHEN** 对 Rust、TypeScript 等未支持文件执行候选分析
- **THEN** 明确显示未覆盖及原因，不显示示例位置

### Requirement: CCL-AUTO 首次加入问题创建工作单

用户在只读预览中把候选加入问题草稿时，系统 SHALL 自动创建当前固定快照的个人工作单并保存该问题；已有工作单 MUST 直接复用，不得丢失先前判断。确认、驳回与暂缓仍在工作单中完成。

#### Scenario: 首次加入问题
- **WHEN** 用户在没有工作单时把候选加入问题草稿
- **THEN** 自动创建工作单并保存问题，不要求先点“创建审查工作单”

#### Scenario: 已有工作单
- **WHEN** 用户已有当前快照的工作单
- **THEN** 直接写入该工作单，旧判断保留

### Requirement: CCL-COMPLETE 完整候选总体上的定位指标

代码候选定位 SHALL 在事先声明的完整候选总体上评价，并与抽样研究结果分开报告。指标 MUST 表述为弱标签上的排名评价，未获人工复核前 MUST NOT 声称真实缺陷检出率；并列、预算取整与无正例提交的处理 MUST 明确记录。

#### Scenario: 查看完整候选定位结果

- **WHEN** 用户查看一轮完整候选评价
- **THEN** 报告候选规模、正例覆盖、排除数、IFA 与预算召回，并标明标签为弱标签

#### Scenario: 无正例提交

- **WHEN** 某个提交的候选组不含正例
- **THEN** 该组数量与处理方式单独报告，不删除或补造正例

### Requirement: CCL-08 高置信 Python 规则扩展

静态候选分析 SHALL 在原有可变默认参数、裸 except、eval/exec 规则之外，识别显式 `subprocess` shell、缺少 Loader 的 `yaml.load`、显式关闭 requests TLS 校验和 `tempfile.mktemp`。每条规则 MUST 有稳定的规则标识、标题、理由、人工核对项和可核对示例；没有明确模板时 MUST 不生成建议。

#### Scenario: 新规则命中

- **WHEN** Python 文件显式使用 `shell=True`、无 Loader 的 `yaml.load`、`verify=False` 或 `tempfile.mktemp`
- **THEN** 返回对应规则、证据、位置和规则专用建议

#### Scenario: 反例

- **WHEN** 调用显式传入安全 Loader、保持证书校验、使用原子临时文件接口或未开启 shell
- **THEN** 对应新规则不生成候选

#### Scenario: 没有模板

- **WHEN** 规则标识没有登记建议模板
- **THEN** 建议为空，不编造通用修复

### Requirement: CCL-09 规则版本隔离

规则或分析器升级 SHALL 使用新的版本标识，旧候选 MUST 保留在旧版本下。系统读取旧结果时 MUST 按旧版本返回并明确标记为 legacy，MUST NOT 与当前规则结果混列、静默重算或把新规则追加到历史结果。

#### Scenario: 读取旧结果

- **WHEN** 某快照只有旧规则结果
- **THEN** 返回旧版本候选、规则版本和 legacy 状态
- **AND** 页面标注旧规则结果未重算

#### Scenario: 生成新结果

- **WHEN** 用户重新检查当前快照
- **THEN** 新结果写入当前分析器与规则版本，旧版本记录保持可读且不参与当前列表

### Requirement: CCL-10 Java 静态规则包

静态候选分析 SHALL 为固定 PR 快照中的 Java 文件执行独立规则包 `java-rules-v1`，规则版本 MUST 独立于 Python 规则。首版 MUST 至少覆盖：空 catch 块；捕获 `Exception` 或 `Throwable` 后未重新抛出或记录的吞掉模式；字符串使用 `==` 或 `!=` 比较；IO、流或连接未使用 try-with-resources 且未看到 `close()`；`printStackTrace()`；在装箱类型变量或字符串字面量上 `synchronized`；`变量.equals("常量")` 的空指针风险顺序；循环内使用 `+=` 拼接字符串。每条规则 MUST 有稳定的规则标识、中文标题、理由、人工核对项、可核对的前后示例和行号证据；规则命中 MUST NOT 表述为缺陷概率或已确认缺陷。

#### Scenario: Java 规则命中

- **WHEN** Java 文件包含空 catch、字符串 `==`、`printStackTrace()` 等受支持模式
- **THEN** 返回对应规则标识、行号、源码证据、中文标题、理由和前后示例

#### Scenario: 反例不命中

- **WHEN** Java 文件使用非空 catch、`Objects.equals`、try-with-resources、结构化日志或专用锁对象
- **THEN** 对应规则不生成候选

### Requirement: CCL-11 Java 解析边界

Java 解析器 MUST 使用纯 Python、无原生编译的依赖。解析器不可用时 MUST 标记 `parser-unavailable`；单个文件解析失败时 MUST 标记 `parse-failed` 并在界面显示“Java 源码解析失败”。系统 MUST NOT 静默跳过、猜测行号或把解析失败计为无命中，其他文件的分析结果和覆盖范围 MUST 不受影响。

#### Scenario: 文件无法解析

- **WHEN** Java 文件使用解析器不支持的语法或内容损坏
- **THEN** 该文件标记 `parse-failed`，界面显示“Java 源码解析失败”
- **AND** 其他文件的分析结果和覆盖范围不受影响

#### Scenario: 解析器不可用

- **WHEN** 运行环境没有安装 Java 解析依赖
- **THEN** Java 文件标记 `parser-unavailable` 并显示原因
- **AND** Python 规则、模型分数和代码阅读继续可用

### Requirement: CCL-12 多分析器覆盖与版本隔离

系统 SHALL 为每个文件记录适用的语言、分析器版本、规则版本和覆盖状态。同一固定快照的不同语言文件 MUST 可以由不同分析器版本分别分析；Java 结果 MUST NOT 使既有 Python 候选失效或重算。读取旧结果时 MUST 按文件选择当前语言分析器版本，只有旧版本覆盖的文件标为 legacy；候选 MUST 只来自被选中的那一版，MUST NOT 把新规则结果追加到旧版本或混列不同版本。

不支持语言、内容缺失、内容不完整和解析失败 MUST 分别保留独立原因；未覆盖 MUST NOT 计为无候选或无缺陷。响应 MUST 返回逐文件的分析器版本、规则版本和状态，并允许同一快照同时存在多个规则集。

#### Scenario: 同一快照混合语言

- **WHEN** 同一 PR 快照分别检查 Python 文件和 Java 文件
- **THEN** Python 候选写入 Python 分析器版本，Java 候选写入 `java-rules-v1`
- **AND** 两类候选、覆盖和规则版本分别返回，互不覆盖

#### Scenario: 读取旧 Python 结果

- **WHEN** 快照只有旧 Python 规则结果而没有 Java 结果
- **THEN** Python 结果按其原版本返回，界面标注 legacy
- **AND** Java 文件保持未检查状态，不复用 Python 结果

#### Scenario: 不支持文件

- **WHEN** 对 TypeScript、Rust 等不支持文件执行检查
- **THEN** 覆盖记录保留 `unsupported-language`，界面说明仅支持 Python 与 Java
- **AND** 不显示示例位置或伪造候选
