# 总体架构图 v2.0（黑白 UML 组件图 · 清晰版）证据

日期：2026-12-24　基线：`main @ fd816f20`　性质：产品设计文档 §4.1.1 总体架构图（黑白 UML 风格，按可读性反馈重排的清晰版）

## 1. 交付物

| 文件 | 规格 | 说明 |
| --- | --- | --- |
| `docs/架构/JIT总体架构图-v2.0.png` | **4320×3330** RGB PNG，1,064,516 字节 | 高清位图，可直接插入 PPT/答辩材料/飞书 |
| `docs/架构/JIT总体架构图-v2.0.svg` | 1440×1110 逻辑画布，48,376 字节，纯矢量 | 可无限放大与二次编辑；字体 Microsoft YaHei / Consolas |
| `docs/产品设计文档.md` §4.1.1 | 内嵌 PNG 相对路径 + 图注 + SVG 链接 | 替代旧 Mermaid 流程图、旧彩色信息图与旧版密集 UML 图 |
| `docs/产品设计文档-v2.0.pdf` | 35 页，3,556,161 字节，含 1 页 A4 横向专页放置架构图 | 其余 34 页纵向；PDF 内嵌 9 个图像对象（1 架构图 + 8 ER 图） |
| 飞书《产品设计文档 V2.0（2026-12-24 定稿）》 | §4.1.1 已嵌入新版黑白 UML 清晰版（展示宽 1080），删除旧图；PDF 已覆盖为新版本 | 旧版设计文档未修改 |

![JIT 缺陷预测系统总体架构图 v2.0（黑白 UML 组件图 · 清晰版）](../架构/JIT总体架构图-v2.0.png)

## 2. 清晰版改了什么（针对“很不清晰”的反馈）

- 逻辑画布由 1920×1450 缩为 **1440×1110**，字号相对放大：服务卡标题 15.2px、职责正文 12.0px、Note 正文 11.5px、外部系统条目 10.8px（旧版分别为 14/10.4/11/10 且信息更密）。
- 每张服务卡由“表名 + 3 条要点”精简为 **2 行职责说明**；worker 卡由 2–3 条长句精简为 2–3 行短句；数据卡只保留核心数字与 7 域摘要；外部系统各 3 条要点；Note 保留 4 组短约束。详细字段、线程参数与迁移清单仍在设计文档 §4.1.2、§5.1、§5.3。
- 渲染倍率由 2× 提高到 **3×**：1440×1110 → **4320×3330** PNG；在 1189px 宽的预览中正文约 10px、标题约 12.5px，可直接阅读；4K/全屏查看更清晰。
- 仍为纯黑白 UML 组件图：白底、黑线、灰色辅助文字；无彩色、无阴影、无圆角卡片。

## 3. UML 记法与内容（全部来自当前代码/迁移/文档）

| UML 元素 | 图中内容 | 依据 |
| --- | --- | --- |
| Actor（参与者） | 普通用户 / 管理员、审查员 / 开发者、运维 / 维护者；实线关联到对应接入组件 | 产品角色与入口：Web SPA、VS Code 扩展、CLI |
| Package（包） | `«layer»` 接入层、接口与访问层、领域服务层、后台任务与调度、数据与模型资产层；`«external»` 外部系统 | 分层架构与代码模块边界 |
| Component（组件） | 3 个接入组件、3 个接口层组件、8 个领域服务组件、6 个后台 worker/调度组件 | `frontend/`、`vscode-extension/`、`api/app.py`、`services/`、`ml/` |
| Database / Artifact store / Library | `«database»` SQLite 目录库；`«artifact store»` 受控产物根；`«library»` CodeBERT 本地权重 | `storage/migrations/001–057`、`run_location`/产物根、`ml/semantic.py` |
| External system | `«external system»` GitHub、DeepSeek API | `pr_updates.py`、`check_publication.py`、`deepseek_secrets.py`、`ai_review.py` |
| Note（约束注释） | `«note»` 部署与运行约束：单进程回环、进程内线程、lifespan 恢复、SQLite 备份、认证、当前 LAN/TLS 边界、首次运行 | `api/app.py`、`auth/`、`storage/catalog_storage.py`、`docs/当前产品.md` |
| Dependency（依赖） | 虚线开箭头：`«HTTP /api · Cookie»`、`«local service / API»`、`«use» 路由 → 领域服务`、`«async task» 入队 / «state» 回写`、`«state / evidence» 落库 · 产物受控发布`、`«read / write»` 同步读写、外部系统调用；灰色虚线为 CLI/运维直连 | 调用链、后台线程、数据访问与外部集成 |
| 关键数字 | 57 版迁移 / 68 表 / 618 列 / 7 域（6·10·18·10·12·6·6）/ 199 REST 操作 / 174 路径 / 371 schema / 199×6=1,194 机器案例 / 9 表格方法（5 经典 + 4 深度）/ 6 组 worker 与调度 / PR 5min 轮询、600s 租约、每轮≤20 PR、排队 2、退避 60/300/900s / AI executor 2 线程、60·120s 超时 / CodeBERT 768 维 | 一次性 `CatalogStorage.initialize()`、`docs/api/openapi.yaml`、`ml/algorithms.py`、`pr_updates.py`、`ai_review.py`、`ml/semantic.py` |

图示未包含 PostgreSQL、消息队列、Redis、Kubernetes、公网入口等未实现组件；未把“四客户端 LAN 压测”“真实 DeepSeek 调用”“真实 GitHub Check 演练”画成已完成能力（Note 中明确注明仅回环与未实现项）。

## 4. 质量与验收

- 风格：纯黑白（白底、黑线、灰色辅助文字）；UML 组件图记法：参与者火柴人、包标签页、组件图标与 `«component»` 构造型、数据库/产物/库构造型、外部系统、折角 Note、虚线开箭头依赖、实线关联、底部图例。
- 高清：SVG 1440×1110 逻辑画布经 Chrome headless 以 3× 渲染为 **4320×3330** PNG；文字为矢量转位图，4K 打开清晰；SVG 可任意放大。
- 可读性：生成 1189×917 预览（与反馈截图同宽）核对正文/标题可读；4K 原图及局部裁切（顶部参与者/接入层、服务层、worker+数据层、右侧外部系统/部署 Note）核对无截断、无重叠。
- 文档检查：`python backend/scripts/check_docs_links.py` exit=0（图片相对链接有效）；`python backend/scripts/check_openapi_paths.py` exit=0（199/199 未变）。
- PDF 核对：35 页，3,556,161 字节，9 个图像对象；架构图所在页 MediaBox `841.92×594.96`（A4 横向），其余 `594.96×841.92`。
- 旧图处置：仓库侧设计文档 §4.1.1 已用清晰版替换旧密集 UML 图；飞书侧删除旧图并嵌入清晰版，附录 E 保留 8 张 ER 附图。

## 5. 复现与更新提示

- 生成器在本次会话暂存目录（`.dsh-tmp/feishu/arch/gen_arch_uml_clear.py`），依赖 Pillow 读取 Microsoft YaHei/Consolas 字宽与 `docs/架构/JIT总体架构图-v2.0.svg` 输出；PNG 由本地 Chrome `--headless=new --window-size=4320,3330 --screenshot` 对 SVG 生成；PDF 由 `render_design.py` + Chrome headless 打印生成。
- 后续如迁移版本、线程名、外部集成或 OpenAPI 数量变化：修改 SVG/生成器 → 重新导出 4320×3330 PNG → 同步更新设计文档 §4.1.1、PDF、飞书文档与附件；不要在旧图上局部涂改。
