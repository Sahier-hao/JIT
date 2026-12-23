# ============================================================================
# 【中文导读】通过公开 HTTP 接口准备隔离性能环境的数据与会话（环境准备第 2 步）
# ----------------------------------------------------------------------------
# 用途：
#   面向已经启动的隔离服务（默认 http://127.0.0.1:18080），只走公开 HTTP API：
#     1) 在临时库中创建首个管理员（已存在时登录）；
#     2) 把全部 state=ready 的模型设置为对普通用户共享可用；
#     3) 注册 N 个普通测试账号（默认 6 个：perf-user-1..6；已存在则登录，
#        遇到 429 登录限流会等待 61 秒重试，因为限流窗口按客户端 IP 计算）；
#     4) 每个账号通过导入接口导入固定 1,853 行 CSV（同名数据集已存在时复用版本），
#        并为每个账号创建一条全量预测批次作为固定历史列表与样本记录来源；
#     5) 写出 <root>/context.json，供 locustfile/run_load/burst/nfr01/前端脚本读取。
#   脚本不触碰默认 catalog 数据库或默认服务，也不启动服务。
#
# 安全提示：
#   context.json 包含每个测试账号的会话 Cookie（临时凭据），严禁归档或提交到仓库。
#
# 所属环节：
#   服务端性能测试环境准备第 2 步（需先运行 prepare_environment.py 并启动隔离服务）。
#
# 依赖库：
#   httpx（HTTP 客户端）、标准库；账号口令从环境变量读取。
#
# 前置环境变量：
#   PERF_ADMIN_PASSWORD、PERF_USER_PASSWORD（一次性测试账号口令）。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/provision.py \
#     --root <TMP>/jit-perf-env --base-url http://127.0.0.1:18080
# ============================================================================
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

# 固定管理员用户名与数据集名前缀；两个口令从环境变量读取，不写死在代码里。
ADMIN_USER = "perf-admin"
ADMIN_PASSWORD = os.environ.get("PERF_ADMIN_PASSWORD", "")
USER_PASSWORD = os.environ.get("PERF_USER_PASSWORD", "")
DATASET_NAME = "perf-history-1853"


# 创建 httpx 客户端（超时 120 秒），后续所有请求复用同一个客户端并自动保持 Cookie。
def _client(base_url: str) -> httpx.Client:
    return httpx.Client(base_url=base_url, timeout=120.0)


# 断言 HTTP 状态码等于期望值，否则立即终止并打印响应片段；成功时返回 JSON 响应体。
def _expect(response: httpx.Response, status: int, label: str) -> dict[str, Any]:
    if response.status_code != status:
        raise SystemExit(f"{label} failed: {response.status_code} {response.text[:300]}")
    return response.json()


# 管理员会话：先尝试 setup 创建首个管理员；返回 409 表示已初始化，则改为 login 登录。
def _admin(base_url: str) -> httpx.Client:
    client = _client(base_url)
    response = client.post("/api/admin/setup", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD})
    if response.status_code == 409:
        response = client.post("/api/admin/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD})
    if response.status_code not in (200, 201):
        raise SystemExit(f"admin session failed: {response.status_code} {response.text[:300]}")
    return client


# 把所有 state=ready 的模型通过管理员接口设置为 shared=true（对普通用户可见可用），
# 返回 ready 模型列表供汇总统计。
def _open_models(admin: httpx.Client) -> list[dict[str, Any]]:
    models = admin.get("/api/v1/models").json()["models"]
    for model in models:
        if model.get("state") != "ready":
            continue
        response = admin.put(f"/api/v1/models/{model['modelId']}/sharing", json={"shared": True})
        if response.status_code != 200:
            raise SystemExit(f"sharing failed for {model['modelId']}: {response.text[:200]}")
    return [model for model in models if model.get("state") == "ready"]


# 注册或登录普通测试账号 perf-user-<index>，返回带会话 Cookie 的客户端与用户名。
def _user_client(base_url: str, index: int) -> tuple[httpx.Client, str]:
    username = f"perf-user-{index}"
    client = _client(base_url)
    response = client.post("/api/user/register", json={"username": username, "password": USER_PASSWORD})
    if response.status_code == 409:
        response = client.post("/api/user/login", json={"username": username, "password": USER_PASSWORD})
        if response.status_code == 429:
            # Login rate limiting is per client IP; a rerun waits for the one-minute window.
            # 登录限流按客户端 IP 计算：重跑时若命中 429，等待一个完整的 1 分钟窗口再重试。
            time.sleep(61)
            response = client.post("/api/user/login", json={"username": username, "password": USER_PASSWORD})
    if response.status_code not in (200, 201):
        raise SystemExit(f"user {username} session failed: {response.status_code} {response.text[:200]}")
    return client, username


# 幂等导入固定数据集：先列出该用户已有数据集，同名则直接复用其版本；
# 否则提交导入（期望 202），每 0.5 秒轮询一次任务，最多 240 次（约 2 分钟）直到终态，
# 要求最终 completed，返回数据版本号与是否复用标记。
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


# 在已导入的数据集上创建一条全量预测批次（期望 201），记录创建耗时；
# 再从 /api/v1/user/prediction-samples 取最多 100 个合法记录 ID，供单条预测随机抽取。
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
    # 参数：--root 临时环境根（读取 fixture 并写出 context.json）；--base-url 隔离服务地址；
    # --users 测试账号数量（默认 6）；--fixture 可选覆盖 CSV 夹具路径。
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

    # 步骤 1：建立管理员会话并开放所有 ready 模型。
    admin = _admin(options.base_url)
    ready = _open_models(admin)

    # 步骤 2：注册/登录所有普通测试账号。
    sessions: list[dict[str, Any]] = []
    clients: list[httpx.Client] = []
    users: list[str] = []
    for index in range(1, options.users + 1):
        client, username = _user_client(options.base_url, index)
        clients.append(client)
        users.append(username)
    # 步骤 3：用第一个账号的视角选择统一的被测模型：
    # 优先“逻辑回归 + openstack-six-v1”，找不到就退回第一个共享模型。
    model_owner = clients[0]
    shared_models = model_owner.get("/api/v1/user/prediction-models").json()["models"]
    chosen_model = next(
        (model for model in shared_models
         if model["method"] == "logistic-regression-l2-v1" and model["featureSchemaVersion"] == "openstack-six-v1"),
        shared_models[0],
    )
    # 步骤 4：逐个账号导入固定 CSV 并创建全量预测批次。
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
    # 步骤 5：组装 context.json（测试脚本的统一入口配置；含临时会话 Cookie，不得归档提交）。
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
