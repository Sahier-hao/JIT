# GitHub Check Run 发布证据

日期：2026-12-10。分支：`docs/github-check-webhook-proposal`（基于 #142 堆叠）。OpenSpec：`publish-pr-analysis-check`。

## 结论

- 只发布 `neutral` Check Run；同一 head、模型和快照使用稳定 `external_id`，重复分析更新同一个 Check。
- 只对后台自动分析且使用项目 `pr_watch.model_id` 的结果发布；手动单条和批量不发布。
- 开启前服务端校验项目所有者、GitHub 账户关联、公开仓库、仓库 admin/write 权限和同仓库唯一发布项目；开启必须二次确认“模型名称和分数将公开显示在 GitHub”。
- GitHub App 私钥只从服务端配置读取；测试和证据使用模拟 GitHub API，不访问真实仓库。
- 不实现 webhook，继续五分钟轮询；本机仍只监听回环地址。

## 界面证据

- `check-disabled.png`：项目所有者未开启发布，显示“开启 Check 发布”。
- `check-confirm.png`：二次确认弹窗，固定显示“模型名称和分数将公开显示在 GitHub”。
- `check-enabled.png`：开启后显示“已开启”和 GitHub 账户。
- `check-conflict.png`：模拟服务端 409 时显示“该仓库已有其他项目开启 GitHub Check 发布”，开关保持未开启。

## 模拟 API 请求与响应

`check-api.json` 记录了界面发出的实际 PUT 请求和模拟响应（开启、关闭、冲突），例如：

```json
{
  "method": "PUT",
  "body": { "enabled": true, "confirmPublic": true },
  "status": 200,
  "response": {
    "enabled": true,
    "canManage": true,
    "githubLogin": "octocat",
    "installation": { "installationId": "7", "accountLogin": "octocat", "accountType": "User" },
    "checkName": "JIT 风险估计（未校准）"
  }
}
```

## 后端测试与迁移

```bash
# 全量后端
backend/.venv/Scripts/python.exe -m pytest -q --basetemp=D:/tmp/pytest-jit
1 failed, 1337 passed, 4 warnings in 1656.17s (0:27:36)
# 唯一失败为既有 SZZ 路由覆盖用例，与本次改动无关

# 针对性
backend/.venv/Scripts/python.exe -m pytest tests/test_check_publication.py tests/test_github_app.py   tests/test_catalog_storage.py   tests/test_model_policy.py::test_upgrade_from_v7_preserves_models_and_history_and_sets_initial_default   tests/test_openapi.py tests/test_openapi_operation_inventory.py -q
54 passed

# 前端
cd frontend && npm run typecheck && npm run build    # exit 0
npx vitest run   # 98 files passed；ProductWorkspace 1 项在全量并行下超时，单独复跑 8 passed
```

- `test_check_publication.py` 覆盖：非所有者/未关联/权限不足/私有仓库拒绝，开启二次确认，安装持久化，仅启用项目入队，`external_id` 幂等，neutral Check 内容，临时失败 1/5/15 重试，权限失败终止，API 路由。
- `test_github_app.py` 覆盖 App JWT 与 installation token 请求头、Check 创建与 PATCH 更新路径。
- 迁移 053 在旧库副本（version 52）上执行两次均 exit 0，新增 `owner_user_id`、`publish_check`、`github_installation`、`check_publication`，既有数据不变；见 `migration-053.txt`。
- 真实浏览器：账户隔离、跨版本证据、跨浏览器同步、旧数据导入与 Check 开启/关闭/冲突共 5 项通过（同一隔离服务，模拟 Check API）。

## 请求与响应边界

- Check 内容只含模型名称、方法、短哈希、评分覆盖、高分计数、分布规则、未校准声明和平台链接；不含分档明细、单提交分数、行级结果、源码或草稿。
- App 权限仅 `Metadata read`、`Pull requests read`、`Checks write`；私钥和 installation token 不进入数据库、日志、错误或证据。
- 安装移除、仓库私有、权限不足时停止并显示原因，不无限重试；发布失败不回滚分析。

## 未解决项

- 本变更基于 #142 分支堆叠，迁移编号为 053；需先合并 #142 再合并 #143。
- 真实 GitHub App 安装和真实仓库 Check 未在本机验证；按决策只使用模拟 API，避免访问真实仓库。
