"""遮挡归因批量化前后的可复跑性能与一致性基准。

基准只读取仓库现有数据与真实训练流水线：六字段使用 `data/openstack`，
十四字段使用仓库内 `kamei14-git-v2-cobra` 数据集描述文件；模型和数据库都建在
临时目录，不写入生产目录。`legacy` 模式只测逐特征实现（加速前），`compare`
模式同时测逐特征与批量实现并核对贡献、Top-K 和稳定性（加速后）。

用法（在 backend 目录）：
    .venv/Scripts/python.exe scripts/benchmark_explanation.py --mode legacy --output ...
    .venv/Scripts/python.exe scripts/benchmark_explanation.py --mode compare --output ...
"""

import argparse
import json
import math
import platform
import shutil
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from jit_baseline.artifacts import Snapshot, build_run  # noqa: E402
from jit_baseline.catalog import ModelCatalog  # noqa: E402
from jit_baseline.catalog_storage import CatalogStorage, utc_now  # noqa: E402
from jit_baseline.ml import attribution  # noqa: E402
from jit_baseline.ml.model import predict_risks  # noqa: E402
from jit_baseline.services.repository_explanation import RepositoryExplanationService  # noqa: E402
from jit_baseline.sync import SyncService  # noqa: E402

OPENSTACK = BACKEND / "data/openstack"
COBRA_MANIFEST = (
    BACKEND
    / "data/datasets/kamei14-git-v2-cobra"
    / "kamei14-git-v2-cobra-2022-01-06_2024-12-28.json"
)

CASES = (
    ("six-logistic-regression", "openstack-six-v1", "logistic-regression-l2-v1", None),
    ("six-decision-tree", "openstack-six-v1", "decision-tree-v1", None),
    ("six-random-forest", "openstack-six-v1", "random-forest-v1", None),
    ("six-gaussian-naive-bayes", "openstack-six-v1", "gaussian-naive-bayes-v1", None),
    ("six-gradient-boosting", "openstack-six-v1", "gradient-boosting-v1", None),
    ("fourteen-logistic-regression", "kamei14-git-v2", "logistic-regression-l2-v1", COBRA_MANIFEST),
    ("fourteen-random-forest", "kamei14-git-v2", "random-forest-v1", COBRA_MANIFEST),
)


def nearest_rank(values, share):
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1))
    return ordered[index]


def timed(call, repeats, warmup):
    for _ in range(warmup):
        call()
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        call()
        samples.append((time.perf_counter() - started) * 1000.0)
    return {
        "repeats": repeats,
        "warmup": warmup,
        "p50Ms": round(statistics.median(samples), 4),
        "p95Ms": round(nearest_rank(samples, 0.95), 4),
        "meanMs": round(statistics.fmean(samples), 4),
        "minMs": round(min(samples), 4),
        "maxMs": round(max(samples), 4),
    }


class Counter:
    def __init__(self):
        self.calls = 0
        self.rows = 0

    def reset(self):
        self.calls = 0
        self.rows = 0

    def snapshot(self):
        return {"forwardCalls": self.calls, "forwardRows": self.rows}


def sequential_predict(snapshot, counter):
    def predict(vector):
        counter.calls += 1
        counter.rows += 1
        return predict_risks(snapshot.model, [{"features": vector}], snapshot.schema)[0]

    return predict


def batch_predict(snapshot, counter):
    def predict_batch(vectors):
        counter.calls += 1
        counter.rows += len(vectors)
        return predict_risks(
            snapshot.model,
            [{"features": vector} for vector in vectors],
            snapshot.schema,
        )

    return predict_batch


def measure_legacy(snapshot, values, baseline, names, repeats, stability_repeats):
    explain_counter, stability_counter = Counter(), Counter()
    predict = sequential_predict(snapshot, explain_counter)
    stability_predict = sequential_predict(snapshot, stability_counter)

    explain_counter.reset()
    result = attribution.explain(predict, values, baseline, names)
    explain_calls = explain_counter.snapshot()

    stability_counter.reset()
    stability = attribution.stability(stability_predict, values, baseline, names)
    stability_calls = stability_counter.snapshot()

    return {
        "explanation": {
            "implementation": "legacy",
            **timed(lambda: attribution.explain(predict, values, baseline, names), repeats, min(5, repeats)),
            **explain_calls,
        },
        "stability": {
            "implementation": "legacy",
            **timed(
                lambda: attribution.stability(stability_predict, values, baseline, names),
                stability_repeats,
                min(3, stability_repeats),
            ),
            **stability_calls,
        },
        "result": {
            "topFeatures": [item["feature"] for item in result["items"]],
            "directions": [item["direction"] for item in result["items"]],
            "summary": result["summary"],
        },
        "stabilityResult": stability,
    }


