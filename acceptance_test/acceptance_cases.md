# 验收测试用例与执行台账

> 产品基线：`main` @ `4153caf6110af330ac66d7b30ce8118bcf90d640`；执行分支：`acceptance-stage2-tooling-docs-regression`（仅验收工具/用例/文档/证据变化，未包含未合入的 #158/#161）。
>
> 执行日期：2026-12-17（本地时间）。执行环境：生产构建（`npm run build` + `vite preview`，端口 4283）＋ 隔离 FastAPI（端口 4284）＋ 独立 SQLite ＋ 仓库内置模型包恢复的 17 个模型副本 ＋ 1,358 条冻结测试分区。浏览器：Microsoft Edge（Playwright Chromium 通道），桌面 1440×900、窄屏 390×844。
>
> 来源标注规则：`[AI生成]`＝大模型生成后直接采纳，人工仅做格式调整；`[AI生成-人工修改]`＝AI 初稿后人工修改断言或场景；`[手写]`＝完全人工编写。**本批用例全部为 `[AI生成]`，人工审核状态为“待组员逐条审核”；核心断言需组员按 AI-R4 逐条复核后才可签署。**

## 一、汇总

| 类别 | 用例数 | 已执行 | 通过 | 不通过 | 未执行 |
|---|---:|---:|---:|---:|---:|
| 功能验收 | 10 | 10 | 10 | 0 | 0 |
| 数据验收 | 4 | 4 | 4 | 0 | 0 |
| 界面验收 | 5 | 5 | 5 | 0 | 0 |
| 指标复算 | 1 | 1 | 1 | 0 | 0 |
| 文档验收 | 4 | 4 | 1 | 3 | 0 |
| **合计** | **24** | **24** | **21** | **3** | **0** |

- 核心功能（登录、导入、模型选择与身份、单条/批量预测、结果、导出、错误恢复、评估、数据一致性、账户隔离、桌面与窄屏可用性、键盘操作）：17 条，通过 17 条，通过率 100%。
- 非核心功能（项目分支分析、用户训练与模型登记、文档中心浏览）：3 条，通过 3 条，通过率 100%。
- 文档验收：DOC-002 通过；DOC-001（README 第 41 版 vs 代码第 57 版）、DOC-003（1 处死链）、DOC-004（交付物盘点存在历史/未合入/待签/缺失）不通过。按课程“文档完整”条件，当前不满足。
- 未执行项与前置条件缺口见 `defect_residual.md` 第三节；不计入上表“未执行”。

## 二、用例台账

