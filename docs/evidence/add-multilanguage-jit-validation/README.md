# 多语言 JIT 验证证据

本目录对应 OpenSpec 变更 `add-multilanguage-jit-validation`。它在 2026-11-29 记录七种语言的固定输入、成熟标签、完整候选、提交基线、行级启发式、五方法矩阵和冻结行模型影子门槛。

原始候选 JSONL、作者源码、模型权重和本地缓存不进入 Git。这里只保留可复核的脱敏摘要、哈希、指标、复跑命令和验证日志。原始候选位于被忽略的 `backend/artifacts/multilang/candidates/`，可由文末命令重新生成。

## 证据等级

| 等级 | 本次内容 | 能说明什么 |
| --- | --- | --- |
| 接口/单元测试 | 多语言映射、混合语言采集、能力 API、前端证据面板 | 契约和状态转换可运行 |
| 真实数据小跑/完整单仓库评估 | 七语言固定 revision 的成熟提交、完整候选和时间测试 | 该仓库、该 revision 的真实结果 |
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

### 行级

- 候选由固定 revision 的完整 diff 新侧导出，保留路径、侧别、真实行号和文本。
- C 候选重算为 226,593 行，其中 44,598 条是显式归入 C 的 `.h`；旁车旧计数仍保留在 `reportedLanguageCandidates`。
- 行级启发式、文件顺序与固定随机基线全部保存在 `line-baselines.json`。
- 冻结 `line-model-v1` 只支持 JavaScript/TypeScript；express 未在五项指标上全部优于基线，vue-core 通过全部指标，但合格未见仓库只有 1 个全部通过，LLP-07 未通过。

### 方法矩阵

35 格矩阵保存在 `method-matrix.json`：

- Kamei：七语言提交输出，其中 Java/C++/Go 只有探索或不足结论；不提供行级。
- DeepJIT：Java 作者权重推理；不提供行级；其他语言缺兼容词典/权重。
- JITLine：Java 作者表变体与表索引行；原 pickle 缺失；其他语言缺词袋/行标签输入。
- JIT-Fine：Java CPU 小跑与注意力行；无作者完整 50 epoch；其他语言缺 CodeBERT 迁移数据。
- JIT-Smart：Java 联合小跑与逐行输出；完整 50 epoch/跨项目矩阵未完成；其他语言阻塞。

`comparison.json` 明确拒绝把不同成员、不同候选总体或作者表索引拼成统一排名。

## 文件

- `languages.json`：七语言完整输入、成熟度、候选和哈希。
- `commit-evaluation.json`：提交指标、切分身份和阻塞。
- `line-baselines.json`：完整候选启发式、文件顺序和随机基线。
- `candidate-summary.json`：按语言汇总候选行、正例、覆盖、不可覆盖和哈希，同时保留 C 的两套口径。
- `method-matrix.json`：35 格方法能力。
- `matrix.json`：同一 35 格矩阵的稳定入口别名。
- `comparison.json`：跨方法/行级可比性说明。
- `line-shadow.json`：冻结行模型影子评估。
- `source-index.json`：公开来源和身份哈希。
- `environment.json`：Python、平台、Git 与关键包版本。
- `browser/`：匿名文档、算法库证据面板、混合语言 PR 工作单的桌面/窄屏截图与 JSON。
- `verification/`：最终测试和构建日志。

## 复跑

在 `backend` 目录执行：

```powershell
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-inventory --output artifacts\multilang\inventory.json
./.venv/Scripts/python.exe -m jit_baseline.cli multilang-evaluate --output artifacts\multilang\evaluation.json
./.venv/Scripts/python.exe -m jit_baseline.cli evaluate-line-shadow `
  --input artifacts\multilang\candidates\javascript-express.jsonl `
  --input artifacts\multilang\candidates\typescript-vue-core.jsonl `
  --output artifacts\multilang\line-shadow-evaluation.json
```

`multilang-inventory` 会重新核对 manifest、CSV 和候选哈希；`multilang-evaluate` 会重跑每个可用语言的提交基线和完整候选基线；影子命令只读取冻结模型和候选。

## 下一步

1. 为 Java、C++、Go 增加第二个满足门槛的固定仓库。
2. 完成或明确记录 JITLine 作者 pickle、JIT-Fine/JIT-Smart 50 epoch 的设备与依赖阻塞。
3. 在新仓库上看冻结行模型的 LLP-07 全指标门槛；未过时保持研究预览。
4. 只有真实登记、发布资格和人工批准完成后，才把对应研究模型接入产品选择。

## 验证

见 `verification/README.md` 和 `冻结清单.json`。冻结清单由项目证据工具生成，校验时重新计算每个文件的 SHA-256。
