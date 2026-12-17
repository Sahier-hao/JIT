# 性能缺陷记录（初稿，待人工复核）

> 来源标注：`[AI生成]`。复现步骤与截图需组员人工确认；本文件不声称已关闭。

## PERF-DEF-01：并发升高后单条预测吞吐反降，尾延迟超过 5 秒

- **标题**：单条预测在 10→20 并发时吞吐从约 7 RPS 降到约 2.5 RPS，P95 从约 1.8 秒升到约 6 秒
- **严重级别**：严重（影响多用户同时使用；单用户不受影响）
- **发现用例**：`S-PERF-STRESS-01`、`S-PERF-LOAD-02`
- **复现条件**：隔离服务单 worker；10/20 个并发用户，70% 单条预测 + 30% 读；固定 1,853 行数据；模型 `逻辑回归 · 六字段`（`logistic-regression-l2-v1`，openstack-six-v1）
- **复现步骤**：
  1. 按 `README.md` 启动隔离后端与 `provision.py`。
  2. `python run_load.py --label repro-10 --users 10 --spawn-rate 5 --duration 2m`
  3. `python run_load.py --label repro-20 --users 20 --spawn-rate 20 --duration 2m`
  4. 对比 `results/repro-*/metrics.json` 的 `throughputRps` 与 `singleP95Ms`。
- **预期结果**：并发增加时吞吐不下降或至少保持，P95 不因并发增加而线性恶化。
- **实际结果**：10 并发约 7–8 RPS、P95 约 1.4–1.9 秒；20 并发约 2.5 RPS、P95 约 6 秒（见 `results/pilot-*`、`results/stress-*`）。
- **证据**：`results/pilot-10/metrics.json`、`results/pilot-20b/metrics.json`、`results/stress/summary.json`；服务端剖析显示每次预测会重复执行 `threadpoolctl` 库扫描（约 6.6 ms/次 × 21 次/请求）与特征/基线查询。
- **初步原因**：`predict_risks` 每次调用创建线程池控制器并扫描已加载库；解释路径对每个字段再次调用预测；单 worker 下 CPU 与 GIL 竞争放大。建议缓存线程池控制器、复用已加载模型/基线、对解释做批量推理或限制并发。属实现优化建议，未在本轮修改产品代码。
- **状态**：已修复（2026-12-09 本机实测；组员复核仍待完成）
- **修复验证**：`docs/evidence/fix-nfr01-single-prediction-latency/`。10/20 并发 9.10/16.31 req/s（20/10=1.792），两侧错误率 0；9 个模型 180 条输入分数最大绝对误差 1.11e-16（双精度噪声）。2026-12-17 核验主目录未跟踪 `after2-load-10/20` 原始结果与已提交证据一致（1088/1949 请求、9.10/16.31 req/s、P95 220/500 ms、错误 0），见 `docs/evidence/optimize-mobile-lcp-performance/performance-followup/verification.json`。
- **来源**：`[AI生成]`（断言与复现需人工复核，截图待人工采集）

## PERF-DEF-02：kamei14-git-v2 单条预测每次重算训练分区基线，P95 约 4.5 秒

- **标题**：v2 模型单条 JSON 预测每次执行训练分区特征均值查询，单次约 5.6 秒，导致 P95 超过 2 秒目标
- **严重级别**：严重（影响 8 个 v2 可用模型的单条预测与批量解释；openstack 模型不受影响）
- **发现用例**：`NFR01-M-01～17`、`NFR01-E-01`
- **复现条件**：隔离服务；`kamei14-git-v2` 模型；`source.kind=manual` 合法 14 字段；数据集版本 `jit-current-v2-pooled-2022-01-01_2024-12-25` 已导入
- **复现步骤**：
  1. 启动隔离环境并 `provision.py`。
  2. `python nfr01_models.py --samples 20 --models kamei14-git-v2 --label models-v2`
  3. 观察 `models-v2.json` 的 P95 与 `test-input.json` 合法输入下的单次响应。
  4. 进程内剖析 `UserPredictionService.create_single_manual`，查看 `feature_means` 占比。
- **预期结果**：预热后单条 JSON P95 ≤2,000 ms。
- **实际结果**：20 次/模型 P95 4,652–5,625 ms；冷启动 3,580–11,717 ms。独立测量当前分块 `feature_means` 约 2,176 ms；改为一次聚合查询约 192 ms，加覆盖索引后分块查询约 787 ms。
- **证据**：`results/nfr01/models-v2.json`、`results/nfr01/requests-models-v2.jsonl`、`results/nfr01/feature-means-profile.json`、`reports/analysis.md` 5.1。
- **初步原因**：解释路径每个请求都读取模型 `split.json` 的 6,327 个训练 ID，并按 500 个 ID 分 13 次扫描 `feature_record`；`feature_record` 缺少 `(dataset_version, field, commit_id)` 覆盖索引，查询退化为重复扫描。openstack 六字段/1.2 万行时仍可接受，v2 十四字段/9 千行时放大到数秒。
- **建议**：模型登记或数据导入时预计算并保存训练分区基线；或为 `feature_record` 增加覆盖索引并把分块聚合改为一次 JOIN/临时表；至少按请求缓存基线（键为模型、数据版本、分区成员 SHA）。
- **状态**：已修复（2026-12-09 本机实测；组员复核仍待完成）
- **修复验证**：`docs/evidence/fix-nfr01-single-prediction-latency/`。v2 八模型各 200 次 P95 103.57–422.88 ms，全部 ≤2,000 ms；迁移 051 增加训练分区与按提交读取索引；180 条输入分数最大绝对误差 1.11e-16（双精度噪声）。2026-12-17 核验主目录未跟踪 `models-v2-full-after.json` 与已提交 `nfr01-models-before-after.json` 逐模型一致（8 个模型、每模型 200 次、失败 0），见 `docs/evidence/optimize-mobile-lcp-performance/performance-followup/verification.json`。
- **来源**：`[AI生成]`（断言与复现需人工复核，截图待人工采集）

## 待补充

- 若 `burst.py` 发现同文件导入任务未复用、重复版本或失败，按同一格式追加。
- 若前端 Lighthouse 出现 LCP>2.5s / CLS>0.1，记录为优化项并附具体资源。
