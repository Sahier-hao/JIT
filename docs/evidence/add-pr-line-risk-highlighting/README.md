# PR Diff 行级排序分档：验证证据

本目录记录固定 PR 分析的 PR 范围三档、Web Diff 高亮、行/面板联动与 VS Code 报告装饰的实际验证。所有截图来自隔离数据库、隔离端口和临时仓库副本；不包含密钥、私有仓库源码、数据库行、模型权重或本机绝对路径。

## 1. 真实固定 PR 演示

- 公开 PR：<https://github.com/vuejs/core/pull/16546>
- 固定快照：`24f33815-6385-57b8-93a0-7507a95f9e75`
- 基准：`1810fecf6df625cd9b9200c170203a40ae19256a`
- 目标：`570f049d4b310fdd258e94014a0e11395effe422`
- 分析运行：`c9dadfa6-6069-47e7-90e1-a7218794a39c`
- 模型：JIT-Smart · 跨语言试用，方法 `jitsmart-git-multilanguage-v1`，权重 `84834b626ae6444edbfe87e55629fed6b76c245b53ef50ed5b961039869aa42d`，生命周期 `trial`
- 口径：行级研究排序，不是缺陷概率；不是 P4 提交级校准概率，不改变提交分数或合并结论。

该分析共 `497` 行有效行分，三档为前 10% `43` 行、10%–30% `101` 行、其余已评分 `353` 行；跨 5 个文件。当前打开文件 `packages/runtime-vapor/__tests__/hydration/interopBasic.spec.ts` 有 `90` 行已排名，行 1176–1183 显示前 10%，1184/1186/1187 显示 10%–30%，其余显示“余”。PR 总排名第 1 行位于 `mismatch.spec.ts:3985`，证明当前文件使用 PR 总分母而不是单文件排名。

读取命令（隔离服务）：

```bash
curl "http://127.0.0.1:18960/api/v1/pr-snapshots/24f33815-6385-57b8-93a0-7507a95f9e75/line-ranking?syncId=c9dadfa6-6069-47e7-90e1-a7218794a39c"
```

实际响应摘要：

```json
{
  "schema": "pr-line-ranking-v1",
  "model": {"name": "JIT-Smart · 跨语言试用", "method": "jitsmart-git-multilanguage-v1"},
  "population": {"scoredLines": 497, "top": 43, "elevated": 101, "baseline": 353, "allTied": false},
  "files": [
    {"path": "packages/runtime-vapor/__tests__/hydration/interopBasic.spec.ts", "status": "scored", "scoredLines": 90},
    {"path": "packages/runtime-vapor/__tests__/hydration/mismatch.spec.ts", "status": "scored", "scoredLines": 379, "unmappedLines": 3, "reasonCodes": ["rewritten"]},
    {"path": "packages/runtime-vapor/src/directives/vShow.ts", "status": "scored", "scoredLines": 7},
    {"path": "packages/runtime-vapor/src/dom/prop.ts", "status": "scored", "scoredLines": 16},
    {"path": "packages/runtime-vapor/src/vdomInterop.ts", "status": "scored", "scoredLines": 5}
  ]
}
```

## 2. 截图

- [01-light-desktop.png](screenshots/01-light-desktop.png)：浅色、桌面 1440×900，Diff 三档背景、行号标记、默认开启开关、模型与「研究排序」图例。
- [02-light-diff-panel-focus.png](screenshots/02-light-diff-panel-focus.png)：点击目标第 1176 行档位标记后打开「行级排序」面板，定位到同一条目标行；面板同时显示“前 10%”和原有“定位第 1176 行/加入审查记录”操作。
- [03-dark-diff-panel.png](screenshots/03-dark-diff-panel.png)：炭黑主题，桌面；三档深色 token 与左侧档位标记可读。
- [04-dark-narrow.png](screenshots/04-dark-narrow.png)：炭黑主题、390×844；开关、图例、档位标记与 Diff 纵向排布，页面无横向滚动。
- [05-light-narrow.png](screenshots/05-light-narrow.png)：纸墨主题、390×844；同上。

## 3. 自动化验证

### 后端

