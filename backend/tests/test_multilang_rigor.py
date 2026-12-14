"""统一成员、bootstrap 区间与配对基线的纯函数测试。"""
import copy

import pytest

from jit_baseline.errors import BaselineError
from jit_baseline.multilang_rigor import (
    BASELINES,
    METRICS,
    baseline_metrics,
    evaluate_intersection,
    unified_members,
)


def records(count=40, positives=10):
    rows = []
    for index in range(count):
        label = 1 if index < positives else 0
        rows.append({
            "id": f"{index:040x}",
            "epoch": 1_700_000_000 + index * 3600,
            "label": label,
            "metrics": {"la": 0.5 if label else 2.0, "ld": 0.0},
        })
    return rows


def scores(rows, perfect=True):
    return {row["id"]: float(row["label"] if perfect else 1 - row["label"])
            for row in rows}


def test_unified_members_requires_common_members():
    assert unified_members({"a": ["1", "2", "3"], "b": ["2", "3", "4"]}) == ["2", "3"]
    with pytest.raises(BaselineError):
        unified_members({"a": ["1"], "b": ["2"]})
    with pytest.raises(BaselineError):
        unified_members({"a": ["1"]})
    with pytest.raises(BaselineError):
        unified_members({"a": [], "b": ["1"]})


def test_perfect_model_beats_inverse_model_on_same_intersection():
    rows = records()
    result = evaluate_intersection(
        {"perfect": scores(rows), "inverse": scores(rows, perfect=False)},
        rows, runs=32, seed=7)
    assert result["intersection"]["members"] == 40
    assert result["intersection"]["positives"] == 10
    perfect = result["methods"]["perfect"]["metrics"]
    inverse = result["methods"]["inverse"]["metrics"]
    assert perfect["averagePrecision"] == pytest.approx(1.0)
    assert perfect["rocAuc"] == pytest.approx(1.0)
    assert perfect["recall20Loc"] == pytest.approx(1.0)
    assert perfect["popt"] == pytest.approx(1.0)
    assert inverse["averagePrecision"] == pytest.approx(10 / 40)
    assert inverse["rocAuc"] == pytest.approx(0.0)
    for name in METRICS:
        assert result["methods"]["perfect"]["intervals"][name]["validRuns"] == 32


def test_roc_auc_follows_rank_direction():
    from jit_baseline.multilang_rigor import _roc_auc

    labels = [1, 1, 0, 0]
    assert _roc_auc(labels, [0, 1, 2, 3]) == pytest.approx(1.0)
    assert _roc_auc(labels, [2, 3, 0, 1]) == pytest.approx(0.0)


def test_cost_scale_is_kept_for_model_and_baseline_metrics():
    rows = []
    for index in range(5):
        rows.append({
            "id": f"{index:040x}", "epoch": 1_700_000_000 + index,
            "label": 1 if index == 0 else 0,
            "metrics": {"la": 1.0 if index == 0 else 0.5, "ld": 0.0},
            "costScale": 20 if index == 0 else 1,
        })
    predictions = {
        "perfect": {row["id"]: float(row["label"]) for row in rows},
        "inverse": {row["id"]: float(1 - row["label"]) for row in rows},
    }
    result = evaluate_intersection(predictions, rows, runs=8, seed=3)
    # 成本缩放后正例成本 20 超过 20% 预算（21.6），仍可被选中；若丢失缩放则为 1。
    assert result["methods"]["perfect"]["metrics"]["recall20Loc"] is not None
    assert result["baselines"]["time"]["metrics"]["popt"] is not None


def test_bootstrap_random_baseline_uses_fixed_commit_order():
    from jit_baseline.multilang_rigor import (
        _prepare_records,
        _random_order,
        _resample,
        _resampled_order,
    )

    rows = _prepare_records(records())
    point = [rows[index]["id"] for index in _random_order(rows)]
    copies = _resample(rows, list(range(len(rows))))
    boot = [copies[index]["sourceId"] for index in _resampled_order(copies, "random")]
    assert boot == point


def test_comparison_summary_is_generated_for_every_method():
    rows = records()
    result = evaluate_intersection(
        {"perfect": scores(rows), "inverse": scores(rows, perfect=False)},
        rows, runs=8, seed=5)
    for method in result["methods"].values():
        assert isinstance(method["comparisonSummary"], str)
        assert "时间顺序：" in method["comparisonSummary"]
        assert "随机顺序：" in method["comparisonSummary"]


def test_baselines_are_order_only_and_bounded():
    rows = records()
    for kind in BASELINES:
        value = baseline_metrics(rows, kind)
        assert set(value) == set(METRICS)
        for name in METRICS:
            assert value[name] is None or 0 <= value[name] <= 1


def test_evaluation_is_deterministic_for_fixed_seed():
    rows = records()
    predictions = {"perfect": scores(rows), "inverse": scores(rows, perfect=False)}
    first = evaluate_intersection(predictions, rows, runs=16, seed=11)
    second = evaluate_intersection(copy.deepcopy(predictions), copy.deepcopy(rows),
                                   runs=16, seed=11)
    assert first == second
    third = evaluate_intersection(predictions, rows, runs=16, seed=12)
    assert third["methods"]["inverse"]["intervals"] != first["methods"]["inverse"]["intervals"]


def test_overlapping_intervals_only_report_no_significant_difference():
    from jit_baseline.multilang_rigor import _verdict
    model = {"low": 0.40, "high": 0.70}
    baseline = {"low": 0.55, "high": 0.80}
    delta = {"low": 0.01, "high": 0.08}
    assert _verdict(model, baseline, delta) == "no-significant-difference"
    assert _verdict({"low": 0.70, "high": 0.80}, {"low": 0.30, "high": 0.45},
                    {"low": 0.20, "high": 0.45}) == "better"
    assert _verdict({"low": 0.70, "high": 0.80}, {"low": 0.30, "high": 0.45},
                    {"low": -0.10, "high": 0.05}) == "no-significant-difference"


def test_invalid_predictions_and_records_fail_explicitly():
    rows = records()
    perfect = scores(rows)
    with pytest.raises(BaselineError):
        evaluate_intersection({"only": perfect}, rows)
    with pytest.raises(BaselineError):
        evaluate_intersection({"a": perfect, "b": {"missing": 0.5}}, rows)
    over = dict(perfect)
    over[rows[0]["id"]] = 1.5
    with pytest.raises(BaselineError):
        evaluate_intersection({"a": over, "b": perfect}, rows)
    duplicate = [dict(rows[0]), dict(rows[1]), dict(rows[1])] + rows[2:]
    with pytest.raises(BaselineError):
        evaluate_intersection({"a": perfect, "b": perfect}, duplicate)
    single = [dict(row, label=1) for row in rows]
    with pytest.raises(BaselineError):
        evaluate_intersection({"a": perfect, "b": perfect}, single)
