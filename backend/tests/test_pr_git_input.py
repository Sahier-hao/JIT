"""固定 Git 输入收录真实父侧和目标侧行，并保留覆盖状态。"""
import subprocess
from pathlib import Path

from jit_baseline.services import pr_git_input
from jit_baseline.services.pr_git_input import _lines, read_java_commits


def _git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, check=True,
                          encoding='utf-8').stdout.strip()


def test_collects_without_labels_and_maps_unchanged_line_across_commit(tmp_path):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.name', 'Test User')
    _git(tmp_path, 'config', 'user.email', 'test@example.invalid')
    path = tmp_path / 'Source.java'
    path.write_text('class Source {\n    int first = 1;\n    int next = 2;\n}\n', encoding='utf-8')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-qm', 'base')
    base = _git(tmp_path, 'rev-parse', 'HEAD')
    path.write_text('class Source {\n    int first = 10;\n    int next = 2;\n}\n', encoding='utf-8')
    _git(tmp_path, 'commit', '-qam', 'change first')
    first = _git(tmp_path, 'rev-parse', 'HEAD')
    path.write_text('class Source {\n    int first = 10;\n    int next = 20;\n}\n', encoding='utf-8')
    _git(tmp_path, 'commit', '-qam', 'change next')
    head = _git(tmp_path, 'rev-parse', 'HEAD')
    snapshot = {'headSha': head, 'commitsComplete': True, 'commits': [{'sha': first}, {'sha': head}],
                'files': [{'path': 'Source.java'}]}
    former, current = read_java_commits(tmp_path, snapshot)
    assert former['parents'] == [base] and former['message'] == 'change first'
    assert former['features']['exp'] == 1 and current['features']['exp'] == 2
    assert former['lines'] == [
        {'path': 'Source.java', 'side': 'base', 'line': 2, 'text': '    int first = 1;',
         'revision': base, 'headLine': None},
        {'path': 'Source.java', 'side': 'head', 'line': 2, 'text': '    int first = 10;',
         'revision': first, 'headLine': 2},
    ]
    assert current['lines'][1]['headLine'] == 3
    assert 'label' not in current


def test_maps_preserved_line_through_rename_and_insertion(tmp_path):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.name', 'Test User')
    _git(tmp_path, 'config', 'user.email', 'test@example.invalid')
    old = tmp_path / 'Source.java'
    base = '\n'.join(f'    int value{index} = {index};' for index in range(30))
    old.write_text(f'class Source {{\n{base}\n}}\n', encoding='utf-8')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-qm', 'base')
    changed = old.read_text(encoding='utf-8').replace('value1 = 1;', 'value1 = 100;').replace('value3 = 3;', 'value3 = 300;')
    old.write_text(changed, encoding='utf-8')
    _git(tmp_path, 'commit', '-qam', 'change two lines')
    first = _git(tmp_path, 'rev-parse', 'HEAD')
    _git(tmp_path, 'mv', 'Source.java', 'Moved.java')
    target = tmp_path / 'Moved.java'
    target.write_text('// 插入一行\n' + changed.replace('value3 = 300;', 'value3 = 330;'), encoding='utf-8')
    _git(tmp_path, 'commit', '-qam', 'rename and edit')
    head = _git(tmp_path, 'rev-parse', 'HEAD')
    snapshot = {'headSha': head, 'commitsComplete': True, 'commits': [{'sha': first}, {'sha': head}],
                'files': [{'path': 'Moved.java'}]}
    previous, latest = read_java_commits(tmp_path, snapshot)
    inserted = [line for line in previous['lines'] if line['side'] == 'head']
    assert [(row['headLine'], row.get('headPath'), row.get('mappingReason')) for row in inserted] == [
        (4, 'Moved.java', None), (None, None, 'rewritten')]
    assert target.read_text(encoding='utf-8').splitlines()[3] == inserted[0]['text']
    assert {line['path'] for line in latest['lines']} == {'Source.java', 'Moved.java'}


