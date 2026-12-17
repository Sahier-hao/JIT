## 1. 隔离验收环境与用例适配

- [x] 1.1 `acceptance_server.py` 改为从仓库跟踪模型包恢复 17 个模型并导入冻结数据集；在无 `backend/artifacts` 的工作区启动隔离服务验证。
- [x] 1.2 `run_acceptance.mjs` 支持外部 Python、端口占用检查与文档门禁对照输出；`--skip-build` 与完整运行均可用。
- [x] 1.3 冻结分区用例显式选择 `kamei14-git-v2` 逻辑回归模型，复跑数据验收四条用例全部通过并生成 `metrics/api-evaluation.json`。

## 2. 交付物盘点与分类

- [x] 2.1 实现本地/Git 提交双文件树只读访问与六类状态、人工事项输出；`inventory_deliverables.py` 输出 `acceptance-deliverables-inventory-v2`。
- [x] 2.2 识别 #161 实际功能测试结构（xlsx、报告、results、screenshots）、`functional_supplement`、安全材料三态与安全脚手架，并将未合入分支与历史记录区分。
- [x] 2.3 新增 `test_tooling.py` 隔离自测覆盖真实证据、缺来源列待签、空目录/仅文档目录、补充目录、安全三态、人工文档与验收用例待审；11 项测试通过。

## 3. 文档核查与多版本只读对照

- [x] 3.1 更新 `verify_docs_commands.py` 使用当前 Python、空闲端口与脱敏输出，实际执行 CLI 帮助、`catalog-init`、`serve` 健康检查并核对 README 版本与开发脚本。
- [x] 3.2 新增 `compare_doc_gates.py` 只读对照当前工作区、#158 `abd22927`、#161 `c8d57841` 的 DOC-001～004，并记录未合入与 `claimComplete=false`。
- [x] 3.3 实测当前工作区 DOC 结果：DOC-001 不通过（README 41 与代码 57 不一致）、DOC-002 通过、DOC-003 不通过（1 处死链）、DOC-004 不通过（缺安全报告、人工方案/总结等，功能测试仅在未合入 #161 分支）。

## 4. 当前版本验收实测与证据

- [x] 4.1 运行完整验收脚本（生产构建、Playwright 19 条浏览器用例、指标复算、文档检查、盘点与版本对照）；实际结果记录在 `docs/evidence/acceptance-test-20261217/verification.json`。
- [x] 4.2 更新 `package_evidence.py` 从实际 Playwright/文档结果推导核验摘要、按候选版本生成 README 与清单，脱敏并检查不含本机绝对路径。
- [x] 4.3 更新 `acceptance_test/` 用例台账、需求追踪、缺陷遗留、交接材料与 AI 提示词归档，不代写验收方案/总结、不代签。

## Workflow follow-up

- 归档本变更并同步 `acceptance-test-delivery` 主规格。
- 提交并推送分支，创建带证据链接与真实命令结果的 PR；保持未合并，并在描述中列出实测结果与剩余人工项。
