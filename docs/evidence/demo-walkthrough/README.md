# 第五阶段答辩演示走查证据（demo-walkthrough）

- 冻结基线：`phase3-integration-candidate` @ `51cab4f31f453532c258c428aeee021c08906bd7`（PR #166，尚未合入 `main`）
- 走查日期：2026-12-17；本目录为新增证据，不改写 `optimize-mobile-lcp-performance/`、`optimize-mobile-lcp-performance-recheck/`、`phase3-integration-candidate/` 等历史冻结证据
- 代码改动：仅修复演示阻断缺陷（见第 4 节），不新增功能；演示脚本见 `docs/演示脚本.md`

## 1. 隔离脱敏副本与边界

`scripts/prepare_isolated.py` 只以 `file:...?mode=ro` 只读连接正式目录库 `<FORMAL_BACKEND>/storage/catalog.sqlite3`，用 SQLite 在线备份 API 复制到隔离根 `<DEMO_ROOT>/catalog.sqlite3`，并镜像正式后端布局：

- `<DEMO_ROOT>/backend/`：当前工作树 `backend/jit_baseline` 代码副本（每次准备同步）；`data/datasets`、`data/jit-acceptance`、`data/openstack`、`model-packages`、`.cache/author-repro`、`.cache/author-repos`、`artifacts` 均从正式后端逐字节复制，数据集清单与模型产物**不重写**（`manifestContentRewritten=false`，保持原 SHA-256 身份）。
- 脱敏（仅副本）：清除 `user_session`（1）、`admin_session`（0）、`user_deepseek_key`（0）、`ai_review_request`/`ai_review_suggestion`（0/0）、`review_work`（0）、`review_reminder_read`（0）、`user_account`（1）与 `admin_account`（1）；所有权的账户引用重命名为 `demo-user`/`demo-admin`（dataset_owner 12、dataset_share 2、model_version 23、model_share 6、training_task 26×2、training_experiment 11×2、dataset_build_task 6×2、repository 2、model_evaluation_report 6、model_lifecycle_event 6）。完成后 7 张账户/会话/密钥表剩余 0 行，`PRAGMA integrity_check=ok`，schema 版本 57。原用户名映射只写入 `<DEMO_ROOT>/runtime/alias-map.json`（本地文件，不进入仓库与证据）。
- 所有写入只落在 `<DEMO_ROOT>`：隔离数据库、`runtime`（一次性凭据/日志/离线 Git 配置）、`repo-cache`；正式库、正式产物、正式数据集与正式服务未被修改（正式服务在本次开始前已停止，本任务未启动或停止任何正式/他人服务）。隔离服务使用回环端口 19380/19381（自动避开 19280/19281），前端预览代理指向隔离后端。
- 不公开仓库：正式库项目清单包含 1 条无法从公开 GitHub 核实的不公开仓库记录，本证据与演示脚本不列出其名称、URL、统计或提交内容；项目列表截图只截取公开仓库所在的两行。数据与模型清单只含公开 ID（见 `docs/演示脚本.md` 第 0.2 节）。
- 正式库持久化缺口如实保留：正式库 `user_prediction_batch` / `user_prediction_record` 为 0 行、`review_work` 为 0 行；走查中的预测批次与个人工作单是隔离副本用真实产品接口、真实正式数据版本与正式模型新建的，批次 ID 仅存在于隔离副本与 `data/walkthrough-*.json`。正式库 `user_deepseek_key` 为 0 行，未进行真实 DeepSeek 调用。

机器核验：`data/isolation.json`（账户/引用计数与完整性）、`data/redaction-check.json`（文本证据无绝对路径与凭据标记；无失败断言/浏览器错误/API 错误）。

## 2. 走查结果（Playwright，隔离副本）

入口：`scripts/run_demo.py --root <DEMO_ROOT> --source-backend <FORMAL_BACKEND> --mode both`，由 `scripts/walkthrough.mjs` 驱动系统 Chrome（1440×900，无头）逐步操作并截图。共 57 张截图（online 28 张、offline 29 张，多张步骤包含 a/b/c 子图）。

- **online**：13/13 步通过、53 项断言通过、0 失败；浏览器控制台/页面错误 0；API 4xx/5xx 0。总耗时 58.0 s。
- **offline**（进程级断网，见第 5 节）：14/14 步通过（含额外离线恢复用例）、55 项断言通过、0 失败；控制台/页面/API 错误 0。总耗时 69.3 s。

逐步就绪耗时（`readyMs` 为进入该步骤主视图的首个就绪点；`totalMs` 含该步骤全部交互；`subTimings` 为页内子视图）：

