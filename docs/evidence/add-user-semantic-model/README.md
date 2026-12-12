# CodeBERT 语义 + 专家特征：P3 端到端复验

本目录记录两轮隔离验收：训练、三方案指标、固定 PR 评分与分支评分的实测来自候选 `d18323735f32b3149eafc72a2de3e14334751473`；UI 修复与分支文本旁车的复验在候选 `63f08d3d8a5b931df5093d738f1104353fdcb942` 上重新执行，只读复用同一隔离数据根，不重新训练。数据来自公开仓库验收副本 `apache/commons-cli`，固定 revision `620582c3e8a5d8545651f283cdbde49bd75176d8`，样本窗 `2010-01-01` 至 `2024-12-31`，标签规则 `szz-full-v1`，成熟期 90 天。训练、登记、PR 与分支分析均使用一次性目录库、临时产物根、独立端口与临时账户。

## 候选与运行环境

| 项 | 值 |
| --- | --- |
| 候选提交（本轮复验） | `63f08d3d8a5b931df5093d738f1104353fdcb942` |
| 实测证据来源 | `d18323735f32b3149eafc72a2de3e14334751473`（训练、三方案、固定 PR 与分支评分） |
| 复验日期 | 2026-12-12 |
| Python | 3.14.2 |
| CPU | 13th Gen Intel Core i5-13500H（16 线程；编码 4 线程） |
| 编码批大小 | 16 |
| 前端 | 候选工作树源码，Vite 开发服务，独立端口 |
| 后端 | 候选工作树源码，隔离 FastAPI，独立端口 |
| 目录库 / 产物 / 仓库缓存 | 一次性临时根，不读写正式库、正式产物或正式缓存 |

三方案与耗时来自 `d183237` 的实测，UI 修复与旁车在 `63f08d3` 上复验。机器可读汇总见 `verification.json`。

## 数据与切分

清单、CSV、文本旁车和标签状态均按固定 SHA-256 校验后使用：

| 文件 | SHA-256 |
| --- | --- |
| 清单 | `3a464d09d706528b81ad33bca6b39f876816bb329f8802a2baf98819935c1702` |
| CSV | `cfe9639ce88756b3692aed958bfe458f602eda69ed72dfa1beedc57f02a98d22` |
| 文本旁车 | `54a2d9091eb744475cbba459fdd03887cae4ca5474f9001c41d44acaa545c257` |
| 标签状态 | `6062c7099820c0f3edbfaeb7a7e98e6af5af063985f64ec04f2e490df2dde46c` |

| 项 | 值 |
| --- | --- |
| 数据版本 | `kamei14-git-v2-commons-cli-2010-03-08_2024-12-27` |
| 登记记录 | 1,141 |
| 成熟可训练 | 1,037（正例 59，未成熟 104） |
| 时间切分 | `temporal-70-15-15`（UTC）：训练 725 / 验证 156 / 测试 156 |
| 测试正例 | 3 |
| 测试成员哈希 | `4b833a57db864d2df5e1fa860feac5405f06269190f2204ed9ea2ffbadee097a` |
| 语言 | Java |
| 文本旁车 | 1,201 条，`diff-bound-v1`，截断 110、跳过文件 587 |

三方案使用同一时间切分与同一测试成员；本轮三个方案的 `testMemberSha256` 完全一致。

## 编码器与嵌入缓存

| 项 | 值 |
| --- | --- |
| 模型 | `microsoft/codebert-base` |
| revision | `3b0952feddeffad0063f274080e3c23d75e7eb39` |
| 权重 SHA-256 | `28b61fd8fa069f6bc966f4cb9572a4026ab2a784fca8fb224020d91b744e32d6` |
| 池化 / 维度 / 最大长度 | mean / 768 / 256 |
| 材料根 | 只读复用已校验的本机材料，不下载、不替换 |
| 嵌入 cacheKey | `009bf4f2b57ea4ccdade62fabf25bbab9ae65fff22c9faf76a930eed4a263d8f` |
| embeddings SHA-256 | `fd59e09b1a25c142d52f71e1989ab10e867eb5ec90b078778ccd8c09ce8dd9ee` |

冷编码 1,037 条耗时 **154.031 秒**。同一数据第二次训练直接命中缓存，编码耗时 **1.064 秒**，缓存状态为 `hit`，嵌入表成员数与可训练提交一致。

