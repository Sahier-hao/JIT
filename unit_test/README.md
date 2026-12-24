# 单元测试交付

> 四类测试总览见交付包根目录 `README.md`（相对路径 `../README.md`）。

## 当前状态（2026-12-18 重跑）

- 代码基线：`main @ 6aa850b6eeee1f24862695051ab30fcd0b557ac4`
- 状态：**通过**（`passed`）；后端 **175/175**、前端 **53/53**，失败 0、跳过 0（进程耗时约 11.4s / 3.2s）
- 范围：48 个核心函数（正常 / 边界 / 异常各 48 条）+ 增量用例；用例定义 190 个测试函数，参数化展开后共执行 228 条
- 覆盖率（同口径）：后端行 **84.62%** / 分支 **75.52%**；前端行 **96.26%** / 分支 **83.24%**
- 来源：`[AI生成]` 151 个、`[AI生成-人工修改]` 1 个、`[手写]` 38 个（按测试函数/用例计；参数化展开 228 条 = 179 AI + 1 AI修改 + 48 手写）
- 人工复核：**64/64** 完成（审核人荀浩；原 48 项 2026-11-26，增量 16 项 2026-12-18）

## 目录

```text
unit_test/
├── README.md                 # 本说明
├── tests/                    # 测试代码与清单副本（backend/、frontend/、core-tests.json、manual-review*.json 等）
├── coverage_report/          # 覆盖率报告：report.md / report.json / report-zh.pdf|html|png、coverage HTML/PDF/JSON、junit.xml
└── prompts/                  # AI 提示词归档（4 个提示词 + README.md）
```

> 交付包不含 `MANIFEST.json`：仓库根 `unit_test/MANIFEST.json` 是 2026-11-26 旧快照清单，与 2026-12-18 交付包内容不符，未复制；如需清单请以 `coverage_report/report.json` 与 `tests/core-tests.json` 为准。

## 维护源与复跑

交付副本由脚本从仓库测试源生成；真正维护源：
- 后端：`backend/tests/test_sprint2_unit_core.py`
- 前端：`frontend/src/lib/sprint2Core.test.ts`
- 交付源目录：`docs/test-delivery/sprint2-unit-test/`

### 直接跑单元测试 + 生成覆盖率网页（推荐演示）

不依赖清单审核闸门，也不受系统 `Temp` 目录权限限制：

```powershell
# 后端（预期 175 passed，-v 逐条显示用例名；跑完自动打开覆盖率网页）
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -c pytest.sprint2.ini --basetemp=..\.cache\sprint2-unit\pytest-tmp tests\test_sprint2_unit_core.py -v
start ..\.cache\sprint2-unit\backend-coverage\index.html

# 前端（预期 53 passed；跑完自动打开覆盖率网页）
Set-Location ..\frontend
npm run test:unit:sprint2
start ..\.cache\sprint2-unit\frontend-coverage\index.html
```

跑完用浏览器打开仓库根下的 `.cache/sprint2-unit/backend-coverage/index.html` 和 `.cache/sprint2-unit/frontend-coverage/index.html` 即可查看行/分支覆盖率。

### 重打包流水线

> 前置条件：需在已复核清单（`core-tests-increment.json` 无 `unconfirmed`）的分支运行；若 Windows 报系统临时目录权限错（`WinError 5`），先在当前终端将 `$env:TEMP` 与 `$env:TMP` 指向有权限的目录（如项目内 `.cache\tmp`）。

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.run_sprint2_unit
.\.venv\Scripts\python.exe -m scripts.render_sprint2_unit_report
.\.venv\Scripts\python.exe -m scripts.package_unit_test_submission
```

详细数值与逐文件覆盖率：`docs/test-delivery/sprint2-unit-test/generated/report.md`（仓库维护源路径）或本目录 `coverage_report/report.md` 与 `report.json`。
