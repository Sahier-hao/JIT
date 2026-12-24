# 提示词：验收证据脱敏与打包

## 基本信息

- 使用工具：Claude Code
- 使用日期：2026-12-10
- 关联文件：`acceptance_test/scripts/package_evidence.py`、`docs/evidence/acceptance-test-20261210/`

## 提示词原文

角色：证据管理员，按仓库约定把运行证据变成可提交、可复核的脱敏材料。

背景：运行证据在 `acceptance_test/execution_records/`，仓库约定持久证据放 `docs/evidence/<change>/`，证据不得包含密钥、私有仓库数据、数据库行、模型权重或本机绝对路径。

任务：

1. 只复制结论性证据：截图、导出 CSV、用例 JSON、指标复算、文档检查结果、Playwright JSON、运行摘要。
2. 不复制 Playwright trace、后端/前端日志、临时 SQLite、模型权重。
3. 对所有文本证据脱敏：本机仓库绝对路径替换为 `<repo>`，运行时缓存路径替换为 `<runtime>`，用户主目录替换为 `<home>`。
4. 生成 `MANIFEST.sha256`，逐文件记录 SHA-256。
5. 生成证据包 `README.md`，写明候选 commit、执行日期、复现命令、脱敏范围与未复制内容。
6. 不修改运行证据原文；打包可重复执行，每次重建目标目录。

输出：脱敏证据包与校验清单。

## 大模型输出摘要

生成 `docs/evidence/acceptance-test-20261210/`：30 张截图、2 个导出 CSV、19 份用例/指标/文档 JSON、Playwright JSON、运行摘要与 `MANIFEST.sha256`；文本中的本机绝对路径已替换。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-22）
- 修改内容：已逐条核对无实质逻辑修改，确认采纳（审核人：荀浩，2026-12-22）
- 备注：证据已抽查不含真实账号、私有仓库信息或数据库行；本批使用一次性测试账号与公开数据。
