# ============================================================================
# 【中文导读】异步数据集导入负载测试（服务端性能测试 · 异步导入负载）
# ----------------------------------------------------------------------------
# 用途：
#   让 4 个测试账号分 2 轮、每轮同时向同一份 1,853 行 CSV 发起导入（每个账号用
#   唯一数据集名，因此创建的是 4 个独立任务，而不是同文件幂等复用）；第一轮所有
#   任务都到达终态后才开始第二轮。用 threading.Barrier 让每轮账号同时起跑。
#   报告把耗时拆成两段：
#     - 受理延迟 acceptanceMs：POST 提交 -> 返回 202（任务已入队）；
#     - 终态延迟 terminalMs：POST 提交 -> 任务 completed/failed（真正处理完成）。
#   同时记录实际写入行数（rowsWritten）、状态码、终态与错误，验证产品“全局最多
#   4 个活跃导入任务”的配额约束（默认 --accounts 4）。
#
# 所属环节：
#   服务端性能测试的“异步导入负载”一环（对应用例 S-PERF-LOAD-06）。
#
# 依赖库：
#   httpx（HTTP 客户端）、标准库 threading。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/import_load.py \
#     --context <TMP>/jit-perf-env/context.json
#
# 输出物：
#   system_test/performance/results/import-load/report.json
# ============================================================================
"""Measure asynchronous dataset import acceptance and task-to-terminal time.

Each of the available test accounts submits two uniquely named imports of the
same fixed 1,853-row CSV. The first round starts all accounts together; the
second round starts after all first-round tasks reach a terminal state. The
report separates acceptance latency (POST -> 202) from terminal latency
(POST -> completed/failed), and records actual rows written and task errors.

Usage:
    backend/.venv/Scripts/python.exe import_load.py --context D:/tmp/jit-perf-env/context.json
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


# 创建带会话 Cookie（仅 /api 路径生效）的 httpx 客户端。
def _client(context: dict[str, Any], cookie: str) -> httpx.Client:
    client = httpx.Client(base_url=context["baseUrl"], timeout=120.0)
    client.cookies.set("jit_user_session", cookie, path="/api")
    return client


# 为一个账号执行一次完整导入：提交 CSV -> 记录受理耗时 acceptedMs ->
# 若是 202 则每 0.2 秒轮询任务直到终态（最多 180 秒）-> 记录终态耗时 terminalMs
# 与写入行数 rows（取第一个版本的 records 字段）。
def _import_one(context: dict[str, Any], user: dict[str, Any], fixture: Path,
                name: str) -> dict[str, Any]:
    blob = fixture.read_bytes()
    client = _client(context, user["cookie"])
    started = time.perf_counter()
    response = client.post(
        "/api/v1/user/dataset-imports",
        params={
            "format": "csv", "filename": fixture.name,
            "schema": "openstack-six-v1", "dataset": name,
        },
        content=blob,
        headers={"content-type": "text/csv"},
    )
    accepted_ms = (time.perf_counter() - started) * 1000
    body = response.json()
    task_id = body.get("taskId")
    terminal = None
    if response.status_code == 202 and task_id:
        deadline = time.perf_counter() + 180
        while time.perf_counter() < deadline:
            task = client.get(f"/api/v1/user/dataset-imports/{task_id}").json()
            if task.get("status") in ("completed", "failed", "interrupted"):
                terminal = task
                break
            time.sleep(0.2)
    client.close()
    return {
        "username": user["username"],
        "dataset": name,
        "status": response.status_code,
        "taskId": task_id,
        "acceptedMs": round(accepted_ms, 2),
        "terminalStatus": terminal.get("status") if terminal else None,
        "terminalMs": round((time.perf_counter() - started) * 1000, 2) if terminal else None,
        "rows": (terminal.get("versions") or [{}])[0].get("records") if terminal else None,
        "error": body.get("error", {}).get("code") if isinstance(body.get("error"), dict) else None,
        "terminalError": (terminal or {}).get("error"),
    }


def main() -> None:
    # 参数：--rounds 轮数（默认 2）；--accounts 每轮并发账号数（默认 4，与产品全局最多 4 个活跃导入任务一致）。
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--accounts", type=int, default=4,
                        help="the product allows four active import tasks globally")
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    fixture = Path(context["fixedDataset"]["fixture"])
    users = context["perUser"][:options.accounts]
    rows: list[dict[str, Any]] = []
    round_walls: list[float] = []
    for round_index in range(1, options.rounds + 1):
        # 每轮新建一个发令栏，让本轮所有账号在线程就绪后同时发起导入。
        barrier = threading.Barrier(len(users))
        started = time.perf_counter()

        # 默认参数 index=round_index 用于把轮次编号固化到当前闭包里，避免被后续循环覆盖。
        def run(user: dict[str, Any], index: int = round_index) -> None:
            barrier.wait()
            # 数据集名带轮次与用户名，保证每次都是独立命名（不触发同文件幂等复用）。
            rows.append(_import_one(
                context, user, fixture, f"perf-import-run{index}-{user['username']}",
            ))

        threads = [threading.Thread(target=run, args=(user,)) for user in users]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        # 记录本轮从一起发令到最后一个账号到达终态的墙钟耗时（毫秒）。
        round_walls.append(round((time.perf_counter() - started) * 1000, 2))
    accepted = [row["acceptedMs"] for row in rows]
    terminal = [row["terminalMs"] for row in rows if row["terminalMs"] is not None]
    report = {
        "kind": "dataset-import-load",
        "measuredAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "fixture": str(fixture),
        "rowsPerImport": 1853,
        "rounds": options.rounds,
        "accounts": len(users),
        "requests": len(rows),
        "roundWallMs": round_walls,
        "acceptanceMs": {
            "mean": round(sum(accepted) / len(accepted), 2) if accepted else None,
            "p95": round(nearest_rank(accepted, 95), 2) if accepted else None,
            "max": max(accepted) if accepted else None,
        },
        "terminalMs": {
            "mean": round(sum(terminal) / len(terminal), 2) if terminal else None,
            "p95": round(nearest_rank(terminal, 95), 2) if terminal else None,
            "max": max(terminal) if terminal else None,
        },
        "statuses": sorted({row["status"] for row in rows}),
        "terminalStatuses": sorted({row["terminalStatus"] for row in rows if row["terminalStatus"]}),
        "rowsWritten": sorted({row["rows"] for row in rows if row["rows"] is not None}),
        "errors": [row for row in rows if row["status"] != 202 or row["terminalStatus"] != "completed"],
        "detail": rows,
    }
    output = RESULTS / "import-load" / "report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in
                      ("requests", "roundWallMs", "acceptanceMs", "terminalMs", "terminalStatuses", "errors")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
