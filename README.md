# JIT 缺陷预测 · 提交评审

面向课程交付的提交级缺陷预测与 PR 审查系统：普通用户注册登录后登记公开仓库、发起分支分析、查看提交风险与模型解释、使用公开文档中心与缺陷预测，并在项目内审查 PR、维护个人工作单；管理员在独立工作区维护模型、数据集、训练任务、概率校准与研究发布。VS Code 扩展可离线或经本地服务消费同一提交级结果。

模型分数是未经当前仓库概率校准的估计，不等于已确认缺陷；分支分析用于风险分布与复盘，不承担 PR 合并决定。

## 当前默认口径

- 默认入口：`#/`（产品介绍页）；登录页 `#/login?role=user|admin`；公开文档 `#/docs` 匿名可读。
- 系统组成：React 19 + FastAPI + SQLite（57 版迁移、68 张表）+ 9 个表格方法（5 经典 + 4 深度）+ CodeBERT 语义融合 + 研究/试用模型 + 概率校准 + 进程内后台 worker + VS Code 扩展 0.8.4。
- 接口契约：人工 OpenAPI 3.1 契约 174 个路径 / 199 个操作 / 371 个组件 schema，缺口清单为 0；`backend/README.md`、`frontend/README.md` 与 `docs/产品设计文档.md` v2.0 是结题“配置详情”依据。
- 默认采集：`kamei14-git-v2`（14 维提交级特征，历史只沿第一父链）与 `szz-full-v1`（issue/PR 优先、关键词兜底的行级 SZZ）。
- 标签成熟：新训练与正式评价默认只用达到成熟期且证据未截断的提交；未成熟、观察未知或证据截断不进入完整可信评价，但仍可被兼容模型评分。
- 数据库迁移：第 57 版（`057_user_deepseek_ai_review.sql` 增加用户 DeepSeek 密钥与 AI 修复建议）；新库从第 1 版按序建到当前版本，旧库从已记录版本起前向补齐，`catalog-init` 升级前自动留存独立备份。
- 默认模型：由管理员人工批准；训练成功或登记成功不等于发布合格，系统不按测试指标自动替换默认模型。

## 本地启动

首次运行先在 `backend` 下初始化目录库并恢复内置模型包：

```bash
cd backend
./.venv/Scripts/python.exe -m jit_baseline.cli catalog-init
```

日常启动在项目根目录打开一个普通 PowerShell 或命令提示符窗口，运行：

```powershell
.\scripts\dev.cmd
```

前后端输出会同时显示在当前窗口，并分别写入 `temp/dev/backend.log` 和 `temp/dev/frontend.log`。按 `Ctrl+C` 会同时停止两个服务。脚本不会隐藏窗口，也不会结束未被它记录的端口占用进程；上次由脚本启动的服务可用 `.\scripts\dev.cmd -Stop` 清理。

如果系统允许执行 PowerShell 脚本，也可以运行 `.\scripts\dev.ps1`；执行策略禁止时用 `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\dev.ps1`。

仍可分开启动：

```bash
cd backend
./.venv/Scripts/python.exe -m jit_baseline.cli serve --port 8000
```

```bash
cd frontend
npm ci
npm run dev
```

前端 `127.0.0.1:4173`，API `127.0.0.1:8000`。首次进入管理工作区建立管理员账户；没有默认密码。

## 文档导航

- [项目代码导读](docs/项目代码导读.md) · [项目文件索引](docs/项目文件索引.md)
- [产品设计文档 v2.0](docs/产品设计文档.md)（真实架构、分域 ER、199 操作清单、模型/校准/建议设计）
- [总体架构图 v2.0（黑白 UML 组件图 · 4K PNG）](docs/架构/JIT总体架构图-v2.0.png) · [矢量源 SVG](docs/架构/JIT总体架构图-v2.0.svg)
- [当前产品与开发入口](docs/当前产品.md)
- [入口与端点分层清单](docs/架构/入口与端点分层清单.md)
- [运维与升级](docs/运维与升级.md)
- [数据与训练切分](docs/数据与训练切分.md)
- [模型包部署](docs/模型包部署.md)
- [持续回归](docs/持续回归.md)
- [文档目录索引](docs/README.md)
- [项目交付约定](AGENTS.md)
- [前端运行与操作](frontend/README.md)、[后端安装、配置与命令](backend/README.md)
- [四阶段架构收敛台账](docs/计划/2026-11-19-四阶段架构收敛台账.md)

## 验证

```bash
python backend/scripts/regression_scope.py --layer key
```

```bash
cd frontend
npm run typecheck && npm run lint && npm run check:styles && npm run check:modules
npm test && npm run build
```

完整后端、前端、扩展与浏览器旅程见[持续回归](docs/持续回归.md)。测试使用隔离目录库、临时模型副本和独立端口，不写入开发目录。

## 已知边界（2026-12-24）

- 服务默认只监听回环地址，真实局域网/多机部署与 TLS 未验收；持续回归目前只配置 Windows runner。
- 集成测试 199 操作 × 6 场景共 1,194 条机器检查通过，但 `integration_test/evidence/report.md` 仍记录人工复核未完成（缺 54 个新增操作签署），不写成最终通过。
- 真实 DeepSeek 调用、真实 GitHub Check 仓库演练、Chrome DevTools Performance 面板截图与非开发者真实用户走查尚未完成；完整清单见[产品设计文档](docs/产品设计文档.md)附录 D。