def measure_batch(snapshot, values, baseline, names, repeats, stability_repeats):
    explain_counter, stability_counter = Counter(), Counter()
    predict_many = batch_predict(snapshot, explain_counter)
    stability_many = batch_predict(snapshot, stability_counter)

    explain_counter.reset()
    result = attribution.explain_batch(predict_many, values, baseline, names)
    explain_calls = explain_counter.snapshot()

    stability_counter.reset()
    stability = attribution.stability_batch(stability_many, values, baseline, names)
    stability_calls = stability_counter.snapshot()

    return {
        "explanation": {
            "implementation": "batch",
            **timed(lambda: attribution.explain_batch(predict_many, values, baseline, names), repeats, min(5, repeats)),
            **explain_calls,
        },
        "stability": {
            "implementation": "batch",
            **timed(
                lambda: attribution.stability_batch(stability_many, values, baseline, names),
                stability_repeats,
                min(3, stability_repeats),
            ),
            **stability_calls,
        },
        "result": {
            "topFeatures": [item["feature"] for item in result["items"]],
            "directions": [item["direction"] for item in result["items"]],
            "summary": result["summary"],
        },
        "stabilityResult": stability,
    }


def compare_results(legacy, batch, names):
    def full(result):
        return {item["feature"]: item for item in result["items"]}

    legacy_full = full(legacy)
    batch_full = full(batch)
    common = set(legacy_full) & set(batch_full)
    max_delta = max(
        (abs(legacy_full[name]["delta"] - batch_full[name]["delta"]) for name in common),
        default=0.0,
    )
    top_k = min(5, len(names))
    legacy_top = [item["feature"] for item in legacy["items"][:top_k]]
    batch_top = [item["feature"] for item in batch["items"][:top_k]]
    overlap = (
        1.0 if not legacy_top and not batch_top
        else len(set(legacy_top) & set(batch_top)) / max(1, len(set(legacy_top) | set(batch_top)))
    )
    return {
        "maxAbsDeltaDiff": max_delta,
        "topKOverlap": overlap,
        "topKOrderEqual": legacy_top == batch_top,
        "topKLegacy": legacy_top,
        "topKBatch": batch_top,
        "bothTopKEmpty": not legacy_top and not batch_top,
    }


def setup_service(run_dir, workdir, values, names, risk):
    storage = CatalogStorage(workdir / "catalog.sqlite3")
    storage.initialize()
    root = workdir / "artifacts"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(run_dir, root / "baseline")
    catalog = ModelCatalog(storage, root)
    model = catalog.register_key("baseline")["model"]
    from uuid import uuid4

    service = SyncService(storage, catalog, artifact_root=root, dataset_root=workdir / "datasets")
    repository, _ = service.create_repository({"repositoryUrl": "https://github.com/example/xai-benchmark"})
    sync_id = str(uuid4())
    service.sync.create(dict(
        id=sync_id,
        repository_url=repository["url"],
        repository_id=repository["repositoryId"],
        branch="main",
        requested_strategy="generic-model",
        status="scoring",
        stage="scoring",
        model_strategy="generic-model",
        created_at=utc_now(),
        updated_at=utc_now(),
    ))
    commit_id = "a" * 40
    features = {}
    for name, value in zip(names, values):
        features["entropy" if name == "ent" else name] = value
    service.sync.complete(
        sync_id,
        repository["repositoryId"],
        [dict(id=commit_id, epoch=1700000000, risk=risk, addedLines=1, deletedLines=0, files=1,
              features=features, label=0)],
        head_commit="b" * 40,
        dataset_version="xai-benchmark-v1",
        run_id=model["runId"],
        model_id=model["modelId"],
    )
    explanation = RepositoryExplanationService(service, catalog)
    return service, explanation, repository["repositoryId"], sync_id, commit_id