def test_unified_diff_preserves_blank_line_and_literal_prefix():
    patch = '@@ -4,2 +4,2 @@\n---old\n-\n+++new\n+\n\\ No newline at end of file\n'
    assert list(_lines(patch)) == [('base', 4, '--old'), ('base', 5, ''),
                                  ('head', 4, '++new'), ('head', 5, '')]


def test_zero_context_patch_line_count_need_not_match_numstat(monkeypatch):
    """零上下文补丁会把 numstat 的相邻改动重新对齐，行数不同不算数据缺失。"""
    monkeypatch.setattr(pr_git_input, '_renames', lambda *args: {})
    monkeypatch.setattr(pr_git_input, '_file_patch',
                        lambda *args: '@@ -1,0 +1,3 @@\n+one\n+two\n+three\n')
    revision = {'id': 'a' * 40, 'parents': ['b' * 40],
                'files': [{'path': 'app.js', 'added': 1, 'deleted': 1, 'binary': False}]}
    lines, skipped = pr_git_input._changes(Path('.'), revision, 'a' * 40, set(),
                                           languages=('javascript',))
    assert [line['text'] for line in lines] == ['one', 'two', 'three']
    assert skipped == []


def test_seed_from_repository_cache_copies_history_without_network(tmp_path, monkeypatch):
    from jit_baseline.ml import collect

    source = tmp_path / 'source'
    source.mkdir()
    _git(source, 'init', '-q')
    _git(source, 'config', 'user.name', 'Test User')
    _git(source, 'config', 'user.email', 'test@example.invalid')
    (source / 'app.js').write_text('const value = 1;\n', encoding='utf-8')
    _git(source, 'add', '.')
    _git(source, 'commit', '-qm', 'initial')
    sha = _git(source, 'rev-parse', 'HEAD')

    cache_root = tmp_path / 'repositories'
    cache_root.mkdir()
    cache = cache_root / f'{collect._cache_key("https://github.com/example/project.git")}.git'
    subprocess.run(['git', 'clone', '--bare', '-q', str(source), str(cache)], check=True)
    target = tmp_path / 'snapshot.git'
    subprocess.run(['git', 'init', '--bare', '-q', str(target)], check=True)

    monkeypatch.setattr(collect, '_cache_root', lambda: cache_root)
    assert pr_git_input._seed_from_cache(target, 'https://github.com/example/project.git')
    assert collect._cache_has(target, sha)


def test_seed_from_cache_falls_back_when_the_cache_cannot_be_read(tmp_path, monkeypatch):
    from jit_baseline.errors import BaselineError
    from jit_baseline.ml import collect

    cache_root = tmp_path / 'repositories'
    cache_root.mkdir()
    (cache_root / f'{collect._cache_key("https://github.com/example/project.git")}.git').mkdir()
    target = tmp_path / 'snapshot.git'
    subprocess.run(['git', 'init', '--bare', '-q', str(target)], check=True)
    monkeypatch.setattr(collect, '_cache_root', lambda: cache_root)

    def broken(*args, **kwargs):
        raise BaselineError('REPOSITORY_UNAVAILABLE', 'cache unavailable')

    monkeypatch.setattr(collect, '_run', broken)
    assert pr_git_input._seed_from_cache(target, 'https://github.com/example/project.git') is False


def test_online_features_do_not_count_merges_in_author_history(monkeypatch):
    """仓库采集不推进合并提交，在线特征必须与训练口径一致。"""
    from datetime import datetime, timezone

    from jit_baseline.ml import collect

    def entry(identity, parents, author, epoch, files=()):
        return {'id': identity * 40, 'parents': [parent * 40 for parent in parents],
                'author': author, 'email': f'{author}@example.invalid',
                'time': datetime.fromtimestamp(epoch, timezone.utc), 'epoch': epoch,
                'subject': f'{author} change', 'files': list(files)}

    file = {'path': 'app.js', 'added': 1, 'deleted': 0, 'binary': False}
    entries = [entry('a', (), 'alice', 1000, [file]),
               entry('b', ('a',), 'bob', 2000, [file]),
               entry('d', ('a', 'b'), 'carol', 3000),
               entry('c', ('d',), 'carol', 4000, [file])]
    monkeypatch.setattr(collect, '_entries', lambda repo, head: (entries, 0))
    monkeypatch.setattr(collect, '_history_status', lambda repo, rows: 'complete')
    selected = pr_git_input._features(Path('.'), 'c' * 40, {'c' * 40},
                                      schema=collect.SCHEMA_NAME)
    features = selected['c' * 40]['features']
    assert features['exp'] == 0 and features['rexp'] == 0
    assert features['nf'] == 1 and features['la'] == 1


