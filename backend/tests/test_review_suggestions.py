"""提交级模板建议：只使用已保存解释与已有 SZZ 证据，缺证据不猜。"""
import json
from types import SimpleNamespace

import pytest

from jit_baseline.api_errors import RequestError
from jit_baseline.catalog_storage import CatalogStorage, utc_now
from jit_baseline.errors import BaselineError
from jit_baseline.services import review_suggestions as suggestions
from jit_baseline.services.repository_explanation import RepositoryExplanationService


def explanation_payload(**overrides):
    payload = {
        'repositoryId': 'repo-1',
        'viewSyncId': 'sync-1',
        'commitId': 'c' * 40,
        'modelId': 'model-1',
        'runId': 'run-1',
        'datasetVersion': None,
        'risk': 0.42,
        'explanationStatus': 'supported',
        'explanationMethod': 'occlusion-mean-v1',
        'explanationUnit': 'probability',
        'explanation': [
            {'feature': 'nf', 'value': 4, 'baseline': 2, 'delta': 0.18, 'direction': 'increases'},
            {'feature': 'la', 'value': 120, 'baseline': 20, 'delta': 0.31, 'direction': 'increases'},
            {'feature': 'exp', 'value': 0, 'baseline': 2.5, 'delta': -0.07, 'direction': 'decreases'},
        ],
        'explanationSummary': '新增行数推高分数。',
        'explanationReason': None,
        'reasonCode': None,
        'generatedAt': '2026-12-13T00:00:00Z',
        'limitations': ['不是缺陷结论'],
    }
    payload.update(overrides)
    return payload


def record(**overrides):
    payload = {
        'commitId': 'c' * 40,
        'risk': 0.42,
        'filePaths': ['src/main/java/demo/ReviewHandler.java'],
        'features': {'ns': 1, 'nd': 2, 'nf': 4, 'ent': 0.5, 'la': 120, 'ld': 3},
        'labelEvidence': [],
    }
    payload.update(overrides)
    return payload


def test_template_picks_largest_kamei_contribution_and_keeps_numbers():
    result = suggestions.build_commit_suggestions(
        record(), explanation_payload(),
        path='src/main/java/demo/ReviewHandler.java',
    )
    assert result['explanation']['status'] == 'supported'
    assert result['explanation']['method'] == 'occlusion-mean-v1'
    assert result['templateVersion'] == 'commit-template-v1'
    assert len(result['suggestions']) == 1
    item = result['suggestions'][0]
    assert item['source'] == 'template'
    assert item['feature'] == 'la'
    assert item['featureLabel'] == '新增行数'
    assert item['value'] == 120
    assert item['baseline'] == 20
    assert item['delta'] == pytest.approx(0.31)
    assert item['direction'] == 'increases'
    assert '+0.310' in item['rationale'] and '120' in item['rationale']
    assert '拆分提交' in item['rationale']


@pytest.mark.parametrize('unit, phrase', [
    ('probability', '拉低分数'), ('logit', '拉低对数几率'),
    ('local-weight', '局部权重为负'), ('gradient', '梯度贡献为负'),
])
def test_template_uses_saved_units_without_inferring_size_or_experience(unit, phrase):
    for feature in ('la', 'exp', 'rexp', 'sexp'):
        payload = explanation_payload(explanationUnit=unit, explanation=[
            {'feature': feature, 'value': 2, 'baseline': 77.442,
             'delta': -1.934461, 'direction': 'decreases'},
        ])
        result = suggestions.build_commit_suggestions(record(), payload)
        advice = result['suggestions'][0]
        assert result['explanation']['unit'] == unit
        assert phrase in advice['rationale']
        assert '较多' not in advice['rationale'] and '有限' not in advice['rationale']
        if unit != 'probability':
            assert '拉低分数' not in advice['rationale']


def test_template_excludes_semantic_block_and_non_kamei_items():
    payload = explanation_payload(explanation=[
        {'feature': 'code-semantic', 'value': None, 'baseline': None,
         'delta': 0.9, 'direction': 'increases', 'kind': 'semantic-block'},
        {'feature': 'la', 'value': 10, 'baseline': 5, 'delta': 0.05, 'direction': 'increases'},
    ])
    result = suggestions.build_commit_suggestions(record(), payload)
    assert result['suggestions'][0]['feature'] == 'la'
    only_semantic = explanation_payload(explanation=[
        {'feature': 'code-semantic', 'value': None, 'baseline': None,
         'delta': 0.9, 'direction': 'increases', 'kind': 'semantic-block'},
    ])
    missing = suggestions.build_commit_suggestions(record(), only_semantic)
    assert missing['suggestions'] == []
    assert missing['explanation']['reasonCode'] == 'NO_KAMEI_CONTRIBUTION'


def test_template_distinguishes_not_generated_and_not_supported():
    missing = suggestions.build_commit_suggestions(record(), None, method='occlusion-mean-v1')
    assert missing['explanation']['status'] == 'not-generated'
    assert missing['explanation']['reasonCode'] == 'EXPLANATION_NOT_GENERATED'
    unsupported = suggestions.build_commit_suggestions(
        record(),
        explanation_payload(explanationStatus='not-supported',
                            explanationReason='原模型不可用', reasonCode='MODEL_NOT_READY'),
    )
    assert unsupported['explanation']['status'] == 'not-supported'
    assert unsupported['explanation']['reason'] == '原模型不可用'
    assert unsupported['suggestions'] == []


