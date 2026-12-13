# 多语言端到端验证证据

本目录对应 OpenSpec 变更 `add-multilanguage-end-to-end-evidence`。2026-12-13 在隔离临时根中，使用一次性普通账户、独立目录库、独立端口和只读公开 Git 缓存副本，从用户入口完成「从仓库构建 → 质量评价 → 训练 → 显式登记 → 分支分析 → 开放 PR 打分与行级排序 → 缺陷预测与评估」。

三个仓库都是仓库内时间切分；所有测试正例都少于冻结门槛 20，结果只用于证明流程可运行，不是跨项目泛化，也不产生新的可选模型或默认模型。

## 数据

| 语言 | 仓库 | revision | 数据窗口 | 全部记录 / 正例 | 成熟记录 / 正例 | 测试成员 / 正例 | 文本记录 / 截断 | 质量（完整性 / 一致性 / 准确性） |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| Python | `pallets/flask` | `49943b5a94413a530761350f04e896f76e8d620e` | 2016-01-02–2024-11-27 | 1769 / 124 | 1731 / 124 | 265 / 15 | 1829 / 195 | problem / problem / problem |
| JavaScript | `axios/axios` | `9f0f4ddfe72b4c06afafe1a658e6ee53d35b5760` | 2024-01-02–2026-11-16 | 752 / 198 | 647 / 192 | 98 / 14 | 775 / 251 | problem / pass / problem |
| Java | `apache/commons-lang` | `4ff050ac782cdb3e6280164f6d4667412f95f5ce` | 2022-01-30–2026-10-30 | 3330 / 170 | 2899 / 158 | 435 / 17 | 3473 / 447 | problem / pass / problem |

| 仓库 | 全部记录正例率 | 未成熟占全部记录 | 成熟记录正例率 |
| --- | ---: | ---: | ---: |
| pallets/flask | 7.01% | 38 / 1769（2.15%） | 7.16% |
| axios/axios | 26.33% | 105 / 752（13.96%） | 29.68% |
| apache/commons-lang | 5.11% | 431 / 3330（12.94%） | 5.45% |

成熟正例只统计已满观察期的提交。Axios 和 Commons Lang 分别有 6 条和 12 条正例尚未成熟，未进入训练、验证或测试。

## 五种方法

指标来自各方法冻结测试分区；耗时是训练任务墙钟时间。JITLine 先过滤文本，再独立按时间切分。下表列出两个测试集的交集，不能把各方法的 AP 当作同一批提交上的排名。

| 仓库 | 过滤后总数 | JITLine 测试记录 / 正例 | 其他方法测试记录 | 共同测试记录 | PR 评分覆盖 |
| --- | ---: | ---: | ---: | ---: | --- |
| Flask | 852 | 131 / 15 | 265 | 94 | 提交分 0.3333，17/42 行、3/5 个文件有评分。跳过 2 个测试文件。 |
| Axios | 336 | 51 / 14 | 98 | 45 | 提交 4f6a0cb6 得分 0.7033，19/31 行、2/6 个文件有评分。文档提交和测试文件未评分，提交覆盖不完整。 |
| Commons Lang | 1848 | 278 / 13 | 435 | 260 | 提交 5a62fc10 得分 0.1833，6/7 行、1/2 个文件有评分。测试提交未评分，提交覆盖不完整。 |

行数分母只计进入分析的代码文件新增行，文件分母计整个 PR。三仓分别有 25、12、1 行没有词元贡献，未参与排名。Axios 和 Commons Lang 的覆盖标记为 `coverageComplete=false`。

分支分析的结束日期不计入窗口。`totalSeconds` 只汇总五项训练任务的耗时。

| 语言 | 方法 | AP | ROC-AUC | Recall@20% | Popt | 耗时（秒） | 评价样本 / 正例 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Python | 逻辑回归 · L2 | 0.2749 | 0.7696 | 0.0667 | 0.8329 | 6.8 | 265 / 15 |
| Python | 随机森林 | 0.3250 | 0.8079 | 0.2000 | 0.8353 | 7.1 | 265 / 15 |
| Python | 多层感知机 | 0.1869 | 0.7717 | 0.0000 | 0.8347 | 10.2 | 265 / 15 |
| Python | JITLine | 0.4712 | 0.8043 | 0.1333 | 0.7669 | 7.9 | 131 / 15 |
| Python | CodeBERT 语义 + 专家 · 逻辑回归 | 0.2700 | 0.7973 | 0.0000 | 0.8195 | 352.7 | 265 / 15 |
| JavaScript | 逻辑回归 · L2 | 0.4404 | 0.8452 | 0.4286 | 0.8988 | 14.5 | 98 / 14 |
| JavaScript | 随机森林 | 0.2606 | 0.7670 | 0.2857 | 0.8292 | 14.7 | 98 / 14 |
| JavaScript | 多层感知机 | 0.5410 | 0.8503 | 0.2143 | 0.8504 | 20.8 | 98 / 14 |
| JavaScript | JITLine | 0.4020 | 0.6448 | 0.2143 | 0.8100 | 19.9 | 51 / 14 |
| JavaScript | CodeBERT 语义 + 专家 · 逻辑回归 | 0.5981 | 0.8946 | 0.4286 | 0.9076 | 308.9 | 98 / 14 |
| Java | 逻辑回归 · L2 | 0.1087 | 0.6804 | 0.1176 | 0.8475 | 13.4 | 435 / 17 |
| Java | 随机森林 | 0.1610 | 0.6950 | 0.1176 | 0.8499 | 22.8 | 435 / 17 |
| Java | 多层感知机 | 0.1674 | 0.7088 | 0.3529 | 0.8523 | 26.3 | 435 / 17 |
| Java | JITLine | 0.1943 | 0.6774 | 0.3077 | 0.7423 | 21.3 | 278 / 13 |
| Java | CodeBERT 语义 + 专家 · 逻辑回归 | 0.2239 | 0.7388 | 0.3529 | 0.8767 | 1266.5 | 435 / 17 |