def _c_snapshot(paths, base, head):
    return {'headSha': head, 'commitsComplete': True, 'commits': [{'sha': head}],
            'files': [{'path': path} for path in paths]}


def test_header_hint_uses_c_source_extensions(tmp_path):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.name', 'Test User')
    _git(tmp_path, 'config', 'user.email', 'test@example.invalid')
    (tmp_path / 'include').mkdir()
    (tmp_path / 'src').mkdir()
    (tmp_path / 'include/app.h').write_text('#define VALUE 1\n', encoding='utf-8')
    (tmp_path / 'src/app.c').write_text('int value = 1;\n', encoding='utf-8')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-qm', 'base')
    base = _git(tmp_path, 'rev-parse', 'HEAD')
    (tmp_path / 'include/app.h').write_text('#define VALUE 2\n', encoding='utf-8')
    (tmp_path / 'src/app.c').write_text('int value = 2;\n', encoding='utf-8')
    _git(tmp_path, 'commit', '-qam', 'change c source')
    head = _git(tmp_path, 'rev-parse', 'HEAD')
    commits = list(pr_git_input.read_trial_commits(
        tmp_path, _c_snapshot(['include/app.h', 'src/app.c'], base, head), languages=('c',)))
    paths = {line['path'] for line in commits[0]['lines']}
    assert paths == {'include/app.h', 'src/app.c'}
    assert commits[0]['skipped'] == []


def test_header_is_skipped_with_reason_when_c_and_cpp_both_change(tmp_path):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.name', 'Test User')
    _git(tmp_path, 'config', 'user.email', 'test@example.invalid')
    (tmp_path / 'include').mkdir()
    (tmp_path / 'src').mkdir()
    (tmp_path / 'include/common.h').write_text('#define VALUE 1\n', encoding='utf-8')
    (tmp_path / 'src/a.c').write_text('int c = 1;\n', encoding='utf-8')
    (tmp_path / 'src/b.cpp').write_text('int cpp = 1;\n', encoding='utf-8')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-qm', 'base')
    base = _git(tmp_path, 'rev-parse', 'HEAD')
    for name in ('include/common.h', 'src/a.c', 'src/b.cpp'):
        (tmp_path / name).write_text('int value = 2;\n', encoding='utf-8')
    _git(tmp_path, 'commit', '-qam', 'change mixed c and cpp')
    head = _git(tmp_path, 'rev-parse', 'HEAD')
    commits = list(pr_git_input.read_trial_commits(
        tmp_path, _c_snapshot(['include/common.h', 'src/a.c', 'src/b.cpp'], base, head),
        languages=('c', 'cpp')))
    assert any(entry == {'path': 'include/common.h', 'reason': 'header-language-ambiguous'}
               for entry in commits[0]['skipped'])
    assert {line['path'] for line in commits[0]['lines']} == {'src/a.c', 'src/b.cpp'}


def test_header_falls_back_to_the_only_declared_language(tmp_path):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.name', 'Test User')
    _git(tmp_path, 'config', 'user.email', 'test@example.invalid')
    (tmp_path / 'only.h').write_text('#define VALUE 1\n', encoding='utf-8')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-qm', 'base')
    base = _git(tmp_path, 'rev-parse', 'HEAD')
    (tmp_path / 'only.h').write_text('#define VALUE 2\n', encoding='utf-8')
    _git(tmp_path, 'commit', '-qam', 'change header')
    head = _git(tmp_path, 'rev-parse', 'HEAD')
    commits = list(pr_git_input.read_trial_commits(
        tmp_path, _c_snapshot(['only.h'], base, head), languages=('c',)))
    assert [line['path'] for line in commits[0]['lines'] if line['side'] == 'head'] == ['only.h']
    assert commits[0]['skipped'] == []
