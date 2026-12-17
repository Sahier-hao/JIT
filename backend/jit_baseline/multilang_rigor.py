"""统一测试成员、bootstrap 区间与配对基线：多语言证据的统计加强。

约定：
- 参与比较的方法必须在同一提交交集上都有分数；交集按提交标识取，不按分数补造。
- 每个指标的 95% 区间按提交有放回重采样得到，固定种子和次数；重复抽中的提交
  以副本标识保留，不因重复 ID 被合并。
- 基线为时间倒序（最新提交优先）和固定种子随机顺序。区间有重叠时只报告
  “无显著差异”，不把点估计差异写成显著性结论。
"""
from __future__ import annotations

import bisect
import hashlib
import math
import random
from collections.abc import Iterable, Mapping, Sequence

from .data import BaselineError, review_cost
from .metrics import evaluate as evaluate_metrics
from .metrics import normalized_effort_area

SCHEMA = "multilanguage-jit-rigor-v1"
BOOTSTRAP_RUNS = 1000
BOOTSTRAP_SEED = 2026
RANDOM_SEED = 2026
CONFIDENCE = 0.95
METRICS = ("averagePrecision", "rocAuc", "recall20Loc", "popt")
BASELINES = ("time", "random")
VERDICTS = ("better", "worse", "no-significant-difference", "insufficient-evidence")

LIMITATIONS = (
    "区间来自测试提交的有放回重采样，只描述固定测试分区内的抽样波动。",
    "时间顺序基线按提交时间倒序；随机顺序基线使用固定种子，不代表多次随机的均值。",
    "模型与基线区间重叠时只报告无显著差异，不按点估计方向下结论。",
    "单仓库仓库内时间切分不能声明未见仓库泛化。",
)


def _member_hash(ids: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()


def unified_members(method_ids: Mapping[str, Iterable[str]]) -> list[str]:
    """返回所有方法共同可评分的提交标识交集；空交集或不足两个方法时明确失败。"""
    if not isinstance(method_ids, Mapping) or len(method_ids) < 2:
        raise BaselineError("RIGOR_INVALID", "统一成员至少需要两个方法")
    sets = []
    for method, ids in method_ids.items():
        if not isinstance(method, str) or not method:
            raise BaselineError("RIGOR_INVALID", "方法标识必须是非空字符串")
        values = {str(value) for value in ids}
        if not values:
            raise BaselineError("RIGOR_INVALID", f"方法 {method} 没有测试成员")
        sets.append(values)
    shared = set.intersection(*sets)
    if not shared:
        raise BaselineError("RIGOR_INVALID", "各方法没有共同可评分的测试成员")
    return sorted(shared)


def _prepare_records(records: Iterable[dict]) -> list[dict]:
    prepared = []
    seen = set()
    for record in records:
        identity = record.get("id")
        if not isinstance(identity, str) or not identity:
            raise BaselineError("RIGOR_INVALID", "评价记录缺少提交标识")
        if identity in seen:
            raise BaselineError("RIGOR_INVALID", "评价记录包含重复提交")
        seen.add(identity)
        label = record.get("label")
        if isinstance(label, bool) or label not in (0, 1):
            raise BaselineError("RIGOR_INVALID", "评价标签必须是 0 或 1")
        epoch = record.get("epoch")
        if isinstance(epoch, bool) or not isinstance(epoch, int):
            raise BaselineError("RIGOR_INVALID", "评价记录缺少整数提交时间")
        try:
            cost = review_cost(record)
        except (KeyError, TypeError) as exc:
            raise BaselineError("RIGOR_INVALID", "评价记录缺少审查成本字段") from exc
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) \
                or not math.isfinite(cost) or cost < 0:
            raise BaselineError("RIGOR_INVALID", "审查成本必须是非负有限数")
        prepared.append({
            "id": identity, "epoch": epoch, "label": int(label),
            "metrics": dict(record.get("metrics") or {}),
            "cost": float(cost),
            "costScale": record.get("costScale", 1),
        })
    prepared.sort(key=lambda item: (item["epoch"], item["id"]))
    return prepared


