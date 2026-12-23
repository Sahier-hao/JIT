# ============================================================================
# 【中文导读】单个 Locust 负载阶段的编排与结果汇总（服务端性能测试 · 负载测试）
# ----------------------------------------------------------------------------
# 用途：
#   一键完成“某个并发档位”的一次负载测试：
#     1) 创建 results/<label>/ 输出目录并用 .running 锁文件防止同标签并发写入；
#     2) 启动 resource_sampler.py 子进程，每秒采样被测服务进程的 CPU / RSS；
#     3) 以无头模式（--headless）启动 Locust 加载 locustfile.py 打流；
#     4) 压测结束后停止采样器，把逐请求明细（requests.jsonl）按接口汇总成
#        均值与分位数，融合资源采样摘要，写入 metrics.json 并打印摘要。
#
# 所属环节：
#   服务端性能测试的“负载测试”执行器；stress.py 的每个阶梯档位和恢复阶段
#   也会通过子进程调用本脚本。
#
# 依赖工具/库：
#   locust 2.48.0（以 `python -m locust` 子进程方式调用）；
#   resource_sampler.py + psutil（资源采样）；其余为 Python 标准库。
#
# 输出物（均位于 system_test/performance/results/<label>/）：
#   requests.jsonl       每条请求的原始耗时、状态码、异常（由 locustfile 监听器写入）
#   resources.csv        每秒一行 CPU / 内存采样
#   locust*.csv          Locust 自带统计 CSV（*_stats.csv、*_failures.csv 等）
#   locust-report.html   Locust 自带 HTML 报告
#   metrics.json         本脚本汇总的阶段指标（perEndpoint / locust / resourceSummary）
#
# 运行示例（先完成 prepare_environment.py、provision.py 并启动隔离服务）：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/run_load.py \
#     --label load-50 --users 50 --spawn-rate 10 --duration 10m \
#     --context <TMP>/jit-perf-env/context.json --port 18080
# ============================================================================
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

# HERE：本脚本所在 scripts 目录；REPO：仓库根目录；RESULTS：system_test/performance/results。
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RESULTS = HERE.parent / "results"


# 最近秩（nearest-rank）分位数算法：
#   1) 把样本升序排序；
#   2) 第 p 百分位对应序号 index = ceil(p/100 * n) - 1（从 0 开始计）；
#   3) 结果一定是某个真实观测值（不是插值出来的中间数），适合时延 P95/P99 口径。
def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    # 夹紧到合法下标范围，防止 p=0 或浮点误差导致越界。
    return ordered[max(0, min(index, len(ordered) - 1))]


# 读取 requests.jsonl（压测原始逐请求记录），按业务接口分组计算：
# 样本数、失败数（网络异常或 HTTP >= 400）、错误率、均值、P50/P95/P99、最大值。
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
        # 失败分两类：客户端异常（连接失败/超时等）和 HTTP 4xx/5xx 响应。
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


# 读取 Locust 输出的 <prefix>_stats.csv，取出 Name=Aggregated 的汇总行（保留原始列）。
def locust_stats(prefix: Path) -> dict:
    path = prefix.with_name(prefix.name + "_stats.csv")
    if not path.is_file():
        return {}
    # utf-8-sig：兼容带 BOM 的 CSV。
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    aggregate = next((row for row in rows if row.get("Name") == "Aggregated"), None)
    return {"statsCsv": str(path), "aggregate": aggregate}


# 汇总 resource_sampler.py 写出的 resources.csv：
# 进程 CPU% / RSS（字节）的最小、平均、最大；主机 CPU% / 内存% 的平均、最大。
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
    # 命令行参数：label 决定输出目录名；users 并发虚拟用户数；spawn-rate 每秒孵化用户数；
    # duration 压测时长（如 10m / 30s）；context 上下文文件；port 被测服务监听端口；host 可选覆盖基址。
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
    # 用 O_CREAT|O_EXCL 原子创建 .running 锁文件：同一 label 同时只允许一个阶段在跑。
    lock_path = out / ".running"
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise SystemExit(f"another run owns {lock_path}; remove it only after confirming no process is active") from exc
    # 锁文件里写入当前进程 PID，便于排查残留锁的来源。
    os.write(lock_fd, str(os.getpid()).encode())
    os.close(lock_fd)
    try:
        raw = out / "requests.jsonl"
        # 每次运行前清掉旧的请求明细，避免新旧数据混在一起。
        if raw.exists():
            raw.unlink()
        resources = out / "resources.csv"
        prefix = out / "locust"
        # 通过环境变量把上下文、请求日志路径和基址传给 locustfile.py 子进程。
        env = dict(
            os.environ,
            PERF_CONTEXT=str(options.context),
            PERF_REQUEST_LOG=str(raw),
            PERF_HOST=options.host or json.loads(options.context.read_text(encoding="utf-8"))["baseUrl"],
        )
        # 先启动资源采样子进程；采样时长比压测多 8 秒，覆盖 Locust 启动与收尾阶段。
        sampler = subprocess.Popen(
            [sys.executable, str(HERE / "resource_sampler.py"),
             "--port", str(options.port), "--duration", str(_seconds(options.duration) + 8),
             "--output", str(resources)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        started = time.time()
        # 无头模式运行 Locust：-u 并发用户数、-r 每秒孵化数、-t 持续时间；
        # --csv 指定统计 CSV 前缀，--html 生成 Locust 自带 HTML 报告。
        command = [
            sys.executable, "-m", "locust", "-f", str(HERE / "locustfile.py"),
            "--headless", "-u", str(options.users), "-r", str(options.spawn_rate),
            "-t", options.duration, "--host", env["PERF_HOST"],
            "--csv", str(prefix),
            "--html", str(out / "locust-report.html"),
        ]
        completed = subprocess.run(command, cwd=REPO, env=env)
        # 压测结束后终止采样器并等待其退出。
        sampler.terminate()
        sampler.wait(timeout=20)
    finally:
        # 无论成功失败都删除锁文件，保证下次可重跑。
        lock_path.unlink(missing_ok=True)
    # 阶段指标汇总：原始请求分位数 + Locust 官方统计 + 资源采样摘要。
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


# 把时长字符串（如 "10m"、"30s"、"45"）换算成秒；资源采样器延长时长时使用。
def _seconds(value: str) -> float:
    text = value.strip().lower()
    if text.endswith("m"):
        return float(text[:-1]) * 60
    if text.endswith("s"):
        return float(text[:-1])
    return float(text)


if __name__ == "__main__":
    main()
