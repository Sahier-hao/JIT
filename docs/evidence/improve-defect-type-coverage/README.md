# 缺陷类型 v2、开发验证与独立盲测证据

变更：`improve-defect-type-coverage` 的后续修正 `correct-defect-type-rules-and-blind-validation`（默认规则 `defect-type-rules-v1` 冻结；`defect-type-rules-v2` 显式选择）。

结论摘要：

- 无 `JIT_GITHUB_TOKEN`，Q1 第 1 项（带 token 重采）未执行，也未取用其他凭据。
- Commons CLI 固定 revision `620582c3e8a5d8545651f283cdbde49bd75176d8` 复现 90 个修复提交，v1 分类 12、未分类 78。
- v2 一致性词条已收窄为只匹配直接修饰行为/字段/值/结果等对象的形式；`Keep documentation formatting consistent`、`Improve consistency of Javadoc` 不再命中，真实行为一致性缺陷仍命中且信号词与原文一致。
- 新采集默认写 `defect-type-rules-v1`；只有显式 `--defect-type-rule defect-type-rules-v2` 或批处理清单 `defectTypeRule` 才写 v2。
- 评估报告区分规则声明与已核验来源：旧 CSV 兼容读取，`--rule` 单独只算声明；新抽样 CSV 带 `rule` 列；已知冲突拒绝评估。
- 原 36 条因剔除 `bug` 候选时已被观察并参与规则选择，改称开发验证集；历史划分、旧对照与候选审计保留在 `history/`。
- 独立盲测在规则冻结提交后，从另一个未见过的公开仓库固定 revision 与固定成员一次性运行，结果见第 7 节。
- 人工标注 CSV 仍为空，未修改；不计算也不声称准确率。

## 1. Token 阻塞

检查当前进程环境，没有可用的 GitHub 凭据：

```text
$ python -c "import os; print({k: bool(os.environ.get(k)) for k in ('JIT_GITHUB_TOKEN','GITHUB_TOKEN','GH_TOKEN')})"
{'JIT_GITHUB_TOKEN': False, 'GITHUB_TOKEN': False, 'GH_TOKEN': False}
```

因此没有执行 Q1 第 1 项，也没有用其他环境凭据代替。下面的采集与盲测都在无 token、issue 元数据不可用的情况下完成；类型只来自修复提交说明。

## 2. 固定数据复现

```bash
unset JIT_GITHUB_TOKEN GITHUB_TOKEN GH_TOKEN
JIT_REPO_CACHE_DIR=<temp>/repo-cache python -m jit_baseline.cli collect-repository \
  --repo https://github.com/apache/commons-cli.git \
  --since 2010-01-01 --until 2024-12-31 \
  --revision 620582c3e8a5d8545651f283cdbde49bd75176d8 \
  --output <temp>/commons-cli.csv --register --root <temp>/datasets --szz full
```

真实结果（默认规则 `defect-type-rules-v1`）：

| 项目 | 数值 |
| --- | ---: |
| 窗口内提交 | 1,207 |
| 采集记录 | 1,201 |
| 数据集记录 | 1,141 |
| 修复提交 | 90 |
| 正例 | 66 |
| 证据对 | 99 |
| 未解析区间 | 0 |
| 预算截断 | 否 |

v1 类型分布（90 个修复提交）：配置 4、程序异常 3、网络 1、权限/弃用 1、测试代码 3、未分类 78；置信档 `low` 12、`none` 78；issue 元数据 `unavailable` 90。与 P1 证据一致。

## 3. v2 规则修正与其余新增词条审查

主控实测 v2 对 `Keep documentation formatting consistent` 和 `Improve consistency of Javadoc` 均误判程序异常，且信号词写成 `inconsistent`。原因是追加词条 `(?:in)?consisten(?:cy|t)` 允许裸 `consistent`/`consistency`/`inconsistent` 任意匹配；同时 `does not display`、`GitHub Actions` 的信号词与单数命中形式不一致。

修正后的实际输出（`rule=defect-type-rules-v2`）：

