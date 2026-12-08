"""Provision the isolated performance environment through public HTTP APIs.

The script never touches the default catalog database or the default service.
It creates the first administrator in the temporary database, opens every ready
model to users, registers test accounts, imports the fixed 1,853-row CSV through
``POST /api/v1/user/dataset-imports`` and creates one full prediction batch used
as the fixed history list. The resulting ``context.json`` is written under the
temporary root and contains session cookies, so it must not be archived.

Usage:
    backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py \
        --root D:/tmp/jit-perf-env --base-url http://127.0.0.1:18080
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import httpx

ADMIN_USER = "perf-admin"
ADMIN_PASSWORD = os.environ.get("PERF_ADMIN_PASSWORD", "")
USER_PASSWORD = os.environ.get("PERF_USER_PASSWORD", "")
DATASET_NAME = "perf-history-1853"


def _client(base_url: str) -> httpx.Client:
    return httpx.Client(base_url=base_url, timeout=120.0)


def _expect(response: httpx.Response, status: int, label: str) -> dict[str, Any]:
    if response.status_code != status:
        raise SystemExit(f"{label} failed: {response.status_code} {response.text[:300]}")
    return response.json()


def _admin(base_url: str) -> httpx.Client:
    client = _client(base_url)
    response = client.post("/api/admin/setup", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD})
    if response.status_code == 409:
        response = client.post("/api/admin/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD})
    if response.status_code not in (200, 201):
        raise SystemExit(f"admin session failed: {response.status_code} {response.text[:300]}")
    return client


def _open_models(admin: httpx.Client) -> list[dict[str, Any]]:
    models = admin.get("/api/v1/models").json()["models"]
    for model in models:
        if model.get("state") != "ready":
            continue
        response = admin.put(f"/api/v1/models/{model['modelId']}/sharing", json={"shared": True})
        if response.status_code != 200:
            raise SystemExit(f"sharing failed for {model['modelId']}: {response.text[:200]}")
    return [model for model in models if model.get("state") == "ready"]


def _user_client(base_url: str, index: int) -> tuple[httpx.Client, str]:
    username = f"perf-user-{index}"
    client = _client(base_url)
    response = client.post("/api/user/register", json={"username": username, "password": USER_PASSWORD})
    if response.status_code == 409:
        response = client.post("/api/user/login", json={"username": username, "password": USER_PASSWORD})
        if response.status_code == 429:
            # Login rate limiting is per client IP; a rerun waits for the one-minute window.
            time.sleep(61)
            response = client.post("/api/user/login", json={"username": username, "password": USER_PASSWORD})
    if response.status_code not in (200, 201):
        raise SystemExit(f"user {username} session failed: {response.status_code} {response.text[:200]}")
    return client, username


def _import_dataset(user: httpx.Client, fixture: Path, dataset_name: str) -> dict[str, Any]:
    existing = user.get("/api/v1/user/datasets").json().get("datasets", [])
    for item in existing:
        if item.get("dataset") == dataset_name:
            return {"version": item["version"], "reused": True}
    response = user.post(
        "/api/v1/user/dataset-imports",
        params={
            "format": "csv",
            "filename": fixture.name,
            "schema": "openstack-six-v1",
            "dataset": dataset_name,
        },
        content=fixture.read_bytes(),
        headers={"content-type": "text/csv"},
    )
    _expect(response, 202, "dataset import start")
    task_id = response.json()["taskId"]
    for _ in range(240):
        task = user.get(f"/api/v1/user/dataset-imports/{task_id}").json()
        if task.get("status") in ("completed", "failed", "interrupted"):
            break
        time.sleep(0.5)
    if task.get("status") != "completed":
        raise SystemExit(f"dataset import did not complete: {json.dumps(task, ensure_ascii=False)[:400]}")
    return {"version": task["versions"][0]["version"], "reused": False, "task": task}


def _create_batch(user: httpx.Client, version: str, chosen: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    batch = _expect(
        user.post(
            "/api/v1/user/prediction-batches",
            json={"datasetVersion": version, "modelId": chosen["modelId"], "threshold": 0.5},
        ),
        201,
        "full prediction batch",
    )
    elapsed = time.perf_counter() - started
    samples = user.get(
        "/api/v1/user/prediction-samples",
        params={"datasetVersion": version, "limit": 100},
    ).json()["samples"]
    return {
        "batchId": batch["batchId"],
        "modelId": chosen["modelId"],
        "modelName": chosen["name"],
        "records": batch["counts"]["records"],
        "createSeconds": round(elapsed, 3),
        "sampleRecordIds": [item["recordId"] for item in samples],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:18080")
    parser.add_argument("--users", type=int, default=6)
    parser.add_argument("--fixture", type=Path, default=None)
    options = parser.parse_args()
    if not ADMIN_PASSWORD or not USER_PASSWORD:
        raise SystemExit("set PERF_ADMIN_PASSWORD and PERF_USER_PASSWORD for the disposable test accounts")

    fixture = options.fixture or options.root / "fixtures" / "openstack-test-1853.csv"
    if not fixture.is_file():
        raise SystemExit(f"fixture missing: {fixture}")

    admin = _admin(options.base_url)
    ready = _open_models(admin)

    sessions: list[dict[str, Any]] = []
    clients: list[httpx.Client] = []
    users: list[str] = []
    for index in range(1, options.users + 1):
        client, username = _user_client(options.base_url, index)
        clients.append(client)
        users.append(username)
    model_owner = clients[0]
    shared_models = model_owner.get("/api/v1/user/prediction-models").json()["models"]
    chosen_model = next(
        (model for model in shared_models
         if model["method"] == "logistic-regression-l2-v1" and model["featureSchemaVersion"] == "openstack-six-v1"),
        shared_models[0],
    )
    per_user: list[dict[str, Any]] = []
    for index, client in enumerate(clients, start=1):
        dataset_name = f"{DATASET_NAME}-u{index}"
        imported = _import_dataset(client, fixture, dataset_name)
        batch = _create_batch(client, imported["version"], chosen_model)
        per_user.append({
            "username": users[index - 1],
            "datasetName": dataset_name,
            "datasetVersion": imported["version"],
            "importReused": imported["reused"],
            "batch": batch,
            "cookie": client.cookies.get("jit_user_session"),
        })
        sessions.append({"username": users[index - 1], "cookie": per_user[-1]["cookie"]})
    owner = per_user[0]
    models = model_owner.get("/api/v1/user/prediction-models").json()["models"]
    context = {
        "kind": "sprint3-performance-context",
        "baseUrl": options.base_url,
        "root": str(options.root.resolve()),
        "artifactRoot": str((options.root / "artifacts").resolve()),
        "database": str((options.root / "catalog.sqlite3").resolve()),
        "fixedDataset": {
            "name": owner["datasetName"],
            "version": owner["datasetVersion"],
            "fixture": str(fixture.resolve()),
            "rows": owner["batch"]["records"],
            "importReused": owner["importReused"],
        },
        "historyBatch": owner["batch"],
        "perUser": per_user,
        "models": [
            {
                "modelId": item["modelId"],
                "name": item["name"],
                "method": item["method"],
                "schema": item["featureSchemaVersion"],
                "shared": item["shared"],
            }
            for item in models
        ],
        "sessions": sessions,
        "readyModelCount": len(ready),
    }
    (options.root / "context.json").write_text(
        json.dumps(context, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    summary = {
        "readyModels": len(ready),
        "visibleModels": len(models),
        "users": len(per_user),
        "datasetVersion": owner["datasetVersion"],
        "datasetRows": owner["batch"]["records"],
        "batchCreateSeconds": owner["batch"]["createSeconds"],
        "historyBatchId": owner["batch"]["batchId"],
        "sessions": len(sessions),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"context written to {options.root / 'context.json'}")


if __name__ == "__main__":
    main()
