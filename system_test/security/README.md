# 课程安全材料离线核验与整改台账

本目录保存 2026-12-18 真实执行的 SonarQube SAST 与 OWASP ZAP DAST 报告、2026-12-23 同参数重扫补录的 SonarQube 48 条全量明细、离线核验器与整改台账。核验器只做离线结构与来源绑定检查，不执行扫描、不发起网络请求、不探测漏洞；`verified` 不替代人工确认报告真实性与逐条整改。2026-12-23 经负责人荀浩确认，整改台账 53 条已按 `accepted-exception`（已接受例外）收口并逐条填写 `exception_reason`（未修改产品代码、无 `fixed`）；盘点脚本 `security_authenticity_review` 仍按固定口径记 `pending-signature`，待人工签核流程补记。

## 文件

- `sonarqube-report.pdf`、`zap-report.html`（含 `2026-12-18-ZAP-Report-/` 资源目录）：2026-12-18 真实扫描报告；对应 provenance 位于仓库 `docs/evidence/security/sonarqube/`、`docs/evidence/security/zap/`（未随交付包打包），真实截图已导出到 `screenshots/`。
- `sonarqube-issues-full.json`、`sonarqube-issues-full.md`、`sonarqube-rescan-20261223-metadata.json`（脱敏）：2026-12-23 用相同 SonarQube Community Build 26.12.0.136340 + SonarScanner 7.1.0.4889、相同排除规则对提交 `6aa850b6` 重扫导出的 48 条全量明细与扫描元数据；总数、severity、type、MQR 维度与工时与 2026-12-18 旧报告口径逐项一致，旧 PDF 第 4 条行号确认为 `deepjit.py:246`。
- `screenshots/sonarqube/`（4 张：2026-12-18 原始 2 张 + 2026-12-23 重扫 2 张）与 `screenshots/zap/`（5 张）：原始 2 张来自分支 `09c15094` 的 `docs/evidence/security/` 真实扫描截图，已核对 PNG 文件头、尺寸、文件大小与 SHA-256（与 provenance 一致）；重扫 2 张为 2026-12-23 对重扫实例页面实际截取；清单见下方“截图证据”。
- `expected-materials.json`：离线材料清单，声明报告路径、格式、证据目录、provenance 路径、必需章节与内容标记；路径与验收交付物盘点脚本一致。
- `remediation-ledger.json`：整改台账，共 53 条：5 条 ZAP 发现（zap-001～zap-005，一般 2、提示 3）与 48 条 SonarQube 发现（sonar-001～sonar-048，与 `SONAR-01`～`SONAR-48` 一一对应；阻断 1、严重 11、一般 33、提示 3），2026-12-23 经负责人荀浩确认按原则 A 全部收口为 `accepted-exception`（已接受例外），阻断/严重/一般条目均带 `remediation`（修复说明）并逐条填写 `exception_reason`（例外理由），保留修复建议，无 `fixed`。
- `scripts/verify_security_evidence.py`：只读核验器，只向标准输出写 JSON 或文本，不创建或修改文件。
- `tests/test_verify_security_evidence.py`：在临时目录用合成非真实样例覆盖四态、路径越界、哈希不符、台账规则、只读性与输出脱敏。
- `安全问题分级与处置.md` / `安全问题分级与处置.xlsx`：SonarQube 48 条问题与 ZAP 5 条告警的逐条分级、课程四级映射与处置建议（`[AI生成]` 底稿，已人工审核（审核人：荀浩，2026-12-22）；2026-12-23 同参数重扫补录 SonarQube 48 条全量明细并逐条分级；2026-12-23 整改/例外处置完成（审核人：荀浩，2026-12-23；53 条均 accepted-exception，未改产品代码、无 fixed）；提示词见 `../prompts/system_security_triage_01.md` 与 `../prompts/security_remediation_01.md`）。

## 截图证据