| 编号 | 类别 | 对应需求／验收标准 | 核心/非核心 | 前置条件 | 操作步骤（用户视角） | 预期结果 | 实际结果 | 结论 | 证据 | 缺陷 | 来源 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| AC-F-01 | 功能 | R-01 用户账户；课程核心流程“登录” | 核心 | 隔离环境、未注册账户 | 打开登录页 → 注册新账户 → 退出 → 用错误密码登录 → 用正确密码登录 | 注册后进入项目页；错误密码有可读提示且不进入；正确密码恢复进入 | 注册成功进入“项目”；错误提示“账户名或密码不正确”；重新登录成功 | 通过 | [login.json](../docs/evidence/acceptance-test-20261217/functional/login.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-01-01-login.png) | — | [AI生成] |
| AC-F-02 | 功能 | R-02 数据导入；课程“数据上传”与异常输入 | 核心 | 已登录 | 我的数据 → 导入数据集 → 先选错误表头 CSV → 再换合法 CSV → 等待导入完成 → 查看版本 | 错误表头显示原因且不导入；换文件后可成功；质量统计可核对 | 错误提示“表头未匹配到可导入的规范。”；合法文件登记 1 个版本，原始 9 行、纳入 6 行、正例 3，三类排除各 1；上传哈希一致 | 通过 | [import-dataset.json](../docs/evidence/acceptance-test-20261217/functional/import-dataset.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-02-02-dataset-detail.png) | — | [AI生成] |
| AC-F-03 | 功能 | R-03/R-04/R-05 选模型并批量预测 | 核心 | 已导入 6 行数据版本 | 缺陷预测 → 选择数据版本 → 选择“逻辑回归 · 六字段” → 开始批量预测 → 查看结果 | 请求模型与结果模型一致；6 条记录出分；结果页显示模型、schema、运行 | POST 与响应 `modelId` 均为 `5b608a1c…`，`runId` 一致；6 条；首行 `0.0200` | 通过 | [prediction-batch.json](../docs/evidence/acceptance-test-20261217/functional/prediction-batch.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-03-01-batch-result.png) | — | [AI生成] |
| AC-F-04 | 功能 | R-04 单条预测与批量同分 | 核心 | 已有批量批次 | 新建预测 → 单条预测 → 搜索该记录 → 选用 → 开始单条预测 | 单条结果与批量同一记录分数一致 | 同一记录批量 API `0.0199805318…`，界面 4 位小数 `0.0200`，单条 `0.0200` | 通过 | [single-prediction.json](../docs/evidence/acceptance-test-20261217/functional/single-prediction.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-04-01-single-result.png) | — | [AI生成] |
| AC-F-05 | 功能 | R-06 刷新与历史重开 | 核心 | 已有批量批次 | 打开批次 → 刷新页面 → 回到预测页 → 从“预测记录”重开该批次 | 刷新后分数不变；重开不重新推理 | 刷新前后均 `0.0200`；刷新期间预测 POST 为 0；历史重开成功 | 通过 | [reopen.json](../docs/evidence/acceptance-test-20261217/functional/reopen.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-05-01-refreshed.png) | — | [AI生成] |
| AC-F-06 | 功能 | R-07 导出结果 | 核心 | 已有批量批次 | 打开批次 → 导出 CSV → 打开文件核对 | 行数、分数、分类与界面/API 一致 | 6 行；表头含记录、分数、分类、标签、6 个特征；最大差值 `3.70e-9`（导出 8 位小数） | 通过 | [export.json](../docs/evidence/acceptance-test-20261217/functional/export.json)、[导出文件](../docs/evidence/acceptance-test-20261217/downloads/) | — | [AI生成] |
| AC-F-07 | 功能 | R-05/R-08 无标签 CSV 与错误恢复 | 核心 | 已登录、有兼容模型 | 批量来源切“无标签 CSV” → 上传缺列文件 → 再换合法无标签 CSV | 缺列提示；合法文件成功；无真实标签不伪造、不提供评估 | 提示“CSV 缺少入模字段：ld”；合法文件 2 行出分；显示“所有记录均无可用真实标签”，无“去评估” | 通过 | [unlabeled.json](../docs/evidence/acceptance-test-20261217/functional/unlabeled.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-07-02-unlabeled-result.png) | — | [AI生成] |
| AC-F-08 | 功能 | R-03 模型身份不被静默替换 | 核心 | 已导入数据、存在非默认模型 | 选择“决策树 · openstack-six-v1” → 批量预测 → 重开批次 | 请求、响应、结果页与重开都保持同一模型身份 | 请求与响应 `modelId=0dbe0a1a…`、`runId` 一致；界面显示运行前缀；重开一致 | 通过 | [model-identity.json](../docs/evidence/acceptance-test-20261217/functional/model-identity.json) | — | [AI生成] |
| AC-F-09 | 功能 | R-13 项目登记与分支分析 | 非核心 | 本地固定 Git 仓库、`JIT_SYNC_ALLOW_LOCAL=1` | 登记项目 → 分支分析 → 选择 14 维模型 → 开始分析 → 打开结果 | 分析完成；提交有真实分数；模型身份可核对 | 7 条提交全部出分；模型为当前仓库分析模型列表中的 `kamei14-git-v2` 模型（本次为 FT-Transformer） | 通过 | [project-analysis.json](../docs/evidence/acceptance-test-20261217/functional/project-analysis.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-09-01-branch-analysis.png) | — | [AI生成] |
| AC-F-10 | 功能 | R-14 用户训练与模型登记 | 非核心 | 共享 14 维数据版本 | 我的训练 → 选数据 → 选逻辑回归 → 开始训练 → 登记到模型库 → 查看模型库 | 训练成功；登记后模型属于本人且可查 | 任务 `succeeded`；登记模型 `mine=true`；切分 `temporal-70-15-15` | 通过 | [training-registration.json](../docs/evidence/acceptance-test-20261217/functional/training-registration.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-F-10-01-training-result.png) | — | [AI生成] |
| AC-D-01 | 数据 | R-10 上传数据对账 | 核心 | 已导入数据版本 | 数据版本详情 → 核对原始/纳入/正例/排除 → 对比 API 行与文件哈希 | 界面、API、源文件三者一致 | 原始 9、原始正例 4、纳入 6、正例 3；三类排除各 1；CSV SHA-256 `6155f38b…` 与上传一致 | 通过 | [upload-reconciliation.json](../docs/evidence/acceptance-test-20261217/data/upload-reconciliation.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-D-01-01-dataset-reconciliation.png) | — | [AI生成] |
| AC-D-02 | 数据 | R-10 界面/API/导出逐条一致 | 核心 | 已有批量批次 | 打开批次 → 逐行读取界面 → 取 API 明细 → 下载 CSV → 三方对比 | 记录集合、分数（按各自精度）、分类一致 | 6 条；界面与 API 4 位小数差 0；CSV 与 API 最大差 `3.70e-9`（8 位小数四舍五入） | 通过 | [consistency.json](../docs/evidence/acceptance-test-20261217/data/consistency.json) | — | [AI生成] |
| AC-D-03 | 数据 | R-09 固定分区评估与数据版本固化 | 核心 | 14 维模型与固定数据集 | 选择固定分区“测试集” → 批量预测 → 去评估 → 核对混淆矩阵 | 分区成员、模型、样本数、混淆矩阵可核对 | 明确选择 `kamei14-git-v2` 逻辑回归模型；1,358 条（471 正/887 负）；成员 `4147c223…`；混淆矩阵 TP231/FP128/TN759/FN240；Accuracy 72.90%、Precision 64.35%、Recall 49.04%、F1 55.66% | 通过 | [frozen-partition.json](../docs/evidence/acceptance-test-20261217/data/frozen-partition.json)、[评估截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-D-03-02-evaluation.png) | — | [AI生成] |
| AC-D-04 | 数据 | R-11 账户数据隔离 | 核心 | 两个普通账户、A 已有导入数据与批次 | A 登录 → 退出 → B 登录 → 看数据列表 → 直接访问 A 的版本与批次 | B 看不到 A 的数据；直接访问被拒绝；共享数据仍可见 | B 列表不含 A 版本；A 版本返回 403；A 批次返回 404；共享 14 维版本可见 | 通过 | [cross-account.json](../docs/evidence/acceptance-test-20261217/data/cross-account.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-D-04-01-cross-account-denied.png) | — | [AI生成] |
| AC-U-01 | 界面 | R-15 桌面页面完整性 | 核心 | 已登录 | 走查产品介绍、项目、我的数据、缺陷预测、模型库、我的训练、算法库、模型评估、文档、站内提醒 | 页面有标题与实质内容；无乱码；无页面级横向溢出；导航分组齐全 | 9 个路由全部通过；无替换字符；无横向溢出 | 通过 | [desktop-pages.json](../docs/evidence/acceptance-test-20261217/ui/desktop-pages.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-U-01-02-predictions-1440.png) | — | [AI生成] |
| AC-U-02 | 界面 | R-16 窄屏可用性 | 核心 | 已登录、有数据 | 390×844 下走查我的数据、缺陷预测、模型库、我的训练、算法库、文档；打开移动导航 | 无横向溢出；关键按钮可见；移动导航可进入缺陷预测 | 6 个页面无溢出；“导入数据集”“开始批量预测”可见；移动导航进入成功 | 通过 | [narrow-pages.json](../docs/evidence/acceptance-test-20261217/ui/narrow-pages.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-U-02-02-predictions-390.png) | — | [AI生成] |
| AC-U-03 | 界面 | R-17 空状态、校验与失败恢复 | 核心 | 新账户；已有批次表单 | 新账户看训练空状态；批量预测时拦截一次网络请求 → 看提示 → 再次提交 | 空状态可读；失败有提示；重试成功 | 显示“还没有训练记录”；错误提示可读；第二次提交成功进入结果页 | 通过 | [failure-recovery.json](../docs/evidence/acceptance-test-20261217/ui/failure-recovery.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-U-03-02-network-error.png) | — | [AI生成] |
| AC-U-04 | 界面 | R-18 键盘可达性 | 核心 | 已存在账户、未登录会话 | 仅用 Tab/Enter 完成登录 → 在“我的数据”用键盘打开导入对话框 → Esc 关闭 | 键盘可完成登录；对话框可开可关；焦点回到触发按钮 | Tab 到达账户名与密码；Enter 登录成功；Enter 打开、Esc 关闭；焦点回到“导入数据集”按钮 | 通过 | [keyboard.json](../docs/evidence/acceptance-test-20261217/ui/keyboard.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-U-04-01-keyboard.png) | — | [AI生成] |
| AC-U-05 | 界面 | R-19 文档中心与上下文帮助 | 非核心 | 匿名/已登录 | 打开产品文档 → 进入快速开始文章 → 搜索“召回” → 打开深链接 → 从缺陷预测点文档入口 | 文章、搜索、深链接、上下文帮助均可用 | 四组入口齐全；搜索 1 条结果；`?section=commit-score` 定位成功；文档入口在新标签页打开 | 通过 | [docs.json](../docs/evidence/acceptance-test-20261217/ui/docs.json)、[截图](../docs/evidence/acceptance-test-20261217/screenshots/AC-U-05-01-docs-section.png) | — | [AI生成] |
| AC-M-01 | 指标复算 | R-12 模型指标独立复算 | 核心 | 冻结模型产物与 1,358 条测试分区 | 用 joblib 加载模型 → 对 `test-input.json` 重新打分 → scikit-learn 复算 → 与产物指标、API 评估对照 | 复算与声明、API 完全一致 | 参考预测最大差 0；六项指标最大差 0；API 混淆矩阵与计数一致；Accuracy 72.90%、Recall 49.04%、ROC-AUC 76.55%、AP 62.90% | 通过 | [recomputation.json](../docs/evidence/acceptance-test-20261217/metrics/recomputation.json) | 阈值待确认（MET-01） | [AI生成] |
| AC-DOC-01 | 文档 | R-20 部署说明可执行 | 文档门禁 | 干净临时目录 | 按 README 执行 `catalog-init` → `serve` → `/api/health`；核对开发脚本与迁移版本 | 命令可执行；健康检查通过；文档版本与代码一致 | CLI 帮助、`catalog-init`（版本 57，内置包 9 模型/当前 schema 包 8 模型）、`serve` 健康检查、一键开发脚本与 README 命令说明均通过；README 写“第 41 版”，代码 `VERSION=57`，版本声明不一致 | 不通过 | [docs-commands.json](../docs/evidence/acceptance-test-20261217/docs/docs-commands.json) | DOC-001 | [AI生成] |
| AC-DOC-02 | 文档 | R-21 API 契约与真实路由一致 | 文档门禁 | 仓库源码 | 运行 `check_openapi_paths.py` | 真实路由全部出现在契约或已知缺口清单 | 通过：代码 199 个操作均在人工契约（145）或已知缺口清单（54）中 | 通过 | [openapi-paths.json](../docs/evidence/acceptance-test-20261217/docs/openapi-paths.json) | —（#158 严格契约未合入） | [AI生成] |
| AC-DOC-03 | 文档 | R-22 文档链接可解析 | 文档门禁 | 仓库源码 | 运行 `check_docs_links.py` | 所有相对链接目标存在 | 1 处死链：`docs/项目文件索引.md:731` 指向不存在的 `DatasetCurationDialog.tsx` | 不通过 | [docs-links.json](../docs/evidence/acceptance-test-20261217/docs/docs-links.json) | DOC-003 | [AI生成] |
| AC-DOC-04 | 文档 | R-23 四类测试交付物齐备 | 文档门禁 | 仓库源码 | 运行交付物盘点脚本 | 单元/集成/系统/验收四类交付物齐备且为当前版本真实证据 | 不通过：盘点 26 项中 9 present、7 historical、3 unmerged-branch、2 pending-signature、5 missing；人工事项 9 项中 4 missing、3 pending-signature、1 unmerged-branch、1 historical | 不通过 | [deliverables-inventory.json](../docs/evidence/acceptance-test-20261217/docs/deliverables-inventory.json)、[版本对照](../docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json) | DOC-004 | [AI生成] |

