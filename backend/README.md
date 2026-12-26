# JIT 缺陷预测系统 · 后端（FastAPI + SQLite）

本目录是产品后端：提供 199 个 OpenAPI 操作的 REST 服务、SQLite 目录库与迁移、9 个表格模型/语义模型/研究模型的训练与推理、预测与解释、PR 审查与后台跟踪、规则/模板/AI 建议，以及全部 CLI 运维命令。产品当前行为以[当前产品](../docs/当前产品.md)为准，架构、接口与数据库全量设计见[产品设计文档 v2.0](../docs/产品设计文档.md)。

> 早期“固定公开数据基线”仍保留为离线复现与历史回放能力（`GET /api/review-batch`、`openstack-six-v1` 六字段基线、作者方法复现），但不再是产品的唯一形态；旧版“本机无凭据访问”的描述已过期。普通用户与管理员分别登录，模型与数据按归属隔离。

## 1. 快速开始

环境：Windows + Python 3.14（已验证 3.14.2）；依赖完整版本锁定在 `requirements.txt`。在项目根目录执行：

```powershell
uv venv backend/.venv --python C:/Python314/python.exe
uv pip install --python backend/.venv/Scripts/python.exe --index-url https://pypi.org/simple -r backend/requirements.txt
cd backend
$env:PYTHONIOENCODING='utf-8'
# 1) 首次使用：建库/升级并恢复内置模型包（旧库升级前会自动生成 SQLite backup）
.venv/Scripts/python.exe -m jit_baseline.cli catalog-init
# 2) 启动 API（默认只监听 127.0.0.1:8000）
.venv/Scripts/python.exe -m jit_baseline.cli serve --port 8000
```

日常开发推荐在项目根目录运行 `.\scripts\dev.cmd`：同时启动后端与前端，日志写入 `temp/dev/backend.log`、`temp/dev/frontend.log`，`Ctrl+C` 一并停止；`.\scripts\dev.cmd -Stop` 只清理该脚本记录的服务。

首次访问管理工作区时在页面创建管理员账户（没有默认密码，密码至少 12 位）；普通用户在登录页注册本机账户。

## 2. 技术栈与入口

| 项目 | 实现 |
|---|---|
| Web 框架 | FastAPI 0.143 + Starlette + Pydantic 2.14 + Uvicorn 0.54 |
| 装配入口 | `jit_baseline/api/app.py::create_app()`；`serve` 由 `jit_baseline/cli.py` 启动 |
| 账号与会话 | `jit_baseline/auth/`（PBKDF2-HMAC-SHA256 60 万次、HttpOnly Cookie、8 小时会话） |
| 领域服务 | `jit_baseline/services/`（同步、训练、数据集构建/导入、PR 审查/跟踪、预测、解释、校准、审查建议、AI 建议、工作单、发布） |
| 模型与数据 | `jit_baseline/ml/`（算法注册、训练、SZZ、缺陷类型、质量、清洗、切分、语义、解释、模型包） |
| 存储 | `jit_baseline/storage/catalog_storage.py` + `storage/migrations/001–057`；兼容层 `jit_baseline/catalog_storage.py` 仅转发 |
| 离线基线 | `jit_baseline/data.py`、`model.py`、`baseline` 与 `artifacts/`（冻结六字段逻辑回归历史回放） |
| 长任务 | 进程内后台 worker：SyncService、TrainingTaskService、DatasetBuildService、dataset_import_jobs、AiReviewService；`pr-schedule` 与 `repository-schedule` 两条守护线程 |

`api/app.py` 打开时装配路由与后台线程；lifespan 启动时恢复遗留任务（同步/训练/数据构建/导入/AI 审阅），结束时关闭服务。SQLite 连接按操作创建，启用 `foreign_keys=ON`、`busy_timeout=10000`、`journal_mode=WAL`、`synchronous=NORMAL`。

## 3. 目录速览

