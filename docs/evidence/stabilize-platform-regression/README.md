# 平台回归与 PR 续审核验

回归基于 `e8c052789d8d316b0b3a881fa28cf887f07dc886`。后端使用独立临时目录，浏览器使用隔离的 SQLite、临时 Git 历史及独立端口。远端 PR 元数据由测试服务控制，Git 提交和代码定位使用实际对象。

| 验证 | 结果 |
| --- | --- |
| 端到端、多项目、切分视图和验证守卫定向回归 | 155 通过，22.68 秒 |
| 后端全量 | 1,226 通过，0 失败，0 错误，0 跳过，4 条警告，21 分 37 秒 |
| 前端 `npm.cmd run typecheck` | 退出码 0 |
| 两个浏览器账户和源码续审 | 两条旅程通过。长用户名的原失败为 `scrollWidth=393`，修复后外观按钮完整处于 390 像素视口内 |

旧夹具错误发生在训练和评价的时间分段。修正后多项目夹具保留默认时间切分，Git 端到端夹具选择现有 60/20/20 预设。运行脚本的归档保护需要本机能启动 PowerShell 7。沙箱曾拦截 WindowsApps 启动，改用本机执行复验，文件改写、添加和删除保护断言正常运行。

浏览器先从项目 PR 列表选择提交，再使用文件检查或审查侧栏。账户 A 写入笔记，刷新和复核版本 26 后仍能打开。退出 A 后账户 B 建立独立工作单，再登录 A 时只能看到 A 的笔记。另一条旅程从 diff 第 2 行规则标记打开侧栏，定位 `review.py` 目标源码第 34 行 `def remember(previous={}):`，加入草稿两次只保留一条证据。刷新后可重新打开。版本 26 的工作单从保留的草稿跳回原版第 34 行，390 像素视口中仍能读规则和使用顶栏。

```powershell
$env:PYTHONUTF8 = '1'
backend/.venv/Scripts/python.exe -m pytest -q --tb=short --disable-warnings -p no:cacheprovider backend/tests
Set-Location frontend
$env:JIT_PYTHON = (Resolve-Path '../backend/.venv/Scripts/python.exe').Path
$env:JIT_REGRESSION_API_PORT = '18866'
$env:JIT_REGRESSION_WEB_PORT = '18867'
npm.cmd exec -- playwright test -c playwright.regression-pr.config.ts --project=pr-account
npm.cmd run typecheck
```
