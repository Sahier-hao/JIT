# JIT 缺陷预测系统 · 前端（React 19 + TypeScript + Vite）

前端是产品的 Web 入口：公开首页与文档中心、普通用户工作区、管理工作区三套外壳，围绕“项目 → 分支分析 / 趋势 / PR 审查”与“我的数据 → 训练 → 模型 → 预测评估”两条主线。页面行为以[当前产品](../docs/当前产品.md)为准，接口来自[人工 OpenAPI 契约](../docs/api/openapi.yaml)，整体设计见[产品设计文档 v2.0](../docs/产品设计文档.md)。

> 旧版 README 中“只读历史验证页面”“已退役手工预测页”“分析时选择训练方法与切分预设”等描述已过时：当前缺陷预测、我的训练、算法库、我的模型、我的审查和模型评估均为在用页面；项目分析只固定使用已有兼容模型，训练参数在“我的训练”配置。

## 1. 技术栈

- React 19.2 + TypeScript 6 + Vite 8 + React Router 7（hash 路由 `createHashRouter`）；旧地址由 `src/app/navigation.ts` 与路由表映射，退役地址给出明确提示。
- 样式：Tailwind CSS 4 + `styles/tokens.css` 设计令牌；四套主题由 `html[data-theme]` 切换，两档密度由 `html[data-density]` 切换；`npm run check:styles` 检查样式只从登记位置产生。外观规则见[界面设计规范](../docs/界面设计规范.md)。
- 组件：`src/components/ui/` 由 shadcn/ui CLI（new-york / Radix）添加；`src/components/shared/` 放跨业务展示组合。
- 数据与图表：TanStack Query 5、ECharts 6（SVG 渲染）、react-diff-view + refractor、react-markdown + remark-gfm；图标用 lucide-react。
- 表单：react-hook-form；通知/浮层等用 Radix UI；日期组件 react-day-picker。
- 测试：Vitest 5 + Testing Library（单元/组件）；Playwright 1.64（浏览器验收与截图证据）；oxlint。
- API 类型：`npm run types:api` 由人工 OpenAPI 生成 `src/lib/api` 类型与客户端；`npm run check:api-types` 检查类型漂移。

## 2. 目录边界

```text
src/app/                  入口、hash 路由表、Provider、会话外壳与旧地址映射
src/components/ui/        官方 shadcn/ui 基础组件
src/components/layout/    用户区与管理区外壳
src/components/shared/    跨业务展示组合（Markdown、图表、状态等）
src/features/account/     首页、登录、注册、个人中心
src/features/docs/        公开文档中心（文章、目录、本地搜索）
src/features/projects/    项目列表、项目工作台（概览/分支分析/PR 审查）、趋势与对比
src/features/reviews/     PR 只读预览、个人审查工作单、我的审查
src/features/datasets/    我的数据、数据清洗、质量评价、SZZ 流程
src/features/training/    我的训练、多方法实验与阈值试算
src/features/models/      我的模型、模型卡、概率校准、算法库
src/features/predictions/ 缺陷预测（单条/批量）与预测评估
src/features/evaluation/  模型评估入口
src/features/plugins/     VS Code 插件指南
src/features/research/    行级研究等只读研究预览
src/features/admin/       管理工作区（模型、数据、训练、实验、评估、发布）
src/features/workspace/   用户工作区壳与任务中心
src/lib/                  请求、API 类型、领域工具与测试工具
content/docs/articles/    公开文档 Markdown 源
```

业务页面、请求、契约与相邻测试放在对应 `features/<name>/` 下；`components/ui` 不依赖业务模块，`components/shared` 不反向依赖业务模块。新增模块后运行 `npm run check:modules`；不要恢复旧的 `src/pages`、`src/ui` 或根目录业务转发文件。

## 3. 运行

```powershell
cd frontend
npm ci
npm run dev          # http://127.0.0.1:4173，代理 /api 到 http://127.0.0.1:8000
```

推荐在项目根目录运行 `.\scripts\dev.cmd` 同时启动后端与前端。自定义后端时在启动 Vite 前设置 `JIT_API_PROXY_TARGET`（如 `http://127.0.0.1:18423`）；端口被占用时明确退出，不停止其他服务。生产预览用 `npm run build` 后在 `vite preview` 下验收；构建产物在 `frontend/dist`（默认被忽略）。

## 4. 入口、路由与页面