```text
backend/
  jit_baseline/
    api/app.py          199 个 REST 操作与装配
    api/routers/        管理端额外路由（admin.py）
    auth/               普通用户与管理员认证、依赖
    services/           领域服务（含 rules/ 静态规则）
    ml/                 算法注册、训练、解释、校准、语义、SZZ、质量、清洗、切分、模型包
    research/           行级研究模型元数据
    storage/            SQLite 目录存储与 57 个迁移
    reports/            报告导出
    core/               配置与基础设施
    data.py, model.py, artifacts.py, prediction.py, catalog.py 等为兼容转发入口
  data/                 数据集描述文件、schema 与原始数据（原始大文件不入 Git）
  model-packages/       随仓库交付的模型包（含 sidecar 哈希）
  research/             语义/行级研究元数据
  scripts/              契约检查、集成交付、文档检查、证据冻结等脚本
  tests/                后端 pytest 测试
  storage/              运行期目录库（默认 catalog.sqlite3，被 Git 忽略）
  artifacts/            受控运行产物（原始运行不入 Git，外部交付除外）
```

## 4. 配置项（环境变量）

| 变量 | 作用 | 默认/说明 |
|---|---|---|
| `JIT_CATALOG_DATABASE` | SQLite 目录库路径 | `backend/storage/catalog.sqlite3` |
| `JIT_ARTIFACT_ROOT` | 运行产物根 | `backend/artifacts` 对应的受控根 |
| `JIT_DATASET_ROOT` | 数据集描述/旁车根 | `backend/data/datasets` |
| `JIT_RUN_DIR` | API-01 历史回放供给的运行目录 | 默认 `artifacts/baseline`；未通过校验返回 503，不退回默认 |
| `JIT_SYNC_ALLOW_LOCAL` | 允许同步本地仓库路径 | 默认关闭；仅验收/测试设置 `1` |
| `JIT_TRAINING_TIMEOUT` | 训练任务超时秒数 | 默认 1800；语义重训可用环境调高 |
| `JIT_DEEPSEEK_TEST_KEY` | DeepSeek 测试密钥 | 仅测试用；未提供时 AI 流程只用 MockTransport 验证 |
| `JIT_SECRET_KEY` / `JIT_SECRET_KEY_FILE` | 加密用户 DeepSeek 密钥的主密钥/文件 | 未设置时在用户本地数据目录生成仅当前用户可读的密钥文件；丢失后需用户重新填写密钥 |
| `JIT_GIT_PROXY`、`HTTPS_PROXY`/`HTTP_PROXY` | Git 克隆代理 | 未设置时读取 Windows 系统代理；`JIT_GIT_PROXY` 优先 |
| `JIT_GIT_STALL_SECONDS` | Git 传输停滞阈值 | 默认 60 秒，`0` 关闭判定 |
| `JIT_REPO_CACHE_DIR` / `JIT_REPO_CACHE_LIMIT_MB` / `JIT_REPO_CACHE_TTL_SECONDS` / `JIT_REPO_CACHE` | 公开仓库裸克隆缓存 | 默认 `.cache/repositories`、4096 MB、900 秒、开启；`JIT_REPO_CACHE=0` 关闭 |
| `JIT_PR_DATASET_AUTO_PRUNE` / `JIT_PR_DATASET_KEEP` | PR 来源数据集自动清理 | 默认关闭；开启后保留最近 N 个 |
| `JIT_SZZ_MAX_RANGES_PER_FILE`、`JIT_SZZ_MAX_LINES_PER_COMMIT`、`JIT_SZZ_AUTO_MAX_SECONDS` | 大规模仓库 SZZ 预算 | 默认 500 / 10000 / 1800；正式部署默认不变，仅隔离验证按需调高 |
| `JIT_FRONTEND_PORT` / `JIT_SERVICE_PORT` | 前端/后端端口（用于前端代理与 E2E） | 默认 4173 / 8000 |
| `JIT_API_PROXY_TARGET` | Vite 代理目标 | 默认 `http://127.0.0.1:8000` |