```text
$ python -c "from jit_baseline.ml import defect_types as d; ..."  # 对下列标题逐条 classify_text
unclassified [] | Keep documentation formatting consistent
unclassified [] | Improve consistency of Javadoc
unclassified [] | Ensure consistent formatting of values
unclassified [] | Inconsistent date format in changes report
program-anomaly [('commit-message', 'consistency', 'consistency of the fields')] | Ensure the consistency of the fields initial values in OptionBuilder
program-anomaly [('commit-message', 'inconsistent', 'inconsistent behaviour')] | Inconsistent behaviour in key/value pairs
program-anomaly [('commit-message', "doesn't display", "doesn't display")] | CLI-266: HelpFormatter.setOptionComparator(null) doesn't display the values in inserted order.
configuration [('commit-message', 'pom.xml', 'pom.xml')] | pom.xml: use commons.findbugs.version as maven-findbugs-plugin version
configuration [('commit-message', 'GitHub Action', 'github action')] | Fix GitHub action for Java 15-ea.
configuration [('commit-message', 'GitHub Actions', 'github actions')] | Pin GitHub Actions versions
```

其余追加词条审查：

| 词条 | 处理 | 依据与反例 |
| --- | --- | --- |
| `consistent` / `consistency` / `inconsistent` / `inconsistency` | 保留但限定对象为行为、字段、值、结果、输出、返回或状态（可选 `of the`），按词形拆分 | 真实正例 CLI-186 `consistency of the fields`、`Inconsistent behaviour`；文档反例 `Keep documentation formatting consistent`、`Improve consistency of Javadoc`；`Inconsistent date format in changes report` 也不命中 |
| `does not display` / `doesn't display` / `not displayed` | 拆成三条独立词条 | 真实正例 CLI-266 `doesn't display`；信号词与命中原文一致 |
| `pom.xml` | 保留 | 真实正例 Maven 插件版本配置；未发现文档反例 |
| `GitHub Actions` / `GitHub Action` | 拆成复数与单数两条 | 真实正例 `Fix GitHub action for Java 15-ea.` 与 `Pin GitHub Actions versions`；信号词与命中原文一致 |

通用词 `bug` 仍不加入：原 36 条开发验证集中会命中 SpotBugs 工具输出与 `bug fix release` 发布准备，见 `history/holdout-candidate-bug.json`。

## 4. 默认 v1 与显式 v2

规则常量 `defect_types.RULE` 恢复为 `defect-type-rules-v1`。`classify_text`/`classify_fix` 默认 v1；`collect`、`collect_repository`、`label_repository` 增加 `defect_type_rule` 参数并默认 v1；CLI `collect-repository --defect-type-rule defect-type-rules-v2` 与批处理清单 `defectTypeRule` 提供显式 v2 入口。未获独立盲测收益证据前不自动切换。

一次性目录小型仓库实测（同一提交，只改规则参数）：

```text
default defect-type-rules-v1 <sidecar> record rule: defect-type-rules-v1 primary: program-anomaly
v2flag  defect-type-rules-v2 <sidecar> record rule: defect-type-rules-v2 primary: program-anomaly
```

测试 `test_collection_defaults_to_v1_and_v2_is_explicit` 覆盖默认 v1 旁车、显式 v2 旁车与非法规则拒绝。

## 5. 评估规则来源核验

- `defect-type-sample` 输出新增 `rule` 列（旧 4 列顺序不变）：

  ```text
  $ python -m jit_baseline.cli defect-type-sample <commons-cli manifest> --limit 5 --output <temp>/sample.csv
  sha,title,ruleResult,manualType,rule
  81cf67387da844052aaa4c6feb4c8b290308e0eb,Fix NPE in DefaultParser.isLongOption(String) seen in the wild.,程序异常（低）；全部命中：程序异常,,defect-type-rules-v1
  ```

- 评估读取可选 `rule`/`ruleVersion` 列：全部行一致时报告顶层 `rule` 为已核验版本；旧 CSV 没有 `rule` 列时兼容读取，但 `--rule` 只记作声明：

  ```json
  {
    "format": "defect-type-evaluation-v1",
    "rule": null,
    "ruleProvenance": {
      "status": "declared",
      "verified": false,
      "verifiedRule": null,
      "declaredRule": "defect-type-rules-v2",
      "csvRule": null,
      "source": "cli-declaration",
      "note": "标注 CSV 没有 rule 列；--rule 只是命令行声明，未核验规则预测来源，旧 CSV 兼容读取时不把声明当作已核验标签。"
    },
    "sample": {"total": 60, "annotated": 0, "unannotated": 60},
    "available": false,
    "reason": "no-manual-annotations",
    "accuracy": null
  }
  ```

- 已知冲突拒绝（对新抽样 CSV 传冲突 `--rule`）：

  ```text
  $ python -m jit_baseline.cli defect-type-evaluate <sample-with-v1-rule.csv> --rule defect-type-rules-v2
  {"error": "DATA_INVALID", "message": "标注 CSV 声明的规则 defect-type-rules-v1 与 --rule 声明 defect-type-rules-v2 冲突"}
  ```