## 逻辑回归三方案（实际结果）

训练方法：`codebert-semantic-lr-user-train-v1`。冷编码 154.031 秒，训练与评估总计 **180.497 秒**。

| 方案 | AP | ROC-AUC | Popt | Recall@20%LOC | 训练耗时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 仅专家 | 0.2156 | 0.8562 | 0.6095 | 0.0000 | 0.048 秒 |
| 仅语义 | 0.0653 | 0.7865 | 0.6834 | 0.3333 | 0.070 秒 |
| 语义 + 专家 | 0.4068 | 0.8845 | 0.7646 | 0.3333 | 0.094 秒 |

冷编码阶段界面实际显示 `912 / 1037`、已用 2 分钟、预计剩余 `21.3` 秒（见 `encoding-progress.png`）。三方案并列展示，不自动择优（见 `three-schemes.png`）。

## MLP 三方案（缓存命中）

同一数据、同一时间切分与同一测试成员，训练方法 `codebert-semantic-mlp-user-train-v1`。嵌入缓存命中，编码 1.064 秒，训练与评估总计 **12.779 秒**，缓存状态为 `hit`。

| 方案 | AP | ROC-AUC | Popt | Recall@20%LOC | 训练耗时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 仅专家 | 0.1125 | 0.7386 | 0.5879 | 0.0000 | 0.363 秒 |
| 仅语义 | 0.0937 | 0.8388 | 0.7192 | 0.0000 | 1.403 秒 |
| 语义 + 专家 | 0.4405 | 0.9020 | 0.8506 | 0.3333 | 1.360 秒 |

MLP 只作为对照训练并保留产物，未登记；LR 按本轮要求显式登记。

## 登记与模型卡

LR 训练完成后通过「登记到模型库」对应的登记接口显式登记，模型归属临时账户：

| 项 | 值 |
| --- | --- |
| 模型 ID | `e66a85cc-15d3-5f2d-ba44-677762653f36` |
| 运行 ID | `f0c5a899-b2d5-536f-ba89-6f688bf2d28e` |
| 包格式 | `codebert-semantic-user-v1` |
| 服务输入 schema | `codebert-semantic-pr-v1` |
| 模型包 SHA-256 | `ba6c588c47941f3cfee1192da5c6a3defa427133431b8f77b37552e53c68b3cc` |
| 权重文件 SHA-256 | `999eede20eec7caa2f29e3927970381f8895e21eefa9a4c59c33d74c57e23590` |

模型卡在两个入口读取同一身份与同一三方案指标：

1. 「我的模型」→「查看完整详情」（`model-card.png`）。
2. 项目 →「分支分析」→「分析分支提交」→「查看模型详情」（`model-card-second-place.png`）。

两处均显示编码器、权重哈希、截断规则、编码耗时、三方案指标与「分支分析 / PR 审查」两个使用位置。单条数值预测入口未提供该语义模型。

## 固定 PR 评分（实际结果）

固定 PR：`apache/commons-cli#462`，head `2bbacd6b0c4ce9defc776b75514912453f798269`，base `620582c3e8a5d8545651f283cdbde49bd75176d8`。分析与评分使用上述已登记 LR 模型；专家特征固定为 `kamei14-git-v2`。

| 项 | 值 |
| --- | --- |
| 提交 | 1 |
| 已评分 / 未评分 | 1 / 0 |
| 提交分 | 0.04022928511566748 |
| 文件 | 2（`Options.java`、`OptionsTest.java`） |
| 特征 schema | `codebert-semantic-pr-v1` |

只读详情显示 `1/1 有分数 · 最高 0.040` 与模型名称（见 `pr-semantic-score.png`）。

代码语义解释经 API 生成并回读成功：`semantic-block-v1`、单位为分数变化、基线为训练分区均值，当前分 `0.040229`、基线 `0.123967`、当前分数相对基线的差 `-0.083738`，其中「代码语义（768 维整体）」贡献 `-0.033841`，共 15 项。生成响应与回读响应逐字段一致。

**历史阻塞（`d183237` 修前行为，已在 `63f08d3` 修复并复验）：** 修前在 `#/projects/<repositoryId>/analyses/<prSyncId>/commits/<headSha>` 的「提交详情 → 模型解释」中，界面显示「模型解释的来源不一致」（`pr-explanation-ui-error.png`），未展示已保存解释。原因是 PR 固定分析没有分支训练数据集，仓库详情返回的 `datasetVersion` 为 `null`，页面以空字符串兜底后与解释响应中的 `null` 不一致。固定 PR 只读预览中，`hasModelEvidence=true` 的语义分析也没有显示「查看模型解释」按钮。`63f08d3` 分别修正了上下文透传与按钮条件，本轮两处均通过：

