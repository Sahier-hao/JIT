# 八路候选整合验证证据（phase3-integration-candidate）

本目录记录将 8 个并行 PR 整合到独立候选分支 `phase3-integration-candidate` 后的真实验证结果。候选分支从 `origin/main` `4153caf6110af330ac66d7b30ce8118bcf90d640`（核实为最新 main）建立，未合入 main、未审批、未代签、未关闭原 PR。

- 固定产品代码提交：`984f5449ae8070a1eecd1c76d61f6f2487cf98cd`（`fix(integration): 统一契约 LF 哈希口径并刷新集成案例`）
- 后续提交仅追加证据、规格、集成交付包与契约导出/验收工具修正；产品运行代码与 API 行为与上述提交一致。
- 环境：Windows 11 10.0.26300、Python 3.14.2、PyTorch 2.14.1+cpu、Node 24.13.0、npm 11.6.2、Chrome 159.0.8154.59、Lighthouse 13.7.0（位于临时工具目录，只读复用）。
- 测试使用一次性目录库、临时数据集/模型副本、隔离端口与临时目录；未写入正式库、正式模型目录或他人工作区。

## 1. 源头与合并提交

| PR | 源头提交（固定） | 作者 | 合并提交 | 说明 |
|---|---|---|---|---|
| #158 | `abd22927bc44f10ac678b5e9eb0e4672313a97af` | Sahier-hao | `d84e8670` | 文档契约、199 操作严格 OpenAPI、并发派生修复、集成案例 1194 |
| #159 | `8556ed0f183c565776849c9c5c9738dab65743af` | Sahier-hao | `93fff2ad` | 缺陷类型 v2 规则、盲测对照、CSV 流程原因去重、SZZ 界面 |
| #160 | `56d209d523aa70a7130a8ac7b6a7c27b14ceae0a` | Sahier-hao | `9408e99e` | 多语言统一交集与统计区间、rigor 严格 OpenAPI 契约、PD-21 |
| #161 | `c8d57841cb019deec05fd1b75846a27b53beac8f` | tide | `deef2e35` | 预测输入错误 422 契约、功能测试 FT-01～45 |
| #162 | `67e1baa54855d51037dc105473a24b55a1d5ab9b` | Sahier-hao | `7c7e03ad` | 安全材料离线核验与整改台账（不执行真实扫描） |
| #163 | `a02c9e381c3170601bc3b12072f742a3f6d77548` | Sahier-hao | `05ba0763` | 功能测试补充 FS-01～13 与冻结证据 |
| #164 | `8a8371d0a658a5c0d28a1420a4542f260e5058ee` | Sahier-hao | `905c7740` | 验收工具、隔离验收环境与基线验收证据 |
| #165 | `16b5ff84c75de0617a68846333e2368b926d7f2f` | Sahier-hao | `43d5ef5b` | 移动端 LCP 优化、首屏预取生命周期与完整内容测量 |

8 个源头提交均为候选分支祖先（`git merge-base --is-ancestor` 逐项为真），作者、提交历史与原有证据目录保持原样。

## 2. 冲突与语义核查处置

