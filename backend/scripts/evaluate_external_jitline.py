"""按冻结协议核验两个外部 Java 仓库，输出可公开的指标与摘要。"""
import argparse
import hashlib
import json
import os
import time
from collections import Counter, defaultdict
from pathlib import Path

from jit_baseline.author_repro import jitline, jitline_package
from jit_baseline.data import review_cost
from jit_baseline.errors import BaselineError
from jit_baseline.ml import collect, metrics
from jit_baseline.reports import benefit
from jit_baseline.research import line_candidates
from jit_baseline.services.pr_git_input import _changes, _features


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def commit_metrics(records, scores, seeds):
    evaluated = metrics.evaluate(records, scores, 'metric-set-v2')
    risks = [dict(row, risk=score, cost=review_cost(row)) for row, score in zip(records, scores, strict=True)]
    total = sum(row['cost'] for row in risks)
    positive = evaluated['counts']['positive']
    orders = {'time': benefit._time_order(risks), 'density': benefit._density_order(risks)}
    orders.update({f'random-{seed}': benefit._random_order(risks, seed, 0) for seed in seeds})
    baselines = {name: benefit._strategy(risks, order, ordering=name, total=total,
                                         budget=total * 0.2, positives=positive, skip_overflow=False)
                 for name, order in orders.items()}
    return evaluated, {name: {key: result[key] for key in ('recall20Loc', 'popt')}
                       for name, result in baselines.items()}


def evaluate(protocol, name, repository, package, output):
    started = time.monotonic()
    revision = protocol['repositories'][name]['revision']
    collected = collect.collect(repository, since=protocol['since'], until=protocol['until'],
                                observe_through=protocol['observeThrough'], revision=revision,
                                schema=collect.REXP_DECAY_SCHEMA, limit=protocol['limit'],
                                szz=protocol['szz'], maturity_days=protocol['maturityDays'])
    csv = output / 'collection.csv'
    csv.write_bytes(collected['csv'])
    collection_hash = sha256(collected['csv'])
    candidates = output / 'candidates.jsonl'
    candidate_summary = line_candidates.export_candidates({
        'dataset': name, 'version': revision, 'collection': collected['collection'],
        'file': {'path': str(csv), 'sha256': collection_hash},
    }, repository, candidates)
    groups = defaultdict(list)
    admitted = {row['id']: row for row in collected['records']
                if row['labelStatus'] != 'immature' and row['metrics']['la'] > 0
                and review_cost(row) <= 10000 and row['metrics']['nf'] <= 100}
    for row in line_candidates._rows(candidates):
        if row['language'] == 'java' and row['commitId'] in admitted:
            groups[row['commitId']].append(row)

    # 预测端读取固定 Git 父链和真实行。标签仅用于选定评价成员与度量。
    features = _features(repository, revision, set(groups), schema=collect.REXP_DECAY_SCHEMA)
    vectorizer, model, *_ = package
    records, inputs, skipped = [], [], Counter()
    for sha, row in features.items():
        try:
            lines, _ = _changes(repository, row, sha, {file['path'] for file in row['files']})
        except BaselineError as exc:
            skipped[exc.code] += 1
            continue
        if not lines:
            skipped['no-supported-changes'] += 1
            continue
        code = jitline.change_text((line['text'] for line in lines if line['side'] == 'head'),
                                   (line['text'] for line in lines if line['side'] == 'base'))
        inputs.append(dict(row, code=code, lines=lines))
        records.append(admitted[sha])
    matrix = jitline.input_matrix(vectorizer, inputs)
    scores = model.predict_proba(matrix)[:, 1].tolist()
    commit, baselines = commit_metrics(records, scores, protocol['randomSeeds'])
    touched = {sha for sha, rows in groups.items() if any(row['labelStatus'] == 'positive' for row in rows)}
    line_rows = sorted((row for sha in touched for row in groups[sha]),
                       key=lambda row: (row['commitId'], row['path'], row['line']))
    predicted = {}
    for result in jitline_package.predict(package, [row for row in inputs if row['id'] in touched]):
        predicted.update({(result['commitId'], line['path'], line['line']): line['score']
                          for line in result['lines'] if line['side'] == 'head'})
    ranking = {row['id']: predicted.get((row['commitId'], row['path'], row['line']), float('-inf'))
               for row in line_rows}
    coverage = sum(score != float('-inf') for score in ranking.values())
    line_rankings = {'jitline': ranking}
    for baseline in ('file-order-v1', 'structure-v1', 'keyword-v1'):
        line_rankings[baseline] = line_candidates._score_rows(line_rows, baseline)
    for seed in protocol['randomSeeds']:
        line_rankings[f'random-{seed}'] = line_candidates._score_rows(line_rows, 'random', seed)
    evidence = collected['observation']
    return {
        'repository': name, 'revision': revision, 'collectionSha256': collection_hash,
        'memberSha256': sha256(''.join(f"{row['id']}:{row['label']}\n" for row in records).encode()),
        'positiveLineMemberSha256': sha256(''.join(f"{row['id']}:{row['labelStatus']}\n" for row in line_rows).encode()),
        'observation': evidence, 'rawCommits': len(collected['records']),
        'javaCandidateCommits': len(groups), 'allJavaCandidates': sum(map(len, groups.values())),
        'unmatchedSzzLinesAllLanguages': candidate_summary['uncoverable'], 'skippedCommits': dict(skipped),
        'commitMetrics': commit, 'commitBaselines': baselines, 'lineScoredRows': coverage,
        'lineMetrics': {method: line_candidates._commit_metrics(line_rows, scores, (protocol['lineBudget'],))
                        for method, scores in line_rankings.items()},
        'seconds': round(time.monotonic() - started, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol', type=Path)
    parser.add_argument('name')
    parser.add_argument('repository', type=Path)
    parser.add_argument('model', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    protocol_bytes = args.protocol.read_bytes()
    protocol = json.loads(protocol_bytes)
    # 固定为可重复的本地 Git 标签解析，不读取可变的 GitHub 工单。
    for variable in ('JIT_GITHUB_TOKEN', 'GITHUB_TOKEN'):
        os.environ.pop(variable, None)
    package = jitline_package.load(args.model, protocol['manifestSha256'])
    args.output.mkdir(parents=True, exist_ok=False)
    result = evaluate(protocol, args.name, args.repository.resolve(), package, args.output.resolve())
    result.update(protocolSha256=sha256(protocol_bytes), modelSha256=protocol['modelSha256'])
    (args.output / 'evaluation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
