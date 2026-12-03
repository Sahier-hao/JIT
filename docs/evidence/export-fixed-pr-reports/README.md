# 固定 PR 报告交接

验收使用两份先前真实执行并保存的公开 GitHub PR 分析。服务读取隔离的 SQLite 备份，报告下载和 CLI 转换时模型产物目录为空。浏览器通过普通用户入口登录和下载，VS Code 使用对应目标提交的隔离 Git 检出。

| 固定 PR | 已评分提交 | 有目标侧位置的模型行 |
| --- | ---: | ---: |
| [Apache Commons Lang #1892](https://github.com/apache/commons-lang/pull/1892) | 3/3 | 无 |
| [Express body-parser #789](https://github.com/expressjs/body-parser/pull/789) | 2/4 | 10 |

浏览器将网页下载报告、下载分析包和服务端已保存评分逐提交核对。第二个普通账户打开 #1892 同一快照时看不到个人模型下载入口，直接请求两种文件均返回 `403 MODEL_FORBIDDEN`。自动化回归另验证开启共享后可下载，撤回后再次拒绝。

CLI 用两份网页下载的分析包分别生成 JSON 和 Markdown。两份 JSON 与网页报告逐字段一致，生成时间和随之变化的内容摘要除外。重新计算四份报告摘要通过。修改分析包中的一项分数后重新转换，CLI 返回 `INPUT_INVALID`，退出码为 4，输出文件未生成。

- [浏览器下载与隔离账户验收](browser-results.json)
- [CLI 内容核对](cli-results.json)

## VS Code

扩展宿主通过实际命令导入 #1892 的 CLI JSON 和 #789 的网页 JSON。#1892 有 3 个提交分，诊断为 0。#789 有 2/4 个提交分和 10 条诊断，打开 `lib/read.js:15` 并核对了编辑器选区。未保存编辑后该文件的 JIT 诊断撤下。两次切到基准提交均标记报告过期，诊断清空。

系统 VS Code 安装目录的 AppContainer ACL 阻止了首次宿主启动。复验使用独立的 VS Code 副本及其测试配置，用例的 Git 检出也单独隔离。VSIX 构建并在独立扩展目录安装成功，显示 `local.jit-commit-analysis@0.4.0`。包的 SHA-256 为 `62d96d68f1b51c7395997f21b2455b2ec0ca7586cc8ea0c18d39abb2c8ef0c6a`。

- [经典模型扩展宿主](classic-host.json)
- [JITLine 扩展宿主](research-host.json)

后端相关测试 74 项通过，前端全量 739 项通过，VS Code 扩展 27 项通过。前端构建、类型、模块边界与 OpenAPI 生成类型校验通过。两项变更规格严格校验通过。全量 OpenSpec 严格校验为 48 项通过、1 项失败，失败项是既有 `prediction-explanation` 要求超长警告。

## 重跑

从实际已评分 PR 只读页下载 `VS Code 报告` 和 `CLI 分析包`。在后端目录转换分析包。

```powershell
.\.venv\Scripts\python.exe -m jit_baseline.cli pr-check-report --bundle <bundle.json> --output <report.json>
.\.venv\Scripts\python.exe -m jit_baseline.cli pr-check-report --bundle <bundle.json> --output <report.md> --format markdown
```

在 `vscode-extension` 先运行 `npm.cmd test`。以干净的隔离 Git 检出打开报告目标提交，设置 `JIT_VSCODE_EXE`、`JIT_SMOKE_WORKSPACE`、`JIT_SMOKE_REPORT`、`JIT_SMOKE_USER`、`JIT_SMOKE_EXT` 与 `JIT_SMOKE_MARKER`，再将 `JIT_SMOKE_SUITE` 设为 `scripts/fixed-pr-report-smoke.js` 的绝对路径，运行 `node scripts/smoke.js`。用例会通过实际扩展命令导入、刷新和清除报告，切换到基准提交后恢复目标提交。有模型行的报告还会执行一次定位与未保存编辑。
