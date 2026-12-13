# 七语言 JIT 数据、候选与方法验证

入口变更：`add-multilanguage-jit-validation`（已归档到
`openspec/changes/archive/2026-11-29-add-multilanguage-jit-validation/`）。冻结证据见
[docs/evidence/add-multilanguage-jit-validation/README.md](evidence/add-multilanguage-jit-validation/README.md)。

本文记录 2026-11-29 在本机实际运行过的七语言仓库内证据，以及 2026-12-13 的 Python、JavaScript、Java 三仓库普通用户端到端验证。它不把“有数据”写成“方法支持”，也不把“作者方法在 Java 小跑”外推到其他语言。

## 当前结论

- Java、JavaScript、TypeScript、Python 的第一批，以及 C、C++、Go 的第二批，均完成固定仓库输入、成熟 SZZ 标签、完整 diff 候选和仓库内时间切分。
- 七语言都运行了统一 Kamei 14 字段提交基线；Java、C++、Go 的测试正例不足 20，只保留探索结论。
- 七语言都运行了完整候选上的结构、关键词、文件顺序和固定随机基线；这些是候选排序启发式，不是 JITLine/JIT-Fine/JIT-Smart 作者模型。
- 五方法×七语言矩阵共 35 格：19 格有真实运行，16 格保留具体阻塞；0 格通过正式评价门槛，因为七语言都只有 1 个仓库。
- 当前没有新的多语言模型通过 `jit-release-v1`，也没有设为默认；JITLine 与四个跨语言研究试用包可另行登记，由管理员决定是否开放。
- 行级影子门槛未通过：`express` 与 `vue-core` 都已在历史观察中使用，当前没有满足样本与仓库数要求的 fresh-unseen 仓库；只有 `vue-core` 五项指标全部优于文件顺序和三个随机基线。
- 2026-12-13 在隔离根完成 Python `pallets/flask`、JavaScript `axios/axios` 和 Java `apache/commons-lang` 的普通用户端到端验证：构建、质量评价、五种方法训练与登记、分支分析、开放 PR 打分与行级排序、预测评估均真实运行；三个仓库的测试正例都少于 20，结果只作探索性流程证据。详见[多语言端到端验证证据](evidence/add-multilanguage-end-to-end-evidence/README.md)。

## 产品内多语言试用（2026-12-02）

本变更新增一个六语言 pooled 训练的 JITLine 试用包（C、C++、Go、JavaScript、Python、TypeScript），以及 DeepJIT、JIT-Fine、JIT-Smart 各自显式声明语言的跨语言迁移包。Java 继续使用原作者材料包。证据见 [多语言 JITLine 与跨语言研究试用验收](evidence/add-jitline-multilanguage-review/README.md)。

| 语言 | 测试提交 / 正例 | AP | ROC-AUC | Recall@20%LOC | Popt |
| --- | ---: | ---: | ---: | ---: | ---: |
| C | 249 / 54 | 0.6047 | 0.8168 | 0.0926 | 0.8089 |
| C++ | 5 / 0 | — | — | — | — |
| Go | 10 / 0 | — | — | — | — |
| JavaScript | 118 / 19 | 0.3170 | 0.7071 | 0.1053 | 0.8313 |
| Python | 299 / 39 | 0.3558 | 0.7685 | 0.1282 | 0.7602 |
| TypeScript | 243 / 49 | 0.3665 | 0.6617 | 0.1837 | 0.7255 |

这是单仓库、仓库内时间测试的 pooled 模型结果，不是作者协议复现，也不是跨项目泛化。C++/Go 没有测试正例，JavaScript 低于 20 个正例，全部只作为探索性试用。

同批固定提交的离线/在线对照覆盖 6 语言 10 个提交，14 项特征和提交分最大差异均为 0，最高分行与固定源码一致。真实 PR 验收：

- `expressjs/body-parser#789`：空仓库缓存，2 个有支持代码的提交被评分，`lib/read.js` 10 条可定位行，首次 12.64 s，备份恢复重开 0.011 s。
- `apache/commons-lang#1901`：Java 原包回归，`DataSize.java` 181 条新增行映射，首次 10.79 s，重开 0.015 s。
- 同一 JS PR 上，DeepJIT 两个消息版、JIT-Fine、JIT-Smart 跨语言包均完成登记和真实分析；JIT-Fine 覆盖 3/3 与 9/14 行，JIT-Smart 覆盖 4 与 17 行，DeepJIT 只输出提交分。
- 普通账户在网页完成模型选择、行级证据读取、源码定位、按行加入个人审查记录，刷新后草稿保留；第二账户看不到第一账户草稿。

本轮同时修正了两个口径缺陷：在线历史特征把合并提交计入作者经验，以及零上下文补丁行数与 `git log --numstat` 强制相等造成的误报。fork 大仓库冷启动增加仓库缓存补齐后，同一 Java PR 的抓取从 572.4 s 降到 10.3 s；没有缓存的新仓库仍取决于实际网络。