| 页面 | 地址（hash） | 行为 |
|---|---|---|
| 产品介绍 | `#/`、`#/welcome` | 匿名入口；「用户工作区」「管理工作区」和「文档」入口 |
| 登录/注册 | `#/login?role=user\|admin` | 普通用户登录/注册；管理员登录；首次无管理员时可在同页建立账户 |
| 公开文档 | `#/docs`、`#/docs/:slug` | 匿名可读；四组导航、稳定小节 `?section=`、本地中文搜索、移动端折叠目录 |
| 我的数据 | `#/my-data` | 数据资产列表、导入、构建、版本详情（明细、质量、SZZ、缺陷类型） |
| 数据清洗 | `#/my-data/clean` | 配方规则、预览、生成派生版本、清洗前后对比 |
| 我的训练 | `#/my-training`、`#/my-training/:experimentId` | 选方法与参数、任务进度、实验对比、阈值试算、登记模型 |
| 算法库 | `#/algorithms`、`#/algorithms/:method` | 9 个表格方法与语义/研究方法的适用场景、代价、依赖、参数与结构图 |
| 我的模型 | `#/my-models` | 我的/研究/开放模型双栏；模型卡、覆盖率、概率校准、发布评价状态 |
| 缺陷预测 | `#/my-predictions`、`#/defect-predictions`（兼容），`/:batchId` | 单条预测（数据版本/项目提交/手工字段）与批量预测（数据版本/冻结分区/时间预设/无标签 CSV）；重开已保存批次 |
| 预测评估 | `#/my-evaluation?batchId=…&modelId=…`、`#/model-evaluation` | 只重算阈值工作点、混淆矩阵、PR/F1 曲线，不重新调用模型 |
| 我的审查 | `#/reviews`、`#/reviews/:owner/:repo/:number` | 跨项目工作单列表；服务端持久化的 PR 工作单、轮次、草稿、结论 |
| 项目 | `#/projects`、`#/projects/new` | 新建、重命名、删除项目，查看最近状态 |
| 项目工作台 | `#/projects/:id[/overview\|/analyses\|/prs\|/trends[/:viewId]]` | 概览（GitHub 元数据/活跃度）、分支分析（当前结果/历史/趋势）、PR 审查 |
| 分析详情 | `#/projects/:id/analyses/:viewSyncId/commits[/:commitId]`、`/plan`（兼容） | 固定分析的提交列表、筛选、详情、解释与修复证据 |
| 分析对比 | `#/projects/:id/compare/:baseSyncId/:targetSyncId` | 两次分析的模型身份与分数差，不判断模型优劣 |
| 审查工作单 | `#/projects/:id/prs/:owner/:repo/:number` | 项目内打开固定 PR 工作单（`?mode=preview` 只读） |
| 站内提醒 | `#/notifications` | 事件列表、已读、分页；顶部最近 5 条 |
| 个人中心 | `#/profile` | 显示名、密码、GitHub 关联、DeepSeek 密钥（密文保存、末 4 位、测试/删除） |
| VS Code 指南 | `#/plugins/vscode` | 扩展安装、报告导入、提交后检查与 AI 建议 |
| 行级研究 | `#/research/line-model` | 只读行级研究模型元数据与试用，不进入自动决策 |
| 管理模型/数据/训练/评估 | `#/admin/models[/{modelId}]`、`#/admin/datasets[/{name}[/{version}]]`、`#/admin/training[/{taskId}]`、`#/admin/experiment-runs`、`#/admin/comparisons`、`#/admin/evaluations`、`#/admin/experiments`、`#/admin/reports` | 仅管理员会话；隐藏菜单不代替服务端鉴权 |

首次打开管理工作区创建管理员（密码至少 12 位，无默认密码）；会话 8 小时到期、退出即撤销；口令与会话不写 localStorage。忘记管理员密码在项目根目录运行后端命令：`backend\.venv\Scripts\python.exe -m jit_baseline.cli admin-reset-password --username 账户名`。

## 5. 当前口径与交互约定

- 模型分数：未校准模型显示「模型分数（未校准）」，概率校准派生模型显示「校准后概率」及校准方法；两者都不等于已确认缺陷。分档阈值 0.25 / 0.10 是审查优先档，不是确诊概率。
- 项目分支分析固定使用已有兼容模型（个人模型需满足可见性），不在项目页临时训练；新建项目只登记，不自动分析；分支更新只提醒，用户点「分析这次更新」后选择模型、日期与上限。
- PR 自动分析与批量分析可显式启用，服务端固定 `pr_watch.model_id` 与快照；开启 GitHub Check 前需确认「模型名称和分数将公开显示在 GitHub」，只发 neutral Check，5 分钟轮询。
- 预测批次、阈值试算与评估均只使用已保存分数，不重新推理；无标签或标签未成熟不写成 0，不纳入指标。
- 公开文档正文来自 `content/docs/articles/*.md`，目录/本地搜索来自 `features/docs/catalog.ts`；文档页不读取工作台项目、模型或报告接口。管理员数据集、私有仓库、账号资料不进入公开构建与搜索。
- 三栏/窄屏与键盘焦点按设计规范核对；Web 端不直接读写 SQLite，不执行任意本机命令。

## 6. 检查与测试

```powershell
npm run typecheck
npm run check:modules
npm run check:styles
npm run check:api-types
npm run lint
npm test -- --maxWorkers=1            # Vitest（jsdom 负载高时降低并发）
npm run build
# Playwright 与隔离服务（示例）
npm run test:e2e
npm run test:e2e:java-rules-suggestions
```

浏览器验收使用独立目录库、临时模型副本、独立端口与本地 Git/PR 夹具，不访问生产仓库、不写正式库、不重训已登记模型；截图与证据保存在忽略的 `.cache/` 或 `docs/evidence/<change>/`。运行日志、截图与环境变量约定见[开发验证](../docs/开发验证.md)与[持续回归](../docs/持续回归.md)。

## 7. 已知边界

- 服务只监听回环；真实局域网多机部署、TLS 与跨设备体验未验收。
- 移动端 LCP 已在隔离环境优化，完整内容耗时、请求数仍有劣化；Chrome DevTools Performance 面板截图与非开发者真实用户走查未完成。
- 深色主题与窄屏主要通过截图验收；未做完整无障碍审计。
- 真实 DeepSeek 调用、真实 GitHub Check 仓库演练尚未执行；页面仅以测试替身与 MockTransport 验证流程。
- 接口数量与契约状态以 `docs/api/openapi.yaml` 和 `npm run check:api-types` 为准；本文不复制接口计数。
