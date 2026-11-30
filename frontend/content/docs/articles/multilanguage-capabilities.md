JIT 的“支持某种语言”不是一个二选一标签。论文里验证过、作者代码复现过、我们在该语言上跑过测试、产品里能选择对应模型，是四个不同的事实。本页把 2026-11-29 的公开证据放在一起，说明现在能读到什么、不能推出什么。

## 四种事实不要混在一起 {#four-facts}

| 事实 | 回答的问题 | 本项目的当前说法 |
| --- | --- | --- |
| 论文验证过 | 原论文报告了什么 | 五种方法都有论文或作者材料，但数据、划分和实验协议不同 |
| 作者方法复现过 | 我们是否真的运行了作者入口 | Kamei、DeepJIT 有真实作者输入运行；JITLine、JIT-Fine、JIT-Smart 有真实小跑和明确阻塞 |
| 在目标语言上测过 | 是否有该语言的固定仓库、标签和候选 | 七种语言都有固定仓库；Python 有两个，其余六种各一个 |
| 产品里可以选择 | 是否有已登记、兼容、可加载的模型 | 本轮没有新的多语言研究模型通过发布资格或进入选择器 |

因此，“仓库里有 C++ 文件”不等于“C++ 行级模型可用”，“我们跑过 C++ 数据”也不等于“产品支持 C++ 行级定位”。

## 七语言当前证据 {#language-evidence}

本轮固定输入均为公开仓库的单个 revision，使用 `mature-observed-v1` 标签、`temporal-70-15-15` 仓库内时间切分和完整 diff 新侧候选。表内 AP、ROC-AUC 只用于该仓库内核对，不用于跨语言排名。

| 语言 | 仓库 | 成熟记录 / 正例 | 测试正例 | AP | ROC-AUC | 候选行 / 正例 | 状态 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Java | `apache/commons-lang` | 2,899 / 158 | 17 | 0.1087 | 0.6804 | 76,290 / 731 | 探索性：测试正例少于 20 |
| JavaScript | `expressjs/express` | 5,457 / 808 | 78 | 0.1952 | 0.7057 | 28,315 / 3,562 | 单仓库研究 |
| TypeScript | `vuejs/core` | 2,903 / 903 | 68 | 0.3283 | 0.7030 | 99,934 / 5,835 | 单仓库研究 |
| Python | `pydantic/pydantic` | 5,553 / 1,348 | 83 | 0.3155 | 0.7834 | 105,955 / 7,620 | 两仓库之一，prior-used |
| Python | `scikit-learn/scikit-learn` | 6,027 / 585 | 63 | 0.3439 | 0.7918 | 122,196 / 3,386 | 两仓库之一，prior-used |
| C | `redis/redis` | 2,347 / 563 | 68 | 0.5361 | 0.7489 | 226,593 / 6,712 | 单仓库研究 |
| C++ | `fmtlib/fmt` | 760 / 79 | 7 | 0.0967 | 0.6582 | 10,939 / 122 | 探索性：测试正例少于 20 |
| Go | `spf13/cobra` | 172 / 11 | 1 | 0.1250 | 0.7200 | 4,243 / 39 | 不足：正例和含正例提交都少于门槛 |

JavaScript 与 TypeScript 分开统计，C 与 C++ 也分开统计。C 列包含按 `c` 解释的 `.h` 文件；跨语言仓库中的 `.h` 没有显式语言提示时保留为 `other`，不会按仓库主语言猜测。

Python 已有两个有效仓库，其余六种语言各一个；所有仓库都在过去训练或观察中使用，不能重新包装成全新盲测。Python Kamei 的两个仓库都达到测试正例门槛，因此该格标为正式评价，但这仍不是未见仓库泛化。

## 五套方法能做到哪一层 {#method-capabilities}

| 方法 | 提交级输出 | 行级输出 | 当前证据等级 | 具体边界 |
| --- | --- | --- | --- | --- |
| Kamei 提交级基线 | 是 | 不提供 | 研究基线 | 七语言仓库内运行；统一 14 字段不是论文原配置 |
| DeepJIT | 是 | 不提供 | 作者输入推理 | 作者 OpenStack 权重和测试快照；25 epoch 训练未复跑 |
| JITLine | 是 | 作者表索引 | 研究预览 | 原 train/test pickle 缺失；发布表经过命名版本和重建切分 |
| JIT-Fine | 是 | 注意力行排序 | 研究预览 | CPU 真实小跑；作者 50 epoch 协议未完成 |
| JIT-Smart | 是 | 联合逐行输出 | 研究预览 | CPU 项目内与跨项目小跑；完整联合训练未完成 |

Kamei 和 DeepJIT 的行级栏写“不提供”是方法边界，不是数据缺失。JITLine、JIT-Fine、JIT-Smart 的行表只有作者文件与表内索引，缺少真实 Git 行号时不会伪造行号。

## 一个混合语言 PR 怎么读 {#mixed-language-example}

下面是脱敏示例，不对应真实仓库：

```text
example/service
  src/api.py        # 修改异常处理和请求调用
  web/client.ts     # 修改请求重试
  native/parser.cpp # 调整解析器边界
```

1. **先看提交分**：如果当前选择的是已登记的提交级模型，分数来自该固定模型、schema 和提交特征。它不因为仓库主语言是 C++ 就自动变成行级结果，也不表示缺陷概率。
2. **再看行级研究**：当前冻结行模型只支持 JavaScript/TypeScript。`web/client.ts` 的新增/修改行可能出现在「行级排序（研究）」；`src/api.py` 和 `native/parser.cpp` 会显示语言未覆盖，不能把缺失排序当成“这些行没有风险”。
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
- 行模型适用的 fresh-unseen 仓库为 0 个：`express`、`vue-core` 都已观察；`fmt`/`cobra` 虽为 fresh-unseen，但冻结行模型不支持 C++/Go。因此 **门槛未通过**。

这不是“模型没有价值”的结论，而是“还不能按产品规则宣称定位收益”。行级排序继续作为研究阅读提示，且只覆盖 JavaScript/TypeScript。

## 复跑和证据 {#reproduce}

在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-inventory --output artifacts\multilang\inventory.json
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-evaluate --output artifacts\multilang\evaluation-second-repo.json --evidence-dir ..\docs\evidence\add-second-language-repositories
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-capabilities --evaluation artifacts\multilang\evaluation-second-repo.json --evidence-dir ..\docs\evidence\add-second-language-repositories --output jit_baseline\multilanguage_capabilities.json
./.venv/Scripts/python.exe -m jit_baseline.cli evaluate-line-shadow `
  --input artifacts\multilang\candidates\javascript-express.jsonl `
  --input artifacts\multilang\candidates\typescript-vue-core.jsonl `
  --output artifacts\multilang\line-shadow-evaluation.json
```

原始候选 JSONL、作者数据和模型权重不进入公开构建；公开页面只保留脱敏摘要、哈希和复跑命令。冻结证据见[第二仓库与历史用途](https://github.com/Sahier-hao/JIT/blob/main/docs/evidence/add-second-language-repositories/README.md)和[多语言 JIT 验证证据](https://github.com/Sahier-hao/JIT/blob/main/docs/evidence/add-multilanguage-jit-validation/README.md)。

## 相关阅读 {#related}

- [缺陷标签与评估指标](#/docs/labels-and-metrics?section=formal-vs-exploratory)
- [怎么看风险分和代码线索](#/docs/reading-results?section=line-research)
- [从数据到训练、预测与评估](#/docs/data-training-evaluation?section=models)