## 外部仓库评价

2026-12-03 补充了两个 Python 外部仓库的试用包评估。Werkzeug 和 Marshmallow 上分别使用 148 和 77 条固定提交，五个已有试用包均完成冻结权重推理。行级指标同时记录完整候选和共同可评分子集。两仓库的正例量与行级样本门槛未达标，结果用于探索。详见 [Python 外部仓库试用包评价](evidence/evaluate-python-external-trials/README.md)。

随后补充 JavaScript 的 Koa、Joi 和 TypeScript 的 Got、React Hook Form，使用相同的五个冻结试用包完成 20 次运行，共覆盖 628 条固定提交。JavaScript 没有通过提交样本门槛的仓库，TypeScript 仅 Got 通过。两个语言均无通过行级样本门槛的仓库。逐库证据保留 SZZ 观察截断、完整候选和共同可评分范围。详见 [JavaScript 和 TypeScript 外部仓库评价](evidence/evaluate-js-ts-external-trials/README.md)。

## 七语言普通用户试用验收（2026-12-03）

在隔离目录库和真实公开 PR 上完成七语言产品验收：Java `commons-lang#1901`、JavaScript `body-parser#789`、TypeScript `vuejs/core#16546`、Python `pydantic#14445`、C `redis#16400`、C++ `fmt#5055`、Go `cobra#2592`。每条 PR 均由普通账户选择经典数值模型、JITLine、两个 DeepJIT 消息版、JIT-Fine 和 JIT-Smart，并读取固定提交分与行证据；42 个方法格全部完成，另验证了不兼容语言失败、空缓存失败后重试、共享撤销、数据库恢复后重开和旧报告读取。C/C++ 的 `.h` 文件进入行证据，模型证据记录 `headerHint=c` / `cpp`。

详见 [七语言试用入口与用户研究方法训练](evidence/deliver-seven-language-trial-platform/README.md) 与 [矩阵结果](evidence/deliver-seven-language-trial-platform/matrix.json)。这些结果仍是单仓库、固定 PR 的试用验收，不改变正式评价门槛或默认模型。

## Python、JavaScript、Java 三仓库端到端验证（2026-12-13）

本轮在独立临时库、一次性普通账户、独立端口和只读公开 Git 缓存副本中，按普通用户入口重走「从仓库构建 → 质量评价 → 训练 → 显式登记 → 分支分析 → 开放 PR 打分与行级排序 → 缺陷预测与评估」。三个仓库都是仓库内时间切分，结果标为仓库内研究；没有新增可选模型，也不改变默认模型。

| 语言 | 仓库 | revision | 数据窗口 | 全部记录 / 正例 | 成熟记录 / 正例 | 测试成员 / 正例 |
| --- | --- | --- | --- | ---: | ---: | ---: |
| Python | `pallets/flask` | `49943b5a9441` | 2016-01-02–2024-11-27 | 1769 / 124 | 1731 / 124 | 265 / 15 |
| JavaScript | `axios/axios` | `9f0f4ddfe72b` | 2024-01-02–2026-11-16 | 752 / 198 | 647 / 192 | 98 / 14 |
| Java | `apache/commons-lang` | `4ff050ac782c` | 2022-01-30–2026-10-30 | 3330 / 170 | 2899 / 158 | 435 / 17 |

| 仓库 | 全部记录正例率 | 未成熟占全部记录 | 成熟记录正例率 |
| --- | ---: | ---: | ---: |
| pallets/flask | 7.01% | 38 / 1769（2.15%） | 7.16% |
| axios/axios | 26.33% | 105 / 752（13.96%） | 29.68% |
| apache/commons-lang | 5.11% | 431 / 3330（12.94%） | 5.45% |

成熟正例只统计已满观察期的提交。Axios 和 Commons Lang 分别有 6 条和 12 条正例尚未成熟，未进入训练、验证或测试。

三种语言的测试正例都少于冻结门槛 20，按探索性结果记录。文本身份与质量评价见下表；`problem` 表示质量检查发现需要人工注意的问题，不等于数据不可用。

| 语言 | 文本记录 / 截断 | 质量（完整性 / 一致性 / 准确性） |
| --- | ---: | --- |
| Python | 1829 / 195 | problem / problem / problem |
| JavaScript | 775 / 251 | problem / pass / problem |
| Java | 3473 / 447 | problem / pass / problem |

### 五种方法的测试结果

AP、ROC-AUC、Recall@20% LOC、Popt 均来自各方法的冻结测试分区；耗时是该训练任务的墙钟时间。JITLine 先过滤文本，再独立按时间切分。下表列出两个测试集的交集，不能把各方法的 AP 当作同一批提交上的排名。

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

