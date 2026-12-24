## 1. 产品需求文档 v2.0 更新与定稿

- [x] 1.1 对照 `docs/当前产品.md`、64 个主规格及专项说明（`docs/缺陷类型分类.md`、`docs/数据质量评价.md`、`docs/审查建议.md`、`docs/研究模型生命周期与发布评价.md`、`docs/作者方法复现.md`、`docs/多语言JIT验证.md`）梳理最终能力与 4 项课程附加功能映射表，核对无遗漏能力且未把未开放能力或离线研究模型写成普通用户已可用功能。
- [x] 1.2 更新 `docs/产品需求文档.md` 的版本信息、变更日志、前言、名词解释、功能范围与用户故事状态（补齐双工作区账户、完整 SZZ 与缺陷类型分类、数据质量评价与清洗、多模型与研究模型生命周期、概率校准、CodeBERT 语义融合、多方法 XAI、PR 审查与三档行级高亮、规则／模板／DeepSeek AI 修复建议、VS Code 审查工作台、GitHub Check 与 CI 回归），全文检索确认无“待建/待实测/待评审/不自建 SZZ/仅六字段逻辑回归”等过期矛盾表述。
- [x] 1.3 按 `system_test/performance/FINAL_REPORT.md`、`acceptance_test/requirements_traceability.md`、`acceptance_test/team_handoff.md`、`docs/evidence/fix-nfr01-single-prediction-latency/` 与 `docs/evidence/optimize-mobile-lcp-performance-recheck/` 等实测证据回填第七章 NFR-01～NFR-04 表格，逐条附可点击仓库证据路径，并如实标注真实 LAN 四客户端、A11-6 真实用户走查、SonarQube／ZAP 真实扫描报告与未执行故障注入等边界，确认无编造通过结论。
- [x] 1.4 补强“竞品与替代方案对比”章节，覆盖 SonarQube、CodeQL、CodeRabbit、人工按时间／规模／经验排序与本项目五类对象（含分析粒度、核心机制、可解释性、离线可复现／可核验性与适用边界），核验引用口径准确且不含虚构跑分。
- [x] 1.5 将 `docs/产品需求文档.md` 状态更新为 v2.0 签署终稿（保留审核／签署信息），逐节与 `docs/当前产品.md` 核对零冲突，并导出可提交 PDF 文件且抽检确认中文排版、表格、目录和图片完整无截断。

## 2. 独立《用户手册》汇编与截图集成

- [x] 2.1 盘点 `frontend/content/docs/articles/` 全部 16 篇站内文档、`docs/PR审查使用指南.md` 与 `docs/运维与升级.md`，拟定独立成册目录并完成 `docs/用户手册.md` 汇编，核对正文覆盖全部 16 篇来源核心内容且术语与 `docs/当前产品.md` 一致。
- [x] 2.2 补齐并核验手册必备章节：本地安装与启动步骤（含 `catalog-init`、`dev.cmd` 及分端启动）、普通用户核心闭环（建项目 → 分支分析 → 数据管理／质量评价／清洗 → 训练 → 预测／评估 → PR 审查工作单／行级高亮／规则与 AI 建议）、管理员工作区（模型／数据／实验／报告）、VS Code 插件使用及模型分数／局限边界 FAQ，每项带前置条件与失败恢复说明。
- [x] 2.3 通过相对路径在 `docs/用户手册.md` 核心操作章节嵌入 `docs/evidence/demo-walkthrough/screenshots/` 等脱敏真实界面截图及图注，逐张确认无真实账号凭据、API 密钥、私有仓库或本机绝对路径，且图文状态对应一致。
- [x] 2.4 导出 `docs/用户手册.md` 为独立 PDF 文件并抽检全篇渲染效果，确认脱离本地运行环境时评阅老师仅阅读 PDF／Markdown 即可看懂完整操作流程且无缺图或文字溢出。

## 3. 文档导航、链接校验与验收证据

- [x] 3.1 在 `docs/README.md` 增加《用户手册》与 PRD v2.0 的导航说明（保持简洁并按既有目录结构放置），核对链接路径准确。
- [x] 3.2 在仓库根目录运行 `python backend/scripts/check_docs_links.py`，确认退出码为 0、受检文档 0 死链；若发现历史既有死链，记录具体位置并做最小化修复后复跑通过。
- [x] 3.3 在 `docs/evidence/finalize-prd-and-user-manual/` 留存链接校验命令输出、PRD v2.0 与《用户手册》PDF 抽检截图以及与 `docs/当前产品.md` 一致性核对摘要，核验不含密钥、私有仓库数据或本机绝对路径。

## Workflow follow-up

- 在飞书协作空间新建《产品需求文档 V2.0》（不覆盖此前所有历史版本），并核对飞书最新版正文与仓库 `docs/产品需求文档.md` 完全一致；如需补齐课程早期里程碑版本，同步留档。
- 确认飞书课程交付目标目录，将《用户手册》与导出 PDF 上传归档（PRD v2.0 PDF 同步备份）。
- 完成实施、验证和证据留存后，运行 `openspec-archive-change` 归档 `finalize-prd-and-user-manual` 并同步 `release-product-documentation` 主规格，再创建对应 GitHub PR。
- 归档本变更后，启动后续顺序变更 `deliver-final-defense-presentation`（12 分钟终期答辩 PPT 与架构图优先引用／兜底可替换槽位）。
