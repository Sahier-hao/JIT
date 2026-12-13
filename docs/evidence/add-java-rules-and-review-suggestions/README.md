# Java 规则与模板建议验证证据

对应变更 `add-java-rules-and-review-suggestions`。所有分析和检查都写入一次性 SQLite 库，模型使用独立副本。界面截图来自固定样例。另用 GitHub 上公开的真实 PR 验证文件读取、评分、解释和建议，结果分开记录。

## 环境与固定来源

- 预览夹具：`backend/tests/project_review_preview.py` 构建临时 Git 仓库、隔离目录库、模型副本和公开 PR 响应。
- 固定 PR：PR 3 `Java 规则与模板建议`，head 为当次夹具生成的提交（截图中的短 SHA 为当次值）；文件为 `ReviewHandler.java`、`CleanHandler.java`、`Broken.java`。
- 分支分析：同一隔离仓库的 27 条提交，使用内置 `baseline` 模型真实采集与推理；README 不记录模型权重或本机绝对路径。
- Java 解析：`javalang==0.13.0`，通过本地忽略目录 `backend/.cache/deps` 提供给共享虚拟环境，不修改共享依赖。
- PR 3 的模型分析与 SZZ 类型证据由夹具在隔离库中直接写入，数据版本标记为 `preview-java-szz`，仅用于本次验收。

## 公开 Java PR 实测

