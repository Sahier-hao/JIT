# 提示词：集成测试安全截图、证据补齐与核心接口 Postman 演示集

## 基本信息

- 使用工具：Claude Code / DeepSeek V4.1 Flash
- 使用日期：2026-12-22
- 关联文件：
  - `交付包/system_test/security/screenshots/`（SonarQube 2 张 + ZAP 5 张截图）
  - `交付包/system_test/security/安全问题分级与处置.md`、`.xlsx`、`README.md`
  - `交付包/system_test/test_cases.xlsx`、`交付包/全部测试用例总览.xlsx`（安全测试用例 S-SAST-01 / S-DAST-01 实际结果）
  - `交付包/integration_test/evidence/junit.xml`、`evidence/har/*.sanitized.har`
  - `交付包/integration_test/prompts/openapi.yaml`
  - `交付包/integration_test/postman/core-demo.postman_collection.json`
  - `交付包/integration_test/README.md`、`postman/README.md`
- 来源标注：新增/修改的截图清单、用例表实际结果、Postman 集合与 README 说明均为 `[AI生成]`；安全分级文档审核状态按用户明确批示写为“已人工审核（审核人：荀浩，2026-12-22）”。

## 提示词原文

> 脱敏说明：仅将仓库根绝对路径替换为 `<repo>`，其余为任务原文。