def _metric_value(result: Mapping, name: str):
    item = result.get(name)
    if isinstance(item, Mapping):
        item = item.get("value")
    return float(item) if isinstance(item, (int, float)) and not isinstance(item, bool) else None


def _average_precision(labels: Sequence[int], order: Sequence[int]):
    positives = sum(labels)
    if not positives:
        return None
    hits = 0
    total = 0.0
    for rank, index in enumerate(order, 1):
        if labels[index]:
            hits += 1
            total += hits / rank
    return total / positives


def _roc_auc(labels: Sequence[int], order: Sequence[int]):
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        return None
    positive_ranks = []
    negative_ranks = []
    for rank, index in enumerate(order, 1):
        (positive_ranks if labels[index] else negative_ranks).append(rank)
    negative_sorted = sorted(negative_ranks)
    wins = sum(negatives - bisect.bisect_right(negative_sorted, rank)
               for rank in positive_ranks)
    return wins / (positives * negatives)


def _recall20_loc(labels: Sequence[int], costs: Sequence[float], order: Sequence[int]):
    total = sum(costs)
    positives = sum(labels)
    if total <= 0 or not positives:
        return None
    budget = 0.2 * total
    used = 0.0
    hits = 0
    for index in order:
        if used + costs[index] > budget:
            break
        used += costs[index]
        hits += labels[index]
    return hits / positives


def _popt(records: Sequence[dict], order: Sequence[int], ordering: str):
    value, _ = normalized_effort_area(records, order, ordering=ordering)
    return _metric_value({"popt": value}, "popt")


def _time_order(records: Sequence[dict]) -> list[int]:
    return sorted(range(len(records)), key=lambda i: (-records[i]["epoch"], records[i]["id"]))


def _random_order(records: Sequence[dict]) -> list[int]:
    return sorted(range(len(records)), key=lambda i: hashlib.sha256(
        f"{RANDOM_SEED}:{records[i]['id']}".encode("utf-8")).digest())


def _ordered_metrics(records: Sequence[dict], order: Sequence[int], ordering: str) -> dict:
    labels = [record["label"] for record in records]
    costs = [record["cost"] if "cost" in record else review_cost(record)
             for record in records]
    return {
        "averagePrecision": _average_precision(labels, order),
        "rocAuc": _roc_auc(labels, order),
        "recall20Loc": _recall20_loc(labels, costs, order),
        "popt": _popt(records, order, ordering),
    }


def baseline_metrics(records: Sequence[dict], kind: str) -> dict:
    """按时间倒序或固定随机顺序计算四项指标；排序即基线，不使用模型分数。"""
    if kind not in BASELINES:
        raise BaselineError("RIGOR_INVALID", f"未知基线：{kind}")
    order = _time_order(records) if kind == "time" else _random_order(records)
    ordering = "time-desc,id-asc" if kind == "time" else f"random-{RANDOM_SEED}-sha256"
    return _ordered_metrics(records, order, ordering)


def _evaluate_model(records: Sequence[dict], risks: Sequence[float]) -> dict:
    result = evaluate_metrics([dict(record) for record in records], list(risks),
                              "metric-set-v2")
    return {name: _metric_value(result, name) for name in METRICS}


SUMMARY_LABELS = {
    "averagePrecision": "AP", "rocAuc": "ROC-AUC",
    "recall20Loc": "Recall@20%", "popt": "Popt",
}
SUMMARY_VERDICTS = {
    "better": "更好", "worse": "更差", "insufficient-evidence": "证据不足",
}


