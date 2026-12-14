# 缺陷类型 v2 与冻结留出集证据

变更：`improve-defect-type-coverage`（规则 `defect-type-rules-v2`，v1 冻结保留）。

结论摘要：

- 无 `JIT_GITHUB_TOKEN`，Q1 第 1 项（带 token 重采）未执行，也未取用其他凭据。
- 在固定 revision 上复现 v1 基线：90 个修复提交，12 已分类、78 未分类。
- 分析开发集前先冻结留出集：90 个提交中 54 开发、36 留出，seed `20261214`，冻结提交 `a034ee17`。
- v2 只对 v1 未分类文本追加 2 个类型下的 4 组高精度词条；开发集新增命中 4 条。
- 冻结留出集上 v2 与 v1 分布相同（5 已分类、31 未分类），v1 重放 36/36 一致。**本变更不声称 v2 提升准确率或总体覆盖率。**
- 人工标注仍为空；评估脚本已就绪，标注完成后可直接计算准确率。

## 1. Token 阻塞

检查当前进程环境，没有可用的 GitHub 凭据：

```text
$ python -c "import os; print({k: bool(os.environ.get(k)) for k in ('JIT_GITHUB_TOKEN','GITHUB_TOKEN','GH_TOKEN')})"
{'JIT_GITHUB_TOKEN': False, 'GITHUB_TOKEN': False, 'GH_TOKEN': False}
```

因此没有执行 Q1 第 1 项，也没有用其他环境凭据代替。下面的采集全部在无 token、issue 元数据不可用的情况下完成；类型只来自修复提交说明。

## 2. 固定数据复现

```bash
unset JIT_GITHUB_TOKEN GITHUB_TOKEN GH_TOKEN
JIT_REPO_CACHE_DIR=<temp>/repo-cache python -m jit_baseline.cli collect-repository \
  --repo https://github.com/apache/commons-cli.git \
  --since 2010-01-01 --until 2024-12-31 \
  --revision 620582c3e8a5d8545651f283cdbde49bd75176d8 \
  --output <temp>/commons-cli.csv --register --root <temp>/datasets --szz full
```

真实结果：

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

## 3. 先冻结留出集

在任何 v2 关键词调整之前生成并提交 `holdout-split.json`（提交 `a034ee17`）：

```bash
python -m jit_baseline.cli defect-type-split \
  <temp>/datasets/commons-cli/commons-cli-2010-03-08_2024-12-27.json \
  --output docs/evidence/improve-defect-type-coverage/holdout-split.json
```

```text
population 90  dev 54  holdout 36
dev:     unclassified 47, configuration 3, program-anomaly 2,
         permission-deprecation 1, test-code 1
holdout: unclassified 31, test-code 2, program-anomaly 1,
         network 1, configuration 1
```

划分按「v1 主类型是否未分类」分层，层内按 `sha256('<seed>:<sha>')` 升序抽取 40%。开发集分析只读取 54 个开发提交；规则调整期间没有读取留出提交说明。

文件：[holdout-split.json](holdout-split.json)

## 4. 开发集未分类分析

47 个开发集未分类提交按说明文本归类（启发式，仅用于找共性，不是人工标注）：

| 类别 | 数量 | 示例 |
| --- | ---: | --- |
| Javadoc / 拼写 / 链接 / 徽章等文档维护 | 17 | `JavaDoc fixes`、`Fix typos`、`Fix link to the user mailing list` |
| 文档 + 构建/风格混合 | 3 | `Complete javadoc, fix typos, fix findbugs warning` |
| Checkstyle / PMD / raw types / 编译警告等构建与风格 | 12 | `Fix PMD UnnecessaryFullyQualifiedName issues`、`Fix some obvious raw types` |
| 构建与功能混合 | 1 | `Fix cli for multi-module profile` |
| 有文本的功能/配置缺陷 | 6 | `doesn't display the values`、`consistency of the fields initial values`、`pom.xml ... version` |
| 只有 issue 编号，无可用文本 | 2 | `closes #14, closes #16`、`fix for CLI-325 (#237)` |
| 其他（API 增强、混入 javadoc/catch 等） | 6 | `CommandLine.getXXX ... should accept an Option` |

结论：47 条中有 33 条（约 70%）是文档、构建和代码风格维护，不属于 Catolino 9 类体系；不应为了覆盖率强行归类。另有 2 条只有 issue 编号，需要 token 获取 issue 标题后才有分类依据；6 条为 API 增强或其他非缺陷改动，也保留未分类。

### 4.1 v2 追加词条（开发集命中 4 条）

