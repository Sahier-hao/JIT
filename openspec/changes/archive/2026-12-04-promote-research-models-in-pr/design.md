# Design

## Context

研究模型由 `ModelCatalog` 以 PR 试用 schema 登记，身份、产物校验、启停与共享已存在；项目 PR 模型保存在 `pr_watch.model_id`，PR 单条、批量和自动分析共用同一选择器。当前缺口是跨模型统一的生命周期、发布评价证据和展示事实，而不是新的推理链路。

目录库使用显式前向迁移，升级前 `CatalogStorage.initialize()` 会保留升级前副本。模型身份、原产物和既有分析结果必须保持不变。

## Goals / Non-Goals

**Goals:** 用可审计状态区分试用、候选和发布；用真实评价报告约束发布；让模型卡、模型库、选择器和管理端读取同一份生命周期与评价事实；保持项目级 PR 模型选择和现有 PR 分析行为。

**Non-Goals:** 不把研究模型设为仓库分析默认；不把试用模型直接标为已发布；不补造逐行标签、SZZ 证据或评价指标；不重写旧模型身份、历史分数或全局默认模型；不新增全局 PR 默认表。

## Decisions

- `model_version` 增加 `lifecycle_state`，迁移默认 `released`，并把 payload 中 `releaseState=trial` 的既有研究模型回填为 `trial`。正常仓库分析模型无需人工维护即保持 `released`。
- 新增 `model_evaluation_report` 与 `model_lifecycle_event`。报告正文以规范化 JSON 保存，`reportId` 由模型身份、报告正文和审批信息计算 SHA-256；读取时重新校验哈希。审计记录保存操作者、前后状态、关联报告和原因。
- 生命周期转换限制为 `trial ↔ candidate ↔ released` 与 `trial → released`。`released` 必须引用一份匹配模型 `modelId`、`artifactRunId`、`modelSha256` 且结论为 `qualified`、样本门槛为 `met` 的报告。同状态操作幂等且不写审计。当前默认模型不能回退到非 `released`。
- 生命周期只对 PR 试用 schema 开放；正常仓库分析模型固定为 `released`，防止把已用于仓库分析的模型误标为试用。`released` 研究模型仍不满足仓库分析 schema，因此不能成为默认模型；现有默认策略继续以 schema 兼容性为准。
- 模型卡和用户模型列表从登记 payload 与 PR 试用清单读取训练指标、数据版本、时间切分和分区指标；管理员预装包没有用户训练指标时明确显示“未评估”，不推断指标。
- 管理员选择/上传报告后，服务端在同一事务中校验、保存报告并更新状态；发布失败不留下已发布状态或孤立报告。
- PR 项目固定模型继续使用 `pr_watch.model_id`，任务、批次和重试保存同一模型身份；生命周期变化不替换已有结果。
- 阶段 C 以真实同批对比报告为门槛。已检查 `docs/evidence/add-multilanguage-jit-validation/commit-comparison.md` 与 `docs/evidence/add-same-batch-method-comparison/README.md`：前者是 Kamei 本地基线与 DeepJIT/JITLine 迁移的跨语言比较，未与平台仓库模型同批；后者只比较 JITLine、JIT-Fine、JIT-Smart 与启发式基线，且样本仅一个项目的 10 个提交。两者都没有形成“研究模型在 PR 提交排序或行级定位上相对平台模型明显优势”的结论，因此本轮不启用分支分析适配。

## Migration Plan

1. 新增迁移 048：增加 `lifecycle_state` 列与索引，回填既有试用模型，创建评价报告与生命周期事件表。
2. `CatalogStorage.initialize()` 在升级旧库前保留独立副本；测试使用一次性数据库。
3. 旧模型读取按列默认值得到 `released`；历史注册、策略、共享和分析记录不变。
4. 回滚不重写旧数据：停止服务后恢复到迁移前副本即可。

## Risks / Trade-offs

- 评价报告由管理员提供，服务端只能校验结构、模型身份、结论和哈希，不能证明抽样过程真实；界面和文档明确报告是人工提交的证据，未评估不等于通过。
- 生命周期状态与启用、共享是正交维度；发布不会自动开放模型，试用模型仍可在已共享时用于 PR 任务。该取舍保持现有权限模型不变。
- 模型卡新增字段需要同步更新 OpenAPI 与生成类型；严格解析避免旧响应被误读为已评估。
