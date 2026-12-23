# ============================================================================
# 【中文导读】被测服务进程资源采样器（服务端性能测试 · 负载/压力测试配套）
# ----------------------------------------------------------------------------
# 用途：
#   通过“本机监听端口”定位正在被测的隔离服务进程（不按进程名匹配，避免误采
#   其他会话的服务），每秒写一行 CSV：
#     timestamp / pid / processCpuPercent（按逻辑核归一化的进程 CPU%）/
#     processRssBytes（进程常驻内存字节数）/ processMemoryPercent（占主机内存%）/
#     hostCpuPercent（主机整体 CPU%）/ hostMemoryPercent（主机内存%）。
#   结束时再写出同名 .summary.json，汇总 CPU 与 RSS 的最小/平均/最大。
#
# 所属环节：
#   服务端性能测试的资源监控组件；由 run_load.py 自动以子进程启动，也可单独运行。
#
# 依赖库：
#   psutil（进程/系统采样）、Python 标准库。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/resource_sampler.py \
#     --port 18080 --duration 600 --output <RESULTS>/load-10/resources.csv
#
# 输出物：
#   --output 指定的 CSV 文件，以及同目录下 <同名>.summary.json。
# ============================================================================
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


# 遍历本机所有 inet 连接，找到指定端口上处于 LISTEN 状态且带 PID 的连接，
# 返回对应进程 PID；找不到则直接报错退出（说明被测服务未在该端口监听）。
def listening_pid(port: int) -> int:
    for connection in psutil.net_connections(kind="inet"):
        if connection.laddr and connection.laddr.port == port and connection.status == psutil.CONN_LISTEN:
            if connection.pid:
                return connection.pid
    raise SystemExit(f"no listening process on port {port}")


# 采集一行样本：psutil 的 cpu_percent 首次调用只是“打点”，间隔 1 秒后第二次调用
# 才给出这段时间内的 CPU 使用率；oneshot() 把多次进程查询合并以减少额外开销。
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
        # RSS：进程实际占用的物理常驻内存，单位字节。
        "processRssBytes": memory.rss,
        "processMemoryPercent": round(memory_percent, 2),
        "hostCpuPercent": round(psutil.cpu_percent(interval=None), 2),
        "hostMemoryPercent": round(psutil.virtual_memory().percent, 2),
    }


# 主采样循环：按端口定位进程 -> 在 duration 秒内每秒采一行并实时 flush 到 CSV
# （即使采样器被提前终止，已采数据也会落盘）-> 计算摘要并写出 <output>.summary.json。
def run(port: int, duration: float, output: Path) -> dict[str, Any]:
    pid = listening_pid(port)
    process = psutil.Process(pid)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    # 先打点一次，保证第一行样本就是 1 秒区间的真实使用率。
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
    # 参数：--port 被测服务监听端口；--duration 采样时长（秒）；--output CSV 输出路径。
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(run(options.port, options.duration, options.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
