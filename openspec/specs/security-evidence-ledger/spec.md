# security-evidence-ledger Specification

## Purpose

定义课程安全材料的离线清单、四态完整性核验、证据绑定路径安全、整改台账分级与合成测试隔离；默认路径与验收交付物盘点兼容，不执行扫描，材料未提供时不冒充已测。

## Requirements

### Requirement: SEL-01 离线安全材料清单与验收路径兼容

系统 SHALL 在 `system_test/security/expected-materials.json` 声明课程要求的 SonarQube 静态扫描与 OWASP ZAP 动态扫描材料，默认路径 MUST 与验收交付物盘点一致：`system_test/security/sonarqube-report.pdf`、`docs/evidence/security/sonarqube`、`system_test/security/zap-report.html`、`docs/evidence/security/zap`。清单与核验 MUST 只处理仓库内现有导出文件，MUST NOT 执行扫描、网络请求或漏洞探测；材料未提供时 MUST 报告缺失，MUST NOT 以占位文件或合成样例冒充已测。

#### Scenario: 默认路径与验收盘点一致
- **WHEN** 审核者读取 `expected-materials.json`
- **THEN** SonarQube 报告与证据目录、ZAP 报告与证据目录的路径与验收盘点脚本声明的路径完全一致

#### Scenario: 未提供真实材料
- **WHEN** 仓库不存在报告、截图、provenance 或整改材料
- **THEN** 核验器把对应工具标为 `missing`，整体 `ready` 为 false，不创建任何报告文件

### Requirement: SEL-02 四态判定与报告完整性

系统 SHALL 把每个工具的安全材料归为 `missing`（缺失）、`empty_placeholder`（空占位）、`unverified`（未核实）、`verified`（已核实的完整真实报告）之一。`missing` 表示报告与证据均不存在；`empty_placeholder` 表示存在零字节或仅空白文件、无页面 PDF、空 HTML 或短小占位文本；`unverified` 表示存在部分材料，但格式无效、内容标记缺失、provenance 缺失或不一致、必需章节未确认为真、哈希不匹配或截图不足；`verified` 仅当报告格式有效且非占位、`provenance.json` 的报告路径与 SHA-256 匹配实际文件、全部必需章节确认为真、至少一张有效截图存在且哈希匹配。

#### Scenario: 空占位文件
- **WHEN** 报告路径存在零字节文件、无页面 PDF 或仅含“待补充”等占位文本的 HTML
- **THEN** 该工具状态为 `empty_placeholder`

#### Scenario: 存在报告但绑定不完整
- **WHEN** 报告格式有效，但缺少 provenance、章节未确认、截图缺失或哈希不匹配
- **THEN** 该工具状态为 `unverified` 并列出具体问题代码

#### Scenario: 完整材料
- **WHEN** 报告格式有效且内容标记齐全，provenance 全部字段有效，哈希与截图匹配，必需章节均为 true
- **THEN** 该工具状态为 `verified`

### Requirement: SEL-03 证据绑定路径安全与只读输出

`provenance.json` MUST 使用仓库相对路径；核验器 MUST 拒绝绝对路径、反斜杠、盘符或包含 `..` 的越界路径。核验器 MUST 只读，不得创建或修改仓库文件；输出 MUST 只包含仓库相对路径与问题代码，MUST NOT 包含本机绝对路径、真实请求响应原文、个人信息或凭据。

#### Scenario: 路径越界
- **WHEN** provenance 中的报告或截图路径为绝对路径或包含 `..`
- **THEN** 核验器报告路径无效并把该工具归为 `unverified`

#### Scenario: 只读运行
- **WHEN** 对一个包含合成材料的临时仓库执行核验
- **THEN** 运行前后文件集合与内容不变，标准输出不出现本机绝对路径

### Requirement: SEL-04 整改台账分级与来源约束

整改台账 `system_test/security/remediation-ledger.json` SHALL 记录每条发现项的 `id`、`source`、`severity`、`title`、`status`、`remediation`、`exception_reason`、`verification`，其中 `severity` 取阻断、严重、一般、提示之一，`status` 取 open、fixed、accepted-exception 之一。阻断、严重、一般条目 MUST 至少具备非空修复说明或例外理由；`fixed` MUST 同时具备修复说明与复验说明；`accepted-exception` MUST 具备例外理由；同一发现项 ID MUST NOT 重复；条目的 `source` 对应工具 MUST 为 `verified`，否则列为不受支持。空台账 MUST NOT 被解释为系统不存在发现项。

#### Scenario: 合规台账条目
- **WHEN** 条目严重级别为严重且提供修复说明与复验记录，状态为 fixed，来源工具已核实
- **THEN** 台账校验通过并计入汇总

#### Scenario: 中高等级缺少说明
- **WHEN** 阻断、严重或一般条目缺少修复说明且没有例外理由，或 fixed 条目缺少复验说明
- **THEN** 台账校验失败并指出具体条目与字段

#### Scenario: 来源报告未核实
- **WHEN** 台账条目引用的工具材料状态为 missing、empty_placeholder 或 unverified
- **THEN** 该条目列为不受支持且整体 `ready` 为 false

#### Scenario: 空台账
- **WHEN** 两个工具均已核实且台账条目为空
- **THEN** 输出标记台账为空且不推导“零问题”

### Requirement: SEL-05 合成测试与不冒充真实材料

测试 SHALL 只在临时目录中使用合成非真实样例覆盖缺失、空占位、未核实、完整有效材料与台账规则，MUST NOT 在仓库约定报告路径写入合成样例，MUST NOT 提交敏感原件、真实请求、个人信息或模拟报告冒充成果。

#### Scenario: 合成样例隔离
- **WHEN** 执行安全材料相关测试
- **THEN** 全部合成 PDF、HTML、PNG、provenance 与台账只写入临时目录，仓库内真实报告路径保持未创建

#### Scenario: 当前仓库如实记录缺口
- **WHEN** 对当前仓库运行核验器并归档输出
- **THEN** 输出如实标明缺失状态与 `ready` 为 false，且不声称已执行扫描
