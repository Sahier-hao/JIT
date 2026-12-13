查看模型的输入、结果和当前入口。Java PR 的研究模型由管理员部署、启用和开放。独立的仓库效果记录用于判断发布资格。

## 四种事实不要混在一起 {#four-facts}

| 事实 | 回答的问题 | 本项目的当前说法 |
| --- | --- | --- |
| 论文验证过 | 原论文报告了什么 | 五种方法都有论文或作者材料，但数据、划分和实验协议不同 |
| 作者方法复现过 | 我们是否真的运行了作者入口 | Kamei、DeepJIT 有真实作者输入运行；JITLine、JIT-Fine、JIT-Smart 有真实小跑和明确阻塞 |
| 在目标语言上测过 | 是否有该语言的固定仓库、标签和候选 | 七种语言都有一组单仓库的 Kamei 提交基线与完整候选启发式基线 |
| 产品里可以选择 | 是否有已登记、兼容、可加载的模型 | 在项目 PR 的「选模型」查看该账号可用的版本；Java 研究版本适用试用入口 |

## 七语言当前证据 {#language-evidence}

本轮固定输入均为公开仓库的单个 revision，使用 `mature-observed-v1` 标签、`temporal-70-15-15` 仓库内时间切分和完整 diff 新侧候选。表内 AP、ROC-AUC 只用于该仓库内核对，不用于跨语言排名。

| 语言 | 仓库 | 成熟记录 / 正例 | 测试正例 | AP | ROC-AUC | 候选行 / 正例 | 状态 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Java | `apache/commons-lang` | 2,899 / 158 | 17 | 0.1087 | 0.6804 | 76,290 / 731 | 探索性：测试正例少于 20 |
| JavaScript | `expressjs/express` | 5,457 / 808 | 78 | 0.1952 | 0.7057 | 28,315 / 3,562 | 单仓库研究 |
| TypeScript | `vuejs/core` | 2,903 / 903 | 68 | 0.3283 | 0.7030 | 99,934 / 5,835 | 单仓库研究 |
| Python | `pydantic/pydantic` | 5,553 / 1,348 | 83 | 0.3155 | 0.7834 | 105,955 / 7,620 | 单仓库研究 |
| C | `redis/redis` | 2,347 / 563 | 68 | 0.5361 | 0.7489 | 226,593 / 6,712 | 单仓库研究 |
| C++ | `fmtlib/fmt` | 760 / 79 | 7 | 0.0967 | 0.6582 | 10,939 / 122 | 探索性：测试正例少于 20 |
| Go | `spf13/cobra` | 172 / 11 | 1 | 0.1250 | 0.7200 | 4,243 / 39 | 不足：正例和含正例提交都少于门槛 |

JavaScript 与 TypeScript 分开统计，C 与 C++ 也分开统计。C 列包含按 `c` 解释的 `.h` 文件；跨语言仓库中的 `.h` 没有显式语言提示时保留为 `other`，不会按仓库主语言猜测。

表中每行是一项仓库内观察。`express`、`vue-core`、`pydantic` 曾用于既有观察，Java 外部仓库核验单独记录。

## 五套方法能做到哪一层 {#method-capabilities}

| 方法 | 提交级输出 | 行级输出 | 当前证据等级 | 使用入口 |
| --- | --- | --- | --- | --- |
| Kamei 特征与经典方法 | 六字段或 Git 14 字段提交分 | 不适用 | 七语言仓库内基线 | 兼容 CSV 或仓库数据 → 我的训练 → 我的模型 → 兼容预测、分支、PR |
| DeepJIT | Java 提交说明 | 不适用 | 作者和本地 25 epoch 消息包均已运行 | Java PR → 选择已开放的 DeepJIT 消息版 |
| JITLine | Java 固定历史和有界 diff | LIME 词元贡献和 Git 行排序 | Java PR 已运行，原作者 pickle 仍缺 | Java PR → 选择已开放的 JITLine 试用 → 文件和候选行 |
| JIT-Fine | Java 固定历史和 CodeBERT | CLS 注意力覆盖行 | 对齐权重已运行，作者 50 epoch 未复现 | Java PR → 选择已开放的 JIT-Fine 试用 → 注意力与覆盖 |
| JIT-Smart | Java 固定历史和 CodeBERT | HAN 增删行分类分 | 对齐权重已运行，完整联合训练待复现 | Java PR → 选择已开放的 JIT-Smart 试用 → 行分与覆盖 |

