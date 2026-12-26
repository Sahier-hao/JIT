## Context

`main` 已合入 PR #171（`fd816f20`），包含定稿的 `docs/产品需求文档.md`（v2.0 终稿）、`docs/用户手册.md` 与配套 PDF，且 `openspec list` 为空（65 项主规格）。仓库中已具备 `docs/演示脚本.md`、`docs/evidence/demo-walkthrough/screenshots/offline/`、`unit_test/`、`integration_test/`、`system_test/`、`acceptance_test/` 以及已归档的完整性能优化变更 `2026-12-09-fix-nfr01-single-prediction-latency/`。但 `docs/架构/` 仍仅含 `入口与端点分层清单.md`（无外部新版架构图），本机未安装 Microsoft PowerPoint、WPS 或 LibreOffice，但具备 Python（含 `Pillow`、`matplotlib`）、Node.js、Chrome 与 Playwright。动机与范围见 [proposal.md](proposal.md)，验收行为见 [specs/final-defense-presentation/spec.md](specs/final-defense-presentation/spec.md)。

## Goals / Non-Goals

**Goals:**

- 按 10 分钟展示 + 2 分钟问答（15 页 16:9）产出原生可编辑 `docs/汇报/终期答辩汇报.pptx` 及配套 `docs/汇报/终期答辩汇报-大纲.md`。
- 以仓库权威事实绘制可替换现状兜底架构图 `docs/架构/系统总体架构图-现状兜底.png`，预留独立图片槽位便于后续无缝替换。
- 基于仓库真实证据绘制定量图表，诚实展示四类测试量化结果、关键缺陷修复与外部待补边界。
- 在无 Office/LibreOffice 环境下通过程序化 PPTX 几何校验 + 高分辨率图表／同源 16:9 预览截图完成双轨验收。

**Non-Goals:**

- 不改写 `docs/产品设计文档.md`，也不覆盖历史中期汇报 `docs/汇报/项目进展汇报-2026-10-30.pptx`。
- 不修改前后端业务代码、数据库迁移、模型产物、OpenAPI 契约或既有测试报告结论。
- 不代写或伪造尚未完成的安全扫描报告（SonarQube／ZAP）、真实用户走查或人工签署结论。
- 不在 `backend/.venv` 或 `frontend/node_modules` 中永久新增演示文档依赖。

## Decisions

### 1. 15 页叙事结构与 10+2 分钟节奏分配

| 页码 | 主题 | 对应必讲项 | 预算 | 核心视觉 |
| --- | --- | --- | ---: | --- |
| P1 | 封面 | — | 15s | 标题、副标题、课程与基线 `main` @ `fd816f20` |
| P2 | 用户痛点、目标用户与产品价值 | ① | 45s | 三类核心角色与审查优先主线图解 |
| P3 | 竞品与替代方案定位对比 | ① | 45s | SonarQube／CodeQL／CodeRabbit／人工／本项目五列对比表 |
| P4 | 系统总体架构（可替换槽位） | ② | 50s | 嵌入 `docs/架构/系统总体架构图-现状兜底.png` |
| P5 | 关键技术决策与工程边界 | ② | 40s | 四项核心取舍卡片（双工作区隔离、固定模型身份、SQLite 迁移备份、离线可核验） |
| P6 | 核心场景演示（一）：数据、SZZ 与质量清洗 | ③ | 50s | `03b-dataset-szz.png`、`03c-dataset-quality.png` + 口播引导 |
| P7 | 核心场景演示（二）：训练、评估、校准与预测 | ③ | 55s | `04-training-experiment.png`、`06-model-calibration.png`、`08b-prediction-explanation.png` |
| P8 | 核心场景演示（三）：PR 行级高亮、建议与 IDE | ③ | 55s | `13-pr-core-lines.png`、`14b-pr-cli-rule-detail.png`、`15-pr-cli-ai.png`、`17-ide-plugin.png` |
| P9 | OpenSpec 全链路（一）：问题暴露与规格设计 | ④ | 45s | `2026-12-09-fix-nfr01-single-prediction-latency` 七阶段流程图 |
| P10 | OpenSpec 全链路（二）：实现、量化复测与归档 | ④ | 45s | `nfr01` 修复前后 P95 与并发吞吐对比图 + 同步 `prediction-performance` |
| P11 | 四类测试工作概述与覆盖率 | ⑤ | 35s | 单元／集成／系统／验收四维总览矩阵（诚实标注人工签署状态） |
| P12 | 性能与前端优化量化结论 | ⑤ | 40s | v2 八模型 P95 降幅图 + 三页移动 LCP 复测图（降 48%–71%） |
| P13 | 关键缺陷修复与诚实测试边界 | ⑤ | 40s | `PERF-DEF-01/02`、`D-005`/`D-006`/`D-007` 闭环表 + 安全／LAN／A11-6 待补边界 |
| P14 | 项目总结：关键数据与开发亮点 | ⑥ | 35s | 关键资产计数卡片（65 主规格、186 归档、199 OpenAPI、16 文档、4 附加功能） |
| P15 | 已知局限、经验教训与问答 | ⑥ | 25s | 局限与改进方向 + 「谢谢 · 欢迎提问（2 分钟问答）」 |

