"""After restart: reopen saved model/evidence and run one new PR analysis."""
from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import http.cookiejar
from pathlib import Path

import os
BASE = os.environ.get('JIT_STAGING_URL', 'https://localhost:18861')
ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get('JIT_STAGING_WORK', ROOT / '.cache/jit-upgrade/round7/site'))
CA = Path(os.environ.get('JIT_STAGING_CA', Path.home() / 'AppData/Roaming/Caddy/pki/authorities/local/root.crt'))
RUNNING = ('queued', 'collecting', 'registering', 'running', 'training', 'scoring')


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


def wait(client, prefix, sync_id, timeout=900):
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        value, _ = client.request('GET', prefix + '/analyses')
        entry = next((item for item in value['analyses'] if item['sync']['syncId'] == sync_id), None)
        if entry and entry['sync']['status'] not in RUNNING:
            return entry
        time.sleep(1)
    raise TimeoutError(sync_id)


def main():
    pre = json.loads((WORK / 'results-pre.json').read_text(encoding='utf-8'))
    owner = pre['users']['owner']
    password = pre['credentials'][owner]
    snapshot_id = next(item for item in pre['analyses'] if item['syncId'])
    # The pre-run record does not carry the snapshot; recover it from the downloaded report.
    report = json.loads((WORK / 'downloads/report.json').read_text(encoding='utf-8'))
    snapshot_id = report['snapshotId']
    sync_id = report['analysis']['syncId']
    path = 'src/flask/sansio/sessions.py'
    client = Client()
    client.request('POST', '/api/user/login', {'username': owner, 'password': password})
    models, _ = client.request('GET', '/api/v1/repository-models')
    model_id = report['model']['modelId']
    visible = any(item['modelId'] == model_id and item['mine'] for item in models['models'])
    prefix = f'/api/v1/pr-snapshots/{snapshot_id}'
    evidence, _ = client.request('GET', prefix + '/line-evidence?' + urllib.parse.urlencode(
        {'path': path, 'syncId': sync_id}))
    old_lines = sum(len(commit.get('lines', [])) for commit in evidence.get('commits', []))
    old_scored = sum(line.get('score') is not None for commit in evidence.get('commits', [])
                     for line in commit.get('lines', []))
    report2, _ = client.request('GET', f'{prefix}/analyses/{sync_id}/export/report', raw=True)
    (WORK / 'downloads' / 'report-after-restart.json').write_bytes(report2)
    new_source, _ = client.request('POST', '/api/v1/review-sources',
                                   {'url': 'https://github.com/pydantic/pydantic/pull/14445'})
    new_prefix = f"/api/v1/pr-snapshots/{new_source['snapshot']['snapshotId']}"
    submitted, _ = client.request('POST', new_prefix + '/analyses', {'modelId': model_id})
    sync = next(item['sync'] for item in submitted['analyses']
                if item['sync']['resolvedModelId'] == model_id)
    analysis = wait(client, new_prefix, sync['syncId'])
    new_evidence, _ = client.request('GET', new_prefix + '/line-evidence?' + urllib.parse.urlencode(
        {'path': 'pydantic-core/python/pydantic_core/core_schema.py', 'syncId': sync['syncId']}))
    new_lines = sum(len(commit.get('lines', [])) for commit in new_evidence.get('commits', []))
    new_scored = sum(line.get('score') is not None for commit in new_evidence.get('commits', [])
                     for line in commit.get('lines', []))
    output = {
        'modelVisibleAfterRestart': visible,
        'oldEvidence': {'syncId': sync_id, 'lines': old_lines, 'scored': old_scored,
                        'headSha': evidence.get('headSha')},
        'oldReport': {'modelId': report['model']['modelId'],
                      'risk': report['commits'][0]['risk'],
                      'contentSha256': report['contentSha256']},
        'newPr': {'snapshotId': new_source['snapshot']['snapshotId'],
                  'syncId': sync['syncId'], 'status': analysis['sync']['status'],
                  'error': analysis['sync'].get('error'),
                  'scores': analysis.get('scores'),
                  'lines': new_lines, 'scored': new_scored},
    }
    (WORK / 'results-post.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n',
                                            encoding='utf-8')
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
