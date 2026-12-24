# final-defense-presentation Specification

## Purpose

确保 12 分钟终期答辩汇报（`docs/汇报/终期答辩汇报.pptx`，14 页 16:9，10 分钟展示 + 2 分钟问答）严格覆盖课程规定内容、以严肃黑白 UML 组件架构图呈现当前 `main` 系统架构、以真实流程文件与证据剖析典型 OpenSpec 功能变更并如实汇总四类测试量化结论与外部待补边界，同时满足视觉脱敏与零死链校验要求。

## Requirements

### Requirement: FDP-01 12 分钟终期答辩结构与时间分配

`docs/汇报/终期答辩汇报.pptx` 及配套 `docs/汇报/终期答辩汇报-大纲.md` SHALL 按 14 页 10 分钟展示 + 2 分钟问答编排，聚焦课程要求内容（不含独立竞品对比页）：
1. 用户问题、目标用户与产品价值；
2. 关键架构与技术决策；
3. 完整核心用户场景演示（对齐 `docs/演示脚本.md` 主线并涵盖 4 项课程附加功能）；
4. 1 个典型 OpenSpec 功能变更从 `proposal → specs → design → tasks → 实现 → 测试 → 归档` 的流程文件剖析与证据闭环；
5. 四类测试工作概述、量化结论与关键缺陷修复；
6. 项目总结（关键数据、已知局限、亮点操作、经验教训）。

每页幻灯片 MUST 附带演讲者备注与时间预算，且全部展示页预算合计 MUST 为 10 分钟（600 秒）并预留 2 分钟问答。

#### Scenario: 逐项核验结构与时间预算

- **WHEN** 评阅人按顺序审阅 `docs/汇报/终期答辩汇报.pptx` 与 `docs/汇报/终期答辩汇报-大纲.md`
- **THEN** 全部 14 页标题清晰、无竞品分析专页，展示页累计时长精确为 600 秒并单列 2 分钟问答安排
- **AND** 每页均包含对应演讲者备注（口播要点与边界提醒）

#### Scenario: 保留历史中期汇报不被覆盖

- **WHEN** 更新终期答辩 PPT 与大纲
- **THEN** 既有的 `docs/汇报/项目进展汇报-2026-10-30.pptx` 与 `docs/汇报/项目进展汇报-大纲.md` 保持原样
- **AND** 终期材料使用独立文件名 `docs/汇报/终期答辩汇报.pptx` 与 `docs/汇报/终期答辩汇报-大纲.md`

### Requirement: FDP-02 关键架构与技术决策（黑白 UML 组件图）

终期答辩 PPT 架构页 SHALL 嵌入与 `docs/产品设计文档.md §4.1.1` 对齐的黑白 UML 组件图 `docs/架构/JIT总体架构图-v2.0.png`（4320×3330），准确呈现 `main @ fd816f20` 的五层解耦（接入层、接口与访问层、领域服务层、后台任务与调度、数据与模型资产层）、外部系统（GitHub / DeepSeek API）及仅回环部署约束，并阐述四项关键技术取舍。本变更 MUST NOT 改写 `docs/产品设计文档.md`。

#### Scenario: 架构页使用正式黑白 UML 组件图

- **WHEN** 打开 PPT P3 架构页
- **THEN** 页面嵌入 `docs/架构/JIT总体架构图-v2.0.png` 黑白 UML 组件图，字迹清晰无截断或重叠
- **AND** 图中明确区分仅回环、无外部消息队列、私有仓库暂未开放等能力边界

#### Scenario: 保持产品设计文档不被改写

- **WHEN** 更新终期答辩 PPT 与配套文档
- **THEN** `docs/产品设计文档.md` 保持未被本变更修改

### Requirement: FDP-03 核心场景演示与 OpenSpec 典型流程文件剖析

核心场景演示页 SHALL 对齐 `docs/演示脚本.md` 主线（采集与 SZZ → 质量评价与清洗 → 训练与两类评估 → 预测与多方法解释 → 风险趋势 → PR 审查三档行级高亮／规则／模板／DeepSeek AI 建议 → VS Code 扩展与 CI），附带脱敏真实截图与断网离线备用提示。代表性 OpenSpec 变更页 SHALL 选用已归档功能变更 `2026-12-12-add-model-probability-calibration`，逐份剖析 `.openspec.yaml`、`proposal.md`、`specs/`（1 新建 + 5 修改共 6 份 Delta Spec）、`design.md`（D1–D8 决策）、`tasks.md`（6 组 30 项全 `[x]`）、实现与隔离验证证据（`docs/evidence/add-model-probability-calibration/` 模型卡截图、冻结测试集 1,358 条对照、后端 87 passed / 集成 12/12 / 前端 793 passed、父模型与历史分数 SHA-256 逐字节不变校验）以及归档同步主规格的全链路。

#### Scenario: 核心演示对齐脚本与离线备用

