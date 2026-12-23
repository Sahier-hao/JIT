# ============================================================================
# 【中文导读】Locust 负载测试场景定义（服务端性能测试 · 负载测试核心）
# ----------------------------------------------------------------------------
# 用途：
#   用 Locust 虚拟用户模拟“已登录普通用户”的三种真实业务操作，为负载阶段
#   （run_load.py）提供压力流量与逐请求计时数据。
#
# 所属环节：
#   服务端性能测试的“负载测试（load）”一环；同时也会在压力测试（stress.py）
#   的每个阶梯档位中被重复调用。
#
# 流量配比（Locust task 权重，总权重 100）：
#   70  —— 单条预测：基于固定 1,853 行数据集随机选一条记录，写库并生成内联解释；
#   20  —— 预测结果页：读取固定 1,853 行批次的某一页（每页 50 条，按风险排序）；
#   10  —— 历史列表：读取最近的预测批次列表（limit=30）。
#
# 关键设计：
#   1. 每个虚拟用户在 on_start 中从 context.json 的 perUser 列表“借用”一个预先
#      签发的账号会话（Cookie），按 6 个账号循环轮询；不现场登录，避免登录接口
#      按客户端 IP 限流干扰压测数据。
#   2. wait_time = between(0.5, 1.5)：每次任务之间随机等待 0.5~1.5 秒，模拟
#      真实用户的思考/阅读间隔。
#   3. 业务断言不只检查 HTTP 状态码，还检查返回的模型身份、批次身份、记录数、
#      分页上限等业务语义；不满足时调用 response.failure() 记为失败请求。
#
# 前置条件：
#   prepare_environment.py 已建好隔离环境、隔离服务已启动、provision.py 已生成
#   context.json（含 baseUrl、models、perUser 会话与批次信息）。
#
# 依赖库：
#   locust 2.48.0（HttpUser / task / events），其余为 Python 标准库。
#
# 运行方式：
#   通常由 run_load.py 以无头模式启动，无需手动执行：
#     backend/.venv/Scripts/python.exe system_test/performance/scripts/run_load.py \
#       --label load-10 --users 10 --spawn-rate 10 --duration 10m \
#       --context <TMP>/jit-perf-env/context.json --port 18080
#   也可以直接用 Locust 无头运行（需先设置环境变量 PERF_CONTEXT 或使用默认路径）：
#     backend/.venv/Scripts/python.exe -m locust \
#       -f system_test/performance/scripts/locustfile.py \
#       --headless -u 10 -r 10 -t 10m --host http://127.0.0.1:18080
# ============================================================================
"""Locust load profile for the JIT prediction user journey.

Traffic mix (weights):
  70  single prediction from the fixed 1,853-row dataset (write + inline explanation)
  20  prediction result page: one page of the fixed 1,853-row batch (read)
  10  history list: recent prediction batches (read)

Every virtual user borrows one pre-issued account session from ``context.json``;
the login rate limiter is per client IP and would otherwise distort the load.
Assertions check the response identity, not only the HTTP status.

Environment:
  PERF_CONTEXT   path to context.json (default D:/tmp/jit-perf-env/context.json)
  PERF_HOST      service base URL override (default from context)
"""
from __future__ import annotations

import itertools
import json
import os
import random
import time
from pathlib import Path
from typing import Any

from locust import HttpUser, between, events, task

# ---- 配置读取：从 context.json 读取服务地址、被测模型、测试账号会话 ----
# context.json 由 provision.py 生成，路径可用环境变量 PERF_CONTEXT 覆盖。
CONTEXT_PATH = Path(os.environ.get("PERF_CONTEXT", "D:/tmp/jit-perf-env/context.json"))
CONTEXT: dict[str, Any] = json.loads(CONTEXT_PATH.read_text(encoding="utf-8"))
# 被测服务基址：默认取 context.json 的 baseUrl，可用 PERF_HOST 覆盖。
HOST = os.environ.get("PERF_HOST", CONTEXT["baseUrl"])
# 固定选择一个“逻辑回归 + OpenStack 六字段”的经典模型，保证每轮压测的模型身份可复现。
MODEL = next(
    item for item in CONTEXT["models"]
    if item["method"] == "logistic-regression-l2-v1"
    and item["schema"] == "openstack-six-v1"
)
# 预签发的测试账号列表（默认 6 个），每个账号带有登录 Cookie、数据集版本与批次信息。
USER_SESSIONS = CONTEXT["perUser"]
# itertools.cycle：虚拟用户启动时依次取下一个账号，用完后从头循环，实现账号轮询。
SESSION_CYCLE = itertools.cycle(USER_SESSIONS)
# 可选：设置 PERF_REQUEST_LOG 后，把每条请求的明细收集到内存，压测结束时落盘为 JSONL。
REQUEST_LOG = os.environ.get("PERF_REQUEST_LOG")
_request_rows: list[dict[str, Any]] = []


