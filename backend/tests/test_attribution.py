import json

import pytest


def test_explain_orders_by_absolute_contribution():
    from jit_baseline import attribution

    def predict(vector):
        return 0.01 * vector[0] + 0.05 * vector[1] + 0.09 * vector[2]

    result = attribution.explain(predict, [1, 2, 3], {'ns': 0, 'nd': 0, 'ent': 0}, ['ns', 'nd', 'ent'])
    assert result['method'] == attribution.METHOD
    assert [item['feature'] for item in result['items']] == ['ent', 'nd', 'ns']
    assert [item['delta'] for item in result['items']] == [0.27, 0.1, 0.01]
    assert all(item['direction'] == 'increases' for item in result['items'])
    assert 'ent' in result['summary']


def test_zero_contribution_is_not_listed_and_not_padded():
    from jit_baseline import attribution

    def predict(vector):
        return 0.5 * vector[0]

    result = attribution.explain(predict, [1, 7], {'a': 0, 'b': 0}, ['a', 'b'])
    assert [item['feature'] for item in result['items']] == ['a']
    assert '没有单个特征' not in result['summary']
    empty = attribution.explain(predict, [0, 7], {'a': 0, 'b': 0}, ['a', 'b'])
    assert empty['items'] == []
    assert '没有单个特征' in empty['summary']


def test_direction_follows_the_sign_of_the_delta():
    from jit_baseline import attribution

    def predict(vector):
        return 0.5 + 0.1 * vector[0] - 0.05 * vector[1]

    result = attribution.explain(predict, [1, 2], {'a': 0, 'b': 0}, ['a', 'b'])
    by_feature = {item['feature']: item for item in result['items']}
    assert by_feature['a']['delta'] > 0 and by_feature['a']['direction'] == 'increases'
    assert by_feature['b']['delta'] < 0 and by_feature['b']['direction'] == 'decreases'


def test_top_k_limits_items():
    from jit_baseline import attribution

    def predict(vector):
        return 0.01 * sum(vector)

    names = ['f1', 'f2', 'f3', 'f4', 'f5']
    result = attribution.explain(predict, [1, 2, 3, 4, 5], {}, names, top_k=2)
    assert [item['feature'] for item in result['items']] == ['f5', 'f4']


def test_invalid_inference_is_rejected():
    from jit_baseline import attribution

    with pytest.raises(ValueError):
        attribution.explain(lambda vector: 1.5, [1], {}, ['a'])
    with pytest.raises(ValueError):
        attribution.explain(lambda vector: float('nan'), [1], {}, ['a'])
    with pytest.raises(ValueError):
        attribution.explain(lambda vector: 0.1, [1, 2], {}, ['a'])


class _Storage:
    def __init__(self, means):
        self.means = means

    def feature_means(self, version, fields):
        return {name: value for name, value in self.means.items() if name in fields}


def test_feature_baseline_keeps_only_available_fields():
    from jit_baseline import attribution

    baseline = attribution.feature_baseline(_Storage({'ns': 1.5, 'nd': 2.0}), 'demo-v1', ['ns', 'nd', 'ent'])
    assert baseline == {'ns': 1.5, 'nd': 2.0}


def test_feature_baseline_without_version_or_names_is_empty():
    from jit_baseline import attribution

    assert attribution.feature_baseline(_Storage({'ns': 1.0}), '', ['ns']) == {}
    assert attribution.feature_baseline(_Storage({'ns': 1.0}), 'demo-v1', []) == {}


def _seed(store, version='demo-v1'):
    with store.connection(write=True) as db:
        db.execute('INSERT INTO dataset_record(dataset_version,dataset_name,manifest_json,manifest_sha256,source_sha256,row_count,created_at) VALUES (?,?,?,?,?,?,?)',
                   (version, 'demo', '{}', 'manifest-sha', 'source-sha', 3, '2026-01-01T00:00:00Z'))
        for index, values in enumerate([{'ns': 1, 'nd': 2}, {'ns': 3, 'nd': 4}, {'ns': 5}]):
            commit_id = f'{index:040x}'
            db.execute('INSERT INTO commit_record(dataset_version,commit_id,author_time,label,label_rule) VALUES (?,?,?,?,?)',
                       (version, commit_id, '2026-01-01T00:00:00Z', 0, 'rule'))
            for field, value in values.items():
                db.execute('INSERT INTO feature_record VALUES (?,?,?,?)',
                           (version, commit_id, field, json.dumps(value)))


