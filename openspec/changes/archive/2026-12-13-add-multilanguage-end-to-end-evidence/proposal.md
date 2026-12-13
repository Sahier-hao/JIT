# Proposal

## Why

现有《七语言 JIT 数据、候选与方法验证》证明研究 registry 中的固定仓库可以采集、训练和评价，但算法库的「多语言证据」仍是 2026-11-29 的七语言研究摘要，没有记录最近一次从普通用户入口走完的真实端到端流程，也没有覆盖本轮要求的 Python 与 JavaScript 仓库、五种现有方法、模型登记、分支分析、开放 PR 打分与行级排序、缺陷预测和评估。

P7 要求证明系统在非 Java 项目上也能完整工作，并把证据接回产品。验证过程中还暴露出有界文本产物的一个真实缺陷：当一个提交的第一个文件按 80 行截断后仍超过 8KB 配额时，当前实现会跳过该文件及其后的全部文件，产出空 diff；该提交因此无法进入语义训练，并使整个数据版本的 CodeBERT 方法显示不可用。

## What Changes

- 在隔离临时根中使用普通用户 HTTP 流程完成 Python `pallets/flask`（`main`，PR #5918）、JavaScript `axios/axios`（`v1.x`，PR #11559）和 Java `apache/commons-lang`（`master`，PR #1941）的端到端验证：从仓库构建含文本旁车的数据、读取质量评价、训练逻辑回归、随机森林、MLP、JITLine 和 CodeBERT 语义逻辑回归、显式登记、分支分析、开放 PR 提交分与行级排序、缺陷预测与预测评估。
- 记录每个仓库的样本数、正例、成熟/未成熟、文本过滤前后样本身份、各方法测试 AP/ROC-AUC/Popt/Recall@20%、耗时和失败点；无法运行的格保留具体原因，不用其他模型替代，也不把单仓库结果写成跨仓库泛化。
- 修复有界 diff 在首个文件超出字节配额时清空整个提交的问题：保证有非二进制变更的提交至少保留一段不超过 8KB 的确定性截断文本，并继续显式记录截断与跳过文件；补回归测试。
- 在能力摘要中加入端到端验证证据，算法库「多语言证据」展示三仓库、五方法的真实状态、指标、耗时和限制；证据只读，不进入模型选择器，不改变默认模型。
- 更新《多语言 JIT 验证》《当前产品》和相关公开文档，并在 `docs/evidence/add-multilanguage-end-to-end-evidence/` 保存脱敏报告、可复现命令、截图和限制。

## Capabilities

### New Capabilities

无。本次只验证现有能力并修复跑通过程中暴露的缺陷，不新增模型类型或可选模型。

### Modified Capabilities

- `multilanguage-jit-validation`: 增加端到端语言验收证据要求，规定证据必须来自普通用户流程、保留真实失败、区分样本与文本身份，并只进入只读能力摘要。
- `code-semantic-features`: 修正有界文本规则，要求非二进制提交至少得到一段确定性截断文本，避免首个文件超限导致整个提交文本为空。
- `interface-presentation`: 算法库「多语言证据」增加端到端验证分区，展示仓库、方法、指标、耗时和限制，不改变模型选择或默认模型。
- `product-documentation`: 公开文档增加本次端到端验证的事实、命令、证据等级和限制。

## Impact

- 后端：`ml/collect.py` 的有界 diff 逻辑；`multilanguage.py` 能力校验；`multilanguage_capabilities.json` 证据数据；相关单元测试。
- 前端：`MultilanguageCapabilityPanel`、`multilanguageClient` 及其测试；能力契约新增只读字段。
- 数据与模型：验证使用一次性目录库、一次性账户、独立端口、独立产物和临时 Git 缓存副本；复用已完成的 flask/commons-lang 数据集描述与公开材料，axios 在独立根内重新构建；不写正式库、服务或用户数据。
- 文档：`docs/多语言JIT验证.md`、`docs/当前产品.md`、公开文档文章和 `docs/evidence/add-multilanguage-end-to-end-evidence/`。
- 限制：单仓库仓库内时间切分，不能声明未见仓库泛化；未覆盖语言、未通过门槛的方法和缺失行分如实保留。
