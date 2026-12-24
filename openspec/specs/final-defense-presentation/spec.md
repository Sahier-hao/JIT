# final-defense-presentation Specification

## Purpose

确保 12 分钟终期答辩汇报（`docs/汇报/终期答辩汇报.pptx`，10 分钟展示 + 2 分钟问答）严格覆盖课程规定的 6 项必讲内容、以可替换槽位呈现与当前 `main` 一致的系统架构、以真实证据展示代表性 OpenSpec 变更全链路与四类测试量化结论并诚实标注外部待补边界，同时满足 16:9 视觉脱敏与零死链校验要求。

## Requirements

### Requirement: FDP-01 12 分钟终期答辩六项必讲结构与时间分配

`docs/汇报/终期答辩汇报.pptx` 及配套 `docs/汇报/终期答辩汇报-大纲.md` SHALL 按 10 分钟展示 + 2 分钟问答编排，严格覆盖课程规定的 6 项必讲内容：
1. 用户问题、目标用户与产品价值（含与 SonarQube、CodeQL、CodeRabbit 及人工经验排序的竞品定位对比）；
2. 关键架构与技术决策；
3. 完整核心用户场景演示（对齐 `docs/演示脚本.md` 主线并涵盖 4 项课程附加功能）；
4. 1 个代表性 OpenSpec 变更从 `proposal → specs → design → tasks → 实现 → 测试 → 归档` 的完整链路；
5. 四类测试工作概述、量化结论与关键缺陷修复；
6. 项目总结（关键数据、已知局限、亮点操作、经验教训）。

每页幻灯片 MUST 附带演讲者备注与时间预算，且全部展示页预算合计 MUST 为 10 分钟（600 秒）并预留 2 分钟问答。

#### Scenario: 逐项核验六项必讲与时间预算

- **WHEN** 评阅人按顺序审阅 `docs/汇报/终期答辩汇报.pptx` 与 `docs/汇报/终期答辩汇报-大纲.md`
- **THEN** 6 项必讲内容均有独立且标题清晰的对应页面，展示页累计时长控制在 10 分钟并单列 2 分钟问答安排
- **AND** 每页均包含对应演讲者备注（口播要点与边界提醒），不遗漏课程要求条目

#### Scenario: 保留历史中期汇报不被覆盖

- **WHEN** 新增终期答辩 PPT 与大纲
- **THEN** 既有的 `docs/汇报/项目进展汇报-2026-10-30.pptx` 与 `docs/汇报/项目进展汇报-大纲.md` 保持原样
- **AND** 终期材料使用独立文件名 `docs/汇报/终期答辩汇报.pptx` 与 `docs/汇报/终期答辩汇报-大纲.md`

### Requirement: FDP-02 关键架构与技术决策（可替换架构图槽位）

终期答辩 PPT 第 2 项必讲内容 SHALL 准确呈现最终 `main` 基线的系统架构（公开首页与 16 篇文档中心、双工作区 Web、FastAPI 服务层、SQLite 第 57 版迁移与产物存储、SZZ／Kamei14／多模型／CodeBERT 语义融合／XAI 引擎、VS Code 审查工作台、GitHub Actions 持续回归）以及关键技术取舍。若 `docs/架构/` 尚未合入外部定稿新版架构图，PPT MUST 基于仓库权威事实绘制现状兜底图 `docs/架构/系统总体架构图-现状兜底.png` 并置入独立可替换图片槽位；后续提供新版架构图时 SHALL 支持原地替换重导出而不破坏页面布局。本变更 MUST NOT 改写 `docs/产品设计文档.md`。

#### Scenario: 缺少外部新版架构图时使用现状兜底图

- **WHEN** `docs/架构/` 仅含 `入口与端点分层清单.md` 而无外部定稿新版架构图
- **THEN** PPT 架构页嵌入基于 `docs/当前产品.md`、`docs/架构/入口与端点分层清单.md` 与 `docs/项目代码导读.md` 绘制的高分辨率 `docs/架构/系统总体架构图-现状兜底.png`
- **AND** 该图片作为独立图片对象位于固定槽位，文字清晰无重叠且准确区分未开放边界

#### Scenario: 外部架构图到位后可原地替换

- **WHEN** 后续向 `docs/架构/` 提供定稿新版架构图
- **THEN** 可通过替换同一槽位图片并重新执行构建脚本更新 PPT 架构页，其余页面布局与正文不受影响
- **AND** `docs/产品设计文档.md` 保持未被本变更修改

### Requirement: FDP-03 核心场景演示与 OpenSpec 代表性全链路

核心场景演示页 SHALL 对齐 `docs/演示脚本.md` 主线（采集与 SZZ → 质量评价与清洗 → 训练与两类评估 → 预测与多方法解释 → 风险趋势 → PR 审查三档行级高亮／规则／模板／DeepSeek AI 建议 → VS Code 扩展与 CI），附带脱敏真实截图与断网离线备用提示。代表性 OpenSpec 变更页 SHALL 选用已归档变更 `2026-12-09-fix-nfr01-single-prediction-latency`，完整呈现缺陷发现（`PERF-DEF-01/02`）→ `proposal` → `specs` → `design` → `tasks` → 数据库索引迁移与基线缓存实现 → 量化复测（v2 八模型 P95 从 4,651.95–5,625.23 ms 降至 103.57–422.88 ms、20/10 并发吞吐比从 0.505 升至 1.792、180 条回归最大误差 1.11e-16）→ 归档并同步 `prediction-performance` 主规格的全链路证据。

