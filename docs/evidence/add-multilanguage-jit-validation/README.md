# 多语言 JIT 验证证据

本目录对应 OpenSpec 变更 `add-multilanguage-jit-validation` 与后续纠正 `correct-multilanguage-method-evidence`。它在 2026-11-29 记录七种语言的固定输入、成熟标签、完整候选、提交基线、行级启发式、五方法矩阵和冻结行模型影子门槛；矩阵现已从真实运行目录派生。

原始候选 JSONL、作者源码、模型权重和本地缓存不进入 Git。这里只保留可复核的脱敏摘要、哈希、指标、复跑命令和验证日志。原始候选位于被忽略的 `backend/artifacts/multilang/candidates/`，可由文末命令重新生成。

## 证据等级

| 等级 | 本次内容 | 能说明什么 |
| --- | --- | --- |
| 接口/单元测试 | 多语言映射、混合语言采集、能力 API、前端证据面板 | 契约和状态转换可运行 |
| 真实数据小跑/完整单仓库评估 | 七语言固定 revision 的成熟提交、完整候选和时间测试 | 该仓库、该 revision 的真实结果 |
| 本地迁移 | DeepJIT/JITLine 在 JavaScript、TypeScript、C 和 Python 上的本地 diff 代码 adapter | 方法架构可迁移到本地数据；不是作者协议 |
| 作者方法复现 | 另见 `add-author-method-reproduction` | 五方法作者输入、权重、输出和阻塞 |
| 跨语言产品验证 | 只读能力面板和公开文档 | 用户能读到真实证据等级和限制 |

单仓库结果不能声明未见仓库泛化；行级启发式不能冒充 JITLine/JIT-Fine/JIT-Smart；未观测行不是已证实无缺陷。

## 语言与来源

| 语言 | 仓库 | revision | 数据集版本 | manifest SHA-256 前 12 位 |
| --- | --- | --- | --- | --- |
| Java | `apache/commons-lang` | `00efc7500abe2d1a810cb7138995c2dfbe5fa9a2` | `kamei14-git-v2-commons-lang-2022-01-30_2026-10-30` | `22ff99970be6` |
| JavaScript | `expressjs/express` | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | `kamei14-git-v2-express-2009-06-26_2026-11-02-9c7d9ef4` | `15373df2ad46` |
| TypeScript | `vuejs/core` | `24c9d0bffb2299635b8112a978d74a38723aaa10` | `kamei14-git-v2-vue-core-2022-01-04_2026-10-29-0940ebbe` | `37d859d954d5` |
| Python | `pydantic/pydantic` | `328b88b52694a64ecd05f3acc92f2b6a160bc2ee` | `kamei14-git-v2-pydantic-2017-05-03_2026-11-16-d29fab2e` | `e50f50117d9a` |
| C | `redis/redis` | `6a5fee67583480de1fec323649f43fd000001b49` | `kamei14-git-v2-redis-2022-01-01_2026-10-30-a535fe6a` | `b416546559a9` |
| C++ | `fmtlib/fmt` | `066237840565ccb48cb192f3585f4fe634bce3c8` | `kamei14-git-v2-fmt-lang-v1-2024-01-01_2024-12-27` | `0a1efa73a36e` |
| Go | `spf13/cobra` | `adbc8813901bba65827259daa8e22ff94ec1f30e` | `kamei14-git-v2-cobra-lang-v1-2022-01-06_2024-12-28` | `20c77dcb4ec7` |

`fmt` 和 `cobra` 是本次新采集的语言元数据版本；旧描述与旧候选保留。Go 的 `gin` 备选在首批只有 1 个成熟正例，作为 blocked input 记录。

## 结果

### 提交级

| 语言 | 测试成员 / 正例 | AP | ROC-AUC | Recall@20%LOC | Popt | 结论 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Java | 435 / 17 | 0.1087 | 0.6804 | 0.1176 | 0.8475 | 探索性 |
| JavaScript | 817 / 78 | 0.1952 | 0.7057 | 0.3077 | 0.8762 | 单仓库研究 |
| TypeScript | 435 / 68 | 0.3283 | 0.7030 | 0.2647 | 0.8121 | 单仓库研究 |
| Python | 833 / 83 | 0.3155 | 0.7834 | 0.0964 | 0.7307 | 单仓库研究 |
| C | 352 / 68 | 0.5361 | 0.7489 | 0.0441 | 0.8380 | 单仓库研究 |
| C++ | 114 / 7 | 0.0967 | 0.6582 | 0.0000 | 0.5232 | 探索性 |
| Go | 26 / 1 | 0.1250 | 0.7200 | 0.0000 | 0.9040 | 不足 |

