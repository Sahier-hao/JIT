# 提示词：安全扫描发现整改与例外处置（2026-12-23）

## 基本信息

- 测试类型：安全测试 — SonarQube 静态扫描（48 条）与 OWASP ZAP 动态扫描（5 条）发现的整改/例外处置收口
- 关联文件：
  - `交付包/system_test/security/remediation-ledger.json`（53 条：`zap-001`～`zap-005`、`sonar-001`～`sonar-048`）
  - `交付包/system_test/security/安全问题分级与处置.md`、`安全问题分级与处置.xlsx`
  - `交付包/system_test/security/sonarqube-issues-full.json/.md`、`sonarqube-report.pdf`、`zap-report.html`、`screenshots/`
  - `交付包/system_test/security/README.md`
  - `交付包/system_test/summary_report.md`、`test_plan.md`、`system_test/README.md`
  - `交付包/acceptance_test/acceptance_report.md`、`defect_residual.md`、`acceptance_plan.md`、`requirements_traceability.md`
  - `交付包/README.md`、`交付包/system_test/test_cases.xlsx`、`交付包/全部测试用例总览.xlsx`
  - `交付包/system_test/prompts/README.md`
- 候选基线：`main` / `6aa850b6eeee1f24862695051ab30fcd0b557ac4`（本轮不修改产品代码）
- 执行日期：2026-12-23
- 执行模型：Claude Code（T3 Code 子代理会话）/ DeepSeek V4.1 Flash
- 处置原则：A（负责人荀浩确认不修改产品代码，53 条全部按 `accepted-exception` 收口）
- 来源标注：逐条例外理由为 `[AI生成]`，已由负责人荀浩于 2026-12-23 审核采纳；原始扫描报告、截图与 provenance 未改动。

## 提示词原文

```text
你是本项目的安全测试与合规复核工程师。请基于交付包 `system_test/security/` 下 2026-12-18 的 SonarQube 静态扫描报告（48 条，2026-12-23 同参数重扫已导出全量明细）与 OWASP ZAP 动态扫描报告（5 条告警）以及对应源码，完成 53 条安全发现的整改/例外处置收口。

背景与处置原则（负责人荀浩已确认本轮采用原则 A）：
- 本轮不修改任何产品源码，不改写扫描报告、截图或 provenance 原始证据。
- 53 条统一将 `remediation-ledger.json` 的 `status` 由 `open` 改为 `accepted-exception`（已人工审核确认例外），并为每一条补充具体、可核验的 `exception_reason`；理由必须结合对应源码/报告事实，区分 NumPy 用法一致性（如 `np.where` 与 `np.nonzero` 等价）、sklearn 估计属性写法、仅用于训练采样/非密码学用途的 PRNG、纯代码风格/可维护性建议、本机回环单机演示部署的响应头缺失、Vite 开发依赖注释误报等类型。
- 保留原有 `remediation` 修复建议与后续复验路径；不得写 `fixed`（本轮没有代码修复与复验证据），不得编造规则、行号或证据。

要求：
1. 先只读核对 `remediation-ledger.json`、`安全问题分级与处置.md/.xlsx`、`sonarqube-issues-full.json`、`zap-report.html` 与源码对应行，确认每条发现的 id、来源、原始级别、课程四级、文件:行、处置依据、当前状态与已有 remediation；不得修改扫描报告、截图或 provenance 原始证据。
2. 逐条填写 `exception_reason`：说明对应规则/文件:行/报告证据以及为什么不修改代码也可接受；对可能影响真实行为的条目（如 `AdminTrainingExperimentPage.tsx:164` 的 Select value 表达式、`api_errors.py:209` 的冗余正则备选等）不得声称“无影响”，应如实说明影响范围并写明“保留修复建议，经负责人评估不阻塞发布，接受例外，后续版本修复”。
3. 校验规则：阻断/严重/一般条目必须有 `remediation` 或 `exception_reason`；`accepted-exception` 必须有 `exception_reason`；`fixed` 必须有 `remediation` 与 `verification`（本轮不产生 `fixed`）；`status` 仅使用 `open`/`fixed`/`accepted-exception`。
4. 同步文档与工作簿：
   - 在 `安全问题分级与处置.md` 与 `.xlsx` 中更新 48 条 SonarQube 与 5 条 ZAP 的状态列、逐条例外理由与结论，文档顶部保留原审核记录并补充 `2026-12-23 整改/例外处置完成（审核人：荀浩，2026-12-23；53 条均 accepted-exception，未改产品代码、无 fixed）`；
   - 更新 `security/README.md`、`system_test/README.md`、`system_test/summary_report.md`、`system_test/test_plan.md`、`acceptance_test/acceptance_report.md`、`defect_residual.md`、`acceptance_plan.md`、`requirements_traceability.md`、根 `README.md`、`test_cases.xlsx`、`全部测试用例总览.xlsx` 中“全部 open / 整改待确认 / 待人工确认修复或例外”等当前状态表述为实际处置结果（不改变扫描计数与来源统计）；如安全人工确认项在交付物盘点脚本中仍为 pending-signature，如实说明该工具固定口径，不伪造为已通过，DOC-004 仍为不通过；
   - 不改任何已有 `## 提示词原文`；新增归档文件 `system_test/prompts/security_remediation_01.md` 按考核五段结构填写，人工审核记录写 `审核结果：已审核采纳（审核人：荀浩，2026-12-23）；修改内容：按原则 A 完成 53 条例外处置，未改产品代码/未标 fixed；弃用原因：不适用`，并更新 `system_test/prompts/README.md` 索引与提示词总数。
