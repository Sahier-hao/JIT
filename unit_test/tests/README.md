# Sprint2 单元测试交付副本

本目录保存 `unit_test/` 打包时从仓库测试源复制来的测试文件与机器清单；测试的真正维护源是 `backend/tests/test_sprint2_unit_core.py` 与 `frontend/src/lib/sprint2Core.test.ts`，复跑与新增用例以维护源为准。

## 文件

| 文件 | 说明 |
|---|---|
| `backend/test_sprint2_unit_core.py` | 后端核心纯逻辑 pytest 用例交付副本（当前 137 个测试函数）；维护源 `backend/tests/test_sprint2_unit_core.py` |
| `frontend/sprint2Core.test.ts` | 前端领域/契约纯函数 Vitest 用例交付副本（当前 53 条用例）；维护源 `frontend/src/lib/sprint2Core.test.ts` |
| `core-tests.json` | 原始机器清单：48 个核心函数（后端/前端）、正常/边界/异常用例映射、来源与提示词文件 |
| `manual-review.json` | 人工复核记录：48 项 decisions，状态 completed，审核人荀浩，2026-11-26（历史审核徐卓航 2026-11-19） |
| `manual-review-checklist.md` | 人工复核清单：逐函数列出业务规则、输入、预期值与变化 |
| `mutation-checks.md` | 4 组隔离反证（预测列、同时间戳切分、预算触线、分档阈值）及触发用例 |

本次重新打包后，交付副本与维护源一致。2026-12-17 追加的后端分支边界增量用例未改写原始 48 项清单与已签署复核记录，单独登记在 `docs/test-delivery/sprint2-unit-test/core-tests-increment.json`（16 项 additions），对应提示词见 `unit_test/prompts/backend-sprint2-unit-branch-increment.md`。交付包由 `python -m scripts.package_unit_test_submission`（在 `backend/` 下）重新生成。

## 复跑与核对

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.validate_sprint2_unit_inventory --require-sources
.\.venv\Scripts\python.exe -m pytest -c pytest.sprint2.ini tests\test_sprint2_unit_core.py

Set-Location ..\frontend
npm.cmd run test:unit:sprint2
```

报告与覆盖率见 `unit_test/coverage_report/`，总说明见 `unit_test/README.md`。
