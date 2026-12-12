# Java 规则与模板建议验证证据

对应变更：`add-java-rules-and-review-suggestions`。本轮使用隔离工作树、一次性 SQLite 数据库、临时产物/数据集副本和独立端口；不读取或修改正式数据库、正式账号、正式服务或主工作树。预览服务器只响应夹具仓库，不访问 GitHub。

## 环境与固定来源

- 预览夹具：`backend/tests/project_review_preview.py` 构建临时 Git 仓库、隔离目录库、模型副本和公开 PR 响应。
- 固定 PR：PR 3 `Java 规则与模板建议`，head 为当次夹具生成的提交（截图中的短 SHA 为当次值）；文件为 `ReviewHandler.java`、`CleanHandler.java`、`Broken.java`。
- 分支分析：同一隔离仓库的 27 条提交，使用内置 `baseline` 模型真实采集与推理；README 不记录模型权重或本机绝对路径。
- Java 解析：`javalang==0.13.0`，通过本地忽略目录 `backend/.cache/deps` 提供给共享虚拟环境，不修改共享依赖。
- PR 3 的模型分析与 SZZ 类型证据由夹具在隔离库中直接写入，数据版本标记为 `preview-java-szz`，仅用于本次验收。

## 界面证据

1. [01-java-rules.png](01-java-rules.png)：PR 只读详情中 Java 文件检查结果，显示 9 处规则命中、空 catch 证据、中文标题、理由和前后示例。文件列表显示 `ReviewHandler.java`、`CleanHandler.java`、`Broken.java`。
2. [02-template-suggestion.png](02-template-suggestion.png)：提交解释旁的「基于模型解释的模板建议」，显示字段、本次值、基线、带符号贡献和方向。
3. [03-template-suggestion-evidence.png](03-template-suggestion-evidence.png)：同一弹窗滚动到证据区，显示「该文件历史修复类型：性能 × 1 · 高、网络 × 1 · 低」和边界说明。
4. [04-work-order-suggestion.png](04-work-order-suggestion.png)：个人工作单中选中提交后打开模型解释，显示与只读详情一致的模板建议与缺陷类型。

截图在 1440×900 视口、隔离前端与预览服务上生成；页面不包含密钥、数据库行、模型权重或本机绝对路径。

## Java 规则正反例

[rule-cases.txt](rule-cases.txt) 是逐规则正例/反例的可复验输出：

```text
PASS  java-empty-catch                           positive=True negative=False
PASS  java-swallow-exception                     positive=True negative=False
PASS  java-string-equality                       positive=True negative=False
PASS  java-io-without-try-with-resources         positive=True negative=False
PASS  java-print-stack-trace                     positive=True negative=False
PASS  java-synchronized-boxed-or-literal         positive=True negative=False
PASS  java-equals-null-order                     positive=True negative=False
PASS  java-string-concat-in-loop                 positive=True negative=False
failures=0
```

复验命令：

```powershell
cd backend
$env:PYTHONPATH = ".cache/deps;."
python -m pytest tests/test_candidate.py tests/test_review_suggestions.py `
  tests/test_api_route_coverage.py tests/test_commit_analysis.py `
  tests/test_integration_delivery.py tests/test_openapi.py `
  tests/test_pr_request_model_access.py --basetemp=<temp>/pytest-jit-p6a -q
```

真实结果：

```text
59 passed in 60.98s (0:01:00)
```

完整后端套件在本机共享虚拟环境运行 `pytest -q`：`1452 passed, 1 skipped, 3 failed`。其中 `test_openapi_operation_inventory` 因新增操作把硬编码的 138/134 更新为 139/135，复跑该文件为 `4 passed`；另外两项 `test_local_frozen_runs_still_verify_and_reproduce`、`test_author_cli_catalog_and_prepare_are_wired` 依赖本机缺失的冻结产物/作者素材，单独复跑仍报 `产物不可用：manifest.json` 和 `available=False`，属于既有环境缺口，不是本变更引入的行为变化。

## 集成案例

[integration-cases.jsonl](integration-cases.jsonl) 保存新增操作 `getRepositoryReviewSuggestions` 的六场景结果：normal、missing_required、invalid_input、boundary、business_assertion、concurrency_failure。`run-cases` 输出 `cases 6, passed 6, failed 0`；`validate-cases --require-ready` 输出 `{"passed": true, "problems": []}`。新增操作后案例目录为 139 个操作、834 个案例。

人工复核资料见 [integration-human-review.md](integration-human-review.md)。该文件没有代签，仍需真人逐条核对并签署；在签署前交付报告保持 `humanReviewComplete=false` 与 `passed=false`。

## 前端与端到端

```text
npm run typecheck                  通过
npm run lint                       exit 0（仅既有 warning）
npm test                           Test Files 104 passed; Tests 807 passed
npm run test:e2e:java-rules-suggestions
                                  1 passed (45.2s)
```

本机 e2e 复用共享虚拟环境并为 Java 解析器补充本地忽略目录：

```powershell
$env:JIT_PYTHON = "<repo>/backend/.venv/Scripts/python.exe"
$env:PYTHONPATH = "<repo>/backend/.cache/deps"
cd frontend
npm run test:e2e:java-rules-suggestions
```

E2E 覆盖：Java 规则命中与建议、`Broken.java` 的“Java 源码解析失败”、`CleanHandler.java` 的“无规则命中”、PR 只读详情的模板建议与缺陷类型、工作单的解释入口，以及 390px 视口无横向溢出。

## 兼容与边界

- 无数据库迁移。旧 `python-ast-v1` 结果按原版本读取并标 legacy；Python 规则版本保持 `python-ast-v2`，Java 使用 `java-rules-v1`，候选不跨版本混列。
- 模板建议在读取时生成，不写数据库、不修改已保存解释、不改变分数或模型；旧解释缺少新字段时返回“无建议”原因，不回写 payload。
- `javalang` 只解析 Java 8 语法；记录、文本块、`var` 等文件标记为无法解析，不静默跳过。
- 模板建议是固定模板文字，不是外部大模型生成；`llm` 来源保留未实现。
- 缺陷类型来自 SZZ 规则派生的弱标签，不是人工确认；没有证据、只有其他文件证据或旧数据没有类型时分别显示真实状态。
