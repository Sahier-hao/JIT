# 七语言 JIT 数据、候选与方法验证

入口变更：`add-multilanguage-jit-validation`（已归档到
`openspec/changes/archive/2026-11-29-add-multilanguage-jit-validation/`）。冻结证据见
[docs/evidence/add-multilanguage-jit-validation/README.md](evidence/add-multilanguage-jit-validation/README.md)。第二仓库与历史用途结构化见 [docs/evidence/add-second-language-repositories/README.md](evidence/add-second-language-repositories/README.md)。

本文记录 2026-11-30 在本机实际运行过的七语言仓库内证据。它不把“有数据”写成“方法支持”，也不把“作者方法在 Java 小跑”外推到其他语言。

## 当前结论

- Java、JavaScript、TypeScript、Python 的第一批，以及 C、C++、Go 的第二批，均完成固定仓库输入、成熟 SZZ 标签、完整 diff 候选和仓库内时间切分；Python 新增 `scikit-learn/scikit-learn` 第二仓库。
- 七语言都运行了统一 Kamei 14 字段提交基线；Java、C++、Go 的测试正例不足 20，只保留探索结论。
- 七语言都运行了完整候选上的结构、关键词、文件顺序和固定随机基线；这些是候选排序启发式，不是 JITLine/JIT-Fine/JIT-Smart 作者模型。
- 五方法×七语言矩阵共 35 格：19 格有真实运行，16 格保留具体阻塞；只有 Python Kamei 通过正式评价门槛（两仓库、两仓库均达到测试正例门槛），其余语言仍只有一个仓库。
- 当前没有新的多语言模型通过 `jit-release-v1`，也没有登记为默认或用户可选模型。
- 行级影子门槛未通过：`express` 与 `vue-core` 都已在历史观察中使用，当前 fresh-unseen 合格仓库为 0；只有 `vue-core` 五项指标全部优于文件顺序和三个随机基线。`fmt`/`cobra` 是 fresh-unseen，但冻结行模型不支持 C++/Go，不能计入该门槛。

## 固定输入

| 语言 | 仓库 | revision | 窗口 | 成熟记录 / 正例 | 许可证 | 历史用途 |
| --- | --- | --- | --- | ---: | --- | --- |
| Java | `apache/commons-lang` | `00efc7500abe2d1a810cb7138995c2dfbe5fa9a2` | 2022-01-30–2026-10-30 | 2,899 / 158 | Apache-2.0 | 既有四项目基线和公开观察 |
| JavaScript | `expressjs/express` | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | 2009-06-26–2026-11-02 | 5,457 / 808 | MIT | 过去行级候选/研究预览观察 |
| TypeScript | `vuejs/core` | `24c9d0bffb2299635b8112a978d74a38723aaa10` | 2022-01-04–2026-10-29 | 2,903 / 903 | MIT | 既有四项目基线和行级候选观察 |
| Python | `pydantic/pydantic` | `328b88b52694a64ecd05f3acc92f2b6a160bc2ee` | 2017-05-03–2026-11-16 | 5,553 / 1,348 | MIT | 仓库采集和 v3 衰减实验 |
| Python | `scikit-learn/scikit-learn` | `583b8c40912b9b57f59fd4ab2f63d961e6dafe57` | 2022-01-02–2026-10-29 | 6,027 / 585 | BSD-3-Clause | 四项目 pooled 基线和当前 schema 训练 |
| C | `redis/redis` | `6a5fee67583480de1fec323649f43fd000001b49` | 2022-01-01–2026-10-30 | 2,347 / 563 | RSALv2 / SSPLv1 / AGPLv3 | 既有四项目基线和行级候选观察 |
| C++ | `fmtlib/fmt` | `066237840565ccb48cb192f3585f4fe634bce3c8` | 2024-01-01–2024-12-27 | 760 / 79 | MIT | 本变更新增固定输入 |
| Go | `spf13/cobra` | `adbc8813901bba65827259daa8e22ff94ec1f30e` | 2022-01-06–2024-12-28 | 172 / 11 | Apache-2.0 | 本变更新增固定输入 |

