"""冻结并评价目标语言外部仓库上的现有 PR 试用包。"""
import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from jit_baseline.data import review_cost
from jit_baseline.errors import BaselineError
from jit_baseline.ml import collect
from jit_baseline.multilang_languages import LANGUAGE_LABELS
from jit_baseline.multilanguage import load_registry
from jit_baseline.research import line_candidates
from jit_baseline.services.pr_git_input import _changes, _features


def digest(value):
    return hashlib.sha256(value).hexdigest()


def write_json(path, value):
    pending = path.with_suffix(path.suffix + '.tmp')
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    pending.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_rows(path, rows):
    with path.open('w', encoding='utf-8', newline='\n') as output:
        for row in rows:
            output.write(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n')


def sample_members(wanted, records, maximum):
    """按时间秩取各等宽区间中点，标签不参与取样。"""
    if maximum is None:
        return sorted(wanted)
    if type(maximum) is not int or maximum < 1:
        raise ValueError('每仓库提交上限必须为正整数')
    if len(wanted) <= maximum:
        return sorted(wanted)
    ordered = sorted(wanted, key=lambda sha: (records[sha]['epoch'], sha))
    return sorted(ordered[(2 * index + 1) * len(ordered) // (2 * maximum)] for index in range(maximum))


def prepare(protocol, protocol_hash, name, repository, output):
    source = protocol['repositories'][name]
    revision, language = source['revision'], protocol['language']
    if not repository.is_dir():
        raise ValueError('必须提供已有 Git 仓库')
    remote = collect._run(repository, ['remote', 'get-url', 'origin']).stdout.strip()
    if remote.rstrip('/').removesuffix('.git') != source['url']:
        raise ValueError('本地仓库的 origin 与冻结协议不符')
    output.mkdir(parents=True, exist_ok=False)
    state = {'repository': source, 'language': language, 'protocolSha256': protocol_hash, 'status': 'running'}
    state_file = output / 'input.json'
    write_json(state_file, state)
    try:
        collected = collect.collect(str(repository), branch=revision, revision=revision, since=protocol['since'],
                                    until=protocol['until'], observe_through=protocol['observeThrough'],
                                    maturity_days=protocol['maturityDays'], limit=protocol['limit'],
                                    szz=protocol['szz'], schema=protocol['featureSchema'])
        csv = output / 'collection.csv'
        csv.write_bytes(collected['csv'])
        records = {row['id']: row for row in collected['records'] if row['labelStatus'] != 'immature'
                   and row['metrics']['la'] > 0 and review_cost(row) <= 10000
                   and row['metrics']['nf'] <= 100 and language in row['languageByPath'].values()}
        candidates_file = output / 'candidates.jsonl'
        candidate_summary = line_candidates.export_candidates({
            'dataset': name, 'version': revision, 'collection': collected['collection'],
            'file': {'path': str(csv), 'sha256': digest(collected['csv'])},
        }, repository, candidates_file)
        wanted = {row['commitId'] for row in line_candidates._rows(candidates_file)
                  if row['language'] == language and row['commitId'] in records}
        selected = sample_members(wanted, records, protocol.get('maxCommitsPerRepository'))
        v2 = _features(repository, revision, set(selected), schema=protocol['featureSchema'])
        v3 = _features(repository, revision, set(selected), schema=protocol['textFeatureSchema'])
        inputs, dropped = [], Counter()
        for sha in selected:
            row = v2[sha]
            try:
                lines, skipped = _changes(repository, row, sha, {file['path'] for file in row['files']}, languages=(language,))
            except BaselineError as exc:
                dropped[exc.code] += 1
                continue
            if not any(line['side'] == 'head' and line['text'].strip() for line in lines):
                dropped['没有可用的目标语言新增代码'] += 1
                continue
            message = collect._run(repository, ['show', '-s', '--format=%B', sha]).stdout.rstrip('\n')
            inputs.append({'id': sha, 'message': message, 'features': row['features'],
                           'textFeatures': v3[sha]['features'], 'lines': lines, 'skippedFiles': skipped})
        members = [{'id': row['id'], 'label': records[row['id']]['label'],
                    'epoch': records[row['id']]['epoch'], 'metrics': records[row['id']]['metrics']}
                   for row in inputs]
        write_rows(output / 'members.jsonl', members)
        write_rows(output / 'inputs.jsonl', inputs)
        files = ['collection.csv', 'candidates.jsonl', 'members.jsonl', 'inputs.jsonl']
        state.update(status='completed', observation=collected['observation'], szz=collected['collection']['szz'],
                     gitVersion=collected['collection']['gitVersion'], rawCommits=len(collected['records']),
                     commitsWithCandidates=len(wanted), selectedBeforeInputValidation=len(selected),
                     members=len(members), positives=sum(row['label'] for row in members),
                     excluded=dict(dropped), candidateSummary=candidate_summary,
                     files={file: digest((output / file).read_bytes()) for file in files})
    except Exception as exc:
        state.update(status='failed', error={'type': type(exc).__name__, 'message': str(exc)})
        raise
    finally:
        write_json(state_file, state)


def checked_input(directory, protocol_hash):
    source = read_json(directory / 'input.json')
    if source['status'] != 'completed' or source['protocolSha256'] != protocol_hash:
        raise ValueError('输入未完成或协议摘要不一致')
    for file, declared in source['files'].items():
        if digest((directory / file).read_bytes()) != declared:
            raise ValueError(f'冻结输入摘要不一致：{file}')
    return source


def line_key(commit, row):
    return commit, row['path'], row['line'], row['text']


def run_id(protocol_hash, input_hash, method):
    return digest(f'{protocol_hash}:{input_hash}:{method}'.encode())


def evidence_rows(directory, language, members):
    rows = [row for row in line_candidates._rows(directory / 'candidates.jsonl')
            if row['language'] == language and row['commitId'] in members]
    positive_commits = {row['commitId'] for row in rows if row['labelStatus'] == 'positive'}
    return sorted((row for row in rows if row['commitId'] in positive_commits),
                  key=lambda row: (row['commitId'], row['path'], row['line']))


def model_predictions(protocol, artifacts, method, inputs, positive_commits):
    from jit_baseline.author_repro import jitline, jitline_package

    identity = protocol['models'][method]
    directory = artifacts / method
    if method == jitline_package.LOCAL_METHOD:
        bundle = jitline_package.load(directory, identity['manifestSha256'])
        manifest, weights = bundle[-1], jitline_package.WEIGHTS
        vectorizer, model = bundle[:2]
        for row in inputs:
            row['code'] = jitline_package.added_code(line['text'] for line in row['lines'] if line['side'] == 'head')
        commit_scores = model.predict_proba(jitline.input_matrix(vectorizer, inputs))[:, 1]
        explanations = iter(jitline_package.predict(bundle, [row for row in inputs if row['id'] in positive_commits]))

        def predicted():
            for row, risk in zip(inputs, commit_scores, strict=True):
                yield next(explanations) if row['id'] in positive_commits else {
                    'commitId': row['id'], 'score': float(risk), 'lines': [], 'coverage': {},
                }
    else:
        from jit_baseline.author_repro import pr_text_package as runtime

        runtime.torch.set_num_threads(2)
        runtime.torch.set_num_interop_threads(1)
        bundle, manifest = runtime.load(directory, identity['manifestSha256'])
        weights = runtime.CHECKPOINT

        def predicted():
            return runtime.predict(bundle, (dict(row, features=row['textFeatures']) for row in inputs))
    if (manifest['format'] != method or manifest['files'][weights] != identity['modelSha256']
            or protocol['language'] not in manifest['languages']):
        raise ValueError('模型未声明目标语言或权重与冻结协议不符')
    if method == jitline_package.LOCAL_METHOD:
        test_repos = {source['url'] for source in protocol['repositories'].values()}
        train_repos = {source['repository'] for source in manifest['dataset']['sources'].values()}
        if test_repos.intersection(train_repos):
            raise ValueError('外部仓库与 JITLine 训练仓库重合')
    return manifest, predicted()


def score(protocol, protocol_hash, directory, artifacts, method):
    started = time.monotonic()
    source = checked_input(directory, protocol_hash)
    identity = protocol['models'][method]
    output = directory / 'runs' / method
    if (output / 'run.json').is_file():
        previous = read_json(output / 'run.json')
        if (previous['status'] == 'completed' and previous['inputSha256'] == source['files']['inputs.jsonl']
                and previous['protocolSha256'] == protocol_hash and previous['model'] == identity
                and digest((output / 'predictions.jsonl').read_bytes()) == previous['predictionSha256']):
            print(f'{method} 使用已校验的结果')
            return
    output.mkdir(parents=True, exist_ok=False)
    run = {'method': method, 'model': identity, 'protocolSha256': protocol_hash,
           'inputSha256': source['files']['inputs.jsonl'], 'status': 'running',
           'runId': run_id(protocol_hash, source['files']['inputs.jsonl'], method),
           'environment': {'python': platform.python_version(), 'platform': platform.system(), 'textThreads': 2}}
    run_file, prediction_file = output / 'run.json', output / 'predictions.jsonl'
    write_json(run_file, run)
    try:
        inputs = list(line_candidates._rows(directory / 'inputs.jsonl'))
        rows = evidence_rows(directory, protocol['language'], {row['id'] for row in inputs})
        candidate_keys = {line_key(row['commitId'], row): row['id'] for row in rows}
        manifest, predictions = model_predictions(protocol, artifacts, method, inputs, {row['commitId'] for row in rows})
        run.update(lineSemantics=manifest['explanation']['kind'], dependencies=manifest['dependencies'])

        def project():
            for expected, item in zip(inputs, predictions, strict=True):
                if expected['id'] != item['commitId'] or not 0 <= item['score'] <= 1:
                    raise ValueError('提交评分顺序或分数无效')
                mapped = {}
                for row in item['lines']:
                    candidate = candidate_keys.get(line_key(item['commitId'], row)) if row['side'] == 'head' else None
                    if candidate:
                        if candidate in mapped:
                            raise ValueError('模型行重复匹配了同一候选')
                        value = row['score']
                        if value is not None and not math.isfinite(value):
                            raise ValueError('模型行分不是有限值')
                        mapped[candidate] = {'score': value, 'reason': row.get('reason')}
                yield {'commitId': item['commitId'], 'score': item['score'], 'lines': mapped,
                       'coverage': item['coverage']}

        write_rows(prediction_file, project())
        run.update(status='completed', predictionSha256=digest(prediction_file.read_bytes()))
    except Exception as exc:
        run.update(status='failed', error={'type': type(exc).__name__, 'message': str(exc)})
        raise
    finally:
        run['seconds'] = round(time.monotonic() - started, 3)
        write_json(run_file, run)


def summarize(protocol, protocol_hash, directory, output):
    from scripts.evaluate_external_jitline import commit_metrics

    source = checked_input(directory, protocol_hash)
    members = list(line_candidates._rows(directory / 'members.jsonl'))
    rows = evidence_rows(directory, protocol['language'], {row['id'] for row in members})
    runs, line_scores, baseline = {}, {}, None
    for method, identity in protocol['models'].items():
        path = directory / 'runs' / method
        if not (path / 'run.json').is_file():
            runs[method] = {'status': 'missing'}
            continue
        run = read_json(path / 'run.json')
        run.setdefault('runId', run_id(protocol_hash, source['files']['inputs.jsonl'], method))
        runs[method] = run
        if run['status'] != 'completed':
            continue
        raw = (path / 'predictions.jsonl').read_bytes()
        if (run['method'] != method or run['model'] != identity or run['protocolSha256'] != protocol_hash
                or run['runId'] != run_id(protocol_hash, source['files']['inputs.jsonl'], method)
                or run['inputSha256'] != source['files']['inputs.jsonl'] or run['predictionSha256'] != digest(raw)):
            raise ValueError(f'方法 {method} 的预测身份不一致')
        predictions = [json.loads(line) for line in raw.splitlines()]
        if [row['commitId'] for row in predictions] != [row['id'] for row in members]:
            raise ValueError(f'方法 {method} 的提交成员不一致')
        commit, baseline = commit_metrics(members, [row['score'] for row in predictions], protocol['randomSeeds'])
        run['commitMetrics'] = commit
        run['riskDensityCommitMetrics'] = baseline.pop('density')
        if run['lineSemantics'] == 'commit-message':
            continue
        entries = {key: value for row in predictions for key, value in row['lines'].items()}
        line_scores[method] = {key: item['score'] for key, item in entries.items() if item['score'] is not None}
        run['unscoredLineReasons'] = dict(Counter((entries.get(row['id']) or {}).get('reason') or '没有匹配的模型行'
                                                  for row in rows if row['id'] not in line_scores[method]))
        run['lineCoverageCounters'] = {key: sum(row['coverage'].get(key, 0) for row in predictions)
                                       for key in ('lineTruncations', 'lineTokenTruncations', 'commitTokenTruncations')
                                       if any(key in row['coverage'] for row in predictions)}

    common_ids = set.intersection(*(set(scores) for scores in line_scores.values())) if line_scores else set()
    common = [row for row in rows if row['id'] in common_ids]
    line_metrics = {}
    for scope, population in (('full', rows), ('commonScored', common)):
        baselines = {name: line_candidates._score_rows(population, name)
                     for name in ('file-order-v1', 'structure-v1', 'keyword-v1')}
        baselines.update({f'random-{seed}': line_candidates._score_rows(population, 'random', seed)
                          for seed in protocol['randomSeeds']})
        line_metrics[scope] = {name: line_candidates._commit_metrics(population, scores, (protocol['lineBudget'],),
                                                                   unscored_as_miss=True)
                               for name, scores in (line_scores | baselines).items()}
    thresholds = load_registry()['gates']
    positive_commits = len({row['commitId'] for row in rows if row['labelStatus'] == 'positive'})
    gates = {'observationComplete': source['observation']['coverage']['complete'],
             'commitPositives': source['positives'] >= thresholds['minimumTestPositives'],
             'linePositiveCommits': positive_commits >= thresholds['minimumCommitsWithPositives'],
             'candidateLines': len(rows) >= thresholds['minimumCandidateLines']}
    result = {'input': source, 'methods': runs, 'commitBaselines': baseline, 'lineMetrics': line_metrics,
              'lineMemberSha256': digest(''.join(f"{row['id']}:{row['labelStatus']}\n" for row in rows).encode()),
              'commonLineMemberSha256': digest(''.join(f"{row['id']}:{row['labelStatus']}\n" for row in common).encode()),
              'thresholds': thresholds, 'sampleGates': gates, 'releaseEligible': False}
    from jit_baseline.author_repro.jitline_training import _plain

    write_json(output, _plain(result))


def aggregate(protocol, protocol_hash, reports, output):
    thresholds = load_registry()['gates']
    expected = {origin['url']: (name, origin) for name, origin in protocol['repositories'].items()}
    repositories = {}
    for path in reports:
        result = read_json(path)
        source = result['input']
        name, origin = expected[source['repository']['url']]
        if (source['protocolSha256'] != protocol_hash or source['repository'] != origin
                or source.get('language', protocol['language']) != protocol['language']
                or name in repositories or result['thresholds'] != thresholds):
            raise ValueError('报告仓库、协议或门槛不一致')
        repositories[name] = {'reportSha256': digest(path.read_bytes()), 'sampleGates': result['sampleGates'],
                              'completedMethods': sorted(method for method, run in result['methods'].items()
                                                         if run['status'] == 'completed')}
    checks = {}
    for domain, conditions in (('commit', ('observationComplete', 'commitPositives')),
                               ('line', ('observationComplete', 'linePositiveCommits', 'candidateLines'))):
        qualifying = [name for name, result in repositories.items()
                      if all(result['sampleGates'][key] for key in conditions)]
        threshold = thresholds['minimumRepositoriesForGeneralization']
        checks[domain] = {'qualifying': qualifying, 'minimum': threshold, 'passed': len(qualifying) >= threshold}
    write_json(output, {'protocolSha256': protocol_hash, 'language': protocol['language'], 'repositories': repositories,
                        'missingRepositories': sorted(set(protocol['repositories']) - repositories.keys()),
                        'repositorySampleGates': checks, 'releaseEligible': False})


def score_all(protocol_path, methods, directory, artifacts):
    """按模型启动独立进程，某个方法退出失败时继续后续方法。"""
    selected = [sys.executable, str(Path(__file__).resolve()), str(protocol_path),
                'score', str(directory), str(artifacts)]
    failed = []
    for method in methods:
        print(f'开始评价 {method}', flush=True)
        result = subprocess.run([*selected, method], check=False)
        if result.returncode:
            failed.append(method)
        print(f'{method} 退出码 {result.returncode}', flush=True)
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol', type=Path)
    commands = parser.add_subparsers(dest='action', required=True)
    preparation = commands.add_parser('prepare')
    preparation.add_argument('name')
    preparation.add_argument('repository', type=Path)
    preparation.add_argument('output', type=Path)
    inference = commands.add_parser('score')
    inference.add_argument('input', type=Path)
    inference.add_argument('artifacts', type=Path)
    inference.add_argument('method')
    batch = commands.add_parser('score-all')
    batch.add_argument('input', type=Path)
    batch.add_argument('artifacts', type=Path)
    summary = commands.add_parser('summarize')
    summary.add_argument('input', type=Path)
    summary.add_argument('output', type=Path)
    combined = commands.add_parser('aggregate')
    combined.add_argument('output', type=Path)
    combined.add_argument('reports', type=Path, nargs='+')
    args = parser.parse_args()
    raw = args.protocol.read_bytes()
    protocol = json.loads(raw)
    if protocol['language'] not in LANGUAGE_LABELS:
        parser.error('协议未声明已支持的语言')
    for variable in ('JIT_GITHUB_TOKEN', 'GITHUB_TOKEN'):
        os.environ.pop(variable, None)
    if args.action == 'prepare':
        if os.environ.get('JIT_SZZ_MAX_SECONDS') != str(protocol['szzMaxSeconds']):
            parser.error('设置 JIT_SZZ_MAX_SECONDS 为协议中的 szzMaxSeconds')
        prepare(protocol, digest(raw), args.name, args.repository.resolve(), args.output.resolve())
    elif args.action == 'score':
        score(protocol, digest(raw), args.input, args.artifacts, args.method)
    elif args.action == 'score-all':
        failures = score_all(args.protocol, protocol['models'], args.input, args.artifacts)
        if failures:
            parser.exit(1, '评价失败的方法：' + '、'.join(failures) + '\n')
    elif args.action == 'summarize':
        summarize(protocol, digest(raw), args.input, args.output)
    else:
        aggregate(protocol, digest(raw), args.reports, args.output)


if __name__ == '__main__':
    main()