| 相对路径（相对本目录 `security/`） | 尺寸 | 字节数 | SHA-256 |
|---|---|---:|---|
| `screenshots/sonarqube/sonarqube-dashboard.png` | 1440×1000 | 158,899 | `7d3a70c07afe8296cb6005e25df6bd86345491a84793ae61f8ae91fa0c32a55b` |
| `screenshots/sonarqube/sonarqube-issues.png` | 1440×1000 | 212,532 | `49db2c7f2bad2ed6bce8e5e86e477bba16a542013ab9468d7c1a7eab24518f17` |
| `screenshots/sonarqube/sonarqube-issues-full-20261223.png`（2026-12-23 重扫） | 1600×2600 | 432,755 | `0e31b6ea7ba907722b2b82c522df71fe3c81fbb276da136694ce5479dd75f648` |
| `screenshots/sonarqube/sonarqube-summary-20261223.png`（2026-12-23 重扫） | 1600×2600 | 216,715 | `3f8c7a8fb2f515060fba2d4949b432f4d5940e0f54ba0f002397c67d37c183bc` |
| `screenshots/zap/zap-report-alert-detail.png` | 1440×1200 | 92,867 | `15f005c9bae0f40432e0e2d7dd9d893e1343f54bb5def006afca623fb2031fb6` |
| `screenshots/zap/zap-report-overview.png` | 1440×1200 | 350,510 | `27a31b3284e1e147daa9f0f554b4eb8aac7a70f406a89a1cb7742a8aaffa2091` |
| `screenshots/zap/zap-report-parameters-and-summary.png` | 1440×1200 | 143,996 | `43645c70d67c23b73969d95f0389aac2dfeed9a8bbaedca95c31b8863ad6d74f` |
| `screenshots/zap/zap-report-request-response-evidence.png` | 1440×1300 | 113,230 | `bb96d85daa290225ec8b20120ee353973a90ac193030351f55a8584aa3f1c41a` |
| `screenshots/zap/zap-report-risk-confidence-counts.png` | 1440×1300 | 116,954 | `e2c0ddc45ddafce258d62929b1537301cb4fcd1df5b0673ec867474d5100f5dd` |

## 期望材料位置

| 工具 | 报告 | 截图与来源绑定 |
|---|---|---|
| SonarQube 静态扫描 | `system_test/security/sonarqube-report.pdf`；2026-12-23 重扫补录 `sonarqube-issues-full.json/.md` 与 `sonarqube-rescan-20261223-metadata.json` | `docs/evidence/security/sonarqube/`（含 `provenance.json` 与 2 张原始截图，仓库维护源） |
| OWASP ZAP 动态扫描 | `system_test/security/zap-report.html` | `docs/evidence/security/zap/`（含 `provenance.json` 与截图，仓库维护源） |

两份报告均为 2026-12-18 真实扫描产物；在交付包内运行核验器时，仓库侧 `docs/evidence/security/` 不在包内，因此以仓库工作区为根核验。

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

```powershell
# 核验器与权限测试（无需启动服务，可直接跑绿）
# 1. 安全材料离线核验器自身的合成测试（预期 21 passed）
backend\.venv\Scripts\python.exe -m pytest system_test\security\tests -v --basetemp=.cache\sprint2-unit\pytest-sec-verify
Set-Location backend
# 2. 管理员工作区与接口权限控制测试（越权/未登录拦截，预期 11 passed）
.\.venv\Scripts\python.exe -m pytest tests\test_admin_workspace.py tests\test_admin_route_security.py -v --basetemp=..\.cache\sprint2-unit\pytest-sec-auth
Set-Location ..

# 安全证据离线核验（在不含 docs/evidence/security/ 的分支会返回 unverified、退出码 1）
# 1. 输出可读文本摘要
backend\.venv\Scripts\python.exe system_test\security\scripts\verify_security_evidence.py --format text
# 2. 输出机器可读 JSON（供脚本检查）
backend\.venv\Scripts\python.exe system_test\security\scripts\verify_security_evidence.py --format json
```

退出码：`0` 表示两个工具均为 `verified` 且台账无结构或来源问题；`1` 表示材料未就绪或台账存在问题；`2` 表示清单配置无效或参数错误。核验器输出只含仓库相对路径与问题代码。