Go 的备选输入 `gin-gonic/gin` 在同一首批窗口只有 79 条成熟记录、1 个正例，作为阻塞输入记录，不用来凑数。C/C++ 的 `.h` 文件必须由 `languageHint=c|cpp` 解释；没有提示时保留 `other`。

## 数据与候选口径

1. 提交输入保存仓库、父链 revision、目标 SHA、提交时间、说明、加入/删除代码和可比历史特征。
2. 标签使用 `szz-full-v1` 和 `mature-observed-v1`：成熟正例、成熟未观测负例和未成熟样本分开；未观测不是已证实无缺陷。
3. 行候选来自固定 revision 的完整 diff 新侧，保存路径、侧别、真实行号、文本、语言和 SZZ 证据；删除、二进制、生成文件、空白、缺失 diff 和不可映射分别计数。
4. 切分固定为仓库内 `temporal-70-15-15`；测试成员、manifest、CSV、标签状态和候选均记录哈希。
5. JavaScript 与 TypeScript 分开统计；C 与 C++ 分开统计。语言来自文件路径和显式 hint，不使用仓库主语言代替。

### 候选覆盖

| 语言 | 候选行 | 正例行 | 含正例提交 | 候选 SHA-256 前 12 位 |
| --- | ---: | ---: | ---: | --- |
| Java | 76,290 | 731 | 132 | `5824e1af80a4` |
| JavaScript | 28,315 | 3,562 | 655 | `f0688b9e53d8` |
| TypeScript | 99,934 | 5,835 | 736 | `56240b51f2a5` |
| Python | 105,955 | 7,620 | 898 | `2ef1b8714903` |
| C | 226,593 | 6,712 | 505 | `28831cdafae9` |
| C++ | 10,939 | 122 | 51 | `30cb9b5a8e9a` |
| Go | 4,243 | 39 | 9 | `5229f8e3d98c` |

C 的候选旁车旧计数为 `c=181,995`，按当前 `.h -> c` 规则重算为 `226,593`；差额 44,598 条是头文件，不是重复行。清单同时保留 `reportedLanguageCandidates` 和 `languageCandidates` 两个口径。

## 提交级结果

统一方法为 `logistic-regression-l2-v1`，特征为 `kamei14-git-v2` 的 14 项，阈值固定 0.5。表中 AP、ROC-AUC 是仓库内时间测试结果，不是跨语言排名。

| 语言 | 测试成员 / 正例 | AP | ROC-AUC | Recall@20%LOC | Popt | 状态 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Java | 435 / 17 | 0.1087 | 0.6804 | 0.1176 | 0.8475 | 探索性：测试正例 < 20 |
| JavaScript | 817 / 78 | 0.1952 | 0.7057 | 0.3077 | 0.8762 | 单仓库研究 |
| TypeScript | 435 / 68 | 0.3283 | 0.7030 | 0.2647 | 0.8121 | 单仓库研究 |
| Python（pydantic） | 833 / 83 | 0.3155 | 0.7834 | 0.0964 | 0.7307 | 第二仓库之一，prior-used |
| Python（scikit-learn） | 905 / 63 | 0.3439 | 0.7918 | 0.1429 | 0.7387 | 两仓库正式门槛，prior-used |
| C | 352 / 68 | 0.5361 | 0.7489 | 0.0441 | 0.8380 | 单仓库研究 |
| C++ | 114 / 7 | 0.0967 | 0.6582 | 0.0000 | 0.5232 | 探索性：测试正例 < 20 |
| Go | 26 / 1 | 0.1250 | 0.7200 | 0.0000 | 0.9040 | 不足：无法形成语言结论 |

这些结果证明采集、成熟准入、切分、训练和评估链在七语言可运行；它们不是 Kamei 作者论文的原配置复现，也不是未见仓库泛化。

### 同批提交比较

JavaScript、TypeScript、Python、C 的 Kamei 本地基线、DeepJIT 本地迁移和 JITLine 本地迁移使用完全相同的 `memberSha256`、测试成员和标签，可以并列比较；报告仍不排序、不计算综合分。

