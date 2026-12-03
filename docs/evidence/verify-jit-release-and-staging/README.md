# Java 外部核验与测试部署

## 外部核验协议

固定 `jitline-java-trial-v1` 的模型、LIME 清单和外部项目 Git revision。Checkstyle、Caffeine、jsoup 均未出现在 JITLine 使用的 21 个 JIT-Defect4J 训练及测试项目中。在现有仓库和同批实验分支的产品、实验记录中也未找到三者参与训练、调参、选型或观察的记录。Commons Lang 已用于训练和产品验收，单独保留其结果。Checkstyle 开始跨文件回溯后，追加规模较小的 jsoup，沿用相同窗口、模型和指标。冻结记录见 [初始协议](frozen-java.json) 和 [jsoup 协议](frozen-java-jsoup.json)。

| 仓库 | 代码许可证文件 | Revision |
| --- | --- | --- |
| Checkstyle | `LICENSE` LGPL 2.1，另有 `LICENSE.apache20` | `c489dbc26d39354aa75ee7ab62b7e9f6bc413205` |
| Caffeine | `LICENSE` Apache 2.0 | `a618bb91f12d0db43226da250ed3310779ab9622` |
| jsoup | `LICENSE` MIT | `d90d57521d931db7bf7ee464a4c0a1a9293db088` |

提交样本为 2025-01-01 至 2025-06-30 之前的成熟 Git 提交，修复观察截至 2026-07-01，成熟期 90 天。评价使用已有仓库清洗阈值。模型读取原始父链历史和真实 Git 变更，SZZ 正例及观察信息只进入事后核验。行指标采用含至少一条已观测 Java 行正例的提交，候选为其完整 Git 新侧 Java 代码行。未映射行保留且排序在已打分行之后。无标签真实 PR 的覆盖另见两条冷缓存记录。公开版本只保留聚合、摘要和 Git 身份。

## 效果资格

| 仓库 | 提交 / 正例 | AP | ROC-AUC | Recall@20%LOC | Popt | 墙钟时间 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Caffeine | 39 / 22 | 0.65066 | 0.64973 | 0.18182 | 0.87719 | 157.419 秒 |
| jsoup | 102 / 19 | 0.30036 | 0.63570 | 0.10526 | 0.73725 | 80.803 秒 |

Caffeine 的无信息 AP 为 22/39。其 ROC-AUC 低于 MRQ 的 0.65，时间顺序的 Recall@20%LOC 为 0.31818，风险密度为 0.54545。jsoup 有 19 个正例，ROC-AUC 同样低于门槛。两个仓库的 SZZ 观察均完整，原始 67 与 161 条提交中，成熟 Java 候选分别覆盖 39 与 102 个提交，候选分别为 1,827 与 4,683 行。两套 JSON 保存完整指标、同成员时间与风险密度结果、固定随机种子、原始 CSV 与成员摘要。[Caffeine 结果](caffeine-metrics.json) [jsoup 结果](jsoup-metrics.json)

| Caffeine 行排序 | 候选 / 正例 | Recall@1 / 5 / 10 | MRR | 首正例前平均行数 | 20% 行召回 |
| --- | ---: | --- | ---: | ---: | ---: |
| JITLine | 1,054 / 53 | 0.05660 / 0.22642 / 0.32075 | 0.36008 | 15.50 | 0.11321 |
| 文件顺序 | 1,054 / 53 | 0.07547 / 0.28302 / 0.43396 | 0.39493 | 15.75 | 0.28302 |
| 随机 42 | 1,054 / 53 | 0.05660 / 0.22642 / 0.37736 | 0.31534 | 43.83 | 0.20755 |
| 随机 43 | 1,054 / 53 | 0.05660 / 0.18868 / 0.33962 | 0.34339 | 15.00 | 0.24528 |
| 随机 44 | 1,054 / 53 | 0.05660 / 0.16981 / 0.37736 | 0.35090 | 23.50 | 0.16981 |

Recall@K 采用所有正例行作分母，另在机器报告保留前 K 命中的提交比例。Caffeine 有 12 个含行正例的提交，模型覆盖评估中的 1,054 行。低于 LLP-07 的样本要求，文件顺序也在多项指标上领先。当前版本适合 Java PR 试用，需继续积累有资格的外部结果。

| jsoup 行排序 | 候选 / 正例 | Recall@1 / 5 / 10 | MRR | 首正例前平均行数 | 20% 行召回 |
| --- | ---: | --- | ---: | ---: | ---: |
| JITLine | 2,743 / 64 | 0.07812 / 0.18750 / 0.26562 | 0.33494 | 38.58 | 0.25000 |
| 文件顺序 | 2,743 / 64 | 0.04688 / 0.17188 / 0.28125 | 0.28762 | 29.53 | 0.15625 |
| 随机 42 | 2,743 / 64 | 0.03125 / 0.20312 / 0.29688 | 0.25341 | 27.00 | 0.18750 |
| 随机 43 | 2,743 / 64 | 0.01562 / 0.18750 / 0.31250 | 0.23989 | 18.47 | 0.28125 |
| 随机 44 | 2,743 / 64 | 0.03125 / 0.14062 / 0.26562 | 0.20342 | 44.53 | 0.20312 |