| 步骤 | 角色 | online ready / total (ms) | online 子视图 (ms) | offline ready / total (ms) | offline 子视图 (ms) |
|---|---|---|---|---|---|
| 01 首页与登录 | user | 2,019 / 2,158 | landing 286, login 1,733 | 2,253 / 2,350 | landing 226, login 2,027 |
| 02 采集与 SZZ / 质量与明细 | user | 1,817 / 3,776 | SZZ 滚动 891, 明细弹层 938 | 1,471 / 3,331 | 836 / 910 |
| 03 训练实验与冻结测试复核 | user | 876 / 2,379 | 实验 876, 验证页 874, 测试复核 282 | 871 / 2,335 | 871 / 876 / 269 |
| 04 模型库与校准详情 | user | 1,243 / 15,069 | 校准弹窗 **13,691** | 1,298 / 12,578 | **11,133** |
| 05 缺陷预测 + 归因 + 预测评估 | user | **3,593** / 6,923 | 设置 3,593, 选模型 1,255, 建批次 1,081, 归因 857, 评估 910 | **3,489** / 6,706 | 3,489, 1,207, 971, 907, 889 |
| 06 分支提交风险与解释 | user | 1,158 / 1,507 | — | 1,141 / 1,477 | — |
| 07 风险趋势 + 项目概览 | user | 862 / 12,261 | 趋势 862, 概览 **11,216** | 868 / 10,281 | 868, 概览 **9,207** |
| 08 PR 行级分色（core #16546） | user | 651 / 1,079 | 行级面板 213 | 716 / 1,221 | 238 |
| 09 PR 规则 / 工作单 / AI 前置 | user | 117 / 5,699 | 预览 117, 检查 294, 工作单保存 460 | 137 / 2,411 | 137, 327, 388 |
| 10 算法库与多语言证据 | user | 1,031 / 1,656 | — | 1,057 / 1,720 | — |
| 11 IDE 插件 | user | 416 / 529 | — | 426 / 543 | — |
| 12 管理端模型目录 | admin | 1,655 / 1,741 | — | 1,619 / 1,723 | — |
| 13 管理端验证报告与实际数据集 | admin | 416 / 951 | 数据集 358 | 432 / 969 | 364 |
| 14 离线：PR 列表刷新失败保留缓存 | user | —（在线用例跳过，避免覆盖正式缓存口径） | — | **19,918** / 19,918 | 列表分页 11,224, 刷新失败等待 **8,581** |

> 截图计数以 `screenshots/online/`（28 张）与 `screenshots/offline/`（29 张）实际文件为准。`data/walkthrough-online.json`、`data/walkthrough-offline.json` 保存逐步骤断言、截图清单、子耗时与 400 字符内的去敏页面片段；完整日志在 `data/walkthrough-*.log.txt`。

### 2.1 慢于 3 秒的页面 / 视图清单（真实测量）

| 页面/视图 | 场景 | 实测耗时 | 原因与处置 |
|---|---:|---:|---|
| 我的模型 → 校准模型详情弹窗 | online / offline | 13.69 s / 11.13 s（冷进程首次） | 首次加载需导入 sklearn/joblib 并校验模型产物；预热后再访问约 1.2 s；JIT-Smart 研究模型首次约 58.8 s、热态约 2.5 s。**未修复**，演示脚本建议提前打开预热或口播校验提示 |
| 项目概览 `claude-scholar` | online / offline | 11.22 s / 9.21 s | GitHub 不可达/缓慢时 3 次连接重试（每次约 3 s）后回退上次缓存并标注“读取于 2026-01-01 08:00，GitHub 暂时不可用”；若缓存命中则 <1 s（首轮调试命中时 0.71 s）。**未修复**，属失败回退语义；离线路线已用真实回退截图验证 |
| PR 列表刷新失败（离线） | offline | 刷新等待 8.58 s；列表+刷新合计 19.92 s（第 14 步整步 19,918 ms） | `refresh_list` 捕获 GitHub 连接失败写入 `errorCode=PR_SOURCE_UNAVAILABLE`，页面保留上次缓存并显示横幅；列表分页本身缓存命中但含 3 次翻页渲染与等待。**未修复**；答辩脚本第 9.3 节已建议现场直接走已有缓存与离线截图（`screenshots/offline/21-offline-pr-refresh.png`），不现场等待强制刷新 |
| 缺陷预测初始（数据版本预览 + 模型列表） | online / offline | 3.59 s / 3.49 s | 首屏后加载数据预览 50 行与模型列表；批次创建 1.08 s、解释 0.86 s、评估 0.91 s 均 <1 s。**未修复**，仅此初始视图略超 3 s |

