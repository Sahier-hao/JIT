"""研究模型生命周期、发布评价报告与模型卡投影。"""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.catalog import ModelCatalog
from jit_baseline.catalog_storage import CatalogStorage, MIGRATIONS, _apply, utc_now
from jit_baseline.errors import BaselineError
from jit_baseline.model_cards import ModelCardService

MODEL_ID = '11111111-1111-4111-8111-111111111111'
NORMAL_ID = '22222222-2222-4222-8222-222222222222'
TRIAL_RUN_ID = '33333333-3333-4333-8333-333333333333'
TRIAL_DATASET_ID = '44444444-4444-4444-8444-444444444444'
TRIAL_ARTIFACT_RUN = 'a' * 64
TRIAL_HASH = 'b' * 64


def report(model_id=MODEL_ID, artifact_run_id=TRIAL_ARTIFACT_RUN, sha=TRIAL_HASH, **changes):
    value = {
        'kind': 'research-model-evaluation-report',
        'reportVersion': 1,
        'model': {'modelId': model_id, 'artifactRunId': artifact_run_id, 'modelSha256': sha},
        'protocol': {'name': 'external-pr-commit-evaluation', 'version': '1'},
        'sample': {
            'repositories': [{'name': 'apache/ant-ivy', 'url': 'https://github.com/apache/ant-ivy',
                              'revision': 'a' * 40}],
            'commitCount': 300, 'positiveCount': 24, 'lineCount': 1200,
        },
        'languages': ['java'],
        'commitMetrics': {'averagePrecision': 0.42, 'rocAuc': 0.78,
                          'recall20Loc': 0.31, 'popt': 0.86},
        'lineMetrics': {'available': False, 'reason': '报告只评价提交排序'},
        'latency': {'p50Ms': 120, 'p95Ms': 300, 'device': 'cpu'},
        'sampleThresholds': {'minCommits': 200, 'minPositiveCommits': 20, 'met': True,
                             'reasons': []},
        'conclusion': {'status': 'qualified', 'summary': '外部 PR 样本上优于基线', 'reasons': []},
        'approvedBy': 'admin',
        'generatedAt': '2026-12-04T00:00:00Z',
    }
    value.update(changes)
    return value


USER_MANIFEST = {
    'format': 'jitline-user-v1',
    'inputSchema': 'jitline-git-multilanguage-v1',
    'languages': ['java'],
    'dataset': {
        'variant': 'user-text-dataset',
        'split': 'temporal-70-15-15',
        'sources': {'java': {'datasetVersion': 'repo-v1', 'trainRows': 100, 'testRows': 20,
                             'trainPositives': 10}},
    },
    'evaluation': {
        'train': {'averagePrecision': {'value': 0.8, 'reason': None}},
        'validation': {'averagePrecision': {'value': 0.7, 'reason': None}},
        'test': {'averagePrecision': {'value': 0.35, 'reason': None},
                 'rocAuc': {'value': 0.72, 'reason': None}},
    },
}


def _insert_model(store, model_id, run_key, payload, *, lifecycle='trial', owner=None):
    with store.connection(write=True) as db:
        db.execute('INSERT INTO dataset_version VALUES (?,?,?)', (f'data-{run_key}', f'v-{run_key}', '{}'))
        db.execute('INSERT INTO experiment_run VALUES (?,?,?,?,?)',
                   (f'run-{run_key}', f'artifact-{run_key}', f'data-{run_key}', '{}', '{}'))
        db.execute('INSERT INTO run_location VALUES (?,?,?,?,?,?,?)',
                   (f'loc-{run_key}', f'run-{run_key}', f'key-{run_key}',
                    json.dumps({'manifest': {'dataset': {'variant': 'test'}}, 'sha256': 'd' * 64}),
                    '{}', '{}', utc_now()))
        db.execute(
            'INSERT INTO model_version(id,run_id,preferred_location_id,state,error_code,'
            'payload_json,owner_user_id,lifecycle_state) VALUES (?,?,?,?,?,?,?,?)',
            (model_id, f'run-{run_key}', f'loc-{run_key}', 'ready', None,
             json.dumps(payload, ensure_ascii=False), owner, lifecycle))