如果选择器中没有试用，先核对 PR 是否含支持的 Java 改动。未安装试用包时可继续使用兼容的提交级模型和静态规则。研究试用由管理员预装。JavaScript、TypeScript、Python 与 C 的 DeepJIT 和 JITLine 本地迁移可在历史同批实验查看，当前项目入口使用已登记兼容模型。

## 一个混合语言 PR 怎么读 {#mixed-language-example}

下面是脱敏示例，不对应真实仓库：

```text
example/service
  src/api.py        # 修改异常处理和请求调用
  web/client.ts     # 修改请求重试
  native/parser.cpp # 调整解析器边界
```

1. **先看提交分**：如果当前选择的是已登记的提交级模型，分数来自该固定模型、schema 和提交特征。它不因为仓库主语言是 C++ 就自动变成行级结果，也不表示缺陷概率。
2. **再看行级研究**：旧行级预览覆盖 JavaScript、TypeScript 和 Java 的对应路径。Java 研究包只处理其声明的 Java 改动。`src/api.py` 和 `native/parser.cpp` 会显示相应模型未覆盖。
3. **检查静态规则**：`src/api.py` 可能命中裸 `except`、`eval/exec` 等 Python 规则；命中表示源码模式，不等于模型概率。`native/parser.cpp` 没有该组规则覆盖时应显示未覆盖，而不是无命中。
4. **看提交解释**：解释只说明所选提交模型对其输入特征的敏感度，不说明行级原因，也不替代代码证据。
5. **最后人工核对**：打开固定版本的 Diff 和上下文，用测试、作者说明和实际行为确认问题。研究排序、静态线索和提交分都不写合并结论。

这条路径展示的是“提交筛查 → 行级阅读提示 → 人工证据”的关系。它不承诺“先做提交筛查就一定能抓到所有缺陷行”；整批 PR 的漏检和覆盖仍要单独统计。

## 行级指标怎么读 {#line-metrics}

行级评估在固定候选总体上按提交排序：

- **Recall@1/5/10**：含正例提交中，前 K 行找回该提交正例的比例，再做宏平均。
- **Micro Recall@K**：所有正例中，前 K 行实际找回多少。
- **MRR**：首个正例排名倒数的平均值。
- **首个正例行数**：从 1 开始的行号排名，越低表示越早遇到正例。
- **固定行预算召回**：固定候选行预算内找回的正例比例。

同分时使用 `score desc, path asc, line asc` 的确定顺序。“前 K 行至少命中一条正例”和“前 K 行找回多少正例”是两个不同指标：前者按含正例提交计数，后者按全部正例计数，不能只报一个就宣称覆盖全部问题。

## 定位门槛和当前结论 {#localization-gate}

LLP-07 要求至少两个此前未见、样本充足的仓库在约定指标上稳定优于文件顺序和固定随机基线。2026-11-29 用冻结 `line-model-v1` 重新评估：

- `express`：28,315 个适用候选，样本充足；五项指标没有全部超过所有基线。
- `vue-core`：103,703 个适用候选，样本充足；五项指标全部超过文件顺序和三个随机基线。
- 两个仓库都已用于既有观察。未见合格仓库为 0，门槛未通过。

Java PR 试用同样按模型说明展示行排序、注意力和覆盖。正式定位收益仍需通过独立测试。

## 三仓库端到端验证（2026-12-13） {#end-to-end-validation}

2026-12-13 在隔离目录库、一次性普通账户和独立端口中，从用户入口完成 Python `pallets/flask`（PR #5918）、JavaScript `axios/axios`（PR #11559）和 Java `apache/commons-lang`（PR #1941，draft）的构建、质量评价、五种方法训练与显式登记、分支分析、开放 PR 打分与行级排序、缺陷预测与评估。三个仓库都是仓库内时间切分。

