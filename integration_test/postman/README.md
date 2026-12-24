# Postman / 用例集

- `core-demo.postman_collection.json`：Postman Collection v2.1 核心接口演示集（11 个串联请求，可直接导入 Postman 一键运行）。覆盖健康检查 200、注册一次性演示普通用户 201、登录并保存会话 Cookie 200、获取可用模型列表并提取 `modelId` 200、合法单条预测 201 并保存 `batchId`、批次详情 `risk` 位于 `[0,1]` 200、缺字段 422、非法负值 422、历史批次列表包含 `batchId` 且非法请求未落库 200、退出 204、未认证访问受保护接口 401。每个请求的 `Tests` 脚本含真实 `pm.test(...)` 断言，描述以 `来源：[AI生成]` 或 `来源：[手写]` 开头（8 条 [AI生成]、3 条 [手写]）。
- `integration-delivery.postman_collection.json`：Postman Collection v2.1，由 `api-cases.json` 生成，199 个操作文件夹 × 6 场景 = 1194 个请求，每个请求描述含 `[AI生成]` 或 `[手写]` 来源与场景说明（955 条 [AI生成]、239 条 [手写]）；变量 `baseUrl` 默认 `http://127.0.0.1:8000`。该集合当前是契约模板（请求含 `{{fixture:...}}` 等外部夹具变量，依赖测试前置夹具，不能直接用 Collection Runner 顺序跑通），全量 1194 条由 `../scripts/integration_delivery.py run-cases` 执行。
- `api-cases.json`：机器可读唯一契约（1194 案例期望状态与断言明细）。
- `接口测试用例.xlsx`：人话版清单（说明与概览 / 接口操作清单 / 用例明细）。
- 相关证据与契约副本：`../evidence/junit.xml` 与 `../evidence/har/` 下 3 份 `.sanitized.har`；`../prompts/openapi.yaml`（`docs/api/openapi.yaml` 副本）；生成说明见 `../prompts/integration_postman_demo_01.md`。

## 核心演示集一键运行

前置条件：目标后端有至少一个 `state=ready`、已启用、已共享且 `featureSchemaVersion=openstack-six-v1` 的模型（可在管理端把模型设为对普通用户共享；全新库的内置模型默认未共享）。

1. 启动后端（如仓库根 `scripts\dev.cmd`，或 `backend\.venv\Scripts\python.exe -m jit_baseline.cli serve --port 8000`），确认 `http://127.0.0.1:8000/api/health` 返回 200。
2. 打开 Postman → `File` → `Import` → 选择 `core-demo.postman_collection.json`。
3. 在集合 Variables 页确认 `baseUrl` 默认 `http://127.0.0.1:8000`（隔离端口时改为实际地址）。`demoUsername` / `demoPassword` 默认是显然非真实的占位值，注册请求的预请求脚本每次运行会自动生成唯一随机用户名与强口令；`modelId`、`batchId` 由 Tests 脚本从响应中提取。
4. 右键集合 → `Run collection`，保持 11 个请求勾选后点击 `Run`。登录会话 Cookie 由 Postman Cookie Jar 自动保存，退出请求后自动清除。
5. 预期状态码依次为 `200 / 201 / 200 / 200 / 201 / 200 / 422 / 422 / 200 / 204 / 401`，全部 `pm.test` 断言通过。

执行方式与完整报告见 `../report.md`，脚本见 `../scripts/`。
