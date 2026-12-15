# 多语言证据加强：统一测试成员、bootstrap 区间与配对基线

本目录对应 OpenSpec 变更 `improve-multilanguage-rigor`。2026-12-14 在隔离目录库、一次性普通账户、独立端口 18893 和公开 Git 缓存副本中，重新构建 Python `pallets/flask`、JavaScript `axios/axios` 和 Java `apache/commons-lang` 的更长窗口数据，训练并显式登记五种方法，在五种方法共同可评分的测试交集上重新报告指标，并给出固定种子 1000 次 bootstrap 的 95% 区间和相对时间顺序、随机顺序基线的配对比较。

原 2026-12-13 报告保留在 `docs/evidence/add-multilanguage-end-to-end-evidence/`，本目录不删除、不改写该报告。本轮只进入只读能力摘要和公开文档，不新增可选模型、不改变默认模型，也不写入正式库或正式服务。

## 数据与样本

| 语言 | 仓库 | revision | 数据窗口 | 全部记录 / 正例 | 成熟记录 / 正例 | 全量测试 / 正例 | JITLine 测试 | 统一交集 / 正例 | 文本 / 截断 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Python | `pallets/flask` | `49943b5a94413a530761350f04e896f76e8d620e` | 2010-04-06–2026-10-30 | 3708 / 418 | 3694 / 418 | 560 / 36 | 288 | 254 / 30 | 3831 / 401 |
| JavaScript | `axios/axios` | `9f0f4ddfe72b4c06afafe1a658e6ee53d35b5760` | 2019-02-04–2026-11-16 | 1381 / 433 | 1276 / 427 | 192 / 39 | 108 | 95 / 37 | 1424 / 367 |
| Java | `apache/commons-lang` | `4ff050ac782cdb3e6280164f6d4667412f95f5ce` | 2012-01-23–2026-10-30 | 6332 / 585 | 5901 / 573 | 884 / 46 | 582 | 550 / 37 | 6617 / 974 |

三个仓库的测试正例都达到冻结门槛 20；统一交集正例仍达到 30 或以上。它们仍是单仓库仓库内时间切分，不能声明未见仓库泛化。SZZ 未配置 GitHub token，修复识别使用关键词兜底。

## 统一交集结果

`temporal-70-15-15` 全量测试与 JITLine 文本过滤后重新切分的测试取交集；所有方法在该交集上重算。方括号内为固定种子 2026、1000 次提交级有放回 bootstrap 的 95% 区间。配对结论使用同一次重采样的差值区间；模型与基线区间重叠时只写“无显著差异”。

| 方法 | AP [95% CI] | ROC-AUC [95% CI] | Recall@20% [95% CI] | Popt [95% CI] | 相对时间顺序 | 相对随机顺序 |
| --- | --- | --- | --- | --- | --- | --- |
| 逻辑回归 · L2 | 0.2885 [0.1759, 0.4656] | 0.7561 [0.6621, 0.8404] | 0.0000 [0.0000, 0.2222] | 0.8568 [0.7417, 0.9190] | ROC-AUC 更好、Popt 更好 | ROC-AUC 更好 |
| 随机森林 | 0.3020 [0.1890, 0.4912] | 0.7736 [0.6867, 0.8579] | 0.2667 [0.0385, 0.5185] | 0.8560 [0.7453, 0.9208] | AP 更好、ROC-AUC 更好、Popt 更好 | AP 更好、ROC-AUC 更好 |
| 多层感知机 | 0.3380 [0.1981, 0.5201] | 0.7494 [0.6432, 0.8382] | 0.2333 [0.1111, 0.4231] | 0.8550 [0.7351, 0.9174] | AP 更好、ROC-AUC 更好、Popt 更好 | AP 更好、ROC-AUC 更好 |
| JITLine | 0.2950 [0.1824, 0.4755] | 0.7562 [0.6741, 0.8398] | 0.0333 [0.0000, 0.3043] | 0.8580 [0.7489, 0.9194] | ROC-AUC 更好、Popt 更好 | AP 更好、ROC-AUC 更好 |
| CodeBERT 语义 + 专家 · 逻辑回归 | 0.2661 [0.1571, 0.4326] | 0.7365 [0.6485, 0.8171] | 0.0000 [0.0000, 0.2143] | 0.8464 [0.7272, 0.9127] | ROC-AUC 更好、Popt 更好 | ROC-AUC 更好 |

