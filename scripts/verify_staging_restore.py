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
from urllib.error import URLError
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
    headers = {'Content-Type': 'application/json'}
    if cookie:
        headers['Cookie'] = cookie
    body = None if data is None else json.dumps(data).encode()
    with urlopen(Request(url, headers=headers, data=body), context=context, timeout=5) as response:
        return response.read(), response.headers.get('Set-Cookie')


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
    query = urlencode({'path': args.file, 'syncId': args.sync})
    evidence_url = f'{url}/api/v1/pr-snapshots/{args.snapshot}/line-evidence?{query}'
    account = {'username': f'staging-{secrets.token_hex(4)}', 'password': secrets.token_urlsafe(22)}
    with service(gateway, app, env, work / 'https.log') as proxy:
        with service(backend, app, env, work / 'backend.log') as server:
            context = wait_for_health(url, root_ca, proxy, server)
            index, _ = get(url + '/', context)
            assert index == (app / 'frontend/dist/index.html').read_bytes()
            _, cookie = get(url + '/api/user/register', context, data=account)
            assert cookie and all(flag in cookie for flag in ('Secure', 'HttpOnly', 'SameSite=strict'))
            cookie = cookie.split(';')[0]
            saved, _ = get(evidence_url, context, cookie=cookie)
            evidence = json.loads(saved)
            assert evidence['syncId'] == args.sync and evidence['model']['sha256'] == args.weight
        restored_version = copy_database(db, backup)
        with service(backend, app, dict(env, JIT_CATALOG_DATABASE=str(backup)), work / 'restored.log') as server:
            context = wait_for_health(url, root_ca, proxy, server)
            _, cookie = get(url + '/api/user/login', context, data=account)
            restored, _ = get(evidence_url, context, cookie=cookie.split(';')[0])
            assert saved == restored
    receipt.update({'site': url, 'snapshot': args.snapshot, 'sync': args.sync, 'model': evidence['model'],
                    'headSha': evidence['headSha'], 'evidenceSha256': hashlib.sha256(saved).hexdigest(),
                    'sourceDbVersion': initial_version, 'restoredDbVersion': restored_version,
                    'integrity': 'ok', 'secureCookie': True, 'identicalEvidenceAfterRestore': True})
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
    parser.add_argument('--file', required=True)
    parser.add_argument('--weight', required=True)
    parser.add_argument('--api-port', type=int, required=True)
    parser.add_argument('--https-port', type=int, required=True)
    exercise(parser.parse_args())


if __name__ == '__main__':
    main()
