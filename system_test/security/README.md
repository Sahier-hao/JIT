# 课程安全材料离线核验与整改台账

本目录只处理仓库内已有的安全导出文件和课程要求，不执行 SonarQube/ZAP 扫描、不发起网络请求、不探测漏洞，也不生成或替代真实报告。未提供真实材料时保持缺失状态，不用占位文件或合成样例冒充已测。

## 文件

- `expected-materials.json`：离线材料清单，声明报告路径、格式、证据目录、provenance 路径、必需章节与内容标记；路径与验收交付物盘点脚本一致。
- `remediation-ledger.json`：整改台账，当前 `entries` 为空。空台账不代表系统没有问题，只有导入已核实报告中的发现项后才登记条目。
- `scripts/verify_security_evidence.py`：只读核验器，只向标准输出写 JSON 或文本，不创建或修改文件。
- `tests/test_verify_security_evidence.py`：在临时目录用合成非真实样例覆盖四态、路径越界、哈希不符、台账规则、只读性与输出脱敏。

## 期望材料位置

| 工具 | 报告 | 截图与来源绑定 |
|---|---|---|
| SonarQube 静态扫描 | `system_test/security/sonarqube-report.pdf` | `docs/evidence/security/sonarqube/`（含 `provenance.json` 与截图） |
| OWASP ZAP 动态扫描 | `system_test/security/zap-report.html` | `docs/evidence/security/zap/`（含 `provenance.json` 与截图） |

在真实报告提供前不创建上述报告、证据目录或 `provenance.json`。

## 状态

| 状态 | 含义 |
|---|---|
| `missing` | 报告与证据材料均不存在 |
| `empty_placeholder` | 存在零字节/仅空白文件、无页面 PDF、空 HTML 或短小占位文本 |
| `unverified` | 存在部分材料，但格式无效、内容标记缺失、provenance 缺失或不一致、必需章节未确认、哈希不匹配或截图不足 |
| `verified` | 报告格式有效且非占位，provenance 中报告路径与 SHA-256 匹配，全部必需章节为 true，至少一张有效截图存在且哈希匹配 |

`verified` 表示离线结构与来源绑定一致，不替代人工确认报告由真实扫描生成。PDF 正文通常压缩，脚本不解析章节文本，必需章节由 `provenance.json` 逐项确认为 true；缺少 provenance 时保持 `unverified`。

## provenance.json 字段

```json
{
  "format": "security-evidence-provenance-v1",
  "tool": "sonarqube 或 zap",
  "scanned_target": "扫描目标说明",
  "scanned_at": "YYYY-MM-DD 或 ISO 8601 时间",
  "source": "导出工具与版本或导出方式",
  "report": {
    "path": "system_test/security/sonarqube-report.pdf",
    "sha256": "<报告文件 SHA-256>"
  },
  "screenshots": [
    {
      "path": "docs/evidence/security/sonarqube/<screenshot>.png",
      "sha256": "<截图 SHA-256>"
    }
  ],
  "required_sections": {
    "scan_overview": true,
    "quality_gate": true,
    "issues_by_severity": true,
    "coverage": true,
    "duplication": true
  }
}
```

所有路径必须为仓库相对 POSIX 路径，不得使用绝对路径、反斜杠、盘符或 `..`。ZAP 的必需章节为 `scan_target`、`alerts_by_risk_and_confidence`、`request_response_evidence`、`remediation_advice`。截图须为有效的 PNG、JPEG、GIF 或 WebP 文件。可提交的报告和截图不得包含真实请求响应原文、凭据或个人信息。

## 整改台账规则

- `format` 固定为 `security-remediation-ledger-v1`；`entries` 为条目数组。
- 条目字段：`id`、`source`（`sonarqube` 或 `zap`）、`severity`（阻断/严重/一般/提示）、`title`、`status`（`open` / `fixed` / `accepted-exception`），以及可选的 `remediation`、`exception_reason`、`verification`。
- `id` 不得重复；文本字段不得为占位内容。
- 阻断、严重、一般条目至少填写修复说明或例外理由；`fixed` 条目须同时填写修复说明与复验说明；`accepted-exception` 条目须填写例外理由。
- 条目来源工具材料必须为 `verified`，否则列为不受支持条目且整体不就绪。
- 不自动把 SonarQube/ZAP 原始严重级别映射为课程四级；登记时由人工映射并保留标题或规则文本以便追溯。

## 命令

```bash
python system_test/security/scripts/verify_security_evidence.py --format text
python system_test/security/scripts/verify_security_evidence.py --format json
python -m pytest system_test/security/tests -q --basetemp=D:/tmp/pytest-jit-security
```

退出码：`0` 表示两个工具均为 `verified` 且台账无结构或来源问题；`1` 表示材料未就绪或台账存在问题；`2` 表示清单配置无效或参数错误。核验器输出只含仓库相对路径与问题代码。
