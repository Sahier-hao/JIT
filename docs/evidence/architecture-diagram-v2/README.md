# 总体架构图 v2.0（高清）证据

日期：2026-12-24　基线：`main @ fd816f20`　性质：产品设计文档 §4.1.1 总体架构图重绘（专业版）

## 1. 交付物

| 文件 | 规格 | 说明 |
| --- | --- | --- |
| `docs/架构/JIT总体架构图-v2.0.png` | 3840×2660 RGB PNG，1,161,504 字节 | 高清位图，可直接插入 PPT/答辩材料/飞书 |
| `docs/架构/JIT总体架构图-v2.0.svg` | 1920×1330 逻辑画布，56,265 字节，纯矢量 | 可无限放大与二次编辑，字体 Microsoft YaHei / Segoe UI |
| `docs/产品设计文档.md` §4.1.1 | 内嵌 PNG 相对路径 + 图注 + SVG 链接 | 替代原先 13 节点简化 Mermaid 流程图 |
| `docs/产品设计文档-v2.0.pdf` | 35 页，3,660,696 字节，含 1 页 A4 横向专页放置架构图 | 其余 34 页纵向；PDF 内嵌 9 个图像对象（1 架构图 + 8 ER 图） |
| 飞书《产品设计文档 V2.0（2026-12-24 定稿）》 | §4.1.1 已嵌入 1080×748 展示图（原 3840×2660 上传），删除旧 Mermaid 代码块与旧低清附图；PDF 已覆盖为新版本 | 旧版设计文档未修改 |

![JIT 缺陷预测系统总体架构图 v2.0](../架构/JIT总体架构图-v2.0.png)

## 2. 图示内容与依据（全部来自当前代码/迁移/文档）

| 区域 | 图中内容 | 依据 |
| --- | --- | --- |
| 接入层 | Web SPA（React 19 + TypeScript + Vite，三套外壳）、VS Code 扩展 0.8.4、CLI/运维入口 | `frontend/package.json`、`vscode-extension/package.json`、`backend/jit_baseline/cli.py` |
| 接口与访问层 | FastAPI `127.0.0.1:8000`、199 REST 操作 / 174 路径 / OpenAPI 3.1 人工契约 / 371 组件 schema、用户与管理员双会话、契约门禁（199/199、1,194 机器案例、Windows CI） | `docs/api/openapi.yaml`、`docs/api/openapi.generated.yaml`、`api/app.py`、`auth/` |
| 领域服务层（8 模块） | 项目与分支分析、数据集/SZZ/质量、训练与多方法实验、模型目录与发布、预测/解释/校准、PR 审查与批量分析、规则/模板/AI 建议、账户权限与通知 | `jit_baseline/services/`、`ml/`、`api/app.py` 装配 |
| 后台任务与调度（进程内） | 同步 worker、训练 worker、数据构建/导入、`pr-schedule`（5min、600s 租约、每项目每轮≤20 PR、全局排队 2、退避 60/300/900s）、`repository-schedule`（仅提醒）、AI 审查 executor（ThreadPoolExecutor(2)、60/120s 超时） | `sync.py`、`training_tasks.py`、`dataset_builds.py`、`pr_updates.py`、`repository_updates.py`、`services/ai_review.py`、`api/app.py` |
| 数据与模型资产层 | SQLite `catalog.sqlite3`：57 版迁移、68 表、618 列、WAL/FK/busy_timeout=10s；7 域表数 6/10/18/10/12/6/6；受控产物根（manifest/模型包/数据旁车/PR 快照）；本地 CodeBERT 权重（`microsoft/codebert-base`、固定 revision、768 维、离线） | 一次性 `CatalogStorage.initialize()` 统计；`storage/migrations/001–057`；`ml/semantic.py` |
| 外部系统与边界 | GitHub 公开仓库/PR/App/Check（5min 轮询、neutral Check、`external_id` 幂等、克隆缓存 TTL 900s/LRU 4GiB）；DeepSeek API（用户自带密钥、Fernet 密文+末 4 位、仅公开片段、60/120s 超时、单用户单在途）；部署边界（单机单进程回环、进程内线程无外部队列、lifespan 恢复、SQLite Backup、当前未实现 LAN/TLS） | `pr_updates.py`、`check_publication.py`、`deepseek_secrets.py`、`ai_review.py`、`openapi` 与 `docs/当前产品.md` |

图示未包含：PostgreSQL/消息队列/Redis/Kubernetes/公网入口等未实现组件；未把“四客户端 LAN 压测”“真实 DeepSeek 调用”“真实 GitHub Check 演练”画成已完成能力（部署边界中明确注明仅回环与未实现项）。

## 3. 质量与验收

- 视觉：五层色带 + 右侧外部/部署卡片、统一圆角/阴影/图标体系、图例与来源脚注；中文 Microsoft YaHei、代码标识 Consolas；无文字溢出（服务模块等宽表名字段逐项按 Consolas 字宽适配）。
- 高清：SVG 1024 级逻辑画布经 Chrome headless 以 2× 渲染为 3840×2660 PNG；文字为矢量转位图，4K 打开清晰；SVG 可任意放大。
- 完整性：主列 5 层 + 8 服务模块 + 6 worker/调度卡 + 3 数据资产卡 + 右侧 GitHub/DeepSeek/部署边界 + 4 类连线图例。
- 文档检查：`python backend/scripts/check_docs_links.py` exit=0（图片相对链接有效）；`python backend/scripts/check_openapi_paths.py` exit=0（199/199 未变）。
- 截图目检：4K 原图及局部裁切（服务层左右、右侧外部/部署、worker+数据层）核对无截断、无重叠；PDF 关键页（架构图横向页）MediaBox `841.92×594.96`，其余 `594.96×841.92`。
- 旧低清图处置：仓库侧已从设计文档 §4.1.1 移除旧 Mermaid 流程图（`svg` 中不再包含该图）；飞书侧删除旧 Mermaid 代码块与附录 E 的旧图，仅保留 8 张 ER 附图与 §4.1.1 新高清图。

## 4. 复现与更新提示

- 生成器在本次会话暂存目录（`.dsh-tmp/feishu/arch/gen_arch.py`），依赖 Pillow 读取 Microsoft YaHei/Consolas 字宽与 `docs/架构/JIT总体架构图-v2.0.svg` 输出；PNG 由本地 Chrome `--headless=new --window-size=3840,2660 --screenshot` 对 SVG 生成；PDF 由 `render_design.py` + Chrome headless 打印生成。
- 后续如迁移版本、线程名、外部集成或 OpenAPI 数量变化：修改 SVG/生成器 → 重新导出 3840×2660 PNG → 同步更新设计文档 §4.1.1、PDF、飞书文档与附件；不要在旧图上局部涂改。