## 3. 修复的演示阻断缺陷（3 项）

1. **数据明细空白单元格导致契约失败**（`frontend/src/lib/apiContract.ts`、`frontend/src/features/account/userClient.ts`、`frontend/src/features/datasets/mydata/DatasetRowsTable.test.tsx`）
   - 现象：`/api/v1/user/datasets/{version}/rows` 原样返回 CSV 空单元格为空串；`datasetRows` 复用的 `textList` 拒绝空串，导致「我的数据 → 数据明细」与「缺陷预测 → 数据版本预览」对含空值的正式数据集（如 commons-cli/flask 的 `defect_types` 空值）显示“服务返回的数据与约定不一致”，不渲染表格。
   - 修复：新增 `cellList` 只校验单元格为字符串（允许空串表示空白），列名仍用非空校验；新增回归测试“空白 CSV 单元格渲染为空单元格且不触发契约错误”。
2. **保存记录解释后预测评估 500**（`backend/jit_baseline/services/user_predictions.py`、`backend/tests/test_user_predictions.py`）
   - 现象：在预测结果弹窗显式生成并保存 `user_prediction_explanation` 后再调用 `GET /api/v1/user/prediction-batches/{batchId}/evaluation`，`get()` 内解释循环变量 `payload` 覆盖批次 `payload`，返回体丢失 `threshold` 等字段，`evaluation()` 取 `detail["threshold"]` 触发 `KeyError`，接口返回 500 `INFERENCE_ERROR`，页面“预测评估”无法加载。
   - 修复：解释载荷改用独立变量 `saved_payload`，不再覆盖批次载荷；在既有解释测试中补充“保存解释后重开与评估仍返回阈值并可用”的断言。
3. **语义融合模型 PR 误触行级排序接口**（`frontend/src/features/reviews/components/ReviewCode.tsx`、`frontend/src/features/reviews/components/PullRequestPreview.test.tsx`）
   - 现象：仅是提交级证据的 `codebert-semantic-pr-v1` 分析被当作行级模型：打开 `apache/commons-cli#418` 只读预览/工作单时请求 `line-ranking` 返回 409 `LINE_RANKING_UNAVAILABLE` 并在代码区顶部显示红色错误+“重试”；点击「行级排序」还会请求 `line-evidence` 命中后端假设 `commits[].lines` 的 500 `INFERENCE_ERROR`（“所选模型推理失败”）。
   - 修复：`ReviewCode` 从行级运行集合排除仅提交级证据的语义 schema；无行级运行时不请求 `line-ranking`/`line-evidence`，行级页签显示中性状态“所选模型只保存提交级模型证据，不提供行级排序。”；测试断言不请求行级接口且点击后显示该说明。

### 3.1 三项修复的前后复核（基线 51cab4f3 vs 最终版本）

- 复核方法：仅将对应源代码文件临时还原到基线 `51cab4f3`，保留 HEAD 的回归测试运行并记录结果，随后立即恢复 HEAD；未修改产品代码或放宽断言。
- 修复 1（数据明细空白单元格）：基线源码下 `DatasetRowsTable` 2 项失败，页面显示“服务返回的数据与约定不一致，未展示结果”；修复后 2 项通过，联合运行（与 `PullRequestPreview` 两个文件）共 6 passed。见 `data/checks/fix1-dataset-rows-before-after.txt`。
- 修复 2（保存解释后批次重开/预测评估）：基线源码下 `test_prediction_explanations_are_explicit_per_method_and_keep_legacy_payload` 在 `reopened["threshold"]` 抛 `KeyError: 'threshold'`（1 failed）；修复后 1 passed。见 `data/checks/fix2-prediction-explanation-before-after.txt`。
- 修复 3（语义融合模型 PR 误触行级接口）：基线源码下 `PullRequestPreview` 仍请求 `/line-ranking`，断言失败（1 failed / 4）；修复后 4/4 passed，不再请求 `/line-ranking` 与 `/line-evidence`，行级页签显示中性说明。见 `data/checks/fix3-pr-review-before-after.txt`。
- 最终版本浏览器与接口回归补充验证见第 7 节与 `data/checks/acceptance-19.txt`、`data/checks/prediction-explanation-pr-review-regression.txt`。

## 4. 发现但未修复的问题与文案观察（如实保留）

