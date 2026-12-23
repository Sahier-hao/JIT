# ============================================================================
# 【中文导读】瞬时并发（突发）一致性测试（服务端性能测试 · 并发测试）
# ----------------------------------------------------------------------------
# 用途：
#   用 threading.Barrier（发令栏）让所有工作线程先各自准备好 httpx 客户端，
#   等全部线程就位后在同一瞬间放行，制造“真正同时到达”的突发请求，覆盖三类场景：
#     1) 同一账号同时提交相同的 CSV 导入（默认 8 个请求）：
#        验证幂等——相同的活跃导入任务应被复用（distinctTaskIds 少于请求数即复用），
#        最终都到达 completed，且只产生一个版本。
#     2) 同一账号同时提交单条预测（默认 20 个请求）：
#        每次成功受理的预测都创建独立批次（distinctBatchIds），每个批次恰好 1 条记录，
#        模型身份与请求一致；并重新打开前 5 个批次确认可读。
#     3) 4 个账号同时各提交单条预测（默认每个账号 5 个请求）：
#        验证所有者隔离——每个批次对所属账号可读（200），对其他账号不可读（非 200）；
#        crossAccountLeaks 统计跨账号泄漏为 200 的情况。
#   检查采用当前产品契约（活跃导入任务可复用、单条预测各自成批、结果仅所有者可见）。
#
# 所属环节：
#   服务端性能测试的“并发测试”（burst）一环，对应用例 S-PERF-CONC-01/02/03。
#
# 依赖库：
#   httpx（HTTP 客户端，每个线程独立实例）、标准库 threading / concurrent.futures。
#
# 前置条件：
#   prepare_environment.py 与 provision.py 已完成、隔离服务已启动、context.json 可用。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/burst.py \
#     --context <TMP>/jit-perf-env/context.json
#
# 输出物：
#   system_test/performance/results/burst/report.json（含三类场景汇总与原始 rows）。
# ============================================================================
"""Instantaneous concurrency checks with a start barrier.

Covers:
  1. Same account submits the same CSV import simultaneously (8 requests).
  2. Same account submits single predictions simultaneously (20 requests).
  3. Four accounts submit single predictions simultaneously (5 each).

Checks use the current product contract: identical active import tasks may be
reused; each accepted single prediction creates one batch with one record and
the requested model identity; results are only readable by their owner. The
script records status codes, latencies, task/batch identities and owner checks,
and writes a JSON report plus raw rows under results/burst/.

Usage:
    backend/.venv/Scripts/python.exe burst.py --context D:/tmp/jit-perf-env/context.json
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"


# 创建一个带会话 Cookie 的 httpx 客户端；Cookie 只在 /api 路径生效。
# 注意：httpx.Client 不是线程安全的，每个并发线程都要各自新建客户端。
def _client(context: dict[str, Any], cookie: str) -> httpx.Client:
    client = httpx.Client(base_url=context["baseUrl"], timeout=120.0)
    client.cookies.set("jit_user_session", cookie, path="/api")
    return client


# 从 context.json 的 models 列表中选出固定的“逻辑回归 + OpenStack 六字段”模型。
def _model(context: dict[str, Any]) -> dict[str, Any]:
    return next(
        item for item in context["models"]
        if item["method"] == "logistic-regression-l2-v1" and item["schema"] == "openstack-six-v1"
    )


# 发送一次单条预测请求，返回状态码、客户端墙钟耗时（毫秒）、批次 ID、模型身份、
# 记录数与错误码；非 JSON 响应体按空对象处理。
def _single(client: httpx.Client, model_id: str, version: str, record_id: str) -> dict[str, Any]:
    started = time.perf_counter()
    response = client.post(
        "/api/v1/user/prediction-batches/single",
        json={
            "modelId": model_id,
            "source": {"kind": "dataset", "datasetVersion": version, "recordId": record_id},
        },
    )
    elapsed = time.perf_counter() - started
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    return {
        "status": response.status_code,
        "elapsedMs": round(elapsed * 1000, 2),
        "batchId": body.get("batchId"),
        "modelId": body.get("model", {}).get("modelId"),
        "records": body.get("counts", {}).get("records"),
        "error": body.get("error", {}).get("code") if isinstance(body.get("error"), dict) else None,
    }


# 场景 2：同一账号同时提交 count 个单条预测（针对同一条样本记录）。
# Barrier(count) 让所有线程在同一时刻越过 barrier.wait() 后发请求。
def _same_account_predictions(context: dict[str, Any], count: int) -> dict[str, Any]:
    user = context["perUser"][0]
    model = _model(context)
    client = _client(context, user["cookie"])
    # 发令栏：参数 count 表示必须凑齐 count 个线程才能一起放行。
    barrier = threading.Barrier(count)
    rows: list[dict[str, Any]] = []
    # 工作线程共享追加结果列表，用锁保护。
    lock = threading.Lock()

    def run() -> None:
        worker = _client(context, user["cookie"])
        # 所有线程在此等待，最后一个到达时同时放行
        barrier.wait()
        row = _single(worker, model["modelId"], user["datasetVersion"],
                      user["batch"]["sampleRecordIds"][0])
        with lock:
            rows.append(row)
        worker.close()

    with ThreadPoolExecutor(max_workers=count) as pool:
        list(pool.map(lambda _: run(), range(count)))
    # distinct：成功返回的批次 ID 去重集合。单条预测每次都应各自成批，因此去重数应等于成功数。
    distinct = {row["batchId"] for row in rows if row["batchId"]}
    reopen = []
    # 重新读取其中前 5 个批次，确认落盘后仍可读出、记录数与模型身份正确。
    for batch_id in list(distinct)[:5]:
        detail = client.get(f"/api/v1/user/prediction-batches/{batch_id}", params={"limit": 5})
        body = detail.json()
        reopen.append({
            "batchId": batch_id,
            "status": detail.status_code,
            "records": len(body.get("records", [])),
            "modelId": body.get("model", {}).get("modelId"),
        })
    client.close()
    return {
        "requests": count,
        "statuses": sorted({row["status"] for row in rows}),
        "distinctBatchIds": len(distinct),
        # duplicateBatchIds 表示多个请求复用了同一个批次 ID（对单条预测属于异常，应重点关注）。
        "duplicateBatchIds": count - len(distinct),
        "modelIds": sorted({row["modelId"] for row in rows if row["modelId"]}),
        "recordCounts": sorted({row["records"] for row in rows if row["records"] is not None}),
        "errors": [row for row in rows if row["status"] != 201],
        "reopenChecks": reopen,
        "rows": rows,
    }


# 场景 3：4 个账号同时各提交 per_account 个单条预测，共 len(users)*per_account 个请求同时起跑；
# 并发完成后抽样检查“批次只对所有者可见”。
def _multi_account_predictions(context: dict[str, Any], per_account: int) -> dict[str, Any]:
    model = _model(context)
    users = context["perUser"][:4]
    barrier = threading.Barrier(len(users) * per_account)
    rows: list[dict[str, Any]] = []
    lock = threading.Lock()

    def run(user: dict[str, Any]) -> None:
        worker = _client(context, user["cookie"])
        barrier.wait()
        row = _single(worker, model["modelId"], user["datasetVersion"],
                      user["batch"]["sampleRecordIds"][0])
        row["username"] = user["username"]
        with lock:
            rows.append(row)
        worker.close()

    with ThreadPoolExecutor(max_workers=len(users) * per_account) as pool:
        for user in users:
            for _ in range(per_account):
                pool.submit(run, user)
    # Owner isolation: every batch opens for its owner and returns 404 for another account.
    # 所有者隔离检查：抽前 8 个成功批次，用所属账号读取应 200，用另一账号读取应非 200（通常 404）。
    owner_checks = []
    for row in rows[:8]:
        if not row.get("batchId"):
            continue
        owner = next(user for user in users if user["username"] == row["username"])
        other = next(user for user in users if user["username"] != row["username"])
        owner_client = _client(context, owner["cookie"])
        other_client = _client(context, other["cookie"])
        own = owner_client.get(f"/api/v1/user/prediction-batches/{row['batchId']}")
        foreign = other_client.get(f"/api/v1/user/prediction-batches/{row['batchId']}")
        owner_checks.append({
            "batchId": row["batchId"],
            "ownerStatus": own.status_code,
            "otherStatus": foreign.status_code,
        })
        owner_client.close()
        other_client.close()
    return {
        "requests": len(rows),
        "accounts": len(users),
        "statuses": sorted({row["status"] for row in rows}),
        "modelIds": sorted({row["modelId"] for row in rows if row["modelId"]}),
        "recordCounts": sorted({row["records"] for row in rows if row["records"] is not None}),
        "distinctBatchIds": len({row["batchId"] for row in rows if row["batchId"]}),
        "ownerChecks": owner_checks,
        # 跨账号泄漏：其他账号读取返回 200 即视为泄漏。
        "crossAccountLeaks": [check for check in owner_checks if check["otherStatus"] == 200],
        "errors": [row for row in rows if row["status"] != 201],
        "rows": rows,
    }


# 场景 1：同一账号用相同数据集名和相同 CSV 内容同时提交 count 个导入请求。
# 验证幂等复用：多个并发请求应指向同一个 taskId（reusedTasks = 请求数 - 去重 taskId 数）。
def _same_file_imports(context: dict[str, Any], count: int) -> dict[str, Any]:
    user = context["perUser"][-1]
    fixture = Path(context["fixedDataset"]["fixture"])
    blob = fixture.read_bytes()
    barrier = threading.Barrier(count)
    rows: list[dict[str, Any]] = []
    lock = threading.Lock()

    def run() -> None:
        worker = _client(context, user["cookie"])
        # 全部线程同时发出导入请求
        barrier.wait()
        started = time.perf_counter()
        response = worker.post(
            "/api/v1/user/dataset-imports",
            params={
                "format": "csv",
                "filename": fixture.name,
                "schema": "openstack-six-v1",
                "dataset": "perf-burst-import",
            },
            content=blob,
            headers={"content-type": "text/csv"},
        )
        # acceptedMs：从发出 POST 到收到 202 受理响应的时间。
        accepted_ms = (time.perf_counter() - started) * 1000
        body = response.json()
        task_id = body.get("taskId")
        terminal = None
        if response.status_code == 202 and task_id:
            # 轮询任务状态直到终态（completed / failed / interrupted），最多等 120 秒。
            deadline = time.perf_counter() + 120
            while time.perf_counter() < deadline:
                task = worker.get(f"/api/v1/user/dataset-imports/{task_id}").json()
                if task.get("status") in ("completed", "failed", "interrupted"):
                    terminal = task
                    break
                time.sleep(0.25)
        with lock:
            rows.append({
                "status": response.status_code,
                "taskId": task_id,
                "acceptedMs": round(accepted_ms, 2),
                "terminalStatus": terminal.get("status") if terminal else None,
                # terminalMs：从发出 POST 到任务进入终态的总时间。
                "terminalMs": round((time.perf_counter() - started) * 1000, 2) if terminal else None,
                "versions": [item["version"] for item in (terminal or {}).get("versions", [])],
                "error": body.get("error", {}).get("code") if isinstance(body.get("error"), dict) else None,
                "terminalError": (terminal or {}).get("error"),
            })
        worker.close()

    with ThreadPoolExecutor(max_workers=count) as pool:
        list(pool.map(lambda _: run(), range(count)))
    return {
        "requests": count,
        "statuses": sorted({row["status"] for row in rows}),
        "distinctTaskIds": len({row["taskId"] for row in rows if row["taskId"]}),
        "terminalStatuses": sorted({row["terminalStatus"] for row in rows if row["terminalStatus"]}),
        "versions": sorted({version for row in rows for version in row["versions"]}),
        # 复用数 = 请求总数 - 不同 taskId 数；正常幂等复用时 distinctTaskIds=1、reusedTasks=count-1。
        "reusedTasks": count - len({row["taskId"] for row in rows if row["taskId"]}),
        "acceptedMs": sorted(row["acceptedMs"] for row in rows),
        "terminalMs": sorted(row["terminalMs"] for row in rows if row["terminalMs"]),
        "errors": [row for row in rows if row["status"] != 202 or row["terminalStatus"] != "completed"],
        "rows": rows,
    }


def main() -> None:
    # 参数：--imports 同文件并发导入请求数（默认 8）；--same-account 同账号并发单条预测数（默认 20）；
    # --per-account 多账号场景下每个账号的并发单条预测数（默认 5）。
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--imports", type=int, default=8)
    parser.add_argument("--same-account", type=int, default=20)
    parser.add_argument("--per-account", type=int, default=5)
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))

    started = time.time()
    # 依次执行三类场景并合并为一份报告。
    report = {
        "kind": "burst-concurrency",
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started)),
        "sameFileImports": _same_file_imports(context, options.imports),
        "sameAccountPredictions": _same_account_predictions(context, options.same_account),
        "multiAccountPredictions": _multi_account_predictions(context, options.per_account),
    }
    output = RESULTS / "burst" / "report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    # 终端只打印去掉原始 rows 的摘要，避免刷屏；完整明细已写入 report.json。
    summary = {
        key: {inner: value for inner, value in report[key].items() if inner != "rows"}
        for key in ("sameFileImports", "sameAccountPredictions", "multiAccountPredictions")
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
