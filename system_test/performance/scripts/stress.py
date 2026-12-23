# ============================================================================
# 【中文导读】阶梯加压压力测试 + 撤压恢复验证（服务端性能测试 · 压力测试）
# ----------------------------------------------------------------------------
# 用途：
#   从稳定负载开始，按固定阶梯逐档增加并发用户（默认 5,10,15,...,50），每个档位
#   实际调用 run_load.py 跑一轮 Locust 压测；连续 2 个档位命中“停止判据”即停止
#   继续加压，最后用 5 个并发用户跑一轮“撤压恢复”阶段，验证服务能否回到稳定基线。
#
# 所属环节：
#   服务端性能测试的“压力测试”（stress）一环，输出吞吐量—并发数曲线与尾延迟曲线。
#
# 预注册的 4 条停止判据（任一满足记一次触发，连续 2 个档位触发才真正停止）：
#   1) 聚合错误率 > 5%；
#   2) 单条预测接口（路径以 /single 结尾）P95 > 5,000 ms；
#   3) 吞吐量比上一档下降超过 40%（即低于上一档的 60%）；
#   4) 主机 CPU 平均使用率 > 90%。
#   连续 2 档触发是为了过滤单档抖动，避免偶发毛刺过早终止实验。
#
# 依赖：
#   通过子进程调用同目录 run_load.py（内部使用 locust 2.48.0 与 psutil 采样），
#   本脚本自身只用 Python 标准库。
#
# 输出物（system_test/performance/results/stress/）：
#   summary.json    各档位曲线行 rows、停止判据配置、stoppedAtUsers、recovery；
#   各档位原始数据位于 results/stress-NNN/（由 run_load.py 生成）。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/stress.py \
#     --steps 5,10,15,20,25,30 --step-duration 2m --recovery-duration 2m \
#     --context <TMP>/jit-perf-env/context.json --port 18080
# ============================================================================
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


# 运行一个加压档位：子进程调用 run_load.py，返回它写出的 metrics.json 内容。
# 子进程非零退出或缺少 metrics.json 时立即终止整个压力测试，避免把失败档位误当正常数据。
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


# 把一个档位的 metrics.json 压成压力曲线中的一行：
# 总请求数/总错误数/错误率、吞吐量（req/s）、单条预测各分位延迟、进程 CPU 均值、
# 进程 RSS 峰值（字节换算为 MiB）、主机 CPU 均值。
def _curve_row(label: str, users: int, metrics: dict[str, Any]) -> dict[str, Any]:
    endpoints = metrics.get("perEndpoint", {})
    total = sum(item["samples"] for item in endpoints.values())
    errors = sum(item["errors"] for item in endpoints.values())
    # 找出单条预测接口（统计模板名为 /api/v1/user/prediction-batches/single，以 /single 结尾）。
    single = next((value for name, value in endpoints.items() if name.endswith("/single")), {})
    resources = metrics.get("resourceSummary", {})
    aggregate = metrics.get("locust", {}).get("aggregate") or {}
    return {
        "label": label,
        "users": users,
        "samples": total,
        "errors": errors,
        "errorRate": round(errors / total, 4) if total else None,
        # 吞吐量优先取 Locust 官方聚合列 Requests/s，缺失时按样本数/时长估算。
        "throughputRps": _number(aggregate.get("Requests/s")) or _throughput(metrics),
        "singleMeanMs": single.get("meanMs"),
        "singleP50Ms": single.get("p50Ms"),
        "singleP95Ms": single.get("p95Ms"),
        "singleP99Ms": single.get("p99Ms"),
        "processCpuAverage": resources.get("processCpuPercent", {}).get("average"),
        # RSS 原始单位是字节，除以 1048576 换算为 MiB。
        "processRssMaxMb": round(resources.get("processRssBytes", {}).get("max", 0) / 1048576, 1),
        "hostCpuAverage": resources.get("hostCpuPercent", {}).get("average"),
    }


# 把 Locust CSV 里的字符串数值安全转成保留 3 位小数的浮点数，失败返回 None。
def _number(value: Any) -> float | None:
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


# 备用吞吐量估算：总请求样本数 / 压测时长（秒），仅当 Locust 聚合列缺失时使用。
def _throughput(metrics: dict[str, Any]) -> float | None:
    duration = metrics.get("duration", "")
    seconds = float(duration[:-1]) * 60 if duration.endswith("m") else float(duration.rstrip("s") or 0)
    total = sum(item["samples"] for item in metrics.get("perEndpoint", {}).values())
    return round(total / seconds, 3) if seconds else None


def main() -> None:
    # 参数：--steps 阶梯并发列表；--step-duration 每档时长；--recovery-duration 撤压阶段时长；
    # --context 上下文文件；--port 被测服务端口。
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", default="5,10,15,20,25,30,40,50")
    parser.add_argument("--step-duration", default="2m")
    parser.add_argument("--recovery-duration", default="2m")
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--port", type=int, default=18080)
    options = parser.parse_args()
    steps = [int(value) for value in options.steps.split(",") if value.strip()]

    rows: list[dict[str, Any]] = []
    # failures：连续命中停止判据的档位计数
    failures = 0
    stopped_at: int | None = None
    for users in steps:
        label = f"stress-{users:03d}"
        # spawn-rate 直接等于 users，表示该档位在 1 秒内把并发拉满，让每档尽快进入稳态。
        metrics = _run_phase(label, users, users, options.step_duration, options.context, options.port)
        row = _curve_row(label, users, metrics)
        rows.append(row)
        # 停止判据 1/2/4：错误率 > 5%、单条预测 P95 > 5000 ms、主机 CPU 平均 > 90%。
        triggered = (
            (row["errorRate"] or 0) > 0.05
            or (row["singleP95Ms"] or 0) > 5000
            or (row["hostCpuAverage"] or 0) > 90
        )
        # 停止判据 3：吞吐量比上一档下降超过 40%（低于上一档的 60%）。
        previous = rows[-2] if len(rows) > 1 else None
        if previous and previous["throughputRps"] and row["throughputRps"]:
            if row["throughputRps"] < previous["throughputRps"] * 0.6:
                triggered = True
        # 命中则连续计数 +1，未命中清零；连续 2 档命中才停止继续加压。
        failures = failures + 1 if triggered else 0
        print(json.dumps(row, ensure_ascii=False))
        if failures >= 2:
            stopped_at = users
            break

    # 撤压恢复阶段：回到 5 并发跑一轮，验证服务性能是否恢复到稳定基线水平。
    recovery = _run_phase("stress-recovery", 5, 5, options.recovery_duration, options.context, options.port)
    recovery_row = _curve_row("stress-recovery", 5, recovery)
    summary = {
        "kind": "stress-curve",
        "steps": steps,
        "stepDuration": options.step_duration,
        "recoveryDuration": options.recovery_duration,
        # 预注册的停止判据随结果一起落盘，便于审阅与复现。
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
