# Java 行级研究模型与首发证据

本目录记录 `2026-12-01-add-java-line-review-model` 的真实训练、完整候选影子评估和候选方法盘点。结论是：Java 行级排序可以作为独立研究预览接入真实 PR 文件视图，但不通过 LLP-07 定位收益门槛，也不进入模型目录、默认模型或提交级风险。

## 模型身份

| 项 | 值 |
| --- | --- |
| 模型 ID | `line-model-java-v1` |
| 名称 | Java 行级研究模型 |
| 方法 | `linear-logodds-line-v1` |
| 产物 | `backend/research/line-model-java-v1.json` |
| 产物 SHA-256 | `3fe3844ce9762926d8174c342d773f8c8f4dd5cdc9916ddba4a6b92113b459e7` |
| 覆盖语言 | `java` |
| 输入 | 固定 patch 新侧新增/修改行文本与行内结构特征 |
| 输出 | 0–1 研究排序分；前 3 个非零 `log-odds` 行内特征贡献；截距与其余贡献合计 |
| 发布状态 | 研究预览；未登记目录库；不是默认模型 |

产物是系数 JSON，不含 pickle，`artifactSha256` 覆盖全部字段；请求时只读该文件，不训练、不写目录库。

## 训练输入与切分

- 数据集：`kamei14-git-v2-commons-lang`，revision `00efc7500abe2d1a810cb7138995c2dfbe5fa9a2`。
- 标签：`szz-full-v1` 历史 SZZ 弱标签；正例行来自引入证据，负例来自同文件 1:1 抽样。
- 行样本：1,296 条 Java 行；正例 731，负例 565；105 个训练提交，27 个测试提交。
- 切分：按提交分组随机 20% 留出（`line-train --language java --no-text --no-position-features`）。
- 特征：行长、缩进、注释、`if/for/while/return/try/catch`、赋值、比较、调用、成员访问、索引、标识符、数字字符和 `language:java`；不使用文件位置或提交级特征，因此 patch 文本足够打分。

该切分是同一仓库内的提交分组留出，不是跨仓库留出，也不是人工复核的盲测。

## 留出指标

| 指标 | 值 |
| --- | ---: |
| ROC-AUC | 0.7601 |
| PR-AUC | 0.7454 |
| Brier | 0.1974 |
| Precision @0.5 | 0.6875 |
| Recall @0.5 | 0.5978 |
| F1 @0.5 | 0.6395 |

这些数值只说明固定实验、切分和导出链路可运行；正负例来自同文件抽样，分数未做概率校准，不能当作缺陷概率。

## 完整候选影子评估

在 `java-commons-lang` 完整候选 JSONL（76,290 条 Java 候选行、132 个含正例提交、731 条正例）上，冻结模型不重训练、不调参：

| 排序 | Recall@1 | Recall@5 | Recall@10 | MRR | 首个正例行数均值 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `line-model-java-v1` | 0.1634 | 0.4790 | 0.6240 | 0.4762 | 17.53 |
| 文件顺序 | 0.1176 | 0.3620 | 0.5057 | 0.3392 | 34.43 |
| 随机种子 42 | 0.1223 | 0.3690 | 0.5068 | 0.3638 | 21.90 |
| 随机种子 43 | 0.1697 | 0.3819 | 0.4889 | 0.4124 | 19.02 |
| 随机种子 44 | 0.1301 | 0.3549 | 0.5029 | 0.3762 | 20.73 |

模型在 Recall@5、Recall@10、MRR 和首个正例行数上优于全部基线；Recall@1 低于随机种子 43。因为 `Recall@1` 未稳定优于全部基线，`betterOnEveryMetric=false`。

该仓库同时是模型训练仓库，影子报告记录 `relationshipToModel=training`，不是未见仓库。当前没有第二个满足样本门槛的 Java 仓库，`thresholdEligibleRepos=1`、`unseenEligibleRepos=0`，LLP-07 门槛未通过。

## 候选方法盘点与首发决定

作者方法的真实运行、材料哈希和行级输出保留原有口径：

| 方法 | 可运行产物 | 行级输出 | 真实 Git 行身份 | 当前阻塞 |
| --- | --- | --- | --- | --- |
| JITLine | `model.joblib`（pickle），JIT-Defect4J 作者固定基线 | LIME 词元贡献聚合到作者表 `file/idx` | `gitLine=null`；需额外映射，ant-ivy 映射 544/594 行 | 行输出不是请求内可移植模型；无真实 Git 行号 |
| JIT-Fine | `model.pt` 498,702,535 字节，1 epoch CPU 小跑 | 注意力行 | 映射 312/346 行 | 作者 50 epoch 协议未完成；依赖 CodeBERT |
| JIT-Smart | `model.pt` 515,792,679 字节，1 epoch CPU 小跑 | HAN 逐行分 | 映射 536/688 行（去重后可评分 536） | 作者 50 epoch 协议未完成；依赖 CodeBERT |

