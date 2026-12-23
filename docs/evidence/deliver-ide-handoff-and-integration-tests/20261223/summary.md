# 集成测试前后端联调 E2E 重跑摘要

- 候选提交：`6aa850b6eeee1f24862695051ab30fcd0b557ac4`（完整哈希见 `candidate-commit.txt`）
- 运行日期：2026-12-23（UTC+8）
- 运行环境：Windows 11、Node v24.13.0、Python 3.14.2、Playwright 1.64（`msedge` 通道）
- 候选副本：`git archive 6aa850b6` 导出到 `temp/integration-rerun/candidate`
- 依赖挂接：`candidate/frontend/node_modules` 目录联接指向主仓库 `frontend/node_modules`；后端使用主仓库 venv 的 Python，`PYTHONPATH` 指向 `candidate/backend`，已确认导入的是候选副本的 `jit_baseline`；从主仓库只读复制被忽略的 9 个模型产物目录到 `candidate/backend/artifacts/` 供隔离服务启动。未修改候选产品代码。

## 运行结果

三个项目均通过，无失败、跳过或重试。

| 项目 | Spec | 运行命令（工作目录 `<candidate>/frontend`） | 退出码 | 结果 | 进程耗时 | 用例耗时 |
|------|------|---------------------------------------------|--------|------|----------|----------|
| predictions | `e2e/prediction-workflows.spec.ts` | `node scripts/e2e.mjs predictions` | 0 | 1 passed | 208s | 11.6s |
| training-evaluation | `e2e/training-model-evaluation.spec.ts` | `node scripts/e2e.mjs training-evaluation` | 0 | 1 passed | 227s | 32.8s |
| guided-evidence | `e2e/guided-model-review-evidence.spec.ts` | `npx playwright test --config playwright.regression-pr.config.ts --project=guided-evidence` | 0 | 1 passed | 128s | 59.2s |

说明：

- `scripts/e2e.mjs` 封装 `npx playwright test --project=<name>`，并附加隔离夹具所需环境变量与专用端口：
  - predictions：`JIT_E2E_PREDICTION_MODE=1`、`JIT_FRONTEND_PORT=18825`、`JIT_SERVICE_PORT=18824`
  - training-evaluation：`JIT_E2E_TRAINING_EVALUATION_MODE=1`、`JIT_FRONTEND_PORT=18831`、`JIT_SERVICE_PORT=18830`
- guided-evidence 使用 `playwright.regression-pr.config.ts` 默认端口：API 18860、Web 18861。
- 三次运行均设置：`JIT_PYTHON=<主仓库 backend/.venv/Scripts/python.exe>`、`PYTHONPATH=<candidate>/backend`、`JIT_SYNC_ALLOW_LOCAL=1`、`TMP`/`TEMP=<tmp>`、`NO_PROXY=127.0.0.1,localhost`。
- `browser-results` 统计（Playwright JSON reporter）：
  - predictions：`expected=1, skipped=0, unexpected=0, flaky=0`，`duration=202040.203ms`
  - training-evaluation：`expected=1, skipped=0, unexpected=0, flaky=0`，`duration=223618.210ms`
  - guided-evidence：`expected=1, skipped=0, unexpected=0, flaky=0`，`duration=123892.723ms`
- 完整 stdout/stderr 日志与退出码/耗时记录保存于 `temp/integration-rerun/logs/`：`predictions.log`、`predictions.meta`、`training-evaluation.log`、`training-evaluation.meta`、`guided-evidence.log`、`guided-evidence.meta`。

## 产物清单（`out/`）

### 浏览器结果与身份记录

| 文件 | 大小（字节） | SHA-256 |
|------|--------------|---------|
| `browser-results-predictions.json` | 9976 | `6a5d49d3e42ca6613ef71626358dd04d578478a566fae2b4579a5bc61109f1c7` |
| `browser-results-training-evaluation.json` | 10038 | `8d316728d9e9d2caa3f84ba995c07b2ef386f288dcd8e6f631f69dc085f451a8` |
| `browser-results-guided.json` | 6193 | `c6d3dfe3b430afefcf1b2220634117aa4e0f8c8e559ec415ce407e2621db17e9` |
| `prediction-workflows.json` | 325 | `bdcb574d3c7f7b9ca3448d5c7fc875ac06934e00f9734f9def5a47d4ebd6b1b9` |
| `training-model-evaluation.json` | 745 | `2e5038f3af0241c8c74d777af3f76cc9887a1f4dffdd80afdb8f97863de7288f` |
| `guided-model-review-evidence.json` | 373 | `86c9991e219bac9cbbad2328957ac2c787c4eecb9a87c51be20c63d7b5c9143c` |
| `candidate-commit.txt` | 41 | `2e109f608d57e83b08157d1b07bb7066154c330052077c0d1c40103318acaad8` |