1. **既有正式数据漂移（3 个 kamei-2013 postgres 模型）**：`bcf1205c-fd2d-4ab7-aef7-d948aa322a92`、`dca1b804-fca8-4c9a-977d-1cd1c365c990`、`f76f4112-cefb-442f-b158-326190b580ff` 在正式库 `model_version.state='ready'`，但其产物 manifest 记录的 `datasetManifest.sha256=5f4119…` 与当前 `kamei-2013-…postgres….json` 文件（sha256 `13075c…`）不一致；隔离副本在模型列表/卡片校验后将其标为 `invalid / ARTIFACT_INVALID`，`我的模型` 显示“不可用 / 模型未就绪”。本演示未使用这 3 个模型；正式库未被改动（仍为 `ready`），重新校验也会暴露同一问题。
2. **历史数据集文件缺失**：管理端数据集列表含多个旧版本（如默认选中的 `flask-3y`）在当前数据根下没有原始 CSV，打开其质量报告返回 503 `DATASET_UNAVAILABLE`（`/api/admin/datasets/.../quality-report` 对应 `/api/v1/datasets/versions/{version}/quality`）。演示改选完整可读的 `kamei14-git-v2-commons-cli` 版本；未清理或伪造旧记录。
3. **模型冷启动耗时**：见第 2.1 节；属模型产物按需加载/校验的既有开销，未通过缓存预热或裁剪校验规避。
4. **离线失败重试耗时**：见第 2.1 节；`github_request` 对连接失败固定最多 3 次重试，概览/PR 列表刷新在断网时需要等待重试结束才展示回退或错误。
5. **缺陷预测初始视图 2.9–3.6 s**：在 3 秒阈值边缘；交互/批次/解释/评估子步骤均 <1.1 s。
6. **文案问题**：
   - 特征归因弹窗的方法说明含英文实现描述（“one batch prediction containing the original input and one replacement per input feature”），与中文界面不一致；
   - 预测模型下拉中同一方法/同名模型存在多个训练数据集版本（如三个“逻辑回归 · kamei14-git-v2”），选项未显示数据版本或运行前缀，需选择后核对“运行 18468a72-bd3”；
   - `docs/当前产品.md` 与 `docs/api/openapi.yaml` 描述项目概览缓存“约 10 分钟”，代码默认 6 小时（`JIT_OVERVIEW_CACHE_SECONDS` 可调，`backend/README.md` 亦写 6 小时）；因 OpenAPI 文件参与冻结哈希，本轮只记录漂移未改契约。
7. **PR 列表离线列表分页耗时 11.2 s**：3 次翻页点击与渲染合计（含脚本 0.8 s 步进等待）；刷新失败等待 8.6 s 单独计量。

## 5. 离线备用路线（仅测试进程断开外部依赖）

- 方法：不修改系统代理或全机网络。隔离后端进程环境：`HTTP_PROXY/HTTPS_PROXY/ALL_PROXY`（及小写）=`http://127.0.0.1:9`，`NO_PROXY=127.0.0.1,localhost,::1`；`JIT_GIT_PROXY=http://127.0.0.1:9`；临时 `GIT_CONFIG_GLOBAL` 将 `http.proxy`/`https.proxy` 指向同一死端口，防止 Git 子进程直连；`run_demo.py` 仅在离线模式前把隔离副本中 `claude-scholar` 的 `repository_overview.fetched_at` 置为 `2026-01-01T00:00:00Z` 以验证过期缓存回退（`data/offline-setup.json`）。
- 结果：14/14 步通过（见第 2 节）。
  - **本地真实回放**（同在线步骤，全部通过）：登录、数据 SZZ/质量/明细、训练实验与冻结测试评估、校准模型详情、批量预测（真实本地推理）+ 归因生成 + 预测评估、分支提交风险与已保存解释、趋势视图、core PR 行级分色/面板、commons-cli PR 只读预览规则命中/模板示例/进入工作单/AI 前置提示（`请先在个人中心接入自己的 DeepSeek API Key`）、算法库多语言证据、IDE 插件页、管理端模型/报告/数据集详情（管理端在离线模式下同样工作）。
  - **缓存/快照回退**：`claude-scholar` 概览显示“显示上次缓存的概览（读取于 2026-01-01 08:00），GitHub 暂时不可用。”；`vuejs/core` PR 列表读取已结束第 4 页缓存（`#16546` 保留），点击「刷新 PR 列表」后显示“远端检查未完成（PR_SOURCE_UNAVAILABLE）；以下是上次缓存，缺失条目不能认定为已关闭。”与「重试检查」，列表缓存不丢失。截图 `screenshots/offline/12-project-overview.png`、`screenshots/offline/21-offline-pr-refresh.png`。
  - **跳过**：GitHub 刷新成功路径（刷新仓库信息/同步 PR 列表/重新拉取快照）、分支更新检查、新采集/从仓库构建、新分支或 PR 分析、GitHub Check 发布、真实 DeepSeek 调用。离线时不伪造这些步骤；在线模式亦未触发需写入 GitHub 的发布动作。