def trial_payload(model_id=MODEL_ID, owner=None):
    return {
        'modelId': model_id, 'runId': TRIAL_RUN_ID, 'artifactRunId': TRIAL_ARTIFACT_RUN,
        'sha256': TRIAL_HASH, 'datasetVersion': TRIAL_DATASET_ID,
        'artifactDatasetVersion': f'jitline:java:{TRIAL_ARTIFACT_RUN}',
        'artifactModelId': 'jitline-author-v1',
        'featureSchemaVersion': 'jitline-git-java-v1',
        'releaseState': 'trial', 'name': 'JITLine · Java 试用', 'method': 'jitline-author-v1',
        'languages': ['java'], 'tasks': ['commit-score', 'line-ranking'],
        'explanationKind': 'lime-token-contribution',
        'featureSchema': {'version': 'jitline-git-java-v1', 'jsonPredictionSupported': False,
                          'input': 'pinned-git-commit'}, 'limitations': ['探索性试用'],
        'jsonPredictionSupported': False, 'origin': 'local',
        'trainingEnvironment': {}, 'verificationEnvironment': {}, 'reproducibility': {},
        'ownerUserId': owner,
    }


def normal_payload():
    return {
        'modelId': NORMAL_ID, 'runId': 'run-normal', 'artifactRunId': 'artifact-normal',
        'sha256': 'c' * 64, 'featureSchemaVersion': 'kamei14-git-v2',
        'name': '逻辑回归', 'method': 'logistic-regression-l2-v1',
        'languages': [], 'tasks': ['commit-score'], 'featureSchema': {'input': 'commit-features'},
        'limitations': [],
    }


@pytest.fixture
def catalog(tmp_path):
    store = CatalogStorage(tmp_path / 'catalog.sqlite3')
    store.initialize()
    _insert_model(store, MODEL_ID, 'trial', trial_payload())
    _insert_model(store, NORMAL_ID, 'normal', normal_payload(), lifecycle='released')
    value = ModelCatalog(store, tmp_path / 'artifacts')
    value.load_pr_trial = lambda model_id: (
        None, value.identity(model_id), 'e' * 64, {}, USER_MANIFEST)
    return value


def test_migration_backfills_trial_without_changing_normal_models(tmp_path):
    path = tmp_path / 'catalog.sqlite3'
    raw = sqlite3.connect(path)
    raw.execute('BEGIN')
    for number, migration in MIGRATIONS:
        if number <= 47:
            _apply(raw, migration)
    raw.execute('INSERT INTO schema_migration VALUES (?,?)', (47, utc_now()))
    raw.execute("INSERT INTO dataset_version VALUES ('d1','v1','{}')")
    raw.execute("INSERT INTO experiment_run VALUES ('r1','a1','d1','{}','{}')")
    raw.execute("INSERT INTO experiment_run VALUES ('r2','a2','d1','{}','{}')")
    raw.execute("INSERT INTO run_location VALUES ('l1','r1','x','{}','{}','{}','2026-01-01')")
    raw.execute("INSERT INTO run_location VALUES ('l2','r2','y','{}','{}','{}','2026-01-01')")
    raw.execute("INSERT INTO model_version(id,run_id,preferred_location_id,state,error_code,payload_json) "
                "VALUES ('m1','r1','l1','ready',NULL,?)",
                (json.dumps({'featureSchemaVersion': 'jitline-git-java-v1',
                             'releaseState': 'trial'}),))
    raw.execute("INSERT INTO model_version(id,run_id,preferred_location_id,state,error_code,payload_json) "
                "VALUES ('m2','r2','l2','ready',NULL,?)",
                (json.dumps({'featureSchemaVersion': 'kamei14-git-v2'}),))
    raw.commit()
    raw.close()
    CatalogStorage(path).initialize()
    with CatalogStorage(path).connection() as db:
        assert [tuple(row) for row in db.execute(
            'SELECT id,lifecycle_state FROM model_version ORDER BY id')] == [
            ('m1', 'trial'), ('m2', 'released')]
    assert list(tmp_path.glob('catalog.sqlite3.before-v47-*.sqlite3'))


