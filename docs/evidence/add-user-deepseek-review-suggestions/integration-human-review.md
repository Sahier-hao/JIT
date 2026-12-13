# DeepSeek 密钥与 AI 修复建议接口六场景复核资料

- 变更：`add-user-deepseek-review-suggestions`
- 操作：`getUserDeepSeekSettings`、`saveUserDeepSeekKey`、`deleteUserDeepSeekKey`、`testUserDeepSeekKey`、`createUserAiReviewRequest`、`listUserAiReviewRequests`
- 实测日期：2026-12-13
- 执行提交：`4446ee3d`
- 状态：机器检查 36/36 通过；荀浩已核对全部 36 项并确认通过。

## 运行环境与夹具

- 一次性 SQLite 数据库、临时产物根、进程内 TestClient 与 `httpx.MockTransport` 假 DeepSeek。
- 固定测试密钥只在测试进程内使用；响应、日志和本文件不包含明文密钥。
- 公开与私有仓库各一份固定 PR 快照；公开快照含一条 `java-empty-catch` 规则命中。
- `createUserAiReviewRequest` 的假响应包含一条目标行建议和一条越界行，用于验证丢弃数。

## 逐项复核

六个接口各六项。依次对应[逐条运行记录](integration-cases.jsonl)中的 normal、missing_required、invalid_input、boundary、business_assertion 和 concurrency_failure。错误响应核对错误码、非空提示、响应头与正文请求编号一致。成功响应核对两种模拟密钥均未出现在正文中。并发场景列出两次 HTTP 状态。

只读并发检查覆盖请求、建议、用户密钥、仓库公开状态、PR 快照和最新快照索引六张表。每次核对完整表集合及行数，未比较每行的所有字段。

### getUserDeepSeekSettings

| 场景 | 请求与核对内容 | 实测状态及错误码 | 机器断言 |
|---|---|---|---|
| 正常 | 查询公开快照，核对已接入、无需重填、模型和末四位掩码 | 200 | 3/3 |
| 缺参或无会话 | 未登录读取，拒绝访问 | 401 AUTH_REQUIRED | 3/3 |
| 非法输入 | 查询不存在的快照，返回未找到 | 404 NOT_FOUND | 3/3 |
| 边界 | 私有快照可查，禁止生成，原因为 AI_PUBLIC_REPOSITORY_REQUIRED | 200 | 3/3 |
| 业务断言 | 公开快照标识一致，可生成，无拒绝原因，同时核对模型和掩码 | 200 | 4/4 |
| 并发 | 同时读取两次，响应正文相同，六张表的行数不变 | 200 / 200 | 4/4 |

### saveUserDeepSeekKey

| 场景 | 请求与核对内容 | 实测状态及错误码 | 机器断言 |
|---|---|---|---|
| 正常 | 保存测试密钥和 chat 模型，返回掩码 | 200 | 3/3 |
| 缺参或无会话 | 没有有效会话，拒绝保存 | 401 AUTH_REQUIRED | 3/3 |
| 非法输入 | 拒绝空密钥 | 422 INPUT_INVALID | 3/3 |
| 边界 | 拒绝不支持的模型名 | 422 INPUT_INVALID | 3/3 |
| 业务断言 | 只传密钥，确认密文不含明文、末四位一致、默认模型 deepseek-chat、回读已接入 | 200 | 4/4 |
| 并发 | 两次同时保存同一密钥，该用户最终仅一行，核对密文和末四位 | 200 / 200 | 5/5 |

### testUserDeepSeekKey

| 场景 | 请求与核对内容 | 实测状态及错误码 | 机器断言 |
|---|---|---|---|
| 正常 | 用临时测试密钥验证，状态 available，返回模型和提示 | 200 | 3/3 |
| 缺参或无会话 | 无会话时拒绝测试 | 401 AUTH_REQUIRED | 3/3 |
| 非法输入 | 拒绝过短的密钥 | 422 INPUT_INVALID | 3/3 |
| 边界 | 模拟上游 429，本地返回 rate-limited 并显示提示 | 200 | 3/3 |
| 业务断言 | 用已保存的密钥验证，回读 available 和验证时间 | 200 | 4/4 |
| 并发 | 并发验证，两次响应均成功，核对可用状态及脱敏 | 200 / 200 | 4/4 |

