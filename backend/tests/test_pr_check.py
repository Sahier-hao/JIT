"""离线 PR 检查包与报告：身份、覆盖、哈希和个人数据边界。"""
import hashlib
import json

import pytest

from jit_baseline.catalog_storage import CatalogStorage, utc_now
from jit_baseline.pr_check import BUNDLE_FORMAT, PrCheckError, _digest, build_report, export_bundle, write_report


def _fixture(tmp_path):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    snapshot = {'snapshotId': 'snap1', 'owner': 'example', 'name': 'repo', 'number': 7, 'title': 'demo',
                'url': 'https://github.com/example/repo/pull/7', 'baseSha': 'a' * 40,
                'headSha': 'b' * 40, 'totalFiles': 3, 'filesComplete': True, 'totalCommits': 2,
                'commits': [{'sha': 'c' * 40}, {'sha': 'd' * 40}]}
    with storage.connection(write=True) as db:
        db.execute("INSERT INTO repository(id,url,display_name,default_branch,commit_count,high_count,"
                   "medium_count,low_count,unknown_count,created_at,updated_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   ('repo1', 'https://github.com/example/repo', 'repo', 'main', 0, 0, 0, 0, 0,
                    utc_now(), utc_now()))
        db.execute("INSERT INTO pr_snapshot(id,repository_id,owner,name,number,base_sha,head_sha,"
                   "payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   ('snap1', 'repo1', 'example', 'repo', 7, 'a' * 40, 'b' * 40,
                    json.dumps(snapshot), utc_now()))
        db.execute("INSERT INTO repository_sync(id,repository_url,branch,requested_strategy,status,stage,"
                   "dataset_version,run_id,model_id,created_at,updated_at,source_kind,source_snapshot_id) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   ('sync1', 'https://github.com/example/repo', 'main', 'generic-model', 'completed',
                    'completed', 'demo-v1', 'run-1', 'model-1', utc_now(), utc_now(), 'pr', 'snap1'))
        db.execute("UPDATE repository_sync SET head_commit=? WHERE id='sync1'", ('b' * 40,))
        db.execute("INSERT INTO repository_commit(sync_id,commit_id,epoch,risk,added_lines,"
                   "deleted_lines,files,features_json,label,label_note,subject,author_name) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   ('sync1', 'c' * 40, 1, 0.9, 10, 1, 2, '{}', 0, None, 'risky', 'A'))
        db.execute("INSERT INTO repository_commit(sync_id,commit_id,epoch,risk,added_lines,"
                   "deleted_lines,files,features_json,label,label_note,subject,author_name) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   ('sync1', 'd' * 40, 2, 0.2, 3, 0, 1, '{}', 0, None, 'safe', 'B'))
        db.execute(
            "INSERT INTO dataset_record(dataset_version,dataset_name,manifest_json,manifest_sha256,"
            "source_sha256,row_count,created_at) VALUES (?,?,?,?,?,?,?)",
            ('demo-v1', 'fixture', '{}', 'fixture', 'fixture', 1, utc_now()),
        )
        db.execute(
            "INSERT INTO commit_record(dataset_version,commit_id,author_time,label,label_rule) VALUES (?,?,?,?,?)",
            ('demo-v1', 'c' * 40, utc_now(), 0, 'fixture'),
        )
        db.execute(
            "INSERT INTO commit_label_evidence(dataset_version,commit_id,fix_commit_id,path,"
            "fix_time,rule_version,line_ranges_json,parent_ranges_json) "
            "VALUES (?,?,?,?,?,?,?,?)",
            ('demo-v1', 'c' * 40, 'e' * 40, 'src/a.py', '2026-10-30T00:00:00Z',
             'szz-full-v1', '[[3,4]]', '[[9,10]]'),
        )
    return storage


def test_export_and_report_keep_identity_and_coverage(tmp_path):
    storage = _fixture(tmp_path)
    bundle = export_bundle(storage, 'snap1', 'sync1')
    assert bundle['format'] == BUNDLE_FORMAT and bundle['contentSha256']
    assert bundle['coverage'] == {'commitsTotal': 2, 'commitsScored': 2}
    assert bundle['personalDataIncluded'] is False

    report = build_report(bundle)
    assert report['baseSha'] == 'a' * 40 and report['headSha'] == 'b' * 40
    assert report['snapshotId'] == 'snap1' and report['contentSha256']
    assert report['model'] == {'modelId': 'model-1', 'runId': 'run-1'}
    assert report['commits'][0]['risk'] == 0.9
    evidence = report['commits'][0]['repairEvidence'][0]
    assert evidence['fixCommit'] == 'e' * 40
    assert evidence['lineRanges'] == [[3, 4]] and evidence['parentRanges'] == [[9, 10]]
    assert evidence['diffAnchor'].startswith('diff-') and len(evidence['diffAnchor']) == 37
    assert any('缺陷概率' in item for item in report['limitations'])

    path = tmp_path / 'report.md'
    write_report(bundle, path, 'markdown')
    markdown = path.read_text(encoding='utf-8')
    assert 'PR 检查报告' in markdown
    assert '后续修复证据' in markdown
    assert '修复 diff 行' in markdown
    assert f"#diff-{hashlib.md5(b'src/a.py', usedforsecurity=False).hexdigest()}L9" in markdown


def test_identity_and_tampering_are_rejected(tmp_path):
    storage = _fixture(tmp_path)
    bundle = export_bundle(storage, 'snap1', 'sync1')
    tampered = dict(bundle, headSha='f' * 40)
    with pytest.raises(PrCheckError) as error:
        build_report(tampered)
    assert error.value.exit_code == 4

    with storage.connection(write=True) as db:
        db.execute("UPDATE repository_sync SET source_snapshot_id='other' WHERE id='sync1'")
    with pytest.raises(PrCheckError) as mismatch:
        export_bundle(storage, 'snap1', 'sync1')
    assert mismatch.value.exit_code == 3


def test_incomplete_analysis_is_not_a_report(tmp_path):
    storage = _fixture(tmp_path)
    with storage.connection(write=True) as db:
        db.execute("UPDATE repository_sync SET status='failed' WHERE id='sync1'")
    with pytest.raises(PrCheckError) as error:
        export_bundle(storage, 'snap1', 'sync1')
    assert error.value.exit_code == 2


def test_partial_report_preserves_unscored_commit_and_checks_fixed_head(tmp_path):
    storage = _fixture(tmp_path)
    with storage.connection(write=True) as db:
        db.execute('DELETE FROM repository_commit WHERE commit_id=?', ('d' * 40,))
        db.execute("UPDATE repository_commit SET subject='' WHERE sync_id='sync1'")
    bundle = export_bundle(storage, 'snap1', 'sync1')
    report, path = write_report(bundle, tmp_path / 'partial.md', 'markdown')
    assert report['coverage']['commitsScored'] == 1
    assert report['coverage']['unscoredCommitIds'] == ['d' * 40]
    assert '未评分提交' in path.read_text(encoding='utf-8')
    with storage.connection(write=True) as db:
        db.execute("UPDATE repository_sync SET head_commit=? WHERE id='sync1'", ('a' * 40,))
    with pytest.raises(PrCheckError) as mismatch:
        export_bundle(storage, 'snap1', 'sync1')
    assert mismatch.value.exit_code == 3


@pytest.fixture
def ranking_storage(tmp_path):
    storage = _fixture(tmp_path)
    with storage.connection(write=True) as db:
        row = db.execute("SELECT payload_json FROM pr_snapshot WHERE id='snap1'").fetchone()
        snapshot = json.loads(row[0])
        snapshot['files'] = [{
            'path': 'src/a.ts', 'status': 'modified', 'patchComplete': True, 'additions': 2,
            'patch': '@@ -0,0 +1,2 @@\n+first\n+second\n',
        }]
        db.execute("UPDATE pr_snapshot SET payload_json=? WHERE id='snap1'",
                   (json.dumps(snapshot),))
        evidence = {
            'schema': 'pr-model-evidence-v1', 'snapshotId': 'snap1', 'baseSha': 'a' * 40,
            'headSha': 'b' * 40, 'syncId': 'sync1',
            'model': {'modelId': 'model-1', 'method': 'm', 'name': '行级模型',
                      'sha256': 'd' * 64, 'releaseState': 'trial'},
            'explanation': {'kind': 'lime-token-contribution'}, 'inputSchema': 'schema-v1',
            'commits': [{'commitId': 'c' * 40, 'skippedFiles': [], 'lines': [
                {'path': 'src/a.ts', 'side': 'head', 'line': 1, 'text': 'first',
                 'revision': 'c' * 40, 'headLine': 1, 'score': 0.8},
                {'path': 'src/a.ts', 'side': 'head', 'line': 2, 'text': 'second',
                 'revision': 'c' * 40, 'headLine': 2, 'score': 0.2},
            ]}],
        }
        db.execute('INSERT INTO pr_analysis(snapshot_id,sync_id,created_at) VALUES (?,?,?)',
                   ('snap1', 'sync1', utc_now()))
        db.execute('UPDATE repository_sync SET feature_source_json=? WHERE id=?',
                   (json.dumps({'modelSha256': 'd' * 64}), 'sync1'))
        db.execute('INSERT INTO pr_model_evidence(sync_id,payload_json) VALUES (?,?)',
                   ('sync1', json.dumps(evidence)))
    return storage


def test_bundle_and_report_carry_pr_wide_line_ranking(ranking_storage, tmp_path):
    bundle = export_bundle(ranking_storage, 'snap1', 'sync1')
    assert bundle['lineRanking']['schema'] == 'pr-line-ranking-v1'
    assert bundle['lineRanking']['population'] == {
        'scoredLines': 2, 'top': 1, 'elevated': 0, 'baseline': 1, 'allTied': False,
    }
    report = build_report(bundle)
    assert report['lineRanking'] == bundle['lineRanking']
    markdown = build_report(bundle)
    path = tmp_path / 'ranking.md'
    write_report(bundle, path, 'markdown')
    assert 'PR 范围行级排序分档' in path.read_text(encoding='utf-8')
    assert markdown['lineRanking']['lines'][0]['tier'] == 'top'

    tampered = json.loads(json.dumps(bundle))
    tampered['lineRanking']['syncId'] = 'other'
    tampered['contentSha256'] = _digest({key: value for key, value in tampered.items()
                                         if key != 'contentSha256'})
    with pytest.raises(PrCheckError) as mismatch:
        build_report(tampered)
    assert mismatch.value.exit_code == 3


@pytest.mark.parametrize('mismatch_field', ['sync', 'model', 'artifact'])
def test_line_ranking_rechecks_saved_analysis_identity(ranking_storage, mismatch_field):
    from types import SimpleNamespace

    from jit_baseline.errors import BaselineError
    from jit_baseline.pr_review import PullRequestReview

    service = PullRequestReview(SimpleNamespace(sync=SimpleNamespace(storage=ranking_storage)))
    assert service.line_ranking('snap1', 'sync1')['population']['scoredLines'] == 2
    with ranking_storage.connection(write=True) as db:
        raw = db.execute("SELECT payload_json FROM pr_model_evidence WHERE sync_id='sync1'").fetchone()[0]
        evidence = json.loads(raw)
        if mismatch_field == 'sync':
            evidence['syncId'] = 'different-analysis'
        elif mismatch_field == 'model':
            evidence['model']['modelId'] = 'different-model'
        else:
            evidence['model']['sha256'] = 'e' * 64
        db.execute("UPDATE pr_model_evidence SET payload_json=? WHERE sync_id='sync1'",
                   (json.dumps(evidence),))

    with pytest.raises(BaselineError) as error:
        service.line_ranking('snap1', 'sync1')
    assert error.value.code == 'LINE_RANKING_INVALID'


def test_offline_report_rejects_tiers_inconsistent_with_fixed_evidence(ranking_storage):
    bundle = export_bundle(ranking_storage, 'snap1', 'sync1')
    ranking = bundle['lineRanking']
    ranking['lines'][0]['tier'], ranking['lines'][1]['tier'] = (
        ranking['lines'][1]['tier'], ranking['lines'][0]['tier'])
    bundle['contentSha256'] = _digest({key: value for key, value in bundle.items()
                                      if key != 'contentSha256'})
    with pytest.raises(PrCheckError) as error:
        build_report(bundle)
    assert error.value.code == 'IDENTITY_MISMATCH'


@pytest.mark.parametrize('case', ['commit-only', 'incomplete-files'])
def test_unavailable_line_ranking_keeps_the_commit_report(ranking_storage, tmp_path, case):
    from types import SimpleNamespace

    from jit_baseline.errors import BaselineError
    from jit_baseline.pr_review import PullRequestReview

    with ranking_storage.connection(write=True) as db:
        if case == 'commit-only':
            raw = db.execute("SELECT payload_json FROM pr_model_evidence WHERE sync_id='sync1'").fetchone()[0]
            evidence = json.loads(raw)
            evidence['commits'][0].pop('lines')
            evidence['explanation'] = {'kind': 'semantic-block-v1'}
            db.execute("UPDATE pr_model_evidence SET payload_json=? WHERE sync_id='sync1'",
                       (json.dumps(evidence),))
        else:
            raw = db.execute("SELECT payload_json FROM pr_snapshot WHERE id='snap1'").fetchone()[0]
            snapshot = json.loads(raw)
            snapshot['filesComplete'] = False
            db.execute("UPDATE pr_snapshot SET payload_json=? WHERE id='snap1'",
                       (json.dumps(snapshot),))

    service = PullRequestReview(SimpleNamespace(sync=SimpleNamespace(storage=ranking_storage)))
    with pytest.raises(BaselineError) as error:
        service.line_ranking('snap1', 'sync1')
    assert error.value.code == 'LINE_RANKING_UNAVAILABLE'
    assert ('没有保存行级' if case == 'commit-only' else '文件列表不完整') in str(error.value)
    bundle = export_bundle(ranking_storage, 'snap1', 'sync1')
    assert 'lineRanking' not in bundle
    report, markdown = write_report(bundle, tmp_path / 'unavailable.md', 'markdown')
    assert report['modelEvidence'] and report['commits']
    assert 'PR 范围行级排序分档' not in markdown.read_text(encoding='utf-8')