if REQUEST_LOG:
    # Locust 事件监听器 1：每完成一条请求就记录时间戳、接口名、耗时、长度、状态码与异常。
    # 这份原始明细交给 run_load.py 用“最近秩法”重新计算分位数（不依赖 Locust 内置统计口径）。
    @events.request.add_listener
    def _collect(request_type, name, response_time, response_length, exception, **kwargs):  # noqa: ANN001
        response = kwargs.get("response")
        _request_rows.append({
            "timestamp": time.time(),
            "requestType": request_type,
            "name": name,
            "responseTimeMs": response_time,
            "responseLength": response_length,
            "status": getattr(response, "status_code", None),
            "exception": str(exception) if exception else None,
        })

    # Locust 事件监听器 2：压测停止时把所有请求明细写成按行分隔的 JSON 文件（JSONL）。
    @events.test_stop.add_listener
    def _flush(environment, **kwargs):  # noqa: ANN001
        Path(REQUEST_LOG).parent.mkdir(parents=True, exist_ok=True)
        Path(REQUEST_LOG).write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in _request_rows),
            encoding="utf-8",
        )


# 虚拟用户类：Locust 会按 --users 启动多个实例，每个实例反复执行三个 @task 方法。
class PredictionUser(HttpUser):
    """One signed-in user browsing and scoring through the real HTTP API."""

    host = HOST
    # 每个任务执行完后随机等待 0.5~1.5 秒（思考时间），避免虚拟用户无间隔地打满请求。
    wait_time = between(0.5, 1.5)

    # 虚拟用户启动时执行一次：轮询借用一个预签发账号的会话 Cookie，并记住它的数据集与批次。
    def on_start(self) -> None:
        session = next(SESSION_CYCLE)
        # Cookie 只在 /api 路径下生效，与真实登录后的会话作用域保持一致。
        self.client.cookies.set("jit_user_session", session["cookie"], path="/api")
        self.username = session["username"]
        self.dataset_version = session["datasetVersion"]
        self.batch = session["batch"]

    # 任务 1（权重 70/100）：单条预测 —— 写操作 + 内联解释生成。
    @task(70)
    def single_prediction(self) -> None:
        # 请求体：指定模型与阈值 0.5，从测试批次的合法样本记录里随机挑一条作为数据源。
        body = {
            "modelId": MODEL["modelId"],
            "threshold": 0.5,
            "source": {
                "kind": "dataset",
                "datasetVersion": self.dataset_version,
                "recordId": random.choice(self.batch["sampleRecordIds"]),
            },
        }
        # catch_response=True：由代码自己判定成功/失败，失败时调用 response.failure()。
        with self.client.post(
            "/api/v1/user/prediction-batches/single",
            json=body,
            name="/api/v1/user/prediction-batches/single",
            catch_response=True,
            timeout=60,
        ) as response:
            # 业务断言 1：单条预测创建成功应返回 201。
            if response.status_code != 201:
                response.failure(f"status {response.status_code}: {response.text[:160]}")
                return
            payload = response.json()
            # 业务断言 2：响应回传的模型身份必须与请求的模型一致（防止被静默替换模型）。
            if payload.get("model", {}).get("modelId") != MODEL["modelId"]:
                response.failure("model identity changed in response")
            # 业务断言 3：单条预测批次恰好包含 1 条记录。
            elif payload.get("counts", {}).get("records") != 1:
                response.failure("single prediction did not return exactly one record")

    # 任务 2（权重 20/100）：预测结果页分页读取 —— 纯读操作。
    @task(20)
    def result_page(self) -> None:
        limit = 50
        # 按 50 对齐随机挑一个合法 offset，覆盖 1,853 条批次的各个分页位置。
        maximum = max(0, self.batch["records"] - limit)
        offset = random.randrange(0, maximum + 1, limit) if maximum else 0
        with self.client.get(
            f"/api/v1/user/prediction-batches/{self.batch['batchId']}",
            params={"limit": limit, "offset": offset, "sort": "risk"},
            # name 使用归一化模板，避免不同 batchId 在统计报表里被当成不同接口。
            name="/api/v1/user/prediction-batches/{batchId}",
            catch_response=True,
            timeout=60,
        ) as response:
            # 业务断言 1：分页查询成功返回 200。
            if response.status_code != 200:
                response.failure(f"status {response.status_code}: {response.text[:160]}")
                return
            payload = response.json()
            # 业务断言 2：返回的批次身份必须是本账号的固定批次。
            if payload.get("batchId") != self.batch["batchId"]:
                response.failure("batch identity changed")
            # 业务断言 3：批次总记录数始终保持 1,853 条。
            elif payload.get("counts", {}).get("records") != self.batch["records"]:
                response.failure("history record count changed")
            # 业务断言 4：单页返回条数不能超过请求的 limit。
            elif len(payload.get("records", [])) > limit:
                response.failure("page returned more records than requested")

    # 任务 3（权重 10/100）：历史批次列表 —— 纯读操作。
    @task(10)
    def history(self) -> None:
        with self.client.get(
            "/api/v1/user/prediction-batches",
            params={"limit": 30, "offset": 0},
            name="/api/v1/user/prediction-batches",
            catch_response=True,
            timeout=60,
        ) as response:
            # 业务断言 1：列表查询成功返回 200。
            if response.status_code != 200:
                response.failure(f"status {response.status_code}: {response.text[:160]}")
                return
            payload = response.json()
            # 业务断言 2：返回体中必须包含 batches 列表。
            if not isinstance(payload.get("batches"), list):
                response.failure("history payload has no batch list")
            # 业务断言 3：历史列表不能为空（provision.py 已预先创建至少一个批次）。
            elif payload.get("total", 0) < 1:
                response.failure("history list is empty")
