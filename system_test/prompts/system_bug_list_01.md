# 提示词：系统测试 Bug 清单字段补全（buglist）

## 基本信息

- 使用工具：Claude Code / DeepSeek V4.1 Flash
- 使用日期：2026-12-22
- 关联文件：
  - `交付包/system_test/bug_list.xlsx`
  - `交付包/system_test/bug_screenshots/`（待人工采集截图的存放目录，当前为空）
  - `temp/gap-fill/buglist-review.md`
- 来源标注：本次在 `bug_list.xlsx` 中新增的列与说明内容统一标注 `[AI生成]`；原有列和原值保持不变。

## 提示词原文

> 注：原始任务中的本机仓库绝对路径按证据脱敏规则替换为 `<main-repo>`，任务要求与范围未改动。

```text
Act as the implementation sub-agent for this task.

任务名：buglist。先完整阅读 <main-repo>\temp\gap-fill\公共规则.md 并严格遵守（只能改 交付包/ 和写 temp/gap-fill/，禁止 git 写操作，AI 来源标注与提示词归档规则）。再读 temp/test-footnotes/system-functional.md、performance.md 和 footnoted.md 的“附录C”“附录D”“附录H”。

要补的缺口（课程要求：Bug 需记录 Bug ID、标题、严重级别（致命/严重/一般/轻微）、复现步骤、预期结果、实际结果、截图、状态、来源标注，并跟踪到关闭）：
1. 交付包/system_test/bug_list.xlsx 现有 6 条（D-001、D-002、D-003、D-005、D-006、D-007），缺独立的复现步骤/预期结果/实际结果/截图列，级别用的是高/中/一般。用 backend/.venv/Scripts/python.exe + openpyxl 修改：保留原有列和原值，新增列“课程严重级别（致命/严重/一般/轻微）”“复现步骤”“预期结果”“实际结果”“截图/证据”“回归验证”“字段来源”。内容只能从真实证据提取：docs/缺陷记录.md、system_test/functional/defects.md、system_test/functional/results、各 evidence 目录、PR/提交说明等（只读仓库）。截图列填已有截图的相对路径（优先 交付包/ 内已有截图；若截图只在仓库其他目录，就把该截图复制到 交付包/system_test/bug_screenshots/ 并填此路径）；没有截图就写“待人工采集”。新增字段来源统一标 [AI生成]。原级别到课程级别的映射规则写在新 sheet“说明”里。
2. 加入性能缺陷 PERF-DEF-01、PERF-DEF-02（来自 system_test/performance/defects.md），状态按证据如实写（例如“已修复-待组员复核”），不在证据中的截图写“待人工采集”。
3. 在“说明”sheet 解释 D-004 缺号的真实原因（从 docs/缺陷记录.md 等查证；查不到就写“待人工确认”）。
4. 若 交付包/全部测试用例总览.xlsx 或 交付包/system_test/README.md 中有 Bug 数量需要随之变化，不要改它们，把需要改的位置和建议写进审核清单。
5. 按公共规则归档提示词到 交付包/system_test/prompts/system_bug_list_01.md（重名则递增）。

审核清单里要告诉用户：每条 Bug 的复现步骤要他本人按步骤实际操作一遍确认（课程要求复现步骤须人工验证、截图必须人工采集），具体怎么启动系统（scripts\dev.cmd）、操作哪个页面、看到什么算复现/算已修复，以及“待人工采集”的截图该怎么截、放哪、填到哪一格。
```

## 大模型输出摘要

- 用 `openpyxl` 读取并更新 `交付包/system_test/bug_list.xlsx` 的“Bug清单”工作表：原有 A–G 列及 6 条原始记录逐格保持不变；新增 H–N 列“课程严重级别（致命/严重/一般/轻微）”“复现步骤”“预期结果”“实际结果”“截图/证据”“回归验证”“字段来源”，为 D-001、D-002、D-003、D-005、D-006、D-007 补齐课程要求字段，内容均从 `docs/缺陷记录.md`、`system_test/functional/defects.md`、`system_test/functional/results/results.json`、`system_test/performance/defects.md` 与 `docs/evidence/` 下证据文件提取。
- 追加 PERF-DEF-01、PERF-DEF-02 两行（来源 `system_test/performance/defects.md`），状态写“已修复-待组员复核”，课程严重级别“严重”；两条的截图/证据列写“待人工采集”。
- 未发现 8 条缺陷的专项 Bug 截图，未从其他目录复制普通页面截图冒充缺陷截图；创建空目录 `交付包/system_test/bug_screenshots/` 供人工采集截图使用。
- 新增“说明”工作表：写明课程字段映射、原级别到课程级别的映射规则（高→严重、中→一般、一般→轻微、性能原“严重”→严重，“致命”未使用）、D-004 缺号的已查证范围与结论“待人工确认”、截图/证据与字段来源口径、状态口径以及证据缺口说明。
- 未修改 `交付包/全部测试用例总览.xlsx`（该工作簿无 Bug 数量字段，无需变更）、`交付包/system_test/README.md`、`summary_report.md`、`test_plan.md` 与 `prompts/README.md`；需要人工调整的位置与建议写入 `temp/gap-fill/buglist-review.md`。
- 未执行任何 git 写操作，未启动或停止服务，未运行测试；所有回归验证内容均为已有证据摘录，并在无独立测试输出的条目注明“待人工复跑确认”。

## 人工审核与修改记录

- 审核结果：修改后采纳（审核人：荀浩，2026-12-22）
- 修改内容：补采 8 张真实证据截图至 `system_test/bug_screenshots/`，并填入 `bug_list.xlsx` 的“Bug清单”表 L2–L9 截图/证据列。
- 弃用原因：不适用
