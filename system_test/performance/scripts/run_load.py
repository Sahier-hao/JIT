"""Run one Locust phase and collect raw per-request timings plus resources.

Example:
    python run_load.py --label load-50 --users 50 --spawn-rate 10 --duration 10m
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RESULTS = HERE.parent / "results"


def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


def summarize_requests(raw_path: Path) -> dict:
    groups: dict[str, list[float]] = {}
    errors: dict[str, int] = {}
    status_errors: dict[str, int] = {}
    if not raw_path.is_file():
        return {}
    for line in raw_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        name = row["name"]
        groups.setdefault(name, []).append(float(row["responseTimeMs"]))
        status = row.get("status")
        if row.get("exception"):
            errors[name] = errors.get(name, 0) + 1
        elif status is not None and status >= 400:
            status_errors[name] = status_errors.get(name, 0) + 1
    summary = {}
    for name, values in sorted(groups.items()):
        failures = errors.get(name, 0) + status_errors.get(name, 0)
        summary[name] = {
            "samples": len(values),
            "errors": failures,
            "errorRate": round(failures / len(values), 4) if values else None,
            "meanMs": round(sum(values) / len(values), 2),
            "p50Ms": round(nearest_rank(values, 50), 2),
            "p95Ms": round(nearest_rank(values, 95), 2),
            "p99Ms": round(nearest_rank(values, 99), 2),
            "maxMs": round(max(values), 2),
        }
    return summary


def locust_stats(prefix: Path) -> dict:
    path = prefix.with_name(prefix.name + "_stats.csv")
    if not path.is_file():
        return {}
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    aggregate = next((row for row in rows if row.get("Name") == "Aggregated"), None)
    return {"statsCsv": str(path), "aggregate": aggregate}


def summarize_resources(path: Path) -> dict:
    if not path.is_file():
        return {}
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    if not rows:
        return {}
    cpu = [float(row["processCpuPercent"]) for row in rows]
    rss = [int(row["processRssBytes"]) for row in rows]
    return {
        "samples": len(rows),
        "processCpuPercent": {"min": min(cpu), "average": round(sum(cpu) / len(cpu), 2), "max": max(cpu)},
        "processRssBytes": {"min": min(rss), "average": round(sum(rss) / len(rss)), "max": max(rss)},
        "hostCpuPercent": {
            "average": round(sum(float(row["hostCpuPercent"]) for row in rows) / len(rows), 2),
            "max": max(float(row["hostCpuPercent"]) for row in rows),
        },
        "hostMemoryPercent": {
            "average": round(sum(float(row["hostMemoryPercent"]) for row in rows) / len(rows), 2),
            "max": max(float(row["hostMemoryPercent"]) for row in rows),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--users", type=int, required=True)
    parser.add_argument("--spawn-rate", type=float, default=10)
    parser.add_argument("--duration", default="10m")
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--host", default=None)
    options = parser.parse_args()

    out = RESULTS / options.label
    out.mkdir(parents=True, exist_ok=True)
    lock_path = out / ".running"
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise SystemExit(f"another run owns {lock_path}; remove it only after confirming no process is active") from exc
    os.write(lock_fd, str(os.getpid()).encode())
    os.close(lock_fd)
    try:
        raw = out / "requests.jsonl"
        if raw.exists():
            raw.unlink()
        resources = out / "resources.csv"
        prefix = out / "locust"
        env = dict(
            os.environ,
            PERF_CONTEXT=str(options.context),
            PERF_REQUEST_LOG=str(raw),
            PERF_HOST=options.host or json.loads(options.context.read_text(encoding="utf-8"))["baseUrl"],
        )
        sampler = subprocess.Popen(
            [sys.executable, str(HERE / "resource_sampler.py"),
             "--port", str(options.port), "--duration", str(_seconds(options.duration) + 8),
             "--output", str(resources)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        started = time.time()
        command = [
            sys.executable, "-m", "locust", "-f", str(HERE / "locustfile.py"),
            "--headless", "-u", str(options.users), "-r", str(options.spawn_rate),
            "-t", options.duration, "--host", env["PERF_HOST"],
            "--csv", str(prefix),
            "--html", str(out / "locust-report.html"),
        ]
        completed = subprocess.run(command, cwd=REPO, env=env)
        sampler.terminate()
        sampler.wait(timeout=20)
    finally:
        lock_path.unlink(missing_ok=True)
    report = {
        "kind": "locust-phase",
        "label": options.label,
        "users": options.users,
        "spawnRate": options.spawn_rate,
        "duration": options.duration,
        "startedAt": datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="seconds"),
        "exitCode": completed.returncode,
        "command": command,
        "perEndpoint": summarize_requests(raw),
        "locust": locust_stats(prefix),
        "resourceSummary": summarize_resources(resources),
        "rawRequests": str(raw),
        "resources": str(resources),
    }
    (out / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("label", "users", "exitCode", "perEndpoint")},
                     ensure_ascii=False, indent=2))


def _seconds(value: str) -> float:
    text = value.strip().lower()
    if text.endswith("m"):
        return float(text[:-1]) * 60
    if text.endswith("s"):
        return float(text[:-1])
    return float(text)


if __name__ == "__main__":
    main()