### deleteUserDeepSeekKey

| 场景 | 请求与核对内容 | 实测状态及错误码 | 机器断言 |
|---|---|---|---|
| 正常 | 删除已保存密钥，确认记录不存在、回读未接入 | 200 | 3/3 |
| 缺参或无会话 | 无会话时拒绝删除 | 401 AUTH_REQUIRED | 3/3 |
| 非法输入 | 此接口没有输入字段，同样撤下会话，核对认证错误 | 401 AUTH_REQUIRED | 3/3 |
| 边界 | 有已保存密钥时删除，行消失且状态复位 | 200 | 3/3 |
| 业务断言 | 删除后该账号在指定快照的已有建议仍保留 | 200 | 3/3 |
| 并发 | 同时删除两次，均成功且最终未接入 | 200 / 200 | 4/4 |

### createUserAiReviewRequest

| 场景 | 请求与核对内容 | 实测状态及错误码 | 机器断言 |
|---|---|---|---|
| 正常 | 对公开 Java 文件第 4 行提交请求，检查 running、llm、未验证、目标范围、空建议及 fix-suggest-v1 | 202 | 3/3 |
| 缺参或无会话 | 缺少快照标识，拒绝创建 | 422 INPUT_INVALID | 3/3 |
| 非法输入 | 路径不在快照中，拒绝创建 | 422 INPUT_INVALID | 3/3 |
| 边界 | 私有仓库禁止生成 | 409 AI_PUBLIC_REPOSITORY_REQUIRED | 3/3 |
| 业务断言 | 等待生成完成，保留第 4 行建议，丢弃 1 条越界建议 | 202 | 3/3 |
| 并发 | 两次创建返回同一请求 ID，仅一次复用、一次新建，模拟上游只调用一次且请求最终完成 | 202 / 202 | 4/4 |

### listUserAiReviewRequests

| 场景 | 请求与核对内容 | 实测状态及错误码 | 机器断言 |
|---|---|---|---|
| 正常 | 读取指定快照，存在对应文件的已完成 llm 建议 | 200 | 3/3 |
| 缺参或无会话 | 缺少快照标识，拒绝读取 | 422 INPUT_INVALID | 3/3 |
| 非法输入 | 读取未知快照，返回未找到 | 404 NOT_FOUND | 3/3 |
| 边界 | 按不存在的文件过滤，快照标识一致且列表必须为空 | 200 | 3/3 |
| 业务断言 | 从已保存结果回读对应文件的已完成请求、来源和非空建议 | 200 | 3/3 |
| 并发 | 同时读取两次，正文相同，六张表的行数不变 | 200 / 200 | 5/5 |

原始逐案例结果见 [integration-cases.jsonl](integration-cases.jsonl)。

## 复验命令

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

案例目录完整性：

```text
python backend/scripts/integration_delivery.py validate-cases --require-ready
{"passed": true, "problems": []}
```

## 重复点击的并发复验

首次远端集成中，两次创建均返回 202，但单请求断言失败。为确保测到的是生成中的重复点击，模拟服务在两次创建均返回后才放行生成结果。若两次请求都实际调用模型，断言仍会失败。

复核时请核对两次响应中的请求 ID 相同，只有一次复用，另一次为新建。两次均来自模型建议服务，模拟上游调用计数只增加 1，最终状态为 completed。一次性库中执行全部 36 个场景后，额外重复此案例 19 次，共 55 次通过，其中并发创建 20 次全部通过。额外重复不计入正式案例总数。

## 真人复核

荀浩于 2026-12-13 逐项核对[送审版本的 36 个场景](https://github.com/Sahier-hao/JIT/blob/4780d9b0d9f55202a5ae4d2ed7fcdca5f2c74534/docs/evidence/add-user-deepseek-review-suggestions/integration-human-review.md)，确认全部通过并授权代录。复核覆盖本页六个接口的模拟服务结果。原 139 个操作和 5 条历史记录保持不变。