5. 验证：
   - 在含 `system_test/security` 与仓库 `docs/evidence/security/` 的隔离 stage 根目录运行 `verify_security_evidence.py --root <stage> --format json`，要求 `ready: true`、两个工具状态均为 `verified`、`ledger.entries: 53`、`supported_entries: 53`、`issues: []`、`open_entries: 0`、`accepted-exception` 53 条、`fixed` 0 条；
   - 运行 `final_verify.py` 输出 `ALL PYTHON CHECKS PASSED`；扫描新增/修改 Markdown 无本机绝对路径、token/cookie；
   - 汇总逐类状态计数、例外理由分类、修改文件清单并写入过程报告。
```

## 大模型输出摘要

- 未修改任何产品源码、扫描报告、截图或 provenance；复查交付包安全材料与 `git show 6aa850b6:<path>` 对应源码行后，将 `remediation-ledger.json` 的 53 条（ZAP 5 条、SonarQube 48 条）状态全部由 `open` 改为 `accepted-exception`，逐条写入具体 `exception_reason`，保留原 `remediation`、`id`、`source`、`severity`、`title` 字段；无 `fixed`、无 `open`。
- `exception_reason` 分类（53 条）：
  - ZAP 本机 `127.0.0.1` 单机回环演示响应头缺失（`zap-001` CSP、`zap-002` 防点击劫持、`zap-003` X-Content-Type-Options）：3 条；
  - ZAP 误报（`zap-004` 命中注释来自 Vite 依赖而非 `frontend/src` 业务源码，按核验器口径以 `accepted-exception` 记录误报理由）：1 条；
  - ZAP 信息性技术指纹（`zap-005`，开发服务器返回 `index.html`，非漏洞）：1 条；
  - SonarQube 代码风格/可维护性/可访问性/非安全上下文（`python:S6729` 8 条、`python:S3516` 1 条、`python:S6974` 3 条、`python:S3923` 1 条、`python:S5855` 1 条、`python:S8786` 12 条、`python:S1244` 2 条、`python:S9152` 1 条、`typescript:S6850` 1 条、`typescript:S6845` 5 条、`typescript:S6638` 1 条、`typescript:S7767` 1 条、`typescript:S4822` 1 条、`typescript:S6959` 1 条、`typescript:S7773` 1 条、`typescript:S7737` 1 条）：41 条；其中 `sonar-033`（`AdminTrainingExperimentPage.tsx:164`）已如实说明可能影响管理员历史曲线下拉显示、保留修复建议并由负责人评估不阻塞发布；
  - SonarQube 非密码学训练采样 PRNG（`python:S2245` 5 条，均有种子实例/`seed_everything`）：5 条；
  - SonarQube 本地仓库缓存权限恢复（`python:S2612`，`ml/collect.py:942` 本地缓存目录内只读 git 对象）：1 条；
  - SonarQube 本机/受信网络代理默认 `http://`（`python:S5332`，`ml/collect.py:81`，提示级）：1 条。
- 同步更新 `安全问题分级与处置.md/.xlsx`（48 条 SonarQube + 5 条 ZAP 表均改为 `accepted-exception（已接受例外）`，新增/追加逐条例外理由，`xlsx` 两个明细表新增 K 列“例外理由”）、`security/README.md`、`system_test/README.md`、`summary_report.md`、`test_plan.md`、`acceptance_report.md`、`defect_residual.md`、`acceptance_plan.md`、`requirements_traceability.md`、根 `README.md`、`sonarqube-issues-full.md`、`test_cases.xlsx` 与 `全部测试用例总览.xlsx` 的安全测试用例表状态；盘点脚本 `security_authenticity_review` 仍按固定口径记 `pending-signature`（DOC-004 仍不通过，未伪造盘点通过）。
- 新增本提示词归档 `system_test/prompts/security_remediation_01.md`，更新 `system_test/prompts/README.md` 索引与提示词总数（累计 11 份提示词）。
- 校验结果：离线核验器（隔离 stage 含 `docs/evidence/security/`）输出 `ready: true`、`sonarqube`/`zap` 工具状态均为 `verified`、`ledger.entries` 53、`supported_entries` 53、`issues: []`、`open_entries: 0`、`by_status` 为 `accepted-exception: 53`、`fixed: 0`；`final_verify.py` 输出 `ALL PYTHON CHECKS PASSED`；扫描修改/新增 Markdown 无本机绝对路径与 token/cookie。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-23）
- 修改内容：按原则 A 完成 53 条例外处置，未改产品代码/未标 fixed
- 弃用原因：不适用
