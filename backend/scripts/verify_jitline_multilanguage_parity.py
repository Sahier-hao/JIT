"""核对多语言 JITLine 产物在固定 Git 上的在线推理与离线训练口径一致。"""
import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from jit_baseline.author_repro import jitline, jitline_package as package
from jit_baseline.author_repro.jitline_training import SPLIT
from jit_baseline.config import BACKEND
from jit_baseline.evaluation_matrix import load_dataset
from jit_baseline.ml import collect
from jit_baseline.multilang_languages import language_for_path
from jit_baseline.services.pr_git_input import read_trial_commits
from jit_baseline.splits import split_records


def _test_rows(language, entry):
    dataset = load_dataset(BACKEND / entry['manifest'])
    parts, _, _ = split_records(dataset['records'], SPLIT)
    wanted = {row['id']: row for row in parts['test']}
    texts, paths = defaultdict(list), defaultdict(set)
    with (BACKEND / entry['candidatePath']).open(encoding='utf-8') as handle:
        for raw in handle:
            row = json.loads(raw)
            if row['commitId'] in wanted and row['side'] == 'new' and language_for_path(row['path']) == language:
                texts[row['commitId']].append(row['text'])
                paths[row['commitId']].add(row['path'])
    return [dict(row, code=package.added_code(texts[row['id']]), paths=sorted(paths[row['id']]))
            for row in wanted.values() if texts[row['id']]]


def _select(rows):
    positives = [row for row in rows if row['label'] == 1]
    negatives = [row for row in rows if row['label'] == 0]
    return (positives[:1] + negatives[:1]) or rows[:2]


def _verify(language, entry, row, bundle):
    vectorizer, model, _, _, _ = bundle
    snapshot = {'headSha': entry['revision'], 'commitsComplete': True,
                'commits': [{'sha': row['id']}], 'files': [{'path': path} for path in row['paths']]}
    repository = BACKEND / entry['sourceRepo']
    started = time.perf_counter()
    online, = read_trial_commits(repository, snapshot, languages=(language,), schema=collect.SCHEMA_NAME)
    code = package.added_code(line['text'] for line in online['lines'] if line['side'] == 'head')
    if code != row['code']:
        raise AssertionError(f'{language} {row["id"]}: 在线新增行与训练输入不一致')
    feature_delta = max(abs(float(online['features'][name]) - float(row['metrics'][name]))
                        for name in jitline.METRIC_FEATURES)
    online['code'] = code
    prediction, = package.predict(bundle, [online])
    offline = float(model.predict_proba(jitline.input_matrix(vectorizer, [dict(row, features=row['metrics'])]))[0, 1])
    score_delta = abs(prediction['score'] - offline)
    mapped = [line for line in prediction['lines'] if line['headLine'] is not None and line['score'] is not None]
    top = max(mapped, key=lambda line: line['score']) if mapped else None
    if top is not None:
        path = top.get('headPath', top['path'])
        content = collect._run(repository, ['show', f"{entry['revision']}:{path}"]).stdout.splitlines()
        if content[top['headLine'] - 1] != top['text']:
            raise AssertionError(f'{language} {row["id"]}: 最高分行与固定源码不一致')
    return {'commitId': row['id'], 'label': row['label'], 'score': prediction['score'],
            'offlineScore': offline, 'scoreDelta': score_delta, 'featureMaxDelta': feature_delta,
            'coverage': prediction.get('coverage'), 'mappedLines': len(mapped),
            'topLine': None if top is None else {'path': top.get('headPath', top['path']),
                                                  'line': top['headLine'], 'score': top['score']},
            'seconds': round(time.perf_counter() - started, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((args.package / package.MANIFEST).read_text(encoding='utf-8'))
    bundle = package.load(args.package, package.digest(args.package / package.MANIFEST))
    _, _, _, _, loaded = bundle
    config = json.loads((BACKEND / 'jit_baseline/multilanguage_registry.json').read_text(encoding='utf-8'))
    report = {'package': str(args.package), 'manifestSha256': package.digest(args.package / package.MANIFEST),
              'format': loaded['format'], 'languages': {}}
    failures = []
    for language in manifest['languages']:
        entry = config['languages'][language]['entries'][0]
        rows = _select(_test_rows(language, entry))
        checks = []
        for row in rows:
            try:
                checks.append(_verify(language, entry, row, bundle))
            except AssertionError as error:
                failures.append(str(error))
                checks.append({'commitId': row['id'], 'error': str(error)})
        report['languages'][language] = {'repository': entry['url'], 'revision': entry['revision'],
                                         'checks': checks}
    report['passed'] = not failures
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({language: {'checked': len(value['checks']),
                                 'maxScoreDelta': max((check.get('scoreDelta', 1) for check in value['checks']), default=None),
                                 'maxFeatureDelta': max((check.get('featureMaxDelta', 1) for check in value['checks']), default=None),
                                 'seconds': sum(check.get('seconds', 0) for check in value['checks'])}
                          for language, value in report['languages'].items()},
                     ensure_ascii=False, indent=1))
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
