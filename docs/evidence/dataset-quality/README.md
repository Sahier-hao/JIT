# 数据质量评价验证证据

变更：`add-dataset-quality`（报告版本 `dataset-quality-v1`）。

## 1. 报告与检查口径

- 服务端实现：`backend/jit_baseline/ml/dataset_quality.py`（读取、缓存、对比）与 `backend/jit_baseline/ml/quality_checks.py`（检查项、阈值、示例）。
- 检查项、阈值、参考来源与清洗映射见 `docs/数据质量评价.md`。
- 报告按描述文件 SHA-256 缓存，只读；不重新运行 SZZ、不训练、不修改 CSV、描述文件或旁车。
- 用户端 `GET /api/v1/user/datasets/{version}/quality-report`，管理端 `GET /api/admin/datasets/{dataset_version}/quality-report`；两端都支持 `compareTo`，并按既有会话与可见性规则限制访问。
- 仓库采集新增可选 `collection.repository.firstCommitSha/Epoch/Time`；旧清单不补造，检查显示「未记录」。

## 2. 构造 CSV 的逐类检出

测试 `backend/tests/test_dataset_quality.py::test_dirty_csv_detects_every_issue` 构造一份包含重复提交、特征相同但标签冲突、负值、`nf=0` 但 `la>0`、熵越界、`fix=2`、缺失字段、时间晚于采集截止、时间早于首提交、`fix` 与 SZZ 差异的 CSV，并断言每类检查的状态与命中数。

命令：

```bash
cd backend
python -m pytest tests/test_dataset_quality.py -q --basetemp=<temp-dir>
```

真实输出：

```text
.....                                                                    [100%]
5 passed in 11.97s
```

同一文件还覆盖：Kamei 2013 发布者数据的未记录事实、标签成熟与文本旁车、修复来源/超大提交/多引入提交/缺陷类型、派生版本对比、清单哈希缓存失效、用户跨账户拒绝与管理端读取。

## 3. 真实数据版本截图

### Kamei 2013 导入版本

数据来源：仓库内固定 Kamei 2013 项目 CSV（`schema=kamei14-2013-v1`，4,455 行、1,361 个正例，SHA-256 `729afb5c…`）。报告显示完整性、一致性通过；准确性因发布者标签没有观察成熟、SZZ 证据与缺陷类型而显示「未记录」。

![Kamei 2013 质量报告](kamei-2013-quality.png)

### 仓库构建版本

数据来源：e2e 固定仓库 `main` 分支，窗口 `2024-01-01` 至 `2024-01-10`，含提交说明与新增代码文本。报告显示未成熟标签 7/7、文本截断 1/7、仅关键词修复 3/3、未分类缺陷 3/3；一致性通过。

![仓库构建质量报告](repository-build-quality.png)

### 缺失字段与清洗入口

CSV 导入版本有 1 行 `nd` 为空。报告显示「字段 nd 缺失 1/8 · 12.5%」，展开后给出示例提交、阈值、参考来源和「用此规则预览清洗」。

![缺失字段质量报告](missing-field-quality.png)

### 清洗预填

点击「用此规则预览清洗」进入清洗页，预填「删除缺失字段 · nd」，生成按钮在预览前禁用；预览后显示逐步结果。严格登记已排除的原始缺失行不会再次改变纳入集合，预览如实显示前后行数。

![清洗预填与预览](cleaning-prefill.png)

### 管理端复用

管理端数据集详情展示同一份报告；读取要求管理员会话。问题项可打开管理端清洗对话框并预填同一配方。

![管理端质量报告](admin-dataset-quality.png)

## 4. 浏览器路径

E2E：`frontend/e2e/quality-acceptance.spec.ts`，覆盖 Kamei 2013 导入、缺失字段报告、清洗预填与预览、仓库构建报告、管理端复用。

命令：

```bash
cd frontend
JIT_PYTHON=<backend python> JIT_FRONTEND_PORT=4273 JIT_SERVICE_PORT=8123 \
  npx playwright test --project=issues-acceptance e2e/quality-acceptance.spec.ts
```

真实输出：

```text
ok 1 [issues-acceptance] › e2e\quality-acceptance.spec.ts:29:1 › Kamei 2013 import shows the read-only quality report
ok 2 [issues-acceptance] › e2e\quality-acceptance.spec.ts:48:1 › quality check prefills a cleaning recipe and still requires preview
ok 3 [issues-acceptance] › e2e\quality-acceptance.spec.ts:73:1 › repository build shows the quality report and admin reuses it
3 passed (2.7m)
```

## 5. 检查命令

前端：

```bash
cd frontend
npx vitest run --reporter=dot --no-file-parallelism
npm run typecheck
npm run lint
npm run check:styles
npm run check:modules
npm run check:api-types
npm run check:docs
```

后端：

```bash
cd backend
python -m pytest -q --basetemp=<temp-dir>
python -m ruff check jit_baseline/ml/dataset_quality.py jit_baseline/ml/quality_checks.py \
  jit_baseline/ml/collect.py jit_baseline/services/user_api.py jit_baseline/api/routers/admin.py \
  tests/test_dataset_quality.py tests/test_collect.py
```

最终结果见本文末尾；若某项失败会如实记录，不以部分通过代替。

## 6. 检查结果

### 后端

```text
1360 passed, 1 skipped, 4 warnings in 1370.03s (0:22:50)
```

跳过项为 `tests/test_catalog_api.py:531` 的既有条件：仓库内真实数据集尚未导入。修改后的 `test_dataset_quality.py` 与 `test_collect.py` 单独复跑分别为 `5 passed` 与 `35 passed`；此前受环境数据缺失影响的模块复跑为 `147 passed`。

### 前端

```text
Test Files  101 passed (101)
Tests       774 passed (774)
```

`npm run typecheck`、`lint`（仅既有 React 警告）、`check:styles`、`check:modules`、`check:api-types`、`check:docs`（16 tests passed）均通过。OpenAPI 操作盘点更新为 135 total / 131 business，`check_openapi_paths.py` 通过。

### 浏览器

```text
3 passed (2.7m)
```

## 7. 数据库与回滚

- 本变更不新增数据库迁移，目录库版本不变。
- 新增清单字段为可选事实；旧清单继续通过校验并显示「未记录」。
- 报告缓存只在服务进程内，重启后按需重算；不写数据目录。

## 8. 修复名单截断回归

目录摘要记录 501 个修复提交，明细只保留 500 个。修复前，未出现在截断名单中的提交被计为一致性问题。修复后，该项显示「未记录」，并说明修复明细不完整。修复识别来源仍使用摘要中的完整计数。

```text
python -X utf8 -m pytest -p no:cacheprovider tests/test_dataset_quality.py tests/test_collect.py -q --basetemp=<temp-dir>
41 passed in 40.79s
```

## 9. 用户质量报告的共享权限回归

使用一次性目录库测试新接口。无所有者的版本只有显式开放后才可读，撤销共享后立即拒绝。对比参数也必须逐个校验版本。所有者读取成功，其他账户和未登录请求分别返回 403 和 401，管理员仍可读。

```text
python -X utf8 -m pytest -p no:cacheprovider tests/test_dataset_quality.py tests/test_collect.py -q --basetemp=<temp-dir>
41 passed in 47.34s
```
