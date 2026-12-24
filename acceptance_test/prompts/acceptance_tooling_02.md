# 提示词：验收交付物盘点与状态分类更新

## 基本信息

- 使用工具：Claude Code
- 使用日期：2026-12-17
- 关联文件：`acceptance_test/scripts/deliverable_checks.py`、`inventory_deliverables.py`、`test_tooling.py`

## 提示词原文

更新交付物盘点工具：区分 `present`（真实且绑定当前基线）、`pending-signature`（缺来源列/待人工复核/待签）、`historical`（绑定旧提交或旧契约）、`unmerged-branch`（仅在未合入分支存在）、`directory-only`（空目录/占位/仅脚手架）、`missing`。识别 `system_test/functional` 实际结构（用例 xlsx、报告 md、results/results.json、evidence/screenshots）；识别 `system_test/functional_supplement`；识别 SonarQube/ZAP 报告、证据目录与 provenance 的缺失/占位/未核实/已核实；单列人工事项。只读访问工作区与 Git 提交，不修改任何文件，不用占位通过。

## 大模型输出摘要

新增 `deliverable_checks.py` 与 `LocalTree`/`GitTree` 只读访问，更新 `inventory_deliverables.py` 输出 `acceptance-deliverables-inventory-v2`；识别 #161 45 条用例/20 截图但缺来源列、补充分支 FS-01～FS-13 待人工审核、安全脚手架分支无真实报告、历史交付物绑定旧版本；新增 11 项隔离自测全部通过。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-22）
- 修改内容：已逐条核对无实质逻辑修改，确认采纳（审核人：荀浩，2026-12-22）
