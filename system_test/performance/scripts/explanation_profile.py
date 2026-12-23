# ============================================================================
# 【中文导读】拆分单条预测的推理 / 解释 / 持久化耗时（NFR-01 解释开销剖析）
# ----------------------------------------------------------------------------
# 用途：
#   在进程内直接调用后端服务代码（不经 HTTP），把“单条预测”的服务端耗时拆成 4 块，
#   从而说明解释功能带来的额外开销（测的是服务端计算与落库成本，不含网络/浏览器）：
#     1) 模型推理：调用与线上一致的 predict_risks 路径；
#     2) 单条解释：调用遮挡法 attribution.explain（基于训练分区特征均值基线）；
#     3) 带解释的单条预测保存：service.create_single_dataset；
#     4) 关闭解释后的同样保存：临时把 service._explanations 替换为空结果函数（monkeypatch），
#        结束后在 finally 中恢复原方法。
#   对 1 个经典模型（logistic-regression-l2-v1）和 1 个深度模型（ft-transformer-v1）
#   分别重复测量（默认每项 30 次），输出每项均值 / P50 / P95 / 最大值，以及
#   explanationOverheadMeanMs = 带解释保存均值 - 不带解释保存均值。
#
# 所属环节：
#   NFR-01 单条预测时延与解释耗时拆分（对应用例 NFR01-E-01）。
#
# 依赖：
#   backend 虚拟环境及 jit_baseline 包（脚本把 backend 目录插入 sys.path 后直接导入）；
#   Python 标准库。需先完成 prepare_environment.py 与 provision.py。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/explanation_profile.py \
#     --context <TMP>/jit-perf-env/context.json
#
# 输出物：
#   system_test/performance/results/nfr01/explanation.json
# ============================================================================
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
# 把 backend 目录加入模块搜索路径，使脚本能直接 import 后端包 jit_baseline。
sys.path.insert(0, str(BACKEND))

from jit_baseline.catalog_storage import CatalogStorage  # noqa: E402
from jit_baseline.ml.catalog import ModelCatalog  # noqa: E402
from jit_baseline.ml.model import predict_risks  # noqa: E402
from jit_baseline.services.user_predictions import UserPredictionService  # noqa: E402

RESULTS = HERE.parent / "results"


# 最近秩（nearest-rank）分位数：排序后取第 ceil(p/100*n)-1 个真实观测值。
def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


# 把一组耗时样本（毫秒）汇总为样本数、均值、P50、P95、最大值。
def summary(values: list[float]) -> dict[str, Any]:
    return {
        "samples": len(values),
        "meanMs": round(statistics.mean(values), 2) if values else None,
        "p50Ms": round(nearest_rank(values, 50), 2) if values else None,
        "p95Ms": round(nearest_rank(values, 95), 2) if values else None,
        "maxMs": round(max(values), 2) if values else None,
    }


# 对一个模型执行完整的 4 项进程内测量：
#   准备：打开隔离 catalog，取该用户可见的模型快照与特征名顺序，取 1 条合法样本记录并拼成特征向量。
#   测量：推理 / 遮挡解释 / 带解释保存 / 关闭解释保存（各 samples 次），最后汇总。
def measure_model(context: dict[str, Any], model: dict[str, Any], samples: int) -> dict[str, Any]:
    storage = CatalogStorage(Path(context["database"]))
    catalog = ModelCatalog(storage, Path(context["artifactRoot"]))
    service = UserPredictionService(storage, catalog)
    user = context["perUser"][0]
    # _visible_model 返回模型快照（含可调用模型对象与 schema）、模型元数据 payload、特征名列表。
    snapshot, payload, names = service._visible_model(user["username"], model["modelId"])
    directory = catalog.model_directory(model["modelId"])
    record_id = user["batch"]["sampleRecordIds"][0]
    record = storage.commit(user["datasetVersion"], record_id)
    if record is None:
        raise SystemExit(f"record not found: {record_id}")
    # 按模型要求的特征顺序从记录中取值，组成推理输入向量。
    feature_map = record.get("features") or {}
    vector = [feature_map[name] for name in names]

    # 测量 1：纯模型推理耗时（与线上 predict_risks 同一路径）。
    inference = []
    for _ in range(samples):
        started = time.perf_counter()
        predict_risks(snapshot.model, [{"features": vector}], snapshot.schema)
        inference.append((time.perf_counter() - started) * 1000)

    baseline = {}
    from jit_baseline.ml import attribution
    # 读取该模型训练分区的 commit id 列表与特征均值基线（解释算法的对照基准）。
    partition_ids = attribution.training_partition_ids(directory)
    baseline_version = payload.get("artifactDatasetVersion") or user["datasetVersion"]
    baseline = attribution.feature_baseline(storage, baseline_version, names, partition_ids)
    # 解释器需要的预测函数：输入一组特征值，返回单条预测结果。
    predictor = lambda values: predict_risks(snapshot.model, [{"features": values}], snapshot.schema)
    # 测量 2：单条记录遮挡解释 attribution.explain 的耗时。
    explanation = []
    for _ in range(samples):
        started = time.perf_counter()
        attribution.explain(predictor, vector, baseline, names)
        explanation.append((time.perf_counter() - started) * 1000)

    # 测量 3：完整的单条预测保存流程（推理 + 生成解释 + 落库），经服务层真实入口。
    with_explanation = []
    for index in range(samples):
        started = time.perf_counter()
        service.create_single_dataset(
            user["username"], user["datasetVersion"], {"schemaName": model["schema"]},
            model["modelId"], record_id,
        )
        with_explanation.append((time.perf_counter() - started) * 1000)

    # 测量 4：临时 monkeypatch 解释方法返回空结果（不真正计算解释），再测同样保存流程；
    # 结束后无论是否异常都在 finally 中还原原方法，避免污染后续测量。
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
        # 解释带来的额外耗时 = 带解释保存均值 - 关闭解释保存均值（毫秒）。
        "explanationOverheadMeanMs": round(
            statistics.mean(with_explanation) - statistics.mean(without_explanation), 2
        ),
    }


def main() -> None:
    # 参数：--context 上下文文件；--samples 每项测量重复次数（默认 30）。
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    parser.add_argument("--samples", type=int, default=30)
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    # 从 OpenStack 六字段模型里各挑 1 个经典模型与 1 个深度模型做代表测量。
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
