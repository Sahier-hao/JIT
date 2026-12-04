"""用真实 GitHub PR 验证 JITLine 的 API、权限、后台执行和历史重开。"""

import argparse
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from jit_baseline.api.app import create_app
from jit_baseline.catalog import ModelCatalog
from jit_baseline.catalog_storage import CatalogStorage


def read(response):
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--artifact-root', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--key', default='jitline-java-trial-v1')
    parser.add_argument('--suffix', default='.java')
    parser.add_argument('--cache-dir', type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    database = work / 'catalog.sqlite3'
    os.environ['JIT_REPO_CACHE_DIR'] = str((args.cache_dir or work / 'git').resolve())
    storage = CatalogStorage(database)
    storage.initialize()
    catalog = ModelCatalog(storage, args.artifact_root)
    registration = catalog.register_jitline(args.key, args.manifest_sha256)
    model_id = registration['model']['modelId']
    options = dict(database=database, artifact_root=args.artifact_root.resolve())
    accounts = {name: secrets.token_urlsafe(18) for name in ('reviewer-a', 'reviewer-b')}
    app = create_app(**options)
    other = TestClient(app)
    with TestClient(app) as client:
        for connection, account in zip((client, other), accounts, strict=True):
            read(connection.post('/api/user/register', json={'username': account, 'password': accounts[account]}))
        source = read(client.post('/api/v1/review-sources', json={'url': args.url}))['snapshot']
        started = time.monotonic()
        snapshot_id = source['snapshotId']
        by_snapshot = f'/api/v1/pr-snapshots/{snapshot_id}'
        analysis_url = f'{by_snapshot}/analyses'
        denied = other.post(analysis_url, json={'modelId': model_id})
        assert denied.status_code == 403 and denied.json()['error']['code'] == 'MODEL_FORBIDDEN', denied.text
        assert read(client.get(analysis_url))['analyses'] == []
        catalog.update_policy(model_id, {'enabled': True})
        catalog.set_shared(model_id, True, 'trial-maintainer')
        choices = read(client.get('/api/v1/repository-models'))['models']
        choice = next(entry for entry in choices if entry['modelId'] == model_id)
        assert choice['prPredictionSupported'] and not choice['repositoryPredictionSupported'], choice
        first = read(client.post(analysis_url, json={'modelId': model_id}))['analyses'][0]['sync']
        second = read(client.post(analysis_url, json={'modelId': model_id}))['analyses'][0]['sync']
        assert first['syncId'] == second['syncId']
        running = {'queued', 'collecting', 'registering', 'training', 'scoring'}
        while time.monotonic() - started < 620:
            analysis = read(client.get(analysis_url))['analyses'][0]
            if analysis['sync']['status'] not in running:
                break
            time.sleep(2)
        assert analysis['contextValid'] and analysis['hasModelEvidence'], analysis
        elapsed = time.monotonic() - started
        file = next(item['path'] for item in source['files'] if item['path'].endswith(args.suffix))
        evidence_url = f'{by_snapshot}/line-evidence'
        params = {'path': file, 'syncId': first['syncId']}
        evidence = read(client.get(evidence_url, params=params))
        mapped = [line for commit in evidence['commits'] for line in commit['lines']
                  if line['headLine'] is not None and line['score'] is not None]
        assert mapped, '文件没有可定位且带行分的候选行'
        line = max(mapped, key=lambda row: row['score'])
        context = read(client.get(f'{by_snapshot}/context', params={'path': file, 'side': 'head'}))
        assert context['content'].splitlines()[line['headLine'] - 1] == line['text']
        assert evidence['model']['modelId'] == model_id and evidence['manifestSha256'] == args.manifest_sha256
        catalog.update_policy(model_id, {'enabled': False})
        assert read(client.get(evidence_url, params=params)) == evidence

    backup = work / 'backup.sqlite3'
    with sqlite3.connect(database) as original, sqlite3.connect(backup) as copy:
        original.backup(copy)
    with TestClient(create_app(**dict(options, database=backup))) as restarted:
        read(restarted.post('/api/user/login', json={'username': 'reviewer-a', 'password': accounts['reviewer-a']}))
        reopen = time.monotonic()
        assert read(restarted.get(evidence_url, params=params)) == evidence
        reopen_time = time.monotonic() - reopen
    result = {'pr': args.url, 'snapshotId': snapshot_id, 'baseSha': source['baseSha'], 'headSha': source['headSha'],
              'syncId': first['syncId'], 'key': args.key, 'suffix': args.suffix,
              'model': evidence['model'], 'manifestSha256': args.manifest_sha256,
              'scores': analysis['scores'], 'file': file, 'verifiedLine': line, 'fileMappedLines': len(mapped),
              'firstRunSeconds': round(elapsed, 2), 'restoredReopenSeconds': round(reopen_time, 3),
              'deniedUnsharedModel': True, 'reusedSync': True, 'reopenedAfterDisableAndRestore': True}
    path = work / 'verification.json'
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(path)


if __name__ == '__main__':
    main()