- `frontend/src/lib/api-generated/index.ts`（合并 #160 唯一文本冲突）：从合并后的 `docs/api/openapi.yaml` 运行 `npm run types:api` 重新生成；`types.gen.ts` 自动合并结果与生成结果一致，`npm run check:api-types` 通过。
- `.gitattributes`（合并 #165 文本冲突）：同时保留 #163 `docs/evidence/functional-supplement-tests/** -text` 与 #165 `docs/evidence/optimize-mobile-lcp-performance-recheck/** -text`；并在 `984f5449` 为 `docs/api/openapi.yaml` 与 `docs/api/openapi.generated.yaml` 增加 `-text` 固定 LF 字节。
- `backend/jit_baseline/services/user_api.py`（#158 与 #161 自动合并）：保留 #158 的用户删除/并发派生串行与名额回调，同时采用 #161 的 `INPUT_INVALID`/422 映射；`test_user_predictions.py`、`test_curation_concurrency.py` 等 73 项定向回归通过。
- `backend/jit_baseline/ml/datasets.py`（#158 与 #159 自动合并）：保留唯一临时文件加硬链接原子登记，同时校验缺陷类型规则版本属于已登记规则集合；缺陷类型与并发派生定向回归通过。
- `docs/当前产品.md` 与 `openspec/specs/product-documentation/spec.md`（#158/#159/#160）：合并后同时保留缺陷类型 v2、多语言统一交集/区间说明与 199 操作/1194 案例说明；PD-16、PD-17、PD-18、PD-19、PD-20、PD-21、PD-22 无重复编号，PD-21 按 #160 修订与原多语言条目相邻。
- #159 与 #165 的 SZZ/路由：`SzzFlowPanel` 的规则版本/筛选/原因去重与 #165 的懒加载、首屏预取和路由生命周期共同通过浏览器 `szz-acceptance.spec.ts`（4 passed）。
- #160 rigor 严格结构：`docs/api/openapi.yaml` 中 15 个 `MultilanguageRigor*` 严格对象通过 `test_multilanguage_openapi_contract.py` 与 `verify_openapi_contract.py`（3 仓库、15 方法、6 基线、4 个反例全部拒绝）；FastAPI 快照重新导出与仓库快照一致。
- LF 哈希口径：OpenAPI LF SHA-256 为 `7bbce0a80c287d90dab37a2c19db661629d790040aaf8f6862a7663223093fa0`（与 #160 合并检查记录一致）；从合并契约重新生成案例目录后，除 `generatedAt` 与 `sourceSha256` 外 1194 条案例结构完全一致；矩阵、报告与交付包均绑定同一摘要。
- #164 盘点整合后真实状态：`unmergedBranches=[]`；系统功能用例 `pending-signature`（缺“来源”列）、执行记录 `present`；补充测试 `pending-signature`（人工复核待签）；安全材料 `directory-only`（仅脚手架，无真实报告）；集成报告在刷新后为 `pending-signature`（`humanReviewComplete=false`，缺 54 项人工复核）；DOC-001/DOC-002/DOC-003 通过，DOC-004 仍不通过（待人工材料与旧版本交付物）。
- 人工复核边界保持不变：`integration_test/provenance/review/review-template.json` 与基线逐字节一致（忽略换行），保留 145 个已签操作、870 个 accepted 场景；新增 54 个操作（324 场景）保持待签，未代签、未放宽。

## 3. 验证命令与真实结果

