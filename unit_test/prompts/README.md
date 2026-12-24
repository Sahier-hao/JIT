# Sprint2 单元测试提示词归档

本目录按课程 AI 辅助要求保存 Sprint2 单元测试的原始任务提示词，供追溯测试生成过程。

## 文件

| 文件 | 工具/日期 | 用途 | 关联交付物 |
|---|---|---|---|
| `backend-sprint2-unit-core.md` | OpenAI Codex；`deliver-sprint2-unit-test-report` | 后端核心纯逻辑单元用例与测试基础设施提示词 | `backend/tests/test_sprint2_unit_core.py`、`unit_test/tests/backend/` |
| `frontend-sprint2-unit-core.md` | OpenAI Codex；`deliver-sprint2-unit-test-report` | 前端领域与契约纯函数单元用例提示词 | `frontend/src/lib/sprint2Core.test.ts`、`unit_test/tests/frontend/` |
| `unit_test_sprint2_extension_01.md` | OpenAI Codex；2026-11-26 | 补测提示词：正式预测、切分/指标边界、前端分档与序列化变换，以及交付草稿 | `unit_test/tests/`、`core-tests.json`、`unit_test/coverage_report/` |
| `backend-sprint2-unit-branch-increment.md` | Claude Code；`deepseek-v4.1-flash`；2026-12-17 | 后端分支边界增量用例提示词（空输入、非法标签/成本、自定义比例预设、输入 ID 与溢出校验） | `backend/tests/test_sprint2_unit_core.py`、`docs/test-delivery/sprint2-unit-test/core-tests-increment.json` |

## 说明

- 文件保存完整任务提示词原文（非隐藏系统提示或模型内部提示）；增量提示词文件只保留与增量测试相关的部分。
- 原始 48 个核心函数的来源标注见 `unit_test/tests/core-tests.json`，人工审核结论见 `unit_test/tests/manual-review.json`（审核人荀浩，2026-11-26）。
- 2026-12-17 增量用例单独维护在 `core-tests-increment.json`，不覆盖既有清单与签署；交付说明与复跑命令见 `unit_test/README.md`。
- 维护源提示词归档在 `docs/test-delivery/sprint2-unit-test/prompts/`，本目录随 `unit_test/` 交付包打包，内容一致。
