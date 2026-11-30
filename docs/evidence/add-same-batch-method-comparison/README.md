# 同批行级方法比较

本目录记录 `add-same-batch-method-comparison` 的行级部分。它回答一个有限问题：当 JITLine、JIT-Fine 和 JIT-Smart 的作者行表通过固定版本 Git 仓库映射到真实新侧行号后，能否在完全相同的提交、路径和行键上并列评价。

结论只覆盖 `apache/ant-ivy` 的 10 个作者测试提交。JIT-Fine 和 JIT-Smart 使用 1 epoch CPU 小跑 checkpoint，不是作者 50 epoch 协议；JITLine 使用作者固定 JIT-Defect4J 基线。这里的数字是真实行级输出，不是模拟，也不能外推为跨项目定位收益。

## 身份映射

作者行表只提供 `commit + file + idx + text`，其中 `idx` 是作者表的枚举顺序，不是 Git 行号。映射器在固定仓库上对每个提交执行 `git show --format= --unified=0`，按同一文件和空白归一化文本匹配新侧新增行；唯一匹配记为 `matched`，同文本多行记为 `ambiguous`，缺失记为 `unmatched`。JIT-Fine 行表没有文件列，因此在其提交的全部文件中匹配；紧凑回退只忽略空白和下划线，不做相似度或模糊匹配。

| 方法 | 作者行 | 匹配 | 歧义 | 未匹配 | 覆盖率 | 去重后可评分行 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| JITLine | 594 | 544 | 42 | 8 | 91.6% | 544 |
| JIT-Fine | 346 | 312 | 31 | 3 | 90.2% | 312 |
| JIT-Smart | 688 | 563 | 49 | 76 | 81.8% | 536 |

JIT-Smart 的 688 行包含删除侧；删除侧没有新侧 Git 行号，映射后只保留新增侧，因此去重后可评分行少于匹配数。JITLine 和 JIT-Fine 的作者行表只含新增侧。

## 同批结果

### 三方法共同范围

三个方法都覆盖的提交只有 2 个，共同行键 304 条、正例 30 条。两个方法在这些键上的标签完全一致，`labelMismatches=0`。

| 方法 | 共同行 | 正例 | 含正例提交 | Hit@1 | Hit@5 | Hit@10 | Positive Recall@1 | Positive Recall@5 | Positive Recall@10 | MRR | 首个正例行数均值 | 20% 行预算召回 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| JITLine | 304 | 30 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0634 | 16.5 | 0.2333 |
| JIT-Fine | 304 | 30 | 2 | 0.0000 | 0.0000 | 0.5000 | 0.0000 | 0.0000 | 0.0333 | 0.0857 | 11.0 | 0.2333 |
| JIT-Smart | 304 | 30 | 2 | 0.5000 | 1.0000 | 1.0000 | 0.0333 | 0.2667 | 0.3333 | 0.7500 | 0.5 | 0.4000 |

### JITLine 与 JIT-Smart 的 10 提交范围

JITLine 与对齐后的 JIT-Smart 都覆盖 10 个提交，共同行键 536 条、正例 82 条。

| 方法 | 共同行 | 正例 | 含正例提交 | Hit@1 | Hit@5 | Hit@10 | Positive Recall@1 | Positive Recall@5 | Positive Recall@10 | MRR | 首个正例行数均值 | 20% 行预算召回 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| JITLine | 536 | 82 | 10 | 0.1000 | 0.4000 | 0.8000 | 0.0122 | 0.0854 | 0.2195 | 0.2470 | 6.7 | 0.2073 |
| JIT-Smart | 536 | 82 | 10 | 0.9000 | 1.0000 | 1.0000 | 0.1098 | 0.4512 | 0.5610 | 0.9500 | 0.1 | 0.5366 |

同一 536 条共同行上的固定基线：

| 排序 | Hit@1 | MRR | 20% 行预算召回 |
| --- | ---: | ---: | ---: |
| 结构启发式 | 0.4000 | 0.5075 | 0.1829 |
| 关键词启发式 | 0.3000 | 0.5102 | 0.2195 |
| 文件顺序 | 0.4000 | 0.5209 | 0.2439 |
| 随机种子 42 | 0.2000 | 0.3946 | 0.2439 |

