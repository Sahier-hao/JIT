# 产品设计文档 v2.0 定稿、总体架构图与 README 校对证据

验证日期：2026-12-24。基线：`origin/main` 提交 `fd816f20`（2026-12-24，已合并 PR #166/#169/#170/#171）。工作分支：`docs/product-design-v2`；PR：#172（OPEN）。

## 1. 本次改动

- `docs/产品设计文档.md`：由 v1.5 阶段稿全面重写为 v2.0 当前实现定稿版（2026-12-24）。
  - 真实系统架构：React 19 + TypeScript + Vite 前端；FastAPI 单进程 + SQLite；进程内同步/训练/数据构建/导入/AI 审阅 worker 与 `pr-schedule`、`repository-schedule` 两条调度线程；9 个表格方法（5 经典 + 4 深度）、CodeBERT 语义融合、研究/试用模型、概率校准；VS Code 扩展 0.8.4。
  - 总体架构图（v2.0，2026-12-24，基线 `fd816f20`，**黑白 UML 组件图 · 清晰版**）：`docs/架构/JIT总体架构图-v2.0.png`（**4320×3330 高清**，1,064,516 字节）与矢量源 `docs/架构/JIT总体架构图-v2.0.svg`（逻辑画布 1440×1110，48,376 字节）。按 UML 组件图记法绘制：3 个参与者（普通用户/管理员、审查员/开发者、运维/维护者）、`«layer»` 接入层 → 接口与访问层（FastAPI 127.0.0.1:8000）→ 8 个领域服务组件 → 6 组后台 worker/调度 → SQLite（7 业务域 68 表）+ 受控产物根 + 本地 CodeBERT 权重；右侧为 `«external»` GitHub、DeepSeek API 与 `«note»` 部署运行约束；实线为参与者关联、虚线开箭头为依赖、灰色虚线为 CLI/运维直连。为提升可读性，每张服务卡精简为 2 行职责说明、字号放大，3 倍渲染为 4320×3330；1189px 宽预览可读。图中数字与线程名来自当前代码与迁移实测（199 操作 / 174 路径 / 199×6=1,194 机器案例 / 57 版迁移 / 68 表 618 列 / WAL·foreign_keys·busy_timeout=10s / PR 5min 轮询、600s 租约、退避 60/300/900s / AI executor 2 线程、60·120s 超时）。
  - 数据库：57 版迁移、68 张业务表、618 个列，按 7 个业务域给出表清单、8 张 ER 图、关键字段说明与 57 个迁移逐项说明。
  - 接口：199 个 OpenAPI 操作（174 路径、371 组件 schema）按 8 个资源域全量列出，附错误模型、鉴权协议与关键端点族说明。
  - 模型与建议：9 表格模型 + 研究模型 + 概率校准；规则（Python 7 类、Java 8 条）、模板 `commit-template-v1`、AI 建议 `fix-suggest-v1`（用户自带 DeepSeek 密钥）。
  - 旧稿勘误：移除“十三张候选表”“深度 0 个”“本机无认证头”“Web 训练未实施”“手工预测页已退役”等过期表述，对照表见文末附录 C。
- `README.md`、`backend/README.md`、`frontend/README.md`：同步当前口径；前后端 README 重写为结题“配置详情”依据。
- `docs/产品设计文档-v2.0.pdf`：由本 Markdown 渲染的 35 页 PDF（3,556,161 字节），包含 8 张 ER Mermaid 图（白底 PNG）与 1 张黑白 UML 总体架构图（独立 A4 横向页，约 221×170 mm，可无损放大）；供飞书与结题包使用。飞书在线文档已同步：§4.1.1 嵌入 4320×3330 PNG 的清晰版并移除旧 Mermaid 代码块、旧彩色图与旧版 UML 图，附录 E 保留 8 张 ER，PDF 已覆盖上传。

## 2. 核对事实（2026-12-24 实测）

| 项目 | 结果 | 方法 |
| --- | ---: | --- |
| 迁移版本 | 57（最新 `057_user_deepseek_ai_review.sql`） | `catalog_storage.MIGRATIONS[-1]`、迁移目录文件数 |
| 业务表 | 68 | 一次性 `CatalogStorage.initialize()` 后统计 `sqlite_master`（排除 `sqlite_%` 内部对象） |
| 列 | 618 | `PRAGMA table_info` 逐表求和 |
| 人工 OpenAPI 路径 / 操作 / 组件 | 174 / 199 / 371 | `PyYAML` 解析 `docs/api/openapi.yaml` |
| 方法数 | 表格 9（经典 5 + 深度 4） | `jit_baseline.ml.algorithms.ALGORITHMS` |
| 架构图 PNG | 4320×3330 RGB，1,064,516 字节 | Pillow 读取尺寸，Chrome headless 3× 渲染（SVG 1440×1110 逻辑画布，黑白 UML 组件图清晰版） |
| PDF | 35 页，其中 1 页 A4 横向（MediaBox 841.92×594.96），9 个图像对象 | PDF 对象计数；图片为 8 ER + 1 总体架构图 |

说明：本机 `backend/storage/catalog.sqlite3` 是旧开发库，本次只读核对、未升级；上述统计来自一次性新库，不代表正式库已有数据量。未重新运行完整后端/前端/浏览器测试。

## 3. 命令与真实结果

| 命令 | 真实结果 | 输出 |
| --- | --- | --- |
| `python backend/scripts/check_docs_links.py` | 通过，exit=0（含 `架构/JIT总体架构图-v2.0.png` 相对链接） | [docs-links.txt](docs-links.txt) |
| `python backend/scripts/check_openapi_paths.py` | 通过：代码 199 个操作均在人工契约中，exit=0 | [openapi-paths.txt](openapi-paths.txt) |
| `python backend/scripts/openapi_operation_inventory.py` | 199 操作，195 业务，4 管理员认证，158 高风险 | [operation-inventory.txt](operation-inventory.txt) |
| `python backend/scripts/integration_delivery.py validate-cases --require-ready` | `{"passed": true, "problems": []}` | [integration-cases-validate.txt](integration-cases-validate.txt) |
| 架构图生成与渲染 | SVG 1440×1110 逻辑画布 → PNG 4320×3330；Chrome 打印 `.dsh-tmp/feishu/design.html` 为 35 页 PDF | 见第 2 节 |
| `backend/README.md`、`frontend/README.md` 相对链接检查 | 0 缺失 | 同一次只读脚本 |

PDF 核对：`docs/产品设计文档-v2.0.pdf`，3,556,161 字节，35 页，文件头 `%PDF-1.4`；1 页为 A4 横向放置黑白 UML 总体架构图（清晰版），其余 34 页纵向。飞书 V2.0 新文档与 PDF 已创建/覆盖上传，旧版未修改；按公开仓库约定不记录飞书文档 token 或带 token 的链接（入口见交付说明）。

## 4. 未决边界

- 设计文档只描述当前实现与已记录证据，不代替验收；未完成项集中列在文档附录 D（真实 LAN、Linux runner、集成人工复核 54 操作、真实 DeepSeek/GitHub Check、真实用户走查等）。
- 本轮未修改 OpenSpec 主规格、未归档 change；文档、架构图与证据提交在 PR #172，仍待人工审阅合并。
- 总体架构图按 2026-12-24 的 `main @ fd816f20` 绘制；后续若线程模型、迁移版本或外部集成变化，需同步更新 SVG 并重新导出 PNG/PDF 与飞书版本。
