# 多语言 JITLine 与跨语言研究试用验收

本目录记录 2026-12-02 在 `feat/jitline-multilanguage-review` 上实际完成的训练、推理、真实 PR 和网页验收。所有结果来自本机运行，目录中的 JSON 是当时的原始输出；`backend/.cache` 中的权重、缓存和数据库不进入 Git。

## 交付物

| 产物 | 格式 | 清单 SHA-256 | 权重 SHA-256 | 覆盖语言 |
| --- | --- | --- | --- | --- |
| JITLine 多语言试用 | `jitline-multilanguage-trial-v1` | `be9d2e29b4cae41559db4d566020aa2b333f887192941a0662b2bc70dc9fd68e` | `e26680b620f14da9e5f1fdf24b1b801cdd30bff87d39a740e4fd3853ca85285a` | C、C++、Go、JavaScript、Python、TypeScript |
| DeepJIT 作者消息跨语言试用 | `deepjit-message-multilanguage-v1` | `0735789f5012b6b9fe989251fb0bc90cd8ad7e9edbb6a81d60c24d73909f7a46` | `c3cdd3b62aca5e73bbf889a09a96027f709a112781830f368060a25f72a7249f` | 七语言声明，实际验证 Python/JavaScript |
| DeepJIT 25 epoch 消息跨语言试用 | `deepjit-25-message-multilanguage-v1` | `51f7eb947209a44ff89a544f02e2562cb9d210aa8419e2fd4dffea6a91c3bd0f` | `59cf594cba29b57ebd87fb3b199af05f8460e8de92ccdd1f94a1eef32f5de17b` | 同上 |
| JIT-Fine 跨语言试用 | `jitfine-git-multilanguage-v1` | `5595f9655041025099c3492cb5788f59cb48f2caa51410e14590b28aed0ed8dd` | `96b99aac5a059c9969d523f6ea89f9a57749ef1582106c693221a68f5d0d9e2e` | 七语言声明，实际验证 JavaScript |
| JIT-Smart 跨语言试用 | `jitsmart-git-multilanguage-v1` | `04d2abb23103a5609cf62798e028b07dad2d441df417b8428189bcb66956d02d` | `84834b626ae6444edbfe87e55629fed6b76c245b53ef50ed5b961039869aa42d` | 七语言声明，实际验证 JavaScript |

JITLine 多语言包由本项目固定仓库重新训练，不是作者权重。四个跨语言文本包复用原 Java checkpoint，显式声明 `languages`，用于迁移试用；权重、词表或 tokenizer 缺失、摘要不匹配时加载失败，保留原错误，不替换成自研基线。

## JITLine 训练口径

- 固定输入：`backend/jit_baseline/multilanguage_registry.json` 中各语言第一个登记仓库与 revision；数据集为 `kamei14-git-v2`，切分 `temporal-70-15-15`。
- 输入代码：固定 diff 新增侧、按行规范化、行内去重后的词元文本；与在线 `added_code` 使用同一预处理。
- 特征：14 项 Git v2 字段，顺序为 `ns, nd, nf, entropy, la, ld, lt, fix, ndev, age, nuc, exp, rexp, sexp`。
- 分类器：`CountVectorizer(min_df=3, max_features=1024)` + SMOTE(`k=9`) + RandomForest(`300` 棵树，种子 42)。
- 历史推进与仓库采集一致：合并提交不进入作者经验等历史累计。

训练成员、数据哈希和逐语言测试指标写入清单 `dataset.sources` 与 `evaluation`。以下为仓库内时间测试结果；所有语言只有 1 个仓库，C++/Go 测试正例为 0，JavaScript 测试正例 19（低于 20），均为探索性，不构成正式发布证据。

| 语言 | 测试提交 / 正例 | AP | ROC-AUC | Recall@20%LOC | Popt |
| --- | ---: | ---: | ---: | ---: | ---: |
| C | 249 / 54 | 0.6047 | 0.8168 | 0.0926 | 0.8089 |
| C++ | 5 / 0 | — | — | — | — |
| Go | 10 / 0 | — | — | — | — |
| JavaScript | 118 / 19 | 0.3170 | 0.7071 | 0.1053 | 0.8313 |
| Python | 299 / 39 | 0.3558 | 0.7685 | 0.1282 | 0.7602 |
| TypeScript | 243 / 49 | 0.3665 | 0.6617 | 0.1837 | 0.7255 |

原始输出见 [training-evaluation.json](training-evaluation.json)。

## 离线/在线一致性

`verify_jitline_multilanguage_parity.py` 在每个语言各取最多 2 个测试提交，从固定仓库重新读取 diff 和历史特征，再与训练时的 CSV 指标和模型分数对照：

