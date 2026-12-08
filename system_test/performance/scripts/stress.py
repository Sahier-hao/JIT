"""Step-load stress run with pre-registered stop criteria.

Starts at a stable load and adds users in fixed steps. A step stops the ladder
when any criterion is met for two consecutive steps:

* aggregate error rate > 5%
* single-prediction P95 > 5,000 ms
* throughput falls more than 40% below the previous step
* host CPU average > 90%

After the ladder, a 5-user recovery phase measures whether the service returns
to the stable baseline. All raw Locust CSV/HTML, per-request JSONL and resource
CSV files stay under ``system_test/performance/results/stress-*``.

Usage:
    python stress.py --steps 5,10,15,20,25,30 --step-duration 2m --recovery-duration 2m
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"


def _run_phase(label: str, users: int, spawn_rate: float, duration: str, context: Path, port: int) -> dict:
    command = [
        sys.executable, str(HERE / "run_load.py"),
        "--label", label, "--users", str(users), "--spawn-rate", str(spawn_rate),
        "--duration", duration, "--context", str(context), "--port", str(port),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    metrics_path = RESULTS / label / "metrics.json"
    if completed.returncode != 0 or not metrics_path.is_file():
        raise SystemExit(
            f"phase {label} failed ({completed.returncode})\n{completed.stdout[-1500:]}\n{completed.stderr[-1500:]}"
        )
    return json.loads(metrics_path.read_text(encoding="utf-8"))


def _curve_row(label: str, users: int, metrics: dict[str, Any]) -> dict[str, Any]:
    endpoints = metrics.get("perEndpoint", {})
    total = sum(item["samples"] for item in endpoints.values())
    errors = sum(item["errors"] for item in endpoints.values())
    single = next((value for name, value in endpoints.items() if name.endswith("/single")), {})
    resources = metrics.get("resourceSummary", {})
    aggregate = metrics.get("locust", {}).get("aggregate") or {}
    return {
        "label": label,
        "users": users,
        "samples": total,
        "errors": errors,
        "errorRate": round(errors / total, 4) if total else None,
        "throughputRps": _number(aggregate.get("Requests/s")) or _throughput(metrics),
        "singleMeanMs": single.get("meanMs"),
        "singleP50Ms": single.get("p50Ms"),
        "singleP95Ms": single.get("p95Ms"),
        "singleP99Ms": single.get("p99Ms"),
        "processCpuAverage": resources.get("processCpuPercent", {}).get("average"),
        "processRssMaxMb": round(resources.get("processRssBytes", {}).get("max", 0) / 1048576, 1),
        "hostCpuAverage": resources.get("hostCpuPercent", {}).get("average"),
    }


def _number(value: Any) -> float | None:
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _throughput(metrics: dict[str, Any]) -> float | None:
    duration = metrics.get("duration", "")
    seconds = float(duration[:-1]) * 60 if duration.endswith("m") else float(duration.rstrip("s") or 0)
    total = sum(item["samples"] for item in metrics.get("perEndpoint", {}).values())
    return round(total / seconds, 3) if seconds else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", default="5,10,15,20,25,30,40,50")
    parser.add_argument("--step-duration", default="2m")
    parser.add_argument("--recovery-duration", default="2m")
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--port", type=int, default=18080)
    options = parser.parse_args()
    steps = [int(value) for value in options.steps.split(",") if value.strip()]

    rows: list[dict[str, Any]] = []
    failures = 0
    stopped_at: int | None = None
    for users in steps:
        label = f"stress-{users:03d}"
        metrics = _run_phase(label, users, users, options.step_duration, options.context, options.port)
        row = _curve_row(label, users, metrics)
        rows.append(row)
        triggered = (
            (row["errorRate"] or 0) > 0.05
            or (row["singleP95Ms"] or 0) > 5000
            or (row["hostCpuAverage"] or 0) > 90
        )
        previous = rows[-2] if len(rows) > 1 else None
        if previous and previous["throughputRps"] and row["throughputRps"]:
            if row["throughputRps"] < previous["throughputRps"] * 0.6:
                triggered = True
        failures = failures + 1 if triggered else 0
        print(json.dumps(row, ensure_ascii=False))
        if failures >= 2:
            stopped_at = users
            break

    recovery = _run_phase("stress-recovery", 5, 5, options.recovery_duration, options.context, options.port)
    recovery_row = _curve_row("stress-recovery", 5, recovery)
    summary = {
        "kind": "stress-curve",
        "steps": steps,
        "stepDuration": options.step_duration,
        "recoveryDuration": options.recovery_duration,
        "stopCriteria": {
            "errorRateAbove": 0.05,
            "singleP95AboveMs": 5000,
            "throughputDropBelowPrevious": 0.4,
            "hostCpuAverageAbove": 90,
            "consecutiveSteps": 2,
        },
        "rows": rows,
        "stoppedAtUsers": stopped_at,
        "recovery": recovery_row,
    }
    output = RESULTS / "stress" / "summary.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"stoppedAtUsers": stopped_at, "recovery": recovery_row}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
