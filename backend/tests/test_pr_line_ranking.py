"""PR-wide line ranking contract: population, ties, small samples and reasons."""
import pytest

from jit_baseline.research.pr_line_ranking import (
    LineRankingError,
    added_head_lines,
    build_line_ranking,
)

BASE = 'a' * 40
HEAD = 'b' * 40
COMMIT = 'c' * 40


def snapshot(files):
    return {
        'snapshotId': 'snap-1', 'baseSha': BASE, 'headSha': HEAD,
        'commits': [{'sha': COMMIT}], 'files': files,
    }


def file(path, added=3, *, patch=None, complete=True, status='modified'):
    text = patch if patch is not None else ''.join(f'+line{i}\n' for i in range(1, added + 1))
    return {
        'path': path, 'status': status, 'patchComplete': complete,
        'additions': added, 'patch': f'@@ -0,0 +1,{added} @@\n{text}',
    }


def line(path, number, score, *, commit=COMMIT, head=True, reason=None, text=None):
    row = {
        'path': path, 'side': 'head' if head else 'base', 'line': number,
        'text': text or f'line{number}', 'revision': commit,
        'headLine': number if head else None, 'score': score, 'reason': reason,
    }
    return row


def evidence(rows, *, commit=COMMIT, skipped=None, model=None):
    return {
        'schema': 'pr-model-evidence-v1', 'snapshotId': 'snap-1',
        'baseSha': BASE, 'headSha': HEAD, 'syncId': 'sync-1',
        'model': model or {'modelId': 'model-1', 'method': 'm', 'name': 'Model',
                           'sha256': 'd' * 64, 'releaseState': 'trial'},
        'explanation': {'kind': 'lime-token-contribution'},
        'inputSchema': 'schema-v1',
        'commits': [{'commitId': commit, 'lines': rows, 'skippedFiles': skipped or []}],
    }


def test_patch_parser_counts_real_added_lines_and_accepts_double_plus_content():
    lines, added = added_head_lines('@@ -1,2 +1,3 @@\n context\n+++content\n-removed\n')
    assert lines == {2}
    assert added == 1


def test_pr_wide_tiers_use_cross_file_denominator():
    result = build_line_ranking(
        snapshot([file('a.ts', 5), file('b.ts', 5)]),
        evidence([line('a.ts', number, 11 - number) for number in range(1, 6)]
                 + [line('b.ts', number, 5 - number) for number in range(1, 6)]),
    )
    assert result['population'] == {'scoredLines': 10, 'top': 1, 'elevated': 2,
                                    'baseline': 7, 'allTied': False}
    top = [row for row in result['lines'] if row['tier'] == 'top']
    assert [(row['path'], row['line']) for row in top] == [('a.ts', 1)]
    assert [row['rank'] for row in result['lines']] == list(range(1, 11))


def test_equal_scores_share_the_lowest_qualifying_tier():
    rows = [line('a.ts', 1, 0.9), line('a.ts', 2, 0.5), line('a.ts', 3, 0.5)]
    result = build_line_ranking(snapshot([file('a.ts')]), evidence(rows))
    tiers = {row['line']: row['tier'] for row in result['lines']}
    assert tiers == {1: 'top', 2: 'baseline', 3: 'baseline'}
    assert all(row['tieGroupSize'] == 2 for row in result['lines'] if row['line'] > 1)


def test_all_tied_does_not_invent_a_top_tier():
    result = build_line_ranking(
        snapshot([file('a.ts')]),
        evidence([line('a.ts', number, 0.0) for number in range(1, 4)]),
    )
    assert result['population'] == {'scoredLines': 3, 'top': 0, 'elevated': 0,
                                    'baseline': 3, 'allTied': True}
    assert {row['tier'] for row in result['lines']} == {'baseline'}


def test_single_line_is_top():
    result = build_line_ranking(snapshot([file('a.ts', 1)]), evidence([line('a.ts', 1, 0.4)]))
    assert result['population']['top'] == 1 and result['population']['scoredLines'] == 1


