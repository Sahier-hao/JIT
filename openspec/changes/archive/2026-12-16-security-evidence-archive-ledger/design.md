## Context

课程考核说明要求系统测试提交 SonarQube 静态扫描与 OWASP ZAP 动态扫描报告，扫描结果逐条分级（阻断/严重/一般/提示），对中高危问题给出修复说明或例外理由，并保留截图。现有验收交付物盘点脚本约定安全材料路径为 `system_test/security/sonarqube-report.pdf`、`docs/evidence/security/sonarqube`、`system_test/security/zap-report.html`、`docs/evidence/security/zap`。仓库当前没有这些导出材料。

## Goals / Non-Goals

Goals:
- 对现有或后续提供的导出文件做纯离线清单与完整性核对，不执行扫描。
- 四种状态严格区分；缺失时明确为缺失，不生成假报告或假发现。
- 提供可校验的整改台账结构与来源交叉检查，路径兼容验收盘点脚本。
- 合成测试覆盖缺失、空占位、未核实和完整材料。

Non-Goals:
- 不执行 SonarQube 或 ZAP 扫描，不探测漏洞，不提供攻击方法或载荷。
- 不解析真实报告正文生成发现项，不代写课程人工测试计划、总结或验收结论。
- 不提交真实请求/响应原文、敏感原件、个人信息或凭据。

## Decisions

- **单一清单 `expected-materials.json`**：声明两个工具的报告路径、格式、证据目录、provenance 路径、必需章节和内容标记；默认路径与验收盘点一致。后续扩展工具只需修改清单。
- **证据绑定**：报告与截图的归属通过证据目录内的 `provenance.json` 记录 SHA-256、扫描目标、扫描时间、来源以及必需章节确认。校验器核对文件字节哈希、截图图片签名和路径不越出仓库根，拒绝绝对路径与 `..`。这是离线结构与一致性核验，不替代人工对报告真实性的确认。
- **四态判定**：无任何材料为 `missing`；零字节文件、无页面 PDF、空或占位 HTML 为 `empty_placeholder`；有文件但格式无效、provenance 缺失或不一致、章节未确认、截图缺失或哈希不匹配为 `unverified`；全部通过为 `verified`（已核实的完整真实报告）。报告正文为二进制或压缩内容时只校验格式与内容标记，不提取章节文本；章节由 `provenance.json` 逐项确认为真。
- **整改台账**：`remediation-ledger.json` 条目包含 `id`、`source`、`severity`、`title`、`status`、`remediation`、`exception_reason`、`verification`；严重级别取阻断/严重/一般/提示。阻断、严重、一般必须有修复说明或例外理由；`fixed` 还需修复说明和复验说明；`accepted-exception` 需例外理由；条目来源工具必须为 `verified`，否则列为不受支持。空台账在输出中标记 `empty`，不推导为“零问题”。
- **只读校验器**：脚本只写标准输出，不创建目录或修改文件；输出只含仓库相对路径与问题代码，不含本机绝对路径。`ready` 仅在两个工具均为 `verified` 且台账无结构或来源问题时为真；退出码 0、1、2 分别表示就绪、未就绪、清单配置错误。
- **合成测试**：测试在临时目录构造最小合成 PDF、HTML、PNG、provenance 和台账，断言四态、路径越界、哈希不符、台账规则、只读性与输出脱敏；仓库真实报告路径始终不写入合成样例。

## Risks / Trade-offs

- 离线核验只能证明文件结构完整且与 `provenance.json` 声明一致，不能独立证明报告由真实扫描产生；最终真实性由材料提供者与人工确认，规格中保留该边界。
- PDF 正文通常压缩，脚本不解析 PDF 文本提取章节；必需章节由 `provenance.json` 布尔确认并与文件哈希绑定，人工仍需核对报告内容。缺少 provenance 时保持 `unverified`。
- 不自动把 SonarQube 或 ZAP 原始严重级别映射为课程四级，避免因工具版本差异误分级；台账填写时由人工映射并保留标题与规则文本以便追溯。
