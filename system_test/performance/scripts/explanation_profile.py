"""Separate inference, explanation and persistence cost for single predictions.

Runs in-process against the isolated catalog (no HTTP), so the numbers describe
server work rather than client/network latency. For one classic and one deep
model it measures:

  * model inference through the same ``predict_risks`` path
  * the occlusion explanation called for a single record
  * a full single-prediction save with explanations
  * the same save with explanations disabled (monkeypatched)

Usage:
    backend/.venv/Scripts/python.exe explanation_profile.py --context D:/tmp/jit-perf-env/context.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND))

from jit_baseline.catalog_storage import CatalogStorage  # noqa: E402
from jit_baseline.ml.catalog import ModelCatalog  # noqa: E402
from jit_baseline.ml.model import predict_risks  # noqa: E402
from jit_baseline.services.user_predictions import UserPredictionService  # noqa: E402

RESULTS = HERE.parent / "results"


def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


def summary(values: list[float]) -> dict[str, Any]:
    return {
        "samples": len(values),
        "meanMs": round(statistics.mean(values), 2) if values else None,
        "p50Ms": round(nearest_rank(values, 50), 2) if values else None,
        "p95Ms": round(nearest_rank(values, 95), 2) if values else None,
        "maxMs": round(max(values), 2) if values else None,
    }


def measure_model(context: dict[str, Any], model: dict[str, Any], samples: int) -> dict[str, Any]:
    storage = CatalogStorage(Path(context["database"]))
    catalog = ModelCatalog(storage, Path(context["artifactRoot"]))
    service = UserPredictionService(storage, catalog)
    user = context["perUser"][0]
    snapshot, payload, names = service._visible_model(user["username"], model["modelId"])
    directory = catalog.model_directory(model["modelId"])
    record_id = user["batch"]["sampleRecordIds"][0]
    record = storage.commit(user["datasetVersion"], record_id)
    if record is None:
        raise SystemExit(f"record not found: {record_id}")
    feature_map = record.get("features") or {}
    vector = [feature_map[name] for name in names]

    inference = []
    for _ in range(samples):
        started = time.perf_counter()
        predict_risks(snapshot.model, [{"features": vector}], snapshot.schema)
        inference.append((time.perf_counter() - started) * 1000)

    baseline = {}
    from jit_baseline.ml import attribution
    partition_ids = attribution.training_partition_ids(directory)
    baseline_version = payload.get("artifactDatasetVersion") or user["datasetVersion"]
    baseline = attribution.feature_baseline(storage, baseline_version, names, partition_ids)
    predictor = lambda values: predict_risks(snapshot.model, [{"features": values}], snapshot.schema)
    explanation = []
    for _ in range(samples):
        started = time.perf_counter()
        attribution.explain(predictor, vector, baseline, names)
        explanation.append((time.perf_counter() - started) * 1000)

    with_explanation = []
    for index in range(samples):
        started = time.perf_counter()
        service.create_single_dataset(
            user["username"], user["datasetVersion"], {"schemaName": model["schema"]},
            model["modelId"], record_id,
        )
        with_explanation.append((time.perf_counter() - started) * 1000)

    original = service._explanations
    service._explanations = lambda *args, **kwargs: {
        "items": {}, "recorded": 0, "failed": 0, "limitations": [],
    }
    without_explanation = []
    try:
        for _ in range(samples):
            started = time.perf_counter()
            service.create_single_dataset(
                user["username"], user["datasetVersion"], {"schemaName": model["schema"]},
                model["modelId"], record_id,
            )
            without_explanation.append((time.perf_counter() - started) * 1000)
    finally:
        service._explanations = original
    return {
        "modelId": model["modelId"],
        "name": model["name"],
        "method": model["method"],
        "schema": model["schema"],
        "samples": samples,
        "inference": summary(inference),
        "explanation": summary(explanation),
        "saveWithExplanation": summary(with_explanation),
        "saveWithoutExplanation": summary(without_explanation),
        "explanationOverheadMeanMs": round(
            statistics.mean(with_explanation) - statistics.mean(without_explanation), 2
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--samples", type=int, default=30)
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    openstack = [item for item in context["models"] if item["schema"] == "openstack-six-v1"]
    classic = next(item for item in openstack if item["method"] == "logistic-regression-l2-v1")
    deep = next(item for item in openstack if item["method"] == "ft-transformer-v1")
    report = {
        "kind": "explanation-profile",
        "measuredAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "samplesPerModel": options.samples,
        "models": [measure_model(context, classic, options.samples),
                   measure_model(context, deep, options.samples)],
    }
    output = RESULTS / "nfr01" / "explanation.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
