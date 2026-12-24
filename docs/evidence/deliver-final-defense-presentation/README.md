# `deliver-final-defense-presentation` 验收证据

本目录保存 `deliver-final-defense-presentation`（12 分钟终期答辩演示文稿与配套大纲／图表，已按 2026-12-24 评审意见完成修订）的核验记录、程序化审计输出、量化图表与同源 16:9 关键页预览截图。

## 1. 交付产物与体积核对

| 产物 | 相对路径 | 体积（字节） | 说明 |
| --- | --- | ---: | --- |
| 终期答辩 PPT | `docs/汇报/终期答辩汇报.pptx` | 4,484,565 | 14 页 16:9 原生可编辑，含 14 页演讲者备注、600s 展示预算与 14 张嵌入图片 |
| 终期答辩大纲 | [docs/汇报/终期答辩汇报-大纲.md](../../汇报/终期答辩汇报-大纲.md) | — | 14 页逐页结构、600s + 2 min Q&A 节奏、Q&A 预案与数据出处对账表 |
| 黑白 UML 总体架构图 | [docs/架构/JIT总体架构图-v2.0.png](../../架构/JIT总体架构图-v2.0.png) | 1,064,516 | 4320×3330 纯黑白 UML 组件图（对齐 `docs/产品设计文档.md §4.1.1`），嵌入 P3 |
| OpenSpec 流程文件剖析图 | [charts/chart-openspec-calibration-flow.png](charts/chart-openspec-calibration-flow.png) | 236,786 | `2026-12-12-add-model-probability-calibration` 六阶段产物剖析（P8） |
| 首屏移动 LCP 优化复测图 | [charts/chart-lcp-optimization.png](charts/chart-lcp-optimization.png) | 158,799 | 三页移动 Lighthouse LCP 中位数修复前后对比（CLS = 0，P11） |
| 历史对照图表 | [charts/chart-nfr01-before-after.png](charts/chart-nfr01-before-after.png) · [charts/chart-openspec-trace.png](charts/chart-openspec-trace.png) | 190,536 / 164,606 | 首版归档留存；NFR-01 核心指标现已汇总在 P11 底部 KPI 卡片 |

> 历史中期汇报 `docs/汇报/项目进展汇报-2026-10-30.pptx` 与 `docs/汇报/项目进展汇报-大纲.md` 保持原样未覆盖。

## 2. 本轮修订内容（按评审反馈）

1. **P3 架构图替换为严肃黑白 UML 组件图**：直接复用 `docs/架构/JIT总体架构图-v2.0.png`（4320×3330，源自 `docs/product-design-v2` 提交 `0498f5b8`），移除原彩色兜底图。
2. **移除竞品分析页**：删除原 P3 竞品与替代方案定位对比页，全稿重排为 14 页 16:9，展示预算精确保持 **600s（10 分钟）+ 2 分钟问答**。
3. **OpenSpec 代表性案例替换为典型功能变更流程文件剖析（P8–P9）**：改用 `2026-12-12-add-model-probability-calibration`，逐份剖析 `.openspec.yaml`、`proposal.md`、6 份 Delta Spec、`design.md`（D1–D8）、`tasks.md`（6 组 30 项全 `[x]`），并在 P9 展示真实隔离验证模型卡截图、冻结测试集 1,358 条前后对照（含诚实保留 AP `0.5997→0.5866`）、多层次测试与 SHA-256 逐字节不变校验。

## 3. 程序化审计结果摘要（[pptx-audit.json](pptx-audit.json)）

```json
{
  "pptx": "docs/汇报/终期答辩汇报.pptx",
  "bytes": 4484565,
  "widthIn": 13.333,
  "heightIn": 7.5,
  "aspect16x9": true,
  "slideCount": 14,
  "totalImages": 14,
  "totalBudgetSec": 600,
  "sensitiveHits": [],
  "issues": [],
  "passed": true
}
```

