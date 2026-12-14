## Context

`defect-type-rules-v2` 只在 v1 未分类文本上追加词条，但裸 `consisten(cy|t)` 会把文档格式与 Javadoc 维护描述归为程序异常；同时把 v2 设为采集默认缺乏独立证据。原 36 条划分虽在初始 v2 调整前冻结，却在淘汰 `bug` 候选时被观察并影响了最终规则，因此只能作为开发验证集。评估脚本接受 `--rule` 直接写入报告 `rule`，无法区分预测实际来自哪版规则，旧 CSV 也没有规则列。

## Goals / Non-Goals

**Goals**

- 修复 v2 过宽匹配，保持真实行为一致性缺陷可识别，信号词与实际命中一致，并审查其余追加词条。
- 新采集恢复默认 v1，v2 必须显式选择；未获独立盲测收益证据前不自动切换。
- 评估报告明确区分规则声明与已核验来源，兼容旧 CSV，拒绝已知冲突。
- 原 36 条改称开发验证集并保留历史审计；从另一个未见过的公开仓库做一次固定 revision、固定成员的未调参盲测对照。
- 不修改正式库与人工标注 CSV，不伪造人工类型。

**Non-Goals**

- 不声称 v2 提升准确率或总体覆盖率；没有人工标注时不计算准确率。
- 不重新采集带 token 的 issue 元数据（仍无 `JIT_GITHUB_TOKEN`）。
- 不修改历史审计 JSON 的内容；历史文件仅归档路径并保留可读性。

## Decisions

1. **一致性词条限定行为对象。** v2 的 `consistent`/`consistency`/`inconsistent`/`inconsistency` 仅在直接修饰行为、字段、值、结果、输出、返回或状态时命中（可选 `of the`），例如 `consistency of the fields`、`inconsistent behaviour`。信号词按实际词形拆分记录；文档反例保持未分类。
2. **显示与 GitHub Action 信号拆分。** `does not display`、`doesn't display`、`not displayed` 分为三条；`GitHub Actions` 与 `GitHub Action` 分为两条，使记录的 `word` 与原文一致。`pom.xml` 保留，经审查未命中文档类反例。
3. **默认 v1 与显式 v2。** `defect_types.RULE` 保持 `defect-type-rules-v1`；`collect`、`collect_repository`、`label_repository` 增加 `defect_type_rule` 参数并默认 v1；CLI `collect-repository --defect-type-rule` 与批处理清单可选 `defectTypeRule` 提供显式 v2 入口。记录与清单仍保存实际规则版本。
4. **评估来源核验。** `defect-type-sample` 输出新增 `rule` 列。评估读取 CSV 可选 `rule`/`ruleVersion` 列：全部行一致才形成已核验规则，与 `--rule` 冲突或 CSV 内混用/部分缺失则报错；旧 CSV 无规则列时兼容读取，`ruleProvenance.status=declared`，顶层 `rule` 为空，只有 `declaredRule` 记录命令行声明。重放型评估（开发验证/盲测人工标注）使用 `rule-replay` 已核验来源。
5. **开发验证与盲测分离。** 开发验证格式改为 `defect-type-dev-validation-v1`（`role=development-validation`，键 `dev`/`validation`），校验兼容读取历史 `defect-type-holdout-v1` 文件；报告与说明明确原 36 条已参与规则选择。盲测使用新格式 `defect-type-blind-sample-v1` 与 `defect-type-blind-comparison-v1`：在规则冻结提交后从另一公开仓库固定 revision 的全量 v1 修复提交生成样本，排除原 90 条 SHA 与重复 SHA，提交样本后再运行一次对照；报告绑定样本文件名字与 SHA-256，先核对 v1 重放一致，再报告差异与新增信号。
6. **证据留存。** 原 `holdout-split.json`、`holdout-comparison.json`、`holdout-candidate-bug.json` 移入 `docs/evidence/improve-defect-type-coverage/history/`；新开发验证划分与对照、空标注评估、盲测样本与结果放在该目录。

## Risks / Trade-offs

- **仍无人工标注。** 盲测与开发验证只能报告覆盖率、分布、规则一致性与变更明细，不能提供准确率；人工标注 CSV 保持为空，等待组员填写。
- **盲测只覆盖一个仓库。** 固定一个未见过的公开仓库只能校验本次规则在独立样本上的行为，不代表跨仓库总体准确率。
- **收窄一致性词条可能漏掉部分真实行为缺陷表述。** 以精度优先，不用裸词换取覆盖率；如后续获得标注，再评估是否需要新规则版本。
- **旧 CSV 仍无法核验来源。** 兼容读取但明确标记为仅声明，不把命令行标签当作 v2 证据。

## Migration Plan

无数据库迁移。已有 v1 旁车、清单和分数保持不变；新采集默认仍写 v1。旧留出集历史文件保留在 `history/` 且读取校验兼容；新开发验证与盲测输出使用新格式。回滚只需停止使用新命令，正式数据和模型不受影响。