数据库、迁移与备份运维详见[运维与升级](../docs/运维与升级.md)；模型包导入与重建见[模型包部署](../docs/模型包部署.md)。

## 5. 数据库与迁移

- 迁移清单在 `jit_baseline/storage/catalog_storage.py::MIGRATIONS`，当前 **57 版**（最新 `057_user_deepseek_ai_review.sql`：用户 DeepSeek 密钥与 AI 修复建议）。
- 迁移到 57 版后共 **68 张业务表、618 列**（按业务域：账户与会话 6、项目与分支分析 10、PR 审查与工作单 18、数据集与 SZZ 10、训练实验与模型目录 12、预测与评估 6、AI 建议与发布 6）。分域 ER、关键字段与 57 个迁移逐项说明见[产品设计文档](../docs/产品设计文档.md) §4.4、§5.3。
- `catalog-init` 是唯一建库/升级入口：新库从 001 顺序迁到 057；旧库先由 SQLite backup 生成 `catalog.sqlite3.before-v{旧版本}-{uuid}.sqlite3`，失败则阻止升级。服务启动不会偷偷迁移；`schema_migration` 必须只有一行且等于当前版本，否则返回 `STORAGE_UNAVAILABLE`。
- 迁移只追加，不修改已发布 SQL；测试使用一次性目录库与临时产物根。
- 备份/恢复：停服务后复制目录库与其引用的全部产物目录/模型包；恢复后核对版本并重验 manifest 与模型加载。不可删除或覆盖成功数据与已登记模型。
- `backend/storage/catalog.sqlite3` 是运行期文件，被 Git 忽略；本机开发库可能落后于最新迁移，部署/验收前按README显式升级。

## 6. 账户、会话与权限

| 身份 | 入口 | 说明 |
|---|---|---|
| 普通用户 | `POST /api/user/register`、`/api/user/login`、`/api/user/logout`、`POST /api/user/password`、`GET /api/user/session` | Cookie `jit_user_session`，HttpOnly、SameSite=Strict、8 小时；PBKDF2 口令；个人资料 `GET/PATCH /api/v1/user/profile` |
| 管理员 | `POST /api/admin/setup`（首次）、`/api/admin/login`、`/api/admin/logout`、`GET /api/admin/session` | Cookie `jit_admin_session`；管理路由使用 `require_admin` 依赖；无默认密码 |
| 公开只读 | `/api/health`、`/api/review-batch`、`/api/v1/capabilities/multilanguage` 等 | 不暴露用户/项目私有数据 |

- 模型可见性：普通用户 = 本人登记 + 管理员在 `model_share` 显式开放且启用 + 已开放研究试用包；历史无所有者模型默认不进入用户列表。
- 数据可见性：本人构建/导入的版本 + 管理员共享（`dataset_share`）；每人最多 20 个自有版本，共享版本不占名额。
- 管理员重置密码：`python -m jit_baseline.cli admin-reset-password --username <账户>`（撤销该管理员全部会话）。

## 7. 模型体系

