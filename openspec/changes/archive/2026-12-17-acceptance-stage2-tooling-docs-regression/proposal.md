## Why

第一阶段验收证据绑定旧候选 `7fd049bc`，之后主分支已推进到 `4153caf6`：知识库迁移版本已到第 57 版，模型包改为仓库内置的 17 个模型，文档门禁与交付物也发生了变化。现有交付物盘点只看路径是否存在：无法识别队友 #161 在 `system_test/functional` 的真实文件结构（用例 xlsx、报告 md、results 与 evidence/screenshots），会把旧提交的覆盖率、性能与集成报告当作当前证据，也不能区分仅有安全目录脚手架、占位文件、待人工签署与未合入分支。简而言之，旧工具可能把历史记录、占位目录或未合入分支误报为“已齐备”。

## What Changes

- 更新验收交付物盘点工具：按交付物类型校验真实内容与版本绑定，输出 `present`、`pending-signature`、`historical`、`unmerged-branch`、`directory-only`、`missing` 六类状态，并单列人工事项（人工方案/总结、来源标注、核心断言签字、安全真实性确认、真实用户走查、指标门槛确认）。
- 识别 #161 的实际功能测试结构、`system_test/functional_supplement` 补充目录、系统安全材料（`system_test/security` 与 `docs/evidence/security` 的 SonarQube/ZAP 报告、provenance、整改台账）以及历史/未合入分支；占位与仅有目录不得计为通过。
- 更新文档核查与只读版本对照：在当前工作区实测 DOC-001～004，并只读对照 PR #158 `abd22927` 与 #161 `c8d57841` 的结果，明确各自版本与未合入状态，不将未合入分支宣称为完成。
- 修正隔离验收环境：从仓库跟踪的内置模型包恢复 17 个模型，不依赖被忽略的本机产物；浏览器用例显式选择冻结指标绑定的逻辑回归 v2 模型；实测当前候选版本并打包脱敏证据到新的按日期证据目录。
- 验收方案、验收总结报告与核心断言签署仍由组员人工完成；本次不代写、不代签，不修改系统测试、生产代码或其他工作区。

## Capabilities

### New Capabilities

- `acceptance-test-delivery`：课程验收交付物盘点分类、文档门禁只读版本对照、隔离实测与脱敏证据、人工事项边界。

### Modified Capabilities

无。本次不改变产品功能、接口或数据库。

## Impact

仅涉及 `acceptance_test/`、`frontend/e2e/acceptance/`、`frontend/playwright.acceptance.config.ts`、新的 `docs/evidence/acceptance-test-20261217/` 及本 OpenSpec 变更与主规格；不修改 `system_test/`、后端/前端生产代码、其他工作区、正式数据或服务。