所有提交结果使用同一 `kamei14-git-v2` 14 字段、逻辑回归和仓库内时间切分口径；它们是统一基线，不是 Kamei 作者原配置复现。

### 同批提交比较

`commit-comparison.json` 在 JavaScript、TypeScript、Python、C 上并列 Kamei 本地基线、DeepJIT 本地迁移和 JITLine 本地迁移。四条语言的三者 `memberSha256`、测试记录数和测试正例数完全一致，因此 `sameMembers=true`；报告只并列，不排序、不计算综合分。

| 语言 | 方法 | AP | ROC-AUC | P@0.5 | R@0.5 | Recall@20%LOC | Popt | IFA |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | kamei | 0.5361 | 0.7489 | 0.4659 | 0.6029 | 0.0441 | 0.8380 | 0 |
| C | deepjit 迁移 | 0.4446 | 0.7174 | 0.3737 | 0.5441 | 0.1765 | 0.8358 | 0 |
| C | jitline 迁移 | 0.5221 | 0.7595 | 0.3939 | 0.5735 | 0.1324 | 0.8369 | 0 |
| JavaScript | kamei | 0.1952 | 0.7057 | 0.1505 | 0.7179 | 0.3077 | 0.8762 | 4 |
| JavaScript | deepjit 迁移 | 0.1656 | 0.5705 | 0.4286 | 0.0385 | 0.2308 | 0.8446 | 0 |
| JavaScript | jitline 迁移 | 0.1810 | 0.5935 | 0.2800 | 0.1795 | 0.2051 | 0.8618 | 0 |
| Python | kamei | 0.3155 | 0.7834 | 0.3462 | 0.4337 | 0.0964 | 0.7307 | 0 |
| Python | deepjit 迁移 | 0.2117 | 0.6053 | 0.3231 | 0.2530 | 0.2530 | 0.7348 | 0 |
| Python | jitline 迁移 | 0.3078 | 0.7666 | 0.2593 | 0.4217 | 0.1807 | 0.7250 | 0 |
| TypeScript | kamei | 0.3283 | 0.7030 | 0.2544 | 0.6324 | 0.2647 | 0.8121 | 0 |
| TypeScript | deepjit 迁移 | 0.2621 | 0.6452 | 0.2439 | 0.5882 | 0.2500 | 0.7993 | 1 |
| TypeScript | jitline 迁移 | 0.3533 | 0.7689 | 0.2824 | 0.7059 | 0.3235 | 0.8396 | 1 |

这些行不是作者协议结果：DeepJIT/JITLine 迁移使用本项目数据和本地 diff 代码训练，Kamei 是统一 14 字段基线。作者权重推理（Python OpenStack）和作者表行级结果成员不同，继续单独报告。单仓库、单 revision 结果不能声明跨项目泛化。

### 行级

- 候选由固定 revision 的完整 diff 新侧导出，保留路径、侧别、真实行号和文本。
- C 候选重算为 226,593 行，其中 44,598 条是显式归入 C 的 `.h`；旁车旧计数仍保留在 `reportedLanguageCandidates`。
- 通用结构、关键词、文件顺序和固定随机基线保存在 `line-baselines.json`，每组标为 `candidate-heuristic-baselines`、`methodOutput=false`。
- JITLine/JIT-Fine/JIT-Smart 的作者行级结果放在方法格 `authorLineMetrics`，行单位是作者表索引，`gitLine=null`；不能与真实 Git 行号候选合并排名。作者表到 Git 行号的身份映射和 Java 同批行比较另见 `docs/evidence/add-same-batch-method-comparison/`。
- 冻结 `line-model-v1` 只支持 JavaScript/TypeScript；express 未在五项指标上全部优于基线，vue-core 通过全部指标，但两个仓库都已在历史观察中使用，fresh-unseen 合格仓库为 0，LLP-07 未通过。