Flask 基线：时间顺序 AP 0.1260、ROC-AUC 0.5326、Recall@20% 0.1000、Popt 0.4274；随机顺序 AP 0.1162、ROC-AUC 0.4722、Recall@20% 0.3333、Popt 0.6413。

| 方法 | AP [95% CI] | ROC-AUC [95% CI] | Recall@20% [95% CI] | Popt [95% CI] | 相对时间顺序 | 相对随机顺序 |
| --- | --- | --- | --- | --- | --- | --- |
| 逻辑回归 · L2 | 0.4799 [0.3497, 0.6549] | 0.5969 [0.4843, 0.7047] | 0.0541 [0.0213, 0.2105] | 0.8497 [0.7481, 0.9123] | Popt 更好 | Recall@20% 更差 |
| 随机森林 | 0.4169 [0.3142, 0.5688] | 0.5545 [0.4377, 0.6639] | 0.2703 [0.0588, 0.5000] | 0.8509 [0.7499, 0.9135] | Popt 更好 | 四项均无显著差异 |
| 多层感知机 | 0.6161 [0.4719, 0.7531] | 0.6235 [0.5074, 0.7421] | 0.0270 [0.0227, 0.2778] | 0.8491 [0.7499, 0.9125] | AP 更好、ROC-AUC 更好、Popt 更好 | 四项均无显著差异 |
| JITLine | 0.4518 [0.3376, 0.6164] | 0.5916 [0.4791, 0.7008] | 0.2973 [0.1351, 0.4062] | 0.8522 [0.7503, 0.9154] | Popt 更好 | 四项均无显著差异 |
| CodeBERT 语义 + 专家 · 逻辑回归 | 0.6278 [0.4735, 0.7595] | 0.6822 [0.5650, 0.7850] | 0.1892 [0.0833, 0.4000] | 0.8642 [0.7706, 0.9217] | AP 更好、ROC-AUC 更好、Popt 更好 | Popt 更好 |

Axios 基线：时间顺序 AP 0.3368、ROC-AUC 0.3737、Recall@20% 0.0270、Popt 0.3214；随机顺序 AP 0.4912、ROC-AUC 0.5578、Recall@20% 0.3514、Popt 0.6540。

### Commons Lang

| 方法 | AP [95% CI] | ROC-AUC [95% CI] | Recall@20% [95% CI] | Popt [95% CI] | 相对时间顺序 | 相对随机顺序 |
| --- | --- | --- | --- | --- | --- | --- |
| 逻辑回归 · L2 | 0.1175 [0.0773, 0.1998] | 0.6740 [0.5872, 0.7579] | 0.0270 [0.0000, 0.1250] | 0.7862 [0.7033, 0.8587] | AP 更好、ROC-AUC 更好、Popt 更好 | Popt 更好 |
| 随机森林 | 0.1544 [0.0918, 0.2921] | 0.6580 [0.5671, 0.7431] | 0.2162 [0.0857, 0.3421] | 0.8034 [0.7167, 0.8717] | AP 更好、ROC-AUC 更好、Popt 更好 | Popt 更好 |
| 多层感知机 | 0.1304 [0.0794, 0.2483] | 0.6606 [0.5754, 0.7401] | 0.1351 [0.0294, 0.3250] | 0.7769 [0.6903, 0.8528] | AP 更好、ROC-AUC 更好、Popt 更好 | Popt 更好 |
| JITLine | 0.1665 [0.0906, 0.2792] | 0.6802 [0.5920, 0.7639] | 0.1892 [0.0811, 0.4118] | 0.8107 [0.7290, 0.8757] | AP 更好、ROC-AUC 更好、Popt 更好 | ROC-AUC 更好、Popt 更好 |
| CodeBERT 语义 + 专家 · 逻辑回归 | 0.1685 [0.1093, 0.2865] | 0.7506 [0.6767, 0.8205] | 0.0811 [0.0000, 0.2353] | 0.8190 [0.7428, 0.8836] | AP 更好、ROC-AUC 更好、Popt 更好 | ROC-AUC 更好、Popt 更好 |

