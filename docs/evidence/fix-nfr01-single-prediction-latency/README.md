# NFR-01 单条预测延迟与并发修复证据

日期：2026-12-09。分支：`perf/fix-nfr01-baseline`。对应缺陷：`PERF-DEF-01`、`PERF-DEF-02`。

## 结论

- 8 个 `kamei14-git-v2` 模型各 200 次单条预测，预热后 P95 从 **4,651.95–5,625.23 ms** 降到 **103.57–422.88 ms**，8/8 通过 2,000 ms 目标，失败 0。
- 10/20 并发吞吐比从 **0.505**（20 并发低于 10 并发）变为 **1.792**（20 并发高于 10 并发），两侧错误率均为 0。
- 9 个模型共 180 条真实输入逐条比较修复前后分数，最大绝对误差 **1.11e-16**（双精度浮点噪声）；逐模型首条为 0。8 个 v2 模型的 14 字段缓存基线与直接查询逐字段一致。
- 目录库从版本 50 前向迁移到 51，新增两个特征索引；模型、预测和特征行数不变。

## 环境

- 隔离后端单 worker，独立临时 SQLite、模型副本、数据集登记目录和端口；未使用或停止现有开发服务。
- 固定 1,853 行公开 OpenStack 测试数据，模型来自仓库内置包；性能根目录在命令中以 `<PERF_ROOT>` 表示。
- 数据来源：`openstack-test-1853.csv` 由仓库内公开的 `backend/data/openstack` 测试分区生成；不含私有仓库数据、数据库行、模型权重或密钥。

## 单条预测（NFR-01，v2 八模型）

修复前数据来自 Sprint 3 证据的 20 次/模型；修复后为本次 200 次/模型，冷启动单列。

| 模型 | 修复前样本 | 修复前 P95 (ms) | 修复后样本 | 修复后 P95 (ms) | 修复后失败 |
|---|---:|---:|---:|---:|---:|
| 逻辑回归 · MLP · kamei14-git-v2 | 20 | 5,290.38 | 200 | 115.19 | 0 |
| 朴素贝叶斯 · kamei14-git-v2 | 20 | 5,063.64 | 200 | 103.57 | 0 |
| 梯度提升树 · kamei14-git-v2 | 20 | 4,699.97 | 200 | 119.09 | 0 |
| 深度 · FT-Transformer · kamei14-git-v2 | 20 | 5,318.16 | 200 | 132.95 | 0 |
| 深度 · Wide&Deep · kamei14-git-v2 | 20 | 5,625.23 | 200 | 117.91 | 0 |
| 深度 · 表格 ResNet · kamei14-git-v2 | 20 | 5,085.17 | 200 | 124.02 | 0 |
| 逻辑回归 · kamei14-git-v2 | 20 | 4,747.86 | 200 | 115.40 | 0 |
| 随机森林 · kamei14-git-v2 | 20 | 4,651.95 | 200 | 422.88 | 0 |

完整逐模型字段、冷启动和阈值判定见 `nfr01-models-before-after.json`。

## 10/20 并发

同一任务比例（70% 单条预测、20% 结果页、10% 历史列表）。修复前 20 并发没有保留 `run_load` 结果，使用同一负载的压力阶梯 `stress-020`（2 分钟）作为对照。

| 阶段 | 样本 | 错误 | 吞吐 (req/s) | P95 (ms) | 运行时长 | 来源 |
|---|---:|---:|---:|---:|---|---|
| 修复前 10 并发 | 4,850 | 0 | 8.09 | 590 | 10 分钟 | `load-10` |
| 修复前 20 并发 | 488 | 0 | 4.09 | 6,513.51（单条） | 2 分钟 | `stress-020` |
| 修复后 10 并发 | 1,088 | 0 | 9.10 | 220 | 2 分钟 | `run_load` |
| 修复后 20 并发 | 1,949 | 0 | 16.31 | 500 | 2 分钟 | `run_load` |

修复后 20/10 吞吐比为 1.792；单条预测接口 P95 分别为 234.5 ms（10 并发）和 524.6 ms（20 并发）。见 `load-concurrency-before-after.json`。

