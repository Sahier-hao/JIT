# 验收测试交付目录

> 四类测试总览见交付包根目录 `README.md`（相对路径 `../README.md`）。本目录是课程验收测试的事实、用例与证据；最终文书见 `acceptance_plan.md` 与 `acceptance_report.md`。

## 当前状态（2026-12-18）

- 候选版本：`origin/main @ 6aa850b6`（2026-12-18 完整重跑；服务端/前端性能测试报告于 2026-12-23 在候选 `6aa850b6` 重跑并绑定）
- 用例执行：**24 条**（功能 10、数据 4、界面 5、指标复算 1、文档门禁 4）→ **23 通过 / 1 不通过**（唯一不通过：AC-DOC-04 四类交付物盘点）
- 浏览器验收：Playwright 19 条用例全部通过（0 failed / 0 skipped）
- 核心/非核心功能：17/17、3/3 全部通过；核心业务闭环（登录→上传→选模型→预测→结果→导出）通过
- 模型指标（冻结测试分区 1,358 条：471 正 / 887 负，阈值 0.50）：Accuracy 72.90%、Precision 64.35%、Recall 49.04%、F1 55.66%、ROC-AUC 76.55%、AP 62.90%；独立复算与产物/API 完全一致；MET-01 口径已由验收人荀浩 2026-12-18 确认（accuracy 仅作诊断，不采用 80% 硬门槛）
- 文档门禁：DOC-001 / DOC-002 / DOC-003 通过；DOC-004 未通过（盘点 26 项全部 present / historical 0：联调截图与性能测试报告已于 2026-12-23 在候选 `6aa850b6` 重跑绑定，验收执行记录已由 2026-12-18 证据包绑定；人工事项 9 项中 present 7 / pending-signature 1 / missing 1，详见 `execution_records/verification.json`）
- 人工复核：审核人荀浩，2026-12-18
- 验收结论：**验收通过**（验收人：荀浩，日期：2026-12-18；遗留整改见 `acceptance_report.md` 第 7 节）

## 目录

```text
acceptance_test/
├── README.md                     # 本文件
├── acceptance_plan.md            # 验收测试方案（定稿）
├── acceptance_cases.md           # 24 条验收用例与执行台账
├── acceptance_cases.xlsx         # 验收用例 Excel 版（工作表“验收用例”）
├── acceptance_report.md          # 验收测试总结报告（含验收结论）
├── defect_residual.md            # 缺陷遗留评估与验收前置缺口
├── requirements_traceability.md  # 需求 → 标准 → 用例 → 证据 → 缺陷矩阵
├── prompts/                      # AI 提示词归档（12 份提示词 + README）
└── execution_records/            # 2026-12-18 脱敏证据包（verification.json、MANIFEST.sha256、functional/、data/、ui/、metrics/、docs/、screenshots/、downloads/、playwright-results.json、run-summary.json）
```

执行与打包脚本保留在仓库 `acceptance_test/scripts/`（未随交付包提交）；`team_handoff.md` 为仓库维护源整理稿，未打包。

## 复跑

以下命令在仓库根目录执行（需要仓库 `acceptance_test/scripts/` 与依赖环境）：

```powershell
# 1. 单条快速演示 AC-D-03（指标复算校验，自动起停隔离服务，需已存在前端 dist）
node acceptance_test/scripts/run_acceptance.mjs --skip-build --only AC-D-03
# 2. 完整验收（默认端口 4283/4284/4299；自动构建前端并用隔离端口起停服务）
node acceptance_test/scripts/run_acceptance.mjs
# 3. 完整验收但跳过前端构建（frontend/dist 已存在时用，省时间）
node acceptance_test/scripts/run_acceptance.mjs --skip-build

# 4. 把验收结果打包成脱敏证据目录（仅重打包时使用）
backend\.venv\Scripts\python.exe acceptance_test/scripts/package_evidence.py --target docs/evidence/acceptance-test-20261218
```

## 证据

- 本目录随包证据：`execution_records/`（对应仓库 `docs/evidence/acceptance-test-20261218/`，含 `verification.json`、`MANIFEST.sha256`、`functional/`、`data/`、`ui/`、`metrics/`、`docs/`、`screenshots/`、`downloads/`）
- 12-17 历史证据（`docs/evidence/acceptance-test-20261217/`、`docs/evidence/acceptance-test-20261217-integrated/`）只保存在仓库，未打包
- 缺陷与缺口：`defect_residual.md`；需求追踪：`requirements_traceability.md`
