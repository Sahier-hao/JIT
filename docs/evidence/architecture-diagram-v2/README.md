# 总体架构图 v2.0（黑白 UML 组件图 · 高清）证据

日期：2026-12-24　基线：`main @ fd816f20`　性质：产品设计文档 §4.1.1 总体架构图（按用户要求改为**黑白 UML 风格**）

## 1. 交付物

| 文件 | 规格 | 说明 |
| --- | --- | --- |
| `docs/架构/JIT总体架构图-v2.0.png` | **3840×2900** RGB PNG，721,384 字节 | 高清位图，可直接插入 PPT/答辩材料/飞书 |
| `docs/架构/JIT总体架构图-v2.0.svg` | 1920×1450 逻辑画布，61,271 字节，纯矢量 | 可无限放大与二次编辑；字体 Microsoft YaHei / Consolas |
| `docs/产品设计文档.md` §4.1.1 | 内嵌 PNG 相对路径 + 图注 + SVG 链接 | 替代原先的彩色信息图版与更早的简化 Mermaid 流程图 |
| `docs/产品设计文档-v2.0.pdf` | 35 页，3,341,408 字节，含 1 页 A4 横向专页放置架构图 | 其余 34 页纵向；PDF 内嵌 9 个图像对象（1 架构图 + 8 ER 图） |
| 飞书《产品设计文档 V2.0（2026-12-24 定稿）》 | §4.1.1 已嵌入新版黑白 UML 架构图（展示宽 1080），删除旧彩色图；PDF 已覆盖为新版本 | 旧版设计文档未修改 |

![JIT 缺陷预测系统总体架构图 v2.0（黑白 UML 组件图）](../架构/JIT总体架构图-v2.0.png)

## 2. UML 记法与内容（全部来自当前代码/迁移/文档）

| UML 元素 | 图中内容 | 依据 |
| --- | --- | --- |
| Actor（参与者） | 普通用户 / 管理员、审查员 / 开发者、运维 / 维护者；实线关联到对应接入组件 | 产品角色与入口：Web SPA、VS Code 扩展、CLI |
| Package（包） | `«layer»` 接入层、接口与访问层、领域服务层、后台任务与调度、数据与模型资产层；`«external»` 外部系统 | 分层架构与代码模块边界 |
| Component（组件） | 3 个接入组件、3 个接口层组件、8 个领域服务组件、6 个后台 worker/调度组件 | `frontend/`、`vscode-extension/`、`api/app.py`、`services/`、`ml/` |
| Database / Artifact store / Library | `«database»` SQLite 目录库；`«artifact store»` 受控产物根；`«library»` CodeBERT 本地权重 | `storage/migrations/001–057`、`run_location`/产物根、`ml/semantic.py` |
| External system | `«external system»` GitHub、DeepSeek API | `pr_updates.py`、`check_publication.py`、`deepseek_secrets.py`、`ai_review.py` |
| Note（约束注释） | `«note»` 部署与运行约束：单进程回环、进程内线程、lifespan 恢复、SQLite 备份、认证、当前 LAN/TLS 边界、首次运行 | `api/app.py`、`auth/`、`storage/catalog_storage.py`、`docs/当前产品.md` |
| Dependency（依赖） | 虚线开箭头：`«HTTP /api · Cookie 会话»`、`«local service / API»`、`«use» 路由 → 领域服务`、`«async task» 入队 / «state» 回写`、`«state / evidence» 落库 · 产物受控发布`、`«read / write» 同步读写`、`«HTTPS»` 外部调用；灰色虚线为 CLI/运维直连 | 调用链、后台线程、数据访问与外部集成 |
| 关键数字 | 57 版迁移 / 68 表 / 618 列 / 7 域（6·10·18·10·12·6·6）/ 199 REST 操作 / 174 路径 / 371 schema / 199×6=1,194 机器案例 / 9 表格方法（5 经典 + 4 深度）/ 6 组 worker 与调度 / PR 5min 轮询、600s 租约、每项目每轮≤20 PR、全局排队 2、退避 60/300/900s / AI executor 2 线程、60·120s 超时 / CodeBERT 768 维 | 一次性 `CatalogStorage.initialize()`、`docs/api/openapi.yaml`、`ml/algorithms.py`、`pr_updates.py`、`ai_review.py`、`ml/semantic.py` |

图示未包含 PostgreSQL、消息队列、Redis、Kubernetes、公网入口等未实现组件；未把“四客户端 LAN 压测”“真实 DeepSeek 调用”“真实 GitHub Check 演练”画成已完成能力（Note 中明确注明仅回环与未实现项）。

## 3. 质量与验收

- 风格：纯黑白（白底、黑线、灰色辅助文字；无彩色填充/阴影/圆角卡片）；UML 组件图记法：参与者火柴人、包标签页、组件图标与 `«component»` 构造型、数据库/产物/库构造型、外部系统、折角 Note、虚线开箭头依赖、实线关联、底部图例。
- 高清：SVG 1920×1450 逻辑画布经 Chrome headless 以 2× 渲染为 **3840×2900** PNG；文字为矢量转位图，4K 打开清晰；SVG 可任意放大。
- 完整性：主列 5 层 + 8 服务模块 + 6 worker/调度卡 + 3 数据资产卡 + 右侧外部系统与部署 Note + 3 个参与者 + 4 类连线图例。
- 文档检查：`python backend/scripts/check_docs_links.py` exit=0（图片相对链接有效）；`python backend/scripts/check_openapi_paths.py` exit=0（199/199 未变）。
- 截图目检：4K 原图及局部裁切（顶部参与者/接入层、服务层、worker+数据层、右侧外部系统/部署 Note）核对无截断、无重叠；PDF 关键页（架构图横向页）MediaBox `841.92×594.96`，其余 `594.96×841.92`。
- 旧图处置：仓库侧设计文档 §4.1.1 已用黑白 UML 图替换彩色信息图；飞书侧删除旧彩色图并嵌入新版黑白 UML 图，附录 E 保留 8 张 ER 附图。

## 4. 复现与更新提示

- 生成器在本次会话暂存目录（`.dsh-tmp/feishu/arch/gen_arch_uml.py`），依赖 Pillow 读取 Microsoft YaHei/Consolas 字宽与 `docs/架构/JIT总体架构图-v2.0.svg` 输出；PNG 由本地 Chrome `--headless=new --window-size=3840,2900 --screenshot` 对 SVG 生成；PDF 由 `render_design.py` + Chrome headless 打印生成。
- 后续如迁移版本、线程名、外部集成或 OpenAPI 数量变化：修改 SVG/生成器 → 重新导出 3840×2900 PNG → 同步更新设计文档 §4.1.1、PDF、飞书文档与附件；不要在旧图上局部涂改。
