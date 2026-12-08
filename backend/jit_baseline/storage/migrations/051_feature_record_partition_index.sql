-- 训练分区基线按数据集版本、字段和提交过滤；覆盖索引避免每个字段都扫描整张特征表。
CREATE INDEX IF NOT EXISTS feature_record_partition
ON feature_record(dataset_version, field, commit_id);

-- 单条/单批预测按提交读取全部字段；缺少该索引时每次请求扫描整个版本的宽表。
CREATE INDEX IF NOT EXISTS feature_record_commit
ON feature_record(dataset_version, commit_id, field);