- 实际空标注评估见 [annotation-evaluation-empty.json](annotation-evaluation-empty.json)：顶层 `rule` 为 `null`，`ruleProvenance.status` 为 `declared`、`declaredRule` 为 `defect-type-rules-v1`，样本 60、已标注 0、准确率为空、未分类占比 48/60（0.8）。人工标注 CSV 没有被填写或改写。

## 6. 开发验证集（原 36 条）与历史审计

原划分在初始 v2 调整前冻结（原提交 `a034ee17`），但在剔除 `bug` 候选时观察过该 36 条的候选命中并据此决定最终 v2（`history/holdout-candidate-bug.json`）。因此该集合已参与规则选择，必须改称开发验证集，不能作为独立留出集或泛化收益证据。

- 历史审计原样保留在 [history/](history/)：`holdout-split.json`、`holdout-comparison.json`（旧 v2 规则）、`holdout-candidate-bug.json`。读取校验兼容历史 `defect-type-holdout-v1` 格式，测试覆盖。
- 新生成的 [dev-validation-split.json](dev-validation-split.json) 使用格式 `defect-type-dev-validation-v1`（`role: development-validation`，`dev` 54 / `validation` 36，seed `20261214`，比例 0.4）；与历史划分逐条比对 54/36 成员完全一致。
- [dev-validation-comparison.json](dev-validation-comparison.json) 在修正后的 v2 下重放开发验证集 36 条：

  | 规则 | 已分类 | 未分类 | 未分类占比 |
  | --- | ---: | ---: | ---: |
  | v1 | 5 | 31 | 86.1% |
  | v2 | 5 | 31 | 86.1% |

  v1 重放 36/36 与冻结记录一致；v1→v2 迁移 36 条全部不变。报告 `datasetRole` 为 `development-validation`，`notes` 明确该集合不是独立留出集、不能作为泛化收益证据。

## 7. 独立盲测对照

规则冻结提交：`19259eba`（`fix(defect-types): 收窄 v2 规则并区分评估来源与开发验证`）；此后 `backend/jit_baseline/ml/defect_types.py` 未再改动，盲测前后规则一致。

### 7.1 首轮样本污染审计（不计入独立证据）

首轮在 `apache/commons-text` 固定 revision `9430a2848a2593ee3bce32750305c28c549cabf8`、窗口 `2019-01-01` 至 `2024-12-10T11:59:58Z` 采集 v1 样本（82 个修复提交），样本冻结提交 `ef31bd32` 后运行一次对照：v1 17 已分类 / 65 未分类，v2 18 / 64，唯一新增分类是 `65955b9a` `Fix GitHub action for Java 15-ea.`（配置）。随后核对发现该仓库与原始 90 条有 13 条规范化提交说明重复，其中就包括这条与开发集 `fd519700` 完全相同的说明；按任务要求排除原 90 条和重复，首轮样本不合格，不能作为独立证据或 v2 收益。产物保留在 [history/commons-text-pilot-blind-sample.json](history/commons-text-pilot-blind-sample.json) 与 [history/commons-text-pilot-blind-comparison.json](history/commons-text-pilot-blind-comparison.json)。

随后只修正盲测样本工具（规则文件未改）：`normalize_subject` 规范化大小写、空白与句末句点；`defect-type-blind-sample` 新增 `--exclude-subjects-manifest`，并排除样本内重复提交说明；单元测试覆盖。

### 7.2 最终盲测样本与单次对照

另行选择未见过的公开仓库 `apache/commons-csv`，固定 revision `e14ef86d34211f9d1b9b6040c5f6dbafc93ba907`（标签 `rel/commons-csv-1.14.1`），窗口 `2019-01-01` 至 `2025-07-29T12:39:37Z`，无 token 在一次性目录采集 1,401 条记录、68 个修复提交，类型旁车 68 条全部为 `defect-type-rules-v1`。

```bash
python -m jit_baseline.cli defect-type-blind-sample <temp>/datasets/commons-csv/commons-csv-2019-02-09_2025-07-27.json \
  --exclude-split docs/evidence/improve-defect-type-coverage/history/holdout-split.json \
  --exclude-subjects-manifest <temp>/datasets/kamei14-git-v2-commons-cli/kamei14-git-v2-commons-cli-2010-03-08_2024-12-27.json \
  --output docs/evidence/improve-defect-type-coverage/blind-sample.json
python -m jit_baseline.cli defect-type-blind-compare docs/evidence/improve-defect-type-coverage/blind-sample.json \
  --repo <commons-csv bare repo> --output docs/evidence/improve-defect-type-coverage/blind-comparison.json
```

