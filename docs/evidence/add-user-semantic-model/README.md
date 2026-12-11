# CodeBERT 语义 + 专家特征：训练、登记与 PR 评分证据

本目录记录 `add-user-semantic-model` 的真实运行。数据来自本机已准备的公开仓库验收副本 `apache/commons-cli`，固定 revision `620582c3e8a5d8545651f283cdbde49bd75176d8`，样本窗 `2010-01-01` 至 `2024-12-31`，标签规则 `szz-full-v1`，成熟期 90 天。训练、登记与 PR 分析均使用一次性目录库、临时产物根和隔离端口，不读写正式目录库。

## 数据准入

| 项 | 值 |
| --- | --- |
| 数据版本 | `kamei14-git-v2-commons-cli-2010-03-08_2024-12-27` |
| 纳入记录 | 1,141 |
| 成熟可训练 | 1,037（正例 59，未成熟 104） |
| 时间切分 | `temporal-70-15-15`：训练 725 / 验证 156 / 测试 156 |
| 文本旁车 | `diff-bound-v1`，1,201 条，截断 110、跳过文件 587 |
| 语言 | Java |

## 编码器身份

| 项 | 值 |
| --- | --- |
| 模型 | `microsoft/codebert-base` |
| revision | `3b0952feddeffad0063f274080e3c23d75e7eb39` |
| 权重 SHA-256 | `28b61fd8fa069f6bc966f4cb9572a4026ab2a784fca8fb224020d91b744e32d6` |
| 池化 / 维度 / 最大长度 | mean / 768 / 256 |
| 材料根 | 只读指向本机已校验材料（`JIT_AUTHOR_MATERIAL_ROOT`），不下载、不替换 |

## 三方案并列结果

训练方法：`codebert-semantic-lr-user-train-v1`。三方案使用同一时间切分与同一测试成员（156 条，3 个正例）。

| 方案 | AP | ROC-AUC | Popt | Recall@20%LOC | 训练耗时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 仅专家 | 0.2156 | 0.8562 | 0.6095 | 0.0000 | 0.099 秒 |
| 仅语义 | 0.0653 | 0.7865 | 0.6834 | 0.3333 | 0.095 秒 |
| 语义 + 专家 | 0.4068 | 0.8845 | 0.7646 | 0.3333 | 0.181 秒 |

冷启动编码 1,037 条耗时 344.852 秒（4 线程、按长度分批），三方案训练 0.375 秒，总耗时 366.096 秒。同一数据再次训练命中嵌入缓存，编码与训练共 17.1 秒。结果并列，不自动择优；融合方案在本次测试集上的 AP 高于另两方案，但测试正例仅 3 条，不能据此声明总体优越性。

![编码进度与预计剩余时间](encoding-progress.png)

![三方案并列结果与编码器](three-schemes.png)

## 登记与模型卡

训练完成后在「我的训练」显式登记，模型归当前账户私有。模型卡显示编码器、权重哈希、截断规则与三方案指标；单条数值预测入口不提供该模型。

![模型卡中的编码器与三方案](model-card.png)

## 公开 PR 评分

固定 PR：`apache/commons-cli#462`（head `2bbacd6b0c4ce9defc776b75514912453f798269`，base `620582c3e8a5d8545651f283cdbde49bd75176d8`）。分析使用上述语义模型，从固定 patch 按 `diff-bound-v1` 取文本编码，专家特征固定为 `kamei14-git-v2`（不使用 PR 试用默认的 v3）。

| 项 | 值 |
| --- | --- |
| 提交 | 1 |
| 已评分 / 未评分 | 1 / 0 |
| 提交分 | 0.0460 |
| 文件 | 2（`Options.java`、`OptionsTest.java`） |
| 特征 schema | `codebert-semantic-pr-v1` |

![PR 只读详情中的语义模型分数](pr-semantic-score.png)

本次固定 PR 的提交有可用文本，因此没有出现未评分提交。缺少文本时的「未评分：缺少代码文本」、不写零分、不回退纯专家分由 `tests/test_semantic_serving.py` 的存储与接口测试覆盖；真实数据中没有构造缺文本提交。

## 分支分析评分

同一语义模型对 `apache/commons-cli` 的 `master` 分支在 `2024-01-01` 至 `2024-03-01` 窗口执行分支分析，采集带文本旁车并逐提交编码：

| 项 | 值 |
| --- | --- |
| 提交 | 65 |
| 已评分 / 未评分 | 65 / 0 |
| 高分（≥0.25） | 5 |
| 中档（0.10–0.25） | 11 |
| 低档（<0.10） | 49 |

![分支分析中的语义模型结果](branch-semantic-analysis.png)

## 算法库

语义融合方法在算法库显示文本截断、CodeBERT 编码、专家字段变换、拼接与分类器结构；未选择数据版本时显示具体准入原因。

![算法库中的语义融合结构](algorithm-library.png)

## 复现命令

在隔离目录运行，避免触碰正式目录库：

```powershell
$env:JIT_CATALOG_DATABASE = "<temp>/catalog.sqlite3"
$env:JIT_ARTIFACT_ROOT = "<temp>/artifacts"
$env:JIT_DATASET_ROOT = "<temp>/datasets"
$env:JIT_AUTHOR_MATERIAL_ROOT = "<只读 CodeBERT 材料根>"
.venv\Scripts\python.exe -X utf8 -m uvicorn jit_baseline.api.app:app --host 127.0.0.1 --port 8011
```

训练：在「我的训练」选择上述数据版本与「CodeBERT 语义 + 专家特征（逻辑回归）」，预设 70/15/15。登记：训练完成后点「登记到模型库」。PR 评分：打开固定 PR，在「选模型」中选择本人语义模型。

## 验证

- `tests/test_semantic_user_training.py`、`tests/test_semantic_serving.py`：准入原因、三方案同成员、缓存命中/重建、编码器身份、登记幂等、单条预测拒绝、未评分存储、迁移保留旧分数与解释。
- 相关后端测试：185 passed、1 skipped（`pytest tests/test_semantic.py tests/test_semantic_user_training.py tests/test_semantic_serving.py tests/test_model_catalog.py tests/test_model_usage.py tests/test_training_tasks.py tests/test_repository_sync.py tests/test_openapi.py tests/test_catalog_api.py tests/test_repository_workspace.py tests/test_pr_review.py`）。
- 全量后端：1,362 passed、2 skipped、2 failed；两项失败均为工作树缺少被忽略的本机材料：`test_frozen_legacy_baseline_artifacts_still_load_and_reproduce`（补入冻结产物后单测通过）与 `test_author_cli_catalog_and_prepare_are_wired`（缺少 `.cache/author-repos` 作者材料）。
- 前端：`npm run typecheck` 通过；`npx vitest run --reporter=default` 为 99 个文件、769 个测试全部通过；`npm run lint` 通过（仅既有 warning）；`npm run check:styles` 与 `npm run check:api-types` 通过。
- 证据不含凭证、私有数据、数据库行、模型权重或本机绝对路径。