在隔离项目中打开 [apache/commons-cli #418](https://github.com/apache/commons-cli/pull/418)，固定 base `5c24f496c3cf625fead4d7cf961a05f76dadb4e9` 和 head `63484f7b8bb8501fac17aaded12f186c5b0e562f`。选用 Commons CLI 上训练的 CodeBERT 语义与专家特征逻辑回归模型，运行 PR 分析。对两个 Java 文件分别执行检查，再逐一打开提交、生成并回读 `semantic-block-v1` 解释。按选中文件请求建议。

| 提交 | 相对 cli 目录的文件 | 模型分数 | 绝对贡献最大的 Kamei 字段 | 带符号贡献 |
| --- | --- | ---: | --- | ---: |
| 3602f82a2 | help/HelpFormatter.java | 0.007457 | la | −0.124907 |
| e98489e58 | HelpFormatter.java | 0.003335 | la | −0.071930 |
| 63484f7b8 | HelpFormatter.java | 0.004665 | la | −0.061587 |

三个提交均已评分，模板来源均为 `template`。新增行数依次为 4、3、6，基线为 36.96。以首个提交为例，建议显示“新增行数（la）本次值 4，基线 36.96，贡献 -0.125（拉低分数）”，提醒先检查新增代码是否涉及独立改动。这里的分数未经概率校准。当前分析没有这些提交对应的 SZZ 类型证据，三个结果均为 `no-evidence`。

两个文件均解析成功。仅 `src/main/java/org/apache/commons/cli/HelpFormatter.java` 命中三处，回读和即时结果一致。另一个同名文件位于 `cli/help/`，没有命中。

```text
712  java-io-without-try-with-resources
968  java-io-without-try-with-resources
979  java-empty-catch
```

规则检查的是目标版本整份文件，命中可能早于本次修改。第 712 行包装了外部传入的输出对象，第 968 行涉及内存里的字符流。是否应关闭资源取决于资源归属和生命周期，不能据此认定 PR 引入了泄漏。对照 [Commons CLI #462](https://github.com/apache/commons-cli/pull/462) 的两个 Java 文件都解析成功，均无命中。

## 固定样例界面证据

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

完整后端套件在本机共享虚拟环境运行 `pytest -q`：`1452 passed, 1 skipped, 3 failed`。其中 `test_openapi_operation_inventory` 因新增操作把硬编码的 138/134 更新为 139/135，复跑该文件为 `4 passed`；另外两项需要冻结产物和作者素材。补齐隔离副本并指定材料根目录后，含这两项的 83 项回归通过。另运行 `python -m pytest tests/test_pr_review.py tests/test_candidate.py tests/test_commit_analysis.py tests/test_review_suggestions.py tests/test_pr_request_model_access.py -q`，87 项通过。

### 作用域与解释身份复验

- `python -m pytest tests/test_candidate.py tests/test_commit_analysis.py -q` 通过 23 项。覆盖跨方法同名变量、局部变量遮蔽字段、显式 this、数组与可变参数、注释和字符串中的 close、多个 catch 的定位和无参构造的行号。固定样例仍为 9 个位置，Commons CLI #418 回读仍为 712、968、979 行。
- `python -m pytest tests/test_review_suggestions.py tests/test_multi_method_explanations.py tests/test_repository_explanation.py tests/test_pr_request_model_access.py -q` 通过 54 项。显式指定方法和自动选择方法都会检查保存记录的状态与方法单位。字段缺失或方向矛盾时不会把次要贡献冒充主要贡献。
- `python -m pytest tests/test_integration_delivery.py tests/test_api_route_coverage.py tests/test_openapi.py tests/test_pr_review.py -q` 通过 75 项，包括仅有旧 Python 覆盖记录时 Java 文件保持未检查。

### 扩展回归

最终定向后端回归为 132 项通过，包含 Java 解析、建议、固定分析权限、快照映射、历史读取、集成生成器和 API 契约。

```powershell
python -m pytest tests/test_candidate.py tests/test_review_suggestions.py tests/test_pr_review.py tests/test_commit_analysis.py tests/test_pr_request_model_access.py tests/test_integration_delivery.py tests/test_openapi.py tests/test_api_route_coverage.py -q
```

- 异常处理和资源检查覆盖了输出异常消息、返回异常、返回空值、仅有注释的 catch、直接包装标准流、字符串和文件构造的 Scanner。只有注释的 catch 仍会提示没有可执行语句。若解析成功后规则遍历出错，单独报告 `analysis-failed`，日志仅记录异常类型。
- `python -m pytest tests/test_pr_request_model_access.py -k confirmed_renames -q` 通过 3 项。模拟 GitHub 返回 renamed、copied、modified，经过真实 HTTP 接口创建分析，在一次性库保存提交记录。只有明确重命名时，旧路径才映射到当前路径并返回 200。另两种状态不映射，直接用未关联的路径请求返回 422。另一个普通账户访问私有分析均为 403。
- PR 3 的类型证据由夹具提供。预览和工作单的模板卡片显示 `occlusion-mean-v1 · 分数变化`。CodeBERT 支持提交级语义块解释，只有行级证据的研究模型保留证据面板，不展示提交解释入口。该差异由组件用例验证。
- 前端 `npm run typecheck`、`npm run build`、`npm run lint`、`npm run check:styles`、`npm run check:modules` 通过。审查与模板组件 67 项通过，另跑解释组件、解析器和模板共 32 项通过，两组包含重复用例。

## 集成案例

[integration-cases.jsonl](integration-cases.jsonl) 保存新增操作 `getRepositoryReviewSuggestions` 的六场景结果：normal、missing_required、invalid_input、boundary、business_assertion、concurrency_failure。`run-cases` 输出 `cases 6, passed 6, failed 0`；`validate-cases --require-ready` 输出 `{"passed": true, "problems": []}`。新增操作后案例目录为 139 个操作、834 个案例。

提交 `81d14a6` 的全量复验覆盖全部 139 个操作，834 条均通过。单跑新增接口的六个场景，16 组断言全部通过，状态、错误码、断言和受核对表的行数与全量执行一致。原有 828 条案例没有变动。校验命令见[六场景记录](integration-human-review.md)。

在没有混入其他临时浏览器产物的工作树中执行 `python backend/scripts/integration_delivery.py package` 和 `python backend/scripts/integration_delivery.py verify-package`。清单包含 41 个文件，8 份源码副本与对应源文件内容一致，交付包校验通过。

人工复核资料见 [integration-human-review.md](integration-human-review.md)。该文件没有代签，仍需真人逐条核对并签署；在签署前交付报告保持 `humanReviewComplete=false` 与 `passed=false`。

## 前端与端到端

```text
npm run typecheck                  通过
npm run lint                       exit 0（仅既有 warning）
npm test                           Test Files 104 passed; Tests 809 passed
npx vitest run src/features/reviews src/features/projects/reviewSuggestions.test.tsx
                                  统一两个解释入口后，16 个文件、67 项通过
npx playwright test --config playwright.regression-pr.config.ts --project=java-rules-suggestions --project=guided-evidence --project=line-ranking
                                  3 passed (1.2m)
```

本机 e2e 复用共享虚拟环境并为 Java 解析器补充本地忽略目录：

```powershell
$env:JIT_PYTHON = "<repo>/backend/.venv/Scripts/python.exe"
$env:PYTHONPATH = "<repo>/backend/.cache/deps"
cd frontend
npm run test:e2e:java-rules-suggestions
```

E2E 覆盖：Java 规则命中与建议、`Broken.java` 的“Java 源码解析失败”、`CleanHandler.java` 的“无规则命中”、PR 只读详情的模板建议与缺陷类型、工作单的解释入口、规则示例、加入问题草稿后重复点击与刷新回读，以及 390px 视口无横向溢出。

## 兼容与边界

- 无数据库迁移。旧 `python-ast-v1` 结果按原版本读取并标 legacy；Python 规则版本保持 `python-ast-v2`，Java 使用 `java-rules-v1`，候选不跨版本混列。
- 模板建议在读取时生成，不写数据库、不修改已保存解释、不改变分数或模型；旧解释缺少新字段时返回“无建议”原因，不回写 payload。
- `javalang` 只解析 Java 8 语法；遇到不支持的记录类、文本块等语法时显示解析失败。部分新语法（如 `var`）可能被当作普通类型名解析，类型推断有限。
- 模板建议是固定模板文字，不是外部大模型生成；`llm` 来源保留未实现。
- 缺陷类型来自 SZZ 规则派生的弱标签，不是人工确认；没有证据、只有其他文件证据或旧数据没有类型时分别显示真实状态。