def test_feature_means_average_and_missing_fields(tmp_path):
    from jit_baseline.catalog_storage import CatalogStorage
    from jit_baseline import store as store_module

    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    _seed(storage)
    assert storage.feature_means('demo-v1', ('ns', 'nd')) == {'ns': 3.0, 'nd': 3.0}
    assert storage.feature_means('demo-v1', ('ns', 'ent')) == {'ns': 3.0}
    assert storage.feature_means('missing', ('ns',)) == {}
    assert storage.feature_means('demo-v1', ()) == {}
    assert store_module.feature_means(storage, 'demo-v1', ('nd',)) == {'nd': 3.0}


# [AI生成]
def test_explanation_catalog_returns_only_methods_supported_by_the_fitted_model():
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import FunctionTransformer, StandardScaler
    from sklearn.tree import DecisionTreeClassifier
    from jit_baseline.ml import explanations

    matrix = np.asarray([[0.0, 1.0], [1.0, 2.0], [2.0, 1.0], [3.0, 4.0]])
    labels = [0, 0, 1, 1]
    logistic = Pipeline([
        ("counts", FunctionTransformer(np.log1p)),
        ("scale", StandardScaler()),
        ("model", LogisticRegression()),
    ]).fit(matrix, labels)
    tree = Pipeline([
        ("counts", FunctionTransformer(np.log1p)),
        ("model", DecisionTreeClassifier(random_state=1)),
    ]).fit(matrix, labels)

    assert [item["method"] for item in explanations.applicable_methods("kamei14-git-v1", logistic)] == [
        explanations.DEFAULT_METHOD,
        explanations.LIME_METHOD,
        explanations.LINEAR_METHOD,
    ]
    assert explanations.METHODS[explanations.LINEAR_METHOD]["applicableModels"] == (
        "logistic-regression",
    )
    assert [item["method"] for item in explanations.applicable_methods("kamei14-git-v1", tree)] == [
        explanations.DEFAULT_METHOD,
        explanations.LIME_METHOD,
        explanations.TREE_SHAP_METHOD,
    ]
    assert explanations.applicable_methods("code-semantic-codebert-v1", logistic) == []


# [AI生成]
def test_linear_logodds_uses_fitted_preprocessing_and_exactly_matches_logit_difference():
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import FunctionTransformer, StandardScaler
    from jit_baseline.ml import explanations

    matrix = np.asarray([
        [1.0, 2.0],
        [2.0, 1.0],
        [4.0, 5.0],
        [5.0, 4.0],
        [8.0, 9.0],
        [9.0, 8.0],
    ])
    labels = [0, 0, 1, 1, 1, 0]
    pipeline = Pipeline([
        ("counts", FunctionTransformer(np.log1p)),
        ("scale", StandardScaler()),
        ("model", LogisticRegression(C=0.7, max_iter=1000)),
    ]).fit(matrix, labels)
    current = [6.0, 7.0]
    baseline = {"ns": 3.0, "nd": 4.0}
    result = explanations.linear_logodds(
        pipeline, current, baseline, ["ns", "nd"], top_k=5,
    )

    scores = pipeline.decision_function(np.asarray([current, [3.0, 4.0]]))
    assert result["unit"] == "logit"
    assert result["contributionTotal"] == pytest.approx(scores[0] - scores[1], abs=1e-12)
    assert sum(item["delta"] for item in result["items"]) == pytest.approx(
        scores[0] - scores[1], abs=1e-5,
    )
    assert result["currentLogit"] == pytest.approx(scores[0], abs=1e-12)
    assert result["baselineLogit"] == pytest.approx(scores[1], abs=1e-12)


# [AI生成]
def test_linear_logodds_is_rejected_for_a_compatible_schema_with_the_wrong_estimator():
    import numpy as np
    from sklearn.pipeline import Pipeline
    from sklearn.tree import DecisionTreeClassifier
    from jit_baseline.ml import explanations
    from jit_baseline.errors import BaselineError

    pipeline = Pipeline([
        ("model", DecisionTreeClassifier(random_state=1)),
    ]).fit(np.asarray([[0.0], [1.0]]), [0, 1])
    with pytest.raises(BaselineError) as error:
        explanations.require_applicable(
            explanations.LINEAR_METHOD, "kamei14-git-v1", pipeline,
        )
    assert error.value.code == "EXPLANATION_METHOD_UNSUPPORTED"


