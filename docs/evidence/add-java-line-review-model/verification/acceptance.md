# Java 行级研究模型验收记录

## 范围

- 变更：`2026-12-01-add-java-line-review-model`
- 分支：`feat/java-line-review-model`
- 隔离数据库：`D:/tmp/jit-acceptance.sqlite3`（从本机 `backend/storage/catalog.sqlite3` 用 SQLite backup 生成，原库未被修改）
- 隔离恢复库：`D:/tmp/jit-restore.sqlite3`
- 后端：`http://127.0.0.1:8010`（隔离库，`-X utf8`）
- 前端：`http://127.0.0.1:4173`（`vite preview`，代理到 8010）
- 真实 PR：`https://github.com/apache/commons-lang/pull/1901`
- 快照：`d0d28b63-dad9-57b4-bed4-8b3924664c6b`
- base：`102eeb6425493777fedd5a7176c8369f82885bf8`
- head：`d1e4dce2d3ca33594c7e11fadc290d8bc33501ff`

## 提交级分析与解释

- 模型：`cbc89403-33a8-4643-90ab-40f9938e2dcd`（逻辑回归 · kamei14-git-v2）
- 运行：`f05758f1-1405-49e1-9266-a3808aae7d1d`
- 同步：`491baa3f-1f2a-4dce-91b8-79c57e47f7e0`
- 结果：`completed`，该提交风险 `0.6353987455404834`，覆盖 `1/1`
- 解释：`occlusion-mean-v1`，`explanationStatus=supported`，`modelSha256=24a99953805d7196b424dd0159c949976a282827073ec766b354e102fbe7345b`，Top 特征 `lt/la/entropy`，中文摘要与稳定性 `stable`
- 页面：`模型分数 1/1 有分数 · 最高 0.635`；截图 `browser-commit-score.png`

首次分析在 fork 仓库完整克隆时触发 `SYNC_TIMEOUT`；本机为验收预先拉取 PR head 与 base 到隔离缓存，并修正浅克隆边界后重试成功。该缓存修复只用于本机验收，不改变产品代码。

## 行级研究排序

- 模型：`line-model-java-v1`，产物 `backend/research/line-model-java-v1.json`
- 产物 SHA-256：`3fe3844ce9762926d8174c342d773f8c8f4dd5cdc9916ddba4a6b92113b459e7`
- 文件：`src/main/java/org/apache/commons/lang3/unit/DataSize.java`
- 结果：`supported`，`Java · 164 个新增或修改行参与排序 · 文本来自固定 patch · 行号为 Git 目标侧行号`
- 第 1 位：Git 行 113，研究分 0.95，贡献 `lineLength +3.125`、`compare +1.496`
- 点击「在代码中定位」后，Diff 滚动到目标侧第 113 行
- 页面截图：`browser-line-model-identity.png`、`browser-line-panel.png`

## 覆盖与失败状态

| 文件 | 结果 | 页面/接口表现 |
| --- | --- | --- |
| `DataSize.java` | `supported` | 164 行排序、Git 行号、模型身份与贡献 |
| `src/changes/changes.xml` | `unsupported-language` | “当前文件语言不在行级研究模型覆盖范围，只覆盖 Java、JavaScript、TypeScript”，不显示补造行 |
| `src/test/java/.../DataSizeTest.java` | `generated-or-skipped-path` | 测试路径不进入行级候选，提交分和 Diff 仍可用 |
| 删除或 `side=base` | 明确拒绝 | `INPUT_INVALID`，不读取基准侧行级证据 |

## 回退与隔离演练

1. 行级产物缺失：临时重命名 `backend/research/line-model-java-v1.json`，`line-evidence` 返回 `model-unavailable` / `LINE_PREVIEW_UNAVAILABLE`，候选行 0；同一快照的提交分 `0.635` 仍可读。恢复文件后行级证据恢复。
2. 模型停用：`PATCH /api/v1/models/cbc89403.../policy {"enabled":false}` 后，历史分析仍返回 `completed` 与 `0.635`；新分析返回 409 `MODEL_DISABLED`。重新启用后新分析可用。
3. 数据库恢复：对隔离库执行 SQLite backup 生成 `D:/tmp/jit-restore.sqlite3`，`PRAGMA integrity_check=ok`；在 8011 端口启动恢复库后，快照、提交分 `0.635` 和行级 164 行仍可读。
4. 服务重启：停止并重启 8010 后，同一快照的行级证据仍返回 `line-model-java-v1`、164 行，提交分仍为 `0.635`。
5. 旧结果：提交分与解释绑定原分析模型和运行；行级证据不写入历史分析，不改变提交分、默认模型或合并状态。

## 验证命令与结果

后端定向：

```powershell
cd backend
./.venv/Scripts/python.exe -m pytest tests/test_line_preview.py tests/test_line_shadow.py tests/test_line_patch.py tests/test_line_train.py tests/test_commit_line_evidence.py tests/test_pr_review.py tests/test_openapi.py tests/test_multilang_compare.py tests/test_author_line_scoring.py tests/test_author_repro.py -q --basetemp=D:/tmp/pytest-jit-evidence
```

结果：115 passed，exit 0；日志 `backend-tests.log`。

后端全量：

```powershell
./.venv/Scripts/python.exe -m pytest -q --basetemp=D:/tmp/pytest-jit-full
```

结果：1,214 passed、6 failed、2 errors。6 个失败在干净 `main`（7f36d68）工作树原样复现：`test_multi_project.py` 4 项与 `test_sprint2_unit_core.py` 2 项；2 个 `test_end_to_end.py` 错误保留。日志 `backend-full.log`。

前端：

```powershell
cd frontend
npx vitest run src/features/research src/features/reviews/components/PRLineEvidence.test.tsx src/features/reviews/components/LineRiskPanel.test.tsx
npm run typecheck
npm run build
```

结果：定向测试 exit 0、类型检查 exit 0、生产构建 exit 0；日志 `frontend-tests.log`、`typecheck.log`、`build.log`。

前端全量：

```powershell
npm test
```

结果：732 passed、2 failed（`src/app/ProductWorkspace.test.tsx` 两个长用例在并行负载下超时）。单独重跑该文件 8/8 通过，判定为全量并行负载下的既有超时抖动，与本变更改动的行级组件/契约无交集。日志 `frontend-full.log`。

## 未完成项

- 没有可用的独立测试环境授权，未部署到远端测试站点；本记录是隔离数据库上的本地生产构建验收。
- 没有向真实 PR 推送新 head，因此“新增提交后旧结果仍对应旧快照”由既有自动化测试覆盖，未在本轮浏览器中现场制造新 head。
- JITLine/JIT-Smart/JIT-Fine 的作者 50 epoch 协议仍受 CPU/CodeBERT 环境阻塞；本变更不把它们作为首发模型。
- LLP-07 未通过：Java 只有一个已观察仓库，不能宣称跨项目定位收益。
