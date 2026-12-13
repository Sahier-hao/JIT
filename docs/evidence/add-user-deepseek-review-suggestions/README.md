# 用户自带 DeepSeek 密钥与 AI 修复建议验证证据

对应变更 `add-user-deepseek-review-suggestions`。实现基于已合入 P6a 的 `main` 提交 `f5f18cfb`；本变更实现提交 `56550ce3`，草稿 PR [#155](https://github.com/Sahier-hao/JIT/pull/155)。所有验证使用一次性 SQLite 数据库、临时目录、独立密钥文件目录和独立端口；没有读取或写入正式库、正式账户或真实用户密钥。

## 结论

- 用户密钥加密、脱敏、替换、删除、主密钥丢失降级和跨账户隔离已实现并有后端测试。
- 公开仓库服务端核验、固定快照输入、手动触发、单在途请求、输出校验、持久化、旧版本标记和加入草稿已实现。
- 六个新增操作在机器检查中覆盖 normal、missing_required、invalid_input、boundary、business_assertion、concurrency_failure：`36/36` 通过。
- **真实 DeepSeek 调用阻塞**：执行环境没有 `JIT_DEEPSEEK_TEST_KEY`。本目录截图来自 `httpx.MockTransport` 模拟链路，不是真实 DeepSeek 响应；没有伪造真实调用截图。

## 环境与固定来源

- 后端：仓库共享虚拟环境只读复用；Python 依赖含 `cryptography==46.0.3`、`httpx==0.28.1`。
- 前端：共享 `node_modules` 通过工作树内目录联接只读复用；Playwright 浏览器为 Chromium（msedge）。
- 密钥：测试使用固定假密钥和固定假主密钥；真实用户密钥不参与。
- DeepSeek：测试与浏览器验收使用 `httpx.MockTransport` 假响应，不访问 `api.deepseek.com`。
- 公开仓库：预览服务只把 `preview/project` 与 `example/ai-review-public` 标记为 public；私有快照用于拒绝场景。

## 后端

复验命令：

```powershell
cd backend
$env:PYTHONPATH = "."
python -m pytest tests/test_user_deepseek_ai_review.py tests/test_integration_delivery.py `
  tests/test_openapi_operation_inventory.py tests/test_catalog_storage.py `
  tests/test_pr_review.py tests/test_review_suggestions.py `
  tests/test_api_route_coverage.py tests/test_openapi.py `
  --basetemp=<temp>/pytest-jit-p6b -q
```

真实结果：

```text
139 passed in 73.77s (0:01:13)
```

覆盖要点：

- 密钥保存后数据库只含密文与末 4 位，状态只返回 `sk-…末 4 位`；删除物理移除密钥行。
- 更换主密钥后状态为 `needsReentry`，生成返回 `DEEPSEEK_KEY_UNREADABLE`，不返回 500，不清空其他数据。
- 401/402/429/5xx/超时分别映射；不自动重试。
- 公开仓库放行；私有返回 `AI_PUBLIC_REPOSITORY_REQUIRED`；无法确认返回 `AI_PUBLIC_REPOSITORY_UNVERIFIED`，且不调用 DeepSeek。
- 输入片段最多 200 行 / 12k 字符，超出截断；输出行号越界或单项非法丢弃并计数，整体非法不保存原文。
- 同一账户重复点击同一目标返回同一请求，不同目标在忙碌时拒绝；服务重启把遗留请求标为中断。
- 跨账户请求返回不存在；删除密钥后已保存建议仍可读取；PR 新 head 后旧建议标记“基于旧版本”。
- 响应、日志和证据不包含测试密钥明文。

原始输出见 [backend-tests.txt](backend-tests.txt)。

## 集成六场景

```powershell
python backend/scripts/integration_delivery.py run-cases `
  --operation-id getUserDeepSeekSettings --operation-id saveUserDeepSeekKey `
  --operation-id deleteUserDeepSeekKey --operation-id testUserDeepSeekKey `
  --operation-id createUserAiReviewRequest --operation-id listUserAiReviewRequests `
  --output <temp>/p6b-cases.jsonl
```

真实结果：

```text
cases 36, passed 36, failed 0
```

案例目录校验：

```text
python backend/scripts/integration_delivery.py validate-cases --require-ready
{"passed": true, "problems": []}
```

- 人工 OpenAPI SHA-256：`93a99e1af0866f70322ea9d322654f703f91221ea24336b2cd4df86c22ba4d11`
- 案例目录 SHA-256：`0b066fc9c4cf258d3a96eb44659ab85ddae6476f08eaebcd1359c713a64dc723`
- 原始逐案例结果：[integration-cases.jsonl](integration-cases.jsonl)
- 真人逐操作复核材料：[integration-human-review.md](integration-human-review.md)（荀浩已确认）

## 浏览器验收（模拟链路）

命令：

```powershell
cd frontend
$env:JIT_PYTHON = "<repo>/backend/.venv/Scripts/python.exe"
$env:JIT_REGRESSION_API_PORT = "18870"
$env:JIT_REGRESSION_WEB_PORT = "18871"
npx playwright test --config playwright.regression-pr.config.ts --project=deepseek-ai
```

真实结果：

```text
1 passed (1.6m)
```

验收步骤与截图：

1. [01-profile.png](01-profile.png)：个人中心「DeepSeek」区。填写假密钥、测试连接、保存后显示 `已接入 · sk-…末 4 位 · deepseek-chat` 和最近验证时间。
2. [02-suggestion.png](02-suggestion.png)：公开 PR 固定快照中，对规则命中点「AI 修复建议」，生成后显示“AI 生成 · DeepSeek · deepseek-chat · 未验证”、风险档、行号和建议文本。
3. [03-draft.png](03-draft.png)：加入问题草稿后，工作单显示 AI 来源、问题、建议和可选补丁。
4. [04-key-deleted.png](04-key-deleted.png)：删除密钥后个人中心显示“未接入”，已保存 AI 建议仍在后台草稿中可见。
5. [05-390.png](05-390.png)：390px 视口，页面无横向溢出（代码区自身滚动）。

这些截图来自 MockTransport 假响应，只证明界面、状态流转、持久化和草稿链路，不证明真实 DeepSeek 建议质量。

## 前端与端到端

```text
npm run typecheck                  通过
npm run lint                       exit 0（仅既有 warning）
npm run check:styles               通过
npm run check:modules              通过
npm run check:api-types            通过（生成类型与人工 OpenAPI 一致）
npm run build                      通过（仅既有 chunk 警告）
npx vitest run src/features/reviews src/features/account src/features/projects/reviewSuggestions.test.tsx
                                   17 个文件、69 项通过
npx vitest run src/features/reviews/aiSuggestions.test.ts src/features/reviews/components/AiFixSuggestions.test.tsx
                                   8 项通过
npm test                           106 个文件、819 项通过
```

首次全量运行时，既有 `ProductWorkspace` 重型用例在并行负载下等待 10 秒未出现按钮；将该用例的等待上限调整为 20 秒后再次全量运行 819/819 通过，断言本身未放宽。

受影响 e2e：

```text
npx playwright test --config playwright.regression-pr.config.ts --project=deepseek-ai
1 passed (1.6m)

npx playwright test --config playwright.regression-pr.config.ts --project=java-rules-suggestions
1 passed (1.7m)
```

DeepSeek 项目使用 `httpx.MockTransport`；P6a 的 Java 规则与模板建议项目同时复跑，确认新增 AI 入口没有破坏原规则、解释和草稿流程。

## 真实调用阻塞

- 执行环境未提供 `JIT_DEEPSEEK_TEST_KEY`；按任务约束没有使用其他凭证代替测试密钥，也没有访问真实 DeepSeek。
- 因此没有“真实公开 PR + 真实 DeepSeek 响应”的截图、token 用量或建议质量记录。
- 补齐方式：在隔离环境设置 `JIT_DEEPSEEK_TEST_KEY`，用个人中心接入该测试密钥，对一个公开 Java PR 手动生成一次，保存脱敏请求摘要、token 用量和建议截图；不要把密钥写入证据。

## 隐私与边界

- 证据不含明文密钥、完整密文、数据库行、模型权重、私有仓库内容或本机绝对路径。
- 截图中的 `sk-…xxxx` 是测试假密钥的末 4 位；测试密钥本身不在证据中。
- 应用日志记录请求编号、账户名、模型名、状态、耗时、token 用量和错误码等元数据；不记录 Authorization、请求正文或密钥。
- 建议明确标注未验证；不自动修改代码、不改变分数、不写远端 PR。

## 文件索引

| 文件 | 内容 |
| --- | --- |
| [backend-tests.txt](backend-tests.txt) | 后端 139 项定向回归真实输出 |
| [integration-cases.jsonl](integration-cases.jsonl) | 六个新操作 36 条逐案例结果 |
| [integration-human-review.md](integration-human-review.md) | 待真人复核的六场景表 |
| [01-profile.png](01-profile.png) | 个人中心接入状态 |
| [02-suggestion.png](02-suggestion.png) | AI 建议卡片 |
| [03-draft.png](03-draft.png) | 加入问题草稿 |
| [04-key-deleted.png](04-key-deleted.png) | 删除密钥后建议仍保留 |
| [05-390.png](05-390.png) | 390px 窄屏 |

## 复核后的界面回归

在 frontend 目录执行 `npm test -- --maxWorkers=4`，107 个文件、826 项通过。全量执行期间补充了分叉 PR 的版本抽屉操作和等待建议列表期间的按钮保护。最终以 `npx tsc -b` 核对类型，单独复跑 AiFixSuggestions、ProjectPRJourney、ProfileDialog 和 prReview 四个测试文件，29 项通过。

- 建议列表读取失败时显示重试。列表未就绪时暂停生成，避免用户误以为没有历史建议而重复付费。切换账号后旧响应不能覆盖当前账号的密钥状态。
- 分叉 PR 的目标侧草稿证据和“版本与说明”中的提交链接指向贡献者仓库，返回项目仍回到原仓库。
- `npm run test:e2e:deepseek-ai` 在隔离端口和模拟服务下通过 1 项。[复验截图](02-suggestion.png) 显示目标第 14 行、输入第 1–44 行和截断提示，三个字段均已增加浏览器断言。加入草稿、删除测试密钥、回读历史建议与窄屏布局也通过。其余截图沿用前次模拟验收。

## 最终接口复验

执行提交 `4446ee3d7d8c60351ef0f27b054577b747bc5954`。在仓库根目录运行下列命令，输出目录为已有的临时空目录。

```powershell
python backend/scripts/integration_delivery.py run-cases --output "$out/cases.jsonl"
python backend/scripts/integration_delivery.py build-matrix --results "$out/cases.jsonl" --output "$out/matrix.json"
python backend/scripts/integration_delivery.py report --results "$out/cases.jsonl" --provenance integration_test/provenance/manifest.json --review integration_test/provenance/review/review-template.json --json "$out/report.json" --markdown "$out/report.md"
```

共 145 个接口、870 个案例，执行和矩阵均通过，高风险操作 117/117。机器检查无缺口。生成此次报告时，新增 6 个接口尚未完成人工复核，报告总状态为未通过。上方 36 条记录取自这次全量执行。终端中断的两次整批运行均未产出结果，因此本地按契约顺序分为 36、36、36、37 个接口四批，各用独立临时库。每个接口的六场景留在同一批。汇总前逐项核对提交号、操作名、场景和案例 ID，顺序与目录完全一致。CI 仍执行单库连续测试。

在 `915f37a8` 上复跑前述后端测试并加入 `tests/test_deepseek_secrets.py`，168 项通过，Windows 跳过 1 项 POSIX 权限测试。此后仅加强集成执行器的断言。Windows 实测覆盖主密钥文件和目录的当前用户权限、并发初始化、损坏重填和不自动导入仓库同名文件。个人密钥更换后，先前的验证结果不会写到新记录。公开仓库核验覆盖来源与目标，无法确认任一方时不发送。

## 复核后交付结果

2026-12-13，荀浩确认新增 6 个接口的 36 个场景全部通过并授权代录。使用执行提交 `4446ee3d` 的原始 870 条结果和更新后的复核记录重新生成报告，机器检查与真人复核均通过，117 个高风险操作全部通过。真实 DeepSeek 请求仍未验证。