def test_lifecycle_requires_matching_qualified_report_and_writes_audit(catalog):
    assert catalog.lifecycle(MODEL_ID)['evaluation'] == {'available': False, 'reason': '未评估'}
    with pytest.raises(BaselineError) as error:
        catalog.update_policy(MODEL_ID, {'isDefault': True})
    assert error.value.code == 'MODEL_NOT_RELEASED'
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(MODEL_ID, 'released', 'admin')
    assert error.value.code == 'REPORT_REQUIRED'
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=report(artifact_run_id='other'))
    assert error.value.code == 'REPORT_INVALID'
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=report(
            conclusion={'status': 'unqualified', 'summary': '未通过', 'reasons': ['样本不足']}))
    assert error.value.code == 'RELEASE_UNQUALIFIED'
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=report(
            sampleThresholds={'minCommits': 200, 'minPositiveCommits': 20, 'met': False,
                              'reasons': ['样本不足']}))
    assert error.value.code == 'REPORT_INVALID'

    candidate = catalog.set_lifecycle(MODEL_ID, 'candidate', 'admin', reason='准备评价')
    assert candidate['changed'] is True and candidate['lifecycleState'] == 'candidate'
    same = catalog.set_lifecycle(MODEL_ID, 'candidate', 'admin')
    assert same['changed'] is False
    released = catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=report(),
                                     reason='外部报告合格')
    assert released['lifecycleState'] == 'released'
    assert released['evaluation']['status'] == 'qualified'
    assert released['evaluation']['approvedBy'] == 'admin'
    lifecycle = catalog.lifecycle(MODEL_ID)
    assert lifecycle['lifecycleState'] == 'released'
    assert [event['toState'] for event in lifecycle['events']] == ['released', 'candidate']
    assert lifecycle['events'][-1]['reason'] == '准备评价'
    assert lifecycle['events'][0]['reportId'] == released['reportId']
    with pytest.raises(BaselineError) as error:
        catalog.update_policy(MODEL_ID, {'isDefault': True})
    assert error.value.code == 'INPUT_SCHEMA_MISMATCH'
    assert catalog.set_lifecycle(MODEL_ID, 'trial', 'admin')['lifecycleState'] == 'trial'
    assert len(catalog.lifecycle(MODEL_ID)['events']) == 3


def test_override_release_records_insufficient_evidence(catalog):
    insufficient = report(
        commitMetrics={'averagePrecision': None, 'rocAuc': None,
                       'recall20Loc': None, 'popt': None},
        metricReasons={'averagePrecision': '没有真实标签'},
        sample={'repositories': [{'name': 'example'}], 'commitCount': 6,
                'positiveCount': 0, 'lineCount': None},
        sampleThresholds={'minCommits': 200, 'minPositiveCommits': 20, 'met': False,
                          'reasons': ['样本不足且没有标签']},
        conclusion={'status': 'insufficient-evidence', 'summary': '真实推理但未达门槛',
                    'reasons': ['6 个 PR，无标签']})
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=insufficient,
                              reason='先发布')
    assert error.value.code == 'RELEASE_UNQUALIFIED'
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=insufficient, override=True)
    assert error.value.code == 'INPUT_INVALID'
    result = catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=insufficient,
                                   override=True, reason='产品负责人要求先发布')
    assert result['lifecycleState'] == 'released'
    assert result['overridden'] is True
    assert result['evaluation']['status'] == 'insufficient-evidence'
    event = catalog.lifecycle(MODEL_ID)['events'][0]
    assert event['reason'].startswith('人工发布（未达门槛）：')
    assert event['reason'].endswith('产品负责人要求先发布')


def test_lifecycle_rejects_normal_models_and_default_rollback(catalog):
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(NORMAL_ID, 'trial', 'admin')
    assert error.value.code == 'MODEL_LIFECYCLE_UNSUPPORTED'
    catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=report())
    with catalog.store.connection(write=True) as db:
        db.execute('UPDATE model_default SET model_id=? WHERE singleton=1', (MODEL_ID,))
    with pytest.raises(BaselineError) as error:
        catalog.set_lifecycle(MODEL_ID, 'trial', 'admin')
    assert error.value.code == 'DEFAULT_MODEL_REQUIRED'
    assert catalog.lifecycle_state(MODEL_ID) == 'released'


def test_model_card_shows_trial_evaluation_and_user_training_metrics(catalog):
    card = ModelCardService(catalog).get(MODEL_ID)
    assert card['lifecycleState'] == 'trial' and card['lifecycleLabel'] == '试用'
    assert card['evaluation'] == {'available': False, 'reason': '未评估'}
    assert card['research']['available'] is True
    assert card['research']['datasetVersion'] == 'repo-v1'
    assert card['research']['split'] == 'temporal-70-15-15'
    assert card['research']['metrics']['averagePrecision']['value'] == 0.35
    assert card['research']['metricsByPartition']['test']['available'] is True

    catalog.set_lifecycle(MODEL_ID, 'released', 'admin', report=report())
    card = ModelCardService(catalog).get(MODEL_ID)
    assert card['lifecycleState'] == 'released'
    assert card['evaluation']['available'] is True
    assert card['evaluation']['status'] == 'qualified'
    assert card['evaluation']['sample']['commitCount'] == 300


