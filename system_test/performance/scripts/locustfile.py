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

CONTEXT_PATH = Path(os.environ.get("PERF_CONTEXT", "D:/tmp/jit-perf-env/context.json"))
CONTEXT: dict[str, Any] = json.loads(CONTEXT_PATH.read_text(encoding="utf-8"))
HOST = os.environ.get("PERF_HOST", CONTEXT["baseUrl"])
MODEL = next(
    item for item in CONTEXT["models"]
    if item["method"] == "logistic-regression-l2-v1"
    and item["schema"] == "openstack-six-v1"
)
USER_SESSIONS = CONTEXT["perUser"]
SESSION_CYCLE = itertools.cycle(USER_SESSIONS)
REQUEST_LOG = os.environ.get("PERF_REQUEST_LOG")
_request_rows: list[dict[str, Any]] = []


if REQUEST_LOG:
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

    @events.test_stop.add_listener
    def _flush(environment, **kwargs):  # noqa: ANN001
        Path(REQUEST_LOG).parent.mkdir(parents=True, exist_ok=True)
        Path(REQUEST_LOG).write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in _request_rows),
            encoding="utf-8",
        )


class PredictionUser(HttpUser):
    """One signed-in user browsing and scoring through the real HTTP API."""

    host = HOST
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        session = next(SESSION_CYCLE)
        self.client.cookies.set("jit_user_session", session["cookie"], path="/api")
        self.username = session["username"]
        self.dataset_version = session["datasetVersion"]
        self.batch = session["batch"]

    @task(70)
    def single_prediction(self) -> None:
        body = {
            "modelId": MODEL["modelId"],
            "threshold": 0.5,
            "source": {
                "kind": "dataset",
                "datasetVersion": self.dataset_version,
                "recordId": random.choice(self.batch["sampleRecordIds"]),
            },
        }
        with self.client.post(
            "/api/v1/user/prediction-batches/single",
            json=body,
            name="/api/v1/user/prediction-batches/single",
            catch_response=True,
            timeout=60,
        ) as response:
            if response.status_code != 201:
                response.failure(f"status {response.status_code}: {response.text[:160]}")
                return
            payload = response.json()
            if payload.get("model", {}).get("modelId") != MODEL["modelId"]:
                response.failure("model identity changed in response")
            elif payload.get("counts", {}).get("records") != 1:
                response.failure("single prediction did not return exactly one record")

    @task(20)
    def result_page(self) -> None:
        limit = 50
        maximum = max(0, self.batch["records"] - limit)
        offset = random.randrange(0, maximum + 1, limit) if maximum else 0
        with self.client.get(
            f"/api/v1/user/prediction-batches/{self.batch['batchId']}",
            params={"limit": limit, "offset": offset, "sort": "risk"},
            name="/api/v1/user/prediction-batches/{batchId}",
            catch_response=True,
            timeout=60,
        ) as response:
            if response.status_code != 200:
                response.failure(f"status {response.status_code}: {response.text[:160]}")
                return
            payload = response.json()
            if payload.get("batchId") != self.batch["batchId"]:
                response.failure("batch identity changed")
            elif payload.get("counts", {}).get("records") != self.batch["records"]:
                response.failure("history record count changed")
            elif len(payload.get("records", [])) > limit:
                response.failure("page returned more records than requested")

    @task(10)
    def history(self) -> None:
        with self.client.get(
            "/api/v1/user/prediction-batches",
            params={"limit": 30, "offset": 0},
            name="/api/v1/user/prediction-batches",
            catch_response=True,
            timeout=60,
        ) as response:
            if response.status_code != 200:
                response.failure(f"status {response.status_code}: {response.text[:160]}")
                return
            payload = response.json()
            if not isinstance(payload.get("batches"), list):
                response.failure("history payload has no batch list")
            elif payload.get("total", 0) < 1:
                response.failure("history list is empty")