| 语言 | 方法 | AP | ROC-AUC | Recall@20%LOC | Popt |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Kamei | 0.5361 | 0.7489 | 0.0441 | 0.8380 |
| C | DeepJIT 迁移 | 0.4446 | 0.7174 | 0.1765 | 0.8358 |
| C | JITLine 迁移 | 0.5221 | 0.7595 | 0.1324 | 0.8369 |
| JavaScript | Kamei | 0.1952 | 0.7057 | 0.3077 | 0.8762 |
| JavaScript | DeepJIT 迁移 | 0.1656 | 0.5705 | 0.2308 | 0.8446 |
| JavaScript | JITLine 迁移 | 0.1810 | 0.5935 | 0.2051 | 0.8618 |
| Python | Kamei | 0.3155 | 0.7834 | 0.0964 | 0.7307 |
| Python | DeepJIT 迁移 | 0.2117 | 0.6053 | 0.2530 | 0.7348 |
| Python | JITLine 迁移 | 0.3078 | 0.7666 | 0.1807 | 0.7250 |
| TypeScript | Kamei | 0.3283 | 0.7030 | 0.2647 | 0.8121 |
| TypeScript | DeepJIT 迁移 | 0.2621 | 0.6452 | 0.2500 | 0.7993 |
| TypeScript | JITLine 迁移 | 0.3533 | 0.7689 | 0.3235 | 0.8396 |

迁移版使用本项目数据和本地 diff 代码训练，不是作者协议；作者权重推理和作者表行级结果继续单独报告。

### 同批行级比较

作者行表只有 `commit + file + idx + text`，`idx` 不是 Git 行号。`author-line-identity` 在固定仓库对每个提交执行 `git show --unified=0`，按同一文件和归一化文本匹配新侧新增行；唯一匹配才写入 `gitLine`，同文本多行记 `ambiguous`，缺失记 `unmatched`。JIT-Fine 行表没有文件列，在提交的全部文件中匹配。

在 `apache/ant-ivy` 的 10 个作者测试提交上：

| 方法 | 作者行 | 匹配 | 歧义 | 未匹配 | 覆盖率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| JITLine | 594 | 544 | 42 | 8 | 91.6% |
| JIT-Fine | 346 | 312 | 31 | 3 | 90.2% |
| JIT-Smart | 688 | 563 | 49 | 76 | 81.8% |

三个方法共同覆盖 2 个提交、304 条行键、30 条正例；JITLine 与 JIT-Smart 共同覆盖 10 个提交、536 条行键、82 条正例。报告只在这些完全相同的 `(commit, path, line)` 上并列，不补齐缺失方法。

| 范围 | 方法 | Hit@1 | Hit@5 | Hit@10 | MRR | 20% 行预算召回 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2 提交 / 304 行 | JITLine | 0.0000 | 0.0000 | 0.0000 | 0.0634 | 0.2333 |
| 2 提交 / 304 行 | JIT-Fine | 0.0000 | 0.0000 | 0.5000 | 0.0857 | 0.2333 |
| 2 提交 / 304 行 | JIT-Smart | 0.5000 | 1.0000 | 1.0000 | 0.7500 | 0.4000 |
| 10 提交 / 536 行 | JITLine | 0.1000 | 0.4000 | 0.8000 | 0.2470 | 0.2073 |
| 10 提交 / 536 行 | JIT-Smart | 0.9000 | 1.0000 | 1.0000 | 0.9500 | 0.5366 |

`Hit@K` 是前 K 行至少命中一条正例的含正例提交比例；`Positive Recall@K` 是前 K 行找回的正例比例。20% 预算按每个提交 `ceil(0.20 × 共同行数)` 计算，同分按 `score-desc,path-asc,line-asc`。完整定义和基线见证据目录。

这些是 1 epoch CPU 小跑 checkpoint 的真实行级输出，不是作者 50 epoch 协议；只有单项目 10 个提交，不能声明跨项目定位收益。JIT-Smart 行输出包含删除侧，比较时只保留能映射到新侧的行。证据见 [docs/evidence/add-same-batch-method-comparison/README.md](evidence/add-same-batch-method-comparison/README.md)。

## 完整候选行级基线

行级基线在全部声明语言的完整候选上运行。`结构` 是行长特征启发式，`关键词` 是固定危险词模式；二者都不是作者行级方法。`文件顺序` 是每提交按路径、行号升序；随机使用 42/43/44 三个固定种子。