def test_defect_types_filter_current_file_and_report_missing_states():
    evidence = [
        {'fixCommit': 'f' * 40, 'path': 'src/main/java/demo/ReviewHandler.java',
         'defectTypePrimary': 'performance', 'defectTypes': ['performance', 'network'],
         'defectTypeConfidence': 'high'},
        {'fixCommit': 'e' * 40, 'path': 'src/main/java/demo/ReviewHandler.java',
         'defectTypePrimary': 'performance', 'defectTypes': ['performance'],
         'defectTypeConfidence': 'medium'},
        {'fixCommit': 'd' * 40, 'path': 'src/main/java/demo/CleanHandler.java',
         'defectTypePrimary': 'security', 'defectTypes': ['security'],
         'defectTypeConfidence': 'low'},
    ]
    result = suggestions.build_commit_suggestions(
        record(labelEvidence=evidence), explanation_payload(),
        path='src/main/java/demo/ReviewHandler.java',
    )
    types = result['defectTypes']
    assert types['status'] == 'available'
    assert types['scope'] == 'file'
    assert types['types'][0]['type'] == 'performance'
    assert types['types'][0]['label'] == '性能'
    assert types['types'][0]['count'] == 2
    assert types['types'][0]['confidence'] == 'high'
    assert types['types'][0]['fixCommits'] == ['f' * 40, 'e' * 40]

    other_file = suggestions.build_commit_suggestions(
        record(labelEvidence=evidence), explanation_payload(),
        path='src/main/java/demo/Other.java',
    )
    assert other_file['defectTypes']['status'] == 'file-not-covered'
    no_types = suggestions.build_commit_suggestions(
        record(labelEvidence=[{'fixCommit': 'a' * 40, 'path': 'x.java'}]),
        explanation_payload(),
    )
    assert no_types['defectTypes']['status'] == 'no-type-info'
    no_evidence = suggestions.build_commit_suggestions(record(), explanation_payload())
    assert no_evidence['defectTypes']['status'] == 'no-evidence'


def test_old_explanation_payload_without_new_fields_still_derives():
    legacy = {
        'repositoryId': 'repo-1',
        'viewSyncId': 'sync-1',
        'commitId': 'c' * 40,
        'modelId': 'model-1',
        'runId': 'run-1',
        'datasetVersion': None,
        'risk': 0.42,
        'explanationStatus': 'supported',
        'explanation': [
            {'feature': 'la', 'value': 10, 'baseline': 2, 'delta': 0.2, 'direction': 'increases'},
        ],
    }
    result = suggestions.build_commit_suggestions(record(), legacy)
    assert result['suggestions'][0]['explanationMethod'] is None
    assert result['suggestions'][0]['feature'] == 'la'


class FakeSync:
    def __init__(self, storage, payload=None, item=None):
        self.storage = storage
        self.sync = SimpleNamespace(storage=storage)
        self.payload = payload
        self.item = item or record()
        self.deleted = False

    def get(self, sync_id):
        return {'syncId': sync_id, 'modelId': 'model-1', 'runId': 'run-1',
                'datasetVersion': None, 'status': 'completed'}

    def repository_commit(self, repository_id, commit_id, view_sync_id=None):
        return self.item


def storage_with_explanation(tmp_path, payload):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    now = utc_now()
    with storage.connection(write=True) as db:
        db.execute(
            'INSERT INTO repository_sync(id,repository_url,branch,requested_strategy,status,'
            'stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',
            ('sync-1', 'https://github.com/example/repo', 'main', 'generic-model',
             'completed', 'completed', now, now),
        )
        db.execute(
            'INSERT INTO repository_commit(sync_id,commit_id,epoch,risk,added_lines,'
            'deleted_lines,files,features_json,label,label_note) VALUES (?,?,?,?,?,?,?,?,?,?)',
            ('sync-1', 'c' * 40, 0, 0.42, 1, 0, 1, '{}', 0, None),
        )
        db.execute(
            'INSERT INTO repository_explanation(sync_id,commit_id,method,payload_json) '
            'VALUES (?,?,?,?)',
            ('sync-1', 'c' * 40, payload.get('explanationMethod') or 'occlusion-mean-v1',
             json.dumps(payload, ensure_ascii=False)),
        )
    return storage