```text
Act as the implementation sub-agent for this task.

任务名：sec-int。先完整阅读 <repo>\temp\closeout\公共规则.md 并严格遵守。

你的专属文件范围（绝不碰其他文件）：
1. 导出分支 `09c15094` 的 7 张真实安全截图到 `交付包/system_test/security/screenshots/`（用只读 `git show 09c15094:docs/evidence/security/...` 写入二进制文件；在 PowerShell 注意不要破坏二进制字节，推荐用 Python `subprocess.check_output(['git','show',...])` 写 `'wb'`）：
   - `sonarqube/sonarqube-dashboard.png`
   - `sonarqube/sonarqube-issues.png`
   - `zap/zap-report-alert-detail.png`
   - `zap/zap-report-overview.png`
   - `zap/zap-report-parameters-and-summary.png`
   - `zap/zap-report-request-response-evidence.png`
   - `zap/zap-report-risk-confidence-counts.png`
   逐张校验 PNG 文件头 `\x89PNG\r\n\x1a\n`、像素宽高与文件大小，计算 SHA-256。
2. 更新 `交付包/system_test/security/安全问题分级与处置.md` 与 `.xlsx`：
   - 文档审核状态改为 `已人工审核（审核人：荀浩，2026-12-22）`；
   - 证据速查表补列上述 7 张截图相对路径（`screenshots/sonarqube/...`、`screenshots/zap/...`）；
   - 严禁编造 SonarQube 剩余 44 条明细（保持 4 条可见 + 44 条未导出诚实说明），严禁把任何条目状态改为 `fixed`（无修复复验证据）。
3. 更新 `交付包/system_test/security/README.md`：补列 `screenshots/` 7 张截图说明。
4. 同步安全用例表口径（用 `backend\.venv\Scripts\python.exe` + `openpyxl` 只改指定单元格，保留格式和其他表）：
   - `交付包/system_test/test_cases.xlsx` 与 `交付包/全部测试用例总览.xlsx` 的 `安全测试用例` 工作表第 2–3 行 G 列（先读取确认列头确为“实际结果”及行内容确为 `S-SAST-01`、`S-DAST-01`）：
     - `S-DAST-01`：把旧的 `17 个告警实例 / 5 类：...×3/...×7` 改为真实 `zap-report.html` 的 `5 条告警 / 5 类（每类 1 个实例：Medium 2、Low 1、Informational 2），全部来自被动扫描；主动扫描设 90 秒上限后停止`（补注截图见 `security/screenshots/zap/`）；
     - `S-SAST-01`：保留 `Quality Gate Passed`、`48 条`、`Coverage 0.0%`、`Duplication 0.8%`，并补注“PDF/截图可见 MQR 口径（Security 7 / Reliability 40 / Maintainability 21，Blocker 1 / High 12 / Medium 37 / Low 8 / Info 0）；可见 4 条明细（deepjit.py），其余 44 条未导出；截图见 `security/screenshots/sonarqube/`”（原传统统计若保留须注明“报告 PDF 中未见对应明细页”）。
5. 补齐集成测试缺失的证据与契约副本：
   - 复制仓库 `integration_test/evidence/junit.xml` → `交付包/integration_test/evidence/junit.xml`；
   - 复制仓库 `integration_test/evidence/har/*.sanitized.har`（3 份）→ `交付包/integration_test/evidence/har/`；
   - 复制仓库 `docs/api/openapi.yaml` → `交付包/integration_test/prompts/openapi.yaml`。
6. 新建可直接导入 Postman 一键运行且带真实 `pm.test(...)` 业务断言的核心接口演示集：
   - 文件：`交付包/integration_test/postman/core-demo.postman_collection.json`（Postman Collection v2.1）。
   - 先只读查清 `docs/api/openapi.yaml` 或 `backend/jit_baseline/api/` 中真实路由、请求体与响应字段（注册、登录、模型列表、单条预测、查询历史批次、健康检查、未授权受保护接口），设计约 8–10 个串联请求（健康检查 200、注册一次性演示普通用户、登录并保存 Cookie/Token、获取用户可用模型列表并提取 `modelId`、合法单条预测并断言 `risk` 或实际概率字段位于 `[0,1]` 且保存 `batchId`、缺字段 422、非法值 422、查询历史批次列表断言包含刚创建的 `batchId`、新开无认证请求或退出后访问受保护接口 401/403）。
   - Collection 变量包含 `baseUrl`（默认 `http://127.0.0.1:8000`）、一次性 `demoUsername` / `demoPassword`（使用显然非真实的演示占位或预置变量，提示导入时自行设置，或动态生成唯一用户名 + 强口令）、`modelId`、`batchId`。每个请求的 `description` 必须以 `来源：[AI生成]` 开头。
   - 必须真实验证：在一次性空闲端口（先检查 18480 是否空闲，否则选其他空闲端口）和临时目录 `temp/closeout/sec-int-tmp/` 下，参照 `system_test/performance/scripts/prepare_environment.py` 或 `backend/jit_baseline/cli.py` 启动隔离后端（新 SQLite + 内置模型包副本），写一个临时 Python 验证脚本严格按 Collection 的请求顺序、请求体、变量提取规则和等效断言真实发送 HTTP 请求（用 `httpx`），确认全部请求返回预期状态码、业务断言 100% 通过！然后立即停止隔离后端并删除 `temp/closeout/sec-int-tmp/`（确保不留运行进程）。
7. 归档上述演示集提示词：`交付包/integration_test/prompts/integration_postman_demo_01.md`（五段式模板；使用工具 `Claude Code / DeepSeek V4.1 Flash`，日期 `2026-12-22`；审核结果按用户批示写 `修改后采纳（审核人：荀浩，2026-12-22）`，修改内容注明“按实际验证结果收口请求字段与断言，由协调者/用户审核确认”）。
8. 更新 `交付包/integration_test/README.md` 与 `交付包/integration_test/postman/README.md`：补列 `evidence/`（`junit.xml` + 3 份 `.sanitized.har`）、`prompts/openapi.yaml`、`prompts/integration_postman_demo_01.md` 与 `postman/core-demo.postman_collection.json` 的导入一键运行步骤（说明全量 1194 条仍是模板，演示集才是可直接跑通的核心集）。

把完整报告（改动文件、7 张截图尺寸/SHA-256、xlsx 前后单元格对比、Postman 演示集每条请求实测状态与断言结果、清理确认）写入 `<repo>\temp\closeout\sec-int-report.md`。最终回复只需 1 行。
```

## 大模型输出摘要

- 从只读分支 `09c15094` 导出 2 张 SonarQube 截图与 5 张 ZAP 截图到 `交付包/system_test/security/screenshots/`，逐张校验 PNG 文件头、分辨率（SonarQube 1440×1000，ZAP 1440×1200/1300）、文件大小与 SHA-256，哈希与 provenance 中记录一致。
- 更新 `安全问题分级与处置.md` 与 `.xlsx`：文档审核状态改为“已人工审核（审核人：荀浩，2026-12-22）”；补列 7 张截图的相对路径、尺寸、大小与 SHA-256；SonarQube 仍只列可见 4 条，其余 44 条保持“明细未导出，待人工在 SonarQube 中导出”，所有条目状态保持 `open`，未改为 `fixed`。
- 更新 `交付包/system_test/security/README.md`：补列 `screenshots/` 目录、7 张截图清单及文档审核状态；两份安全测试用例表仅修改 `安全测试用例` 工作表 G2/G3，按 `zap-report.html` 的 5 条告警与 SonarQube PDF/截图可见的 MQR 口径收口，其余单元格与工作表数值未变。
- 补齐 `交付包/integration_test/evidence/junit.xml`、`evidence/har/` 3 份 `.sanitized.har` 与 `prompts/openapi.yaml`，逐个校验源/目标 SHA-256 一致。
- 新建 `postman/core-demo.postman_collection.json`：11 个串联请求，均带 `来源：[AI生成]` 描述、预请求脚本自动生成一次性演示账户，Tests 断言覆盖健康检查、注册/登录、提取 `modelId`、合法单条预测并保存 `batchId`、批次详情 `risk∈[0,1]`、缺字段/非法负值 422、历史列表包含 `batchId` 且非法请求未落库、退出后未认证访问 401。
- 在全新隔离环境（`temp/closeout/sec-int-tmp/` 新建 SQLite + 内置模型包，隔离端口 18480；仅环境准备阶段由管理员分享一个 `openstack-six-v1` ready 模型，因为内置模型默认未共享）按 Collection 顺序用 `httpx` 实发 11 个请求，全部返回预期状态码（200/201/200/200/201/200/422/422/200/204/401），业务断言 100% 通过；随后停止隔离后端、确认端口释放并删除临时目录。
- 归档本提示词文件；更新 `integration_test/README.md` 与 `postman/README.md`，补列证据、契约副本、提示词索引与演示集导入运行步骤，并明确全量 1194 条仍是模板、演示集是可直接跑通的核心集。

## 人工审核与修改记录

- 审核结果：修改后采纳（审核人：荀浩，2026-12-22）
- 修改内容：按实际验证结果收口请求字段与断言，由协调者/用户审核确认。
- 弃用原因：不适用