| 套件 / 检查 | 命令（入口） | 真实结果与退出码 | 详细输出 |
|---|---|---|---|
| 后端完整 pytest | `cd backend && .venv/Scripts/python.exe -m pytest -q --basetemp=<TMP>` | `2 failed, 1606 passed, 2 skipped, 4 warnings in 1703.54s`，exit=1；失败 1 为缺忽略夹具 `.cache/author-repos`（只读复制后复跑 `test_author_repro.py` 13 passed/24.02s）；失败 2 为既有 `test_model_policy.py` v7 升级测试（相关文件相对 4153caf6 无改动，SQLite 3.50.4 重放迁移 013 报 `no such table: main.user_account`） | `commands/backend-tests.txt` |
| 前端静态检查与构建 | `npm run typecheck && npm run check:api-types && npm run lint && npm run check:styles && npm run check:modules && npm run build` | 全部 exit=0；API 类型与 OpenAPI 一致；样式 4 表/0 待迁移；模块边界 398 文件/1 入口；生产构建通过 | `commands/frontend-checks.txt` |
| 前端全量 vitest | `cd frontend && npm test -- --maxWorkers=2` | `Test Files 112 passed (112)`、`Tests 852 passed (852)`，642.92s，exit=0 | `commands/frontend-vitest.txt` |
| 课程单元测试与覆盖率 | `pytest -c pytest.sprint2.ini tests/test_sprint2_unit_core.py --basetemp=<TMP>`；`npm run test:unit:sprint2`；`validate_sprint2_unit_inventory --require-sources` | 后端 144 passed/6.69s、行覆盖 80.64%（629/780，分支 68.28%）；前端 53 passed、行覆盖 96.26%（103/107，分支 83.24%）；inventory 校验 exit=1（既有未分类用例，见未决事项） | `commands/unit-tests.txt` |
| 集成测试交付 | `python backend/scripts/integration_delivery.py generate-cases / run-cases / build-matrix / report / package / verify-package` | `run-cases` 1194 passed / 0 failed，exit=0（949s）；矩阵 passed=true / 199 操作 / 1194 案例 / problems=[]；报告 machineChecksPassed=true、machineProblems=0、humanReviewComplete=false、humanReviewProblems=54，exit=1（人工复核门禁）；`package` fileCount=41；`verify-package` passed=true / problems=[]，exit=0；案例重新生成前后仅 `generatedAt` 与 `sourceSha256` 变化 | `commands/integration-delivery.txt`、`commands/cases-regenerate-diff.txt`、`commands/review-preserved.txt` |
| 系统功能测试 #161 FT-45 | `node system_test/functional/scripts/run_functional.mjs` + `run_functional_pr.mjs` | 先 43/43，再合并 FT-44/45 后总计 45/45 通过、0 失败，exit=0；运行结果写入临时副本后已恢复原 PR 交付文件，未覆盖历史证据 | `commands/functional-ft45.txt` |
| 功能测试补充 #163 FS-01～13 | `node system_test/functional_supplement/scripts/run_core.mjs` + `run_preview.mjs` | 核心 8/8 通过、预览 5/5 通过，合计 13/13、0 失败，exit=0；运行结果写入临时副本后已恢复原 PR 交付文件 | `commands/functional-fs13.txt` |
| SZZ 浏览器 e2e | `npx playwright test --project=issues-acceptance e2e/szz-acceptance.spec.ts --reporter=line`（隔离端口 18875/18874） | `4 passed (4.8m)`，exit=0 | `commands/szz-e2e.txt` |
| 验收 #164 | `node acceptance_test/scripts/run_acceptance.mjs`；`package_evidence.py --target docs/evidence/acceptance-test-20261217-integrated` | Playwright 19 passed（约 4.9 分钟），exit=0；24 项核验摘要 23 通过/1 不通过（AC-DOC-04）；指标独立复算最大差 0 且 API 一致；DOC-001/002/003 通过、DOC-004 不通过；新证据包 65 个文件（MANIFEST.sha256 列 64 项） | `commands/acceptance-candidate.txt`、`docs/evidence/acceptance-test-20261217-integrated/` |
| 安全离线材料 #162 | `python system_test/security/scripts/verify_security_evidence.py --root . --format text/json`；`pytest system_test/security/tests` | 核验器如实返回 sonarqube/zap=missing、ready=false、台账 0 条、exit=1；合成测试 21 passed/8.77s，exit=0；未运行真实扫描、未创建占位报告 | `commands/security-offline.txt` |
| 多语言证据 | `python docs/evidence/improve-multilanguage-rigor/verify_evidence.py ...`；`verify_openapi_contract.py` | 两命令 exit=0；`capabilitiesMatch=true, intervals=60, methods=15, prComplete=3, repositories=3`；rigor 当前与旧报告有效、4 个反例全部拒绝、`openapiSha256=7bbce0a8…` | `commands/multilanguage-evidence.txt` |
| 性能 #165 | 隔离环境 `frontend_repeat.mjs`（Lighthouse 3 轮）、`frontend_full_content.mjs`（真实 Chrome 3 轮）、`frontend_interactions.mjs`（无并行负载） | Lighthouse 移动 LCP 中位数：登录 1526.11 / 数据 2233.32 / 结果 2460.83 ms；桌面：253.89 / 572.43 / 571.21 ms；CLS 均 0，六场景 contentCheck 三轮通过；真实浏览器完整内容可交互中位数：登录 214.5/197.4、数据 1218.0/1262.4、结果 855.6/864.3 ms，交互 18/18 通过；上传完成中位 2050 ms、预测可见中位 465 ms | `commands/performance.txt`、`performance/`、`screenshots/candidate-*.png` |
| OpenSpec 与文档 | `openspec validate --all --no-interactive`；`--strict`；`check_docs_links.py`；`check_openapi_paths.py`；`export_openapi.py` 快照逐字节比较 | 非 strict `63 passed, 0 failed`，exit=0；strict `59 passed, 4 failed`（均为既有/源分支长 Requirement 文本 warning）；文档链接通过；199 操作均在人工契约；FastAPI 快照重新导出与仓库文件逐字节一致（174 路径，SHA-256 `34bfa58c…`） | `commands/openspec-docs.txt` |
| 版本与祖先 | `git rev-parse HEAD`、`git merge-base --is-ancestor` 逐项 | 候选产品提交 `984f5449ae8070a1eecd1c76d61f6f2487cf98cd`；8 个源头提交均为候选祖先；所有合并提交与作者历史保留 | `commands/meta.txt` |

冻结清单与 Git 对象核对：`integration_test/MANIFEST.json` 的 41 个文件及 `sourceCopies`、新验收证据 `MANIFEST.sha256` 的 64 项，均与提交后 Git blob 按 LF 规范化 SHA-256 一致（0 不一致）。