| 类别 | 内容 | 入口 |
|---|---|---|
| 表格方法（9） | 经典 5：`logistic-regression-l2-v1`、`decision-tree-v1`、`random-forest-v1`、`gaussian-naive-bayes-v1`、`gradient-boosting-v1`；深度 4：`mlp-v1`、`tabular-resnet-v1`、`ft-transformer-v1`、`wide-deep-v1` | `jit_baseline/ml/algorithms.py`；训练 `training_tasks.py`；`POST /api/v1/training-tasks`、用户训练接口 |
| 语义融合 | 固定 revision 的 `microsoft/codebert-base`（768 维）本地权重编码提交说明与有界 diff；仅专家/仅语义/语义+专家三方案；缺文本提交不评分 | `ml/semantic.py`、`ml/commit_analysis_semantic.py`、`services/user_predictions.py` |
| 研究/试用 | JITLine、DeepJIT（消息版）、JIT-Fine、JIT-Smart 的作者复现与跨语言/多语言迁移包；生命周期 `trial/candidate/released` | `research/`、`multilanguage_registry.json`、`services/model_release*.py` |
| 概率校准 | 在冻结验证分区拟合 Platt 与 isotonic；按验证 Brier→log loss→Platt 选型；产生独立派生模型，父模型与历史分数不变 | `services/model_calibration.py`；`POST /api/v1/models/{id}/calibrations`、`/api/v1/user/models/{id}/calibrations` |
| 发布资格 | `jit-release-v1`：测试正例 ≥20、AP 高于无信息基线、ROC-AUC ≥0.65，且宏平均 Recall@20%LOC 或 Popt 不低于时间/随机顺序；默认必须人工批准 | `services/model_release*`、`model_evaluation_report`、`model_lifecycle_event` |
| 模型包 | 内置 `model-packages/`（九模型包、v2 模型包等），`catalog-init` 自动校验 sidecar、哈希、依赖与加载 | `ml/model_packages.py`、`import-models`/`export-models` |

方法详细口径见 [PROTOCOL.md](PROTOCOL.md)、[DATA.md](DATA.md)、[作者方法复现](../docs/作者方法复现.md)、[七语言 JIT 验证](../docs/多语言JIT验证.md)；校准与语义证据见 `docs/evidence/add-model-probability-calibration/`、`docs/evidence/add-user-semantic-model/`。

## 8. 预测、解释与评估

- 历史回放 `GET /api/review-batch`：只读已校验 `Snapshot`，逐条执行冻结模型，返回 `contractVersion/mode/project/version/runId/records/summary`；推理失败返回 500 `INFERENCE_ERROR` 不附部分结果。
- 维护预测：`POST /api/v1/predictions`（单条 JSON）、`POST /api/v1/prediction-batches`（CSV）；结果写入 `prediction_batch`/`prediction`，`GET /api/v1/prediction-batches/{batchId}` 只读重开，不重新推理。
- 用户预测：`/api/v1/user/predictions*`（单条选行/已保存提交/手工字段、批量数据版本/冻结分区/切分预设/无标签 CSV），保存 `user_prediction_batch`/`user_prediction_record`，评估页只重算阈值指标。
- 解释：`repository_explanation` 按 `(sync_id, commit_id, method)` 保存；方法包括遮挡均值、逻辑回归 log-odds/SHAP 线性贡献、TreeSHAP、LIME、Integrated Gradients、语义块贡献；模板摘要与可选 LLM 叙述只引用已保存贡献，单位不同不相加、不排名。
- 统一错误信封 `{"error":{"code","message","requestId"}}`；错误码以[全局错误码表](../docs/全局错误码表.md)为准；`INPUT_SCHEMA_MISMATCH`（422）与 `INFERENCE_ERROR`（500）区分输入错误与推理失败。

## 9. PR 审查、工作单与审查建议

- 公开 GitHub 仓库 PR 固定 `base/head` 形成 `pr_snapshot`；分析关联 `pr_analysis`、意图 `pr_analysis_intent`、自动跟踪 `pr_watch`/`pr_auto_intent`/`pr_auto_attempt`、批量 `pr_batch`/`pr_batch_item`、规则候选 `pr_candidate(_run)`。
- 个人工作单 `review_work` 按账户持久化（迁移 052），乐观并发 `revision`；提醒已读 `review_reminder_read`。
- GitHub Check 发布 `check_publication`：仅项目显式开启且后台自动分析完成后发 neutral Check，5 分钟轮询、无 webhook；要求公开仓库、GitHub App 安装与 admin/write 权限。
- 审查建议：Python `python-ast-v2` 7 类规则、Java `java-rules-v1` 8 条规则；提交级模板 `commit-template-v1`；AI 建议 `fix-suggest-v1` 使用用户自带 DeepSeek 密钥（`user_deepseek_key`、`ai_review_request`、`ai_review_suggestion`，迁移 057），只发送公开快照片段、手动触发、单账户单 running。完整边界见[审查建议](../docs/审查建议.md)。

