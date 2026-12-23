# ============================================================================
# 【中文导读】NFR-01 单模型单条 JSON 预测时延测试（NFR-01 性能验收）
# ----------------------------------------------------------------------------
# 用途：
#   对测试账号可见的每个模型，先发 1 次预热请求（记为 coldStartMs），再串行发送
#   N 次（默认 200 次）合法单条预测请求（source.kind=manual 手动特征）：
#     - 时延为本客户端测得的 HTTP 墙钟往返时间（毫秒）；
#     - 成功样本用最近秩法（nearest-rank）计算 P50 / P95 / P99；
#     - 验收目标：P95 ≤ 2000 ms，且样本中不能有任何失败（meetsThreshold）。
#   特征取自每个模型 artifact 目录下冻结的 test-input.json 第一条记录，保证输入
#   满足该模型的 schema；每个响应都必须回传请求的 modelId 且 records 恰为 1，
#   否则记为失败样本，失败不会被隐藏（记录在 failures 与 failureSamples 中）。
#
# 所属环节：
#   NFR-01 “单条 JSON 预测 2 秒内响应”验收指标（对应 NFR01-M-01..17）。
#
# 依赖库：
#   httpx（HTTP 客户端）、Python 标准库。
#
# 前置条件：
#   prepare_environment.py、provision.py 已完成，隔离服务已启动。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/nfr01_models.py \
#     --context <TMP>/jit-perf-env/context.json
#   可选参数：--samples 200（每模型样本数）、--models <子串>（按 modelId/名称筛选）、
#             --label models（输出文件标签）。
#
# 输出物（system_test/performance/results/nfr01/）：
#   {label}.json、{label}.csv、requests-{label}.jsonl（逐请求原始记录）。
# ============================================================================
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


# 最近秩（nearest-rank）分位数：排序后取 ceil(p/100*n)-1 位置的真实观测值。
def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


# 推算模型产物目录（与前端/后端约定的 artifacts 布局一致）：
#   openstack-six-v1：逻辑回归在 baseline，其余在方法同名目录；
#   current-v2：在 jit-current-v2-pooled-<method>。
def artifact_directory(context: dict[str, Any], model: dict[str, Any]) -> Path:
    root = Path(context["artifactRoot"])
    method = model["method"]
    if model["schema"] == "openstack-six-v1":
        return root / ("baseline" if method == "logistic-regression-l2-v1" else method)
    return root / f"jit-current-v2-pooled-{method}"


# 读取模型产物目录下冻结的 test-input.json，取第一条记录的 metrics 字典作为合法手动特征输入。
def features_for(context: dict[str, Any], model: dict[str, Any]) -> dict[str, float]:
    path = artifact_directory(context, model) / "test-input.json"
    if not path.is_file():
        raise SystemExit(f"test input missing for {model['name']}: {path}")
    records = json.loads(path.read_text(encoding="utf-8"))["records"]
    return dict(records[0]["metrics"])


def main() -> None:
    # 参数：--context 上下文；--samples 每模型请求数（默认 200）；--models 逗号分隔的筛选子串；
    # --label 输出文件标签（默认 models，可区分 models-openstack 等）。
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--samples", type=int, default=200)
    parser.add_argument("--models", default=None, help="comma-separated modelId/name substrings")
    parser.add_argument("--label", default="models", help="output file label")
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    user = context["perUser"][0]
    # 使用第一个测试账号的会话串行发请求（NFR-01 测的是单用户单条时延，不加并发）。
    client = httpx.Client(base_url=context["baseUrl"], timeout=120.0)
    client.cookies.set("jit_user_session", user["cookie"], path="/api")

    models = context["models"]
    if options.models:
        selected = [value.strip() for value in options.models.split(",") if value.strip()]
        models = [item for item in models
                  if any(value in item["modelId"] or value in item["name"] for value in selected)]

    rows: list[dict[str, Any]] = []
    # 逐请求原始记录流式写入 JSONL（每行 flush），便于中途查看与复核。
    raw_path = RESULTS / "nfr01" / f"requests-{options.label}.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_handle = raw_path.open("w", encoding="utf-8")
    for model in models:
        features = features_for(context, model)
        # 手动特征请求体：不依赖数据集记录，直接携带特征字典。
        payload = {
            "modelId": model["modelId"],
            "threshold": 0.5,
            "source": {"kind": "manual", "features": features},
        }
        # 预热 1 次：触发模型加载等一次性成本，单独记为冷启动耗时，不计入 200 个样本。
        started = time.perf_counter()
        warm = client.post("/api/v1/user/prediction-batches/single", json=payload)
        cold_ms = (time.perf_counter() - started) * 1000
        timings: list[float] = []
        failures: list[dict[str, Any]] = []
        for index in range(options.samples):
            # 每次请求使用唯一的 recordId 作为幂等键/标识，便于区分样本。
            payload["source"]["recordId"] = f"nfr01-{model['modelId'][:8]}-{index:03d}"
            started = time.perf_counter()
            response = client.post("/api/v1/user/prediction-batches/single", json=payload)
            elapsed = (time.perf_counter() - started) * 1000
            ok = response.status_code == 201
            body = response.json() if ok else {}
            # 业务校验 1：返回模型身份必须与请求的 modelId 一致。
            if ok and body.get("model", {}).get("modelId") != model["modelId"]:
                ok = False
                body = {"error": {"code": "MODEL_ID_MISMATCH"}}
            # 业务校验 2：单条预测恰好产生 1 条记录。
            if ok and body.get("counts", {}).get("records") != 1:
                ok = False
                body = {"error": {"code": "RECORD_COUNT_MISMATCH"}}
            # 仅成功样本进入分位数统计；失败样本单独登记，不隐藏。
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
            # 达标条件：有成功样本、P95 ≤ 2000 ms 且没有任何失败样本。
            "meetsThreshold": bool(timings) and nearest_rank(timings, 95) <= 2000 and not failures,
            "failureSamples": failures[:5],
        }
        rows.append(row)
        print(json.dumps({key: row[key] for key in
                          ("name", "samples", "failures", "p95Ms", "meetsThreshold", "coldStartMs")},
                         ensure_ascii=False))
    raw_handle.close()

    # 写出单文件 CSV 表格（只含汇总列）。
    csv_path = RESULTS / "nfr01" / f"{options.label}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "modelId", "name", "method", "schema", "samples", "failures", "coldStartMs",
            "meanMs", "p50Ms", "p95Ms", "p99Ms", "maxMs", "thresholdMs", "meetsThreshold",
        ])
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row[key] for key in writer.fieldnames})
    # 写出完整 JSON 报告（含明细与通过/失败汇总）。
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