| 类型 | 追加关键词 | 开发集命中 |
| --- | --- | --- |
| 程序异常 | `does not display`, `doesn't display`, `not displayed` | `afc13c44` CLI-266 值不按插入顺序显示 |
| 程序异常 | `consistency`, `consistent`, `inconsistency`, `inconsistent` | `4381ba54` 字段初值一致性（CLI-186） |
| 配置 | `pom.xml` | `2392ae8a` Maven 插件版本配置 |
| 配置 | `GitHub Actions` | `fd519700` 更新 CI 工作流 |

这 4 个词条在开发集中都没有命中 v1 已分类提交，属于补充而不是改判。

### 4.2 被拒绝的候选

- `bug` / `bugs`：开发集有 1 条命中（`324b7f90`），但在 issue 标签层会覆盖标题里的具体类型；在留出集上还会命中 SpotBugs 工具输出和 `bug fix release` 发布准备。见第 6 节候选审计。
- Javadoc、拼写、Checkstyle、PMD、raw types、编译警告、GHA 徽章：维护性改动，不属于 9 类体系，不追加。
- `maven`：会命中 `Fix Maven Central badge version` 这类文档改动，不追加。
- `xml`：会同时命中 `pom.xml` 和单独的 `Fix XML`，后者语义不明，不追加。
- `action`：会同时命中功能缺陷和 GitHub Actions 配置，无法区分，不追加。
- 日期值、`action type` 等短语：开发集证据只有单条且语义过窄，不追加。

## 5. 版本保留

- `KEYWORDS_V1` 冻结；`KEYWORDS_V2` 只在 v1 之后追加，测试断言 v1 是 v2 的前缀。
- 分类时先按 v1 判定：v1 已命中的文本保持原主类型、全部命中类型、信号与置信档；只有 v1 未分类时才应用 v2 追加词条。测试覆盖 `window does not display` 与 issue 标签升级两个反例。
- 每条类型记录保存 `rule`；摘要、流程展示和抽样命令优先读取记录自身版本。
- 旧 v1 旁车、清单和界面保持 `defect-type-rules-v1`，不因默认版本升级而重算。回归测试 `test_old_v1_sidecar_displays_its_own_rule` 覆盖。
- 新采集写 `defect-type-rules-v2`。在一次性目录用同一固定 revision 重采 `2020-01-01` 至 `2024-12-31` 窗口，旁车 36 条记录全部为 `defect-type-rules-v2`。
- 用 v1 清单重跑 `defect-type-split`，生成的划分与冻结文件逐字段一致；`defect-type-sample` 对旧 v1 清单报告 `"rule": "defect-type-rules-v1"`。
- CSV 导入的界面来源显示「CSV 列记录」，不把体系规则版本当成一次分类器运行；`SzzFlowPanel` 单测覆盖该文案。
- 没有数据库迁移，正式目录库、已登记数据集和模型均未修改。

## 6. 冻结留出集对照

```bash
python -m jit_baseline.cli defect-type-compare \
  docs/evidence/improve-defect-type-coverage/holdout-split.json \
  --repo <temp-commons-cli-bare-clone> \
  --output docs/evidence/improve-defect-type-coverage/holdout-comparison.json
```

真实结果（36 条留出提交）：

| 规则 | 已分类 | 未分类 | 未分类占比 |
| --- | ---: | ---: | ---: |
| v1 | 5 | 31 | 86.1% |
| v2 | 5 | 31 | 86.1% |

- v1 同输入重放与冻结分布一致：5 已分类、31 未分类。
- v1→v2 迁移：36 条全部保持不变，新增分类 0、改判 0、v2 新增未分类 0。
- v1 重放核对：36/36 与冻结记录一致；不一致时对比命令会拒绝对比，避免把 issue 信号缺失误归因为 v2。
- 结论：v2 的 4 个开发集词条没有在该留出样本复现；**不能据此宣称 v2 提升了总体覆盖率或准确率**。

### 6.1 候选 `bug` 的留出审计

保存的候选报告：[holdout-candidate-bug.json](holdout-candidate-bug.json)。该报告是历史审计快照：生成时临时在 v2 追加了 `bug` 词条，当前代码不包含该词条，因此不能用当前 CLI 直接重放；最终 v2 不含 `bug`。

候选规则比最终 v2 多一个 `bug` 词条时，留出集新增 2 条分类：

| 提交 | 说明 | 判定 |
| --- | --- | --- |
| `1af9b95a` | `Fix SpotBugs 4.7.0 issues.`，正文为 `BugInstance`、`Total bugs: 3` 等工具输出 | 静态分析工具维护，不是缺陷类型 |
| `3ce363fe` | `Prepare 1.3.1 bug fix release` | 发布准备，不是本次修复的缺陷 |