| 语言 | 候选行 | 结构 MRR | 结构 Top-1 命中 | 结构 20% 行召回 | 文件顺序 MRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Java | 76,290 | 0.4593 | 0.3182 | 0.3611 | 0.3392 |
| JavaScript | 28,315 | 0.6261 | 0.4718 | 0.2004 | 0.5687 |
| TypeScript | 99,934 | 0.4569 | 0.2976 | 0.2608 | 0.3243 |
| Python | 105,955 | 0.4960 | 0.3575 | 0.2176 | 0.4375 |
| C | 226,593 | 0.4049 | 0.2911 | 0.2688 | 0.3405 |
| C++ | 10,939 | 0.2799 | 0.1176 | 0.2295 | 0.2255 |
| Go | 4,243 | 0.4008 | 0.3333 | 0.3590 | 0.4356 |

Top-1 是“前 1 行至少命中一条正例”的含正例提交比例；20% 行召回是“前 20% 行找回多少正例”。两者分母不同，不能互相替代。同分按 `score-desc,path-asc,line-asc`。

## 冻结行模型影子门槛

`line-model-v1` 只支持 JavaScript/TypeScript，本次在同一候选总体重新运行，不重训练、不调参：

| 仓库 | 支持候选 | 含正例提交 | Recall@1 | Recall@5 | Recall@10 | MRR | 首个正例行数 | 所有指标均优于基线 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| express | 28,315 | 655 | 0.2584 | 0.6107 | 0.7770 | 0.6185 | 4.417 | 否 |
| vue-core | 103,703 | 736 | 0.1349 | 0.3679 | 0.5128 | 0.4434 | 12.323 | 是 |

两个仓库都已在历史观察中使用，不能重新称为未见盲测；当前 fresh-unseen 合格仓库为 0，LLP-07 要求至少两个，因此 **门槛未通过**。行级排序继续是研究阅读提示，不能宣称定位收益。

## 五方法×七语言矩阵

| 方法 | Java | JavaScript | TypeScript | Python | C | C++ | Go |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Kamei | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（不足） |
| DeepJIT | 未运行（无 Java 数据） | 本地迁移（探索） | 本地迁移（探索） | 作者 OpenStack 消息推理 | 本地迁移（探索） | 阻塞 | 阻塞 |
| JITLine | JIT-Defect4J 表 / 表索引行 | 本地迁移（探索） | 本地迁移（探索） | released OpenStack 表 / 表索引行 | 本地迁移（探索） | released Qt 表 / 表索引行 | 阻塞 |
| JIT-Fine | CodeBERT 小跑 / 注意力行 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 |
| JIT-Smart | 联合小跑 / 逐行输出 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 |

矩阵的完整机器可读结果在 `method-matrix.json`，每格保存 `runId`、`smokeType`、`authorProtocol`、`migration`、`messageOnly`、`materialHashes`、`formalGate`、`lineMetricsSource`、`status` 和阻塞原因。只有带真实运行目录的格才标为已运行；Python Kamei 因两个仓库都达到测试正例门槛而标为正式评价，其余格仍为探索性。

## 为什么不能做五方法统一排名

- Kamei 七语言成员来自本项目的固定仓库时间切分。
- DeepJIT 作者运行在 Python OpenStack 上，代码列是占位串，作者权重只消费提交消息；Java 没有作者数据；JavaScript/TypeScript/C 的本地迁移使用本地 diff 代码，不是作者协议。
- JITLine 使用 JIT-Fine 固定表、released OpenStack/Qt 表或本地迁移，原 train/test pickle 缺失。
- JIT-Fine/JIT-Smart 只有 Java CPU 真实小跑，其他语言缺本地迁移数据，未完成作者 50 epoch。
- 作者行表只有文件和表内索引，本项目候选使用真实 Git 新侧行号；二者不是同一候选总体。通用结构/关键词/文件顺序/随机分数是候选启发式，不是方法输出。

因此统一报告写入 `comparison.commit.directlyComparable=false` 和 `comparison.line.directlyComparable=false`，拒绝排行榜。差异本身是可复核结果，不是待删除的空项。

## 复跑

