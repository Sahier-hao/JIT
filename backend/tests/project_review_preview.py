"""持续审查的隔离浏览器验收服务：真实 Git 采集/推理，可控公开 GitHub 响应。

仅直接运行本脚本才安装测试控制接口。所有数据库、仓库、数据集与模型副本
写入新建临时目录；不启动默认目录库，也不修改原始模型或访问 GitHub。
"""
import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import uvicorn
from fastapi import Request

from jit_baseline.api import create_app
from jit_baseline.benefit import run_benefit
from jit_baseline.catalog import ModelCatalog
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.collect import collect_repository
from jit_baseline.config import BACKEND
from jit_baseline.dataset_builds import DatasetBuildService
from jit_baseline.sync import SyncService

URL = 'https://github.com/preview/project'


def build_preview(parent):
    parent = Path(parent) if parent else Path(tempfile.gettempdir())
    parent.mkdir(parents=True, exist_ok=True)
    room = Path(tempfile.mkdtemp(prefix='project-review-', dir=parent)).resolve()
    repository = room / 'repository'
    repository.mkdir()

    def git(*args, moment=None):
        env = dict(os.environ)
        if moment:
            env.update(GIT_AUTHOR_DATE=moment, GIT_COMMITTER_DATE=moment)
        return subprocess.check_output(['git', '-C', str(repository), *args], env=env).decode('utf-8').strip()

    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 'Preview')
    git('config', 'user.email', 'preview@example.invalid')
    # 最近一周集中 26 条观测，既能展示有效占比，也保留未知空桶。
    first = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)-timedelta(days=5)
    revisions, dates = [], []
    for index in range(27):
        moment = (first+timedelta(hours=index)).isoformat()
        text = (f'value = {index}\ndef collect(items=[]):\n    return items\n'
                + '# 验收代码\n' * 30 + 'def remember(previous={}):\n    return previous\n')
        (repository / 'review.py').write_text(text, encoding='utf-8')
        (repository / 'review.ts').write_text(
            f'export const value = {index}\n'
            + ''.join(f'export const value{n} = {index + n}\n' for n in range(1, 12))
            + 'export function collect(items: number[] = []) {\n'
            '  return items.map(item => item + value)\n'
            '}\n',
            encoding='utf-8',
        )
        (repository / 'review2.ts').write_text(
            'export function normalize(value: number) {\n'
            f'  return value / {index + 1}\n'
            '}\n',
            encoding='utf-8',
        )
        git('add', 'review.py', 'review.ts', 'review2.ts')
        git('commit', '-q', '-m', f'调整审查示例 {index}', moment=moment)
        revisions.append(git('rev-parse', 'HEAD'))
        dates.append(moment)
    state = dict(index=25, draft=False, remoteState='open', fail=False)

    root = room / 'artifacts'
    baseline_source = Path(os.environ.get('JIT_PREVIEW_BASELINE', BACKEND / 'artifacts' / 'baseline'))
    shutil.copytree(baseline_source, root / 'baseline')
    benefit_root = room / 'benefit'
    run_benefit(root / 'baseline', benefit_root)
    report_root = room / 'multi-project'
    report_source = (BACKEND.parent / 'docs/evidence/add-multi-project-training-comparison/'
                     'multi-project-report.json')
    (report_root / 'preview').mkdir(parents=True)
    shutil.copy2(report_source, report_root / 'preview/multi-project-report.json')
    os.environ['JIT_BENEFIT_REPORT_ROOT'] = str(benefit_root)
    os.environ['JIT_MULTI_PROJECT_REPORT_ROOT'] = str(report_root)
    # 描述文件登记是服务启动前提：给隔离运行一份只读副本，不引用开发目录。
    shutil.copytree(BACKEND / 'data' / 'datasets', room / 'datasets')
    storage = CatalogStorage(room / 'catalog.sqlite3')
    storage.initialize()
    catalog = ModelCatalog(storage, root)
    model_id = catalog.register_key('baseline')['model']['modelId']
    catalog.set_shared(model_id, True, 'preview-fixture')

    def collect(source, **kwargs):
        if source not in (URL, 'https://github.com/preview/fork'):
            raise ValueError('验收服务禁止访问夹具之外的仓库')
        kwargs['allow_local'] = True
        return collect_repository(str(repository), **kwargs)

    service = SyncService(storage, catalog, dataset_root=room / 'datasets', artifact_root=root,
                          collect_fn=collect)
    builds = DatasetBuildService(storage, room / 'datasets', collect_fn=collect)
    app = create_app(database=storage.path, artifact_root=root, sync_service=service,
                     dataset_root=room / 'datasets', dataset_build_service=builds)

    def overview_request(path):
        if path.endswith('/languages'):
            return {'Python': 12400, 'TypeScript': 3100}
        if '/commits?' in path:
            return [dict(sha=revisions[i], html_url=f'{URL}/commit/{revisions[i]}',
                         commit=dict(message=f'验收提交 {i}', author=dict(date=dates[i], name='Preview')),
                         author=dict(login='preview-author')) for i in range(len(revisions) - 1, -1, -1)]
        return dict(full_name='preview/project', description='隔离验收项目：真实 Git、SQLite 与模型副本。',
                    default_branch='main', private=False, stargazers_count=12, forks_count=3,
                    open_issues_count=2, subscribers_count=5, pushed_at=dates[-1], created_at=dates[0],
                    topics=['review', 'jit'], license={'spdx_id': 'MIT'}, homepage=None,
                    html_url=URL)

    app.state.repository_overview.request = overview_request

    def public_pr(number=1):
        index = state['index']
        title = (f'修正审查示例 · 版本 {index}' if number == 1
                 else f'TypeScript 行级证据 · 版本 {index}')
        return dict(number=number, title=title, body='检查固定代码来源与作者更新后的私人进度保护。',
            state=state['remoteState'], merged=False, draft=state['draft'], user=dict(login='preview-author'),
            updated_at=dates[index], base=dict(sha=revisions[0], ref='main', repo=dict(full_name='preview/project', private=False)),
            head=dict(sha=revisions[index], ref='review-change', repo=dict(full_name='preview/fork', private=False)),
            changed_files=1 if number == 1 else 2, commits=index)

    def request(path):
        from jit_baseline.errors import BaselineError
        if state['fail']:
            raise BaselineError('PR_SOURCE_UNAVAILABLE', '验收模拟：公开来源暂时不可用')
        parsed, index = urlparse(path), state['index']
        query = parse_qs(parsed.query)
        if parsed.path == '/search/issues' and query.get('q') == ['repo:preview/project type:pr state:open']:
            return {'total_count': int(state['remoteState'] == 'open')}
        if '/compare/' in path:
            return dict(status='ahead')
        if '/contents/' in path:
            revision = query['ref'][0]
            name = parsed.path.rsplit('/', 1)[-1]
            if name not in ('review.py', 'review.ts', 'review2.ts'):
                raise ValueError('未定义的固定文件：' + name)
            content = git('show', revision+':'+name)+'\n'
            return dict(type='file', encoding='base64', size=len(content.encode()),
                        content=base64.b64encode(content.encode()).decode())
        if path.startswith('/repos/preview/project/pulls?'):
            wanted = query.get('state', ['open'])[0]
            items = [deepcopy(public_pr(1)), deepcopy(public_pr(2))]
            return [item for item in items if wanted in ('all', state['remoteState'])] if query.get('page', ['1']) == ['1'] else []
        pr_number = 2 if path.startswith('/repos/preview/project/pulls/2') else 1
        if '/files?' in path:
            names = ['review.py'] if pr_number == 1 else ['review.ts', 'review2.ts']
            result = []
            for name in names:
                diff = git('diff', revisions[0], revisions[index], '--', name)
                patch = diff[diff.index('@@ '):]
                additions = sum(line.startswith('+') for line in patch.splitlines())
                deletions = sum(line.startswith('-') for line in patch.splitlines())
                result.append(dict(filename=name, sha=git('rev-parse', revisions[index]+':'+name),
                                   status='modified', additions=additions, deletions=deletions,
                                   patch=patch))
            return result
        if '/commits?' in path:
            return [dict(sha=revisions[i], commit=dict(message=f'调整审查示例 {i}', author=dict(date=dates[i])))
                    for i in range(1, index+1)]
        if parsed.path.startswith('/repos/preview/project/commits/'):
            commit = parsed.path.rsplit('/', 1)[-1]
            if commit not in revisions:
                raise ValueError('未定义的固定提交：' + commit)
            revision_index = revisions.index(commit)
            if revision_index == 0:
                diff = git('show', '--format=', '--unified=0', commit, '--', 'review.ts')
            else:
                diff = git('diff', revisions[revision_index - 1], commit, '--', 'review.ts')
            patch = diff[diff.index('@@ '):]
            return dict(sha=commit, files=[dict(
                filename='review.ts', status='modified',
                additions=sum(line.startswith('+') for line in patch.splitlines()),
                deletions=sum(line.startswith('-') for line in patch.splitlines()),
                patch=patch,
            )])
        if parsed.path.endswith('/pulls/1') or parsed.path.endswith('/pulls/2'):
            return deepcopy(public_pr(int(parsed.path.rsplit('/', 1)[-1])))
        if parsed.path == '/repos/preview/project':
            return dict(private=False, default_branch='main')
        raise ValueError('未定义的验收远端请求：'+path)

    app.state.pr_review.request = request
    service.commit_evidence_request = request

    def seed_ranking_snapshot():
        """在服务启动前写入 PR 2 的固定行级排序夹具，避免运行期数据库锁。"""
        from jit_baseline.research.pr_line_ranking import added_head_lines
        snapshot = app.state.pr_review.refresh('preview', 'project', 2)['snapshot']
        snapshot_id = snapshot['snapshotId']
        identity_payload = catalog.identity(model_id)
        sync_id = '4f6f1b6e-1b0a-4c2d-9d5a-8a0f4f5d8c11'
        scored = []
        for file in snapshot['files']:
            parsed = added_head_lines(file.get('patch'))
            if parsed:
                scored.extend((file['path'], number) for number in sorted(parsed[0]))
        lines = []
        for index, (path, number) in enumerate(scored):
            patch_lines = next(file for file in snapshot['files'] if file['path'] == path)['patch'].splitlines()
            current, found = None, ''
            for raw in patch_lines:
                hunk = re.match(r'@@ -\d+(?:,\d+)? \+(\d+)', raw)
                if hunk:
                    current = int(hunk.group(1)) - 1
                    continue
                if current is None:
                    continue
                if raw.startswith('+'):
                    current += 1
                    if current == number:
                        found = raw[1:]
                        break
                elif not raw.startswith('-'):
                    current += 1
            lines.append({
                'path': path, 'side': 'head', 'line': number, 'headLine': number,
                'text': found, 'revision': snapshot['headSha'],
                'score': float(len(scored) - index), 'tokens': [],
            })
        evidence = {
            'schema': 'pr-model-evidence-v1', 'snapshotId': snapshot_id,
            'baseSha': snapshot['baseSha'], 'headSha': snapshot['headSha'], 'syncId': sync_id,
            'model': {'modelId': model_id, 'method': 'linear-logodds-line-v1',
                      'name': identity_payload.get('name') or '隔离行级模型',
                      'sha256': identity_payload.get('sha256'), 'releaseState': 'trial'},
            'explanation': {'kind': 'lime-token-contribution'},
            'inputSchema': identity_payload.get('featureSchemaVersion') or 'fixture',
            'commits': [{'commitId': snapshot['headSha'], 'skippedFiles': [], 'lines': lines}],
        }
        now = datetime.now(timezone.utc).isoformat()
        import sqlite3
        with sqlite3.connect(storage.path, timeout=30) as db:
            db.execute('DELETE FROM pr_model_evidence WHERE sync_id=?', (sync_id,))
            db.execute('DELETE FROM pr_analysis WHERE sync_id=?', (sync_id,))
            db.execute('DELETE FROM repository_commit WHERE sync_id=?', (sync_id,))
            db.execute('DELETE FROM repository_sync WHERE id=?', (sync_id,))
            db.execute('INSERT INTO repository_sync(id,repository_url,branch,commit_limit,requested_strategy,status,stage,'
                       'model_id,run_id,created_at,updated_at,source_kind,source_snapshot_id,head_commit,'
                       'resolved_model_id,requested_model_id,feature_schema_version) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (sync_id, URL, 'main', 100, 'auto', 'completed', 'completed', model_id,
                        'fixture-ranking-run', now, now, 'pr', snapshot_id, snapshot['headSha'],
                        model_id, model_id, identity_payload.get('featureSchemaVersion') or 'fixture'))
            db.execute('INSERT INTO pr_analysis(snapshot_id,sync_id,created_at) VALUES (?,?,?)',
                       (snapshot_id, sync_id, now))
            paths = [file['path'] for file in snapshot['files']]
            for commit in snapshot['commits']:
                db.execute('INSERT INTO repository_commit(sync_id,commit_id,epoch,risk,added_lines,'
                           'deleted_lines,files,features_json,file_paths_json,label,label_note,subject,author_name) '
                           'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (sync_id, commit['sha'], 0, 0.42, len(lines), 0, len(paths), '{}',
                            json.dumps(paths), 0, None, commit.get('message') or '', 'preview-author'))
            db.execute('INSERT INTO pr_model_evidence(sync_id,payload_json) VALUES (?,?)',
                       (sync_id, json.dumps(evidence, ensure_ascii=False)))
            db.commit()
        return {'snapshotId': snapshot_id, 'syncId': sync_id, 'scoredLines': len(lines),
                'baseSha': snapshot['baseSha'], 'headSha': snapshot['headSha']}

    # 预置成功分支分析仍走真实采集、登记和模型推理；不伪造完成状态或风险分数。
    job, _ = service.create(dict(repositoryUrl=URL, branch='main', strategy='generic-model', modelId=model_id,
                                 since=(first-timedelta(days=1)).date().isoformat(),
                                 until=(first+timedelta(days=4)).date().isoformat(), commitLimit=100))
    deadline = time.monotonic()+120
    while service.get(job['syncId'])['status'] not in ('completed', 'failed') and time.monotonic() < deadline:
        time.sleep(.05)
    assert service.get(job['syncId'])['status'] == 'completed', service.get(job['syncId'])
    identity = job['repositoryId']
    metadata = dict(repositoryId=identity, modelId=model_id, branchSyncId=job['syncId'],
                    workspace=str(room), headSha=revisions[25], nextHeadSha=revisions[26])
    (room / 'preview.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')

    @app.get('/__test/context')
    def context():
        return dict(metadata, remote=state)

    @app.post('/__test/remote')
    async def change_remote(request: Request):
        payload = await request.json()
        assert set(payload) <= {'index', 'draft', 'remoteState', 'fail'}
        assert payload.get('index', 25) in (25, 26)
        assert payload.get('remoteState', 'open') in ('open', 'closed')
        state.update(payload)
        return dict(state)

    @app.post('/__test/observe')
    def observe():
        # 只推进实际服务的终态观察；不插入事件或修改任务结果。
        app.state.pr_updates.tick()
        return app.state.pr_updates.events(identity)

    @app.post('/__test/seed-line-ranking')
    def seed_line_ranking():
        """只给隔离预览服务插入确定的行级排序夹具，供 UI 联动验收。"""
        return seed_ranking_snapshot()

    print(json.dumps(metadata, ensure_ascii=False), flush=True)
    return app, service


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='启动一次性持续审查验收环境')
    parser.add_argument('--parent', type=Path, default=None)
    parser.add_argument('--port', type=int, default=18769)
    options = parser.parse_args()
    application, sync = build_preview(options.parent)
    try:
        uvicorn.run(application, host='127.0.0.1', port=options.port)
    finally:
        sync.close()
        application.state.dataset_builds.close()