## 产品流程

- **Python**：分支分析 2016-01-01–2024-11-28 完成 1829 条提交评分，模型 逻辑回归 · L2，耗时 146.3 秒；PR #5918（base `d8eaaba824655046958d1a97f11780de460c3271`，head `a82e942870b6472bb40017349cca772c242eb1ad`）提交 1/1 条、行级排序 17 行、覆盖 3 个文件；预测评估：测试 265 / 正例 15；阈值 0.5，精确率 0.2500，召回率 0.0667，F1 0.1053。
- **JavaScript**：分支分析 2026-06-01–2026-11-17 完成 212 条提交评分，模型 逻辑回归 · L2，耗时 100.3 秒；PR #11559（base `26fd9fd43a0c8690341a4254abcd60649c27e9c2`，head `5c562185887a256efa17f21ad03e2c3e56ce1406`）提交 1/2 条、行级排序 19 行、覆盖 2 个文件；预测评估：测试 98 / 正例 14；阈值 0.5，精确率 0.3333，召回率 0.9286，F1 0.4906。
- **Java**：分支分析 2025-01-01–2026-10-31 完成 1795 条提交评分，模型 逻辑回归 · L2，耗时 185.5 秒；PR #1941（base `30975d5750c33b38b6bf19d7c2d129360416fff5`，head `5a62fc10a7409856c6ce2bb88063015b1d1115a1`）提交 1/2 条、行级排序 6 行、覆盖 1 个文件；预测评估：测试 435 / 正例 17；阈值 0.5，精确率 —，召回率 0.0000，F1 —。

## 失败与限制

- Python：测试正例 15，低于冻结门槛 20；结果标为探索性
- Python：仓库内时间切分，不能声明未见仓库泛化
- Python：JITLine 对过滤后的 852 条记录重新切分，测试 131 条，与其他方法的 265 条测试记录重合 94 条。PR 提交分 0.3333，17/42 行、3/5 个文件有评分。跳过 2 个测试文件。
- Python：文本旁车 1829 条，其中 195 条截断
- JavaScript：测试正例 14，低于冻结门槛 20；结果标为探索性
- JavaScript：仓库内时间切分，不能声明未见仓库泛化
- JavaScript：Axios 修复前的 2022 年起窗口构建成功，但有界文本缺失。修复后重建超过 600 秒，最终使用 2024 年起窗口。验证集 97 条，低于概率校准所需的 100 条。
- JavaScript：分支分析用 2024 起与 2026 起窗口均在 600 秒 SYNC_TIMEOUT；最终以 2026-06-01 起窗口完成
- JavaScript：JITLine 对过滤后的 336 条记录重新切分，测试 51 条，与其他方法的 98 条测试记录重合 45 条。PR 提交 4f6a0cb6 得分 0.7033，19/31 行、2/6 个文件有评分。文档提交和测试文件未评分，提交覆盖不完整。
- JavaScript：文本旁车 775 条，其中 251 条截断
- Java：测试正例 17，低于冻结门槛 20；结果标为探索性
- Java：仓库内时间切分，不能声明未见仓库泛化
- Java：JITLine 对过滤后的 1848 条记录重新切分，测试 278 条，与其他方法的 435 条测试记录重合 260 条。PR 提交 5a62fc10 得分 0.1833，6/7 行、1/2 个文件有评分。测试提交未评分，提交覆盖不完整。
- Java：文本旁车 3473 条，其中 447 条截断
- 端到端验证不产生新的可选模型，也不改变默认模型或用户模型选择。
- 三个仓库都是仓库内时间切分；指标不能当作跨项目泛化。
- 仓库构建在隔离进程中使用关键词兜底 SZZ，未查询 issue 元数据；正例率受采集降级影响。
- 行级排序是研究排序，不是缺陷概率；未覆盖文件不表示为低风险。
- `apache/commons-lang#1941` 当前是 draft 状态的开放 PR；记录的是该固定快照，不代表已合并。
- 文本旁车修复前，首个文件的 80 行片段超过 8KB 会清空整个提交的 diff，导致 CodeBERT 语义方法对整个数据版本不可用；本次修复后重建 axios 与 commons-lang 数据版本，五个方法均可运行。详细回归见 `backend/tests/test_collect.py`。

