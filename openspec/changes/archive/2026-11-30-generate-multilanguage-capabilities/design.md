# Design

## Context

API `/api/v1/capabilities/multilanguage` 直接读取 `multilanguage_capabilities.json`，该文件是手工维护的静态快照。`multilang-evaluate` 已能输出 `languages`、`methodMatrix`、`summary` 和 `status.json`，但两者没有绑定。第二仓库加入后，静态文件仍写 `python` 单仓库和旧指标。

## Goals / Non-Goals

**Goals:**

- 能力摘要由真实评价报告生成，重复生成结果稳定。
- 加载时校验证据哈希，阻止旧文件冒充新证据。
- `selectableModels` 由发布登记决定，研究结果不会自动进入。

**Non-Goals:**

- 不自动运行评价；生成是显式命令。
- 不把研究模型登记为可选模型。
- 不改变前端能力面板的展示范围。

## Decisions

1. **生成输入是 `multilang-evaluate` 报告和证据目录。** 报告提供语言、矩阵和门槛；证据目录提供 `status.json` 哈希。
2. **capabilities 新增 `evidence` 对象**：`reportPath`、`reportSha256`、`statusPath`、`statusSha256`。加载时只校验项目内相对路径和哈希，不返回本机绝对路径。
3. **`selectableModels` 来自发布登记函数。** 当前没有 release-qualified 模型，返回 `[]`；加载器校验每个条目都有 `releaseStatus=="release-qualified"` 和证据哈希，否则拒绝。不是硬编码空数组。
4. **语言状态从矩阵派生。** 每种语言记录仓库数、正式格数、运行格数、阻塞格数和代表指标；单仓库/两仓库和 fresh-unseen 状态来自 inventory。
5. **methods 从矩阵派生。** 每种方法的提交语言、行语言和状态由实际 cell 的 `commitOutput`/`lineOutput`/`status` 得出，不再手写。

## Risks / Trade-offs

- 生成文件变大，但字段都是现有报告的投影。
- 证据哈希校验会让旧文件在证据重冻后失效；这是有意的，必须重新生成。
- 没有发布模型时 `selectableModels=[]`，前端行为不变。

## Migration Plan

新增命令和字段是前向兼容；重新生成一次能力文件并更新测试。回滚只需恢复旧 JSON 和加载器。

## Open Questions

发布登记函数当前返回空列表；未来接入模型时需要补 release 证据路径和哈希。