两条都是误报，因此 `bug` 未进入最终 v2。该候选报告仅用于审计，不代表 v2 结果。

## 7. 评估脚本（人工列为空）

```bash
python -m jit_baseline.cli defect-type-evaluate \
  docs/evidence/add-szz-defect-types/annotation-sample.csv \
  --rule defect-type-rules-v1 \
  --output docs/evidence/improve-defect-type-coverage/annotation-evaluation-empty.json
```

真实输出摘要：

```json
{
  "sample": {"total": 60, "annotated": 0, "unannotated": 60},
  "available": false,
  "reason": "no-manual-annotations",
  "accuracy": null,
  "correct": null,
  "unclassifiedShare": {"all": {"count": 48, "total": 60, "ratio": 0.8}}
}
```

人工标注 CSV 没有被填写或改写。组员填写 `manualType` 后，同一命令只统计已标注行，输出准确率、每类 precision/recall、混淆矩阵和未分类占比；没有标注时不会把 80% 的未分类占比当成准确率。

文件：[annotation-evaluation-empty.json](annotation-evaluation-empty.json)

## 8. 验证命令与结果

### 后端

```bash
cd backend
python -m pytest tests/test_defect_types.py tests/test_defect_type_evaluation.py -q --basetemp=<temp>
python -m pytest tests/test_szz.py tests/test_szz_full.py tests/test_szz_flow.py \
  tests/test_szz_budget.py tests/test_szz_evidence_order.py tests/test_dataset_quality.py \
  tests/test_review_suggestions.py tests/test_datasets.py tests/test_project_datasets.py \
  tests/test_dataset_builds.py tests/test_text_dataset.py tests/test_line_dataset.py \
  -q --basetemp=<temp>
python -m pytest tests/test_integration_delivery.py -q --basetemp=<temp>
python -m ruff check jit_baseline/ml/defect_types.py jit_baseline/ml/defect_type_evaluation.py \
  jit_baseline/ml/defect_type_holdout.py jit_baseline/ml/szz.py jit_baseline/ml/collect.py \
  jit_baseline/ml/datasets.py jit_baseline/services/szz_flow.py \
  jit_baseline/services/repository_datasets.py tests/test_defect_types.py \
  tests/test_defect_type_evaluation.py
```

结果：

- 缺陷类型与评估：`36 passed`。
- SZZ / 数据集 / 质量 / 审查建议相关：`73 passed, 7 skipped`；7 项跳过均为仓库未提供 `openstack.csv` 的既有条件。
- 集成交付：`8 passed`。
- 复核修复后重跑上述全部相关套件：`117 passed, 7 skipped`。
- 改动文件 `ruff check`：`All checks passed!`。
- `cli.py` 的 E501/F823 与基线一致（`git show HEAD` 版本同样 13 条），没有新增 lint 问题。
- `tests/test_model_policy.py` 在当前工作区因缺少 `backend/data/openstack/openstack.csv` 有 20 个 fixture 错误，属既有环境条件，与本次改动无关。
- 使用带 PyTorch 的既有虚拟环境跑完整后端套件（复核修复前的基线运行）：`1226 passed, 33 failed, 19 skipped, 275 errors in 674.60s`；复核修复后已重跑全部相关套件（见上）。错误与失败中 301 条引用缺少 `backend/data/openstack/openstack.csv` 或模型产物，其余是同一缺失 fixture 引发的断言/KeyError 级联；没有缺陷类型、评估或留出集测试失败。该数据集与模型包未随工作区提供，属既有环境条件。

### 前端

```bash
cd frontend
npm run typecheck
npx vitest run src/features/datasets/mydata/SzzFlowPanel.test.tsx --reporter=dot
npm run lint
```

结果：`typecheck` 通过；`SzzFlowPanel` 6 个测试通过（含 CSV 来源文案）；lint 0 error，仅有既有 `react(set-state-in-effect)` 警告。本次前端改文档文字、类型注释、CSV 来源文案和 e2e 规则版本断言，没有改界面结构。

## 9. 边界与后续

- 不修改正式目录库、已登记数据集、模型或人工标注 CSV；所有采集与划分使用一次性目录。
- 不写入任何 GitHub token；带 token 重采仍是阻塞项。
- 人工标注完成前不提供准确率；v2 的留出覆盖率变化为 0，证据不支持“v2 提升准确率”的表述。
- 后续：组员填写 `annotation-sample.csv`；提供 token 后按 Q1 第 1 项重采同一 revision；对 v2 词条扩充或调整应重新冻结新的留出集，不能复用本次留出集。
