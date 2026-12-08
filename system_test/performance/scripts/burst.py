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


def _client(context: dict[str, Any], cookie: str) -> httpx.Client:
    client = httpx.Client(base_url=context["baseUrl"], timeout=120.0)
    client.cookies.set("jit_user_session", cookie, path="/api")
    return client


def _model(context: dict[str, Any]) -> dict[str, Any]:
    return next(
        item for item in context["models"]
        if item["method"] == "logistic-regression-l2-v1" and item["schema"] == "openstack-six-v1"
    )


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


def _same_account_predictions(context: dict[str, Any], count: int) -> dict[str, Any]:
    user = context["perUser"][0]
    model = _model(context)
    client = _client(context, user["cookie"])
    barrier = threading.Barrier(count)
    rows: list[dict[str, Any]] = []
    lock = threading.Lock()

    def run() -> None:
        worker = _client(context, user["cookie"])
        barrier.wait()
        row = _single(worker, model["modelId"], user["datasetVersion"],
                      user["batch"]["sampleRecordIds"][0])
        with lock:
            rows.append(row)
        worker.close()

    with ThreadPoolExecutor(max_workers=count) as pool:
        list(pool.map(lambda _: run(), range(count)))
    distinct = {row["batchId"] for row in rows if row["batchId"]}
    reopen = []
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
        "duplicateBatchIds": count - len(distinct),
        "modelIds": sorted({row["modelId"] for row in rows if row["modelId"]}),
        "recordCounts": sorted({row["records"] for row in rows if row["records"] is not None}),
        "errors": [row for row in rows if row["status"] != 201],
        "reopenChecks": reopen,
        "rows": rows,
    }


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
        "crossAccountLeaks": [check for check in owner_checks if check["otherStatus"] == 200],
        "errors": [row for row in rows if row["status"] != 201],
        "rows": rows,
    }


def _same_file_imports(context: dict[str, Any], count: int) -> dict[str, Any]:
    user = context["perUser"][-1]
    fixture = Path(context["fixedDataset"]["fixture"])
    blob = fixture.read_bytes()
    barrier = threading.Barrier(count)
    rows: list[dict[str, Any]] = []
    lock = threading.Lock()

    def run() -> None:
        worker = _client(context, user["cookie"])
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
        accepted_ms = (time.perf_counter() - started) * 1000
        body = response.json()
        task_id = body.get("taskId")
        terminal = None
        if response.status_code == 202 and task_id:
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
        "reusedTasks": count - len({row["taskId"] for row in rows if row["taskId"]}),
        "acceptedMs": sorted(row["acceptedMs"] for row in rows),
        "terminalMs": sorted(row["terminalMs"] for row in rows if row["terminalMs"]),
        "errors": [row for row in rows if row["status"] != 202 or row["terminalStatus"] != "completed"],
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--imports", type=int, default=8)
    parser.add_argument("--same-account", type=int, default=20)
    parser.add_argument("--per-account", type=int, default=5)
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))

    started = time.time()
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
    summary = {
        key: {inner: value for inner, value in report[key].items() if inner != "rows"}
        for key in ("sameFileImports", "sameAccountPredictions", "multiAccountPredictions")
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