def test_duplicate_target_line_uses_the_last_occurrence():
    first = 'd' * 40
    second = 'e' * 40
    payload = evidence([line('a.ts', 1, 0.1, commit=first)], commit=first)
    payload['commits'].append({'commitId': second, 'lines': [line('a.ts', 1, 0.9, commit=second)],
                               'skippedFiles': []})
    snap = snapshot([file('a.ts', 1)])
    snap['commits'] = [{'sha': first}, {'sha': second}]
    result = build_line_ranking(snap, payload)
    assert len(result['lines']) == 1
    assert result['lines'][0]['score'] == 0.9
    assert result['lines'][0]['commitId'] == second


def test_reasons_and_non_rankable_lines_are_reported_without_scores():
    rows = [
        line('a.ts', 1, 0.7),
        line('a.ts', 2, None, reason='truncated'),
        line('b.ts', 1, 0.5),
        {'path': 'b.ts', 'side': 'head', 'line': 2, 'text': 'x', 'revision': COMMIT,
         'headLine': None, 'score': 0.3, 'mappingReason': 'rewritten'},
        line('c.ts', 1, 0.9),
    ]
    result = build_line_ranking(
        snapshot([file('a.ts'), file('b.ts'), file('c.ts', complete=False)]),
        evidence(rows, skipped=[{'path': 'c.ts', 'reason': 'unsupported-language'}]),
    )
    files = {row['path']: row for row in result['files']}
    assert files['a.ts']['status'] == 'scored' and files['a.ts']['unscoredLines'] == 1
    assert 'truncated' in files['a.ts']['reasonCodes']
    assert files['b.ts']['status'] == 'scored' and files['b.ts']['unmappedLines'] == 1
    assert files['c.ts']['status'] == 'unsupported-language'
    assert result['population']['scoredLines'] == 2


def test_patch_incomplete_and_deleted_files_are_not_ranked():
    result = build_line_ranking(
        snapshot([file('a.ts', complete=False), file('b.ts', status='removed')]),
        evidence([line('a.ts', 1, 0.9), line('b.ts', 1, 0.8)]),
    )
    assert result['population']['scoredLines'] == 0
    assert {row['path']: row['status'] for row in result['files']} == {
        'a.ts': 'patch-incomplete', 'b.ts': 'deleted',
    }


def test_identity_mismatch_is_rejected():
    with pytest.raises(LineRankingError):
        build_line_ranking(snapshot([file('a.ts')]),
                           dict(evidence([line('a.ts', 1, 0.5)]), headSha='f' * 40))
    with pytest.raises(LineRankingError):
        build_line_ranking(snapshot([file('a.ts')]),
                           dict(evidence([line('a.ts', 1, 0.5)]), schema='other'))



def test_unscored_commit_keeps_the_saved_file_skip_reason():
    snapshot_data = snapshot([file('excluded.java'), file('scored.ts')])
    skipped = 'e' * 40
    snapshot_data['commits'].append({'sha': skipped})
    saved = evidence([line('scored.ts', 1, 0.4)])
    saved['skippedCommits'] = [{
        'commitId': skipped,
        'files': [{'path': 'excluded.java', 'reason': 'unsupported-language'}],
    }]

    ranking = build_line_ranking(snapshot_data, saved)
    excluded, scored = ranking['files']
    assert excluded['status'] == 'unsupported-language'
    assert excluded['reasonCodes'] == ['unsupported-language']
    assert scored['status'] == 'scored'
    assert ranking['population']['scoredLines'] == 1


def test_latest_unscored_occurrence_removes_the_old_rank():
    earlier = 'd' * 40
    later = 'e' * 40
    snapshot_data = snapshot([file('a.ts', 1)])
    snapshot_data['commits'] = [{'sha': earlier}, {'sha': later}]
    saved = evidence([line('a.ts', 1, 0.9, commit=earlier)], commit=earlier)
    saved['commits'].append({
        'commitId': later,
        'lines': [line('a.ts', 1, None, commit=later, reason='truncated')],
    })

    rank = build_line_ranking(snapshot_data, saved)
    assert rank['lines'] == []
    assert rank['population']['scoredLines'] == 0
    assert rank['files'][0]['status'] == 'unscored'
    assert rank['files'][0]['unscoredLines'] == 1
    assert rank['files'][0]['reasonCodes'] == ['truncated']