这些基线是候选排序启发式，不是作者方法输出，不能替代 JITLine/JIT-Fine/JIT-Smart。

## 指标定义

- `Hit@K`：前 K 行至少命中一条正例的含正例提交比例。
- `Positive Recall@K`：前 K 行找回的正例数 / 全部正例数。
- `MRR`：首个正例排名的倒数均值。
- `首个正例行数`：排序中位于首个正例之前的行数；从 0 开始。
- `20% 行预算召回`：每个提交取 `ceil(0.20 × 该提交共同行数)` 行，找回正例数 / 全部正例数。
- tieRule：`score desc, path asc, line asc`。
- 所有排名为 1-based；预算按整行累计，不拆分。

## 边界

- JIT-Fine 和 JIT-Smart 是在 8/16 条训练样本上训练 1 epoch 的 CPU 小跑，不是作者 50 epoch 全量结果。JIT-Smart 在本批上的高排序指标不能写成作者协议性能。
- 只有 `apache/ant-ivy` 一个项目，10 个提交；不能声明跨项目泛化，也不能通过 LLP-07。
- JIT-Smart 的行输出包含删除侧，比较时只保留能映射到新侧的行；JITLine 和 JIT-Fine 只含新增侧。
- 作者表没有 Git 行号，映射覆盖率不是 100%；`ambiguous` 和 `unmatched` 行不进入同批比较，结论只适用于共同可评分范围。
- 报告只并列，不排序、不计算综合分。

## 复跑

仓库缓存在 `backend/.cache/author-repro/lang-repos/`（`ant-ivy`、`commons-io`、`commons-compress`、`commons-math`）和 `backend/.cache/repositories/59a656f6c3339b63.git`（`commons-lang`），均不进入 Git。在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-identity --run ..\.cache\author-repro\runs\jitline-full-1 --repo ant-ivy=.cache\author-repro\lang-repos\ant-ivy --output ..\.cache\author-repro\runs\jitline-full-1\line-identity
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-identity --run ..\.cache\author-repro\runs\jitfine-aligned-1 --repo ant-ivy=.cache\author-repro\lang-repos\ant-ivy --output ..\.cache\author-repro\runs\jitfine-aligned-1\line-identity
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-identity --run ..\.cache\author-repro\runs\jitsmart-aligned-1 --repo ant-ivy=.cache\author-repro\lang-repos\ant-ivy --output ..\.cache\author-repro\runs\jitsmart-aligned-1\line-identity
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-score --run ..\.cache\author-repro\runs\jitline-full-1 --method jitline --output ..\.cache\author-repro\runs\jitline-full-1\line-scores
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-score --run ..\.cache\author-repro\runs\jitfine-aligned-1 --method jitfine --output ..\.cache\author-repro\runs\jitfine-aligned-1\line-scores
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-score --run ..\.cache\author-repro\runs\jitsmart-aligned-1 --method jitsmart --output ..\.cache\author-repro\runs\jitsmart-aligned-1\line-scores
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-compare --method jitline=..\.cache\author-repro\runs\jitline-full-1\line-scores\line-scores.jsonl --method jitfine=..\.cache\author-repro\runs\jitfine-aligned-1\line-scores\line-scores.jsonl --method jitsmart=..\.cache\author-repro\runs\jitsmart-aligned-1\line-scores\line-scores.jsonl --output ..\.cache\author-repro\line-comparison-aligned.json
```

对齐运行可由 `author-run --test-commits` 指定与 JITLine 相同的 10 个提交；命令和运行清单保留在 `backend/.cache/author-repro/runs/`，不进入 Git。

## 文件

- `line-comparison-aligned.json`：三方法共同范围报告。
- `line-comparison-jitline-jitsmart.json`：JITLine 与 JIT-Smart 的 10 提交报告。
- `identity-summary.json`：三次身份映射的行数、匹配状态、覆盖率和仓库版本。
- `source-index.json`：运行标识、仓库版本和报告哈希。

## 验证

- `backend/tests/test_author_repro.py` 与 `test_author_line_scoring.py` 共 16 项通过。
- 身份映射和三方法比较均由真实作者行输出、真实 Git 提交和真实 diff 生成；没有手填行号或指标。