## 复跑

隔离根由数据准备任务和本次验收共同组成，脚本不写入仓库；复跑时使用环境变量：

```powershell
# 1. 启动隔离服务（工作树 backend，独立数据库/数据/产物/端口）
$env:JIT_CATALOG_DATABASE='<临时根>/catalog.sqlite3'
$env:JIT_DATASET_ROOT='<临时根>/datasets'
$env:JIT_ARTIFACT_ROOT='<临时根>/artifacts'
$env:JIT_REPO_CACHE_DIR='<临时根>/git-cache'
$env:JIT_AUTHOR_MATERIAL_ROOT='<已校验的 backend 材料根>'
$env:PYTHONPATH=(Get-Location).Path
& '<已安装项目依赖的虚拟环境>/Scripts/python.exe' -m jit_baseline.cli serve --port 18874

# 2. 普通用户登录后通过 /api/v1/user/dataset-builds 构建数据；
#    通过 /api/v1/user/training-experiments 训练；通过 .../register 显式登记；
#    通过 /api/v1/repository-syncs、/api/v1/repositories/{id}/pull-requests/{n}/analyze、
#    /api/v1/user/prediction-batches 与 /evaluation 完成其余流程。
```

复验时从候选版本的 backend 目录启动。Flask 文本旁车沿用首轮数据准备目录，需同时保留该目录和本轮训练目录。截图中的分支与 PR 以 Flask 为例，其余仓库见机器可读汇总。

本目录不保存数据库、模型权重、原始候选、账户口令或本机绝对路径。

## 验证结果

- `pytest backend/tests/test_collect.py backend/tests/test_multilanguage_api.py -q`：40 passed（fb8966e9）。
- 补齐证据契约校验后，`pytest tests/test_multilanguage_api.py tests/test_multilanguage.py -q` 在 backend 目录运行，12 项通过。
- `ruff check`（改动的后端文件）：All checks passed。
- 前端 `tsc -b`、`oxlint`（0 error）、`check-styles.mjs`、`check-module-boundaries.mjs`：通过。
- `vitest algorithmLibraryPage.test.tsx`：5 passed；`vitest src/features/docs src/components/shared/Markdown.test.tsx`：16 passed。
- `GET /api/v1/capabilities/multilanguage`：`selectableModels=[]`，`endToEndEvidence.repositories` 为 3，首个方法 AP 0.2749。
- 五个方法 × 三个仓库均训练成功并显式登记；证据 JSON 中无本机绝对路径、密钥、数据库行或模型权重。

## 模型身份与测试成员复验

[身份清单](identities.json) 记录三仓库的分支、revision、数据清单和文本旁车哈希、15 个模型的登记标识、运行标识及模型文件哈希。预测批次的 `predictionMemberSha256` 取自批次报告，训练分区的 `memberSha256` 按分区内提交顺序计算。两者分别核对。

从仓库根目录使用已安装后端依赖的 Python 环境运行[复验脚本](verify_identities.py)。完整复验需要原验收目录中的 datasets、artifacts、results（含 pr-meta.json 与三份 predict-*.json）及隔离登记库副本。公开清单只提供身份和摘要，未附原始模型与数据库。省略登记库或缺少可选结果文件时，相应核对项会跳过。

```powershell
$root = '<隔离验收目录>'
python -B -X utf8 docs/evidence/add-multilanguage-end-to-end-evidence/verify_identities.py --root $root --catalog "$root/catalog.sqlite3"
```

实测共 564 项通过。下列每组数字依次为测试记录数与正例数。

```text
python-flask: 全量测试 265/15，JITLine 测试 131/15，交集 94/11
js-axios: 全量测试 98/14，JITLine 测试 51/14，交集 45/12
java-commons-lang: 全量测试 435/17，JITLine 测试 278/13，交集 260/13
```

## 截图

两张算法库截图来自提交 `c5ed104d` 的生产构建。在 frontend 目录运行 `npm run build` 和 `npm run preview -- --port 4178` 后，用 Playwright 打开 `/#/algorithms`，分别切换浅色和深色主题。视口为 1440 × 2400，截图区域为 1106 × 1288。

两种主题下，三张仓库卡片均展示六项统计。JITLine 测试集与其他方法重合的 94、45、260 条记录及 PR 覆盖说明均完整可见。点击「查看证据」后，页面跳转至公开文章，焦点落在 `end-to-end-validation` 标题。

- `screenshots/algorithms-end-to-end-concrete.png`：浅色算法库端到端证据分区。
- `screenshots/algorithms-end-to-end-charcoal.png`：深色算法库端到端证据分区。
- `screenshots/my-training-*.png`、`screenshots/my-models-*.png`：训练与登记入口。
- `screenshots/branch-analysis-*.png`：分支分析结果。
- `screenshots/pr-line-ranking-*.png`：开放 PR 的行级排序。
- `screenshots/prediction-evaluation-*.png`：缺陷预测评估。

机器可读汇总见 `end-to-end-evidence.json`。