合计展示 **600 秒（10 分钟）**，预留 **2 分钟问答**。

### 2. 架构图兜底与可替换槽位设计

- 使用高分辨率（2× 像素比例，16:9 适配）HTML/SVG + 无头 Chrome（或 `matplotlib`）绘制 `docs/架构/系统总体架构图-现状兜底.png`，准确表达：接入与表示层（Web 双工作区／`#/docs`／VS Code 扩展）→ API 与应用服务层（FastAPI、鉴权、199 操作）→ 核心引擎层（采集与 `szz-full-v1`／缺陷类型、质量评价与清洗、经典／深度／语义模型训练校准、五方法 XAI、规则／模板／DeepSeek AI 建议）→ 持久与产物层（SQLite 第 57 版、模型包与清单哈希、Git 仓库缓存）→ 工程化层（GitHub Actions 只读回归、neutral Check）。
- 在 PPTX 构建脚本中将其作为独立图片对象引用并保持纵横比；后续若队友交付新版架构图，只需替换目标图片并重跑脚本。
- **取舍**：避免无图空槽或越界重写 `docs/产品设计文档.md`；明确标注文件名为「现状兜底」以保持团队分工透明。

### 3. 代表性 OpenSpec 变更选型

- 选用 `2026-12-09-fix-nfr01-single-prediction-latency`：它同时具备“测试发现真实缺陷 → 提案与新能力规格 → 架构设计（索引 + 缓存 + 进程级线程限制）→ 16 项任务落地 → 前向迁移 50→51 → 量化复测（P95 降约 90%+，分数最大差 1.11e-16）→ 归档同步主规格”的最强答辩说服力。
- **备选方案**：`2026-12-12-add-model-probability-calibration`（全栈功能类变更），但在 90 秒窗口内性能缺陷修复的前后量化对比最直观，因此将概率校准放在 P7 核心演示中展示。

### 4. PPTX 生成与无 Office 环境双轨验证

- 在会话临时目录（不写入仓库、不污染 `backend/.venv`）通过 `python -m pip install --target <scratch>/pylib python-pptx` 或隔离 venv 运行构建脚本，生成原生可编辑 `docs/汇报/终期答辩汇报.pptx`。
- 使用 `matplotlib`（中文微软雅黑字体）或无头 Chrome 渲染 SVG/HTML 图表生成高分辨率 PNG（至少 200 DPI），避免矢量图在跨平台 PowerPoint 中的字体回退漂移。
- **双轨验证**（应对本机无 PowerPoint/LibreOffice 限制）：
  1. **PPTX 程序化审计**：用 `python-pptx` 重新读取生成的 `.pptx`，校验画布 16:9、总页数 15、每页形状与文本框坐标不越出画布边界、图片均存在且非空、无本机绝对路径与密钥、每页演讲者备注非空，输出校验 JSON。
  2. **视觉抽检**：用无头 Chrome + Playwright 截取现状架构图、定量图表以及同源布局的关键幻灯片 16:9 预览图（写入 `docs/evidence/deliver-final-defense-presentation/`），逐张人工核验可读性与排版。

## Risks / Trade-offs

- **本机无法用 Office/LibreOffice 原生渲染 PPTX 转图** → 采用程序化 PPTX 边界校验 + 同源 16:9 HTML 关键页预览图双轨校验，并在 `Workflow follow-up` 中提醒在演示机 PowerPoint/WPS 上做一次实机试放与微调。
- **跨平台中文字体替换导致换行变化** → 统一使用 Windows 标准“微软雅黑”，在文本框内预留约 10%–15% 行高与宽度安全余量，避免贴边排版。
- **外部测试定稿或新版架构图后续更新** → 数据出处表与架构图槽位完全解耦，更新图片或重跑数据表后一键重生成 PPTX。
- **PPTX 内嵌多张高清截图导致体积偏大** → 对插入 PPT 的演示截图做等比例适度压缩（保留清晰度），控制最终 `.pptx` 体积便于飞书上传与演示流畅播放。
