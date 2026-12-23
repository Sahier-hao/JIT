# ============================================================================
# 【中文导读】NFR-01 固定 1,853 条预测历史列表加载与校验（NFR-01 性能验收）
# ----------------------------------------------------------------------------
# 用途：
#   当前产品按页提供预测历史（单页 limit ≤ 500，浏览器界面每页 50 条）。“列表就绪”
#   的判定口径：用 4 次分页请求取完全部 1,853 条记录，每页返回的批次身份与模型
#   身份保持不变，且全部记录 ID 去重后恰好 1,853 个（complete=True）。
#   记录三类测量：
#     1) singleClient：单客户端顺序 4 次分页（可复现基线）；
#     2) localhostFourClients：4 个本机回环（127.0.0.1）并发客户端同时取全部页
#        （仅预跑参考，无真实局域网客户端，报告里标记 lanStatus=pending）；
#     3) legacyReviewBatch：旧版 /api/review-batch 一次性接口，仅作兼容端点对照，
#        不是当前登录用户的历史列表旅程（未带会话时可能返回 401）。
#   验收阈值：3000 ms。
#
# 所属环节：
#   NFR-01 历史列表加载时延（对应 NFR01-H-01）。
#
# 依赖库：
#   httpx（HTTP 客户端）、threading.Barrier（并发客户端同时起跑）、标准库。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/nfr01_history.py \
#     --context <TMP>/jit-perf-env/context.json
#
# 输出物：
#   system_test/performance/results/nfr01/history.json
# ============================================================================
"""NFR-01: load the fixed 1,853-record history list and validate it.

The current product serves prediction history in pages (limit <= 500). "List
ready" is defined as: all 1,853 records fetched with four requests, every page
carrying the requested batch identity and model identity, and the union having
exactly 1,853 unique record IDs. This is the data contract behind the result
page; the browser still pages 50 rows at a time.

Two measurements are recorded:
  * single client, four sequential page requests (the reproducible baseline)
  * four concurrent localhost clients (pre-run only; real LAN clients pending)
  * the legacy `/api/review-batch` one-shot response, labelled as a compatibility
    endpoint, not the current user journey

Usage:
    backend/.venv/Scripts/python.exe nfr01_history.py --context D:/tmp/jit-perf-env/context.json
"""
from __future__ import annotations

import argparse
import json
import math
import threading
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


# 用 500 条一页顺序拉取指定批次的全部记录（1,853 条 → 4 页），同时：
#   - 记录每页耗时 pageTimingsMs 与状态码；
#   - 校验每页 batchId 与 modelId 与目标批次一致（不一致直接抛 RuntimeError）；
#   - 汇总全部 recordId，complete 要求总数与去重数都等于批次记录数。
def fetch_all(context: dict[str, Any], session_cookie: str, batch: dict[str, Any]) -> dict[str, Any]:
    client = httpx.Client(base_url=context["baseUrl"], timeout=120.0)
    client.cookies.set("jit_user_session", session_cookie, path="/api")
    started = time.perf_counter()
    ids: list[str] = []
    page_timings: list[float] = []
    statuses: list[int] = []
    offset = 0
    limit = 500
    while offset < batch["records"]:
        page_started = time.perf_counter()
        response = client.get(
            f"/api/v1/user/prediction-batches/{batch['batchId']}",
            params={"limit": limit, "offset": offset, "sort": "risk"},
        )
        page_timings.append(round((time.perf_counter() - page_started) * 1000, 2))
        statuses.append(response.status_code)
        if response.status_code != 200:
            break
        payload = response.json()
        # 身份校验：翻页过程中批次身份和模型身份不能变化。
        if payload.get("batchId") != batch["batchId"]:
            raise RuntimeError("batch identity changed while paging")
        if payload.get("model", {}).get("modelId") != batch["modelId"]:
            raise RuntimeError("model identity changed while paging")
        records = payload.get("records", [])
        ids.extend(record["recordId"] for record in records)
        # 空页视为数据提前结束，避免死循环。
        if not records:
            break
        offset += limit
    elapsed_ms = (time.perf_counter() - started) * 1000
    client.close()
    return {
        "elapsedMs": round(elapsed_ms, 2),
        "pages": len(page_timings),
        "pageTimingsMs": page_timings,
        "statuses": statuses,
        "records": len(ids),
        "uniqueRecords": len(set(ids)),
        "expectedRecords": batch["records"],
        "complete": len(ids) == batch["records"] and len(set(ids)) == batch["records"],
    }


