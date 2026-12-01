"""固定 Git 输入收录真实父侧和目标侧行，并保留覆盖状态。"""
import subprocess

from jit_baseline.services.pr_git_input import _lines, read_java_commits


def _git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, check=True,
                          encoding='utf-8').stdout.strip()


def test_collects_without_labels_and_anchors_only_unchanged_blob(tmp_path):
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
         'revision': first, 'headLine': None},
    ]
    assert current['lines'][1]['headLine'] == 3
    assert 'label' not in current


def test_unified_diff_preserves_blank_line_and_literal_prefix():
    patch = '@@ -4,2 +4,2 @@\n---old\n-\n+++new\n+\n\\ No newline at end of file\n'
    assert list(_lines(patch)) == [('base', 4, '--old'), ('base', 5, ''),
                                  ('head', 4, '++new'), ('head', 5, '')]