## 10. CLI 常用命令

| 命令 | 用途 |
|---|---|
| `catalog-init` | 建库/升级到 57 版并导入内置模型包；可加 `--database` 指定独立库 |
| `serve --port 8000` | 启动 API（默认只监听回环） |
| `admin-reset-password --username <账户>` | 本机重置管理员密码并撤销会话 |
| `fetch` / `run` / `verify` / `compare` / `compare-methods` | 公开基线下载、训练、校验、复现比较、多方法比较 |
| `register-dataset` / `import-dataset` / `collect-repository` / `collect-batch` | 数据集登记、提交入库、仓库采集、批量采集 |
| `register-model` / `import-models` / `export-models` / `qualify-release` | 模型登记、模型包导入导出、发布资格 |
| `pr-check-analyze` / `pr-check-export` / `pr-check-report` / `pr-check-models` | 提交级离线检查与报告 |
| `author-catalog`、`author-run`、`multilang-*`、`line-*`、`type-*` | 作者方法复现、多语言验证、行级研究与缺陷类型评估 |
| `freeze-evidence` / `check-evidence` | 证据冻结与核对 |

完整子命令以 `python -m jit_baseline.cli --help` 为准；离线基线复现细节保留在 `PROTOCOL.md`、`DATA.md` 与 `docs/作者方法复现.md`。

## 11. 契约、测试与交付

```powershell
cd backend
.venv/Scripts/python.exe -m pytest tests -q          # 后端测试（使用隔离目录库与模型副本）
.venv/Scripts/python.exe scripts/check_openapi_paths.py
.venv/Scripts/python.exe -m jit_baseline.cli verify   # 校验默认固定运行
```

- OpenAPI：`../docs/api/openapi.yaml` 为人工严格契约（174 路径 / 199 操作 / 371 组件 schema），`../docs/api/openapi.generated.yaml` 为 FastAPI 生成结果，两者操作集合一致；`scripts/check_openapi_paths.py` 必须通过；缺口清单 `openapi-undocumented.txt` 仅留说明注释。
- 集成案例：`../integration_test/`（199 操作 × 6 场景 = 1,194 条），机器执行与证据见该目录；人工复核签署以 `integration_test/evidence/report.md` 为准（当前仍有人工复核未完成项，不要写成全部通过）。
- 系统与性能：`../system_test/`；验收材料：`../acceptance_test/`；持续回归：`.github/workflows/regression.yml`（当前仅 Windows runner）。
- 文档链接检查：`python scripts/check_docs_links.py`（在仓库根目录运行，`../backend/scripts` 相同脚本）。

## 12. 已知边界

- 服务默认只监听回环，未实现真实局域网/多机部署与 TLS 终止；桌面验收多用隔离库与本机夹具。
- 语义融合测试正例少、多语言为单仓库时间切分；没有任何多语言模型通过 `jit-release-v1`，研究模型仅用于 PR 试用。
- 行级排序是研究预览，只评固定候选子集，当前未通过 LLP-07，不进入自动决策。
- GitHub Check 只用模拟 API 验证，未对真实仓库演练；DeepSeek AI 建议缺少真实密钥端到端验证，只用 MockTransport 覆盖流程。
- 移动端 LCP 在隔离环境已优化到目标内，但完整内容耗时、真实 LAN 与 Chrome DevTools 面板截图仍待补证。
- 详细未决项见[产品设计文档](../docs/产品设计文档.md)附录 D 与 `../acceptance_test/defect_residual.md`（后者基线较旧，引用前先按当前 main 复核）。
