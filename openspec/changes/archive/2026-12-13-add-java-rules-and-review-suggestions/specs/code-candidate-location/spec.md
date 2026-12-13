# code-candidate-location Specification

## ADDED Requirements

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