## 分数一致性

对 8 个 v2 模型和 `openstack-six-v1` 逻辑回归，各取修复前保存的 20 条真实输入，用当前代码重新预测并比较保存的提交级分数：

```text
models=9 comparisons=180 maxAbsDiff=1.1102230246251565e-16
```

最大误差约为双精度机器精度量级（2⁻⁵³），来自不同线程数下浮点归约顺序，不改变分数语义。逐模型首条比较的最大误差为 0.0。逐模型值、旧批次时间和新批次 ID 见 `score-equivalence.json`（首条）与 `score-equivalence-all.json`（20 条/模型）。模型 ID、运行和 schema 均未改变。

训练分区基线另做逐字段对比：8 个 v2 模型各 14 个字段，缓存基线与直接 `feature_means` 查询的最大绝对误差为 0.0，字段集合一致；见 `baseline-equivalence.json`。

## 迁移

```bash
cp <PERF_ROOT>/catalog.sqlite3 <PERF_ROOT>/catalog.before-v51.sqlite3
catalog-init --database <PERF_ROOT>/catalog.before-v51.sqlite3 \
  --artifact-root <PERF_ROOT>/artifacts --skip-bundled-models --skip-current-schema-models
```

输出与索引、计数核对见 `migration.txt`：版本 51，新增 `feature_record_partition` 与 `feature_record_commit`；迁移前后模型 17、预测批次 14,187、特征行 478,768 不变。

## 缓存键与失效

基线缓存键包含模型、产物哈希、数据集版本、数据集清单 `manifestSha256` 和训练成员哈希；数据集删除后用同名版本重建、清单哈希变化时不会命中旧基线。缓存条目淘汰时同步移除对应锁，锁数量不随已淘汰键增长。`test_dataset_version_rebuild_with_new_manifest_does_not_hit_old_baseline` 与 `test_locks_are_evicted_with_entries` 覆盖这两种情况。

## 复跑命令

```bash
# 使用隔离环境（端口 18080，单 worker）
nfr01_models.py --context <PERF_ROOT>/context.json --samples 200 \
  --models kamei14-git-v2 --label models-v2-full-after
run_load.py --label after-load-10 --users 10 --spawn-rate 5 --duration 2m \
  --context <PERF_ROOT>/context.json
run_load.py --label after-load-20 --users 20 --spawn-rate 20 --duration 2m \
  --context <PERF_ROOT>/context.json
```

分数对比脚本与基线缓存/索引测试位于 `backend/tests/test_baseline_cache.py`、`backend/tests/test_inference_performance.py` 和本次提交的验证记录。

## 测试与未解决项

- 新增基线缓存 6 项（含数据集清单失效与锁淘汰）、特征读取与产物校验 2 项、迁移索引 1 项，均通过。
- TreeSHAP：CI key 作业安装 `shap==0.54.1`；本机安装同版本后复跑 `test_multi_method_explanations.py` 8 passed，仓库 TreeSHAP 用例 1 passed。
- 全量后端测试：`1 failed, 1321 passed, 4 warnings in 1123.04s`。唯一失败为既有 SZZ 路由未纳入统一错误路径（`/api/v1/repositories/{id}/analyses/{sync}/dataset/szz`）；在干净 `origin/main`（b39adf9）的独立 worktree 上复现同一失败，确认不是本 PR 引入。
- CI #141 key 作业：`analyze` 通过、`full` 跳过；`key` 失败在 integration delivery 审计而非 pytest。干净 main worktree 上 `integration_delivery.py validate-cases --require-ready` 同样失败（缺少 `getModelLifecycle`、`uploadModelEvaluationReport`、`getUserDatasetSzzFlow`、`updateModelLifecycle` 场景），属既有审计缺口。
- 受影响测试复跑：`test_baseline_cache`、`test_inference_performance`、`test_commit_analysis`、`test_user_predictions`、`test_artifacts` 共 81 passed。
- 未通过跳过或伪造结果掩盖上述既有失败。
