# 固定报告与个人结果的测试站点恢复

生产包构建自 `d447266797e330834c82ec9013acdb9a52bc04fd`，校验了 457 个文件。ZIP 的 SHA-256 为 `e938a0c4deae4b4724ca6bf6af98612f7bf31f6ff1111ec2613555b3b70a299f`。两个隔离实例以 Caddy 2.11.9 提供 HTTPS，各自运行单 Uvicorn 和独立 SQLite 副本。客户端显式信任对应实例的 Caddy 根证书。

## 实际结果

| 用例 | 恢复前与恢复后 |
| --- | --- |
| Express body-parser #789 | 普通用户均取得 JITLine 固定报告及 CLI 分析包，2 条提交分与已保存值一致。行证据逐字节一致。 |
| Apache Commons Lang #1892 | 模型所属账户均取得两种固定文件，保留 3 条提交分及原模型、运行和 Git 身份。另一普通账户均收到 `403 MODEL_FORBIDDEN`。 |
| Commons Lang 个人分支分析 | 所属账户均可读取原作业、HEAD、模型与运行，另一普通账户均收到 403。 |

两次演练的 SQLite 版本均为 46，`integrity_check` 均为 `ok`。恢复后使用恢复目录库重新登录，确认 `Secure`、`HttpOnly`、`SameSite=strict` 会话属性。四种附件逐次重算内容摘要，并比较去除本次导出时间的内容摘要。测试模型目录为空，演练覆盖已保存结果的读回、下载和授权。

- [共享分析恢复记录](shared-restore.json)
- [个人分析恢复记录](private-restore.json)

仅传入 `--file` 和 `--weight` 的原有命令在第三个独立目录复验通过，恢复出的行证据与共享记录摘要一致。报告与模型访问相关的后端定向测试 8 项通过。所有验收实例结束后均退出。

测试实例限于当前电脑回环端口。远程团队站点仍需授权的主机或测试域名。恢复工具与参数见 [测试站点部署](../../测试站点部署.md)，预期提交分来自 [此前普通用户的网页下载验收](../export-fixed-pr-reports/browser-results.json)。