Commons Lang 基线：时间顺序 AP 0.0514、ROC-AUC 0.3840、Recall@20% 0.1351、Popt 0.4674；随机顺序 AP 0.0798、ROC-AUC 0.4930、Recall@20% 0.1622、Popt 0.5253。

### 读法

- 区间重叠时只报告“无显著差异”；例如 Axios 的 AP 点估计高于时间基线，但区间重叠，因此不写成显著改善；逻辑回归的 Recall@20% 相对随机顺序区间不重叠且差值为负，如实写“更差”。
- Popt 的模型排序按风险/成本密度，基线按各自顺序；两者定义不同，报告不把 Popt 单独当作综合排名。
- 统一交集比全量测试小，不能与 2026-12-13 原表的 AP 逐项比较；原表保留在旧证据目录。

## 固定 PR 与产品流程

| 仓库 | PR | base | head | 提交评分 | 行级覆盖 |
| --- | --- | --- | --- | ---: | --- |
| Python | `pallets/flask#5660` | `6b054f8f3876ff4c31580b014d344c4cf491059d` | `028160e49f9d07f0244bcb149f74fd1946950941` | 1/1 | 133 行、2 个文件 |
| JavaScript | `axios/axios#11558` | `26fd9fd43a0c8690341a4254abcd60649c27e9c2` | `56b50ccb1d135d9fd4ac8197c5f85b0c34cb840a` | 1/1 | 4 行、1 个文件 |
| Java | `apache/commons-lang#1917` | `6586fbf3b469afe2092605cb154371dbf795b5e7` | `67caeabca6a4f5faef3e7ff905f52b2a39cc45c2` | 1/1 | 29 行、1 个文件 |

三个 PR 的每个提交都至少触及一个非文档、非测试代码文件，因此提交评分覆盖完整；文档和测试文件按规则不进入行级排序。

分支分析、缺陷预测与 PR 分析均使用隔离库中显式登记的模型：

- Python：分支 2024-01-01–2026-10-31 完成 208 条提交评分，44.3 秒；预测测试 560 / 正例 36，阈值 0.5 精确率 0.1875、召回率 0.1667、F1 0.1765；PR #5660 提交分 0.5467，行级 133 行。
- JavaScript：分支 2025-01-01–2026-11-17 完成 656 条提交评分，590.4 秒；预测测试 192 / 正例 39，精确率 0.3838、召回率 0.9744、F1 0.5507；PR #11558 提交分 0.7633，行级 4 行。
- Java：分支 2025-01-01–2026-10-31 完成 1795 条提交评分，292.3 秒；预测测试 884 / 正例 46，阈值 0.5 精确率 0.1429、召回率 0.0217、F1 0.0377；PR #1917 提交分 0.6367，行级 29 行。

## 长窗口构建时限

首轮 Commons Lang `2015-01-01–2026-10-30` 构建在 1013 秒完成，但 SZZ 在一个 2016 年的修复候选上触发“每文件区间数”上限，证据被截断，数据版本因此不能用于完整可信评价。定位到该修复候选 `ac1c3415` 在 `ArrayUtils.java` 上有 670 个区间，超过默认 500 的上限。

处理：2015 年起窗口用 `JIT_SZZ_MAX_RANGES_PER_FILE=2000`、`JIT_SZZ_MAX_LINES_PER_COMMIT=30000`、`JIT_SZZ_AUTO_MAX_SECONDS=7200` 重新构建。重建在 873 秒完成，生成 `kamei14-git-v2-commons-lang-2015-01-01_2026-10-30-c8a42cc8`，SZZ 覆盖完整、无截断，5111 条成熟记录、446 个成熟正例。