## 3.1 成果截图（整合候选实测）

- SZZ 缺陷类型真实规则版本与筛选（#159 + #165 路由/懒加载整合后）：
  ![SZZ 缺陷类型](screenshots/szz-defect-types-rule-issues-acceptance.png)
- SZZ 流程对话框窄屏 390×844（无横向溢出）：
  ![SZZ 窄屏](screenshots/szz-flow-dialog-narrow-issues-acceptance.png)
- 性能复测真实浏览器截图（数据页/结果页，移动与桌面）：
  `screenshots/candidate-data-mobile-run1.png`、`screenshots/candidate-data-desktop-run1.png`、`screenshots/candidate-results-mobile-run1.png`、`screenshots/candidate-results-desktop-run1.png`
- 验收 19 项浏览器与指标复算截图见 `docs/evidence/acceptance-test-20261217-integrated/screenshots/`（含 AC-F-03-01 批量预测结果、AC-D-03-02 冻结分区评估、AC-U-05-01 文档深链接等）。

## 4. 未决事项与人工缺口

- 集成测试人工复核仍缺 54 个新增操作（324 个场景）签署；报告保持 `humanReviewComplete=false`、`passed=false`，`report` 退出码 1，未代签。
- 验收人工材料仍缺：`acceptance_test/acceptance_plan.md`、`acceptance_test/acceptance_report.md`、`system_test/summary_report.md`（必须由组员人工撰写并签署）；验收用例核心断言、功能与补充测试用例的人工复核仍待完成。
- 真实 SonarQube / OWASP ZAP 扫描报告与 provenance 未提供；`verify_security_evidence.py` 如实返回 `missing`、`ready=false`、退出码 1；本次未运行安全扫描。
- 课程单元测试交付存在既有缺口（非本次整合引入）：`validate_sprint2_unit_inventory --require-sources` 因 #151 新增前端用例 `toCommit 保留未评分状态与原因` 未登记而返回 1；当前后端同口径行覆盖率为 80.64%（629/780；coverage.py 行+分支综合 77.29%，分支 68.28%），前端行覆盖率为 96.26%（103/107；分支 83.24%）；历史人工复核与 `unit_test/` 交付包未改写。
- 真实外部服务未测：真实 DeepSeek 调用（功能补充测试使用本地 MockTransport）、真实 GitHub Check 发布、真实 GitHub 限流/私有仓库；未启动 VS Code 扩展宿主。
- 真实 LAN 四客户端与 Chrome DevTools Performance 面板人工截图未采集；性能复测为隔离本机 Lighthouse 模拟与真实浏览器本地口径。
- 历史冻结证据目录（`docs/evidence/acceptance-test-20261217/`、`docs/evidence/functional-supplement-tests/`、`docs/evidence/optimize-mobile-lcp-performance-recheck/` 等）保留原样；整合候选的新运行写入独立证据目录。
- 既有环境/测试失败与跳过（详见第 3 节）如实保留，未删除测试、未降低断言、未修改正式库或他人服务。

## 5. 脱敏与复跑入口

- 本目录与新建验收证据目录不含密钥、Cookie、数据库行、模型权重、本机绝对路径或私有仓库数据；一次性口令仅通过运行期环境变量传入。
- 主要复跑入口：
  - 后端完整回归：`cd backend && .venv/Scripts/python.exe -m pytest -q --basetemp=<TMP>`
  - 前端检查：`cd frontend && npm run typecheck && npm run check:api-types && npm run lint && npm run check:styles && npm run check:modules && npm test && npm run build`
  - 集成案例：`python backend/scripts/integration_delivery.py run-cases --output <OUT>`，再执行 `build-matrix`、`report`、`package` 与 `verify-package`。
  - 验收：`node acceptance_test/scripts/run_acceptance.mjs` 后在隔离临时目录重新打包验收证据。
  - 性能：`system_test/performance/scripts/frontend_repeat.mjs` 与 `frontend_full_content.mjs`（隔离环境、无并行负载）。
  - 浏览器与离线材料：`npx playwright test --project=issues-acceptance e2e/szz-acceptance.spec.ts`、`system_test/functional/scripts/run_functional.mjs`、`run_functional_pr.mjs`、`system_test/functional_supplement/scripts/run_core.mjs`、`run_preview.mjs`、`system_test/security/scripts/verify_security_evidence.py`。
