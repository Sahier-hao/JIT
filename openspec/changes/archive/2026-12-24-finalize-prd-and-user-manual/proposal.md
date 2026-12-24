## Why

当前仓库中的 `docs/产品需求文档.md` 仍停留在 2026-10-30 v1.3 评审稿，尚未覆盖双工作区账户、完整 SZZ 与缺陷类型分类、数据质量评价与清洗、多模型与研究模型生命周期、概率校准、CodeBERT 语义融合、多方法 XAI、PR 行级高亮、规则/模板/DeepSeek AI 修复建议、VS Code 审查工作台及 CI 回归等已落地能力，也仍保留“待建/待测/待评审/不自建 SZZ”等过期表述。同时，Sprint 3「完整产品文档」与 Final Release「全部 OpenSpec 变更归档且当前规格与产品一致」要求在交付前提供一份签署定稿的 PRD v2.0 与一份脱离运行环境仍可完整阅读的独立《用户手册》（均含可提交 PDF 并与飞书最新版本保持同步），因此需要先收口这两项核心产品文档交付规范。

## What Changes

- 将 `docs/产品需求文档.md` 升级定稿为 v2.0 签署终稿：补齐全部最终已实现能力（显式映射 4 项课程附加功能），去除与 `docs/当前产品.md` 及现有主规格冲突的过期表述；按仓库现有实测证据诚实回填 NFR-01～NFR-04（性能、可靠性、易用性/无障碍、安全隔离）并对未完成的外部测试项如实标注边界；补强“竞品与替代方案对比”（SonarQube、CodeQL、CodeRabbit、人工经验排序）；导出 PDF 备用，并在飞书侧以新建 V2.0 文档的方式保留历次旧版不覆盖。
- 汇编独立可提交的 `docs/用户手册.md`：直接基于现有 16 篇站内文档（`frontend/content/docs/articles/`）、`docs/PR审查使用指南.md` 与 `docs/运维与升级.md` 整理成册，覆盖本地安装与启动、普通用户核心闭环、管理员工作区、VS Code 插件使用、模型分数与局限边界 FAQ；复用 `docs/evidence/demo-walkthrough/screenshots/` 等脱敏真实界面截图确保离线可读；通过 `backend/scripts/check_docs_links.py` 0 死链检查，导出 PDF 并归档至飞书指定目录。
- 明确范围边界：不改写由其他成员负责的 `docs/产品设计文档.md`；12 分钟终期答辩 PPT（`终期答辩汇报.pptx`）与架构图槽位拆入后续顺序变更 `deliver-final-defense-presentation`。

## Capabilities

### New Capabilities

- `release-product-documentation`: 最终交付版产品需求文档 v2.0 与独立离线可读《用户手册》的完整性、事实一致性、NFR 诚实回填、0 死链校验及 PDF／飞书版本化交付规范。

### Modified Capabilities

<!-- 无。不修改站内公开文档中心（`product-documentation`）的既有 Web 行为要求。 -->

## Impact

- 涉及交付文档：`docs/产品需求文档.md`、新建 `docs/用户手册.md`、两份配套 PDF 导出文件及 `docs/README.md` 导航入口。
- 涉及验收证据：新增 `docs/evidence/finalize-prd-and-user-manual/` 存放链接校验输出、PDF 抽检截图与一致性核对摘要。
- 不改动前后端业务代码、数据库迁移、模型产物、OpenAPI 契约、站内 `#/docs` 文档中心构建与路由，也不修改 `docs/产品设计文档.md`。