样本在提交 `0905e382` 冻结（`blind-sample.json`，SHA-256 `f80b0c30be4c1d667ee4f986f5d6a6f07acd4cf46ccc74cd1281ec6494de757e`）；冻结后才运行对照，运行后未改动规则。

`--exclude-subjects-manifest` 的文件名（`Path.name`）会写入样本的 `exclusions.excludedSubjectSource` 字段，因此该参数在本地使用的文件名会影响样本文件及其哈希，但不影响成员集合、排除计数和对照指标：

- 完整文件名 `kamei14-git-v2-commons-cli-2010-03-08_2024-12-27.json` 复跑时，`blind-sample.json` 与已提交文件字节一致（SHA-256 `f80b0c30be4c1d667ee4f986f5d6a6f07acd4cf46ccc74cd1281ec6494de757e`），`blind-comparison.json` 也与已提交文件一致（SHA-256 `c6e3052a113863345ca783986ecfc3a0615a767cd68740cc666289508cf807a3`）。
- 把同一份 Commons CLI 描述文件复制为简短名 `commons-cli.json` 再复跑时，只有 `exclusions.excludedSubjectSource` 从完整文件名变成 `commons-cli.json`，样本 SHA-256 变为 `8ea98b1a8aedf7dee31cc95da70e4dd39adea28ffa8c25f7cce3a8606505fb3d`；对照报告的 `source.exclusions.excludedSubjectSource` 与 `source.sampleSha256` 随样本字段变化，其余完全相同：成员 52、排除计数 90/79/0/12/4/0、v1 与 v2 均 20 已分类 / 32 未分类、v1→v2 新增/改判/转未分类 0/0/0、`changes` 为空、v1 重放 52/52。即使用简短名时成员和指标完全一致；需要复现冻结样本哈希或逐字节比对时保留完整文件名。

| 项目 | 数值 |
| --- | ---: |
| 盲测成员 | 52 |
| 排除历史 SHA 列表 | 90（匹配 0） |
| 排除历史提交说明（规范化唯一） | 79（匹配 12） |
| 样本内重复提交说明 | 4 |
| 重复 SHA | 0 |
| v1 已分类 / 未分类 | 20 / 32（61.5%） |
| v2 已分类 / 未分类 | 20 / 32（61.5%） |
| v1→v2 新增分类 / 改判 / 转未分类 | 0 / 0 / 0 |
| v1 重放一致 | 52/52 |

- v1 分类分布：测试代码 11、数据库 3、网络 2、配置 2、程序异常 1、权限/弃用 1、未分类 32；v2 分布相同，`changes` 为空。
- 报告 `source.sampleSha256` 与冻结样本一致，`datasetRole` 为 `blind-sample`，`annotations` 为 `null`，没有伪造人工标注。
- 结论：修正后的 v2 在这个干净盲测样本上没有新增覆盖，也没有产生改判或转未分类；没有独立收益证据支持把默认规则切到 v2，因此默认保持 `defect-type-rules-v1`，v2 显式可选。该样本 52 条且无人工标注，不能给出准确率，也不能代表所有仓库。

文件：[blind-sample.json](blind-sample.json)、[blind-comparison.json](blind-comparison.json)。

## 8. 验证命令与结果

### 后端

```bash
cd backend
python -m pytest tests/test_defect_types.py tests/test_defect_type_evaluation.py \
  tests/test_batch_collection.py tests/test_szz.py tests/test_szz_full.py \
  tests/test_szz_flow.py tests/test_szz_budget.py tests/test_szz_evidence_order.py \
  tests/test_collect.py tests/test_review_suggestions.py -q --basetemp=<temp>
python -m ruff check jit_baseline/ml/defect_types.py \
  jit_baseline/ml/defect_type_evaluation.py jit_baseline/ml/defect_type_validation.py \
  jit_baseline/ml/defect_type_blind.py jit_baseline/ml/szz.py jit_baseline/ml/collect.py \
  jit_baseline/ml/batch_collection.py tests/test_defect_types.py \
  tests/test_defect_type_evaluation.py
```

结果：

- 上述后端相关套件：`140 passed`（盲测工具去重修正后重跑）。
- 改动文件 `ruff check`：`All checks passed!`。
- `cli.py` 的 ruff 错误数与改动前基线一致（14 条：13 条既有 I001 与 1 条既有 F823；E501 12 条与基线一致），没有新增 lint 问题。

### 前端