def comparison_summary(comparisons: Mapping) -> str:
    """把配对结论写成稳定的中文摘要；区间重叠的指标不进入“更好/更差”。"""
    parts = []
    for kind, name in (("time", "时间顺序"), ("random", "随机顺序")):
        changed = [
            f"{SUMMARY_LABELS[metric]} {SUMMARY_VERDICTS[value['verdict']]}"
            for metric, value in (comparisons.get(kind) or {}).items()
            if value.get("verdict") in ("better", "worse", "insufficient-evidence")
        ]
        parts.append(f"{name}：" + ("、".join(changed) if changed else "四项均无显著差异"))
    return "；".join(parts)


def _interval(values: Sequence[float], confidence: float) -> dict:
    if not values:
        return {"low": None, "high": None, "validRuns": 0}
    ordered = sorted(values)
    low_index = max(0, int((1 - confidence) / 2 * len(ordered)))
    high_index = min(len(ordered) - 1, int((1 + confidence) / 2 * len(ordered)))
    return {"low": ordered[low_index], "high": ordered[high_index],
            "validRuns": len(ordered)}


def _overlaps(left: Mapping, right: Mapping) -> bool:
    if None in (left.get("low"), left.get("high"), right.get("low"), right.get("high")):
        return True
    return left["low"] <= right["high"] and right["low"] <= left["high"]


def _verdict(model: Mapping, baseline: Mapping, delta: Mapping) -> str:
    if None in (model.get("low"), model.get("high"), baseline.get("low"),
                baseline.get("high")):
        return "insufficient-evidence"
    if _overlaps(model, baseline):
        return "no-significant-difference"
    if delta.get("low") is None or delta.get("high") is None:
        return "insufficient-evidence"
    if delta["low"] > 0:
        return "better"
    if delta["high"] < 0:
        return "worse"
    return "no-significant-difference"


def _resample(records: Sequence[dict], indexes: Sequence[int]) -> list[dict]:
    copies = []
    for copy, index in enumerate(indexes):
        source = records[index]
        copies.append({
            "id": f"{source['id']}#{copy}", "sourceId": source["id"],
            "epoch": source["epoch"], "label": source["label"],
            "metrics": dict(source["metrics"]), "cost": source["cost"],
            "costScale": source.get("costScale", 1),
        })
    return copies


def _resampled_order(copies: Sequence[dict], kind: str) -> list[int]:
    if kind == "time":
        return sorted(range(len(copies)),
                      key=lambda i: (-copies[i]["epoch"], copies[i]["sourceId"],
                                     copies[i]["id"]))
    return sorted(range(len(copies)), key=lambda i: (
        hashlib.sha256(f"{RANDOM_SEED}:{copies[i]['sourceId']}".encode("utf-8")).digest(),
        copies[i]["id"]))