## 三、核心断言人工复核清单（待组员逐条签字）

按课程 AI-R4，以下断言必须由组员逐条复核；复核前不得把本台账当作最终验收结论。

1. AC-F-03/AC-F-08：请求体 `modelId` 与响应 `model.modelId`、`runId` 相同，且结果页显示同一模型。
2. AC-F-04：单条与批量同一记录分数一致（API 全精度 `0.0199805318…`，界面 4 位小数 `0.0200`）。
3. AC-F-06/AC-D-02：界面 4 位小数、API 全精度、导出 8 位小数三者的误差解释与容差 `5e-9`。
4. AC-D-03/AC-M-01：1,358 条测试分区的成员 SHA-256、正负例数、混淆矩阵与指标数值，以及显式选择 `kamei14-git-v2` 逻辑回归方法。
5. AC-D-04：账户隔离的 403/404 响应与共享数据可见性。
6. AC-F-10：训练产物的 `modelId` 属于当前账户，且模型库可见。
7. 文档验收 4 条（1 通过、3 不通过）的判定与 #158/#161 未合入分支对照是否接受为前置缺口。

## 四、证据、版本对照与复跑

- 运行工作区：`acceptance_test/execution_records/`（截图、下载文件、用例 JSON、Playwright JSON）。
- 脱敏持久证据：`docs/evidence/acceptance-test-20261217/`（含 `MANIFEST.sha256` 与 `verification.json`）。
- 文档门禁版本对照：`docs/evidence/acceptance-test-20261217/docs/doc-gates-by-version.json`；`#158 abd22927` 与 `#161 c8d57841` 均未合入，仅作只读对照，不宣称完成。
- 一键复跑：`node acceptance_test/scripts/run_acceptance.mjs`（默认重新生产构建；`--skip-build` 跳过构建；`--only <标题片段>` 只跑匹配用例）。
- 指标复算：`python acceptance_test/scripts/recompute_metrics.py --artifact-root <隔离模型根> --output acceptance_test/execution_records/metrics/recomputation.json`。
- 文档检查：`python backend/scripts/check_docs_links.py`；`python backend/scripts/check_openapi_paths.py`；`python acceptance_test/scripts/inventory_deliverables.py --output ...`；`python acceptance_test/scripts/compare_doc_gates.py --output ...`。
