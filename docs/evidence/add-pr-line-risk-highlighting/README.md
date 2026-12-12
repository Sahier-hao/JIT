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

初次运行三组分别为 9、5、43 项通过。下方复验覆盖追加的身份与未评分回归。

契约检查：

```bash
PYTHONPATH=backend backend/.venv/Scripts/python.exe backend/scripts/check_openapi_paths.py
PYTHONPATH=backend backend/.venv/Scripts/python.exe -m pytest \
  backend/tests/test_openapi.py::test_pr_line_ranking_contract_is_documented -q
```

实际结果：`OpenAPI 路径检查通过：代码 192 个操作均在人工契约或已知缺口清单中。`；新增契约文档测试 `1 passed`。

完整契约复验使用隔离工作树中已校验的 OpenStack 测试材料。同步新增操作的库存后，`test_openapi.py`、`test_openapi_operation_inventory.py`与 `test_integration_delivery.py` 共 32 项通过。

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

## 主控复验

- 排名按同一条固定运行记录核对快照、模型归属和可用的产物哈希。离线分析包回读时按其固定证据重算并校验整份排名。复验覆盖不符的运行、模型、哈希以及档位。
- 对整提交缺少有效模型输入的情况，仍从已保存的跳过记录显示未覆盖文件的原因。
- 工作单已有提交筛选时，点击其他提交贡献的全 PR 高亮行，证据面板读取对应提交并将焦点移到该行。档位仅显示在同一提交的评分行上。
- 提交级证据的 JSON/Markdown 报告保留原提交结果。固定文件列表不完整时，行排名接口返回不可用原因。后一次出现未评分的目标行退出排名。
- 复跑 `test_pr_check.py`、`test_pr_line_ranking.py`、`test_pr_review.py`、`test_pr_request_model_access.py` 共 70 项通过。Web 的排名、证据面板、跨提交联动、切运行回归共 9 项通过，TypeScript 与样式校验通过。
- 复跑 Playwright 的 `line-ranking` 和 `guided-evidence` 两个项目均通过。并排 Diff 中切换开关只影响目标侧颜色。公开 Vue PR 的独立目录库副本回读到 5 个文件、497 行，服务返回、导出分析包和离线报告排名逐项一致。五张图片均用修复后样式重拍，确认深、浅主题各有三种不同的目标侧背景，390px 页面无横向滚动。
- VS Code 悬停展示模型、档位、PR 名次及研究排序口径。扩展 36 项通过。独立宿主对同一报告装饰 3 行，编辑后装饰归零。
- 新接口定向六条复跑通过。完整集成与待签署表见 [human-review.md](human-review.md)。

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
