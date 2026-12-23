# ============================================================================
# 【中文导读】训练分区特征基线查询的性能剖析（PERF-DEF-02 缺陷诊断脚本）
# ----------------------------------------------------------------------------
# 用途：
#   独立复现并诊断 current-v2 模型解释基线查询慢的根因，不修改服务代码：
#   在数据库副本上对比三种查询方式的耗时（按训练分区全部 commit id 聚合 14 个特征）：
#     1) currentChunked：当前实现，500 个 commit id 一块分批查询；
#     2) singleQuery：把所有训练 id 一次性放进 IN 子句的单条聚合查询；
#     3) indexedChunked：在副本上新建覆盖索引 (dataset_version, field, commit_id)
#        后，再次执行同样的分块查询，验证索引能否消除主要耗时。
#   为不污染被测库，先把数据库复制为同目录的 counterfactual.sqlite3，测完删除副本。
#
# 所属环节：
#   服务端性能测试的缺陷分析辅助脚本，用于解释 NFR-01 current-v2 模型为何只做
#   20 样本缩减协议（见 combine_nfr.py 与 PERF-DEF-02）。
#
# 依赖库：
#   Python 标准库（sqlite3 / json / shutil）。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/profile_feature_means.py \
#     --database <TMP>/jit-perf-env/catalog.sqlite3 \
#     --artifact <TMP>/jit-perf-env/artifacts/jit-current-v2-pooled-decision-tree-v1 \
#     --version jit-current-v2-pooled-2022-01-01_2024-12-25 \
#     --output system_test/performance/results/nfr01/feature-means-profile.json
#
# 输出物：
#   --output 指定的 JSON（含三种查询方式的耗时、训练 id 数与特征数）。
# ============================================================================
"""Measure the cost of the training-partition feature baseline query.

This isolates the dominant cost behind PERF-DEF-02 without changing the service:
  1. current implementation: 500-ID chunks over the v2 training partition
  2. one aggregate query with all training IDs
  3. the same chunked query after adding (dataset_version, field, commit_id)

Run against a copy so the measured catalog is not modified:

    backend/.venv/Scripts/python.exe profile_feature_means.py \
        --database D:/tmp/jit-perf-env/catalog.sqlite3 \
        --artifact D:/tmp/jit-perf-env/artifacts/jit-current-v2-pooled-decision-tree-v1 \
        --version jit-current-v2-pooled-2022-01-01_2024-12-25 \
        --output system_test/performance/results/nfr01/feature-means-profile.json
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import time
from pathlib import Path

# current-v2 模型使用的 14 个特征字段名（与特征基线查询的 IN 列表一致）。
FIELDS = ("ns", "nd", "nf", "entropy", "la", "ld", "lt", "fix", "ndev",
          "age", "nuc", "exp", "rexp", "sexp")


# 方式 1/3 共用：把训练 id 每 500 个分一块，逐块执行
# “按字段分组求特征值总和与条数”的聚合查询；参数全部用占位符绑定，无 SQL 注入风险。
def chunked_query(connection: sqlite3.Connection, version: str, ids: list[str]) -> None:
    placeholders = ",".join("?" for _ in FIELDS)
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        id_placeholders = ",".join("?" for _ in chunk)
        connection.execute(
            f"SELECT field, SUM(CAST(value_json AS REAL)) AS total, COUNT(*) AS n "
            f"FROM feature_record WHERE dataset_version=? AND field IN ({placeholders}) "
            f"AND commit_id IN ({id_placeholders}) GROUP BY field",
            (version, *FIELDS, *chunk),
        ).fetchall()


# 方式 2：把所有训练 id 放进一个超长 IN 子句，一次聚合查询完成。
def one_query(connection: sqlite3.Connection, version: str, ids: list[str]) -> None:
    placeholders = ",".join("?" for _ in FIELDS)
    id_placeholders = ",".join("?" for _ in ids)
    connection.execute(
        f"SELECT field, SUM(CAST(value_json AS REAL)) AS total, COUNT(*) AS n "
        f"FROM feature_record WHERE dataset_version=? AND field IN ({placeholders}) "
        f"AND commit_id IN ({id_placeholders}) GROUP BY field",
        (version, *FIELDS, *ids),
    ).fetchall()


# 计时辅助：执行一次 function(*args)，返回带标签与毫秒耗时的字典。
def timed(label: str, function, *args) -> dict:
    started = time.perf_counter()
    function(*args)
    return {"label": label, "elapsedMs": round((time.perf_counter() - started) * 1000, 2)}


def main() -> None:
    # 参数：--database 隔离环境库；--artifact 目标模型产物目录（读 split.json）；
    # --version 数据集版本号；--output 输出 JSON 路径。
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    # 从模型产物的 split.json 读取训练分区 commit id，并保序去重。
    split = json.loads((options.artifact / "split.json").read_text(encoding="utf-8"))
    ids = list(dict.fromkeys(split["partitions"]["train"]["ids"]))
    # 在副本上试验（最后还会建索引），避免改动被测数据库。
    copy = options.database.with_name("counterfactual.sqlite3")
    shutil.copy2(options.database, copy)
    results = {"version": options.version, "trainIds": len(ids), "fields": len(FIELDS)}
    connection = sqlite3.connect(copy)
    try:
        # 依次测量当前分块实现、一次性聚合查询、建覆盖索引后的分块实现。
        results["currentChunked"] = timed("current 500-ID chunks", chunked_query,
                                          connection, options.version, ids)
        results["singleQuery"] = timed("single aggregate query", one_query,
                                       connection, options.version, ids)
        connection.execute("CREATE INDEX probe_feature_commit ON feature_record"
                           "(dataset_version, field, commit_id)")
        connection.commit()
        results["indexedChunked"] = timed("chunked after covering index", chunked_query,
                                          connection, options.version, ids)
    finally:
        # 无论成功失败都关闭连接并删除临时副本。
        connection.close()
        copy.unlink(missing_ok=True)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