def test_lifecycle_api_is_admin_only_and_enforces_reports(tmp_path, catalog):
    app = create_app(tmp_path / 'missing', database=catalog.store.path,
                     artifact_root=tmp_path / 'artifacts')
    app.state.catalog.load_pr_trial = catalog.load_pr_trial
    with TestClient(app) as client:
        choices = client.get('/api/v1/repository-models').json()['models']
        choice = next(item for item in choices if item['modelId'] == MODEL_ID)
        assert choice['research'] is True
        assert choice['lifecycleState'] == 'trial' and choice['lifecycleLabel'] == '试用'
        assert choice['prPredictionSupported'] is True
        assert client.get(f'/api/v1/models/{MODEL_ID}/lifecycle').status_code == 401
        assert client.post('/api/admin/setup', json={
            'username': 'admin', 'password': 'lifecycle-test-password'}).status_code == 201
        body = client.get(f'/api/v1/models/{MODEL_ID}/lifecycle').json()
        assert body['lifecycleState'] == 'trial'
        assert body['evaluation']['available'] is False
        normal = client.get(f'/api/v1/models/{NORMAL_ID}/lifecycle')
        assert normal.status_code == 200
        assert normal.json()['lifecycleState'] == 'released'
        rejected = client.post(f'/api/v1/models/{NORMAL_ID}/lifecycle', json={'state': 'trial'})
        assert rejected.status_code == 422
        assert rejected.json()['error']['code'] == 'MODEL_LIFECYCLE_UNSUPPORTED'
        assert client.post(f'/api/v1/models/{MODEL_ID}/lifecycle',
                           json={'state': 'candidate'}).json()['lifecycleState'] == 'candidate'
        missing = client.post(f'/api/v1/models/{MODEL_ID}/lifecycle', json={'state': 'released'})
        assert missing.status_code == 409
        assert missing.json()['error']['code'] == 'REPORT_REQUIRED'
        invalid = client.post(f'/api/v1/models/{MODEL_ID}/lifecycle',
                              json={'state': 'released', 'report': report(artifact_run_id='x')})
        assert invalid.status_code == 422
        assert invalid.json()['error']['code'] == 'REPORT_INVALID'
        uploaded = client.post(f'/api/v1/models/{MODEL_ID}/evaluation-reports',
                               json={'report': report()})
        assert uploaded.status_code == 201, uploaded.text
        report_id = uploaded.json()['reportId']
        assert client.post(f'/api/v1/models/{MODEL_ID}/evaluation-reports',
                           json={'report': report()}).status_code == 200
        released = client.post(f'/api/v1/models/{MODEL_ID}/lifecycle',
                               json={'state': 'released', 'reportId': report_id, 'reason': '批准'})
        assert released.status_code == 200, released.text
        assert released.json()['lifecycleState'] == 'released'
        lifecycle = client.get(f'/api/v1/models/{MODEL_ID}/lifecycle').json()
        assert lifecycle['evaluation']['status'] == 'qualified'
        assert lifecycle['events'][-1]['actor'] == 'admin'
        detail = client.get(f'/api/v1/models/{MODEL_ID}').json()
        from test_openapi import document, jsonschema
        from referencing import Registry
        from referencing.jsonschema import DRAFT202012
        doc = document()
        registry = Registry().with_resource('urn:jit:openapi', DRAFT202012.create_resource(doc))
        for name, payload in (('ModelLifecycle', lifecycle), ('ModelDetail', detail),
                              ('ModelCard', detail['card']),
                              ('ModelLifecycleChange', released.json()),
                              ('ModelEvaluationReportStored', uploaded.json())):
            jsonschema.Draft202012Validator(
                {'$ref': f'urn:jit:openapi#/components/schemas/{name}'},
                registry=registry).validate(payload)
        assert client.post('/api/admin/logout').status_code == 204
        assert client.get(f'/api/v1/models/{MODEL_ID}/lifecycle').status_code == 401