### 产品流程

- **Python**：分支分析 2016-01-01–2024-11-28 完成 1829 条提交评分，模型 逻辑回归 · L2，耗时 146.3 秒；PR #5918（base `d8eaaba82465`，head `a82e942870b6`）提交 1/1 条、行级排序 17 行、覆盖 3 个文件；预测评估：测试 265 / 正例 15；阈值 0.5，精确率 0.2500，召回率 0.0667，F1 0.1053。
- **JavaScript**：分支分析 2026-06-01–2026-11-17 完成 212 条提交评分，模型 逻辑回归 · L2，耗时 100.3 秒；PR #11559（base `26fd9fd43a0c`，head `5c562185887a`）提交 1/2 条、行级排序 19 行、覆盖 2 个文件；预测评估：测试 98 / 正例 14；阈值 0.5，精确率 0.3333，召回率 0.9286，F1 0.4906。
- **Java**：分支分析 2025-01-01–2026-10-31 完成 1795 条提交评分，模型 逻辑回归 · L2，耗时 185.5 秒；PR #1941（base `30975d5750c3`，head `5a62fc10a740`）提交 1/2 条、行级排序 6 行、覆盖 1 个文件；预测评估：测试 435 / 正例 17；阈值 0.5，精确率 —，召回率 0.0000，F1 —。

### 失败与限制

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

## 固定输入

| 语言 | 仓库 | revision | 窗口 | 成熟记录 / 正例 | 许可证 | 历史用途 |
| --- | --- | --- | --- | ---: | --- | --- |
| Java | `apache/commons-lang` | `00efc7500abe2d1a810cb7138995c2dfbe5fa9a2` | 2022-01-30–2026-10-30 | 2,899 / 158 | Apache-2.0 | 既有四项目基线和公开观察 |
| JavaScript | `expressjs/express` | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | 2009-06-26–2026-11-02 | 5,457 / 808 | MIT | 过去行级候选/研究预览观察 |
| TypeScript | `vuejs/core` | `24c9d0bffb2299635b8112a978d74a38723aaa10` | 2022-01-04–2026-10-29 | 2,903 / 903 | MIT | 既有四项目基线和行级候选观察 |
| Python | `pydantic/pydantic` | `328b88b52694a64ecd05f3acc92f2b6a160bc2ee` | 2017-05-03–2026-11-16 | 5,553 / 1,348 | MIT | 仓库采集和 v3 衰减实验 |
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
| Python | 833 / 83 | 0.3155 | 0.7834 | 0.0964 | 0.7307 | 单仓库研究 |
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

2026-12-01 另新增只覆盖 Java 的 `line-model-java-v1`，在 `commons-lang` 完整候选上做同仓库影子评估；该仓库同时是训练仓库，Recall@1 未稳定优于全部随机基线，LLP-07 仍未通过。证据见 [Java 行级研究模型](evidence/add-java-line-review-model/README.md)。

## 五方法×七语言矩阵

| 方法 | Java | JavaScript | TypeScript | Python | C | C++ | Go |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Kamei | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（探索） | 提交基线（不足） |
| DeepJIT | 未运行（无 Java 数据） | 本地迁移（探索） | 本地迁移（探索） | 作者 OpenStack 消息推理 | 本地迁移（探索） | 阻塞 | 阻塞 |
| JITLine | JIT-Defect4J 表 / 表索引行 | 本地迁移（探索） | 本地迁移（探索） | released OpenStack 表 / 表索引行 | 本地迁移（探索） | released Qt 表 / 表索引行 | 阻塞 |
| JIT-Fine | CodeBERT 小跑 / 注意力行 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 |
| JIT-Smart | 联合小跑 / 逐行输出 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 | 阻塞 |

矩阵的完整机器可读结果在 `method-matrix.json`，每格保存 `runId`、`smokeType`、`authorProtocol`、`migration`、`messageOnly`、`materialHashes`、`formalGate`、`lineMetricsSource`、`status` 和阻塞原因。只有带真实运行目录的格才标为已运行；所有格都因仓库数门槛未通过而 `formalEvaluation=false`。

### 当前登记和产品入口

