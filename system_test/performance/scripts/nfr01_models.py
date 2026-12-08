"""NFR-01: 200 sequential single-JSON predictions per available model.

For every model visible to the test account, send one warm-up request (recorded
as cold start) and then 200 legal single requests with manual features. Timings
are wall-clock HTTP latencies measured by this client; percentiles use the
nearest-rank method over successful samples. The 2-second target is applied to
P95. Failures are reported, never hidden.

Features come from the frozen test input shipped with each artifact, so the
request is legal for that model's schema. The model identity in every response
must match the requested model.

Usage:
    backend/.venv/Scripts/python.exe nfr01_models.py --context D:/tmp/jit-perf-env/context.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import time
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"


def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


def artifact_directory(context: dict[str, Any], model: dict[str, Any]) -> Path:
    root = Path(context["artifactRoot"])
    method = model["method"]
    if model["schema"] == "openstack-six-v1":
        return root / ("baseline" if method == "logistic-regression-l2-v1" else method)
    return root / f"jit-current-v2-pooled-{method}"


def features_for(context: dict[str, Any], model: dict[str, Any]) -> dict[str, float]:
    path = artifact_directory(context, model) / "test-input.json"
    if not path.is_file():
        raise SystemExit(f"test input missing for {model['name']}: {path}")
    records = json.loads(path.read_text(encoding="utf-8"))["records"]
    return dict(records[0]["metrics"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--samples", type=int, default=200)
    parser.add_argument("--models", default=None, help="comma-separated modelId/name substrings")
    parser.add_argument("--label", default="models", help="output file label")
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    user = context["perUser"][0]
    client = httpx.Client(base_url=context["baseUrl"], timeout=120.0)
    client.cookies.set("jit_user_session", user["cookie"], path="/api")

    models = context["models"]
    if options.models:
        selected = [value.strip() for value in options.models.split(",") if value.strip()]
        models = [item for item in models
                  if any(value in item["modelId"] or value in item["name"] for value in selected)]

    rows: list[dict[str, Any]] = []
    raw_path = RESULTS / "nfr01" / f"requests-{options.label}.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_handle = raw_path.open("w", encoding="utf-8")
    for model in models:
        features = features_for(context, model)
        payload = {
            "modelId": model["modelId"],
            "threshold": 0.5,
            "source": {"kind": "manual", "features": features},
        }
        started = time.perf_counter()
        warm = client.post("/api/v1/user/prediction-batches/single", json=payload)
        cold_ms = (time.perf_counter() - started) * 1000
        timings: list[float] = []
        failures: list[dict[str, Any]] = []
        for index in range(options.samples):
            payload["source"]["recordId"] = f"nfr01-{model['modelId'][:8]}-{index:03d}"
            started = time.perf_counter()
            response = client.post("/api/v1/user/prediction-batches/single", json=payload)
            elapsed = (time.perf_counter() - started) * 1000
            ok = response.status_code == 201
            body = response.json() if ok else {}
            if ok and body.get("model", {}).get("modelId") != model["modelId"]:
                ok = False
                body = {"error": {"code": "MODEL_ID_MISMATCH"}}
            if ok and body.get("counts", {}).get("records") != 1:
                ok = False
                body = {"error": {"code": "RECORD_COUNT_MISMATCH"}}
            if ok:
                timings.append(elapsed)
            else:
                failures.append({
                    "index": index,
                    "status": response.status_code,
                    "error": body.get("error"),
                    "elapsedMs": round(elapsed, 2),
                })
            raw_handle.write(json.dumps({
                "modelId": model["modelId"],
                "index": index,
                "elapsedMs": round(elapsed, 3),
                "status": response.status_code,
                "ok": ok,
            }, ensure_ascii=False) + "\n")
            raw_handle.flush()
        row = {
            "modelId": model["modelId"],
            "name": model["name"],
            "method": model["method"],
            "schema": model["schema"],
            "samples": len(timings),
            "failures": len(failures),
            "coldStartMs": round(cold_ms, 2),
            "meanMs": round(sum(timings) / len(timings), 2) if timings else None,
            "p50Ms": round(nearest_rank(timings, 50), 2) if timings else None,
            "p95Ms": round(nearest_rank(timings, 95), 2) if timings else None,
            "p99Ms": round(nearest_rank(timings, 99), 2) if timings else None,
            "maxMs": round(max(timings), 2) if timings else None,
            "thresholdMs": 2000,
            "meetsThreshold": bool(timings) and nearest_rank(timings, 95) <= 2000 and not failures,
            "failureSamples": failures[:5],
        }
        rows.append(row)
        print(json.dumps({key: row[key] for key in
                          ("name", "samples", "failures", "p95Ms", "meetsThreshold", "coldStartMs")},
                         ensure_ascii=False))
    raw_handle.close()

    csv_path = RESULTS / "nfr01" / f"{options.label}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "modelId", "name", "method", "schema", "samples", "failures", "coldStartMs",
            "meanMs", "p50Ms", "p95Ms", "p99Ms", "maxMs", "thresholdMs", "meetsThreshold",
        ])
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row[key] for key in writer.fieldnames})
    report = {
        "kind": "nfr01-models",
        "measuredAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "samplesPerModel": options.samples,
        "percentileMethod": "nearest-rank",
        "thresholdMs": 2000,
        "models": rows,
        "summary": {
            "models": len(rows),
            "passed": sum(1 for row in rows if row["meetsThreshold"]),
            "failed": sum(1 for row in rows if not row["meetsThreshold"]),
            "totalRequests": sum(row["samples"] + row["failures"] for row in rows),
        },
    }
    (RESULTS / "nfr01" / f"{options.label}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