## 6. SYS-002 / 移动端 LCP 复核（不改写旧证据）

在整合候选基线 `51cab4f3` 的生产构建上，用 `system_test/performance/scripts/prepare_environment.py` 新建隔离环境（独立 SQLite、模型副本、数据集、1853 条固定批次与一次性账户；后端 18090、预览 18091），按原有脚本与门槛重跑（不修改旧证据目录）：

- 构建包体（`data/sys002-recheck/build.txt`）：入口 `index-DFktqCdu.js` **292.19 KB 原始 / 89.43 KB gzip**（优化前基线的入口约 657 KB 见旧证据）；首屏共享 `icons-core-BEUUoESM.js` 22.07 KB / 8.18 KB gzip、`icons-B8e_YGXs.js` 10.26 KB / 3.36 KB gzip；CSS `index-DiYDaI0u.css` 129.08 KB / 22.57 KB gzip；最大分块为按需加载的 `EChartCanvas-4oA92BCG.js` 588.16 KB / 199.62 KB gzip，不在首屏请求。
- Lighthouse（移动 4G/4×CPU 与桌面 1440×900/10 Mbps，各 3 次，`data/sys002-recheck/lighthouse-medians.json`）：

| 页面 | 预设 | LCP 原始三次 (ms) | LCP 中位数 (ms) | FCP / TBT / CLS | 分数 | 请求 / 字节 |
|---|---|---|---:|---|---|---:|
| 登录 | 移动 | 938.94 / 930.99 / 1457.65 | **938.94** | 938.94 / 65.5 / 0 | 1 | 11 / 183,858 |
| 登录 | 桌面 | 272.56 / 259.71 / 269.67 | **269.67** | 269.67 / 0 / 0 | 1 | 11 / 183,858 |
| 数据 | 移动 | 2312.69 / 2362.75 / 2247.36 | **2312.69** | 925.71 / 87.5 / 0 | 0.98 | 77 / 368,413 |
| 数据 | 桌面 | 602.04 / 584.65 / 671.85 | **602.04** | 265.17 / 0 / 0 | 1 | 77 / 368,413 |
| 结果 | 移动 | 2469.56 / 2536.78 / 2415.88 | **2469.56** | 934.43 / 289.5 / 0 | 0.91 | 72 / 367,646 |
| 结果 | 桌面 | 612.14 / 591.31 / 715.19 | **612.14** | 262.63 / 0 / 0 | 1 | 72 / 367,646 |

  - 三个页面移动 LCP 中位数均低于 2,500 ms（结果页中位数 2,469.56 ms；原始 3 次中第 2 次 2,536.78 ms 略高于门槛，中位数达标）；桌面端全部低于 2,500 ms。
  - `contentCheckAllPassed=true`（6/6 场景，三轮均通过）：登录页表单；数据页标题/来源/元数据/标签限制/质量评价/SZZ/固定数据名；结果页完整 50 行、`1–50 / 1,853` 分页、结果边界与预测记录侧栏。
  - 与 #165 复核证据（`optimize-mobile-lcp-performance-recheck`）对比：移动中位数 933.89 → 938.94（登录，+5.05 ms）、2254.12 → 2312.69（数据，+58.57 ms）、2392.30 → 2469.56（结果，+77.26 ms）；桌面 259.15 → 269.67、612.20 → 602.04、637.11 → 612.14。均为本机隔离模拟口径的少量波动，未引入新依赖或改变预设/门槛；旧证据未改写。
- 真实浏览器完整内容可见/可交互（`frontend_full_content.mjs`，不做 Lighthouse 限速，3 次中位数，`data/sys002-recheck/full-content-medians.json`）：

| 页面 | 移动完整内容/可交互 (ms) | 桌面完整内容/可交互 (ms) | 交互验证 |
|---|---:|---:|---|
| 登录 | 214.1 / 214.1 | 218.7 / 218.7 | 3/3 通过 |
| 数据 | 1,279.9 / 784.3 | 1,097.9 / 787.1 | 3/3 通过（打开数据明细） |
| 结果 | 926.3 / 926.3 | 961.1 / 961.1 | 3/3 通过（翻页到 51–100 / 1,853） |

  完整内容时间保留真实交互代价：数据/结果页全部内容较首屏 LCP 慢（自然分块与首屏后挂载），仍 <1.3 s，未以推迟核心内容换取指标。
