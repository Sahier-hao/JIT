# JavaScript 和 TypeScript 外部仓库评价

本轮继续用已经登记过的 JITLine pooled 试用包、两个 DeepJIT 消息版、JIT-Fine 和 JIT-Smart 权重。四个外部仓库均未出现在 pooled JITLine 的训练仓库清单中。公开预训练材料的项目重合情况未核对。

## 固定输入

| 语言 | 仓库 | 许可证 | 固定 Git 提交 |
| --- | --- | --- | --- |
| JavaScript | Koa | MIT | [2862e789](https://github.com/koajs/koa/tree/2862e789fc20232aa7ee30a4c99a71862cc8f580) |
| JavaScript | Joi | BSD-3-Clause | [7cfb3ce2](https://github.com/hapijs/joi/tree/7cfb3ce20017a4289f7efdcd8803625d4be889df) |
| TypeScript | Got | MIT | [c196ad00](https://github.com/sindresorhus/got/tree/c196ad006b5c5c21717bafb93a384e68d2f33998) |
| TypeScript | React Hook Form | MIT | [1182fd0f](https://github.com/react-hook-form/react-hook-form/tree/1182fd0ff0f05abff61364277f8853c2b804574f) |

JavaScript 的样本从 2019-01-01 起，TypeScript 从 2022-01-01 起。两者的样本截止为 2025-12-31，SZZ 观察截止为 2026-06-30，成熟期均为 90 天。按文件路径区分 JavaScript 与 TypeScript。提交度量由整个 Git 变更计算，模型代码输入只取对应语言的真实改动。SZZ 提交标签是修复回溯得到的观察结果。

协议在读取标签和评分前固定。超过 220 条候选提交时，按时间和 SHA 排序，取每个等宽时间秩区间的中点。输入校验产生的后续排除单独计数。两套协议记录相同试用权重身份。[JavaScript 协议](javascript-protocol.json) · [TypeScript 协议](typescript-protocol.json)

三种行级模型仍分别使用 LIME 词元贡献、CLS 注意力和 HAN 行分类分。完整行范围包含入评提交中含有可定位正例的所有合格目标语言新增行。未得分的正例保留在完整范围的召回分母。共同可评分范围只含三种行级方法均实际给分的行。两个 DeepJIT 消息版只产生提交分。

## 样本与标签完整度

| 仓库 | 原始提交 | 有目标候选 | 入评提交 / 正例 | 完整行候选 / 正例行 | 含行正例提交 | 观察 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Koa | 265 | 82 | 82 / 27 | 4,215 / 220 | 23 | 文件回溯范围和证据范围均触及上限 |
| Joi | 789 | 455 | 220 / 126 | 12,140 / 3,586 | 125 | 文件回溯范围触及上限 |
| Got | 228 | 106 | 106 / 40 | 969 / 165 | 38 | 完整 |
| React Hook Form | 855 | 514 | 220 / 108 | 5,899 / 730 | 99 | 文件回溯范围和证据范围均触及上限 |

四个仓库的 Git 历史均完整，SZZ 每仓库时间预算为 600 秒，每文件回溯范围上限为 500。Koa、Joi、React Hook Form 因范围上限保留受限结果。Got 的观察完整，提交正例与含行正例提交达标，完整行候选比 1,000 条门槛少 31 条。Joi 与 React Hook Form 的时间取样均保留恰好 220 条，四个仓库均没有在锁定后因模型输入检查被排除的提交。

## 同批提交评分

五个试用包在四个库完成 20 次运行，各自覆盖同库全部冻结成员。每格显示 AP 和 20% 改动行预算下的提交正例召回。

| 试用包 | Koa AP / Recall@20%LOC | Joi AP / Recall@20%LOC | Got AP / Recall@20%LOC | React Hook Form AP / Recall@20%LOC |
| --- | --- | --- | --- | --- |
| JITLine pooled | 0.6013 / 0.0370 | 0.9028 / 0.1508 | 0.5335 / 0.1000 | 0.7025 / 0.0278 |
| DeepJIT 作者消息版 | 0.2797 / 0.3333 | 0.5537 / 0.2698 | 0.4131 / 0.2750 | 0.5040 / 0.0741 |
| DeepJIT 25 epoch 消息版 | 0.3652 / 0.4074 | 0.4920 / 0.1905 | 0.4031 / 0.2000 | 0.5699 / 0.0556 |
| JIT-Fine 迁移权重 | 0.5285 / 0.0741 | 0.8101 / 0.1508 | 0.4386 / 0.0750 | 0.5663 / 0.0556 |
| JIT-Smart 迁移权重 | 0.4652 / 0.0000 | 0.6043 / 0.1349 | 0.5260 / 0.2750 | 0.5767 / 0.1111 |

逐库 JSON 还保存 ROC-AUC、阈值 0.5 的分类指标、Popt、首个正例成本与固定基线。JITLine 在 Joi 的 AP 为 0.9028，在 20% 改动行预算下召回率为 0.1508。固定预算指标保留了按整个提交审查的成本约束。

## 行证据覆盖

| 仓库 | 完整候选 | JITLine 有分行 | JIT-Fine 有分行 | JIT-Smart 有分行 | 共同有分行 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Koa | 4,215 | 727 | 356 | 1,005 | 273 |
| Joi | 12,140 | 6,795 | 2,400 | 5,838 | 1,643 |
| Got | 969 | 622 | 378 | 969 | 271 |
| React Hook Form | 5,899 | 2,598 | 1,556 | 4,635 | 771 |

逐库 JSON 保留完整与共同范围的 MRR、Hit@K、正例行召回、文件顺序和三个固定随机基线。JIT-Fine 和 JIT-Smart 的截断计数随原预测报告保留。

## 门槛结果

JavaScript 的提交和行级合格仓库均为 0。TypeScript 只有 Got 通过提交样本门槛，行级合格仓库为 0。两种语言均需至少两个合格仓库，本轮证据等级为探索性。

- JavaScript [Koa](koa-results.json) · [Joi](joi-results.json) · [语言汇总](javascript-aggregate.json)
- TypeScript [Got](got-results.json) · [React Hook Form](react-hook-form-results.json) · [语言汇总](typescript-aggregate.json)

## 复跑

从仓库根目录运行。准备对应仓库的完整 Git 对象和已有试用包，模型目录结构见 [试用模型包](../add-jitline-multilanguage-review/README.md)。

```powershell
$env:PYTHONPATH = 'backend'
$env:JIT_SZZ_MAX_SECONDS = '600'
$python = 'backend/.venv/Scripts/python.exe'
$script = 'backend/scripts/evaluate_external_trials.py'
$protocol = 'docs/evidence/evaluate-js-ts-external-trials/javascript-protocol.json'
$run = '<新运行目录>'
& $python $script $protocol prepare koa '<固定 Git 仓库>' $run
& $python $script $protocol score-all $run '<试用包父目录>'
& $python $script $protocol summarize $run '<单仓库结果.json>'
# 按同一协议完成第二个仓库后，按语言汇总。
& $python $script $protocol aggregate '<语言总览.json>' '<第一个仓库结果.json>' '<第二个仓库结果.json>'
```

`score-all` 逐个运行协议中的模型。单个方法失败时继续其余方法并返回失败清单。再次运行会核对并复用已完成结果。原 Python 命令仍可从原路径调用。

冻结成员、候选代码、模型包与逐条预测保存在本地运行目录，公开 JSON 保留模型、输入、预测与候选摘要，便于独立复算。

## 回归

后端相关测试 29 项通过。两份 Python 旧入口重汇总的 SHA-256 分别与原记录一致。统一批量入口对已有的 Marshmallow 五份预测重新核验并复用，验证过程中使用空模型路径。

逐条回读并核对四库的冻结成员、候选与 20 份预测文件。所有方法的提交身份与对应冻结成员一致，完整与共同范围的行数可从原预测复算。