```bash
PYTHONPATH=backend backend/.venv/Scripts/python.exe -m pytest \
  backend/tests/test_pr_line_ranking.py backend/tests/test_pr_check.py \
  backend/tests/test_pr_review.py -q --basetemp=<temp-dir>
```

实际结果：`9 passed`（排序纯函数）、`5 passed`（PR 检查分析包/报告）、`43 passed`（PR 评审服务，含新增无证据/失败/身份不一致案例）。

契约检查：

```bash
PYTHONPATH=backend backend/.venv/Scripts/python.exe backend/scripts/check_openapi_paths.py
PYTHONPATH=backend backend/.venv/Scripts/python.exe -m pytest \
  backend/tests/test_openapi.py::test_pr_line_ranking_contract_is_documented -q
```

实际结果：`OpenAPI 路径检查通过：代码 192 个操作均在人工契约或已知缺口清单中。`；契约文档测试 `2 passed`。

说明：完整 `backend/tests/test_openapi.py` 在当前隔离工作树缺少若干本地原始数据集文件时仍有既有 setup 错误（`openstack.csv`、`load_data.r`），与本改动无关；新增的契约测试不依赖这些数据。

### 前端

```bash
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

实际结果：`tsc -b` 通过；lint 无新增错误；`103` 个测试文件、`800` 个测试通过；生产构建成功。

### Playwright e2e

```bash
cd frontend
JIT_PYTHON=<backend-python> JIT_PREVIEW_BASELINE=<baseline-artifact> \
  npx playwright test --config playwright.regression-pr.config.ts --project=line-ranking
```

实际结果：`1 passed`。用例验证：默认开启开关、图例含前 10%/10–30%/其余、点击 Diff 档位打开面板并聚焦同一行、面板“定位”跳回 Diff、关闭开关后档位标记消失、切到另一个文件后不再显示前 10%（PR 总分母）、390px 无横向滚动。测试服务为隔离预览数据库，用例数据明确是夹具，不冒充真实模型结果。既有 `guided-evidence` 旅程同时回归通过（`1 passed`）。

### VS Code 扩展

```bash
cd vscode-extension
npm run compile
npm test
JIT_VSCODE_EXECUTABLE=<vscode-executable> npm run test:host
```

实际结果：Node 测试 `36 passed`；扩展宿主测试输出：

```json
{
  "ranking": {"scoredLines": 3, "top": 1, "elevated": 1, "baseline": 1},
  "decoratedLines": 3,
  "decoratedLinesAfterEdit": 0,
  "locatedLine": 4,
  "unsavedEditBlockedOldLine": true
}
```

宿主测试在真实 VS Code 编辑器中打开含 `lineRanking` 的报告，应用 3 条档位装饰；编辑文档后装饰数立即变为 0，原有候选定位和“内容变化不跳旧行号”保护保持。

## 4. 隔离材料与复现交接

演示使用主工作区已有的七语言试用验收库副本（只读来源），在 `temp/p5-demo/` 下复制后执行当前 schema 迁移；没有写入主工作区数据库、默认模型、真实账户或既有服务。临时用户、端口 18960/18961、临时数据库和前端构建产物均在隔离目录，不提交。

合并后重建同一演示：

1. 只读复制已有 `round7/acceptance/catalog.sqlite3` 到新的临时目录，运行 `CatalogStorage(<临时库>).initialize()` 迁移到当前 schema。
2. 以该临时库和只读验收产物目录启动 `create_app`，设置 `JIT_FRONTEND_PORT=<演示前端端口>`；前端以同一端口为 `JIT_FRONTEND_PORT`、API 为 `JIT_API_PROXY_TARGET` 启动。
3. 在临时库注册一个一次性演示账户，打开
   `#/reviews/vuejs/core/16546?snapshotId=24f33815-6385-57b8-93a0-7507a95f9e75`。
4. 默认选择的分析是 `c9dadfa6-6069-47e7-90e1-a7218794a39c`（JIT-Smart）；在「行级排序」面板切换其他带证据的运行可验证切换运行不残留。
5. 指向 `docs/evidence/_run/` 的测试输出和本目录截图均为可重建证据，不需要真实账户口令或数据库行。

未进行真人签署；本文件只记录实际命令和输出，不代替人工评审或合并批准。