- 全部 14 页 `outOfBoundsCount == 0`、`hasNotes == true`，14 张嵌入图片均通过 Pillow `im.verify()` 校验。
- 脱敏扫描：正文、表格与演讲者备注均未命中本机用户目录绝对路径或 API 密钥／GitHub Token 模式。
- 视觉抽检修复：首轮预览发现 P9 右下角绿色卡片 5 行正文略微溢出裁剪；已将卡片高度增至 `1.76 in`、精简为 4 行要点并重建复审通过。

## 4. 数据出处对账表

| 指标／表述 | PPT 位置 | 仓库权威出处 |
| --- | --- | --- |
| 产品能力、199 操作、第 57 版迁移、4 项附加功能 | P1–P7, P13 | `docs/当前产品.md`、`docs/产品需求文档.md` |
| 黑白 UML 总体架构图 | P3 | `docs/架构/JIT总体架构图-v2.0.png`（对齐 `docs/产品设计文档.md §4.1.1`） |
| 演示主线与脱敏截图 | P5–P7 | `docs/演示脚本.md`、`docs/evidence/demo-walkthrough/screenshots/offline/` |
| OpenSpec 典型流程文件（概率校准） | P8–P9 | `openspec/changes/archive/2026-12-12-add-model-probability-calibration/` |
| 概率校准量化对照、模型卡截图与 SHA-256 校验 | P9 | `docs/evidence/add-model-probability-calibration/README.md`、`03-reliability-card.png` |
| 单元测试（48 函数 / 196 条 / 覆盖率提升） | P10 | `unit_test/README.md` |
| 集成测试（199 × 6 = 1,194 机器通过 / 54 待签署） | P10, P12 | `integration_test/README.md` |
| 系统功能 45/45 与补充 13/13（反向 28/58） | P10 | `system_test/functional/功能测试报告.md`、`system_test/functional_supplement/README.md` |
| NFR-01 P95、吞吐比、负载／压力与 LCP 复测 | P11 | `docs/evidence/fix-nfr01-single-prediction-latency/nfr01-models-before-after.json`、`system_test/performance/FINAL_REPORT.md` |
| 安全报告待补边界 | P12 | `system_test/security/README.md` |
| 验收测试 21/24、核心 17/17、复算差 0 与待补项 | P10, P12 | `acceptance_test/requirements_traceability.md`、`acceptance_test/team_handoff.md` |
| 关键缺陷 `PERF-DEF-01/02`、`D-005`/`D-006`/`D-007` | P12 | `system_test/performance/defects.md`、`docs/缺陷记录.md` |

## 5. 架构图与新流程剖析图

![系统总体架构图（黑白 UML 组件图）](../../架构/JIT总体架构图-v2.0.png)

![OpenSpec 概率校准六阶段流程剖析图](charts/chart-openspec-calibration-flow.png)

## 6. 同源 16:9 关键页预览截图

| 页面 | 文件 | 体积（字节） |
| --- | --- | ---: |
| P1 封面 | [slide-p01-cover.png](slide-p01-cover.png) | 193,005 |
| P3 系统总体架构（黑白 UML） | [slide-p03-architecture.png](slide-p03-architecture.png) | 436,085 |
| P8 OpenSpec 流程文件解剖 | [slide-p08-openspec-flow.png](slide-p08-openspec-flow.png) | 403,145 |
| P9 概率校准验证与归档 | [slide-p09-openspec-verify.png](slide-p09-openspec-verify.png) | 278,955 |
| P10 四类测试汇总 | [slide-p10-four-tests.png](slide-p10-four-tests.png) | 211,607 |

![P1 封面预览](slide-p01-cover.png)

![P3 黑白 UML 架构图预览](slide-p03-architecture.png)

![P8 OpenSpec 流程文件解剖预览](slide-p08-openspec-flow.png)

![P9 概率校准验证与归档预览](slide-p09-openspec-verify.png)

![P10 四类测试汇总预览](slide-p10-four-tests.png)