- 交互耗时回归（`frontend_interactions.mjs`，`data/sys002-recheck/interactions.json`，3 次）：上传确认 → 已完成且数据可见中位 **2,003 ms**（受理中位 52 ms，状态 202×3，三次 2,003/1,960/2,045 ms；#165 复核中位 2,113 ms / 候选证据 2,050 ms）；开始批量预测 → 结果记录可见中位 **892 ms**（创建中位 795 ms，状态 201×3，三次 992/892/828 ms；#165 复核 793 ms / 候选证据 465 ms，均为本地隔离口径波动）。完整交互代价保留，未用删功能或省略加载换指标。
- 本轮复核目录：`data/sys002-recheck/`（`lighthouse-medians.json`、`full-content-medians.json`、`interactions.json`、`build.txt`）。原始历史证据目录保持原样。

## 7. CI 真实状态与人工缺口

- 通过公开 GitHub API 只读查询 `Sahier-hao/JIT`：
  - 候选分支 `phase3-integration-candidate` 头部 `51cab4f3…` 最近一次 `Continuous regression`（run `49973334548`，2026-12-17T04:08Z）为 **completed failure**：失败步骤 `Integration test delivery audit`；`report` 因 54 个新增接口（324 场景）尚未人工复核返回非 0（机器检查通过、`humanReviewComplete=false`），后端关键测试步骤成功，前端与 VS Code 扩展测试步骤被跳过；同提交 `Commit analysis report`（run `49973334341`）成功。
  - 本 PR 草稿分支 `q5-demo-walkthrough-evidence` @ `f0906aef` 的 `Continuous regression`（run `50011105418`，2026-12-17T08:32Z）同样为 **completed failure**，失败步骤只有 `Integration test delivery audit`：`run-cases` 1194/1194 通过，`report` 输出 `passed=false, machineChecksPassed=true, humanReviewComplete=false, machineProblems=0, humanReviewProblems=54` 并退出码 1；`Key backend tests` 成功；`Frontend install, typecheck, unit tests and build` 与 `VS Code extension tests` 因前序失败被跳过；同提交 `Commit analysis report`（run `50011105436`）成功。新增 54 项人工复核未代签、未修改 `review-template.json` 或报告。