| 语言 | 仓库 | 数据窗口 | 测试成员 / 正例 | 逻辑回归 AP | 随机森林 AP | MLP AP | JITLine AP | CodeBERT 语义 LR AP |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Python | `pallets/flask` | 2016-01-02–2024-11-27 | 265 / 15 | 0.2749 | 0.3250 | 0.1869 | 0.4712 | 0.2700 |
| JavaScript | `axios/axios` | 2024-01-02–2026-11-16 | 98 / 14 | 0.4404 | 0.2606 | 0.5410 | 0.4020 | 0.5981 |
| Java | `apache/commons-lang` | 2022-01-30–2026-10-30 | 435 / 17 | 0.1087 | 0.1610 | 0.1674 | 0.1943 | 0.2239 |

三个仓库的测试正例都少于冻结门槛 20，结果只作探索性流程证据，不是方法排名或跨项目泛化。

JITLine 先过滤文本，再独立按时间切分。下表列出两个测试集的交集，不能把各方法的 AP 当作同一批提交上的排名。

| 仓库 | 过滤后总数 | JITLine 测试记录 / 正例 | 其他方法测试记录 | 共同测试记录 | PR 评分覆盖 |
| --- | ---: | ---: | ---: | ---: | --- |
| Flask | 852 | 131 / 15 | 265 | 94 | 提交分 0.3333，17/42 行、3/5 个文件有评分。跳过 2 个测试文件。 |
| Axios | 336 | 51 / 14 | 98 | 45 | 提交 4f6a0cb6 得分 0.7033，19/31 行、2/6 个文件有评分。文档提交和测试文件未评分，提交覆盖不完整。 |
| Commons Lang | 1848 | 278 / 13 | 435 | 260 | 提交 5a62fc10 得分 0.1833，6/7 行、1/2 个文件有评分。测试提交未评分，提交覆盖不完整。 |

行数分母只计进入分析的代码文件新增行，文件分母计整个 PR。三仓分别有 25、12、1 行没有词元贡献，未参与排名。Axios 和 Commons Lang 的覆盖标记为 `coverageComplete=false`。

语义方法训练耗时分别为 352.7、308.9、1266.5 秒；其他方法均低于 27 秒。

分支分析、开放 PR 和预测评估也实际完成：Python 分支 1829 条提交、PR 行级 17 行、测试 F1 0.1053；JavaScript 分支 212 条、PR 行级 19 行、测试 F1 0.4906；Java 分支 1795 条、PR 行级 6 行、测试分区在 0.5 阈值下没有预测为正，精确率与 F1 不可计算。Axios 修复前的 2022 年起窗口构建成功，但有界文本缺失。修复后重建超过 600 秒，最终使用 2024 年起窗口。验证集 97 条，低于概率校准所需的 100 条。分支分析因超时缩至 2026-06-01 起。隔离构建未配置 GitHub token，SZZ 使用关键词兜底。

以上结果不产生新的可选模型，不改变默认模型或用户模型选择。完整命令、指标、文本身份和限制见[多语言端到端验证证据](https://github.com/Sahier-hao/JIT/blob/main/docs/evidence/add-multilanguage-end-to-end-evidence/README.md)。

## 复跑和证据 {#reproduce}

在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-inventory --output artifacts\multilang\inventory.json
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-evaluate --output artifacts\multilang\evaluation.json
./.venv/Scripts/python.exe -m jit_baseline.cli evaluate-line-shadow `
  --input artifacts\multilang\candidates\javascript-express.jsonl `
  --input artifacts\multilang\candidates\typescript-vue-core.jsonl `
  --output artifacts\multilang\line-shadow-evaluation.json
```

原始候选 JSONL、作者数据和模型权重不进入公开构建；公开页面只保留脱敏摘要、哈希和复跑命令。冻结证据见[多语言 JIT 验证证据](https://github.com/Sahier-hao/JIT/blob/main/docs/evidence/add-multilanguage-jit-validation/README.md)。

## 相关阅读 {#related}

- [参考论文与来源](#/docs/references?section=commit-level-methods)
- [缺陷标签与评估指标](#/docs/labels-and-metrics?section=formal-vs-exploratory)
- [怎么看风险分和代码线索](#/docs/reading-results?section=line-research)
- [从数据到训练、预测与评估](#/docs/data-training-evaluation?section=models)