1. **固定 PR 只读预览**（`#/projects/<repositoryId>/prs/apache/commons-cli/462?mode=preview`）：选中提交 `2bbacd6b0c4ce9defc776b75514912453f798269` 后出现「查看模型解释」，弹窗显示已保存的「代码语义（768 维整体）」`-0.034`、共 15 项。[只读预览截图](pr-explanation-preview.png)
2. **固定分析提交详情**（`viewSyncId=d8f5e43d-299e-46d8-94ea-8fd10da61da7`，`datasetVersion` 为 `null`）：提交详情直接读到同一解释，刷新后经 GET 再次回读成功，未出现来源不一致。[提交详情](pr-commit-explanation.png) · [刷新回读](pr-commit-explanation-readback.png)

两处解释 API 身份与 UI 一致：`repositoryId=382b2733-…`、`viewSyncId=d8f5e43d-…`、`commitId=2bbacd6b…`、`modelId=e66a85cc-…`、`runId=f0c5a899-…`、`datasetVersion=null`；方法 `semantic-block-v1`，单位分数变化，基线 `training-partition-mean`，当前分 `0.040229`、基线 `0.123967`、当前分数相对基线的差 `-0.083738`，其中「代码语义（768 维整体）」`-0.033841`，共 15 项。本轮为回读（GET 200），生成与回读逐字段一致见 `d183237` 轮记录。

## 分支分析评分（实际结果）

同一 LR 模型对 `apache/commons-cli` 的 `master` 分支执行 `2024-01-01` 至 `2024-03-01` 窗口分析，采集带文本旁车并逐提交编码：

| 项 | 值 |
| --- | --- |
| 提交 | 65 |
| 已评分 / 未评分 | 65 / 0 |
| 高分（≥0.25） | 5 |
| 中档（0.10–0.25） | 10 |
| 低档（<0.10） | 50 |
| 最低 / 最高分 | 0.0020 / 0.5751 |

分支解释在 UI 中生成并回读成功（`branch-semantic-analysis.png`）：最高分提交 `6a647049ba6d66fa2547001ebb5e43d8aed60bfa`，当前分 `0.575149`、基线 `0.123967`、当前分数相对基线的差 `0.451182`，其中「代码语义（768 维整体）」贡献 `0.143326`，共 15 项。关闭详情后重新打开，解释直接回读，未再次出现「生成模型解释」按钮。

该轮分支分档为 5/10/50；旧证据中的 5/11/49 不作为复验结果。

### 同一分支窗口先普通分析再语义分析（`63f08d3` 复验）

复用同一隔离数据根，新建窗口 `2024-03-02` 至 `2024-05-01`（实际采集提交日 `2024-03-03`–`2024-04-26`，共 132 个提交）。先用内置 `current-v2` 包导入一次性库并开放的逻辑回归模型做普通分析，再用已登记语义模型分析同一窗口：

| 项 | 普通分析 | 语义分析 |
| --- | --- | --- |
| 同步 ID | `4475f22d-6003-4de8-8ebb-3746d1076a68` | `8791c742-0775-4679-9a03-f8945c8f9176` |
| 模型 | 逻辑回归 · kamei14-git-v2（`cbc89403-…`） | CodeBERT 语义 + 专家（`e66a85cc-…`） |
| 数据集版本 | `kamei14-git-v2-commons-cli-2024-03-03_2024-04-26` | `kamei14-git-v2-commons-cli-2024-03-03_2024-04-26-7209120f` |
| 文本旁车 | 无 | 132 条，SHA-256 `3e704635…`，规则 `diff-bound-v1` |
| 特征 schema | `kamei14-git-v2` | `codebert-semantic-pr-v1` |

