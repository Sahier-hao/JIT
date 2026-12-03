# PR 模型权限与重试验收

应用提交为 `789e092f2f35333f750db7b76929f3ed89b3ea65`。配置沿用已有目录库架构，无新增数据库版本。

## 模型绑定和账号隔离

在隔离 SQLite 注册两个普通账户，登记逻辑回归和决策树产物，并开放其一供另一账户选用。GitHub 元数据和任务故障使用可控夹具。

1. 所有者先用个人模型启动分析。任务进入失败后更换系统默认模型，从项目页发出不含模型的重试。返回同一快照和同一模型的新任务。再从固定快照入口重试，返回同一在途任务。
2. 另一账户能读公开 PR。项目 PR 列表、固定快照结果、通用任务列表和提醒均不显示个人分析。直接读取、取消或删除个人任务返回 `403 MODEL_FORBIDDEN`。选用开放模型后可收到自己的分析结果。原模型停用后，所有者仍可读已保存的分数和原模型标识。
3. 批次准入只解析一次默认模型，绑定到个人模型时检查选择权限。另一账户读取、取消或重试个人批次返回 403，最新批次列表不含该批次。所有者重试生成新批次，保留原模型和 `retryOf`。另一账户也无法读取、停用或手动触发使用个人模型的项目自动跟踪。
4. Edge 使用两个实际登录会话验证独立工作单，桌面可直接点「规则与问题」打开草稿，切换账号后重读列表。跨版本证据继续定位旧 `review.py:34`，390 像素视口可访问规则和顶栏。

## 复验

- 后端 PR、行证据和权限用例在最终应用代码上 94 项通过。较早的同分支扩展回归覆盖通用同步、模型策略、历史比较和解释，177 项通过。
- OpenAPI 契约与真实入口清单 24 项通过。`npm.cmd run check:api-types` 通过。
- 前端定向 28 项、全量 735 项通过。全量首跑的两个工作区用例在等待懒加载按钮时超时，单文件复跑通过。为两个入口显式设置等待上限并复跑全量，业务断言保持。样式和模块边界检查通过。
- Edge 两条隔离浏览器旅程通过。本地运行变量见 [浏览器回归](../stabilize-platform-regression/README.md)。
- 两个归档的主规格严格校验通过。`openspec.cmd validate --all --strict` 为 48 项通过、1 项失败，原因是既有 `prediction-explanation` 有一项要求超过长度提示阈值。该规格与回归分支基线的 Git blob 相同。

## HTTPS 历史报告恢复

生产包 `jit-staging-789e092.zip` 的清单校验通过，核验 453 个文件。用 Caddy 和单 Uvicorn 实例在 `https://localhost:18873` 验证首页、健康检查、普通账户 Secure Cookie 和固定快照报告。SQLite 一致性备份恢复后 `integrity_check` 为 `ok`，结构版本为 46，旧报告逐字节一致。报告仍绑定 Commons Lang #1892 的 `9909a120c3fd8414f58c326c38e6c6bd384356bd`、快照 `194578a2-8301-5602-87ed-a6f48ef4f152`、运行 `1a6678ff-917a-4685-93e5-a5bde438b4a7` 与原 JITLine 试用权重。演练实例已关闭。[恢复凭据](https-restore.json)

构建保留大包及重复导入警告。当前新包在隔离本机上线演练，组织测试站点仍需授权主机和独立成员验收。历史 45 → 46 → 45 迁移与回退记录见 [阶段 D 恢复](../verify-jit-release-and-staging/migration-rollback.json)。

```powershell
$env:PYTHONUTF8 = '1'
backend/.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider `
  backend/tests/test_pr_request_model_access.py backend/tests/test_pr_updates.py `
  backend/tests/test_pr_review.py backend/tests/test_commit_line_evidence.py
backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider `
  backend/tests/test_openapi.py backend/tests/test_openapi_operation_inventory.py
```