def evaluate_intersection(predictions: Mapping[str, Mapping[str, float]],
                          records: Iterable[dict], *, seed: int = BOOTSTRAP_SEED,
                          runs: int = BOOTSTRAP_RUNS,
                          confidence: float = CONFIDENCE) -> dict:
    """在统一成员上重算指标、区间和相对基线的配对比较。

    `predictions[method][commitId]` 是该方法的冻结测试分数；`records` 提供
    id、label、epoch、metrics（含 la/ld）和可选 costScale。缺少任一方法的成员
    不会进入交集，也不会用零分或其他方法替代。
    """
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 2:
        raise BaselineError("RIGOR_INVALID", "bootstrap 次数至少为 2")
    if not 0 < confidence < 1:
        raise BaselineError("RIGOR_INVALID", "置信水平必须在 0 和 1 之间")
    if not isinstance(predictions, Mapping) or len(predictions) < 2:
        raise BaselineError("RIGOR_INVALID", "统一评价至少需要两个方法")
    prepared = _prepare_records(records)
    by_id = {record["id"]: record for record in prepared}
    for method, scores in predictions.items():
        if not isinstance(scores, Mapping):
            raise BaselineError("RIGOR_INVALID", f"方法 {method} 的分数必须是映射")
        for identity, risk in scores.items():
            if identity not in by_id:
                raise BaselineError("RIGOR_INVALID", f"方法 {method} 含未提供的提交 {identity}")
            if isinstance(risk, bool) or not isinstance(risk, (int, float)) \
                    or not math.isfinite(risk) or not 0 <= risk <= 1:
                raise BaselineError("RIGOR_INVALID", f"方法 {method} 的风险必须是 0..1 概率")
    members = unified_members({method: scores.keys() for method, scores in predictions.items()})
    member_set = set(members)
    ordered = [record for record in prepared if record["id"] in member_set]
    labels = [record["label"] for record in ordered]
    positives = sum(labels)
    if positives == 0 or positives == len(ordered):
        raise BaselineError("RIGOR_INVALID", "统一交集必须同时包含正负标签")

    method_point = {}
    method_risks = {}
    for method, scores in predictions.items():
        risks = [float(scores[record["id"]]) for record in ordered]
        method_risks[method] = risks
        method_point[method] = _evaluate_model(ordered, risks)
    baselines = {kind: baseline_metrics(ordered, kind) for kind in BASELINES}

    method_values = {method: {name: [] for name in METRICS} for method in predictions}
    baseline_values = {kind: {name: [] for name in METRICS} for kind in BASELINES}
    delta_values = {method: {kind: {name: [] for name in METRICS}
                             for kind in BASELINES} for method in predictions}
    rng = random.Random(seed)
    for _ in range(runs):
        indexes = [rng.randrange(len(ordered)) for _ in ordered]
        copies = _resample(ordered, indexes)
        risks_by_method = {
            method: [float(method_risks[method][index]) for index in indexes]
            for method in predictions
        }
        model_metrics = {}
        for method in predictions:
            values = _evaluate_model(copies, risks_by_method[method])
            model_metrics[method] = values
            for name in METRICS:
                if values[name] is not None:
                    method_values[method][name].append(values[name])
        for kind in BASELINES:
            order = _resampled_order(copies, kind)
            values = _ordered_metrics(copies, order, f"bootstrap-{kind}")
            for name in METRICS:
                if values[name] is not None:
                    baseline_values[kind][name].append(values[name])
                for method in predictions:
                    left = model_metrics[method][name]
                    right = values[name]
                    if left is not None and right is not None:
                        delta_values[method][kind][name].append(left - right)

    methods = {}
    for method in predictions:
        intervals = {name: _interval(method_values[method][name], confidence)
                     for name in METRICS}
        comparisons = {}
        for kind in BASELINES:
            comparisons[kind] = {
                name: {
                    "delta": (method_point[method][name] - baselines[kind][name]
                              if method_point[method][name] is not None
                              and baselines[kind][name] is not None else None),
                    **_interval(delta_values[method][kind][name], confidence),
                    "verdict": _verdict(intervals[name],
                                        _interval(baseline_values[kind][name], confidence),
                                        _interval(delta_values[method][kind][name],
                                                  confidence)),
                }
                for name in METRICS
            }
        methods[method] = {
            "metrics": method_point[method],
            "intervals": intervals,
            "comparisons": comparisons,
            "comparisonSummary": comparison_summary(comparisons),
        }
    return {
        "schema": SCHEMA,
        "bootstrap": {
            "runs": runs, "seed": seed, "confidence": confidence,
            "unit": "commit", "resampling": "with-replacement",
            "randomBaselineSeed": RANDOM_SEED,
        },
        "intersection": {
            "members": len(ordered),
            "positives": positives,
            "negatives": len(ordered) - positives,
            "memberSha256": _member_hash([record["id"] for record in ordered]),
            "methods": sorted(predictions),
            "ordering": "epoch-asc,id-asc",
        },
        "methods": methods,
        "baselines": {
            kind: {"metrics": baselines[kind],
                   "intervals": {name: _interval(baseline_values[kind][name], confidence)
                                 for name in METRICS}}
            for kind in BASELINES
        },
        "limitations": list(LIMITATIONS),
    }