两个版本的 CSV 内容相同（SHA-256 `ab98e39d…`），语义版本因文本旁车单独命名，普通版本保持原样；语义同步的 `datasetVersion` 指向文本版本。既有 `2024-01-06_2024-03-01` 版本与数据集全部文件哈希在本次运行前后一致。语义分析 132 个提交全部评分，最高分提交 `95023db723f000cecd22ccee2809c2fe843ab1d6`（`0.795333`）的解释生成并回读成功（`branch-sidecar-explanation.png`）：方法 `semantic-block-v1`，当前分 `0.795333`、基线 `0.123967`、当前分数相对基线的差 `+0.671366`，其中「代码语义（768 维整体）」`+0.498130`，共 15 项；生成与回读响应逐字段一致。

## 算法库

「算法库」显示语义融合方法的结构：文本截断 → CodeBERT 编码（768 维 mean-pooling）→ 专家字段变换（14 项 Git v2）→ 逻辑回归 → 三方案评价，并显示依赖、预处理、解释口径与冻结声明；未选择数据版本时显示具体准入原因（见 `algorithm-library.png`）。

## 复现命令

以下命令在一次性目录中运行，不触碰正式目录库、正式产物或已启动服务：

```powershell
$env:JIT_CATALOG_DATABASE = "<temp>/db/catalog.sqlite3"
$env:JIT_ARTIFACT_ROOT = "<temp>/artifacts"
$env:JIT_DATASET_ROOT = "<temp>/datasets"
$env:JIT_AUTHOR_MATERIAL_ROOT = "<只读 CodeBERT 材料根>"
$env:JIT_REPO_CACHE_DIR = "<temp>/repo-cache"
& "<backend>/.venv/Scripts/python.exe" -X utf8 -m uvicorn jit_baseline.api.app:app `
  --host 127.0.0.1 --port <backend-port>
```

首次启动前先初始化一次性目录库：

```powershell
& "<backend>/.venv/Scripts/python.exe" -X utf8 -c `
  "from jit_baseline.storage.catalog_storage import CatalogStorage; CatalogStorage('<temp>/db/catalog.sqlite3').initialize()"
```

前端：

```powershell
$env:JIT_FRONTEND_PORT = "<frontend-port>"
$env:JIT_API_PROXY_TARGET = "http://127.0.0.1:<backend-port>"
npm run dev
```

本轮使用的主要产品接口：

- `PUT /api/admin/datasets/<version>/sharing`：导入并共享固定数据版本。
- `POST /api/v1/user/training-experiments`：创建 LR / MLP 训练实验。
- `POST /api/v1/user/training-experiments/<experimentId>/tasks/<taskId>/register`：显式登记 LR。
- `POST /api/v1/review-sources`：读取固定 PR 快照。
- `POST /api/v1/pr-snapshots/<snapshotId>/analyses`：用已登记模型分析固定 PR。
- `POST /api/v1/repository-syncs`：用同一模型分析 `master` 窗口。
- `POST/GET /api/v1/repositories/<repositoryId>/commits/<commitId>/explanation`：生成与回读解释。

## 验证

- 主控在 `63f08d3` 上运行（本任务未重复执行）：涵盖本流程的 62 项后端回归通过、29 项前端回归通过、类型检查通过。
- `d183237` 轮直接验证：数据与编码器哈希、冷/热编码、三方案同成员、LR 登记、模型卡两处、固定 PR 评分、分支评分、分支解释 UI 生成与回读。
- `63f08d3` 轮直接验证：固定 PR 只读预览的解释入口与已保存解释展示；固定分析提交详情的解释读取与刷新回读；同一分支窗口先普通分析再语义分析的两个数据集版本、文本旁车与提交解释生成/回读；既有数据集文件哈希不变。
- `d183237` 修前未通过的两处 UI 阻塞（来源不一致、解释入口缺失）在 `63f08d3` 上均通过；`pr-explanation-ui-error.png` 保留为修前行为记录。

## 样本与结论限制

- 数据只来自单个公开仓库 `apache/commons-cli`，语言仅 Java；测试分区只有 156 条、3 个正例，不能据此声明总体优越性或跨仓库泛化。
- 分支窗口 65 个提交中大量提交仍处于「观察期未满」；分支分数用于审查排序，不是已验证的缺陷概率。
- 固定 PR 只有 1 个提交、2 个文件；本次真实样本没有出现未评分提交，PR 未评分路径不在本轮真实数据覆盖范围内。
- 模型分数未经概率校准；语义解释是 768 维整体块敏感度，不是词元级归因、因果结论或代码定位。
- 本目录不包含凭证、私有仓库数据、真实账号、数据库行、模型权重或本机绝对路径。