#### Scenario: 核心演示对齐脚本与离线备用

- **WHEN** 核对演示章节幻灯片与 `docs/演示脚本.md`
- **THEN** 演示主线步骤、公开示例数据口径与真实脱敏界面截图一致，并标明断网时的离线截图／备用路线
- **AND** 显式声明“模型分数默认未校准、行级排序不是缺陷概率、AI 建议标注未验证且不自动改代码”

#### Scenario: OpenSpec 全链路数值与归档证据一致

- **WHEN** 对照 `openspec/changes/archive/2026-12-09-fix-nfr01-single-prediction-latency/` 与 `docs/evidence/fix-nfr01-single-prediction-latency/README.md`
- **THEN** PPT 中呈现的缺陷编号、规格能力名 `prediction-performance`、迁移与缓存改动、修复前后 P95 与吞吐比及误差数字均与原证据逐项一致
- **AND** 链路涵盖提案、规格、设计、任务、实现、测试与归档七个阶段

### Requirement: FDP-04 四类测试量化结论、关键缺陷修复与诚实边界

PPT 测试与总结章节 SHALL 基于仓库权威报告如实汇总单元测试（`unit_test/README.md`：48 核心函数、196 条执行、后端行覆盖 53.89%→83.77%、前端 52.94%→98.04%、人工复核通过）、集成测试（`integration_test/README.md`：199 操作×6 场景 = 1,194 条机器通过，标明 54 项人工复核待签署）、系统测试（`system_test/functional/功能测试报告.md` 45/45、`system_test/functional_supplement/` 13/13、`system_test/performance/FINAL_REPORT.md` 负载／压力／NFR-01 与移动 LCP 降 48%–71%、`system_test/security/README.md` 安全扫描报告待补）和验收测试（`acceptance_test/requirements_traceability.md`：21/24、核心功能 17/17、指标复算差 0、文档与人工签署待补），并展示关键缺陷修复（`PERF-DEF-01/02`、`D-005`、`D-006`、`D-007`）。MUST NOT 编造未完成测试或外部扫描的通过结论。

#### Scenario: 量化数据均可追溯到仓库报告

- **WHEN** 评阅人查验 PPT 测试页中的每一组数字
- **THEN** 每项用例数、覆盖率、延迟与通过率均在大纲的数据出处对账表中对应明确的仓库相对文件路径
- **AND** 关键缺陷修复准确对应真实编号、根因与防复发回归验证

#### Scenario: 诚实标注待补外部事项与已知局限

- **WHEN** 展示安全测试、验收签署与已知局限
- **THEN** 明确标示 SonarQube／ZAP 真实扫描报告、真实 LAN 四客户端加载、A11-6 真实用户走查、54 项集成人工复核及《系统测试总结》／《验收报告》人工签署仍待补齐
- **AND** 不将空脚手架、历史绑定报告或 AI 自动执行表述为最终人工签审完成

### Requirement: FDP-05 视觉规范、脱敏与可编辑 PPTX 交付

`docs/汇报/终期答辩汇报.pptx` SHALL 为标准 16:9（13.333 × 7.5 英寸）原生可编辑 PowerPoint 文件，沿用 `docs/汇报/项目进展汇报-大纲.md` 的视觉规范（白底、`#0E1524` 正文、`#277452` 深绿强调、`#B54708`／`#B42318` 风险色、微软雅黑、一页一重点）。文件 MUST 内嵌高分辨率图表与已脱敏真实截图，不得包含密钥、真实账号凭据、私有仓库或本机绝对路径，且所有元素 MUST 位于画布边界内、无非预期文字截断或元素重叠。

#### Scenario: 可编辑性与几何边界通过校验

- **WHEN** 对 `docs/汇报/终期答辩汇报.pptx` 执行自动化结构与几何边界检查
- **THEN** 文件可正常解析，页面比例为 16:9、页数与大纲一致、所有文本框／图片／形状坐标均在画布安全边界内
- **AND** 不存在零字节／损坏图片、空白页或遗漏演讲者备注的页面

#### Scenario: 脱敏与隐私核验

- **WHEN** 扫描 PPTX 全文（正文与演讲者备注）及所引截图来源
- **THEN** 不出现本机绝对路径、API 密钥、密码或私有仓库名称
- **AND** 所有界面截图均取自隔离演示环境脱敏素材（如 `docs/evidence/demo-walkthrough/screenshots/offline/`）

### Requirement: FDP-06 链接校验与交付证据留存

`docs/汇报/终期答辩汇报-大纲.md` 与更新后的 `docs/README.md` MUST 通过 `backend/scripts/check_docs_links.py` 的 0 死链检查；`docs/evidence/deliver-final-defense-presentation/` SHALL 留存 PPTX 几何与内容结构核验结果、架构图与定量图表预览、关键页视觉抽检截图以及数据出处对账表，且证据文件不包含本机绝对路径、密钥或私有数据。

#### Scenario: 文档链接零死链通过

- **WHEN** 在仓库根目录运行 `backend/.venv/Scripts/python.exe backend/scripts/check_docs_links.py`
- **THEN** 退出码为 0，所有受检文档相对链接均可解析

#### Scenario: 证据完整性可供复核

- **WHEN** 查验 `docs/evidence/deliver-final-defense-presentation/`
- **THEN** 目录包含 `README.md` 核验摘要、PPTX 自动校验 JSON／文本输出以及关键图表与页面抽检截图
- **AND** 所有证据路径相对化且与最终生成的 `docs/汇报/终期答辩汇报.pptx` 一致
