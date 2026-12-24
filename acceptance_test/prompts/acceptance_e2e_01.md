# 提示词：Playwright 真实浏览器验收脚本

## 基本信息

- 使用工具：Claude Code
- 使用日期：2026-12-10
- 关联文件：`frontend/e2e/acceptance/`、`frontend/playwright.acceptance.config.ts`、`acceptance_test/scripts/run_acceptance.mjs`、`acceptance_test/scripts/acceptance_server.py`

## 提示词原文

角色：验收自动化工程师，目标是让组员能一键复跑真实浏览器验收。

背景：项目前端 React + TypeScript + Vite，后端 FastAPI + SQLite。已有 `frontend/playwright.config.ts` 默认启动 Vite dev；正式验收必须使用生产构建。已有 `frontend/e2e/prediction-workflows.spec.ts`、`training-model-evaluation.spec.ts`、`ui-acceptance.spec.ts`、`backend/scripts/acceptance_environment.py` 可复用其隔离思路、账号与夹具，但不要直接依赖其专用模式。

任务：

1. 新建验收专用 Playwright 配置，连接由运行脚本启动的 `vite preview`（生产构建）与隔离 FastAPI，不使用 Vite dev。
2. 新建隔离后端脚本：复制真实模型产物（9 个六字段 + 1 个 14 维），初始化独立 SQLite，导入已有公开数据集，开放共享；不写默认开发库。
3. 新建一键运行脚本：生产构建 → 启动后端/预览 → 等待健康 → 初始化管理员账户 → 运行 Playwright → 指标复算 → 文档/契约检查 → 停止进程。
4. 用例覆盖：注册/登录/错误密码、CSV 导入与无效表头恢复、选真实兼容模型批量预测、单条同分、刷新/历史重开、导出 CSV 对账、无标签 CSV、非默认模型身份、项目分支分析、用户训练与登记、桌面/窄屏/空态/失败恢复/键盘、文档中心。
5. 每步保存带编号截图；API 请求/响应、下载文件和指标 JSON 写入 `acceptance_test/execution_records/`；失败保留 trace。
6. 测试账号使用一次性临时库中的固定测试账号，不接触真实用户数据；证据不得包含本机绝对路径、密钥或数据库行。

输出：可执行脚本、Playwright 配置与 spec 文件、运行说明。

## 大模型输出摘要

生成 4 个 spec（functional/data/ui/extended）、配置、隔离后端、运行脚本；19 条浏览器用例全部通过；证据含 30 张截图、2 个导出 CSV、用例 JSON、Playwright JSON 与运行摘要。使用 Microsoft Edge（Playwright Chromium 通道），桌面 1440×900、窄屏 390×844。

## 人工审核与修改记录

- 审核结果：已审核采纳（审核人：荀浩，2026-12-22）
- 修改内容：已逐条核对无实质逻辑修改，确认采纳（审核人：荀浩，2026-12-22）
- 备注：模型身份断言、精度容差、账户隔离与训练产物归属已由荀浩复核；真实用户走查（A11-6）不纳入本轮范围（负责人确认，2026-12-23），课程考核未要求真实用户走查，可用性/界面已由自动化验收 AC-U-01～AC-U-05 与功能测试覆盖。
