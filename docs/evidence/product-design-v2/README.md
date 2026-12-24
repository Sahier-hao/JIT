# 产品设计文档 v2.0 定稿与 README 校对证据

验证日期：2026-12-24。基线：`origin/main` 提交 `6e26ba2f`（2026-12-23，已合并 PR #169、#170）。工作分支：`docs/product-design-v2`。

## 1. 本次改动

- `docs/产品设计文档.md`：由 v1.5 阶段稿全面重写为 v2.0 当前实现定稿版（2026-12-24）。
  - 真实系统架构：React 19 + TypeScript + Vite 前端；FastAPI 单进程 + SQLite；进程内同步/训练/数据构建/导入/AI 审阅 worker 与 `pr-schedule`、`repository-schedule` 两条调度线程；9 个表格方法（5 经典 + 4 深度）、CodeBERT 语义融合、研究/试用模型、概率校准；VS Code 扩展 0.8.4。
  - 数据库：57 版迁移、68 张业务表、618 个列，按 7 个业务域给出表清单、核心 ER 图与关键字段说明；附 57 个迁移逐项说明。
  - 接口：199 个 OpenAPI 操作（174 路径、371 组件 schema）按 8 个资源域全量列出，附错误模型、鉴权协议与关键端点族说明。
  - 模型与建议：9 表格模型 + 研究模型 + 概率校准；规则（Python 7 类、Java 8 条）、模板 `commit-template-v1`、AI 建议 `fix-suggest-v1`（用户自带 DeepSeek 密钥）。
  - 旧稿勘误：移除“十三张候选表”“深度 0 个”“本机无认证头”“Web 训练未实施”“手工预测页已退役”等过期表述，对照表见文末附录 C。
- `README.md`、`backend/README.md`、`frontend/README.md`：同步当前口径；前后端 README 重写为结题“配置详情”依据。
- `docs/产品设计文档-v2.0.pdf`：由本 Markdown 渲染的 35 页 PDF（9 张 Mermaid 图渲染为白底 PNG，2,858,301 字节），供飞书与结题包使用；飞书在线文档为同源导入版，文末附 9 张渲染图。

## 2. 核对事实（2026-12-24 实测）

| 项目 | 结果 | 方法 |
| --- | ---: | --- |
| 迁移版本 | 57（最新 `057_user_deepseek_ai_review.sql`） | `catalog_storage.MIGRATIONS[-1]`、迁移目录文件数 |
| 业务表 | 68 | 一次性 `CatalogStorage.initialize()` 后统计 `sqlite_master`（排除 `sqlite_%` 内部对象） |
| 列 | 618 | `PRAGMA table_info` 逐表求和 |
| 人工 OpenAPI 路径 / 操作 / 组件 | 174 / 199 / 371 | `PyYAML` 解析 `docs/api/openapi.yaml` |
| 方法数 | 表格 9（经典 5 + 深度 4） | `jit_baseline.ml.algorithms.ALGORITHMS` |

说明：本机 `backend/storage/catalog.sqlite3` 是旧开发库，本次只读核对、未升级；上述统计来自一次性新库，不代表正式库已有数据量。未重新运行完整后端/前端/浏览器测试。

## 3. 命令与真实结果

| 命令 | 真实结果 | 输出 |
| --- | --- | --- |
| `python backend/scripts/check_docs_links.py` | 通过，exit=0 | [docs-links.txt](docs-links.txt) |
| `python backend/scripts/check_openapi_paths.py` | 通过：代码 199 个操作均在人工契约中，exit=0 | [openapi-paths.txt](openapi-paths.txt) |
| `python backend/scripts/openapi_operation_inventory.py` | 199 操作，195 业务，4 管理员认证，158 高风险 | [operation-inventory.txt](operation-inventory.txt) |
| `python backend/scripts/integration_delivery.py validate-cases --require-ready` | `{"passed": true, "problems": []}` | [integration-cases-validate.txt](integration-cases-validate.txt) |
| `backend/README.md`、`frontend/README.md` 相对链接检查 | 0 缺失 | 同一次只读脚本 |

PDF 核对：`docs/产品设计文档-v2.0.pdf`，2,858,301 字节，约 35 页，文件头 `%PDF-1.4`；由本地 Chrome headless 打印 `.dsh-tmp/feishu/design.html` 生成，9 张 Mermaid 图经 Kroki 渲染后白底化。飞书 V2.0 新文档与 PDF 已创建/覆盖上传，旧版未修改；按公开仓库约定不记录飞书文档 token 或带 token 的链接（入口见交付说明）。

## 4. 未决边界

- 设计文档只描述当前实现与已记录证据，不代替验收；未完成项集中列在文档附录 D（真实 LAN、Linux runner、集成人工复核 54 操作、真实 DeepSeek/GitHub Check、真实用户走查等）。
- 本次未修改 OpenSpec 主规格、未归档 change、未创建 PR；如需提交远端请由负责人按仓库评审流程处理。
