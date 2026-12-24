# 提示词：安全测试扫描结果分级与处置整理

## 基本信息

- 使用工具：Claude Code（T3 Code 子代理会话）/ DeepSeek V4.1 Flash
- 使用日期：2026-12-22
- 关联文件：
  - `交付包/system_test/security/安全问题分级与处置.md`
  - `交付包/system_test/security/安全问题分级与处置.xlsx`
  - `交付包/system_test/security/sonarqube-report.pdf`
  - `交付包/system_test/security/zap-report.html`
  - `交付包/system_test/security/remediation-ledger.json`
- 来源标注：本次生成的逐条分级、四级映射规则、处置建议与审核清单均标注 `[AI生成]`；文档审核状态为“待人工审核”。

## 提示词原文

> 注：原始任务中的本机仓库绝对路径按脱敏规则替换为 `<repo>`，任务要求与范围未改动。

```text
Act as the implementation sub-agent for this task.

任务名：security。先完整阅读 <repo>\temp\gap-fill\公共规则.md 并严格遵守（只能改 交付包/ 和写 temp/gap-fill/，禁止 git 写操作，AI 来源标注与提示词归档规则）。再读 temp/test-footnotes/security.md 和 footnoted.md 的“附录E 安全测试”“附录H”。

要补的缺口（课程要求：SonarQube 与 ZAP 两类扫描结果须逐条分级为 阻断/严重/一般/提示，对中高危问题给出修复说明或例外理由）：
1. SonarQube 12-18 扫描的 48 条问题目前在安全台账里零条目。找到真实的 SonarQube 结果数据（在 交付包/system_test/security/、docs/evidence/security/ 或仓库其他位置搜索 sonar 报告、JSON、PDF、截图；只读仓库文件），逐条整理成分级表：编号、规则/标题、文件:行、Sonar 原始严重度（Blocker/Critical/Major/Minor/Info 或 MQR 的 High/Medium/Low）、课程四级（阻断/严重/一般/提示，并写映射规则）、类别（Security/Reliability/Maintainability）、处置（修复说明 / 例外理由 / 误报说明）、处置依据（读对应源码判断，引用 文件:行）、状态（open/accepted-exception/false-positive，不要写 fixed，除非证据证明已修复）、来源 [AI生成]。若真实数据中拿不到逐条明细，就只整理能拿到的部分，其余明确写“明细未导出，待人工在 SonarQube 中导出”，不得编造条目。
2. ZAP 报告：以 HTML 报告为准核对告警条数（调研显示 HTML 5 条，而部分文档写“17 个告警实例/5 类”“×7”）。为 5 条告警补齐课程四级分级与修复说明/例外理由（若台账已有，只核对补全）。不要修改 README 或必须人工撰写的文件；把所有数字不一致的位置（文件、行号、原文、建议改法）写进审核清单。
3. 把以上结果写成 交付包/system_test/security/安全问题分级与处置.md（以及可选的同内容 .xlsx，用 backend/.venv/Scripts/python.exe + openpyxl 生成），开头写清数据来源文件、扫描日期、映射规则。
4. 按公共规则归档提示词到 交付包/system_test/prompts/system_security_triage_01.md（若重名则递增序号）。

审核清单里要告诉用户：如何打开 SonarQube/ZAP 原始报告逐条核对分级是否合理、哪些例外理由需要他本人判断是否接受，以及审核后如何更新状态与提示词“人工审核与修改记录”。
```

## 大模型输出摘要

- 核查仓库内可读安全材料：SonarQube 仅有 3 页 `sonarqube-report.pdf` 与分支 `09c15094` 的 2 张截图（当前 main 无 `docs/evidence/security/`）；PDF 第 2 页与 `sonarqube-issues.png` 仅可见 `backend/jit_baseline/author_repro/deepjit.py` 下 4 条 `Use "np.nonzero"...` 问题（L129、L130、L245 可见，第 4 条按同文件 4 处写法推断为 L246 并标注待确认），其余 44 条写明“明细未导出，待人工在 SonarQube 中导出”，未编造。
- 给出 SonarQube（Blocker/High/Medium/Low/Info → 阻断/严重/一般/提示/提示）与 ZAP（High/Medium/Low/Informational → 严重/一般/提示/提示）的课程四级映射建议；读 `deepjit.py:126-134,243-246` 给出 4 条修复说明（`np.where` → `np.nonzero`）与复验命令，当时状态均保持 `open`（2026-12-23 后续已按 accepted-exception 收口，见 `security_remediation_01.md`）。
- 以 HTML 报告为准核对 ZAP：`Alert Counts by Risk and Confidence` 与 `Alerts` 章节均为 5 条（Medium 2 / Low 1 / Informational 2，每类 1 个实例，全部 passive scanner）；核实按类型表自身计数异常（合计 16、XCTO 6、页脚 5）；逐条核对现有台账 5 条（一般 2、提示 3，open，已有 remediation），补充 HTML 行号与源码（`vite.config.ts:13-35`、`api/app.py:70`、现有中间件无安全响应头）依据，标出台账 URL 范围与 HTML 证据不一致之处。
- 生成 `交付包/system_test/security/安全问题分级与处置.md` 与同内容 `安全问题分级与处置.xlsx`（5 个工作表）；生成 `temp/gap-fill/security-review.md`，含 SonarQube/ZAP 数字不一致逐项清单（文件、行号、原文、建议改法）、原始报告核对方法、例外理由待判断项与状态/提示词审核更新步骤。
- 未修改任何被 Git 跟踪文件、现有台账 JSON、README、提示词 README 或人工撰写的计划/总结/验收文档；未执行 git 写操作。

## 人工审核与修改记录

- 审核结果：修改后采纳（审核人：荀浩，2026-12-22）
- 修改内容：补充 7 张安全证据截图至 `system_test/security/screenshots/`，将安全分级文档审核状态更新为已人工审核；保持 SonarQube 剩余 44 条明细未导出、待人工导出的诚实说明，未编造条目。
- 弃用原因：不适用

- 2026-12-23 补录：用相同 SonarQube Community Build 26.12.0.136340 + SonarScanner 7.1.0.4889、相同排除规则对提交 6aa850b6 重扫导出 48 条全量明细（`security/sonarqube-issues-full.json/.md`、脱敏元数据、2 张重扫截图），按课程四级逐条补入 `安全问题分级与处置.md/.xlsx` 与 `remediation-ledger.json`（追加 sonar-001～sonar-048，共 53 条，当时状态全部为 open；2026-12-23 后续已按 accepted-exception 收口，见 `security_remediation_01.md`）；旧 PDF 第 4 条行号确认为 deepjit.py:246。
