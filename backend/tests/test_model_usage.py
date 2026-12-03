"""模型用途分类：可训练、只能导入与管理员预装。"""
from jit_baseline.algorithms import ALGORITHMS, method_catalog
from jit_baseline.catalog import TRAINING_SCHEMAS
from jit_baseline.ml.model_usage import describe_usage


def test_trainable_numeric_model_declares_commit_features():
    result = describe_usage({
        'featureSchemaVersion': 'kamei14-git-v2',
        'method': 'logistic-regression-l2-v1',
    })
    assert result['usage'] == {
        'kind': 'trainable', 'label': '可训练', 'trainable': True, 'reason': None,
    }
    assert result['interface'] == {
        'input': 'commit-features', 'languages': None,
        'tasks': ['commit-score'], 'explanationKind': 'occlusion-mean-v1',
    }


def test_preinstalled_trial_keeps_declared_interface():
    result = describe_usage({
        'featureSchemaVersion': 'jitline-git-multilanguage-v1',
        'method': 'jitline',
        'featureSchema': {'input': 'pinned-git-commit'},
        'languages': ['java', 'python'],
        'tasks': ['commit-score', 'line-ranking'],
        'explanationKind': 'lime-token-contribution',
    })
    assert result['usage']['kind'] == 'admin-preinstalled'
    assert result['usage']['trainable'] is False
    assert result['interface'] == {
        'input': 'pinned-git-commit', 'languages': ['java', 'python'],
        'tasks': ['commit-score', 'line-ranking'],
        'explanationKind': 'lime-token-contribution',
    }


def test_user_trained_trial_declares_retraining_capability():
    result = describe_usage({
        'featureSchemaVersion': 'jitline-git-multilanguage-v1',
        'method': 'jitline-user-v1',
        'featureSchema': {'input': 'pinned-git-commit'},
        'languages': ['python'],
        'tasks': ['commit-score', 'line-ranking'],
        'explanationKind': 'lime-token-contribution',
    })
    assert result['usage']['kind'] == 'trainable'
    assert result['usage']['trainable'] is True
    assert '我的训练' in result['usage']['reason']
    assert result['interface']['languages'] == ['python']


def test_semantic_model_is_import_only():
    result = describe_usage({
        'featureSchemaVersion': 'kamei14-semantic-codebert-v1',
        'method': 'logistic-regression-l2-v1',
    })
    assert result['usage']['kind'] == 'import-only'
    assert result['usage']['trainable'] is False
    assert '语义向量' in result['usage']['reason']
    assert result['interface']['input'] is None
    assert result['interface']['languages'] is None


def test_unimplemented_method_is_import_only():
    result = describe_usage({
        'featureSchemaVersion': 'kamei14-git-v2',
        'method': 'author-method-v1',
    })
    assert result['usage']['kind'] == 'import-only'
    assert '没有平台内训练实现' in result['usage']['reason']


def test_training_schema_set_matches_declared_methods():
    assert 'kamei14-git-v2' in TRAINING_SCHEMAS
    assert 'kamei14-2013-v1' in TRAINING_SCHEMAS
    assert 'jitline-git-java-v1' not in TRAINING_SCHEMAS
    assert {'jitline', 'deepjit', 'jitfine', 'jitsmart'}.isdisjoint(ALGORITHMS)


def test_method_catalog_only_lists_implemented_numeric_methods():
    methods = {item['method'] for item in method_catalog('kamei14-git-v2')}
    assert methods == set(ALGORITHMS)
    assert not methods & {'jitline', 'deepjit', 'jitfine', 'jitsmart'}