# [AI生成]
def _batch_of(function):
    def predict_batch(vectors):
        return [function(vector) for vector in vectors]

    return predict_batch


# [AI生成]
def test_batch_occlusion_matches_sequential_contributions_and_order():
    from jit_baseline import attribution

    def score(vector):
        return 0.5 + 0.0002 * vector[0] + 0.0003 * vector[1] * vector[2]

    names = ['a', 'b', 'c']
    values = [3, 4, 5]
    baseline = {'a': 1, 'b': 0, 'c': 2}
    sequential = attribution.explain(score, values, baseline, names, top_k=3)
    batched = attribution.explain_batch(_batch_of(score), values, baseline, names, top_k=3)

    assert batched['method'] == attribution.METHOD
    assert [item['feature'] for item in batched['items']] == [
        item['feature'] for item in sequential['items']
    ]
    assert [item['direction'] for item in batched['items']] == [
        item['direction'] for item in sequential['items']
    ]
    for left, right in zip(batched['items'], sequential['items'], strict=True):
        assert left['delta'] == pytest.approx(right['delta'], abs=1e-12)
    assert batched['summary'] == sequential['summary']
    assert batched['baseRisk'] == pytest.approx(score(values), abs=1e-12)


# [AI生成]
def test_batch_occlusion_uses_one_bounded_forward_call():
    from jit_baseline import attribution

    calls = []

    def predict_batch(vectors):
        calls.append(len(vectors))
        return [0.4 + 0.01 * index for index, _ in enumerate(vectors)]

    result = attribution.explain_batch(
        predict_batch, [1, 2, 3, 4], {}, ['a', 'b', 'c', 'd'], top_k=4,
    )
    assert calls == [5]
    assert result['baseRisk'] == pytest.approx(0.4, abs=1e-12)
    assert len(result['items']) == 4


# [AI生成]
def test_batch_occlusion_preserves_zero_contribution_rule():
    from jit_baseline import attribution

    result = attribution.explain_batch(
        lambda vectors: [0.4 for _ in vectors], [1, 2], {}, ['a', 'b'],
    )
    assert result['items'] == []
    assert '没有单个特征' in result['summary']


# [AI生成]
def test_batch_occlusion_rejects_invalid_batch_outputs():
    from jit_baseline import attribution

    names, values = ['a', 'b'], [1, 2]

    with pytest.raises(ValueError):
        attribution.explain_batch(lambda vectors: [0.4], values, {}, names)
    with pytest.raises(ValueError):
        attribution.explain_batch(lambda vectors: [float('nan')] * len(vectors), values, {}, names)
    with pytest.raises(ValueError):
        attribution.explain_batch(lambda vectors: [1.5] * len(vectors), values, {}, names)
    with pytest.raises(ValueError):
        attribution.explain_batch(lambda vectors: ['0.4'] * len(vectors), values, {}, names)
    with pytest.raises(ValueError):
        attribution.explain_batch(lambda vectors: [-0.1] * len(vectors), values, {}, names)


# [AI生成]
def test_batch_occlusion_reports_unavailable_interface_without_losing_results():
    from jit_baseline import attribution

    def unsupported(vectors):
        raise TypeError('does not accept batches')

    with pytest.raises(attribution.BatchInferenceUnavailable):
        attribution.explain_batch(unsupported, [1, 2], {}, ['a', 'b'])


# [AI生成]
def test_batch_stability_matches_sequential_state_and_orders():
    from jit_baseline import attribution

    def score(vector):
        return 0.5 + 0.0002 * vector[0] + 0.0003 * vector[1] * vector[2]

    names = ['a', 'b', 'c']
    values = [3, 4, 5]
    baseline = {'a': 1, 'b': 0, 'c': 2}
    sequential = attribution.stability(score, values, baseline, names, rounds=3)
    batched = attribution.stability_batch(_batch_of(score), values, baseline, names, rounds=3)
    assert batched == sequential


# [AI生成]
def test_batch_stability_uses_one_bounded_forward_call():
    from jit_baseline import attribution

    calls = []

    def predict_batch(vectors):
        calls.append(len(vectors))
        return [0.4 + 0.001 * index for index, _ in enumerate(vectors)]

    result = attribution.stability_batch(predict_batch, [1, 2, 3], {}, ['a', 'b', 'c'], rounds=3)
    assert calls == [(1 + 3) * (1 + 3)]
    assert result['status'] in ('stable', 'unstable')
    assert len(result['topFeatures']) == 3