在 `apache/ant-ivy` 的 10 个作者测试提交上，JITLine 与 JIT-Smart 共同覆盖 10 个提交、536 条行键；JIT-Smart 的 `Hit@1/MRR/20% 行预算召回` 为 0.9000/0.9500/0.5366，JITLine 为 0.1000/0.2470/0.2073。三方法共同覆盖只有 2 个提交、304 条行键，JIT-Smart 的 MRR 为 0.7500。详细表和定义见[同批行级方法比较](../add-same-batch-method-comparison/README.md)，提交级同批结果见[同批提交比较](../add-same-batch-method-comparison/commit-comparison.md)。

首发选择 `line-model-java-v1`，不是因为它在这些指标上必然优于 JIT-Smart，而是因为：

1. 只有它能对任意固定 Java PR patch 在请求内直接打分，产物可移植、无 pickle、无 GPU/CodeBERT 依赖。
2. JIT-Smart 的较高排序指标来自 1 epoch CPU 小跑、2 个共同提交和作者表映射候选，不是作者协议，也不覆盖任意 PR 文件。
3. JITLine/JIT-Fine/JIT-Smart 都没有把“任意 Java PR 新增行 → 真实 Git 行号 → 稳定请求内输出”做成可交付模型；它们继续作为研究方法证据，不进入首发入口。
4. 首发仍是研究预览：LLP-07 未通过，页面固定标注“研究排序，不是缺陷概率”。

## 复跑

在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli line-dataset data/datasets/kamei14-git-v2-commons-lang/kamei14-git-v2-commons-lang-2022-01-30_2026-10-30.json --output artifacts/line-training/java-commons-lang-same.jsonl --negatives-per-positive 1 --negative-mode same-file --context 2 --seed 42
./.venv/Scripts/python.exe -m jit_baseline.cli line-train --input artifacts/line-training/java-commons-lang-same.jsonl --language java --no-text --no-position-features --output artifacts/line-training/java-report.json --manifest artifacts/line-training/java-manifest.json --preview-model-output research/line-model-java-v1.json
./.venv/Scripts/python.exe -m jit_baseline.cli evaluate-line-shadow --input artifacts/multilang/candidates/java-commons-lang.jsonl --model research/line-model-java-v1.json --output artifacts/line-training/java-shadow.json
```

完整候选 JSONL、原始仓库和行样本不进入 Git；来源、revision 和哈希见 `source-index.json`。

## 文件

- `model-card.json`：模型身份、训练摘要、限制和发布边界。
- `model-report.json`：训练与留出指标报告。
- `model-manifest.json`：输入哈希、切分成员哈希、特征、环境与复现命令。
- `line-shadow.json`：完整候选影子评估与基线。
- `source-index.json`：模型、输入与报告的 SHA-256。
- `verification/`：本轮验证命令与结果。

## 真实验收

在隔离数据库和本机生产构建上打开真实 Java PR `apache/commons-lang#1901`：

- 固定快照 `d0d28b63-dad9-57b4-bed4-8b3924664c6b`，head `d1e4dce2d3ca33594c7e11fadc290d8bc33501ff`；
- 提交级模型 `cbc89403-33a8-4643-90ab-40f9938e2dcd`（kamei14-git-v2），提交分 `0.635`，解释 `occlusion-mean-v1` 绑定同一模型与运行；
- `DataSize.java` 行级排序 164 行，模型 `line-model-java-v1`，点击定位到 Git 第 113 行；
- `changes.xml` 返回 `unsupported-language`，测试路径返回 `generated-or-skipped-path`，均不补造行；
- 行级产物缺失、模型停用、数据库恢复副本和服务重启的隔离演练均保留历史结果。

详细 URL、快照、命令、截图与未完成项见[验收记录](verification/acceptance.md)。

## 限制

- 历史 SZZ 弱标签；未观测行不是已证实无缺陷。
- 同仓库提交分组留出，不是未见仓库；单一 Java 仓库，不能宣称跨项目泛化或定位收益。
- 行内形态特征容量有限；Recall@1 未稳定优于全部随机基线。
- 排序分未校准，不是缺陷概率；不改变提交风险、静态规则、个人草稿或合并状态。
- 模型不进入目录库，不登记为可选模型，不改变任何默认策略。