jsoup 的 19 个含行正例提交均产生行输出。模型覆盖评价中的 2,743 行，部分预算结果仍低于结构基线和固定随机。两仓库均未通过 MRQ 或 LLP-07，现阶段可保留明确标注的试用。

### Checkstyle 的受限结果

Checkstyle 已完成运行，墙钟耗时 **7,080.507 秒**，包含采集、Git 回溯与推理。固定 Git 历史完整，SZZ 在 3,600 秒回溯预算内截断，仍有 39 个未解析区间。确认后的 Java 提交集合为 213 个提交，其中观测到 11 个正例，通用候选范围包含 9,157 行 Java 代码。

| 已观测标签上的提交诊断 | AP | ROC-AUC | Recall@20%LOC | Popt |
| --- | ---: | ---: | ---: | ---: |
| Checkstyle | 0.09135 | 0.72165 | 0.00000 | 0.56726 |

行诊断只涉及一个有可匹配正例的提交。六条候选均为正例，JITLine、文件顺序和全部固定随机种子结果相同。完整标签覆盖及最小正例量均未满足发布要求。该运行计入受限诊断，当前 MRQ 和 LLP-07 判断继续以 Caffeine 与 jsoup 的完整观察为依据。[Checkstyle 结果](checkstyle-metrics.json)

## 测试部署与回退

- Windows 本机 `https://localhost:18443` 运行解包的生产前端、Caddy `2.11.9` 和单 Uvicorn 进程。验证客户端使用隔离 Caddy 根证书，校验首页字节及 `/api/health` 和 `Secure`、`HttpOnly` 会话 Cookie。构建用 Python 3.14.2、Node 24.13.0、npm 11.6.2、Git 2.53.0.windows.1。演练结束后关闭实例。安装和复跑见 [测试站点部署](../../测试站点部署.md)。
- SQLite 46 版备份恢复后，Commons Lang #1892 相同快照、运行、HEAD 和权重的行证据逐字节一致。监听应用与报告摘要见 [HTTPS 恢复记录](https-restore.json)。
- 另对约 1.9 GB 的历史目录库演练 45 → 46 → 45。7 个项目、260 个分析任务、245 个快照、234 个 PR 分析、35 个模型及用户记录均保留。该备份无活动任务，迁移前后任务状态计数相同。恢复升级前备份时旧版 `da70d8f15de5aad37c40bbbd50ac9511de75d47e` 的 `/api/health` 返回 200。三份库的 `integrity_check` 均为 `ok`。见 [迁移与回退](migration-rollback.json)。
- VSIX `jit-commit-analysis-0.4.0.vsix` 已构建，SHA-256 `cf902c26e023e9f4c8c3ee3a3cfb637991d68dbb2065c332401df89d1a57ee13`。VSIX 供本地安装验证，打包器报告尚缺清单仓库字段和扩展许可文件。提交后宿主和 PR 导入的证据见 [VS Code 验收](../keep-pr-evidence-bound-through-review/README.md)。
- 远程站点域名、授权测试主机和独立成员账号尚未提供。本机实例覆盖生产构建、TLS、迁移和恢复，待授权环境复验真人自选 PR。

## 普通用户浏览器流程

在全新目录库和生产页面注册普通账户。「我的数据」上传 Apache Commons Lang 近期原始 CSV，导入保留 2,372/2,498 条及 97 个正例。缺标签成熟度时页面明确拒绝直接训练，提示重新从当前仓库构建。随后在页面对同一公开仓库的隔离本地 Git 副本输入固定提交 `9909a120c3fd8414f58c326c38e6c6bd384356bd` 和日期，任务 `62818fa5-b1b5-4999-aaa0-54f24d97e885` 生成了可训练数据。「用于训练」进入兼容选项，选中逻辑回归和决策树，实验 `2511c5ae-08ca-4127-8d9d-fc69c499ba29` 两项均成功。查看对比、点「登记到模型库」后，在「我的模型」读取 `e5d4d121-ff15-497a-8e27-fada6bc0eb38`，项目模型列表返回同 ID。另一个隔离账户读取实验返回 404。使用同类个人模型实际完成分支和 PR 推理见 [仓库训练](../add-registered-research-pr-trials/README.md) 和 [Commons Text #798](../keep-pr-evidence-bound-through-review/README.md)。浏览器验收见 [记录](browser-training.json)。

## 复跑

```powershell
$env:PYTHONPATH = 'backend'
backend/.venv/Scripts/python.exe backend/scripts/evaluate_external_jitline.py `
  docs/evidence/verify-jit-release-and-staging/frozen-java.json Caffeine `
  '<Caffeine 完整 Git checkout 或裸仓库>' '<已校验的 JITLine 试用包>' '<新输出目录>'
python scripts/staging_package.py verify '<测试站点 ZIP>'
backend/.venv/Scripts/python.exe scripts/verify_staging_restore.py --help
```

## 回归

- 受影响后端 `pytest` 140 项通过，覆盖 CSV 导入、固定 Git 取数、PR 快照与自动流程、CLI 报告、OpenAPI、多语言和候选指标。
- 前端 `npm.cmd test` 全量 734 项通过，生产 `npm.cmd run build` 成功。构建有既有大包及动态导入警告，jsdom 回归有 Canvas 模拟提示。
- 扩展 `npm.cmd test` 26 项通过，实际扩展宿主和 VSIX 见对应记录。OpenSpec 变更归档且主规格通过严格校验。
