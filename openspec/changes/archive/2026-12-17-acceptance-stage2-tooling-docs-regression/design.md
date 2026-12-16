## Context

见 `proposal.md` 的 Why。当前主分支 `4153caf6` 的知识库迁移版本为 57，README 仍声明第 41 版；OpenAPI 代码 199 个操作中 145 个在人工契约、54 个在已知缺口清单；文档链接有 1 处死链。仓库内置 `jit-nine-models-v1.zip`（9 个六字段模型）与 `jit-current-v2-models-v1.zip`（8 个 v2 模型，默认候选为 MLP），而 `backend/artifacts/` 在干净工作区不存在。队友 PR #158（`abd22927`）修复文档版本/死链并补齐严格 OpenAPI 契约，但集成复核还缺 54 个操作签署；PR #161（`c8d57841`）增加 `system_test/functional`，但用例 xlsx 无“来源”列，且安全报告、补充目录与人工文档仍未就绪；另有未合入的 `security-evidence-archive-ledger` 分支只包含离线核验器与空整改台账，不含真实扫描报告。

## Goals / Non-Goals

- 目标：盘点与文档核查在本地工作区和指定 Git 提交上只读运行，输出可复现的 JSON 与差异；当前版本验收在隔离端口、临时数据库、临时模型副本上真实执行，证据脱敏且不含本机绝对路径；人工未完成项明确标出。
- 非目标：不修复产品代码、README 或 OpenAPI 缺口；不生成或代替真实安全扫描报告；不编写 `acceptance_plan.md`、`acceptance_report.md` 或系统测试总结；不合并或修改其他分支/工作区。

## Decisions

- **双文件树访问器（LocalTree / GitTree）**：`deliverable_checks.py` 对本地工作区与 `git ls-tree`/`git show` 读出提交树提供同一只读接口，使盘点与 DOC 对照对未合入分支复用同一规则，不需要 checkout 或修改分支。备选临时解包整棵树会引入 200MB+ 文件复制与写盘风险，故不采用。
- **六类状态模型**：`present`（真实且绑定当前候选）、`pending-signature`（真实内容但来源/签署/复核未完成）、`historical`（绑定旧提交或旧契约）、`unmerged-branch`（仅在未合入分支存在）、`directory-only`（空目录、占位或仅脚手架/文档）、`missing`。版本绑定用 `git diff --name-only <binding>..HEAD` 判断，只有验收工具、证据与 OpenSpec 路径变化时仍视为同一产品基线。人工项单列，DOC-004 仅在全部交付物 `present` 且全部人工项完成时通过。
- **安全材料与队友规格对齐**：识别 `system_test/security/expected-materials.json` 声明的报告路径、证据目录与 provenance；verified→present，unverified→pending-signature，empty_placeholder/仅有目录脚手架→directory-only，缺失→missing；安全脚手架分支只作为关联未合入分支提示，不当作报告。
- **只读多版本 DOC 对照**：DOC-001 对当前工作区结合实际执行输出、对分支做静态版本与脚本核对；DOC-002 对分支使用仓库跟踪的 `docs/api/openapi.generated.yaml` 快照与人工契约/缺口清单比对并记录 allowlist 数量；DOC-003 复用与 `check_docs_links.py` 相同解析规则；DOC-004 复用盘点规则。未合入目标固定 `claimComplete=false`。
- **隔离环境从跟踪模型包恢复**：`acceptance_server.py` 调用模型包导入函数登记 17 个模型并共享，数据集使用跟踪的冻结 CSV；不依赖主目录被忽略的 `backend/artifacts` 或服务。浏览器冻结指标用例显式按 schema 与方法选择 `kamei14-git-v2` 逻辑回归模型，避免默认候选改变导致错配。
- **证据由执行结果推导**：`package_evidence.py` 从 `playwright-results.json`、文档检查与盘点 JSON 推导 `verification.json`，缺失证据或跳过用例不得写成通过；文本脱敏替换仓库根、运行目录和用户目录。

## Risks / Trade-offs

- [盘点需扫描多个未合入分支，耗时约十秒级] → 只对少量验收相关路径做一次 `git ls-tree` 查询并按提交缓存，不遍历全树。
- [Windows 上夹具仓库复用导致既有文件让 `git commit` 失败] → 验收运行前确认夹具路径可清理；失败的运行不打包证据。
- [未合入分支的 DOC-002 基于生成契约快照] → 输出明确标注方法，当前工作区同时运行真实 `check_openapi_paths.py`，并说明分支未启动服务。
- [人工项无法自动完成] → 工具只输出缺失/待签状态，验收文档与证据均声明不代写不代签。

## Migration Plan

无数据库或产品代码迁移。旧证据目录 `docs/evidence/acceptance-test-20261210/` 保持只读参考，不修改、不复制；新证据写入 `docs/evidence/acceptance-test-20261217/` 并生成 `MANIFEST.sha256`。回退只需撤下本次验收工具与证据改动，不影响产品运行。

## Open Questions

无。