### 方法矩阵

35 格矩阵保存在 `method-matrix.json`，每格由 `backend/artifacts/multilang/runs/<language>/<method>/<runId>/` 的运行清单、指标和预测派生。当前 19 格有真实运行，16 格明确阻塞，0 格通过正式评价门槛；所有语言仍只有 1 个仓库，仓库数门槛全部未通过。

- Kamei：七语言提交输出，全部标为 `exploratory-run`；Go 只有 1 个测试正例，低于门槛。
- DeepJIT：作者 OpenStack 运行登记在 Python，`messageOnly=true`、`codeLevelAuthorProtocol=false`，blocker 记录代码列占位串；Java 格为 blocked，没有 Java 作者数据或本地迁移运行；JavaScript/TypeScript/C 使用本地 diff 代码迁移，标为 `migration=true`。
- JITLine：Java 使用 JIT-Defect4J 作者固定基线，Python 使用 released OpenStack 表，C++ 使用 released Qt 表；JavaScript/TypeScript/C 使用本地迁移。原 train/test/dict pickle 缺失只写在 Java 作者表变体的 blocker。
- JIT-Fine/JIT-Smart：Java 作者数据 CPU 小跑；其他语言缺 CodeBERT 微调数据或本地迁移运行，保持 blocked；50 epoch 作者协议未完成。
- 通用结构/关键词/文件顺序/随机分数只保存在 `line-baselines.json`，标为 `candidate-heuristic-baselines`、`methodOutput=false`，不再写入方法格。作者表行级结果放在方法格 `authorLineMetrics`，保留表内索引与 `gitLine=null` 原因。

`comparison.json` 明确拒绝把不同成员、不同候选总体或作者表索引拼成统一排名。

## 文件

- `languages.json`：七语言完整输入、成熟度、候选和哈希。
- `commit-evaluation.json`：提交指标、切分身份和阻塞。
- `commit-comparison.json`：同一成员上的 Kamei、DeepJIT 迁移、JITLine 迁移并列指标，不排序。
- `line-baselines.json`：完整候选启发式、文件顺序和随机基线。
- `candidate-summary.json`：按语言汇总候选行、正例、覆盖、不可覆盖和哈希，同时保留 C 的两套口径。
- `method-matrix.json`：35 格方法能力，每格引用运行标识、smokeType、门槛和材料哈希。
- `matrix.json`：同一 35 格矩阵的稳定入口别名。
- `comparison.json`：跨方法/行级可比性说明，区分方法输出、作者表索引和候选启发式。
- `line-shadow.json`：冻结行模型影子评估。
- `source-index.json`：公开来源和身份哈希。
- `environment.json`：Python、平台、Git 与关键包版本。
- `browser/`：匿名文档、算法库证据面板、混合语言 PR 工作单的桌面/窄屏截图与 JSON。
- `verification/`：最终测试和构建日志。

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

`multilang-inventory` 会重新核对 manifest、CSV 和候选哈希；`multilang-evaluate` 会为每个可用语言生成或复用 `artifacts/multilang/runs/<language>/<method>/<runId>/` 运行目录，登记已有作者运行，并重跑提交基线、候选基线和本地 adapter；相同材料与配置复用同一运行，失败运行保留在目录中。`--evidence-dir` 只导出摘要，不复制原始候选或模型。

## 下一步

1. 为七种语言各增加第二个满足门槛的固定仓库；当前七语言均只有 1 个。
2. 为 JIT-Fine/JIT-Smart 补齐本地迁移，或记录完整 50 epoch 的设备阻塞；当前只有 Java 作者数据小跑。
3. 为 C++/Go 增加可复核的本地 adapter 或明确样本不足；当前 C++ 只有 released Qt 表，Go 仍阻塞。
4. 在第二个 fresh-unseen 仓库上复核冻结行模型的 LLP-07 全指标门槛；未通过时保持研究预览。
5. 只有真实登记、发布资格和人工批准完成后，才把对应研究模型接入产品选择。

## 验证

见 `verification/README.md` 和 `冻结清单.json`。冻结清单由项目证据工具生成，校验时重新计算每个文件的 SHA-256。