- 10 个提交的 14 项特征最大差异为 0，提交分最大差异为 0；
- 每个提交的最高分行都在固定源码中核对到相同文本；
- 六语言全部实际运行，C = 2 提交，C++ = 1，Go = 1，JavaScript = 2，Python = 2，TypeScript = 2。

首次对照暴露并修正了两个真实缺陷：

1. 在线 `_features` 把合并提交计入作者经验，与仓库采集口径不一致；express 同一作者差 52 次提交。修正后差异归零。
2. `_changes` 用零上下文补丁行数比对 `git log --numstat`，而两者对相邻改动本来就可能不同（express `7fcf1d7d` 为 17 vs 14），会误报 `PR_SOURCE_UNAVAILABLE`。现在只校验补丁确实包含预期改动。

原始输出见 [parity.json](parity.json)。

## 真实 PR 验收

### JavaScript：expressjs/body-parser#789（空仓库缓存）

- PR：`https://github.com/expressjs/body-parser/pull/789`
- 快照：`cf1a0e18-1ca3-5de1-a166-84745ec57680`
- base/head：`67d27df4986c068e9ee051efa94c216062c5cdb8` / `83cfaa4687aa80fae29cfce88c6c40c999f133e2`
- 模型：`JITLine · 多语言试用`，modelId `f69b9491-1d09-5806-8bdc-cccb8bf9c271`
- 运行：`531d2e87-b6da-457f-86b0-7868cf814dd3`
- 结果：4 个提交中 2 个有支持语言的代码并被评分，最高 0.36；`lib/read.js` 有 10 条可定位行，最高分行第 133 行在固定源码中核对一致。
- 耗时：冷缓存首次分析 12.64 s，数据库备份恢复后重开 0.011 s。
- 权限与复用：第二个账户分析未共享模型被 403 拒绝；重复提交复用同一 sync；停用模型、恢复数据库后旧证据仍可读取。

### Java：apache/commons-lang#1901（仓库缓存补齐）

- PR：`https://github.com/apache/commons-lang/pull/1901`
- 快照：`d0d28b63-dad9-57b4-bed4-8b3924664c6b`
- base/head：`102eeb6425493777fedd5a7176c8369f82885bf8` / `d1e4dce2d3ca33594c7e11fadc290d8bc33501ff`
- 模型：`JITLine · Java 试用`，modelId `c42dbe8e-b0a7-5004-85cf-871880ce275e`
- 运行：`63bc962a-3cc7-4f71-b1cb-315ad75de514`
- 结果：`DataSize.java` 181 条新增行全部映射到目标侧，最高分行第 97 行核对一致；原 Java 权重与输入口径未改变。
- 耗时：首次分析 10.79 s，备份恢复后重开 0.015 s。

Java PR 的 fork 冷启动曾超过 600 s：从零抓取完整历史 572.4 s，触发 `SYNC_TIMEOUT`。`fixed_repository` 现在先从平台已有仓库缓存补齐对象，再向 GitHub 取缺失部分；同一 PR 抓取降到 10.3 s，特征与 diff 4.4 s。没有仓库缓存的新仓库仍按真实网络速度抓取，首次分析可能更慢。

原始输出见 [pr-789-verification.json](pr-789-verification.json) 与 [java-1901-verification.json](java-1901-verification.json)。

## 跨语言研究试用包

`pr_text_package` 新增显式跨语言格式：DeepJIT 两个消息版、JIT-Fine、JIT-Smart 各一个包。真实提交探针：

| 包 | 提交 | 输入 | 提交分 | 覆盖 | 加载 / 推理 | 进程峰值 |
| --- | --- | --- | ---: | --- | --- | ---: |
| DeepJIT 作者消息 | pydantic `12288b15` | 提交说明 + 固定代码占位 | 0.0224 | 无行输出（消息模型） | 27.74 s / 0.065 s | 573 MB |
| DeepJIT 25 epoch | pydantic `12288b15` | 同上 | 0.1654 | 无行输出 | 4.97 s / 0.007 s | 573 MB |
| JIT-Fine | express `034165ca` | CodeBERT + 14 项专家特征 | 0.5907 | 3/5 行有注意力映射 | 6.44 s / 0.785 s | 1.98 GB |
| JIT-Smart | express `034165ca` | HAN + 14 项专家特征 | 0.5975 | 10/10 行有行分类分，无截断 | 6.30 s / 1.702 s | 2.03 GB |

