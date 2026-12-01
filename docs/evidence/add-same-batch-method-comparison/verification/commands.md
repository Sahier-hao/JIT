# 运行记录

## 环境

- Python 3.14.2
- torch 2.14.1+cpu
- transformers 5.21.1
- scikit-learn 1.9.1
- pandas 2.3.3
- numpy 2.5.3
- CUDA 不可用

## 对齐运行

JITLine 使用已有 `jitline-full-1`（作者固定 JIT-Defect4J 基线，10 个 ant-ivy 测试提交）。JIT-Fine 和 JIT-Smart 使用与这 10 个提交相同的 `--test-commits` 过滤，训练规模保持小跑：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli author-run --method jitfine --max-train 8 --max-valid 4 --epochs 1 --batch-size 1 --test-commits <10 commit ids> --output ..\.cache\author-repro\runs\jitfine-aligned-1
./.venv/Scripts/python.exe -m jit_baseline.cli author-run --method jitsmart --max-train 16 --max-valid 8 --epochs 1 --batch-size 1 --test-commits <10 commit ids> --output ..\.cache\author-repro\runs\jitsmart-aligned-1
```

提交清单来自 `jitline-full-1/line-predictions.jsonl` 的去重 `commitId`，运行清单 `config.testCommitFilter` 保存同一列表。

## 身份、评分与比较

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-identity --run ..\.cache\author-repro\runs\jitline-full-1 --repo ant-ivy=.cache\author-repro\lang-repos\ant-ivy --output ..\.cache\author-repro\runs\jitline-full-1\line-identity
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-identity --run ..\.cache\author-repro\runs\jitfine-aligned-1 --repo ant-ivy=.cache\author-repro\lang-repos\ant-ivy --output ..\.cache\author-repro\runs\jitfine-aligned-1\line-identity
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-identity --run ..\.cache\author-repro\runs\jitsmart-aligned-1 --repo ant-ivy=.cache\author-repro\lang-repos\ant-ivy --output ..\.cache\author-repro\runs\jitsmart-aligned-1\line-identity
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-score --run ..\.cache\author-repro\runs\jitline-full-1 --method jitline --output ..\.cache\author-repro\runs\jitline-full-1\line-scores
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-score --run ..\.cache\author-repro\runs\jitfine-aligned-1 --method jitfine --output ..\.cache\author-repro\runs\jitfine-aligned-1\line-scores
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-score --run ..\.cache\author-repro\runs\jitsmart-aligned-1 --method jitsmart --output ..\.cache\author-repro\runs\jitsmart-aligned-1\line-scores
./.venv/Scripts/python.exe -m jit_baseline.cli author-line-compare --method jitline=..\.cache\author-repro\runs\jitline-full-1\line-scores\line-scores.jsonl --method jitfine=..\.cache\author-repro\runs\jitfine-aligned-1\line-scores\line-scores.jsonl --method jitsmart=..\.cache\author-repro\runs\jitsmart-aligned-1\line-scores\line-scores.jsonl --output ..\.cache\author-repro\line-comparison-aligned.json
```

## 测试

见 `tests.log`：`tests/test_author_repro.py` 与 `tests/test_author_line_scoring.py` 共 16 passed，exit 0。测试覆盖唯一文本匹配、重复文本歧义、缺失仓库、统一评分字段和精确共同键比较。
