import math

import numpy as np
import pytest
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.tree import DecisionTreeClassifier

from jit_baseline.errors import BaselineError
from jit_baseline.ml import explanations
from jit_baseline.ml.explanation_input import ExplanationInput


def _data():
    return (
        np.asarray([
            [0.0, 1.0, 3.0], [1.0, 2.0, 1.0], [2.0, 1.0, 4.0],
            [3.0, 4.0, 2.0], [4.0, 3.0, 5.0], [5.0, 6.0, 2.0],
            [6.0, 5.0, 6.0], [7.0, 8.0, 3.0], [8.0, 7.0, 7.0],
            [9.0, 10.0, 4.0],
        ]),
        np.asarray([0, 1, 0, 1, 1, 0, 1, 0, 1, 1]),
    )


def _pipeline(estimator):
    return Pipeline([
        ("counts", FunctionTransformer(np.log1p)),
        ("scale", StandardScaler()),
        ("model", estimator),
    ])


# [AI生成]
@pytest.mark.parametrize("disabled", [None, "passthrough"])
def test_explanation_skips_disabled_preprocessing(disabled):
    matrix, labels = _data()
    pipeline = _pipeline(LogisticRegression()).set_params(counts=disabled).fit(matrix, labels)
    adapter = ExplanationInput(pipeline, ["a", "b", "c"], matrix[0], {})
    np.testing.assert_allclose(adapter.transform(matrix), pipeline[:-1].transform(matrix))


# [AI生成]
def test_method_catalog_declares_units_cost_and_approximation_metadata():
    matrix, labels = _data()
    tree = _pipeline(DecisionTreeClassifier(random_state=7, max_depth=3)).fit(matrix, labels)
    methods = explanations.applicable_methods("kamei14-git-v1", tree)
    identifiers = [item["method"] for item in methods]
    assert identifiers[:3] == [
        explanations.DEFAULT_METHOD,
        explanations.LIME_METHOD,
        explanations.TREE_SHAP_METHOD,
    ]
    assert methods[1]["unit"] == "local-weight"
    assert methods[1]["deterministic"] is True
    assert methods[1]["approximation"]["seed"] == explanations.LIME_SEED
    assert methods[2]["unit"] == "probability"
    for declaration in methods:
        assert declaration["costClass"] in ("low", "medium", "high")
        assert declaration["baseline"]
        assert declaration["limitations"]


# [AI生成]
def test_lime_local_weights_are_deterministic_and_never_called_probability():
    matrix, labels = _data()
    pipeline = _pipeline(LogisticRegression(max_iter=1000)).fit(matrix, labels)
    adapter = ExplanationInput(
        pipeline,
        ["ns", "nd", "nf"],
        matrix[4].tolist(),
        {"ns": 3.0, "nd": 3.0, "nf": 3.0},
        background=matrix,
    )
    first = explanations.lime_tabular(adapter)
    second = explanations.lime_tabular(adapter)
    assert first["unit"] == "local-weight"
    assert first["items"] == second["items"]
    assert first["approximation"]["seed"] == explanations.LIME_SEED
    assert first["approximation"]["backgroundSamples"] == len(matrix)
    explanations.validate_explanation(explanations.method(explanations.LIME_METHOD), first)


@pytest.mark.parametrize(
    "estimator",
    [
        DecisionTreeClassifier(random_state=7, max_depth=3),
        RandomForestClassifier(n_estimators=8, random_state=7, max_depth=3),
        GradientBoostingClassifier(n_estimators=8, random_state=7),
    ],
)
# [AI生成]
def test_tree_shap_contribution_total_plus_baseline_equals_model_probability(estimator):
    matrix, labels = _data()
    pipeline = _pipeline(estimator).fit(matrix, labels)
    adapter = ExplanationInput(
        pipeline,
        ["ns", "nd", "nf"],
        matrix[4].tolist(),
        {"ns": 3.0, "nd": 3.0, "nf": 3.0},
        background=matrix,
    )
    result = explanations.tree_shap(adapter)
    assert result["unit"] == "probability"
    assert result["baselineOutput"] + result["contributionTotal"] == pytest.approx(
        result["currentOutput"], abs=1e-7,
    )
    assert all(abs(item["delta"]) <= 1 for item in result["items"])
    explanations.validate_explanation(explanations.method(explanations.TREE_SHAP_METHOD), result)


# [AI生成]
def test_tree_shap_rejects_non_tree_models_without_silent_fallback():
    matrix, labels = _data()
    pipeline = _pipeline(LogisticRegression(max_iter=1000)).fit(matrix, labels)
    adapter = ExplanationInput(
        pipeline,
        ["ns", "nd", "nf"],
        matrix[4].tolist(),
        {"ns": 3.0, "nd": 3.0, "nf": 3.0},
    )
    with pytest.raises(BaselineError) as error:
        explanations.require_applicable(explanations.TREE_SHAP_METHOD, "kamei14-git-v1", pipeline)
    assert error.value.code == "EXPLANATION_METHOD_UNSUPPORTED"
    with pytest.raises(BaselineError) as error:
        explanations.tree_shap(adapter)
    assert error.value.code == "EXPLANATION_METHOD_UNSUPPORTED"


# [AI生成]
def test_integrated_gradients_matches_logit_difference_and_validates_finite_values():
    torch = pytest.importorskip("torch")
    from jit_baseline.ml.deep import torch_mlp

    matrix, labels = _data()
    estimator = torch_mlp(hidden=[8], dropout=0.0, lr=0.02, batch_size=5,
                          epochs=2, seed=11, threads=1)
    pipeline = _pipeline(estimator).fit(matrix, labels)
    adapter = ExplanationInput(
        pipeline,
        ["ns", "nd", "nf"],
        matrix[4].tolist(),
        {"ns": 3.0, "nd": 3.0, "nf": 3.0},
    )
    result = explanations.integrated_gradients(adapter, steps=24)
    assert result["unit"] == "gradient"
    assert result["baselineOutput"] + result["contributionTotal"] == pytest.approx(
        result["currentOutput"], abs=result["completeness"]["tolerance"],
    )
    assert all(math.isfinite(item["delta"]) for item in result["items"])
    explanations.validate_explanation(
        explanations.method(explanations.INTEGRATED_GRADIENTS_METHOD), result,
    )


# [AI生成]
def test_method_specific_units_are_validated_without_turning_logit_or_gradient_into_probability():
    base = {
        "items": [{"feature": "ns", "value": 2.0, "baseline": 1.0, "delta": 2.0,
                   "direction": "increases"}],
        "contributionTotal": 2.0,
        "currentOutput": 2.0,
        "baselineOutput": 0.0,
    }
    with pytest.raises(ValueError):
        explanations.validate_explanation(
            explanations.method(explanations.DEFAULT_METHOD), base,
        )
    assert explanations.validate_explanation(
        explanations.method(explanations.LINEAR_METHOD), base,
    )["contributionTotal"] == 2.0
    assert explanations.validate_explanation(
        dict(explanations.method(explanations.INTEGRATED_GRADIENTS_METHOD)), {
            **base,
            "unit": "gradient",
            "completeness": {"error": 0.0, "tolerance": 0.01},
        },
    )["unit"] == "gradient"