在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-inventory --output artifacts\multilang\inventory.json
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-evaluate `
  --runs-root artifacts\multilang\runs `
  --output artifacts\multilang\evaluation-second-repo.json `
  --evidence-dir ..\docs\evidence\add-second-language-repositories
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-capabilities `
  --evaluation artifacts\multilang\evaluation-second-repo.json `
  --evidence-dir ..\docs\evidence\add-second-language-repositories `
  --output jit_baseline\multilanguage_capabilities.json
./.venv/Scripts/python.exe -m jit_baseline.cli evaluate-line-shadow `
  --input artifacts\multilang\candidates\javascript-express.jsonl `
  --input artifacts\multilang\candidates\typescript-vue-core.jsonl `
  --output artifacts\multilang\line-shadow-evaluation.json
```

完整候选 JSONL、模型权重、作者数据和本地缓存不进入 Git。冻结证据只提交脱敏摘要、哈希、指标、命令和验证日志。`multilang-evaluate` 会为每个方法语言组合生成或复用 `artifacts/multilang/runs/<language>/<method>/<runId>/`，失败运行也保留。

## 真实阻塞与下一任务

1. Python 已有 pydantic 与 scikit-learn 两个仓库，但两者都是 prior-used；其余六种语言仍只有一个仓库。Go `cobra` 只有 1 个测试正例，`gin` 首批也只有 1 个成熟正例。
2. JITLine 原 train/test/dict pickle 不在可用 Zenodo 记录中；需要补齐或继续明确使用命名替代版本。
3. JIT-Fine/JIT-Smart 需要本地迁移数据或兼容的 GPU/依赖环境；当前只有 Java CPU 小跑。
4. JavaScript/TypeScript/C/Python 的本地迁移已运行，但都没有第二个 fresh-unseen 仓库；Python 的第二仓库是 prior-used，不得据此宣称跨项目定位收益。
5. `C`/`C++` 头文件需要继续显式 hint；没有 hint 的历史描述保持 `unrecorded` 或 `other`，不静默回填。

## 产品与文档

算法库新增只读“多语言证据”区块，数据来自 `/api/v1/capabilities/multilanguage`，只展示语言、方法、覆盖和限制。能力摘要不再手写：`multilang-capabilities` 从最新评价报告和 registry 生成，加载时校验 `status.json` 的 SHA-256；`selectableModels` 从发布登记派生，当前没有 release-qualified 研究模型，因此为空，不改变现有模型选择、默认模型或 PR 结果。公开文档新增[多语言能力与证据](../frontend/content/docs/articles/multilanguage-capabilities.md)，并在风险读法、标签指标、数据训练和 FAQ 中补充链接。

论文验证过、作者方法复现过、本项目的目标语言测试过、产品里可选择，是四个不同事实；页面和报告分别标注，不用一个“支持”概括。

## 验证与证据

受影响后端层 34 项通过。后端全量为 1,193 passed、8 failed、2 errors，失败仍在既有的 split、multi-project、verification-guard 与 end-to-end 夹具路径；本轮没有新增这些路径的代码。前端全量 730 项通过，类型检查、文档测试、生产构建、OpenAPI 路由/类型检查通过。真实生产预览浏览器验收通过匿名文档、中文搜索、稳定小节、多语言能力面板、混合语言 PR 的提交分/静态规则/行级定位/未覆盖状态/刷新恢复和 1280/390px 无页面横向溢出。

最终证据目录包含：

- `languages.json`：七语言固定输入、成熟度和候选摘要；
- `commit-evaluation.json`：提交级 AP、ROC-AUC、努力感知结果；
- `line-baselines.json`：完整候选行级基线和覆盖；
- `candidate-summary.json`：按语言候选覆盖和 C 的两套计数口径；
- `method-matrix.json`：35 格方法矩阵；
- `matrix.json`：35 格矩阵的稳定入口别名；
- `comparison.json`：拒绝跨成员/跨候选排名的结构化差异；
- `line-shadow.json`：冻结行模型影子门槛；
- `source-index.json`：来源、revision 和哈希；
- `environment.json`、`verification/`：运行环境和验证日志。

本页和证据文件只描述历史快照；不改变线上默认模型、发布状态或用户数据。
