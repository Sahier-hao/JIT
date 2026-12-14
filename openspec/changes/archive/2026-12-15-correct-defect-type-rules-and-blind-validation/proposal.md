## Why

上一版 `improve-defect-type-coverage` 把 `defect-type-rules-v2` 设为新采集默认，并把 Commons CLI 原 36 条称为留出集，但存在三处事实问题：v2 的一致性词条过宽，会把 “Keep documentation formatting consistent” 和 “Improve consistency of Javadoc” 误判为程序异常且信号词写成 `inconsistent`；`defect-type-evaluate --rule` 只改报告标签，能把没有规则列的旧 CSV 预测声称为 v2；原 36 条在剔除通用词 `bug` 候选时已被观察并据此调整了规则，已参与调参，不能再称留出集或作为独立泛化证据。

## What Changes

- 收窄 v2 一致性词条：只在 `consistency`/`consistent`/`inconsistent`/`inconsistency` 直接修饰行为、字段、值、结果、输出、返回或状态时命中；拆分显示与 GitHub Action 信号词，使信号词与命中文本一致。保留 v1 默认为新采集规则，v2 仅在显式指定 `--defect-type-rule defect-type-rules-v2` 或在批处理清单设置 `defectTypeRule` 时启用。
- 评估区分规则声明与已核验来源：抽样 CSV 新增 `rule` 列；只有 CSV 全部行声明同一规则且与 `--rule` 不冲突时报告顶层 `rule` 才标记为已核验，旧 CSV 无 `rule` 列时兼容读取但 `--rule` 只记入声明；CSV 混用版本、部分缺失或与 `--rule` 冲突时拒绝。
- 原 36 条改称开发验证集：报告与命令说明标注开发验证角色，原冻结划分、旧对照和候选 `bug` 审计原样保留在证据 `history/`。
- 新增 `defect-type-blind-sample` 与 `defect-type-blind-compare`：规则冻结后从另一个未见过的公开仓库固定 revision 与固定成员生成盲测样本，排除历史提交与重复 SHA；固定样本先提交，再一次性重放 v1/v2，不据结果调整规则、不伪造人工标注。
- 同步缺陷类型文档、产品文档、公开文章、前端 e2e 断言、单元测试与证据。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `defect-type-classification`：默认规则版本恢复为 v1，v2 显式选择；收窄 v2 一致性词条；评估规则来源核验与冲突拒绝；开发验证集与独立盲测对照。
- `product-documentation`：公开参考论文文章说明默认规则版本为 v1、v2 需显式选择。

## Impact

涉及后端缺陷类型规则、采集入口、评估脚本、开发验证与盲测模块、CLI、单元测试、证据、OpenSpec 规格、产品文档与公开文档，以及前端 e2e 规则版本断言。不新增数据库迁移；不修改正式目录库、已登记数据集、模型或人工标注 CSV；不写入任何 GitHub 凭据。
