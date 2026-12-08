"""Combine NFR-01 model runs into one reviewable report.

The OpenStack six-field models completed the full 200-sample protocol. The
current-v2 models are recorded separately at 20 samples because each request
spends about 4.5 seconds in the training-partition baseline query; 200 samples
per model would take more than two hours and is blocked as a documented gap.

Usage:
    python combine_nfr.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "nfr01"


def load(label: str) -> dict[str, Any] | None:
    path = RESULTS / f"{label}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def main() -> None:
    openstack = load("models-openstack")
    logistic = load("models-openstack-logistic")
    v2 = load("models-v2")
    rows: list[dict[str, Any]] = []
    for source, protocol in ((openstack, "full"), (logistic, "full"), (v2, "reduced")):
        if not source:
            continue
        for row in source.get("models", []):
            rows.append({
                **row,
                "protocol": protocol,
                "protocolNote": ("200 samples" if protocol == "full"
                                 else "20 samples; 200/模型预计 >2h，受基线查询缺陷阻塞"),
            })
    rows.sort(key=lambda item: (item["schema"], item["method"], item["name"]))
    report = {
        "kind": "nfr01-models",
        "sampledAt": "2026-12-08",
        "percentileMethod": "nearest-rank",
        "thresholdMs": 2000,
        "protocol": {
            "requiredSamplesPerModel": 200,
            "openstackModels": "complete",
            "currentV2Models": "reduced: 20 samples each; blocked by PERF-DEF-02",
        },
        "models": rows,
        "summary": {
            "models": len(rows),
            "passed": sum(1 for row in rows if row.get("meetsThreshold")),
            "failed": sum(1 for row in rows if not row.get("meetsThreshold")),
            "fullProtocol": sum(1 for row in rows if row.get("protocol") == "full"),
            "reducedProtocol": sum(1 for row in rows if row.get("protocol") == "reduced"),
            "totalRequests": sum(row.get("samples", 0) + row.get("failures", 0) for row in rows),
        },
    }
    (RESULTS / "models.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (RESULTS / "models.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "modelId", "name", "method", "schema", "samples", "failures",
            "coldStartMs", "meanMs", "p50Ms", "p95Ms", "p99Ms", "maxMs",
            "thresholdMs", "meetsThreshold", "protocol", "protocolNote",
        ])
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in writer.fieldnames})
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