关键身份字段：

- prediction-workflows：`runId=4fa0d3f0-b5a5-4b71-b292-3e8974cc52b7`，`datasetVersion=e2e-prediction-2024-01-01_2024-01-12`，`evaluationBatchId=063b2e52-2e30-4e57-a4c8-f828a203abe0`，`evaluationModelId=6b3acfa6-1b3e-4490-8007-6a85a037d47c`，`partition=test`，`splitPreset=temporal-70-15-15`
- training-model-evaluation：`runId=ba3bca2e-61ec-446e-92b8-61af242d274f`，`datasetVersion=model-evaluation-labeled-2020-09-13_2022-03-20`，`legacyDatasetVersion=model-evaluation-legacy-2020-09-13_2022-03-20`，`experimentId=41058e97-8b40-41f4-94b9-8cf99e9e008c`，`taskId=e87ad663-f5db-4fd3-9a3c-b6283a3fc19c`，`modelId=2681e785-0b88-41c7-a2e1-ec6f3fdb8782`，`predictionBatchId=ec8adc40-2660-4a6a-b07b-cd2e87e958ea`，`legacyPredictionBatchId=bac9cd5f-8c4a-4cd6-ae27-c637164cd134`，`splitPreset=temporal-custom-65-20-15`，`splitMemberSha256=116024aba6381239f398f41701951b053d3d73a9dfe81c534a4415c48c254240`
- guided-model-review-evidence：`runId=ace39895-7a38-4948-bd16-6cc5ca6a12a6`，`projectId=672ebdd5-51ab-51a0-af51-ed3abfafeacd`，`fixedCommitId=d54909e6e259354901ffe3ab70f011613ebe65f2`，`fixedPrSnapshotId=36aec2be-2016-5c68-bb1c-40cd2626f183`，`unsupportedPrSnapshotId=130967f9-9b37-551e-a79a-e9537a18b797`，`reportVersion=jit-commit-analysis-v1`

### 截图（11 张）

| 文件 | 尺寸 | 大小（字节） | SHA-256 |
|------|------|--------------|---------|
| `screenshots/commit-line-evidence-guided-evidence.png` | 1440x900 | 179567 | `0274d178b1aa8a54815dbcc69e48acfe53a3b57b8b90acd835cd86b0d784a36c` |
| `screenshots/ide-plugin-guide-guided-evidence.png` | 1280x720 | 144190 | `3395c1a9bf475d48a48eb82d446249344d81eba52c2399c86d9013c8eb096207` |
| `screenshots/pr-line-evidence-guided-evidence.png` | 1440x900 | 147652 | `2fe60e9efcd47c6903144188d3692645915693747c3ef310d9b668a57f740496` |
| `screenshots/prediction-evaluation-1440.png` | 1440x1399 | 161192 | `351f1f2c019ca745fee5654f6778c3429c39c190b2575782f402aea536afd60a` |
| `screenshots/prediction-evaluation-390.png` | 390x1694 | 121673 | `445c0c0b1a1d952f12271a7a1c9819689e4e5c4969fafbeb13b4bd4daa0dcd92` |
| `screenshots/prediction-explanation-1440.png` | 1440x900 | 219587 | `9792ad1a57f1c2b633d9d1c7aa6c2067adf7dbc1621ad7583d8d3c8ad67483e1` |
| `screenshots/prediction-result-1440.png` | 1440x1809 | 295538 | `62c18eb1ffc6ac9b186cb2d3a38cf1682407f59ed9090fe1843c77278b0d07d0` |
| `screenshots/prediction-unlabeled-1440.png` | 1440x1054 | 195249 | `4bc35bfaadb28135a3c72e0eda91a2c539114c933a15227064c5acf93ffea6c2` |
| `screenshots/training-evaluation-1280-training-evaluation.png` | 1280x1540 | 150887 | `2d0aaa87e947b7c9a88b3718e19eff3e822dab4ad734d980358ee7fa4ca382ec` |
| `screenshots/training-evaluation-1440-training-evaluation.png` | 1440x1540 | 154165 | `ce2ca4736e20d2d454ee892903570ae86f2d803ca60377e69d3a02f0c090850a` |
| `screenshots/training-evaluation-390-training-evaluation.png` | 390x1531 | 111965 | `38042fa643440f28f1cc5969b513f192c8c2848a73b8e6e33d4fa5943b471923` |

