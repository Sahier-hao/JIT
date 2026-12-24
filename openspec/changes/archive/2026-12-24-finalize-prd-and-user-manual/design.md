## Context

当前 `main`（`6e26ba2f`）已完成核心产品能力收敛与四类测试目录建设，并包含 64 个主规格、16 篇站内文档（`frontend/content/docs/articles/`）、`docs/当前产品.md`、`docs/演示脚本.md`、`docs/PR审查使用指南.md`、`docs/运维与升级.md` 以及脱敏演示截图集 `docs/evidence/demo-walkthrough/screenshots/`。但 `docs/产品需求文档.md` 仍停留在 2026-10-30 v1.3 评审稿，且缺少独立可离线阅读的 `docs/用户手册.md` 与对应 PDF。变更动机与范围见 [proposal.md](proposal.md)，验收行为要求见 [specs/release-product-documentation/spec.md](specs/release-product-documentation/spec.md)。

## Goals / Non-Goals

**Goals:**

- 以仓库当前事实源为基础，完成 `docs/产品需求文档.md`（v2.0 签署终稿）的全面更新、NFR-01～NFR-04 实测回填、竞品对比补强与 PDF 导出。
- 复用现有 16 篇站内文档与两份使用／运维指南及真实脱敏截图，汇编可离线阅读的 `docs/用户手册.md` 并导出 PDF。
- 确保 `docs/README.md` 导航、PRD v2.0 与《用户手册》通过 `backend/scripts/check_docs_links.py` 0 死链校验，并沉淀可复核的交付验收证据。
- 明确飞书端“新建 V2.0 保留旧版”与手册归档的人工收口路径。

**Non-Goals:**

- 不改写由其他成员负责的 `docs/产品设计文档.md`。
- 不在本变更中制作 12 分钟终期答辩 PPT（`终期答辩汇报.pptx`）或补充系统架构图；这部分拆入后续顺序变更 `deliver-final-defense-presentation`，以避免外部依赖阻塞文档终稿收口。
- 不修改前后端代码、数据库迁移、模型产物、OpenAPI 契约或站内 `#/docs` 文档中心（`product-documentation`）的构建与页面行为。
- 不代写或伪造尚未执行的人工验收总结、安全扫描报告或真实用户走查结论。

## Decisions

### 1. 权威事实源分层

- **产品行为与边界**：以 `docs/当前产品.md` 与 `openspec/specs/` 为唯一权威；历史 PRD 条目若与之冲突，按现行实现更新并保留简要版本变更记录。
- **专项能力说明**：引用 `docs/缺陷类型分类.md`、`docs/数据质量评价.md`、`docs/审查建议.md`、`docs/研究模型生命周期与发布评价.md`、`docs/作者方法复现.md` 与 `docs/多语言JIT验证.md` 作为细则来源，不在 PRD 中另造平行口径。
- **NFR 与测试证据**：引用 `system_test/performance/FINAL_REPORT.md`、`acceptance_test/requirements_traceability.md`、`acceptance_test/team_handoff.md`、`docs/evidence/fix-nfr01-single-prediction-latency/` 与 `docs/evidence/optimize-mobile-lcp-performance-recheck/` 等仓库已归档实测材料。
- **《用户手册》正文源**：基于 `frontend/content/docs/articles/` 全部 16 篇文档、`docs/PR审查使用指南.md` 与 `docs/运维与升级.md` 进行结构化汇编与衔接润色，保持与站内文档术语一致，不重起炉灶。
- **取舍**：避免人工重新口述导致站内文档、PRD、手册三处表述漂移；代价是需要同步核对文章间交叉引用与相对路径。

### 2. NFR 诚实回填与边界分层

- 在 PRD v2.0 第七章中，把每项 NFR 拆成“已实测并有仓库证据的子项”与“尚未完成／待外部补齐的子项”两层陈述，逐项附上可点击证据路径。
- 对真实 LAN 四客户端、A11-6 真实用户走查、SonarQube／ZAP 真实扫描报告、未执行故障注入项保留如实状态，不借用回环测试或空脚手架冒充完成。
- **备选方案与放弃原因**：曾考虑等所有外部测试补齐后再更新 PRD，但会阻塞 Sprint 3 完整产品文档交付；当前采用诚实回填方案，待后续测试报告到位后只需增量刷新对应单元格。

### 3. 截图复用与脱敏路径策略

- 《用户手册》直接通过仓库相对路径引用 `docs/evidence/demo-walkthrough/screenshots/offline/` 或 `online/` 中已脱敏的真实截图（如登录、项目、SZZ／数据质量、训练评估、预测解释、PR 行级高亮、规则与 AI 建议、VS Code 插件与管理工作区）。
- **优点**：不重复复制大型二进制图片、天然受 `backend/scripts/check_docs_links.py` 校验，且符合隔离演示环境的脱敏约束。
- **取舍**：导出 PDF 时须使用支持解析相对本地图片的导出链路，并核验导出结果无缺图或缩放模糊。

### 4. 新增独立能力 `release-product-documentation`

- 将离线交付的 PRD v2.0 与《用户手册》独立命名为 `release-product-documentation`，而不扩写既有 `product-documentation`（专指匿名 `#/docs` 前端文档中心）。
- **理由**：两者生命周期、消费方式和校验手段完全不同，拆开后不影响站内文档中心的现有测试与构建契约。

### 5. PDF 导出与飞书多版本保留约定

- 仓库保留 Markdown 源文件作为唯一版本控制主源，导出的 PDF 作为提交备用产物（输出位置与渲染抽检记录在 `docs/evidence/finalize-prd-and-user-manual/` 或约定交付目录中确认，避免无序散落）。
- 飞书端通过新建《产品需求文档 V2.0》交付，保留既有历次版本不覆盖；仓库外上传动作列入 `tasks.md` 的 `Workflow follow-up`，不作为自动化代码校验门禁。

## Risks / Trade-offs

- **既有文档死链影响全量校验** → `backend/scripts/check_docs_links.py` 会扫描整个 `docs/` 目录；实施时若发现历史既有死链（例如 `docs/项目文件索引.md` 中的失效路径），需先定位来源并最小化修复，确保脚本整体退出码为 0。
- **PDF 渲染器对中文表格与相对图片路径兼容性差异** → 导出后需逐章抽检两份 PDF 的封面／目录、宽表格换行、代码块与截图清晰度，必要时调整 Markdown 表格列宽或图片宽度。
- **外部测试状态变动导致 NFR 表轻微滞后** → NFR 回填统一绑定本次读取的提交与证据路径；若终期答辩前补齐安全扫描或用户走查，在后续变更或小修提交中按相同格式增量更新。
- **飞书同步与仓库脱节** → 在 `Workflow follow-up` 中明确“以仓库签署终稿为准同步飞书新建 V2.0 文档并保留旧版”，避免多人同时在线编辑产生两份不一致的最新版。

## Migration Plan

- 仓库侧：`docs/产品需求文档.md` 通过 Git 历史保留 v1.0～v1.3，本次直接原地更新为 v2.0 签署终稿并在变更日志中记录升级说明与日期。
- 飞书侧：保留既有 V1.x 文档不动，新建《产品需求文档 V2.0》粘贴／导入最新终稿并建立《用户手册》归档入口。
- 回滚策略：如评审发现重大事实偏差，可通过 Git revert 恢复上一版本或发修订版 v2.1，不得删除既有飞书历史文档。
