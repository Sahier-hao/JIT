## Why

随着 `finalize-prd-and-user-manual` 归档合入 `main`（`fd816f20`），Final Release 所需的《产品需求文档》（v2.0 终稿）与独立《用户手册》已交付完成，仅剩课程要求的 12 分钟终期答辩展示材料（10 分钟展示 + 2 分钟问答）。现有 `docs/汇报/项目进展汇报-2026-10-30.pptx` 停留在 Sprint 2 中期（5 分钟、9 页），尚未覆盖最终产品能力、四项课程附加功能、代表性 OpenSpec 变更归档全链路与四类测试量化结论；同时外部新版系统架构图尚未合入 `docs/架构/`，部分外部安全扫描与人工签署仍在收口，需要通过“架构图可替换槽位 + 仓库真实测试证据与诚实边界”规范化完成终期答辩 PPT 的建立与验收。

## What Changes

- 新增可编辑 16:9 终期答辩汇报 `docs/汇报/终期答辩汇报.pptx` 与配套口播大纲 `docs/汇报/终期答辩汇报-大纲.md`，严格按 10 分钟展示 + 2 分钟问答编排并覆盖全部 6 项必讲内容（用户问题与价值含竞品对比、关键架构与技术决策、对齐 `docs/演示脚本.md` 的核心用户场景演示、代表性 OpenSpec 归档变更全链路、四类测试量化结论与关键缺陷修复、项目总结与已知局限）。
- 针对 `docs/架构/` 尚未合入外部定稿架构图的情况，基于 `docs/当前产品.md`、`docs/架构/入口与端点分层清单.md` 与 `docs/项目代码导读.md` 绘制高分辨率现状兜底架构图 `docs/架构/系统总体架构图-现状兜底.png`，以独立可替换图片槽位嵌入 PPT；后续获得新版架构图后可直接原地替换重导出，不越界改写 `docs/产品设计文档.md`。
- 选用已归档且证据链完整的 `2026-12-09-fix-nfr01-single-prediction-latency` 作为代表性 OpenSpec 变更，串联缺陷暴露（`PERF-DEF-01/02`）→ `proposal` → `specs` → `design` → `tasks` → 迁移与缓存实现 → 量化复测 → 归档并同步 `prediction-performance` 主规格。
- 按仓库权威测试报告诚实汇总单元、集成、系统、验收四类测试量化结果与关键缺陷修复，对尚未闭环的外部项（SonarQube／ZAP 真实报告、真实 LAN 四客户端、A11-6 真实用户走查及部分人工签署）如实标注边界。
- 留存可核验交付证据至 `docs/evidence/deliver-final-defense-presentation/`（含 PPTX 几何与边界核验、架构图与关键页视觉抽检图、数据出处对账表）并更新 `docs/README.md` 汇报导航。

## Capabilities

### New Capabilities

- `final-defense-presentation`: 12 分钟终期答辩 PPT（10 分钟展示 + 2 分钟问答）的内容结构、可替换架构图槽位、代表性 OpenSpec 全链路、四类测试量化结论与诚实边界、视觉脱敏规范及验收证据要求。

### Modified Capabilities

<!-- 无。不修改任何既有产品功能规格、文档中心规格或 PRD／用户手册交付规格。 -->

## Impact

- 新增交付物：`docs/汇报/终期答辩汇报.pptx`、`docs/汇报/终期答辩汇报-大纲.md`、`docs/架构/系统总体架构图-现状兜底.png`。
- 涉及索引与证据：更新 `docs/README.md` 汇报导航，新增 `docs/evidence/deliver-final-defense-presentation/`。
- 不改动 `docs/产品设计文档.md`、前后端业务代码、数据库迁移、模型产物、OpenAPI 契约，也不覆盖历史汇报 `docs/汇报/项目进展汇报-2026-10-30.pptx`。
