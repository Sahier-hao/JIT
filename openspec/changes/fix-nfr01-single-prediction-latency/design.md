## Context

Sprint 3 性能证据（`docs/evidence/sprint3-performance-20261208/performance/`）记录了三个直接原因：

- 8 个 `kamei14-git-v2` 模型每次单条预测都会读取模型 `split.json` 的训练成员，并按 500 个 ID 分块扫描 `feature_record` 计算 14 个字段均值；`feature_record` 只有 `(dataset_version, field)` 索引，分块查询退化为重复扫描。
- `feature_record` 读取单个提交的全部字段时也扫描整个数据集版本，单次请求约 20 ms，随数据集规模增长。
- `predict_risks` 每次调用都会创建 `threadpool_limits` 控制器并扫描已加载库，约 6.6 ms × 21 次/请求；单 worker 下并发放大 CPU 与 GIL 竞争。

修复前实测：v2 模型 20 次/模型 P95 4,652–5,625 ms；10 并发约 8 req/s，20 并发约 2.5 req/s。目标是在预热后把单条 JSON P95 降到 2,000 ms 以内，并让 20 并发吞吐不低于 10 并发。

## Goals / Non-Goals

**Goals:**

- 让单条预测的训练分区基线只计算一次，并在产物、切分或数据版本变化时失效。
- 让单条特征读取只访问请求涉及的提交。
- 让线程池限制和模型产物校验不在请求路径上重复执行。
- 保持模型、输入与分数逐条一致，不改变解释方法或产品口径。

**Non-Goals:**

- 不改变任何模型产物、默认模型、模型选择或历史结果。
- 不引入新的缓存服务、外部依赖或后台预计算任务。
- 不为预测结果引入请求级缓存，重复请求仍创建独立批次。
- 不调整 SQLite 之外的部署拓扑或 worker 数量。

## Decisions

### 1. 前向迁移增加两个索引

迁移 `051_feature_record_partition_index.sql` 增加：

- `feature_record_partition(dataset_version, field, commit_id)`：训练分区基线按字段和提交过滤时的覆盖索引。
- `feature_record_commit(dataset_version, commit_id, field)`：单条/单批预测按提交读取全部字段的索引。

第二个索引不属于原始缺陷描述，但没有它时 `_features` 仍会扫描整个版本的宽表；两个索引都由同一次前向迁移创建，已有数据不变。

### 2. 进程内基线缓存

`FeatureBaselineCache` 以 `(modelId, artifactSha256, datasetVersion, memberSha256, names)` 为键，缓存字段均值、训练成员哈希、训练分区大小和训练 ID。`split.json` 的修改时间与大小参与训练 ID 缓存键，产物哈希参与基线键；任一变化都会重新计算。缓存有界（32 项）并按模型、版本分开。

训练分区不可用时继续调用原有的整版均值逻辑，保持修复前 `baselineSource=mixed/zero` 的降级口径；不把查询失败伪装成合法基线。

### 3. 特征读取按提交过滤

`CatalogStorage._features` 改为 `dataset_version=? AND commit_id IN (...)` 分块查询，使用 `feature_record_commit` 索引；返回值、字段解析和缺失字段行为保持不变。

### 4. 进程级线程限制

新增 `ml/native_threads.py`，在 `ml.model` 导入时创建一次 `threadpool_limits(limits=1)`，在 `ml.deep` 导入 PyTorch 后再扩展一次；限制器对象保留到进程结束。`predict_risks` 和训练不再在每次调用中创建限制器，数值计算本身不变。

### 5. 产物校验复用

`ModelCatalog` 按 `(目录, manifestSha256, full)` 记录已校验文件的 `(mtime_ns, size)` 指纹；指纹一致时跳过重复哈希，文件被改写后指纹变化并重新校验。manifest 哈希和文件哈希仍是不一致时的最终判据，篡改不会被静默接受。

### 6. 合并模型策略读取

模型加载所需的启停、默认与共享状态并入 `_row` 的单次查询，减少每请求的 SQLite 连接数；策略变更仍在每次加载时读取当前值。

## Migration Plan

1. 部署前由现有 `CatalogStorage.initialize()` 保留旧库副本。
2. `catalog-init` 应用 051 迁移，创建两个索引；迁移只增加索引，不改写数据。
3. 回滚时停止服务并恢复迁移前副本；旧版本代码可继续读取未使用新索引的数据库。
4. 新的模型/数据版本会自然产生新的缓存键；无需清理旧缓存。

## Risks / Trade-offs

- [缓存成员或产物变化未失效] → 键包含产物哈希、数据集版本、成员哈希和 `split.json` 指纹；测试覆盖成员与产物变化。
- [进程级线程限制影响训练吞吐] → 训练原本就在 `limits=1` 下拟合；限制在进程级只执行一次，行为与修复前一致。
- [校验缓存放过篡改] → 指纹包含每个受检文件的大小与修改时间；文件改写后重新哈希，哈希不一致仍返回完整性错误。
- [索引增加数据库体积与写入成本] → 两个索引只覆盖特征表，导入为批处理；迁移不重写行数据。
- [缓存内存占用] → 基线缓存最多 32 项，训练 ID 按目录/产物/指纹复用；不缓存请求级结果。
