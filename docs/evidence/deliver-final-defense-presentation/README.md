# `deliver-final-defense-presentation` 验收证据

本目录保存 `deliver-final-defense-presentation`（12 分钟终期答辩演示文稿与配套大纲／图表）的核验记录、程序化审计输出、量化图表与同源 16:9 关键页预览截图。

## 1. 交付产物与体积核对

| 产物 | 相对路径 | 体积（字节） | 说明 |
| --- | --- | ---: | --- |
| 终期答辩 PPT | `docs/汇报/终期答辩汇报.pptx` | 3,197,607 | 15 页 16:9 原生可编辑，含 15 页演讲者备注、600s 展示预算与 14 张嵌入图片 |
| 终期答辩大纲 | [docs/汇报/终期答辩汇报-大纲.md](../../汇报/终期答辩汇报-大纲.md) | — | 逐页结构、6 项必讲映射、600s + 2 min Q&A 节奏、Q&A 预案与数据出处对账表 |
| 现状兜底架构图 | [docs/架构/系统总体架构图-现状兜底.png](../../架构/系统总体架构图-现状兜底.png) | 323,373 | 独立图片槽位（P4），外部定稿新版架构图合入后可原位替换重导出 |
| OpenSpec 七阶段链路图 | [charts/chart-openspec-trace.png](charts/chart-openspec-trace.png) | 164,606 | `2026-12-09-fix-nfr01-single-prediction-latency` 全链路 |
| NFR-01 八模型与吞吐对比图 | [charts/chart-nfr01-before-after.png](charts/chart-nfr01-before-after.png) | 190,536 | 直接读取 `nfr01-models-before-after.json` 原始数值绘制 |
| 首屏移动 LCP 优化复测图 | [charts/chart-lcp-optimization.png](charts/chart-lcp-optimization.png) | 158,799 | 三页移动 Lighthouse LCP 中位数修复前后对比（CLS = 0） |

> 历史中期汇报 `docs/汇报/项目进展汇报-2026-10-30.pptx` 与 `docs/汇报/项目进展汇报-大纲.md` 保持原样未覆盖。

## 2. 程序化审计结果摘要（[pptx-audit.json](pptx-audit.json)）

```json
{
  "pptx": "docs/汇报/终期答辩汇报.pptx",
  "bytes": 3197607,
  "widthIn": 13.333,
  "heightIn": 7.5,
  "aspect16x9": true,
  "slideCount": 15,
  "totalImages": 14,
  "totalBudgetSec": 600,
  "sensitiveHits": [],
  "issues": [],
  "passed": true
}
```

- 全部 15 页 `outOfBoundsCount == 0`、`hasNotes == true`，14 张嵌入图片均通过 Pillow `im.verify()` 非空与完整性校验。
- 时长预算审计：首轮检出总预算 620s（超出 600s 目标 20s），已同步在 P3（45→40s）、P5（40→35s）、P7（55→50s）、P13（40→35s）各收紧 5s，与 [终期答辩汇报-大纲.md](../../汇报/终期答辩汇报-大纲.md) 精确对齐为 **600s（10 分钟）+ 2 分钟问答**。
- 脱敏扫描：正文、表格与演讲者备注均未命中本机用户目录绝对路径或 API 密钥／GitHub Token 模式。
- 视觉抽检修复：首轮预览发现 P10 右上角计时胶囊换行（`w=1.38 in` 过窄）与预览 HTML 表格缺 `box-sizing: border-box`；已将胶囊宽度自适应扩展至 `1.85 in`（长标签 `2.45 in`）并修正表格渲染预览，重建复审后全部通过。

## 3. 验证命令说明

- `python <scratch>/build_defense_pptx.py`：使用隔离目录中的 `python-pptx` 构建原生可编辑 PPTX（不修改 `backend/.venv` 与 `frontend/node_modules`）。
- `python <scratch>/audit_defense_pptx.py`：输出 [pptx-audit.json](pptx-audit.json) 并导出 4 页同源 HTML 预览。
- `node <scratch>/render_slide_previews.mjs`：通过本机 Playwright/Chrome 渲染以下 4 张关键页 16:9 预览图。
- `backend/.venv/Scripts/python.exe backend/scripts/check_docs_links.py`：文档相对链接 0 死链检查（退出码 0）。