```bash
cd frontend
npx tsc --noEmit -p tsconfig.json
npm test -- --reporter=dot --maxWorkers=2
```

结果：类型检查通过；完整 vitest 套件 `107 passed (107)` 个测试文件、`827 passed (827)` 个测试（668.91s）；`npm run lint` 0 error（仅既有 warning）。

### 浏览器界面证据（SzzFlowPanel 规则版本与 CSV 列记录）

在独立端口 `18875`（前端）与 `18874`（后端）、一次性目录库与夹具上运行，不改正式库或已登记数据；命令中的 Python 指向带 PyTorch 的后端虚拟环境：

```bash
cd frontend
JIT_PYTHON=<backend python> JIT_FRONTEND_PORT=18875 JIT_SERVICE_PORT=18874 \
  npx playwright test --project=issues-acceptance e2e/szz-acceptance.spec.ts --reporter=line
```

真实结果：`4 passed (3.2m)`，覆盖：

1. 项目分析数据集对话框：SZZ 流程、证据分页与真实规则版本头部（夹具 `e2e-repo` 显示 `defect-type-rules-v1 · 修复提交 3 · 已分类 0 · 未分类 3`，与 `/dataset/szz` 返回的 `defectTypes.rule`、`total`、`classified`、`unclassified` 一致）。
2. 仓库缺陷类型（夹具 `e2e-defect-types-repo`，4 个修复提交：程序异常 1、性能 1、网络 1、未分类 1）：头部显示 `defect-type-rules-v1 · 修复提交 4 · 已分类 3 · 未分类 1`；筛选「程序异常」后只剩 `fix: NullPointerException in parser`，筛选「安全」显示空状态；关闭对话框再重新打开后恢复全部 4 条记录。
3. CSV 导入（通过「我的数据 → 导入数据集」上传带 `defect_type` 列的 `kamei14-git-v2` CSV，4 行：程序异常 2、安全 1、未分类 1）：导入任务完成后打开详情，缺陷类型头部显示 `CSV 列记录 4 · 已分类 3 · 未分类 1`，不显示 `defect-type-rules-*` 版本，也不渲染修复提交类型记录；筛选「程序异常」后离开并重新打开详情恢复「全部类型」。
4. 正例提交详情的缺陷类型与后续修复证据。

截图（Playwright 真实界面，仅测试数据；不含密钥、Cookie、私有仓库数据、数据库行或本机绝对路径）：

**仓库修复提交**

记录来源与真实规则版本：

![仓库修复提交显示真实规则版本](ui/repository-rule-version.png)

筛选「程序异常」后只保留 1 条修复提交：

![仓库缺陷类型筛选为程序异常](ui/repository-filtered-program-anomaly.png)

关闭后重新打开恢复全部类型（与默认视图一致）：

![仓库重新打开恢复全部类型](ui/repository-reopened-all-types.png)

**CSV 导入**

导入后显示 `CSV 列记录`，不显示规则版本：

![CSV 导入显示 CSV 列记录](ui/csv-import-column-records.png)

筛选「程序异常」：

![CSV 数据集筛选程序异常](ui/csv-filtered-program-anomaly.png)

重新打开恢复全部类型（与默认视图一致）：

![CSV 数据集重新打开恢复全部类型](ui/csv-reopened-all-types.png)

## 9. 边界与后续

- 不修改正式目录库、已登记数据集、模型或人工标注 CSV；所有采集、划分与盲测使用一次性目录。
- 不写入任何 GitHub token；带 token 重采仍是阻塞项。
- 人工标注完成前不提供准确率；开发验证集与盲测只能报告覆盖率、分布与规则一致性。
- 后续：组员填写 `annotation-sample.csv`；提供 token 后按 Q1 第 1 项重采同一 revision；如继续调整 v2 规则，必须重新冻结新的独立样本，不能复用本次盲测或开发验证集。

### CSV 状态提示复测

CSV 数据没有可还原的 SZZ 流程时，缺失原因只在状态栏显示一次。组件测试检查文本数量，浏览器测试要求提示唯一且可见。上方三张 CSV 截图已更新为本轮结果。

2026-12-15 在 frontend 目录执行，测试服务使用独立端口 18975 和 18974，后端使用项目虚拟环境。

- `npm run test -- SzzFlowPanel` 通过 6 项。
- `npm run typecheck` 通过，三个改动文件的 oxlint 无错误，保留已有的 React 警告。
- `npx playwright test --project=issues-acceptance e2e/szz-acceptance.spec.ts --reporter=line` 通过 4 项，耗时 4.7 分钟。
