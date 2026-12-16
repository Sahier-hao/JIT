# Tasks

## 1. 只读核查与缺口界定

- [x] 1.1 只读核查 PR #161（`c8d57841`）的 `system_test/functional/` 全部文件：用例表、README、报告、缺陷记录、`run_functional.mjs`、`run_functional_pr.mjs`、结果 JSON/Markdown/日志与 20 张截图。
- [x] 1.2 确认 #161 的 45 条用例、缺陷记录与未覆盖边界，按需求与正常/异常/边界、重点、反向比例与来源整理覆盖矩阵并形成去重依据（`system_test/functional_supplement/coverage_matrix.md`）。
- [x] 1.3 固定补充范围 FS-01 ~ FS-13，避免依赖 #161 未合入修复 DEF-FT-01。

## 2. 补充自动化与证据

- [x] 2.1 实现核心隔离段 `run_core.mjs`（FS-01 ~ FS-08）：一次性目录库、模型与数据集副本、端口 19120/19121；覆盖数据版本名额、训练切分/参数/配额、预测阈值、无标签 CSV、管理训练列表/详情/取消重试、模型停用历史、GitHub Check 发布边界。
- [x] 2.2 实现持续审查预览隔离段 `run_preview.mjs`（FS-09 ~ FS-13）：独立端口 19130/19131、临时根目录（运行结束清理）、受控 GitHub 响应与本地 MockTransport；覆盖管理员报告/模型详情、DeepSeek 密钥安全、AI 建议、离线报告与篡改拒绝。
- [x] 2.3 保存真实执行结果与脱敏截图：`results/core-results.json`、`results/preview-results.json`；最终合并为 `results/results.json`、`results/results.md`、`功能测试补充用例.xlsx` 与 `coverage_matrix.md`；截图 8 张不含本机绝对路径、密钥明文、数据库行或模型权重。

## 3. 来源、边界与缺陷处理

- [x] 3.1 为全部补充用例标注 `[AI生成]`，归档原始提示、工具信息与人工复核待办（`prompts/functional_supplement_01.md`）。
- [x] 3.2 明确记录仍需人工/外部环境的项目（真实 DeepSeek 调用、真实 GitHub App/Check 发布、VS Code 扩展宿主、管理员实验运行 UI、研究模型发布、人工复核签署等）。
- [x] 3.3 记录产品缺陷复现结果（本次 13/13 通过，无新增产品缺陷，见 `defect_reproductions.md`）；未修改产品源码、公共缺陷台账、人工计划/总结或他人分支。

## 4. 验证与交付

- [x] 4.1 顺序执行完整套件并通过：`node system_test/functional_supplement/scripts/run_core.mjs`（8/8 Passed）、`node system_test/functional_supplement/scripts/run_preview.mjs`（5/5 Passed）；合计 13/13，反向 9/13（69.2%）。
- [x] 4.2 运行 `python system_test/functional_supplement/scripts/build_report.py` 生成汇总并核对覆盖矩阵、Excel 与结果一致。
- [x] 4.3 在 `docs/evidence/functional-supplement-tests/` 冻结持久证据并执行 `check-evidence` 校验通过。
- [x] 4.4 通过 `openspec validate --strict` 并归档本变更、同步 `system-functional-test-delivery` 主规格。
- [x] 4.5 创建带可见证据的未合并 GitHub PR，保持与 PR #161 并存。

## Workflow follow-up

- 由组员完成 AI 生成用例的人工逐条复核、截图真实性与核心断言签署，并在需要时补充真实外部环境证据。
- 真实 DeepSeek、真实 GitHub App/Check 发布、VS Code 扩展宿主与管理员实验运行 UI 等人工/环境项另行安排验收。
