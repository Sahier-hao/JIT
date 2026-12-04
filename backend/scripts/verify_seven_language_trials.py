"""Seven-language PR trial acceptance with isolated catalog, real models and restore.

Usage (from repository root):
  PYTHONPATH=backend backend/.venv/Scripts/python.exe backend/scripts/verify_seven_language_trials.py

The script reads trial packages from .cache/jit-upgrade artifact directories, uses the
repository Git cache, writes an isolated SQLite database under .cache/jit-upgrade/round7/
acceptance, and stores results.json there. It does not write credentials to evidence.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from jit_baseline.api.app import create_app
from jit_baseline.author_repro import jitline_package, pr_text_package
from jit_baseline.catalog import ModelCatalog
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.model_packages import (
    CURRENT_SCHEMA_PACKAGE_PATH, import_current_schema_model_package,
)

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / '.cache/jit-upgrade/round7/acceptance'
TRIALS = [
    (ROOT / '.cache/jit-upgrade/artifacts', 'java'),
    (ROOT / '.cache/jit-upgrade/multilanguage-review/artifacts', 'multi'),
]
CACHE = ROOT / 'backend/.cache/repositories'
RUNNING = ('queued', 'collecting', 'registering', 'training', 'scoring')
TIMEOUT = 900


def read(response):
    if not response.is_success:
        raise RuntimeError(f'{response.status_code} {response.text[:1200]}')
    return response.json()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wait_analysis(client, url, sync_id, started):
    while time.monotonic() - started < TIMEOUT:
        response = read(client.get(url))
        entry = next((item for item in response['analyses'] if item['sync']['syncId'] == sync_id), None)
        if entry is not None and entry['sync']['status'] not in RUNNING:
            return entry
        time.sleep(1)
    raise TimeoutError(sync_id)


def case(client, models, language, url, path, method_keys, output, *, retry=False):
    started = time.monotonic()
    source, attempts = None, 0
    for attempts in range(1, 4):
        try:
            source = read(client.post('/api/v1/review-sources', json={'url': url}))['snapshot']
            break
        except Exception:
            if attempts == 3:
                raise
            time.sleep(3)
    snapshot_seconds = round(time.monotonic() - started, 2)
    snapshot_id = source['snapshotId']
    prefix = f'/api/v1/pr-snapshots/{snapshot_id}'
    file = next(item['path'] for item in source['files'] if item['path'] == path)
    rows = []
    for key in method_keys:
        model = models[key]
        model_started = time.monotonic()
        record = {
            'language': language, 'method': key, 'modelId': model['modelId'],
            'modelName': model['name'], 'snapshotId': snapshot_id,
            'baseSha': source['baseSha'], 'headSha': source['headSha'],
            'file': file, 'snapshotSeconds': snapshot_seconds,
        }
        try:
            submitted = read(client.post(f'{prefix}/analyses', json={'modelId': model['modelId']}))
            sync = next(item['sync'] for item in submitted['analyses']
                        if item['sync']['resolvedModelId'] == model['modelId'])
            sync_id = sync['syncId']
            entry = wait_analysis(client, f'{prefix}/analyses', sync_id, model_started)
            record.update(
                syncId=sync_id, status=entry['sync']['status'],
                error=entry['sync'].get('error'), scores=entry.get('scores'),
                contextValid=entry['contextValid'], hasModelEvidence=entry['hasModelEvidence'],
                requestedModelId=entry['sync'].get('requestedModelId'),
                resolvedModelId=entry['sync'].get('resolvedModelId'),
                runId=entry['sync'].get('runId'),
                seconds=round(time.monotonic() - model_started, 2),
            )
            if entry['sync']['status'] != 'completed':
                rows.append(record)
                continue
            if key == 'classic':
                record['lineEvidence'] = 'not-applicable'
                rows.append(record)
                print(json.dumps(record, ensure_ascii=False), flush=True)
                continue
            evidence = read(client.get(f'{prefix}/line-evidence',
                                       params={'path': file, 'syncId': sync_id}))
            lines = [line for commit in evidence.get('commits', []) for line in commit.get('lines', [])]
            record.update(
                manifestSha256=evidence.get('manifestSha256'),
                evidenceModelId=evidence['model']['modelId'],
                evidenceModelSha256=evidence['model']['sha256'],
                explanation=evidence.get('explanation'),
                headerHint=evidence.get('headerHint'),
                headerHintState=evidence.get('headerHintState'),
                commitCount=len(evidence.get('commits', [])),
                lineCandidates=len(lines),
                scoredLines=sum(line.get('score') is not None for line in lines),
                mappedLines=sum(line.get('headLine') is not None for line in lines),
                skippedFiles=[item for commit in evidence.get('commits', [])
                              for item in commit.get('skippedFiles', [])][:8],
            )
            if evidence.get('explanation', {}).get('kind') == 'commit-message':
                record['zeroLineOutput'] = not lines
            rows.append(record)
            print(json.dumps(record, ensure_ascii=False), flush=True)
        except Exception as exc:
            record.update(status='request-failed', error=str(exc),
                          seconds=round(time.monotonic() - model_started, 2))
            rows.append(record)
            print('FAILED', json.dumps(record, ensure_ascii=False), flush=True)
    output.append({'language': language, 'pr': url, 'snapshotId': snapshot_id,
                   'snapshotSeconds': snapshot_seconds, 'sourceAttempts': attempts,
                   'models': rows})
    return rows


def main():
    import shutil
    if WORK.exists():
        shutil.rmtree(WORK)
    artifacts = WORK / 'artifacts'
    artifacts.mkdir(parents=True)
    for source, _ in TRIALS:
        for directory in sorted(source.iterdir()):
            if directory.is_dir():
                target = artifacts / directory.name
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(directory, target)
    database = WORK / 'catalog.sqlite3'
    os.environ['JIT_REPO_CACHE_DIR'] = str(CACHE)
    storage = CatalogStorage(database)
    storage.initialize()
    catalog = ModelCatalog(storage, artifacts)
    bundled = import_current_schema_model_package(catalog, CURRENT_SCHEMA_PACKAGE_PATH)
    print('bundled', bundled.get('status'), bundled.get('imported'), flush=True)
    models = {}
    for directory in sorted(artifacts.iterdir()):
        if (directory / jitline_package.MANIFEST).exists():
            registration = catalog.register_jitline(directory.name,
                                                    digest(directory / jitline_package.MANIFEST))
        elif (directory / pr_text_package.MANIFEST).exists():
            registration = catalog.register_pr_trial(directory.name,
                                                     digest(directory / pr_text_package.MANIFEST))
        else:
            continue
        model = registration['model']
        catalog.update_policy(model['modelId'], {'enabled': True})
        catalog.set_shared(model['modelId'], True, 'round7-maintainer')
        models[directory.name] = model
    classic = next(item for item in catalog.registered_models()
                   if item['featureSchemaVersion'] == 'kamei14-git-v2'
                   and item['method'] == 'logistic-regression-l2-v1'
                   and item['state'] == 'ready')
    catalog.set_shared(classic['modelId'], True, 'round7-maintainer')
    models['classic'] = classic
    print('classic', classic['modelId'], classic['name'], flush=True)
    print('models', sorted(models), flush=True)

    java_methods = [key for key in ('jitline-java', 'deepjit-author', 'deepjit-25', 'jitfine-java', 'jitsmart-java') if key in models]
    multi_methods = [key for key in ('jitline-multi', 'deepjit-author-multi', 'deepjit-25-multi',
                                     'jitfine-multi', 'jitsmart-multi') if key in models]
    # The package directory names carry the real method keys; map by manifest format.
    by_format = {}
    for key, model in models.items():
        if key == 'classic':
            continue
        by_format[model['method']] = key
    java_methods = [by_format[value] for value in (
        'jitline-git-java-v1', 'deepjit-message-java-v1', 'deepjit-message-java-v1',
        'jitfine-git-java-v1', 'jitsmart-git-java-v1') if value in by_format]
    # Two DeepJIT java packages share an input schema; keep both by name fragment.
    java_methods = []
    for key, model in models.items():
        if key == 'classic':
            continue
        if model['featureSchemaVersion'] in ('jitline-git-java-v1', 'jitfine-git-java-v1',
                                             'jitsmart-git-java-v1', 'deepjit-message-java-v1'):
            java_methods.append(key)
    multi_methods = []
    for key, model in models.items():
        if key == 'classic':
            continue
        if model['featureSchemaVersion'] in ('jitline-git-multilanguage-v1',
                                             'jitfine-git-multilanguage-v1',
                                             'jitsmart-git-multilanguage-v1',
                                             'deepjit-message-multilanguage-v1'):
            multi_methods.append(key)
    print('java methods', java_methods, flush=True)
    print('multi methods', multi_methods, flush=True)

    app = create_app(database=database, artifact_root=artifacts)
    results = []
    accounts = {}
    with TestClient(app) as client:
        accounts['owner'] = 'round7-owner-' + secrets.token_hex(3)
        accounts['other'] = 'round7-other-' + secrets.token_hex(3)
        passwords = {name: secrets.token_urlsafe(20) for name in accounts}
        for name, account in accounts.items():
            read(client.post('/api/user/register', json={'username': account, 'password': passwords[name]}))
        cases = [
            ('java', 'https://github.com/apache/commons-lang/pull/1901',
             'src/main/java/org/apache/commons/lang3/unit/DataSize.java', java_methods + ['classic']),
            ('javascript', 'https://github.com/expressjs/body-parser/pull/789',
             'lib/read.js', multi_methods + ['classic']),
            ('typescript', 'https://github.com/vuejs/core/pull/16546',
             'packages/runtime-vapor/src/dom/prop.ts', multi_methods + ['classic']),
            ('python', 'https://github.com/pydantic/pydantic/pull/14445',
             'pydantic-core/python/pydantic_core/core_schema.py', multi_methods + ['classic']),
            ('c', 'https://github.com/redis/redis/pull/16400',
             'src/cluster_legacy.h', multi_methods + ['classic']),
            ('cpp', 'https://github.com/fmtlib/fmt/pull/5055',
             'include/fmt/printf.h', multi_methods + ['classic']),
            ('go', 'https://github.com/spf13/cobra/pull/2592',
             'completions.go', multi_methods + ['classic']),
        ]
        for language, url, path, methods in cases:
            case(client, models, language, url, path, methods, results)

        # Access control and retry preservation use the completed Java evidence.
        java = next(item for item in results if item['language'] == 'java')
        completed = next(row for row in java['models'] if row.get('status') == 'completed')
        prefix = f"/api/v1/pr-snapshots/{java['snapshotId']}"
        evidence_url = prefix + '/line-evidence'
        params = {'path': completed['file'], 'syncId': completed['syncId']}
        baseline = read(client.get(evidence_url, params=params))
        catalog.set_shared(completed['modelId'], False, 'round7-maintainer')
        other = TestClient(app)
        read(other.post('/api/user/login', json={'username': accounts['other'], 'password': passwords['other']}))
        denied = other.get(evidence_url, params=params).status_code
        catalog.set_shared(completed['modelId'], True, 'round7-maintainer')
        allowed = other.get(evidence_url, params=params).status_code
        retry = read(client.post(prefix + '/analyses', json={'modelId': completed['modelId'], 'retry': True}))
        retry_sync = next(item['sync'] for item in retry['analyses']
                          if item['sync']['resolvedModelId'] == completed['modelId'])
        results.append({'accessControl': {'denied': denied, 'allowed': allowed},
                        'retry': {'syncId': retry_sync['syncId'],
                                  'modelId': retry_sync['resolvedModelId'],
                                  'status': retry_sync['status']}})

    backup = WORK / 'backup.sqlite3'
    with sqlite3.connect(database) as original, sqlite3.connect(backup) as copy:
        original.backup(copy)
    restored = create_app(database=backup, artifact_root=artifacts)
    with TestClient(restored) as client:
        read(client.post('/api/user/login', json={'username': accounts['owner'], 'password': passwords['owner']}))
        reopened = read(client.get(evidence_url, params=params))
        results.append({'restore': {'sameEvidence': reopened == baseline,
                                    'syncId': reopened.get('syncId'),
                                    'modelId': reopened['model']['modelId'],
                                    'headSha': reopened.get('headSha')}})
    (WORK / 'results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n',
                                       encoding='utf-8')
    print('wrote', WORK / 'results.json', flush=True)


if __name__ == '__main__':
    main()
