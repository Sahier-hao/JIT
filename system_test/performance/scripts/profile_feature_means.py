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

FIELDS = ("ns", "nd", "nf", "entropy", "la", "ld", "lt", "fix", "ndev",
          "age", "nuc", "exp", "rexp", "sexp")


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


def one_query(connection: sqlite3.Connection, version: str, ids: list[str]) -> None:
    placeholders = ",".join("?" for _ in FIELDS)
    id_placeholders = ",".join("?" for _ in ids)
    connection.execute(
        f"SELECT field, SUM(CAST(value_json AS REAL)) AS total, COUNT(*) AS n "
        f"FROM feature_record WHERE dataset_version=? AND field IN ({placeholders}) "
        f"AND commit_id IN ({id_placeholders}) GROUP BY field",
        (version, *FIELDS, *ids),
    ).fetchall()


def timed(label: str, function, *args) -> dict:
    started = time.perf_counter()
    function(*args)
    return {"label": label, "elapsedMs": round((time.perf_counter() - started) * 1000, 2)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    split = json.loads((options.artifact / "split.json").read_text(encoding="utf-8"))
    ids = list(dict.fromkeys(split["partitions"]["train"]["ids"]))
    copy = options.database.with_name("counterfactual.sqlite3")
    shutil.copy2(options.database, copy)
    results = {"version": options.version, "trainIds": len(ids), "fields": len(FIELDS)}
    connection = sqlite3.connect(copy)
    try:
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
        connection.close()
        copy.unlink(missing_ok=True)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
