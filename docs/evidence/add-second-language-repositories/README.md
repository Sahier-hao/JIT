# 第二仓库与历史用途结构化

本目录对应 OpenSpec 变更 `add-second-language-repositories`，记录 2026-11-30 实际核对的第二仓库、结构化历史用途和重新评价结果。

## 结构化历史用途

registry 已为每个仓库增加 `priorUseClass`。`unseenEligible` 只认 `fresh-unseen`，不再用自由文本子串推断。

| 语言 | 仓库 | priorUseClass | 是否计入 fresh-unseen |
| --- | --- | --- | --- |
| Java | `apache/commons-lang` | `model-training` | 否 |
| JavaScript | `expressjs/express` | `experiment-observed` | 否 |
| TypeScript | `vuejs/core` | `model-training` | 否 |
| Python | `pydantic/pydantic` | `model-training` | 否 |
| Python | `scikit-learn/scikit-learn` | `model-training` | 否 |
| C | `redis/redis` | `model-training` | 否 |
| C++ | `fmtlib/fmt` | `fresh-unseen` | 是，但行模型不支持 C++ |
| Go | `spf13/cobra` | `fresh-unseen` | 是，但行模型不支持 Go |

## 第二仓库

选择 `scikit-learn/scikit-learn` 作为 Python 第二仓库，原因是 manifest 可加载、固定 revision 存在、许可证可复核、成熟标签和样本门槛均满足：

| 项 | 值 |
| --- | --- |
| revision | `583b8c40912b9b57f59fd4ab2f63d961e6dafe57` |
| 许可证 | BSD-3-Clause（`COPYING`） |
| manifest | `kamei14-git-v2-scikit-learn-2022-01-02_2026-10-29-d3b9da2d.json` |
| 成熟记录 / 正例 | 6,027 / 585 |
| 测试成员 / 正例 | 905 / 63 |
| 完整候选行 | 122,196 |
| 候选正例行 | 3,386 |
| 含正例候选提交 | 478 |
| 历史用途 | 四项目 pooled 基线和当前 schema 训练 |

Python 现在有两个仓库；Kamei 的两个仓库运行都达到 `minimumTestPositives=20`，因此 Python Kamei 格标为 `formal-evaluation`。这不是未见仓库泛化：两个仓库都是 prior-used。

## 重新评价

| 指标 | 值 |
| --- | ---: |
| 矩阵格 | 35 |
| 有真实运行 | 19 |
| 具体阻塞 | 16 |
| 正式评价 | 1（Python Kamei） |
| fresh-unseen 行模型适用仓库 | 0 |

其他六种语言仍只有一个仓库。C++/Go 的 `fresh-unseen` 仓库不进入行模型门槛，因为冻结 `line-model-v1` 只支持 JavaScript/TypeScript；`express` 和 `vue-core` 都是历史已观察仓库，所以 `unseenEligible=[]`，LLP-07 未通过。

## 未采用的候选

- `pallets/flask`：新版本 `...9eb509da` 可加载（3,694 / 418，测试 560 / 36），但历史用于 flask 三年基线和训练任务；本轮没有把它作为第二仓库，避免用旧 manifest 的 legacy 标签与成熟版本混用。
- `axios/axios`：manifest 的 SZZ 证据在预算内截断，`load_dataset` 拒绝；固定切分测试段只有 0 个正例，不能入 registry。

## 复跑

在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli line-candidates data/datasets/kamei14-git-v2-scikit-learn/kamei14-git-v2-scikit-learn-2022-01-02_2026-10-29-d3b9da2d.json --repo .cache/repositories/8e773aa72402b28a.git --output artifacts/multilang/candidates/python-scikit-learn.jsonl
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-inventory --output artifacts/multilang/inventory.json
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-evaluate --runs-root artifacts/multilang/runs --output artifacts/multilang/evaluation-second-repo.json --evidence-dir ..\docs\evidence\_run\add-second-language-repositories
```

原始 CSV、候选 JSONL、本地裸克隆和运行目录不进入 Git。

## 文件

- `languages.json`：八条仓库输入的成熟度、候选和语言占比。
- `method-matrix.json`：35 格矩阵，Python Kamei 为正式评价。
- `matrix.json`：矩阵稳定别名。
- `status.json`：运行/阻塞/正式计数和 LLP-07 门槛。
- `source-index.json`：八条仓库的来源、revision、`priorUseClass` 和哈希。
- `line-baselines.json`、`commit-evaluation.json`、`commit-comparison.json`：提交与行级基线。

## 验证

- `backend/tests/test_multilanguage.py`：11 passed。
- 证据由真实 manifest、固定 Git revision、真实候选和运行目录生成；没有手填指标。