> 本机未安装 Microsoft Office / LibreOffice / WPS，实机翻页与字体换行复核列为 `tasks.md` 的后续待办（Workflow follow-up）。

## 4. 数据出处对账表

| 指标／表述 | PPT 位置 | 仓库权威出处 |
| --- | --- | --- |
| 产品能力、199 操作、第 57 版迁移、4 项附加功能 | P1–P8, P14 | `docs/当前产品.md`、`docs/产品需求文档.md` |
| 竞品与替代方案对比 | P3 | `docs/产品需求文档.md`（§4.5） |
| 架构分层与端点清单 | P4–P5 | `docs/架构/入口与端点分层清单.md`、`docs/项目代码导读.md` |
| 演示主线与脱敏截图 | P6–P8 | `docs/演示脚本.md`、`docs/evidence/demo-walkthrough/screenshots/offline/` |
| 归档数（186）／主规格（65）／站内文档（16） | P14 | `openspec/changes/archive/`、`openspec/specs/`、`frontend/content/docs/articles/` |
| NFR-01 修复前后 P95、吞吐比、误差 `1.11e-16` | P9–P10, P12 | `docs/evidence/fix-nfr01-single-prediction-latency/nfr01-models-before-after.json` |
| 单元测试（48 函数 / 196 条 / 覆盖率提升） | P11 | `unit_test/README.md` |
| 集成测试（199 × 6 = 1,194 机器通过 / 54 待签署） | P11, P13 | `integration_test/README.md`、`docs/当前产品.md` |
| 系统功能 45/45 与补充 13/13（反向 28/58） | P11 | `system_test/functional/功能测试报告.md`、`system_test/functional_supplement/README.md` |
| 负载／压力／瞬时并发与三页移动 LCP 复测 | P12 | `system_test/performance/FINAL_REPORT.md`、`docs/evidence/optimize-mobile-lcp-performance-recheck/` |
| 安全报告待补边界 | P13 | `system_test/security/README.md` |
| 验收测试 21/24、核心 17/17、复算差 0 与待补项 | P11, P13 | `acceptance_test/requirements_traceability.md`、`acceptance_test/team_handoff.md` |
| 关键缺陷 `PERF-DEF-01/02`、`D-005`/`D-006`/`D-007` | P9, P13 | `system_test/performance/defects.md`、`docs/缺陷记录.md` |

## 5. 架构图与量化图表

![系统总体架构图（现状兜底）](../../架构/系统总体架构图-现状兜底.png)

![OpenSpec 七阶段链路图](charts/chart-openspec-trace.png)

![NFR-01 修复前后 P95 与并发吞吐对比图](charts/chart-nfr01-before-after.png)

![三页移动 LCP 优化复测图](charts/chart-lcp-optimization.png)

## 6. 同源 16:9 关键页预览截图

| 页面 | 文件 | 体积（字节） |
| --- | --- | ---: |
| P1 封面 | [slide-p01-cover.png](slide-p01-cover.png) | 193,005 |
| P4 系统总体架构（可替换槽位） | [slide-p04-architecture.png](slide-p04-architecture.png) | 459,879 |
| P10 NFR-01 实现改动与量化复测 | [slide-p10-openspec-perf.png](slide-p10-openspec-perf.png) | 276,774 |
| P11 四类测试概述与量化汇总 | [slide-p11-four-tests.png](slide-p11-four-tests.png) | 211,406 |

![P1 封面预览](slide-p01-cover.png)

![P4 系统总体架构预览](slide-p04-architecture.png)

![P10 NFR-01 量化复测预览](slide-p10-openspec-perf.png)

![P11 四类测试汇总预览](slide-p11-four-tests.png)