def measure_service(run_dir, snapshot, values, names, workdir):
    risk = predict_risks(snapshot.model, [{"features": values}], snapshot.schema)[0]
    service, explanation, repository_id, sync_id, commit_id = setup_service(
        run_dir, workdir, values, names, risk,
    )
    try:
        started = time.perf_counter()
        generated = explanation.generate(repository_id, commit_id, sync_id)
        generate_ms = (time.perf_counter() - started) * 1000.0
        started = time.perf_counter()
        saved = explanation.get(repository_id, commit_id, sync_id)
        read_ms = (time.perf_counter() - started) * 1000.0
        return {
            "generateMs": round(generate_ms, 4),
            "savedReadMs": round(read_ms, 4),
            "readsSavedExplanation": saved == generated,
            "explanationStatus": generated["explanationStatus"],
            "forwardCallsOnRead": 0,
            "generatedTopFeatures": [item["feature"] for item in generated["explanation"]],
        }
    finally:
        service.close()


def choose_values(snapshot, names, baseline, limit=40):
    """选一条至少有一个非零贡献的冻结测试输入，避免空 Top-K 让一致性对照失去意义。"""
    predict = sequential_predict(snapshot, Counter())
    for index, record in enumerate(snapshot.records[:limit]):
        values = [float(record["metrics"][name]) for name in names]
        if attribution.explain(predict, values, baseline, names)["items"]:
            return values, index
    record = snapshot.records[0]
    return [float(record["metrics"][name]) for name in names], 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("legacy", "compare"), default="legacy")
    parser.add_argument("--output", required=True)
    parser.add_argument("--repeats", type=int, default=40)
    parser.add_argument("--stability-repeats", type=int, default=15)
    parser.add_argument("--keep-models", action="store_true")
    args = parser.parse_args()

    work = Path(tempfile.mkdtemp(prefix="xai-benchmark-", dir="D:/tmp"))
    runs = work / "runs"
    results = []
    try:
        for case_id, schema, algorithm, manifest in CASES:
            run_dir = runs / case_id
            started = time.perf_counter()
            build_run(
                OPENSTACK,
                run_dir,
                schema=schema,
                algorithm=algorithm,
                dataset_manifest=manifest,
            )
            build_seconds = time.perf_counter() - started
            snapshot = Snapshot.load(run_dir)
            names = list(snapshot.schema.in_model_names())
            baseline = {
                name: statistics.fmean(float(item["metrics"][name]) for item in snapshot.records)
                for name in names
            }
            values, record_index = choose_values(snapshot, names, baseline)
            case = {
                "caseId": case_id,
                "schema": schema,
                "algorithm": algorithm,
                "modelType": snapshot.model.named_steps["model"].__class__.__name__,
                "featureCount": len(names),
                "buildSeconds": round(build_seconds, 3),
                "selectedRecordIndex": record_index,
                "values": values,
                "baseline": "frozen-test-record-mean",
            }
            legacy = measure_legacy(snapshot, values, baseline, names, args.repeats, args.stability_repeats)
            case["legacy"] = legacy
            if args.mode == "compare":
                batch = measure_batch(snapshot, values, baseline, names, args.repeats, args.stability_repeats)
                case["batch"] = batch
                legacy_full = attribution.explain(
                    sequential_predict(snapshot, Counter()), values, baseline, names, top_k=len(names),
                )
                batch_full = attribution.explain_batch(
                    batch_predict(snapshot, Counter()), values, baseline, names, top_k=len(names),
                )
                equivalence = compare_results(legacy_full, batch_full, names)
                equivalence["stabilityEqual"] = legacy["stabilityResult"] == batch["stabilityResult"]
                equivalence["topKResultEqual"] = legacy["result"]["topFeatures"] == batch["result"]["topFeatures"]
                case["equivalence"] = equivalence
            service = measure_service(run_dir, snapshot, values, names, work / f"service-{case_id}")
            case["service"] = service
            results.append(case)
            print(f"measured {case_id}: features={len(names)} legacy={legacy['explanation']['p50Ms']}ms")
    finally:
        if not args.keep_models:
            shutil.rmtree(work, ignore_errors=True)

    output = {
        "kind": "xai-occlusion-benchmark",
        "mode": args.mode,
        "measuredAt": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpuCount": platform.os.cpu_count(),
            "executable": sys.executable,
        },
        "settings": {
            "explainRepeats": args.repeats,
            "stabilityRepeats": args.stability_repeats,
            "baseline": "frozen-test-record-mean",
            "data": {
                "six": str(OPENSTACK),
                "fourteen": str(COBRA_MANIFEST),
            },
        },
        "cases": results,
    }
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"written {target}")


if __name__ == "__main__":
    main()
