# 七语言试用入口与用户研究方法训练

本目录冻结 2026-12-03 在分支 `feat/seven-language-trial-delivery` 上完成的真实运行。运行使用本机隔离 SQLite、独立模型目录和真实公开 GitHub PR；模型权重、仓库缓存、账号密码和站点数据库不进入 Git。

## 七语言 PR 验收

每个语言使用一条固定公开 PR，普通账户从 PR 入口选择模型、创建分析并读取保存结果。`model × language` 覆盖经典数值模型、JITLine、DeepJIT 作者消息版、DeepJIT 25 epoch 消息版、JIT-Fine 和 JIT-Smart。表中“行/评分”表示当前文件的行候选与有行分的行数；DeepJIT 只返回提交分，`0` 行是方法契约而不是失败。

| 语言 | PR | base / head | 经典提交分 | JITLine 行/评分 | DeepJIT 作者 / 25 | JIT-Fine 行/评分 | JIT-Smart 行/评分 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Java | [commons-lang#1901](https://github.com/apache/commons-lang/pull/1901) | `102eeb64` / `d1e4dce2` | 完成 | 181 / 181 | 0 / 0 | 164 / 21 | 181 / 181 |
| JavaScript | [body-parser#789](https://github.com/expressjs/body-parser/pull/789) | `67d27df4` / `83cfaa46` | 完成 | 19 / 10 | 0 / 0 | 17 / 12 | 21 / 21 |
| TypeScript | [vuejs/core#16546](https://github.com/vuejs/core/pull/16546) | `1810fecf` / `570f049d` | 完成 | 42 / 29 | 0 / 0 | 42 / 5 | 20 / 20 |
| Python | [pydantic 的 PR 14445](https://github.com/pydantic/pydantic/pull/14445) | `28737932` / `18d0f257` | 完成 | 1 / 0 | 0 / 0 | 1 / 1 | 1 / 1 |
| C | [redis#16400](https://github.com/redis/redis/pull/16400) | `3f8346b0` / `3a263255` | 完成 | 2 / 2 | 0 / 0 | 2 / 2 | 2 / 2 |
| C++ | [fmt#5055](https://github.com/fmtlib/fmt/pull/5055) | `50ba042c` / `842714d2` | 完成 | 2 / 2 | 0 / 0 | 2 / 2 | 4 / 4 |
| Go | [cobra#2592](https://github.com/spf13/cobra/pull/2592) | `adbc8813` / `4ae6da40` | 完成 | 12 / 10 | 0 / 0 | 11 / 4 | 19 / 19 |

- 所有 42 个方法格均为 `completed`；每格保存 `snapshotId`、`modelId`、`syncId`、`runId`、base/head、提交分和行证据。完整数据见 [matrix.json](matrix.json) 与 [acceptance-results.json](acceptance-results.json)。
- Python 的 JITLine 只覆盖 1 条新增行且该行没有词元贡献，因此行分为 0；这是该固定改动的真实结果，不补造分数。
- C 的 `cluster_legacy.h` 与 C++ 的 `printf.h` 都进入行证据；模型证据记录 `headerHint=c` / `headerHint=cpp`、`headerHintState=source-extension`。同 PR 的 `.c`/`.cpp` 文件与头文件按本次改动集判定。
- 固定快照首次读取耗时 11.6–48.4 秒；模型单次分析约 5–31 秒（JIT-Fine/JIT-Smart 在 2 GiB 内存附近）。C 的 Redis 仓库抓取较慢，但使用平台缓存后只取增量。

### 恢复、权限与重试

- [negative-paths.json](negative-paths.json) 记录 Java JITLine 对 JavaScript PR 返回 `INPUT_SCHEMA_MISMATCH`，不换模型、不伪造分数。
- 空 Git 缓存首次分析返回 `REPOSITORY_UNAVAILABLE`；同一模型显式重试后从预热仓库缓存完成 C++ 分析，`headerHint=cpp`、45 条行候选、26 条有行分，耗时 11.64 秒。
- 固定分析在数据库备份恢复后重开，证据 JSON 逐字段相同；同一模型的重试保持原 `modelId` 与 `runId`。共享模型撤销后另一账户读证据返回 403，重新共享后返回 200。[acceptance-results.json](acceptance-results.json) 的 `accessControl` 与 `restore` 保存结果。

## 用户文本数据与研究训练

普通账户从公开 Flask 仓库构建 `kamei14-git-v2` 数据，选择采集提交说明与新增代码文本：

- 构建任务 `8746399d-ead6-44a5-b28f-b10beb6bb7ab`（测试站）/ `kamei14-git-v2-flask-2022-01-11_2024-11-27`；493 条原始、473 条纳入、26 个正例；文本旁车 1,006,680 字节、493 条记录、58 条截断、228 个跳过文件，SHA-256 写入描述文件。
- 「我的训练」显示 JITLine 与 DeepJIT 消息版可用；两种方法均成功。JITLine 测试 AP 0.3646、ROC-AUC 0.8056；DeepJIT 消息版测试 AP 0.2307。验证/测试成员与时间切分保存在任务和模型清单。
- 两个模型登记为当前账户私有模型；第二账户看不到，直接分析返回 403。
- 用户模型在 [Flask#5660](https://github.com/pallets/flask/pull/5660) 上完成真实分析：JITLine 提交分 0.32，215 条行候选、120 条有行分；DeepJIT 只输出提交分 0.2218。完整结果见 [user-training.json](user-training.json)。
- 数据库备份恢复后模型仍可加载、旧行证据相同；使用从 `4bad1ae` 构建的最终测试包重启后，对新的跨仓库 PR [pydantic 的 PR 14445](https://github.com/pydantic/pydantic/pull/14445) 重新完成一次分析（提交分 0.0433，1 条行候选，该新增行没有词元贡献）。

测试站流程见 [staging-user-flow.json](staging-user-flow.json) 与 [staging-restart.json](staging-restart.json)；账号密码未进入证据。

## 普通用户浏览器旅程

在 4174 生产预览代理到 18860 隔离后端（HTTPS 18861 已单独验证）上用新注册的普通账户完成：

1. 登录后从项目列表打开 `pallets/flask`，进入 PR 审查，对 `#5918` 选择「JITLine · 多语言试用」并开始分析；列表显示分析完成、最高 0.51、1 条有分数。
2. 打开 PR 只读详情，选择提交 `a82e942870b6`，打开 `src/flask/app.py` 的「行级排序」；面板显示模型、权重哈希、运行 ID、12/12 行可定位、提交覆盖 11/42 行，并列出目标侧行号与「无词元贡献」原因。
3. 点击「加入审查记录」创建个人工作单；页面显示待处理问题 3、草稿已保存；刷新后相同 URL 仍显示该草稿。
4. 另一 PR `#5660` 的同一模型在 `src/flask/sansio/sessions.py` 显示 215/215 行可定位，但该提交所有词的 LIME 正贡献为 0；页面仍展示词元表和目标行，不伪造正分。

结果见 [browser.json](browser.json) 与 [browser-flask-5918.png](browser-flask-5918.png)。

## CLI 与 VS Code

从测试站网页下载同一固定分析的 CLI 分析包和 VS Code 报告：

- CLI `pr-check-report` 生成的 JSON 与网页导出具有相同 `modelId`、`runId`、headSha 和提交分 0.32；Markdown 报告包含“已保存的模型行级排序”和 128 条可定位行。见 [cli-report.json](cli-report.json)。
- 报告身份、覆盖和模型证据摘要见 [report-identity.json](report-identity.json)。
- 在真实 VS Code 扩展宿主（`Code.exe`，隔离用户与扩展目录）导入报告：1/1 提交有分、128 条候选、128 条诊断；点击候选跳到 `src/flask/sansio/sessions.py:1`；编辑文件后 JIT 诊断撤下；切换 HEAD 后报告标为 `stale` 且不定位。[vscode-host.json](vscode-host.json) 为宿主写出的标记文件。

## 复跑

七语言验收（需要已准备好的试用包目录和本机缓存）：

```powershell
$env:PYTHONPATH = 'backend'
backend/.venv/Scripts/python.exe backend/scripts/verify_seven_language_trials.py
```

用户训练与恢复：

```powershell
backend/.venv/Scripts/python.exe backend/scripts/verify_user_research_training.py
```

测试站包从固定提交构建：

```powershell
python scripts/staging_package.py pack .cache/jit-upgrade/round7/jit-staging.zip
python scripts/staging_package.py verify .cache/jit-upgrade/round7/jit-staging.zip
```

测试站 HTTPS 使用 [测试站点部署](../../测试站点部署.md) 的 Caddy 拓扑；本机验收端口为 18860/18861，证书为 Caddy 本地 CA。流程脚本为 `backend/scripts/verify_staging_user_flow.py`，恢复与跨仓库复跑脚本为 `backend/scripts/verify_staging_restart.py`。

## 明确限制

- 七语言结果使用单仓库固定 PR 和试用权重，不是跨项目效果评价，也不是正式发布资格。
- C++/Go 的空缓存首次抓取依赖网络；本目录记录的是失败后重试成功的真实路径，不承诺所有网络条件下都能在固定时间内抓取。
- 用户文本数据只有提交说明和有界新增代码；没有逐行标签，因此 JIT-Fine/JIT-Smart 与 DeepJIT 代码版仍不能由普通账户在线训练。
- 用户训练模型只在当前账户私有；未由管理员开放前不会出现在其他账户或默认模型。