该 2015 年起窗口的统一交集只有 462 条、27 个正例，低于本任务预设的 30 个样本门槛。为满足样本量下限，把起点前移到 `2012-01-01` 并用 `JIT_SZZ_MAX_RANGES_PER_FILE=5000`、`JIT_SZZ_MAX_LINES_PER_COMMIT=50000`、`JIT_SZZ_AUTO_MAX_SECONDS=7200` 重新构建、重新训练全部方法；窗口在重跑前固定，未根据 AP、ROC-AUC 等指标调整。2012 年起构建在 852 秒完成，生成 `kamei14-git-v2-commons-lang-2012-01-23_2026-10-30`，SZZ 覆盖完整、无截断，5901 条成熟记录、573 个成熟正例，全量测试 884 / 正例 46。2015 窗口的结果保留在隔离根，不进入最终证据。Commons 语义方法首次训练在默认 1800 秒训练时限内编码到 4448/5901 时被停止；隔离服务以 `JIT_TRAINING_TIMEOUT=7200` 重跑，1828.5 秒完成训练；正式部署不设置该变量时默认仍为 1800 秒。首次截断、超时和失败记录保留，不删除、不改写。

## 失败与限制

- 三个仓库都是单仓库仓库内时间切分，不能声明未见仓库泛化。
- 无 GitHub token 时 SZZ 使用关键词兜底，修复确认率和正例率受采集降级影响；这是采集限制，不是方法失败。
- 统一交集剔除了仅全量测试或仅 JITLine 测试的提交；交集大小和成员哈希写入 `end-to-end-evidence.json`。
- 区间只描述固定测试分区的抽样波动，不是在线效果、因果结论或缺陷概率。
- 固定 PR 是当前开放快照，不代表已合并；行级排序是研究排序，不是缺陷概率。
- 正式库、正式服务、其他工作区和用户数据未写入；正式 client 已登记的模型保持不变。

## 复跑

完整重建隔离数据与训练五种方法时，可在隔离根启动服务和执行构建/训练流程：

```powershell
# 1. 隔离服务（工作树 backend，独立数据库/数据/产物/端口）
$env:JIT_CATALOG_DATABASE='<隔离根>/catalog.sqlite3'
$env:JIT_DATASET_ROOT='<隔离根>/datasets'
$env:JIT_ARTIFACT_ROOT='<隔离根>/artifacts'
$env:JIT_REPO_CACHE_DIR='<隔离根>/git-cache'
$env:JIT_AUTHOR_MATERIAL_ROOT='<已校验的公开材料根>'
$env:JIT_DATASET_BUILD_TIMEOUT='7200'
$env:JIT_SYNC_TIMEOUT='3600'
$env:JIT_TRAINING_TIMEOUT='7200'
$env:JIT_SZZ_MAX_RANGES_PER_FILE='5000'
$env:JIT_SZZ_MAX_LINES_PER_COMMIT='50000'
$env:JIT_SZZ_AUTO_MAX_SECONDS='7200'
$env:PYTHONPATH='<工作树>/backend'
& '<已安装依赖的虚拟环境>/Scripts/python.exe' -m jit_baseline.cli serve --port 18893
```

五种方法的统一交集评价已整理为仓内 CLI，不需要启动服务、账户或目录库，只读公开数据集 manifest 与已训练的可信本地产物：

```powershell
# 2. 五种方法的统一交集评价（仓库根目录；--output 必须是新的输出目录）
python backend/scripts/evaluate_rigor.py `
  --manifest <隔离根>/datasets/<数据集目录>/<版本>.json `
  --artifacts-root <隔离根>/artifacts `
  --identity docs/evidence/improve-multilanguage-rigor/identities.json `
  --repository python-flask `
  --output <新的输出目录> `
  --runs 1000 --seed 2026
# 同一命令分别以 --repository js-axios、--repository java-commons-lang 复算另外两个仓库

# 3. 校验证据结构与脱敏边界
python docs/evidence/improve-multilanguage-rigor/verify_evidence.py `
  --evidence docs/evidence/improve-multilanguage-rigor/end-to-end-evidence.json `
  --capabilities backend/jit_baseline/multilanguage_capabilities.json
```

