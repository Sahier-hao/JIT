"""Sample CPU and memory of the isolated service process by listening port.

Writes one CSV row per second with process CPU percent (normalized by logical
cores), process RSS, and host CPU/memory. The process is located by the local
listening port, so the sampler never attaches to another session's service.

Usage:
    python resource_sampler.py --port 18080 --duration 600 --output run/resources.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil


def listening_pid(port: int) -> int:
    for connection in psutil.net_connections(kind="inet"):
        if connection.laddr and connection.laddr.port == port and connection.status == psutil.CONN_LISTEN:
            if connection.pid:
                return connection.pid
    raise SystemExit(f"no listening process on port {port}")


def sample(process: psutil.Process, host: str = "127.0.0.1") -> dict[str, Any]:
    process.cpu_percent(interval=None)
    time.sleep(1.0)
    with process.oneshot():
        cpu = process.cpu_percent(interval=None)
        memory = process.memory_info()
        memory_percent = process.memory_percent()
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pid": process.pid,
        "processCpuPercent": round(cpu, 2),
        "processRssBytes": memory.rss,
        "processMemoryPercent": round(memory_percent, 2),
        "hostCpuPercent": round(psutil.cpu_percent(interval=None), 2),
        "hostMemoryPercent": round(psutil.virtual_memory().percent, 2),
    }


def run(port: int, duration: float, output: Path) -> dict[str, Any]:
    pid = listening_pid(port)
    process = psutil.Process(pid)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    process.cpu_percent(interval=None)
    deadline = time.perf_counter() + duration
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = None
        while time.perf_counter() < deadline:
            row = sample(process)
            rows.append(row)
            if writer is None:
                writer = csv.DictWriter(handle, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)
            handle.flush()
    cpu_values = [row["processCpuPercent"] for row in rows]
    rss_values = [row["processRssBytes"] for row in rows]
    summary = {
        "kind": "resource-samples",
        "port": port,
        "pid": pid,
        "samples": len(rows),
        "startedAt": rows[0]["timestamp"] if rows else None,
        "endedAt": rows[-1]["timestamp"] if rows else None,
        "processCpuPercent": {
            "min": min(cpu_values) if cpu_values else None,
            "average": round(sum(cpu_values) / len(cpu_values), 2) if cpu_values else None,
            "max": max(cpu_values) if cpu_values else None,
        },
        "processRssBytes": {
            "min": min(rss_values) if rss_values else None,
            "average": round(sum(rss_values) / len(rss_values)) if rss_values else None,
            "max": max(rss_values) if rss_values else None,
        },
    }
    output.with_suffix(".summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(run(options.port, options.duration, options.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
