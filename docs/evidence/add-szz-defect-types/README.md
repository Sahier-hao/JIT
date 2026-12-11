# SZZ 缺陷类型验证证据

变更：`add-szz-defect-types`（规则版本 `defect-type-rules-v1`）。

## 1. 规则与设计口径

- 分类体系：Catolino et al. 2019 的 9 类 + 未分类，代码见 `backend/jit_baseline/ml/defect_types.py`，文档见 `docs/缺陷类型分类.md`。
- 信号优先级：issue labels > issue 标题 > 修复提交说明。置信档：`high` / `medium` / `low` / `none`。
- 类型记录写入 `<csv>.defect-types.jsonl`，清单以 `defectTypesFile` 声明 SHA-256、记录数与规则版本；证据行携带 `defectTypes`、`defectTypePrimary`、`defectTypeConfidence`。
- 类型不进入任何 schema 的 `in_model_names()`；守卫测试见 `backend/tests/test_defect_types.py::test_defect_types_never_in_model_input`。

## 2. 真实公开 Java 仓库运行

仓库：`https://github.com/apache/commons-cli.git`，分支 `master`，固定 revision `620582c3e8a5d8545651f283cdbde49bd75176d8`，样本窗 `2010-01-01` 至 `2024-12-31`，完整 SZZ（`szz-full-v1`），无 GitHub token（离线，只按提交说明分类）。

复跑命令（数据集目录与目录库均为临时目录）：

```bash
cd backend
python -m jit_baseline.cli collect-repository \
  --repo https://github.com/apache/commons-cli.git \
  --since 2010-01-01 --until 2024-12-31 \
  --output <temp>/commons-cli.csv --register --root <temp>/datasets --szz full
```

采集结果：1,207 个窗口内非合并提交，1,201 条记录，1,141 个纳入记录，90 个修复提交，66 个正例，99 条证据对；未解析区间 0，预算截断否。

### 类型分布（90 个修复提交）

| 类型 | 数量 | 占比 |
| --- | ---: | ---: |
| 安全 | 0 | 0.0% |
| 程序异常 | 3 | 3.3% |
| 性能 | 0 | 0.0% |
| 网络 | 1 | 1.1% |
| 数据库 | 0 | 0.0% |
| 配置 | 4 | 4.4% |
| GUI | 0 | 0.0% |
| 权限/弃用 | 1 | 1.1% |
| 测试代码 | 3 | 3.3% |
| 未分类 | 78 | 86.7% |

置信分布：`high` 0、`medium` 0、`low` 12、`none` 78。issue 元数据状态：`unavailable` 90（无 token 离线运行，符合预期）。

### CSV 导出列

新采集 CSV 末列为 `defect_types`；本次 1,201 行中 66 行有类型文本，其余为空（没有引入证据）。类型列不在 schema 字段中。

## 3. 人工标注抽样

命令：

```bash
cd backend
python -m jit_baseline.cli defect-type-sample <temp>/datasets/commons-cli/commons-cli-2010-03-08_2024-12-27.json \
  --limit 60 --output ../docs/evidence/add-szz-defect-types/annotation-sample.csv
```

输出：60 行数据 + 1 行表头；列为 `sha`、`title`、`ruleResult`、`manualType`。`manualType` 全部留空，由组员人工填写。规则结果只是 v1 规则输出，本证据不提供、不声称准确率。

文件：[annotation-sample.csv](annotation-sample.csv)

## 4. 用户界面

数据版本详情（真实 commons-cli 数据集）的「SZZ 标签流程」类型分布与按「配置」下钻：

![数据版本类型分布](user-dataset-defect-types.png)

![按配置下钻](user-dataset-defect-types-configuration.png)

项目分析数据集对话框的「缺陷类型」分布与证据表类型列：

![项目数据集类型分布](project-dataset-defect-types.png)

分支分析正例提交详情显示「类型 未分类」与后续修复证据的类型/置信档：

![提交详情缺陷类型](commit-detail-defect-type.png)

E2E (`frontend/e2e/szz-acceptance.spec.ts`) 覆盖上述两处显示；测试运行截图保存在 `docs/evidence/_run/screenshots/`，不纳入提交。

## 5. 数据迁移

目录库新增前向迁移 `backend/jit_baseline/storage/migrations/054_defect_types.sql`：

- `commit_label_evidence` 增加 `defect_types_json`、`defect_type_primary`、`defect_type_confidence`；
- `commit_record` 增加 `defect_type`（CSV 导入列）。

迁移只新增可空列，不回填历史行。验证使用一次性目录库；本机共享库升级前按 `CatalogStorage._backup_before_upgrade` 留存备份。旧证据与旧 CSV 导入记录的类型字段保持空值，界面显示「无类型信息」。

`szz_flow` 对没有 `defectTypesFile`、没有清单类型摘要的数据版本返回 `available: false`、`reason.code = defect-types-not-recorded`；带 `defect_type` 列的 CSV 导入返回 `source: csv` 和行级类型计数，没有修复提交下钻。

## 6. 检查命令与结果

### 前端

```bash
cd frontend
npx vitest run --reporter=dot --no-file-parallelism
npm run typecheck
npm run lint
npm run check:styles
npm run check:modules
npm run check:api-types
```

结果：`99 passed (99)` 个测试文件、`766 passed (766)` 个测试，`639.43s`；`typecheck` 通过；`lint` 0 error（仅有既有 React 警告）；样式、模块边界与 OpenAPI 生成类型检查通过。

### 浏览器 E2E

```bash
cd frontend
npx playwright test --project=issues-acceptance e2e/szz-acceptance.spec.ts
```

结果：`2 passed (2.6m)`，覆盖项目分析数据集类型分布和正例提交详情的类型/置信档显示。

### 后端

```bash
cd backend
python -m pytest -q --basetemp=<temp>
python -m ruff check jit_baseline/ml/defect_types.py jit_baseline/ml/szz.py \
  jit_baseline/ml/collect.py jit_baseline/ml/datasets.py jit_baseline/data.py \
  jit_baseline/services/szz_flow.py jit_baseline/services/repository_datasets.py \
  jit_baseline/research/line_dataset.py tests/test_defect_types.py
```

结果：`1354 passed, 1 skipped, 4 warnings in 1329.28s (0:22:09)`；1 项跳过为仓库内真实数据集未导入的既有条件。本次改动的后端文件 `ruff check` 为 `All checks passed!`。

### 迁移

在一次性 v53 目录库上执行 `CatalogStorage.initialize()` 升级到 54：新增列成功，既有行类型字段为 NULL，并生成升级前备份；旧证据读取返回空类型列表。