- #166 的 54 个操作/324 个场景保持待人工复核，未代签、未修改 `review-template.json` 或报告；本次未改动 #166 或任何已合并 PR。
- 真实 DeepSeek 调用缺凭据：`user_deepseek_key` 为 0 行，隔离副本 AI 面板仅显示“请先在个人中心接入自己的 DeepSeek API Key”；#155 的真实调用验收仍待用户提供测试密钥，未用模拟响应冒充真实调用。
- 本任务本地检查（`data/checks/`，最终版本复跑；首轮失败输出保留）：
  - 前端静态：`npm run typecheck && npm run check:api-types && npm run lint && npm run check:styles && npm run check:modules` → exit 0（lint 仅既有/拆分文件警告）；记录 `frontend-static.txt`。
  - 前端定向 vitest：`DatasetRowsTable.test.tsx`、`PullRequestPreview.test.tsx` → 6 passed。
  - 前端全量（首轮失败与调查）：`npm test -- --maxWorkers=2` → **852 passed / 1 failed**（`src/app/ProductWorkspace.test.tsx` 第一项在整套并行负载下 15 s 超时；原始输出保留在 `frontend-vitest.txt`）；单独复跑该文件 **8/8 passed**（`frontend-vitest-productworkspace-rerun.txt`，27.76 s，首项 5.9 s / 次项 7.6 s）。该文件默认 `testTimeout=15000`，而首项内部 `findByRole(..., { timeout: 20000 })` 的等待上限为 20 s；首轮全量（16:09:49 起，766.82 s）期间同时运行了后端定向 pytest（`backend-targeted.txt`，耗时 58.29 s，16:11:39–16:12:37），并发加载下首项渲染等待超过 15 s 上限。未修改测试断言或超时；`npm test -- --maxWorkers=4` 全量重跑 → **112 files / 853 passed（412.65 s），exit 0**（`frontend-vitest-full-rerun.txt`；ProductWorkspace 8 tests 21207 ms）。
  - 后端定向：`pytest tests/test_user_predictions.py tests/test_pr_line_ranking.py tests/test_pr_check.py -q`（带 `--basetemp`）→ 32 passed，exit 0；本轮最终版本复跑 `32 passed in 28.11 s`（`prediction-explanation-pr-review-regression.txt`）。
  - 后端全量（最终版本，隔离环境）：使用项目 venv（Python 3.14.2、PyTorch 2.14.1+cpu）、只读作者夹具副本 `backend/.cache/author-repos`、与 `backend/artifacts/baseline` 同源的 `backend/artifacts/reproduction` 副本与一次性 basetemp/临时库执行 `pytest -q` → **1639 passed, 2 skipped, 4 warnings in 1900.61 s (0:31:40)，exit 0**（`backend-full.txt`）。跳过 2 项既有环境条件：`tests/test_catalog_api.py:552`（隔离工作树无正式目录库）与 `tests/test_deepseek_secrets.py:294`（Windows POSIX 权限用例）；4 条 warning 为既有 openpyxl/deprecation 告警。首次准备夹具时曾用当前代码重建 `reproduction`（split 含 `admission` 字段），与既有 `baseline` 的 split 结构不一致导致 `test_local_frozen_runs_still_verify_and_reproduce` 失败；改用与 baseline 同源的既有 `reproduction` 副本后复测通过，未修改产品代码或测试。
  - 课程验收 19 项（最终版本，隔离验收环境）：`JIT_PYTHON=<PROJECT_BACKEND>/.venv/Scripts/python.exe node acceptance_test/scripts/run_acceptance.mjs` → Playwright **19/19 passed（4.8 m）**，exit 0；指标复算 `matchesRecomputation=true`、`accuracyMatches=true`（阈值 0.50、1,358 条、tp=231/fp=128/tn=759/fn=240、acc=0.729013，重算与 API 最大差 0）；文档命令、文档链接、OpenAPI、交付物盘点与版本对照退出码均 0（`acceptance-19.txt`）。运行写入被忽略的 `acceptance_test/execution_records/` 与 `backend/.cache/acceptance-runtime/`，未改写 `docs/evidence/acceptance-test-20261217-integrated/`、`acceptance-test-20261217/` 或其他旧验收证据。
  - 预测解释与 PR 审查回归（最终版本，隔离 e2e）：`scripts/e2e.mjs predictions` 1 passed（2.5 m，覆盖单条/批量同分、显式保存解释、评估交接）；PR 回归 `line-ranking` 1 passed（46.8 s）、`java-rules-suggestions` 1 passed（47.8 s）、`guided-evidence` 1 passed（39.8 s）；后端定向 32 passed。**既有失败保留**：`scripts/e2e.mjs multi-method-explanations` 1 failed（`e2e/explanation-methods.spec.ts:93` 断言“带符号贡献（概率变化）”，而 `repositoryExplanation.ts` 的 `unitLabel(probability)` 自 `f5f18cfb`（#154）起为“分数变化”；两文件相对基线 `51cab4f3` 无 diff，该专用项目不在 CI 关键浏览器清单中，本次未修改产品文案或断言）。见 `prediction-explanation-pr-review-regression.txt`。
  - 三项修复前后复核：基线 `51cab4f3` 源码下分别复现 DatasetRowsTable 2 项失败（“服务返回的数据与约定不一致，未展示结果”）、`reopened["threshold"]` 的 `KeyError: 'threshold'`、以及误请求 `/line-ranking` 的断言失败；最终版本分别 2 passed、1 passed、4 passed（联合 6 passed）。见 `fix1-dataset-rows-before-after.txt`、`fix2-prediction-explanation-before-after.txt`、`fix3-pr-review-before-after.txt`。
  - Ruff 全量与基线核对：在 `backend/` 对当前版本与基线 `51cab4f3`（`git archive` 提取目录）分别执行 `ruff check --no-cache --output-format concise .` → 两者均 exit 1、365 条错误，错误集合新增 0 / 减少 0；本次改动涉及文件仍为 3 条既有未改行问题（`user_predictions.py:1023` 未使用变量、`test_user_predictions.py:238/522` 导入排序；原 `ruff.txt` 保留），新增演示脚本 0 错误（`ruff-baseline-vs-current.txt`）。未做无关重构。
  - 文档与规格门禁（文档更新后复跑）：`check_docs_links.py` 通过；`check_openapi_paths.py` 通过（199 个操作均在人工契约或空缺口清单）；`openspec validate --all` 与 `--strict` 均 64 passed / 0 failed（`openspec-validate.txt`）。
  - 浏览器全流程验证：见第 2 节（在线 13 步、离线 14 步真实操作与截图）；离线第 14 步整步 19,918 ms，答辩脚本第 9.3 节已建议现场直接走已有缓存与离线截图，不现场等待强制刷新。

## 8. 复跑入口（路径占位符）

