# PR 固定版本与 VS Code 验收

## 从空缓存使用个人训练产物

在隔离目录库中，普通用户选择自己训练并登记的 `kamei14-git-v2` 逻辑回归模型，分析公开跨 fork 的 [Apache Commons Text #798](https://github.com/apache/commons-text/pull/798)。运行前 Git 缓存为空，后台领取任务后完成采集、推理和结果保存。首次分析用时 14.30 秒。

| 项目 | 实际值 |
| --- | --- |
| 快照 | `2cdffb19-c4c2-537f-ab3e-b5fc836b8de1` |
| 任务 | `75e878df-c351-42c2-b432-0a5d7585cd3e` |
| Base | `b62ceb4d1be15c248f59065911d0b13004bac15d` |
| Head / 分析提交 | `0920708bf7ea985cf99ebcf5b53b6535aa06ed80` |
| 模型 | `e4613bed-9114-4a6d-bd05-ff1ba303e9da` |
| 权重 SHA-256 | `1281770e5e2a381066279614374dbf4503efaa0f4643656608f89fb2421fc6b6` |
| 输入 | `fixed-pr-git`、`kamei14-git-v2` |
| 提交分 | `0.1026075852283467` |

快照含 Java 生产代码、Java 测试和 XML。提交级模型以同一份固定 Git 输入评分。JITLine 的 Java 行证据单独展示，未覆盖的语言或位置保留各自状态。后端回归在本地真实 Git 历史上包含插行、改写和重命名，无法继续定位的结果保留分析时的路径、侧和行号。自动与手动的快照去重、新 base/head、旧运行隔离和终态重试由独立的 PR 队列与审查测试覆盖。

## VS Code 扩展宿主

| 实际入口 | Git HEAD | 结果 |
| --- | --- | --- |
| 隔离仓库实际提交，触发「提交后检查」 | `eaeeaa0264c117dbfe4780b06519ed33b00751b4` | 收到与 HEAD 一致的报告，使用上述个人逻辑回归，查看 `occlusion-mean-v1`，定位一条规则证据至第 4 行 |
| 在对应 Git checkout 导入已保存的 [Commons Lang #1892](https://github.com/apache/commons-lang/pull/1892) 报告 | `9909a120c3fd8414f58c326c38e6c6bd384356bd` | 报告含 96 个已映射模型候选，使用 JITLine `c42dbe8e-b0a7-5004-85cf-871880ce275e`，准确定位 `src/main/java/org/apache/commons/lang3/SerializationUtils.java:247` |

两个宿主验收中，未保存编辑均立即清除诊断并阻止按旧报告定位。第一条通过扩展的既有离线提交命令，第二条消费服务已保存并经 CLI 导出的版本化报告。

历史报告重启、模型停用及权重改动时的回读见 [JITLine 验收](../add-jitline-live-review/README.md)。上表的第二个公开 PR 由实施者发起验收，真实团队成员自行选 PR 的测试需要已授权站点。