### 网络证据（脱敏 HAR / HTTP JSONL / Manifest）

| 文件 | 记录数 | 大小（字节） | SHA-256 |
|------|--------|--------------|---------|
| `har/guided-evidence.sanitized.har` | 39 | 226599 | `64d015580ad65d213374315e5d1751b790305b7a1da5ff28d1ad5d78948b01e1` |
| `har/predictions.sanitized.har` | 63 | 411859 | `1e88e0972e5dd9bb229e7f32a19d6d5a04f8c1455aac4022e024e1644f142826` |
| `har/training-evaluation.sanitized.har` | 48 | 311151 | `ad5d8a0b2ec186742c345dc23c54c6384eb5f07c4a939c05787228800d1e62cf` |
| `http/guided-evidence.jsonl` | 39 | 18245 | `aa62d442b2da14a1dfe121e29b8b4463a31db591c0af76b7bd6c845723ea3819` |
| `http/predictions.jsonl` | 63 | 27002 | `cac6da4d2e7672a4ce27161aaf6f6d7ceb38f7187d074d7966055bf158724aee` |
| `http/training-evaluation.jsonl` | 48 | 20863 | `cee48715a421ccb392ae636f3a023e004dfe79569e2aca590fefc57db83fdbcd` |
| `network-manifest.json` | — | 2520 | `fa8eb93a6d6fb266ec5b9c70eacaa84fa3800168a3e9c468567b386d5951bc5e` |

`network-manifest.json` 记录格式 `integration-network-evidence-v1`，3 个 HAR 共 150 条请求记录，`files[].sha256` 与上表最终 HAR 文件 SHA-256 一致。

## 脱敏与安全检查

- 使用候选仓库脚本 `frontend/scripts/sanitize-network-evidence.mjs` 生成 `har/`、`http/` 与 `network-manifest.json`（先以 `stage/raw/network` 为输入、`out` 为输出运行，退出码 0，输出 `{"harFiles":3,"records":150}`）。
- 该脚本不处理宿主机绝对路径，因此在运行前额外对暂存 HAR 与 `browser-results` JSON 做了路径占位符替换：候选工作区路径替换为 `<workspace>`、仓库路径为 `<repo>`、临时目录为 `<tmp>`、Node 可执行文件路径为 `<node>`；`file:///` 路径仅保留 `<workspace>` 占位前缀。原始（含本机路径）文件只保留在 `temp/integration-rerun/stage/original/`，不属于交付目录。
- 扫描 `out/` 全部文本文件：无宿主机盘符绝对路径、无用户目录路径、无真实口令或密钥；HAR 请求/响应头中无认证或会话头，`cookies` 均为空数组，请求体/响应内容中的敏感字段已写为 `<redacted>`。
- 截图抽查（prediction-result-1440、training-evaluation-1440-training-evaluation、commit-line-evidence-guided-evidence、ide-plugin-guide-guided-evidence）显示正常渲染，未见本机路径或凭据；其余截图为同一执行产物。

## 限制与说明

- 候选提交 `6aa850b6` 的 Git 导出不包含被 `.gitignore` 忽略的 `backend/artifacts/*` 模型产物；按允许的只读数据方式从主仓库复制了 9 个模型目录到候选副本，未改动候选源码与配置。
- `out/` 为从候选 `docs/evidence/_run` 工作区复制整理后的交付副本；`browser-results-*.json` 中的 Playwright 配置绝对路径已按上述规则占位符化（`<workspace>` 等），以保证交付物不含本机绝对路径。
- 三次运行均正常结束，无失败用例、无跳过用例、无重试。
- 运行结束后确认 18824、18825、18830、18831、18860、18861 及默认 8000、4173 端口均无监听进程；仅存在系统回收中的少量 `TIME_WAIT` 连接，本次启动的服务与浏览器进程已全部退出。
- 未修改仓库被跟踪文件、`交付包/`、飞书镜像或 `temp/perf-rerun/`，未执行任何 git 写操作。
