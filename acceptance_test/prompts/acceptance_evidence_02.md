# 提示词：第二阶段验收证据脱敏与打包

## 基本信息

- 使用工具：Claude Code
- 使用日期：2026-12-17
- 关联文件：`acceptance_test/scripts/package_evidence.py`、`docs/evidence/acceptance-test-20261217/`

## 提示词原文

从实际执行结果生成新的脱敏证据包：复制截图、导出文件、用例 JSON、指标复算、文档检查、交付物盘点与多版本对照；不复制 trace、日志、临时数据库或模型权重；去掉仓库根、运行目录、用户目录等本机绝对路径。`verification.json` 从实际 Playwright 与文档结果推导，缺失证据或未执行用例不得记为通过；README 写明候选版本、证据范围与人工项边界；生成 `MANIFEST.sha256`。不修改旧证据目录，不代写人工方案/总结。

## 大模型输出摘要

生成 `docs/evidence/acceptance-test-20261217/`：真实截图、导出 CSV、20 个用例 JSON、指标复算、文档/盘点/多版本对照、Playwright 结果、运行摘要、`verification.json` 与 `MANIFEST.sha256`；文本证据已脱敏，核验摘要保留 DOC-001/003/004 不通过的真实结果。

## 人工审核与修改记录

- 审核结果：待组员审核
- 修改内容：无
- 备注：提交前需抽查证据是否含真实账号、私有仓库信息、数据库行或模型权重；本批使用一次性测试账号与公开冻结数据。
