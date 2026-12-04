# 模型用途与训练边界审计

审计对象是用户场景 2 的模型目录：自建数据 → 兼容方法 → 训练任务 → 训练结果 → 登记 → 我的模型 → 项目/PR 选用。结论按当前代码与隔离目录库记录，不把历史说明当作现状。

## 分类规则

用途在读取时由 `featureSchemaVersion` 与方法推导，不改写登记记录：

| 类别 | 条件 | 用户入口 |
| --- | --- | --- |
| 可训练 | 特征规范在 `TRAINING_SCHEMAS`，方法在 `ALGORITHMS` | 我的训练、我的模型、分支/PR |
| 只能导入 | 方法没有平台内训练实现，或特征规范需要离线生成输入 | 只使用已导入并通过校验的产物，不提供训练或重训 |
| 管理员预装 | 特征规范属于 PR 试用包 | 仅 PR 分析，不自称用户训练产物 |

输入契约同时返回输入种类、任务与解释口径。普通数值模型为提交度量、提交分和遮挡式特征归因；试用模型使用登记时的输入、语言、任务与解释口径。没有逐语言记录的模型返回空语言，不推测覆盖范围。

## 隔离目录清单

隔离目录库来自 `.cache/jit-upgrade/branch-acl-browser/catalog.sqlite3`，即前一轮双账户页面验收使用的数据库。清单见 [model-inventory.json](model-inventory.json)。

| 模型 | 方法 | 特征规范 | 所有者 | 开放 | 用途 | 输入 | 语言 | 任务 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 逻辑回归 · kamei14-git-v2 | `logistic-regression-l2-v1` | `kamei14-git-v2` | `journey-owner` | 否 | 可训练 | 提交度量 | 未记录 | 提交分 |
| JITLine · 多语言试用 | JITLine 本地试用方法 | `jitline-git-multilanguage-v1` | 无 | 是 | 管理员预装 | 固定 Git 提交及代码改动 | C、C++、Go、JavaScript、Python、TypeScript | 提交分、行排序 |

当前隔离目录没有「只能导入」的已登记模型。该分支由 `test_semantic_model_is_import_only` 和 `test_unimplemented_method_is_import_only` 覆盖：语义向量模型和未实现方法模型都返回「只能导入」，不进入训练入口。

## 模型库页面

浏览器验收沿用上一轮的隔离环境：API `127.0.0.1:18788`、前端 `127.0.0.1:18789`、Edge headless，以 `journey-owner` 登录。模型库同时显示「可训练」与「管理员预装」；训练模型卡显示用途、提交度量输入、提交分和遮挡式特征归因；JITLine 卡显示管理员预装、固定 Git 提交及代码改动、C/C++/Go/JavaScript/Python/TypeScript、提交分与行排序、LIME 词元贡献。原始输出见 [browser-results.json](browser-results.json)。

## 文本/代码模型缺少的用户可训练字段

方法边界见 [method-boundaries.json](method-boundaries.json)。用户仓库构建的 CSV 只有 `commit_id`、`author_date`、`bugcount` 与 schema 的 14 项度量（`backend/jit_baseline/ml/collect.py::_csv_bytes`），没有提交说明和代码正文；CSV 与 Kamei 2013 导入沿用来源字段，也不会补造文本。

| 方法 | 训练所需数据 | 用户数据现状 | 用户可训练 | 使用入口 |
| --- | --- | --- | --- | --- |
| Kamei 提交级基线 | 数值特征、提交标识、时间、标签 | 仓库构建与导入具备 | 是 | 我的训练中的数值方法 |
| DeepJIT | 提交说明与标签；代码版还需真实增删代码 | 数据集不含提交说明或代码正文 | 否 | 管理员部署的消息模型包 |
| JITLine | 真实新增代码、14 项度量、提交标签；行定位另需候选行与行级真值 | 数据集不含代码正文与逐行真值 | 否 | 管理员部署的模型包 |
| JIT-Fine | 提交说明、真实增删代码、14 项度量、标签 | 同上 | 否 | 管理员部署的模型包 |
| JIT-Smart | 提交说明、真实增删代码、14 项度量、标签与逐行标签 | 同上 | 否 | 管理员部署的模型包 |

平台没有为用户上传文本模型包开放入口。模型包加载会执行序列化产物，任意用户上传等同远程代码执行；现有导入仍只走受控的维护流程。

## 不伪造训练成功的实现边界

- `TrainingTaskService._experiment_payload` 先用 `get_algorithm(method)` 校验方法；`jitline`、`deepjit` 等未注册方法返回 `ALGORITHM_UNKNOWN`，在读取数据集前失败。
- `method_catalog` 只遍历 `ALGORITHMS`，用户方法列表不会出现文本/代码方法。
- `TrainingTaskService._prepare_dataset` 只接受 `TRAINING_SCHEMAS`；数据准入继续校验字段与标签，不补零、不复制标签。
- JITLine 本地试用包由固定仓库的真实候选行训练（`author_repro/jitline_training.py` 读取 `introduced-added-lines-v1` 候选），不是占位代码或全零特征。

## 验证

```powershell
$env:PYTHONUTF8 = '1'
backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider `
  --basetemp=D:/tmp/pytest-jit-usage backend/tests/test_model_usage.py `
  backend/tests/test_model_policy.py backend/tests/test_catalog_api.py
backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider `
  --basetemp=D:/tmp/pytest-jit-usage2 backend/tests/test_user_workspace.py
backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider `
  --basetemp=D:/tmp/pytest-jit-usage3 backend/tests/test_openapi.py `
  backend/tests/test_openapi_operation_inventory.py backend/tests/test_model_packages.py `
  backend/tests/test_training_tasks.py
Set-Location frontend
npx.cmd vitest run src/features/models/pages/MyModelsPage.test.tsx `
  src/features/models/components/ModelCardView.test.tsx
npm.cmd run typecheck
npm.cmd run check:api-types
```

浏览器验收先在 `.cache/jit-upgrade/branch-acl-browser` 运行 `serve.py` 启动隔离 API，再用 `JIT_FRONTEND_PORT=18789 JIT_API_PROXY_TARGET=http://127.0.0.1:18788 npm.cmd run dev` 启动前端，最后运行 `node model-usage.mjs`。

结果：定向后端 46 项、用户工作区 8 项、OpenAPI/训练回归 85 项通过；后端全量 1249 项通过（33:11）；前端模型页与模型卡 6 项通过；全量前端 738 项通过；类型检查、lint、模块边界和 OpenAPI 生成类型一致性通过。全量前端首次运行在并发负载下有两个既有项目工作区等待超时，单独运行与复跑均通过，断言未改。后端全量首次后台运行在 30 分钟上限被停止（97%），两项负载敏感测试失败；单独复验通过后，以两小时上限完整复跑全部通过。