四个包在 `expressjs/body-parser#789` 上完成登记、启用、共享和真实分析：DeepJIT 两个消息版各评 4 个提交（26.59 s / 12.35 s），JIT-Fine 评 2 个有代码的提交（14.51 s，覆盖 3/3 与 9/14），JIT-Smart 评 2 个提交（16.67 s，覆盖 4 与 17 行）。DeepJIT 证据中没有行列表；JIT-Fine 展示注意力；JIT-Smart 展示 HAN 行分类分，均未改写原语义。

原始输出见 [multi-trial-789-verification.json](multi-trial-789-verification.json) 与 [probes/](probes/)。

## 网页验收

用隔离数据库和 `JIT_FRONTEND_PORT=4174` 启动前后端，普通账户 `ui-reviewer` 完成：

1. 在 `#/reviews/expressjs/body-parser/789?snapshotId=cf1a0e18-...` 看到 `2/4 有分数 · 最高 0.360` 与模型名。
2. 打开 `lib/read.js` → 「行级排序」，看到 LIME 词元贡献、权重哈希、运行 ID、逐提交覆盖和不可映射原因。
3. 点击 `dd6b6b8ec226` 第 1 位的「加入审查记录」，进入该 PR 的个人工作单；草稿中的问题正文包含 `lib/read.js:133`、模型 ID、运行 ID、提交 SHA、LIME 分数、权重哈希和源码行。
4. 刷新后草稿仍在（`待处理问题 3`、`草稿已保存`）。
5. 退出并用第二账户 `ui-reviewer-b` 打开同一 PR：能看到共享模型的历史分数和行级排序入口，但没有 `ui-reviewer` 的任何草稿；个人工作单按账户隔离。

## 复跑

```powershell
$env:PYTHONPATH = 'backend'
$env:PYTHONUTF8 = '1'

# 训练与登记（目标目录必须不存在）
backend/.venv/Scripts/python.exe -m jit_baseline.author_repro.jitline_package train-local `
  .cache/jit-upgrade/multilanguage-review/artifacts/jitline-multilanguage-trial-v1 `
  javascript typescript python c cpp go

# 离线/在线一致性
backend/.venv/Scripts/python.exe backend/scripts/verify_jitline_multilanguage_parity.py `
  --package .cache/jit-upgrade/multilanguage-review/artifacts/jitline-multilanguage-trial-v1 `
  --output .cache/jit-upgrade/multilanguage-review/parity.json

# 真实 PR（--cache-dir 可共享平台仓库缓存；不传则使用隔离空缓存）
backend/.venv/Scripts/python.exe backend/scripts/verify_jitline_pr_trial.py `
  --url https://github.com/expressjs/body-parser/pull/789 `
  --work .cache/jit-upgrade/multilanguage-review/pr-789 `
  --artifact-root .cache/jit-upgrade/multilanguage-review/artifacts `
  --manifest-sha256 be9d2e29b4cae41559db4d566020aa2b333f887192941a0662b2bc70dc9fd68e `
  --key jitline-multilanguage-trial-v1 --suffix .js
```

## 测试与检查

- 后端全量：`pytest backend/tests` 为 1,231 passed、4 warnings、10 errors。10 个错误全部在 `test_repository_sync.py` 的 setup 阶段，原因是同一时段另一个 pytest 进程清理了共享 `--basetemp` 中的 `real-test-fixture`；用独立 `--basetemp` 重跑该文件为 22 passed，新增/Git 输入契约测试为 15 passed，均无代码失败。
- 前端全量：735 passed、92 个测试文件；`tsc -b` 通过；`oxlint` 只有既有 warning；补充 `PRModelLineEvidence` 的无行分原因测试后，相关 3 项测试通过。
- OpenSpec：`openspec validate add-jitline-multilanguage-review --strict` 通过。

## 当前边界

- JITLine 多语言包是六个非 Java 语言的 pooled 训练，不是作者 Java/C++ 协议复现；Java 继续使用原作者材料包。
- C++/Go 没有测试正例，JavaScript 测试正例低于 20，指标只说明链路可运行，不能据此宣布语言间的定位收益。
- 跨语言 DeepJIT/JIT-Fine/JIT-Smart 复用 Java 权重，其他语言是迁移试用；只在 JavaScript PR 上完成产品入口验证，Python 只做了 DeepJIT 和 JITLine 真实提交试跑。
- 测试路径、文档、生成文件、二进制和 `.h` 头文件不进入行候选；行分只覆盖新增侧；LIME 是局部近似，行分用于排序，不是缺陷概率。
- 正式发布、默认模型切换和 `jit-release-v1`/LLP-07 资格仍按既有门槛判断，本变更不改变默认策略。