```bash
# 1. 当前工作树构建前端（需要 node 与前端依赖）
cd <REPO>/frontend && npm run build

# 2. 制备隔离脱敏副本（只读打开正式库；不写正式目录）
python <REPO>/docs/evidence/demo-walkthrough/scripts/prepare_isolated.py \
  --code-backend <REPO>/backend --source-backend <FORMAL_BACKEND> --root <DEMO_ROOT>

# 3. 在线 + 离线走查（自动起停自己的回环服务；离线仅进程级断网）
python <REPO>/docs/evidence/demo-walkthrough/scripts/run_demo.py \
  --root <DEMO_ROOT> --source-backend <FORMAL_BACKEND> --mode both

# 4. 证据文本脱敏自检与定向测试
python <REPO>/docs/evidence/demo-walkthrough/scripts/check_evidence_redaction.py
cd <REPO>/frontend && npx vitest run src/features/datasets/mydata/DatasetRowsTable.test.tsx src/features/reviews/components/PullRequestPreview.test.tsx
cd <REPO>/backend && python -m pytest tests/test_user_predictions.py tests/test_pr_line_ranking.py tests/test_pr_check.py -q --basetemp=<TMP>

# 5. SYS-002 性能复核（独立隔离环境；端口按本机空闲端口替换）
python <REPO>/system_test/performance/scripts/prepare_environment.py --root <PERF_ROOT>
# 启动隔离后端（18090）与生产预览（18091），provision 后运行：
node <REPO>/system_test/performance/scripts/frontend_repeat.mjs --base-url http://127.0.0.1:18091 \
  --context <PERF_ROOT>/context.json --tool-node <PERF_TOOL_ROOT>/node --frontend <REPO>/frontend \
  --out <PERF_ROOT>/results/lighthouse --runs 3
node <REPO>/system_test/performance/scripts/frontend_full_content.mjs --base-url http://127.0.0.1:18091 \
  --context <PERF_ROOT>/context.json --frontend <REPO>/frontend --out <PERF_ROOT>/results/full-content --label recheck --runs 3
node <REPO>/system_test/performance/scripts/frontend_interactions.mjs --base-url http://127.0.0.1:18091 \
  --context <PERF_ROOT>/context.json --frontend <REPO>/frontend --out <PERF_ROOT>/results/interactions
```

前置条件：本机 `node`、Chrome（路径由 `DEMO_CHROME`/`CHROME_PATH` 指定，默认常见安装路径）、SYS-002 工具结点（含 `lighthouse` 与 `chrome-launcher`）与 `python-multipart` 等环境依赖；`run_demo.py` 的一次性账户口令只保存在 `<DEMO_ROOT>/runtime/credentials.json`，不打印、不入库。

## 9. 目录

- `scripts/prepare_isolated.py`：只读备份、脱敏、镜像数据集/模型/材料（清单不重写）。
- `scripts/run_demo.py`：隔离后端/前端预览编排、一次性账户、在线/离线两种模式、结果汇总。
- `scripts/walkthrough.mjs`：Playwright 逐步走查、截图、计时与断言（online/offline）。
- `scripts/check_evidence_redaction.py`：证据文本脱敏与结果一致性自检。
- `data/isolation.json`、`data/redaction-check.json`、`data/offline-setup.json`、`data/run-summary.json`。
- `data/walkthrough-online.json` / `walkthrough-offline.json` 与日志：逐步结果与去敏片段。
- `screenshots/online/`（28 张）、`screenshots/offline/`（29 张）：真实隔离副本截图（`demo-user`/`demo-admin`；公开仓库与公开数据集/模型 ID；不含口令/密钥、私有仓库信息）。
- `data/sys002-recheck/`：SYS-002 复核中位数、构建包体输出与交互数据。
- `data/checks/`：前端静态、定向/全量 vitest、后端定向、ruff、文档与 OpenSpec 门禁的真实输出（已去敏本机绝对路径）。

## 10. 脱敏说明

- 本目录与 `docs/演示脚本.md` 不含 API Key、会话 Cookie、账户口令、真实账户名、数据库行、模型权重、私有仓库名称/URL/统计或本机绝对路径；路径与端口以 `<REPO>`、`<FORMAL_BACKEND>`、`<DEMO_ROOT>`、`<PERF_ROOT>` 等占位符或回环 URL 表示。
- 截图中的账户仅为隔离副本一次性账户 `demo-user`/`demo-admin`；模型、数据版本与提交 SHA 均为公开仓库/公开 ID（正式库真实记录）；预测批次与工作单仅存在于隔离副本。
- 一次性口令和正式账户别名映射只保存在本机 `<DEMO_ROOT>/runtime/`，未复制进仓库；`data/redaction-check.json` 记录文本证据自检结果（扫描文件数、问题列表为空、online/offline 步数与断言全部通过）。