`backend/scripts/evaluate_rigor.py` 从 `--identity` 指向的身份清单（schema `multilanguage-jit-q3-identities-v1`）读取仓库数据版本、manifest SHA-256、revision、仓库地址和每个方法的 `modelId`、`runId`、`artifactKey`、模型文件 SHA-256，并与 `--manifest` 的实际文件哈希、`--artifacts-root` 下的产物目录及嵌入缓存逐项核对。经典产物、JITLine 包和语义包都要核对数据版本、schema、切分成员哈希、来源声明与文件摘要，全部通过后才调用 `joblib.load`；缺失、哈希不匹配、切分有交集或不匹配、路径穿越或符号链接都会明确失败。CLI 写出 `rigor.json` 与 `verification.json`；输出目录非空时拒绝覆盖，已有实验保持不变。

验收脚本、原始数据、模型权重、账户口令和数据库行不进入 Git；本目录只保留脱敏证据、真实 CLI 输出与复跑命令。

## 仓内复算 CLI 与只读核对

- 2026-12-15 使用 `backend/scripts/evaluate_rigor.py` 对既有隔离产物只读复算三个仓库的 15 组方法（`--runs 1000 --seed 2026`），未写入隔离根、正式库或正式服务，也未覆盖任何既有实验。
- 逐项核对 `end-to-end-evidence.json` 中每个仓库的 5 个方法：60 个指标点估计、60 个 95% 区间（含 `validRuns`）、120 项配对比对（600 个比较字段）、`comparisonSummary`、时间/随机基线、交集成员哈希、模型身份与仓库元数据；除仅用于界面展示的 `labels` 映射外全部相等，差异数为 0。新 CLI 生成的 `rigor.json` 与隔离运行原始 rigor JSON 字节一致。
- 核对摘要保存在 [recomputation-check.json](recomputation-check.json)，三仓真实终端摘要保存在 [recomputation-cli-output.txt](recomputation-cli-output.txt)。
- 每个仓库的真实切分核对结果：训练/验证/测试两两无交集，统一交集与两类训练、验证分区均无交集，五个方法在统一交集上的评分覆盖均等于交集成员数。

## 身份清单

`identities.json` 记录三个仓库的数据版本、manifest SHA-256、revision、文本旁车哈希、统一交集成员哈希、15 个隔离模型的登记标识与产物哈希、以及固定 PR 的 base/head。模型和数据库副本不附在本目录。

## 验证结果

- 后端受影响测试：`pytest tests/test_multilang_rigor.py tests/test_multilanguage_api.py tests/test_env_timeouts.py tests/test_dataset_builds.py tests/test_multilanguage.py -q` → 34 passed；加入 `tests/test_training_tasks.py` 后 67 passed。
- 复算 CLI 测试：`pytest tests/test_rigor_reproduction.py -q` → 6 passed；与多语言相关测试合并运行 `pytest tests/test_rigor_reproduction.py tests/test_multilang_rigor.py tests/test_multilanguage_api.py tests/test_env_timeouts.py tests/test_dataset_builds.py tests/test_multilanguage.py -q` → 40 passed；复算核对 `recomputation-check.json` → 3 个仓库、15 组方法、60 个指标点估计与 60 个区间、120 项配对比较，差异数 0。
- `ruff check`（改动的后端文件）→ All checks passed。
- 前端：`tsc -b` → 通过；`oxlint` → 0 error（仅既有 warning）；`check-styles`、`check-module-boundaries` → 通过；`vitest algorithmLibraryPage.test.tsx` → 5 passed；`check:docs` → 16 passed；`npm run build` → 构建成功。
- 证据校验：`verify_evidence.py` → `{"capabilitiesMatch": true, "intervals": 60, "methods": 15, "prComplete": 3, "repositories": 3}`。
- 能力接口：`GET /api/v1/capabilities/multilanguage` → `modelSelection=not-available`、`selectableModels=[]`、端到端证据 3 个仓库；三仓统一交集分别为 254/30、95/37、550/37，PR 提交评分均为 1/1。

