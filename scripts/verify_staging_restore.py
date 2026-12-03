"""在独立端口启动解包应用，核对 HTTPS、会话与历史报告备份回读。"""
import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import ssl
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile

from staging_package import verify


def copy_database(source, destination):
    with sqlite3.connect(f'{source.as_uri()}?mode=ro', uri=True) as original:
        with sqlite3.connect(destination) as copied:
            original.backup(copied)
            assert copied.execute('PRAGMA integrity_check').fetchone() == ('ok',)
            return copied.execute('SELECT MAX(version) FROM schema_migration').fetchone()[0]


@contextmanager
def service(command, root, env, log):
    with log.open('wb') as stream:
        process = subprocess.Popen(command, cwd=root, env=env, stdout=stream, stderr=subprocess.STDOUT)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=20)


def get(url, context, *, data=None, cookie=None):
    body, headers = read_response(url, context, data=data, cookie=cookie)
    return body, headers.get('Set-Cookie')


def read_response(url, context, *, data=None, cookie=None):
    headers = {'Content-Type': 'application/json'}
    if cookie:
        headers['Cookie'] = cookie
    body = None if data is None else json.dumps(data).encode()
    with urlopen(Request(url, headers=headers, data=body), context=context, timeout=5) as response:
        return response.read(), response.headers


def wait_for_health(url, root_ca, *processes):
    for _ in range(120):
        if any(process.poll() is not None for process in processes):
            raise RuntimeError('测试服务提前退出，请查看隔离目录日志')
        if root_ca.exists():
            context = ssl.create_default_context(cafile=root_ca)
            try:
                result, _ = get(url + '/api/health', context)
                if json.loads(result)['status'] == 'ok':
                    return context
            except URLError:
                pass
        time.sleep(0.25)
    raise RuntimeError('HTTPS 健康检查超时')


def session_cookie(url, action, context, account):
    _, cookie = get(f'{url}/api/user/{action}', context, data=account)
    assert cookie and all(flag in cookie for flag in ('Secure', 'HttpOnly', 'SameSite=strict'))
    return cookie.split(';')[0]


def payload_digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def denied(url, context, cookie):
    try:
        get(url, context, cookie=cookie)
    except HTTPError as error:
        with error:
            assert error.code == 403 and not error.headers.get('Content-Disposition')
            assert json.load(error)['error']['code'] == 'MODEL_FORBIDDEN'
        return 403
    raise AssertionError('测试账户意外取得个人分析')


def check_downloads(url, context, reader, other, case, *, private=False, branch_sync=None):
    path = f"{url}/api/v1/pr-snapshots/{case['snapshotId']}/analyses/{case['analysisId']}/export"
    attachments, rejections = {}, {}
    for kind, timestamp in (('report', 'generatedAt'), ('bundle', 'exportedAt')):
        target = f'{path}/{kind}'
        raw, headers = read_response(target, context, cookie=reader)
        assert headers.get('Content-Disposition', '').startswith('attachment;')
        assert headers.get('Cache-Control') == 'no-store'
        payload = json.loads(raw)
        assert payload['format'] == ('jit-pr-check-v1' if kind == 'report' else 'jit-pr-check-bundle-v1')
        declared = payload.pop('contentSha256')
        assert payload_digest(payload) == declared
        assert payload.pop(timestamp)
        assert payload['personalDataIncluded'] is False
        identity = payload if kind == 'report' else payload['snapshot']
        assert all(identity[key] == case[key] for key in ('snapshotId', 'baseSha', 'headSha'))
        assert payload['analysis']['syncId'] == case['analysisId']
        assert all(payload['model'][key] == case[key] for key in ('modelId', 'runId'))
        expected = {row['commitId']: row['risk'] for row in case['scores']}
        assert {row['commitId']: row['risk'] for row in payload['commits']} == expected
        assert payload['coverage']['commitsScored'] == len(expected) > 0
        attachments[kind] = payload_digest(payload)
        if private:
            rejections[kind] = denied(target, context, other)
    result = {'attachmentsSha256WithoutExportTime': attachments, 'otherAccountStatus': rejections,
              'scoredCommits': len(case['scores']), 'snapshotId': case['snapshotId'], 'analysisId': case['analysisId'],
              'baseSha': case['baseSha'], 'headSha': case['headSha'], 'modelId': case['modelId'], 'runId': case['runId']}
    if branch_sync:
        target = f'{url}/api/v1/repository-syncs/{branch_sync}'
        stored, _ = get(target, context, cookie=reader)
        job = json.loads(stored)
        assert job['sourceKind'] == 'branch' and job['status'] == 'completed'
        assert job['syncId'] == branch_sync and job['modelId'] == case['modelId']
        result['branch'] = {key: job[key] for key in ('syncId', 'headCommit', 'modelId', 'runId')}
        result['branch']['otherAccountStatus'] = denied(target, context, other)
    return result


