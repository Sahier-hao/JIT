# JIT 系统功能测试

测试日期：2026-12-16｜代码基线：`main 4153caf6`（拉取远程最新代码后）

按照课程《系统测试—功能测试》要求执行功能测试：覆盖功能点测试、功能组合测试、业务流测试、场景测试、异常处理及容错性测试五类；每条用例包含正向或反向输入、前置条件、操作步骤、预期输出、实际输出与执行结果（Pass / Failed / N/A）。

## 交付物

| 文件 | 说明 |
|---|---|
| [功能测试用例.xlsx](功能测试用例.xlsx) | 主交付表：45 条用例的完整字段（序号、被测需求编号、用例编号、用例名称、前置条件、测试输入数据、操作步骤、预期输出、实际输出、执行结果），以及统计页、缺陷记录页、测试分类说明页、证据索引页 |
| [功能测试报告.md](功能测试报告.md) | 功能测试报告：范围、环境、结果汇总、重点通过项、缺陷、证据索引与未覆盖边界 |
| [defects.md](defects.md) | 缺陷记录（DEF-FT-01）及复现条件、定位线索、优先级与处理状态 |
| [results/results.json](results/results.json) | 机器可读执行结果（每条用例的实际输出、耗时、证据路径、环境） |
| [results/results.md](results/results.md) | 执行结果简表 |
| [evidence/screenshots/](evidence/screenshots/) | 界面截图证据（20 张） |
| [scripts/run_functional.mjs](scripts/run_functional.mjs) | 主功能测试套件：43 条，隔离后端+前端+浏览器 |
| [scripts/run_functional_pr.mjs](scripts/run_functional_pr.mjs) | PR 审查功能测试套件：2 条，隔离持续审查预览服务 |
| [scripts/build_report.py](scripts/build_report.py) | 从 `results/results.json` 生成 Excel 与 Markdown 报告 |

## 结果摘要

- 总计 **45** 条：**Pass 45 / Failed 0 / N/A 0**，通过率 **100%**。
- 分类：功能点测试 27（27 通过）、功能组合测试 1（1 通过）、业务流测试 4（4 通过）、场景测试 4（4 通过）、异常处理及容错性测试 9（9 通过）。
- 首轮发现并已修复缺陷 **DEF-FT-01**：单条预测缺少入模字段曾返回 `HTTP 503 FEATURES_INVALID`；已按 FIP-02/错误码表修复为 `HTTP 422 INPUT_SCHEMA_MISMATCH` 并保留字段定位消息，FT-35/FT-36/FT-43 及全量 45 条用例复测通过。修复记录见 [defects.md](defects.md) 与 `docs/缺陷记录.md` D-006。

## 运行方式

前置条件：

- Windows PowerShell 7 / Node.js（前端依赖已安装）；
- `backend/.venv` 已安装 `backend/requirements.txt`（本次已补齐 `PyJWT`、`cryptography`、`javalang`）；
- 主套件端口 `18900`（后端）/`18901`（前端）空闲，PR 套件端口 `19010`/`19011` 空闲。

```powershell
# 1) 主功能测试套件（43 条，约 2 分钟）
node system_test/functional/scripts/run_functional.mjs

# 2) PR 审查功能测试套件（2 条，约 3 分钟，含隔离预览服务启动）
node system_test/functional/scripts/run_functional_pr.mjs

# 3) 重新生成 Excel 与报告（需要 openpyxl 的 Python 环境）
python system_test/functional/scripts/build_report.py

# 4) 缺陷修复后端定向回归（在 backend 目录）
.venv/Scripts/python.exe -m pytest tests/test_user_predictions.py tests/test_api_route_coverage.py tests/test_api.py -q
```

说明：

- 两个套件均只使用独立临时目录 `_run/`：临时 SQLite 目录库、模型产物副本、数据集副本；不会读写开发目录 `backend/storage/catalog.sqlite3` 或修改模型/原始数据。
- PR 套件启动 `backend/tests/project_review_preview.py`，使用项目自带的受控 GitHub 响应与真实 Git 采集/模型推理；不访问真实 GitHub。
- `_run/` 是运行工作区，可在测试结束后删除；截图与结果保留在 `evidence/`、`results/`。
- 测试账号均为一次性随机用户名，不包含真实凭据；交付证据已清除本机绝对路径。
- 后端/前端运行日志写入 `_run/logs/`，不进入交付证据。

## 覆盖范围与边界

已覆盖：普通用户注册/登录/退出与异常校验、管理员初始化/登录/退出与角色隔离、首页与公开文档、算法库、模型库、工作区导航与窄屏、四主题响应式、项目登记/幂等/重命名/删除、本地真实 Git 分支分析与提交列表/详情、提交解释、CSV 异步导入/明细/导出、质量评价、清洗配方预填/预览/派生/幂等/对比、仓库构建数据集、训练实验创建/幂等/取消/重试/登记/预测评估交接、概率校准不可用边界、缺陷预测单条/批量/无标签/冻结分区/评估/特征归因、管理员模型启停/共享、管理员数据集共享、多账户隔离、网络故障提示与恢复、PR 列表同步/只读预览/个人工作单笔记持久化。

未纳入本次执行（不冒充通过）：管理员训练任务分页与多项目实验报告详情、研究模型人工发布审批与 GitHub Check 发布、DeepSeek AI 修复建议（依赖外部密钥）、VS Code 扩展与离线报告消费、真实 GitHub 网络限流与真实作者协作场景。