# 旧版兼容端点对照：不带登录态请求 GET /api/review-batch，记录状态码、耗时与返回条数；
# 401 说明它是仅管理员可用的兼容接口（不影响当前用户旅程的验收）。
def legacy_batch(context: dict[str, Any]) -> dict[str, Any]:
    client = httpx.Client(base_url=context["baseUrl"], timeout=120.0)
    started = time.perf_counter()
    response = client.get("/api/review-batch")
    elapsed = (time.perf_counter() - started) * 1000
    body = response.json() if response.status_code == 200 else {}
    records = body.get("records", []) or body.get("items", [])
    client.close()
    return {
        "status": response.status_code,
        "elapsedMs": round(elapsed, 2),
        "records": len(records),
        "note": ("admin-only compatibility endpoint; not measured without an admin session"
                 if response.status_code == 401 else
                 "compatibility endpoint, not the current signed-in history journey"),
    }


def main() -> None:
    # 参数：--context 上下文；--clients 并发本地客户端数（默认 4）。
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--clients", type=int, default=4)
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    user = context["perUser"][0]
    batch = user["batch"]

    # 测量 1：单客户端顺序取完全部 4 页（可复现基线）。
    single = fetch_all(context, user["cookie"], batch)
    concurrent: list[dict[str, Any]] = []
    lock = threading.Lock()

    def client_run() -> None:
        result = fetch_all(context, user["cookie"], batch)
        with lock:
            concurrent.append(result)

    # 下面第一行 threads 赋值会被紧接着重新构造带 Barrier 的线程列表覆盖，实际未使用。
    threads = [threading.Thread(target=client_run) for _ in range(options.clients)]
    barrier = threading.Barrier(len(threads))

    def start() -> None:
        # 测量 2：4 个客户端在发令栏同时起跑，各自顺序取完 4 页。
        barrier.wait()
        client_run()

    threads = [threading.Thread(target=start) for _ in range(options.clients)]
    wall_started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wall_ms = (time.perf_counter() - wall_started) * 1000

    times = [item["elapsedMs"] for item in concurrent]
    report = {
        "kind": "nfr01-history-list",
        "measuredAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "datasetVersion": user["datasetVersion"],
        "batchId": batch["batchId"],
        "modelId": batch["modelId"],
        "records": batch["records"],
        "contract": {
            "pageLimit": 500,
            "uiPageSize": 50,
            "listReadyDefinition": "all records fetched, batch/model identity stable, unique count equals 1,853",
        },
        "singleClient": single,
        "localhostFourClients": {
            "clients": len(concurrent),
            "wallMs": round(wall_ms, 2),
            "perClientMs": sorted(times),
            "maxMs": max(times) if times else None,
            "meanMs": round(sum(times) / len(times), 2) if times else None,
            "p95Ms": round(nearest_rank(times, 95), 2) if times else None,
            "allComplete": all(item["complete"] for item in concurrent),
            "detail": concurrent,
            "network": "loopback 127.0.0.1, no throttling; pre-run only",
        },
        "legacyReviewBatch": legacy_batch(context),
        "thresholdMs": 3000,
        "singleClientMeets": single["elapsedMs"] <= 3000 and single["complete"],
        "preRunFourClientsMeet": max(times, default=10**9) <= 3000,
        "lanStatus": "pending: no four physical LAN clients available in this run",
    }
    output = RESULTS / "nfr01" / "history.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "singleClientMs": single["elapsedMs"],
        "singleComplete": single["complete"],
        "fourClientsWallMs": report["localhostFourClients"]["wallMs"],
        "fourClientsMaxMs": report["localhostFourClients"]["maxMs"],
        "legacyMs": report["legacyReviewBatch"]["elapsedMs"],
        "legacyRecords": report["legacyReviewBatch"]["records"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