def exercise(args):
    receipt = verify(args.package)
    source = args.database.resolve(strict=True)
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    app = work / 'app'
    with ZipFile(args.package) as archive:
        archive.extractall(app)
    db = work / 'session.sqlite3'
    backup = work / 'restored.sqlite3'
    initial_version = copy_database(source, db)
    caddy_home = work / 'pki'
    root_ca = caddy_home / 'caddy/pki/authorities/local/root.crt'
    env = dict(os.environ, PYTHONPATH=str(app / 'backend'), JIT_DATASET_ROOT=str(app / 'backend/data/datasets'),
               JIT_ARTIFACT_ROOT=str(work / 'artifacts'), JIT_REPO_CACHE_DIR=str(work / 'git'),
               JIT_CATALOG_DATABASE=str(db), JIT_STAGING_API_PORT=str(args.api_port),
               JIT_STAGING_SITE=f'localhost:{args.https_port}', JIT_STAGING_BIND='127.0.0.1',
               XDG_DATA_HOME=str(caddy_home), XDG_CONFIG_HOME=str(caddy_home),
               FORWARDED_ALLOW_IPS='127.0.0.1')
    gateway = [str(args.caddy.resolve(strict=True)), 'run', '--config', 'Caddyfile']
    backend = [sys.executable, '-m', 'jit_baseline.cli', 'serve', '--port', str(args.api_port)]
    url = f'https://localhost:{args.https_port}'
    evidence_url = None
    if args.file:
        query = urlencode({'path': args.file, 'syncId': args.sync})
        evidence_url = f'{url}/api/v1/pr-snapshots/{args.snapshot}/line-evidence?{query}'
    case = json.loads(args.report_case.read_text(encoding='utf-8')) if args.report_case else None
    owner = None
    password = env.pop('JIT_STAGING_OWNER_PASSWORD', None)
    if args.owner:
        if not password:
            raise ValueError('请将测试账户密码放入 JIT_STAGING_OWNER_PASSWORD')
        owner = {'username': args.owner, 'password': password}
    account = {'username': f'staging-{secrets.token_hex(4)}', 'password': secrets.token_urlsafe(22)}

    def read_state(context, action):
        other = session_cookie(url, action, context, account)
        reader = session_cookie(url, 'login', context, owner) if owner else other
        saved = None
        if evidence_url:
            saved, _ = get(evidence_url, context, cookie=reader)
            evidence = json.loads(saved)
            assert evidence['syncId'] == args.sync and evidence['model']['sha256'] == args.weight
        reports = check_downloads(url, context, reader, other, case, private=bool(owner),
                                  branch_sync=args.branch_sync) if case else None
        return saved, reports

    with service(gateway, app, env, work / 'https.log') as proxy:
        with service(backend, app, env, work / 'backend.log') as server:
            context = wait_for_health(url, root_ca, proxy, server)
            index, _ = get(url + '/', context)
            assert index == (app / 'frontend/dist/index.html').read_bytes()
            saved, reports = read_state(context, 'register')
        restored_version = copy_database(db, backup)
        with service(backend, app, dict(env, JIT_CATALOG_DATABASE=str(backup)), work / 'restored.log') as server:
            context = wait_for_health(url, root_ca, proxy, server)
            restored, restored_reports = read_state(context, 'login')
            assert saved == restored and reports == restored_reports
    receipt.update({'site': url, 'snapshot': args.snapshot, 'sync': args.sync,
                    'sourceDbVersion': initial_version, 'restoredDbVersion': restored_version,
                    'integrity': 'ok', 'secureCookie': True})
    if saved is not None:
        evidence = json.loads(saved)
        receipt.update(model=evidence['model'], headSha=evidence['headSha'],
                       evidenceSha256=hashlib.sha256(saved).hexdigest(), identicalEvidenceAfterRestore=True)
    if reports is not None:
        receipt.update(reportChecks=reports, identicalReportContentAfterRestore=True)
    (work / 'verification.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    parser.add_argument('caddy', type=Path)
    parser.add_argument('database', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--sync', required=True)
    parser.add_argument('--file')
    parser.add_argument('--weight')
    parser.add_argument('--report-case', type=Path, help='固定报告的已验收快照、分析、模型、运行与提交分 JSON')
    parser.add_argument('--owner', help='个人模型所属测试账户')
    parser.add_argument('--branch-sync', help='同一模型的已保存个人分支分析')
    parser.add_argument('--api-port', type=int, required=True)
    parser.add_argument('--https-port', type=int, required=True)
    args = parser.parse_args()
    if bool(args.file) != bool(args.weight) or not (args.file or args.report_case):
        parser.error('请提供 --file 和 --weight，或提供 --report-case')
    if (args.owner and not args.report_case) or (args.branch_sync and not args.owner):
        parser.error('个人报告验证需要 --report-case；个人分支验证还需要 --owner')
    if args.report_case:
        case = json.loads(args.report_case.read_text(encoding='utf-8'))
        if (args.snapshot, args.sync) != (case['snapshotId'], case['analysisId']):
            parser.error('下载样例与 --snapshot、--sync 不一致')
    exercise(args)


if __name__ == '__main__':
    main()
