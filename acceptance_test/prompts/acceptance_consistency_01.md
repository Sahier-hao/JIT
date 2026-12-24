# 提示词：交付包一致性与引用核对

## 基本信息

- 使用工具：Claude Code / DeepSeek V4.1 Flash
- 使用日期：2026-12-22
- 关联文件：`交付包/README.md`、`交付包/acceptance_test/README.md`、`交付包/acceptance_test/acceptance_cases.md`、`交付包/acceptance_test/acceptance_cases.xlsx`、`交付包/acceptance_test/defect_residual.md`、`交付包/acceptance_test/requirements_traceability.md`、`交付包/unit_test/README.md`、`交付包/integration_test/README.md`、`交付包/integration_test/tests/README.md`、`交付包/system_test/README.md`、`交付包/system_test/prompts/README.md`、`交付包/system_test/security/README.md`

## 提示词原文

> 脱敏说明：仅将仓库根绝对路径替换为 `<repo>`，其余为任务原文。

```text
Act as the implementation sub-agent for this task.

任务名：consistency。先完整阅读 <repo>\temp\gap-fill\公共规则.md 并严格遵守（只能改 交付包/ 和写 temp/gap-fill/，禁止 git 写操作，禁止改四份必须人工撰写的文件）。再读 temp/test-footnotes/acceptance-and-overview.md、integration.md、unit.md 以及 footnoted.md 的“附录0”“附录H”。

目标：让最终提交物 交付包/ 内部的数字、引用和文件齐全一致。注意另有两个执行者正在并行处理：security 执行者只写 交付包/system_test/security/安全问题分级与处置.* 和一个安全提示词文件；buglist 执行者只改 交付包/system_test/bug_list.xlsx、新建 交付包/system_test/bug_screenshots/ 和一个 Bug 提示词文件。你不要碰这些文件。

要做：
1. 交付包/README.md：核对并修正与真实交付物不符的数字和描述（调研指出 :12,:20,:22 附近有“8 表”、“58+23”漏了 9 条安全、1466 不含性能/安全的口径未说明、190 函数 vs 228 展开 等问题）。每处修正都以 交付包 内真实文件为准，口径写清楚。
2. 验收：核对 交付包/acceptance_test/README.md、acceptance_cases.md、acceptance_cases.xlsx、defect_residual.md、requirements_traceability.md 是否与 12-18 定稿（23 通过/1 不通过、AC-DOC-04 不通过、execution_records/verification.json）一致；修正过时的 21/3、过时的“安全测试未执行”等描述（defect_residual.md 不是必须人工撰写的文件，可以改，但每处改动注明依据）。AC-DOC-04 的“实际结果”按 verification.json 真实内容更新。
3. 引用完整性：扫描 交付包/ 下所有 .md 里的相对链接和提到的文件路径，列出指向不存在文件的引用（例如 integration_test/report.md 引用的 evidence/report.md、unit_test/README.md 目录树里的 MANIFEST.json、README 引用的 docs/测试交付总览.md）。处理方式：若仓库中存在该文件且属于交付内容，复制进 交付包 对应位置并修正链接；否则改链接或删除失效引用并在 README 中说明。注意不要把仓库根 unit_test/MANIFEST.json（旧快照）当成最新文件复制。
4. 交付包/system_test/prompts/README.md（以及其他 prompts/README.md）索引里补上遗漏的已有提示词文件（如 functional_supplement_01.md）。security/buglist 两个执行者新增的提示词文件也要加入索引：等它们出现后再加（文件名约为 system_security_triage_01.md、system_bug_list_01.md；如你完成时还不存在，就把待加的索引行写进审核清单）。
5. 单元测试 #151 用例（前端 toCommit 保留未评分状态与原因）来源三处不一致：不要自行决定，写入审核清单，说明三处位置与用户需要回答的问题（“这条是否由你本人修改过？是→统一标 [AI生成-人工修改] 并在提示词/复核记录写明修改点；否→统一标 [AI生成]”），并给出用户回答后需要改的每个文件位置。
6. 四份必须人工撰写的文件（test_plan.md、summary_report.md、acceptance_plan.md、acceptance_report.md）：逐份通读，对照证据列出所有过时/矛盾/与证据不符的位置（行号、原文、建议改法、证据路径），只写进审核清单，不改文件。test_plan.md 若是 10-13 的旧版，也写明需要更新的章节。
7. 交付包 根目录未改名为小组名：不要改名，写进审核清单。
8. 本任务若生成/修改了测试内容（例如用例文档的实际结果），按公共规则归档提示词到 交付包/acceptance_test/prompts/acceptance_consistency_01.md（重名递增）；纯链接修复可不归档但在审核清单说明。

审核清单中，人工撰写文件的修改建议要按文件分组、按行号排序，方便用户逐条手改。
```

## 大模型输出摘要

- 修正 `交付包/README.md` 的用例总数、来源统计与口径说明（全部测试用例总览 8 个工作表、系统测试 90 项、合计 1466/1498 两种口径、190 函数与 228 条展开）。
- 按 `acceptance_test/execution_records/verification.json` 更新验收目录 README、`acceptance_cases.md`/`.xlsx` 的 AC-DOC-04 实际结果与证据链接（present 22 / historical 4、人工事项 7/1/1），并修正 `defect_residual.md`、`requirements_traceability.md` 的 12-17 过时状态（DOC-001～003 已通过、安全扫描已完成、FT/FS/人工文档已完成等）。
- 修复交付包内失效引用：验收证据链接改指向 `execution_records/`；移除四个子目录 README 对 `docs/测试交付总览.md` 的引用并改为指向交付包根 README；修正 `integration_test/README.md` 的目录树与 `evidence/report.md`；移除 `unit_test/README.md` 目录树中的 `MANIFEST.json`；修正 `system_test/README.md` 目录树、`system_test/prompts/README.md` 索引（补列 `functional_supplement_01.md`）、`system_test/security/README.md` 状态与 `functional_supplement/results/results.md` 的提示词相对路径。
- 新建 `acceptance_consistency_01.md` 提示词归档文件；审核清单中列出四份人工文档的逐行修改建议、#151 来源三处不一致的决策问题、根目录未改名事项与待确认项。

## 人工审核与修改记录

- 审核结果：修改后采纳（审核人：荀浩，2026-12-22）
- 修改内容：完成交付包口径收口，按随包 `execution_records/verification.json` 的 present 22 / historical 4 与人工事项 7/1/1 统一验收文档表述，并据此修订四份人工文档（`system_test/summary_report.md`、`system_test/test_plan.md`、`acceptance_test/acceptance_plan.md`、`acceptance_test/acceptance_report.md`）使之与随包证据及 2026-12-18/12-22 实测事实对齐。
- 弃用原因：不适用
