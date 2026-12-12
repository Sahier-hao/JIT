# 概率校准验证证据

对应变更：`add-model-probability-calibration`。本轮使用隔离目录库、隔离产物根、独立端口与合成测试账户，不读取或修改正式数据库、正式账号、正式服务或主工作树。

## 环境与固定来源

- 父模型：`决策树 · kamei14-git-v2`，模型 id `7fb1252c-ab1f-42ed-a501-98690a0a1a04`，来自仓库内置 `jit-current-v2-models-v1.zip`（决策树运行），数据版本 `jit-current-v2-pooled-2022-01-01_2024-12-25`。
- 数据集：`backend/data/datasets/jit-current-v2-pooled/jit-current-v2-pooled-2022-01-01_2024-12-25.json`，纳入 9041 条、正例 3056 条。
- 冻结分区：训练 6327 条 / 2122 正例，验证 1356 条 / 463 正例，测试 1358 条 / 471 正例。
- 分区成员摘要 `4147c2233df307f9a5e9fcb80ab68a14bf07b0ce41739edaab2fa627ade4d692`；派生模型沿用同一成员摘要。
- 父运行 `manifest.json` SHA-256、`split.json` SHA-256、`test-input.json` SHA-256 与派生模型身份见 [calibration-report.json](calibration-report.json)。
- 隔离服务：后端 `127.0.0.1:18920`，前端 `127.0.0.1:18921`；用户为隔离库内合成账户。

## 选型与测试报告

只在验证分区拟合两种校准器；测试分区只用于下列报告：

| 校准器 | 验证 Brier | 验证 log loss | 状态 |
| --- | ---: | ---: | --- |
| Platt / sigmoid | 0.1853 | 0.5710 | 严格单调 |
| isotonic 保序回归 · 已选择 | 0.1766 | 0.5304 | 可能并列 |

固定规则：验证集 Brier（保留 12 位小数）较小者优先；相同则比较验证集 log loss；仍相同选 Platt。测试分区未参与拟合、阈值或选择。

| 测试指标（1358 条 / 471 正例） | 校准前 | 校准后 |
| --- | ---: | ---: |
| Brier | 0.1924 | 0.1874 |
| Log loss | 0.7537 | 0.6001 |
| ECE（十等宽桶） | 6.69% | 3.36% |
| AP | 0.5997 | 0.5866 |
| Popt | 0.8834 | 0.9023 |
| Recall 20% LOC | 0.0828 | 0.0849 |

isotonic 产生 14 个并列组、1348 条记录进入并列、最大组 322 条。AP 下降与 Popt 上升都如实保留，不声称校准改善排序。完整十桶与可靠性数据见 [calibration-report.json](calibration-report.json)。

## 界面证据

1. [01-calibration-dialog.png](01-calibration-dialog.png)：用户模型详情的校准入口，显示验证 1356 条 / 463 正例与测试 1358 条 / 471 正例。
2. [02-calibrated-model.png](02-calibrated-model.png)：校准成功后的派生模型，标注「校准后概率」、父模型、方法与校准器哈希。
3. [03-reliability-card.png](03-reliability-card.png)：模型卡中的候选比较、可靠性曲线、等价十桶表和前后指标。
4. [04-project-calibrated-probability.png](04-project-calibrated-probability.png)：用派生模型完成分支分析，分布标题、阈值说明与优先列表均标注「校准后概率」。本机绝对仓库路径已在截图中遮盖。
5. [05-admin-calibration-entry.png](05-admin-calibration-entry.png)：管理员模型详情的「概率校准」入口，沿用管理员会话边界。

## 父模型与历史分数不变

用一个未校准父模型（梯度提升，`72a0b0a5-68ad-488b-a397-9307e9c9e97e`）创建分支分析，记录已保存提交分数摘要，再校准该父模型并重新读取同一条分析：

- 校准前分数摘要 SHA-256：`498360cd0d529d9122a82b4d68afa5b5e1f8f07bca704f2e81cbbf56b7d8ca43`
- 校准后分数摘要 SHA-256：`498360cd0d529d9122a82b4d68afa5b5e1f8f07bca704f2e81cbbf56b7d8ca43`
- 父模型产物目录内容摘要校准前后均为 `6249816243528393bc7f04761c88a3ff4f0bc9e209df06ed3542547f0055037e`。
- 详细记录见 [history-unchanged.json](history-unchanged.json)。

说明：该父模型的测试集 Brier 0.1839 → 0.1869、ECE 5.23% → 5.88%，即校准未改善测试表现；本条只用于证明历史结果与父模型未被改写，不作为校准效果正例。

## 验证命令与真实结果

```text
python -m pytest backend/tests/test_model_calibration.py backend/tests/test_catalog_api.py \
  backend/tests/test_catalog_storage.py backend/tests/test_analysis_scope.py \
  backend/tests/test_openapi.py backend/tests/test_openapi_operation_inventory.py \
  --basetemp=<temp>/pytest-jit-all -q
87 passed, 1 skipped

python backend/scripts/integration_delivery.py run-cases \
  --operation-id calibrateModel --operation-id calibrateUserModel \
  --output <temp>/calibration-cases.jsonl
cases 12, passed 12, failed 0
```

后端全量：1400 passed、1 skipped、3 failed。失败定位后，语义迁移用例已适配新增迁移并复跑通过；`test_local_frozen_runs_still_verify_and_reproduce` 因手工生成的 `artifacts/baseline` 缺少配套 reproduction 而跳过，已删除该手工产物；`test_author_cli_catalog_and_prepare_are_wired` 仍因本机缺少作者复现材料失败，属既有环境条件，与本变更无关。

后端关键用例覆盖：验证集拟合与固定 tie-break、非正斜率拒绝、十桶 ECE、低样本原因、isotonic 并列与排序指标、父产物逐字节不变、派生模型加载、链式校准拒绝、缺失/篡改父模型、用户所有者校验、跨账户 403、管理员 401/201/200、重复请求 200 复用、派生模型不成为默认。

前端：`npm run typecheck`、`npm run lint` 通过；`npm test` 为 **101 个文件 / 793 项通过**；受影响组件定向测试另行覆盖校准入口、模型卡曲线/表格、分析文案与模型选择标识。

## 边界

- 测试分区只用于报告；没有按测试集重新选择校准器或阈值。
- 0.25 / 0.10 仍是审查优先档，不是确诊概率。
- 派生模型不自动成为默认模型，不继承父模型的发布资格或人工批准。
- 证据不含凭据、数据库行、模型权重、私有仓库数据或本机绝对路径。