| 方法 | Java | JavaScript | TypeScript | Python | C | C++ | Go |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Kamei 特征与经典模型 | 提交级 | 提交级 | 提交级 | 提交级 | 提交级 | 提交级 | 提交级 |
| DeepJIT | 两个提交说明包可试用 | 跨语言消息包可部署 | 跨语言消息包可部署 | 跨语言消息包与作者消息推理 | 跨语言消息包可部署 | 跨语言消息包可部署 | 跨语言消息包可部署 |
| JITLine | 提交分与 LIME 行排序可试用 | 多语言 pooled 包可部署 | 多语言 pooled 包可部署 | 多语言 pooled 包可部署 | 多语言 pooled 包可部署 | 多语言 pooled 包可部署 | 多语言 pooled 包可部署 |
| JIT-Fine | 提交分与 CLS 注意力可试用 | 跨语言注意力包可部署 | 跨语言注意力包可部署 | 跨语言注意力包可部署 | 跨语言注意力包可部署 | 跨语言注意力包可部署 | 跨语言注意力包可部署 |
| JIT-Smart | 提交分与 HAN 增删行分类分可试用 | 跨语言行分类包可部署 | 跨语言行分类包可部署 | 跨语言行分类包可部署 | 跨语言行分类包可部署 | 跨语言行分类包可部署 | 跨语言行分类包可部署 |

「可部署」表示产物格式、清单、语言声明和推理入口已实现并有真实提交或真实 PR 运行；是否在某个站点开放仍由管理员决定。除 Java 外的行级结果来自 Java 权重的跨语言迁移，效果尚待独立评价。DeepJIT 消息版只读取提交说明，不提供行输出。

经典模型的提交级使用范围由登记产物的字段契约决定。兼容入口包括单条、批量、分支和 PR。六字段与 Git v2 分开登记，v1 与 2013 作者字段供历史或离线使用，v3 时间衰减版本用于实验。Kamei 和 DeepJIT 行级任务不适用。表中的「实验」「作者」和「released」表示已有离线结果，对应包在相关语言的用户入口尚未验证。Java 研究试用适用于公开 PR，需管理员已启用并开放。试用模型加载、实际新提交、来源与解释覆盖见 [JITLine](evidence/add-jitline-live-review/README.md) 和 [其余四个登记版本](evidence/add-registered-research-pr-trials/README.md)。

旧 JavaScript、TypeScript 和 Java 自研行模型继续保留历史回归。管理员可按项目调整之后的选择，已有作业重试取原模型，留存报告继续按当次模型访问。

JITLine 在两个此前未用于本版本训练或选型的外部 Java 仓库完成固定评价。Caffeine 39 个提交、22 个正例，jsoup 102 个提交、19 个正例。两者的 ROC-AUC 分别为 0.64973 和 0.63570，行级指标有不同取舍，当前未达到 MRQ 或 LLP-07。见[外部核验](evidence/verify-jit-release-and-staging/README.md)。

同一模型已完成 Checkstyle 的受限诊断。SZZ 回溯达到预算上限，213 个 Java 提交仅观测到 11 个正例。行诊断的一个提交只有正例候选，所有排序结果相同。此运行单独记录覆盖和耗时。[Checkstyle 结果](evidence/verify-jit-release-and-staging/checkstyle-metrics.json)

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
  --output artifacts\multilang\evaluation.json `
  --evidence-dir ..\docs\evidence\add-multilanguage-jit-validation
./.venv/Scripts/python.exe -m jit_baseline.cli evaluate-line-shadow `
  --input artifacts\multilang\candidates\javascript-express.jsonl `
  --input artifacts\multilang\candidates\typescript-vue-core.jsonl `
  --output artifacts\multilang\line-shadow-evaluation.json
```

完整候选 JSONL、模型权重、作者数据和本地缓存不进入 Git。冻结证据只提交脱敏摘要、哈希、指标、命令和验证日志。`multilang-evaluate` 会为每个方法语言组合生成或复用 `artifacts/multilang/runs/<language>/<method>/<runId>/`，失败运行也保留。

## 真实阻塞与下一任务

1. 七种语言都缺少第二个满足测试正例和仓库数门槛的 fixed 仓库；Go `cobra` 只有 1 个测试正例，`gin` 首批也只有 1 个成熟正例。
2. JITLine 原 train/test/dict pickle 不在可用 Zenodo 记录中；需要补齐或继续明确使用命名替代版本。
3. JIT-Fine/JIT-Smart 已能用 Java CPU 权重生成跨语言试用包并在真实 JS PR 上输出注意力或行分类分；仍缺目标语言的独立训练与评价数据，跨语言效果未验证。DeepJIT 消息包同样只有 Java 词表。
4. JavaScript/TypeScript/C/Python 的本地迁移已运行，但都没有第二个 fresh-unseen 仓库；不得用单仓库宣称跨项目定位收益。
5. `C`/`C++` 头文件需要继续显式 hint；没有 hint 的历史描述保持 `unrecorded` 或 `other`，不静默回填。

## 产品与文档

算法库新增只读“多语言证据”区块，数据来自 `/api/v1/capabilities/multilanguage`，只展示语言、方法、覆盖和限制；`selectableModels=[]`，不改变现有模型选择、默认模型或 PR 结果。公开文档新增[多语言能力与证据](../frontend/content/docs/articles/multilanguage-capabilities.md)，并在风险读法、标签指标、数据训练和 FAQ 中补充链接。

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
