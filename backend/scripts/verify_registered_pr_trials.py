"""在隔离数据库里登记并执行固定公开 PR 的研究模型试用。"""
import argparse
import json
import os
import secrets
import time
from pathlib import Path

from fastapi.testclient import TestClient

from jit_baseline.api.app import create_app
from jit_baseline.author_repro import pr_text_package
from jit_baseline.author_repro.catalog import digest
from jit_baseline.catalog_storage import CatalogStorage
from verify_jitline_pr_trial import read


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--artifact-root', type=Path, required=True)
    parser.add_argument('--keys', nargs='+', choices=tuple(pr_text_package.MODEL_VERSIONS))
    parser.add_argument('--suffix')
    parser.add_argument('--cache-dir', type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    database = work / 'catalog.sqlite3'
    os.environ['JIT_REPO_CACHE_DIR'] = str((args.cache_dir or work / 'git').resolve())
    CatalogStorage(database).initialize()
    app = create_app(database=database, artifact_root=args.artifact_root.resolve())
    catalog = app.state.catalog
    models = []
    for key in args.keys or pr_text_package.MODEL_VERSIONS:
        manifest = args.artifact_root / key / pr_text_package.MANIFEST
        registration = catalog.register_pr_trial(key, digest(manifest))
        model = registration['model']
        assert not model['enabled'] and not model['isDefault']
        catalog.update_policy(model['modelId'], {'enabled': True})
        catalog.set_shared(model['modelId'], True, 'isolated-test-maintainer')
        models.append(model)
        print(f"已登记 {model['method']} {model['modelId']}", flush=True)
    saved = []
    with TestClient(app) as client:
        read(client.post('/api/user/register', json={'username': 'trial-test-user', 'password': secrets.token_urlsafe(20)}))
        source = read(client.post('/api/v1/review-sources', json={'url': args.url}))['snapshot']
        route = f"/api/v1/pr-snapshots/{source['snapshotId']}"
        if args.suffix:
            path = next(item['path'] for item in source['files'] if item['path'].endswith(args.suffix))
        else:
            path = next(item['path'] for item in source['files'] if '/src/main/' in '/' + item['path'] and item['path'].endswith('.java'))
        available = {choice['modelId']: choice for choice in read(client.get('/api/v1/repository-models'))['models']}
        for model in models:
            choice = available[model['modelId']]
            assert choice['prPredictionSupported'] and not choice['repositoryPredictionSupported']
            started = time.monotonic()
            submitted = read(client.post(route + '/analyses', json={'modelId': model['modelId']}))
            sync_id = next(item['sync']['syncId'] for item in submitted['analyses']
                           if item['sync']['resolvedModelId'] == model['modelId'])
            while True:
                response = read(client.get(route + '/analyses'))
                analysis = next(item for item in response['analyses'] if item['sync']['syncId'] == sync_id)
                if analysis['sync']['status'] in ('completed', 'failed', 'cancelled', 'interrupted'):
                    break
                if time.monotonic() - started > 620:
                    raise TimeoutError(sync_id)
                time.sleep(2)
            assert analysis['contextValid'] and analysis['hasModelEvidence'], analysis
            evidence = read(client.get(route + '/line-evidence', params={'path': path, 'syncId': sync_id}))
            assert evidence['model']['modelId'] == model['modelId'] and evidence['model']['sha256'] == model['sha256']
            counts = [commit.get('coverage') for commit in evidence['commits']]
            if evidence['explanation']['kind'] == 'commit-message':
                assert not any(commit['lines'] for commit in evidence['commits'])
            else:
                assert any(line['score'] is not None for commit in evidence['commits'] for line in commit['lines'])
            record = {'method': model['method'], 'modelId': model['modelId'], 'sha256': model['sha256'],
                      'syncId': sync_id, 'manifestSha256': evidence['manifestSha256'], 'explanation': evidence['explanation'],
                      'scores': analysis['scores'], 'coverage': counts, 'seconds': round(time.monotonic() - started, 2)}
            saved.append(record)
            print(json.dumps(record, ensure_ascii=False), flush=True)
    summary = {'url': args.url, 'snapshotId': source['snapshotId'], 'baseSha': source['baseSha'],
               'headSha': source['headSha'], 'path': path, 'models': saved}
    (work / 'verification.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