- **WHEN** 核对演示章节幻灯片与 `docs/演示脚本.md`
- **THEN** 演示主线步骤、公开示例数据口径与真实脱敏界面截图一致，并标明断网时的离线截图／备用路线
- **AND** 显式声明“模型分数默认未校准、行级排序不是缺陷概率、AI 建议标注未验证且不自动改代码”

#### Scenario: OpenSpec 典型流程文件与证据一致

- **WHEN** 对照 `openspec/changes/archive/2026-12-12-add-model-probability-calibration/` 与 `docs/evidence/add-model-probability-calibration/README.md`
- **THEN** PPT 中呈现的 6 份增量规格名、决策编号、30 项任务、模型卡截图、Brier／Log loss／ECE／Popt／AP 数值及 SHA-256 一致性校验均与原证据逐项一致
- **AND** 如实保留 AP 下降（0.5997→0.5866）与测试集不参与选型等边界说明

### Requirement: FDP-04 四类测试量化结论、关键缺陷修复与诚实边界

PPT 测试与性能章节 SHALL 如实汇总四类测试（单元 48 函数 / 196 条 / 行覆盖提升；集成 199×6 = 1,194 机器通过与 54 项待签署；系统功能 45/45 + 补充 13/13、NFR-01 八模型 P95 降至 104–423 ms 与吞吐比 0.505→1.792、三页移动 LCP 降 48%–71%、负载与压力指标、安全报告待补；验收 21/24、核心 17/17、复算差 0 与文档人工签署待补），并展示关键缺陷修复（`PERF-DEF-01/02`、`D-005`、`D-006`、`D-007`）。MUST NOT 编造未完成测试或外部扫描的通过结论。

#### Scenario: 量化数据均可追溯到仓库报告

- **WHEN** 评阅人查验 PPT 测试与性能页中的每一组数字
- **THEN** 每项用例数、覆盖率、延迟与通过率均在大纲的数据出处对账表中对应明确的仓库相对文件路径
- **AND** 关键缺陷修复准确对应真实编号、根因与防复发回归验证

#### Scenario: 诚实标注待补外部事项与已知局限

- **WHEN** 展示安全测试、验收签署与已知局限
- **THEN** 明确标示 SonarQube／ZAP 真实扫描报告、真实 LAN 四客户端加载、A11-6 真实用户走查、54 项集成人工复核及《系统测试总结》／《验收报告》人工签署仍待补齐
- **AND** 不将空脚手架、历史绑定报告或 AI 自动执行表述为最终人工签审完成

### Requirement: FDP-05 视觉规范、脱敏与可编辑 PPTX 交付

`docs/汇报/终期答辩汇报.pptx` SHALL 为标准 16:9（13.333 × 7.5 英寸）原生可编辑 PowerPoint 文件，沿用白底、`#0E1524` 正文、`#277452` 深绿强调、`#B54708`／`#B42318` 风险色、微软雅黑与一页一重点规范（架构图采用黑白 UML 组件图）。文件 MUST 内嵌高分辨率图表与已脱敏真实截图，不得包含密钥、真实账号凭据、私有仓库或本机绝对路径，且所有元素 MUST 位于画布边界内、无非预期文字截断或元素重叠。

#### Scenario: 可编辑性与几何边界通过校验

- **WHEN** 对 `docs/汇报/终期答辩汇报.pptx` 执行自动化结构与几何边界检查
- **THEN** 文件可正常解析，页面比例为 16:9、共 14 页、全部文本框／图片／形状坐标均在画布安全边界内
- **AND** 不存在零字节／损坏图片、空白页或遗漏演讲者备注的页面

#### Scenario: 脱敏与隐私核验

- **WHEN** 扫描 PPTX 全文（正文与演讲者备注）及所引截图来源
- **THEN** 不出现本机绝对路径、API 密钥、密码或私有仓库名称
- **AND** 所有界面截图均取自隔离演示环境脱敏素材

### Requirement: FDP-06 链接校验与交付证据留存

`docs/汇报/终期答辩汇报-大纲.md` 与更新后的 `docs/README.md` MUST 通过 `backend/scripts/check_docs_links.py` 的 0 死链检查；`docs/evidence/deliver-final-defense-presentation/` SHALL 留存 PPTX 几何与内容结构核验结果、定量图表与流程解剖图、关键页视觉抽检截图以及数据出处对账表，且证据文件不包含本机绝对路径、密钥或私有数据。

#### Scenario: 文档链接零死链通过

- **WHEN** 在仓库根目录运行 `backend/.venv/Scripts/python.exe backend/scripts/check_docs_links.py`
- **THEN** 退出码为 0，所有受检文档相对链接均可解析

#### Scenario: 证据完整性可供复核

- **WHEN** 查验 `docs/evidence/deliver-final-defense-presentation/`
- **THEN** 目录包含 `README.md` 核验摘要、PPTX 自动校验 JSON 以及关键图表与页面抽检截图
- **AND** 所有证据路径相对化且与最终生成的 14 页 `docs/汇报/终期答辩汇报.pptx` 一致
