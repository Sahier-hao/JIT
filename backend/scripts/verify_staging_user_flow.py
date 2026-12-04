"""Staging HTTPS user journey: build text data, train, register, analyze, download."""
from __future__ import annotations

import http.cookiejar
import json
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import os
BASE = os.environ.get('JIT_STAGING_URL', 'https://localhost:18861')
ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get('JIT_STAGING_WORK', ROOT / '.cache/jit-upgrade/round7/site'))
CA = Path(os.environ.get('JIT_STAGING_CA', Path.home() / 'AppData/Roaming/Caddy/pki/authorities/local/root.crt'))
RUNNING = ('queued', 'collecting', 'registering', 'running', 'training', 'scoring')
JITLINE = 'jitline-user-train-v1'
DEEPJIT = 'deepjit-message-user-train-v1'


class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        context = ssl.create_default_context(cafile=str(CA))
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=context),
            urllib.request.HTTPCookieProcessor(self.jar),
        )

    def request(self, method, path, body=None, raw=False):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        request = urllib.request.Request(BASE + path, data=data, method=method,
                                         headers={'Content-Type': 'application/json'})
        try:
            with self.opener.open(request, timeout=120) as response:
                payload = response.read()
                return (payload if raw else json.loads(payload)), response.status
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            try:
                detail = json.loads(payload)
            except ValueError:
                detail = {'raw': payload[:500].decode('utf-8', 'replace')}
            raise RuntimeError(f'{exc.code} {path} {detail}') from exc

    def wait(self, path, key='status', timeout=900):
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            value, _ = self.request('GET', path)
            if value.get(key) not in RUNNING:
                return value
            time.sleep(1)
        raise TimeoutError(path)


def register(client, name, password):
    value, _ = client.request('POST', '/api/user/register',
                              {'username': name, 'password': password})
    return value


def main():
    owner = Client()
    other = Client()
    owner_name = 'staging-owner-' + secrets.token_hex(3)
    other_name = 'staging-other-' + secrets.token_hex(3)
    passwords = {owner_name: secrets.token_urlsafe(22), other_name: secrets.token_urlsafe(22)}
    register(owner, owner_name, passwords[owner_name])
    register(other, other_name, passwords[other_name])
    output = {'users': {'owner': owner_name, 'other': other_name},
              'credentials': passwords}
    built, _ = owner.request('POST', '/api/v1/user/dataset-builds', {
        'repositoryUrl': 'https://github.com/pallets/flask', 'branch': 'stable',
        'since': '2022-01-01', 'until': '2024-12-31', 'commitLimit': 2000,
        'withText': True,
    })
    built = owner.wait('/api/v1/user/dataset-builds/' + built['taskId'])
    version = built['datasetVersion']
    output['build'] = {'taskId': built['taskId'], 'status': built['status'],
                       'version': version, 'withText': built['withText'],
                       'quality': built['quality']}
    methods, _ = owner.request('GET', '/api/v1/training-methods?' + urllib.parse.urlencode(
        {'schema': 'kamei14-git-v2', 'datasetVersion': version}))
    output['methods'] = [{'method': item['method'], 'available': item['available'],
                          'reason': item['reason']}
                         for item in methods['methods'] if item['method'] in (JITLINE, DEEPJIT)]
    experiment, _ = owner.request('POST', '/api/v1/user/training-experiments', {
        'datasetVersion': version, 'splitPreset': 'temporal-70-15-15',
        'methods': [{'method': JITLINE}, {'method': DEEPJIT}],
    })
    experiment = owner.wait('/api/v1/user/training-experiments/' + experiment['experimentId'])
    output['training'] = {'experimentId': experiment['experimentId'], 'status': experiment['status'],
                          'tasks': [{'taskId': task['taskId'], 'method': task['method'],
                                     'status': task['status'], 'error': task.get('error'),
                                     'metrics': task.get('metrics')}
                                    for task in experiment['tasks']]}
    registered = []
    for task in experiment['tasks']:
        result, _ = owner.request(
            'POST', f"/api/v1/user/training-experiments/{experiment['experimentId']}/tasks/{task['taskId']}/register",
            {})
        registered.append({'method': task['method'], **result})
    output['registered'] = registered
    models, _ = owner.request('GET', '/api/v1/repository-models')
    output['ownerModels'] = [{'modelId': item['modelId'], 'name': item['name'],
                              'mine': item['mine'], 'shared': item['shared'],
                              'usage': item['usage']}
                             for item in models['models']
                             if item['modelId'] in {entry['modelId'] for entry in registered}]
    other_models, _ = other.request('GET', '/api/v1/repository-models')
    output['otherSeesPrivate'] = any(item['modelId'] in {entry['modelId'] for entry in registered}
                                     for item in other_models['models'])
    source, _ = owner.request('POST', '/api/v1/review-sources',
                              {'url': 'https://github.com/pallets/flask/pull/5660'})
    snapshot_id = source['snapshot']['snapshotId']
    prefix = f'/api/v1/pr-snapshots/{snapshot_id}'
    path = 'src/flask/sansio/sessions.py'
    analyses = []
    for entry in registered:
        submitted, _ = owner.request('POST', prefix + '/analyses', {'modelId': entry['modelId']})
        sync = next(item['sync'] for item in submitted['analyses']
                    if item['sync']['resolvedModelId'] == entry['modelId'])
        started = time.monotonic()
        while time.monotonic() - started < 600:
            value, _ = owner.request('GET', prefix + '/analyses')
            analysis = next(item for item in value['analyses']
                            if item['sync']['syncId'] == sync['syncId'])
            if analysis['sync']['status'] not in RUNNING:
                break
            time.sleep(1)
        evidence, _ = owner.request('GET', prefix + '/line-evidence?' + urllib.parse.urlencode(
            {'path': path, 'syncId': sync['syncId']}))
        analyses.append({'modelId': entry['modelId'], 'syncId': sync['syncId'],
                         'status': analysis['sync']['status'],
                         'error': analysis['sync'].get('error'),
                         'scores': analysis.get('scores'),
                         'explanation': evidence.get('explanation'),
                         'languages': evidence.get('languages'),
                         'commits': len(evidence.get('commits', [])),
                         'lines': sum(len(commit.get('lines', [])) for commit in evidence.get('commits', [])),
                         'scored': sum(line.get('score') is not None
                                       for commit in evidence.get('commits', [])
                                       for line in commit.get('lines', []))})
    output['analyses'] = analyses
    report, _ = owner.request('GET', f'{prefix}/analyses/{analyses[0]["syncId"]}/export/report', raw=True)
    bundle, _ = owner.request('GET', f'{prefix}/analyses/{analyses[0]["syncId"]}/export/bundle', raw=True)
    (WORK / 'downloads').mkdir(parents=True, exist_ok=True)
    (WORK / 'downloads' / 'report.json').write_bytes(report)
    (WORK / 'downloads' / 'bundle.json').write_bytes(bundle)
    parsed = json.loads(report)
    output['download'] = {'reportBytes': len(report), 'bundleBytes': len(bundle),
                          'model': parsed.get('model'), 'coverage': parsed.get('coverage'),
                          'candidates': len(parsed.get('candidates', []))}
    try:
        other.request('GET', f'{prefix}/line-evidence?' + urllib.parse.urlencode(
            {'path': path, 'syncId': analyses[0]['syncId']}))
        output['otherAccess'] = 'unexpected'
    except RuntimeError as exc:
        output['otherAccess'] = str(exc)[:160]
    (WORK / 'results-pre.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n',
                                           encoding='utf-8')
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