def test_service_requires_explanation_identity_and_file_scope(tmp_path):
    storage = storage_with_explanation(tmp_path, explanation_payload())
    service = RepositoryExplanationService(FakeSync(storage), None)
    result = service.suggestions(
        'repo-1', 'c' * 40, 'sync-1', None, 'src/main/java/demo/ReviewHandler.java')
    assert result['suggestions'][0]['feature'] == 'la'
    with pytest.raises(Exception) as missing_method:
        service.suggestions('repo-1', 'c' * 40, 'sync-1', 'not-a-method')
    assert getattr(missing_method.value, 'code', None) is not None
    with pytest.raises(Exception) as bad_path:
        service.suggestions('repo-1', 'c' * 40, 'sync-1', None, 'other/File.java')
    assert getattr(bad_path.value, 'code', None) == 'INPUT_INVALID'
    mismatch = explanation_payload(runId='another-run')
    mismatch_dir = tmp_path / 'mismatch'
    mismatch_dir.mkdir()
    storage = storage_with_explanation(mismatch_dir, mismatch)
    service = RepositoryExplanationService(FakeSync(storage), None)
    with pytest.raises(RequestError):
        service.suggestions('repo-1', 'c' * 40, 'sync-1')


def test_service_returns_not_generated_when_method_has_no_saved_payload(tmp_path):
    storage = storage_with_explanation(tmp_path, explanation_payload())
    service = RepositoryExplanationService(FakeSync(storage), None)
    result = service.suggestions('repo-1', 'c' * 40, 'sync-1', 'linear-logodds-v1')
    assert result['explanation']['status'] == 'not-generated'
    assert result['suggestions'] == []


@pytest.mark.parametrize('field,invalid', [
    ('baseline', None), ('value', True), ('value', float('inf')), ('direction', 'decreases')
])
def test_incomplete_largest_contribution_does_not_fall_back_to_smaller_one(field, invalid):
    payload = explanation_payload()
    payload['explanation'][1][field] = invalid
    result = suggestions.build_commit_suggestions(record(), payload)
    assert not result['suggestions']
    assert result['explanation']['reasonCode'] == 'INCOMPLETE_CONTRIBUTION'


def test_small_contribution_and_baseline_preserve_nonzero_evidence():
    payload = explanation_payload(explanation=[
        {'feature': 'exp', 'delta': -0.000012, 'value': 0, 'baseline': 0.000143,
         'direction': 'decreases'},
    ])
    advice = suggestions.build_commit_suggestions(record(), payload)['suggestions'][0]
    assert advice['baseline'] == 0.000143
    assert '贡献 -1.2e-05' in advice['rationale']


@pytest.mark.parametrize('requested', [None, 'occlusion-mean-v1'])
@pytest.mark.parametrize('invalid', [
    {'explanationMethod': 'linear-logodds-v1'},
    {'explanationUnit': 'logit'},
    {'explanationStatus': 'not-generated'},
])
def test_conflicting_saved_explanation_is_rejected(tmp_path, requested, invalid):
    storage = storage_with_explanation(tmp_path, explanation_payload())
    with storage.connection(write=True) as db:
        db.execute('UPDATE repository_explanation SET payload_json=?',
                   (json.dumps(explanation_payload(**invalid)),))
    service = RepositoryExplanationService(FakeSync(storage), None)
    with pytest.raises(RequestError) as error:
        service.suggestions('repo-1', 'c' * 40, 'sync-1', requested)
    assert error.value.code == 'STORAGE_UNAVAILABLE'


def test_renamed_file_uses_only_bound_snapshot_and_original_evidence(tmp_path):
    storage = storage_with_explanation(tmp_path, explanation_payload())
    original = 'src/Old.java'
    renamed = 'src/Current.java'
    snapshot = {'files': [{'status': 'renamed', 'path': renamed, 'previousPath': original}]}
    with storage.connection(write=True) as db:
        now = utc_now()
        db.execute("INSERT INTO repository(id,url,display_name,default_branch,commit_count,high_count,"
                   "medium_count,low_count,unknown_count,created_at,updated_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   ('repo-1', 'https://github.com/example/repo', 'repo', 'main', 0, 0, 0, 0, 0, now, now))
        db.execute("INSERT INTO pr_snapshot(id,repository_id,owner,name,number,base_sha,head_sha,"
                   "payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   ('snap-1', 'repo-1', 'example', 'repo', 7, 'a' * 40, 'b' * 40, json.dumps(snapshot), now))
        db.execute("UPDATE repository_sync SET source_kind='pr',source_snapshot_id='snap-1',head_commit=?",
                   ('b' * 40,))
        db.execute('INSERT INTO pr_analysis(snapshot_id,sync_id,created_at) VALUES (?,?,?)',
                   ('snap-1', 'sync-1', now))
    data = record(filePaths=[original], labelEvidence=[
        {'path': original, 'defectTypePrimary': 'performance', 'defectTypeConfidence': 'low'},
        {'path': 'unrelated.java', 'defectTypePrimary': 'network', 'defectTypeConfidence': 'medium'},
    ])
    service = RepositoryExplanationService(FakeSync(storage, item=data), None)
    result = service.suggestions('repo-1', 'c' * 40, 'sync-1', path=renamed)
    assert result['path'] == result['defectTypes']['path'] == renamed
    assert [item['type'] for item in result['defectTypes']['types']] == ['performance']
    with storage.connection(write=True) as db:
        db.execute('UPDATE repository_sync SET head_commit=?', ('f' * 40,))
    with pytest.raises(BaselineError) as error:
        service.suggestions('repo-1', 'c' * 40, 'sync-1', path=renamed)
    assert error.value.code == 'INPUT_INVALID'
