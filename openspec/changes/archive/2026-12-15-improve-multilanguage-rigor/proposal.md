# Proposal

## Why

现有《多语言 JIT 验证》的 2026-12-13 三仓库端到端证据只达到探索性：Python、JavaScript、Java 测试正例分别只有 15、14、17，低于冻结门槛 20；JITLine 先过滤文本再独立切分，与其他方法的测试成员不一致，表格只能并列交集大小；两个固定 PR 各有一个文档或测试提交未评分，提交覆盖不完整。因此，这些数字既不能在同一成员上比较，也没有统计区间支撑，无法支撑“可比较”的结论。

## What Changes

- 在隔离目录库、一次性账户、独立端口和公开 Git 缓存副本中，将三个仓库的数据窗口延长到能覆盖至少 30 个测试正例的固定窗口，重新构建含文本旁车的数据、训练并显式登记五种方法。原 2026-12-13 报告保留，新报告并列。
- 所有方法改在“五种方法都能评分”的同一测试成员交集上重新报告 AP、ROC-AUC、Recall@20% LOC 和 Popt，并写明交集大小；各方法原始测试分区的结果继续保留，不能混用。
- 为每个指标增加固定种子、1000 次提交级 bootstrap 的 95% 置信区间，并与时间倒序和固定种子随机顺序基线做配对比较；区间重叠时只报告“无显著差异”，不以点估计方向下结论。
- 固定 PR 改选全部提交都触及非文档、非测试代码文件的公开 PR，使提交评分覆盖完整；PR 的 base/head 快照身份写入证据。
- 修复长窗口数据集构建的时限阻塞：构建与分支分析的执行时限支持环境变量覆盖，默认仍为 600 秒；隔离验收使用更长的显式时限，正式部署行为不变。
- 更新算法库「多语言证据」、公开《多语言能力与证据》和《多语言 JIT 验证》，展示统一交集、区间、配对结论和完整 PR 覆盖；正式库已登记的 15 个模型、`selectableModels=[]` 和默认模型保持不变。
- 将隔离根中的统一交集复算流程整理为仓内 CLI，参数化公开数据集 manifest、可信本地训练产物根目录、身份清单和输出目录；校验真实切分互斥、模型与数据身份、文件摘要后才加载模型，输出 `rigor.json` 与 `verification.json`，并对非空输出目录拒绝覆盖；使用既有隔离产物只读复算三仓 15 组方法并逐项核对已提交证据。
- 在人工 `docs/api/openapi.yaml` 中严格完整声明可选 `rigor` 的嵌套指标、交集、bootstrap、基线配对、仓库元数据与模型身份结构，保留旧报告兼容；补真实响应契约测试与反例，同步前端生成类型、规格与证据。

## Capabilities

### New Capabilities

无。本次只加强既有验证证据的统计口径、样本规模和产品展示，不新增方法、模型类型或可选模型。

### Modified Capabilities

- `multilanguage-jit-validation`: 增加统一测试成员、样本扩大、bootstrap 区间与配对基线、固定 PR 全覆盖证据要求；长窗口构建必须记录实际窗口和时限处理；提供可直接从检出复跑统一交集评价并校验本地可信产物的 CLI。
- `interface-presentation`: 算法库端到端证据增加统一交集、区间和配对结论，保持只读与模型选择隔离。
- `product-documentation`: 公开文档并列保留原报告与新报告，说明交集、置信区间、配对结论和 PR 覆盖变化；本轮要求编号使用唯一 PD-21。

## Impact

- 后端：`multilang_rigor.py` 新增纯函数评价模块与单元测试；`reports/rigor_identity.py`、`reports/rigor_artifacts.py` 与 `reports/rigor_reproduction.py` 实现身份/产物校验与复算，`backend/scripts/evaluate_rigor.py` 提供 CLI 与测试；`DatasetBuildService` 与 `SyncService` 的执行时限支持环境变量覆盖；能力摘要校验接受可选的 `rigor` 字段。
- 前端：多语言证据客户端解析可选的统一交集与区间字段，面板增加紧凑的统一交集分区；不改变方法、训练或模型选择入口。`docs/api/openapi.yaml` 的严格 `rigor` 契约同步生成前端 API 类型。
- 契约：`docs/api/openapi.yaml` 严格声明 `rigor` 全嵌套结构且不放开额外字段，旧报告缺少或 `null` 保持兼容；`backend/tests/test_multilanguage_openapi_contract.py` 覆盖真实响应与反例。
- 数据与模型：全部运行在一次性隔离根中进行；正式库、正式服务、其他工作区和用户数据不写入。正式 client 已登记的 15 个模型保持不变。
- 文档与证据：更新 `docs/多语言JIT验证.md`、`docs/当前产品.md`、公开文章、`docs/项目文件索引.md` 和 `docs/evidence/improve-multilanguage-rigor/`；证据不含密钥、数据库行、模型权重或本机绝对路径。
- 限制：三个仓库仍是单仓库仓库内时间切分，不能声明未见仓库泛化；SZZ 无 GitHub token 时仍按关键词兜底，正例率受采集降级影响。