## 严格 OpenAPI 契约与旧报告兼容

人工 `docs/api/openapi.yaml` 此前只声明了 `MultilanguageEvidenceRepository` 到 `limitations` 的字段，真实能力响应中的 `rigor` 被严格契约拒绝（`Additional properties are not allowed ('rigor' was unexpected)`）。现已在 `rigor` 属性上使用可选可空的严格引用，并完整声明 `multilanguage-jit-rigor-v1` 的 bootstrap、统一交集、逐方法指标/区间/配对比较/摘要、时间与随机顺序基线、仓库元数据、模型身份与标签；所有层级对象均为 `additionalProperties: false`。未改动证据 JSON 或能力摘要数据，旧 2026-12-13 报告缺少 `rigor` 及显式 `null` 均保持兼容。

- [修正前后真实输出与检查](openapi-contract-check.txt)
- [模拟叠加 #158 的 OpenAPI、生成类型、后端集成与 SHA 影响](openapi-158-merge-check.txt)
- 契约测试：`backend/tests/test_multilanguage_openapi_contract.py` 使用独立 JSON Schema helper，校验真实 `GET /api/v1/capabilities/multilanguage` 响应、当前证据与旧报告，并覆盖 22 个反例（额外字段、缺失必填嵌套字段、非法结论、越界指标和错误 bootstrap 设置等）；另断言全部 15 个 `MultilanguageRigor*` 组件均为 `additionalProperties: false` 的严格对象。

本分支验证结果：

```text
pytest backend/tests/test_multilanguage_openapi_contract.py tests/test_multilanguage_api.py tests/test_multilang_rigor.py tests/test_rigor_reproduction.py -q
26 passed

pytest backend/tests/test_openapi_operation_inventory.py tests/test_multilanguage.py -q
12 passed

python -m ruff check backend/tests/test_multilanguage_openapi_contract.py docs/evidence/improve-multilanguage-rigor/verify_openapi_contract.py
All checks passed!

python backend/scripts/check_openapi_paths.py
OpenAPI 路径检查通过：代码 199 个操作均在人工契约或已知缺口清单中。

cd frontend && npm run check:api-types && npm run typecheck
OpenAPI 生成类型与 docs/api/openapi.yaml 一致。

openspec validate multilanguage-jit-validation --type spec --strict
Specification 'multilanguage-jit-validation' is valid
```

`verify_openapi_contract.py` 在修正前基线契约上返回 1，三个仓库均报 `Additional properties are not allowed ('rigor' was unexpected)`；修正后返回 0，真实响应 `httpStatus=200`、`repositories=3`、`rigorMethods=15`、`rigorBaselines=6`，当前证据与旧报告均有效，4 个反例全部被拒绝。OpenAPI SHA-256 按 Git LF 内容从 `b508964d…` 变为 `0d48af7d…`，按 Windows 工作区 CRLF 字节从 `073575b3…` 变为 `4f3353a2…`（完整值见输出文件）。

模拟叠加 #158 后唯一冲突是单行生成的 `frontend/src/lib/api-generated/index.ts`；从合并后的 OpenAPI 重新生成类型后 `check:api-types`、`typecheck` 通过，全量 1194 个集成案例通过，机器检查 0 问题，54 个待人工复核操作保持不变（未代签）。#158 案例/矩阵/报告记录的 `sourceSha256` 不再等于合并后的契约 SHA，集成注意点见上述合并检查文件。

## 截图

- `screenshots/algorithms-rigor-concrete.png`：浅色主题算法库「端到端验证」统一交集分区。
- `screenshots/algorithms-rigor-charcoal.png`：深色主题同一分区。
- 两种主题下三张仓库卡片、统一交集计数、AP/Recall@20% 区间和配对结论完整可见，分区无横向溢出。
