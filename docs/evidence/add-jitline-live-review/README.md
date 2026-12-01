# JITLine Java PR 试用验收

## 固定离线对照

重建的 256 行 LIME 背景与词表来自 JIT-Fine 固定 Java 训练集。核对首个原离线解释样本 `1f73722ffb375010e74eaa5b99004ad88df93bf6`，提交分为 0.5733333333333334。22 行的行分和 50 个词元贡献均与原输出一致，最大绝对差为 0。

## Apache Commons Lang #1892

- fork 为空 Git 缓存启动，运行 `1a6678ff-917a-4685-93e5-a5bde438b4a7` 在 201.14 秒内完成。快照 `194578a2-8301-5602-87ed-a6f48ef4f152`，base `1880038ce9bf866663d602870d59eb98ed15dab9`，head `9909a120c3fd8414f58c326c38e6c6bd384356bd`。
- JITLine 登记模型 ID `c42dbe8e-b0a7-5004-85cf-871880ce275e`，权重 SHA-256 `b24ffbddf0f560be64c66676638c9635c187c45d24e2297ed8787935cd9194af`，清单 SHA-256 `d351e43f730a2fecb42a77f3500afcd7528e1b89e39d00092395a2625d25b704`。
- PR 有 3 次提交。生产 Java 提交 `4639a959443d74e9d8f797595280d5dfb124394c` 得分 0.36333333333333334。另两次提交仅改了测试文件与 XML，记录为未覆盖。`SerializationUtils.java` 的 96 条新增行可映射到快照目标，前排第 247 行与固定源码核对一致。线上使用平台 Git 历史特征口径。
- 两个隔离账户验证未共享模型返回 `MODEL_FORBIDDEN`。共享后重复发起复用同一运行。停用模型、SQLite backup 后从副本启动服务，原证据逐字段一致，读取耗时 0.048 秒。
- 本地生产构建在 Edge 中验证第 247 行高亮真实 `deserialize` 方法声明、加入审查记录、刷新后仍保留、第二个账户无法读到第一份浏览器草稿。
- 从副本用 `pr-check-export` 和 `pr-check-report` 生成原快照的 CLI 报告，输出模型权重摘要以及第 247 行 LIME 排序。

记录见 [API 验收](api-verification.json) 和 [浏览器断言](browser-verification.json)。

## 旧预览与失败恢复

- 公开 PR `apache/commons-lang#1901` 快照 `d0d28b63-dad9-57b4-bed4-8b3924664c6b`。旧行级入口仍加载 `line-model-java-v1`，`DataSize.java` 有 164 条可排序行。
- 修改权重副本一个字节后启用返回 `INTEGRITY_ERROR`。原 #1892 结果仍按已保存的权重摘要和行号打开。
- Git 直连两次无成功记录，其中旧版出现 `SYNC_TIMEOUT`，加入单次传输时限后的直连返回 Git 超时。成功运行使用本机 Git 代理和 API 直连。该实验支持这条公开 fork 的冷启动，其他网络环境与超大型仓库需单独核对。

## 重跑

模型准备与登记见 [运维与升级](../../运维与升级.md)。API 验收命令从仓库根运行，`--work` 使用新目录，`--artifact-root` 指向已准备模型根。

```powershell
$env:PYTHONPATH = 'backend'
backend/.venv/Scripts/python.exe backend/scripts/verify_jitline_pr_trial.py `
  --url https://github.com/apache/commons-lang/pull/1892 `
  --work .cache/jit-upgrade/recheck --artifact-root .cache/jit-upgrade/artifacts `
  --manifest-sha256 d351e43f730a2fecb42a77f3500afcd7528e1b89e39d00092395a2625d25b704
```

现有模型策略与 OpenAPI 回归 40 项，固定 PR 与后台任务 85 项，作者复现、旧预览、CLI 和用户预测 40 项，固定 Git 输入 2 项通过。前端四个受影响组件共 21 项通过，生产构建和 OpenAPI 生成类型核对通过。模型策略测试在 Windows 有既有子进程 GBK 解码警告，构建报告已有大包警告。

该验收覆盖试用执行、位置和历史一致性。MRQ、LLP-07 与独立仓库效果需要后续评价。
