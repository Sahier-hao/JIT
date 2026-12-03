"""多语言 JITLine 试用包：固定 Git 输入、预处理口径与产物契约。"""
import hashlib
import json
import subprocess

import joblib
import numpy as np
import pytest
from scipy.sparse import save_npz
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import CountVectorizer

from jit_baseline.author_repro import jitline, jitline_package
from jit_baseline.errors import BaselineError
from jit_baseline.services.pr_git_input import read_trial_commits


def _git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, check=True,
                          encoding='utf-8').stdout.strip()


def _commit(repo, files, message):
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', message)
    return _git(repo, 'rev-parse', 'HEAD')


def _repository(tmp_path):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.name', 'Test User')
    _git(tmp_path, 'config', 'user.email', 'test@example.invalid')
    _commit(tmp_path, {'app.js': 'const value = 1;\n', 'app.py': 'value = 1\n',
                       'notes.md': 'notes\n', 'style.css': 'body {}\n'}, 'base')
    head = _commit(tmp_path, {'app.js': 'const value = 2;\n', 'app.py': 'value = 2\n',
                              'notes.md': 'more notes\n'}, 'change values')
    return head


def test_trial_commits_keep_only_declared_languages_and_explain_skips(tmp_path):
    head = _repository(tmp_path)
    snapshot = {'headSha': head, 'commitsComplete': True, 'commits': [{'sha': head}],
                'files': [{'path': 'app.js'}, {'path': 'app.py'}, {'path': 'notes.md'}]}
    revision, = read_trial_commits(tmp_path, snapshot, languages=('javascript', 'python'))
    assert {line['path'] for line in revision['lines']} == {'app.js', 'app.py'}
    assert revision['skipped'] == [{'path': 'notes.md', 'reason': 'unsupported-language'}]
    javascript = next(line for line in revision['lines']
                      if line['path'] == 'app.js' and line['side'] == 'head')
    assert javascript['side'] == 'head' and javascript['headLine'] == 1
    assert javascript['text'] == 'const value = 2;'


def test_declared_language_without_source_changes_is_reported_not_scored(tmp_path):
    head = _repository(tmp_path)
    snapshot = {'headSha': head, 'commitsComplete': True, 'commits': [{'sha': head}],
                'files': [{'path': 'notes.md'}]}
    revision, = read_trial_commits(tmp_path, snapshot, languages=('go',))
    assert revision['lines'] == []
    assert revision['skipped'] == [
        {'path': 'app.js', 'reason': 'unsupported-language'},
        {'path': 'app.py', 'reason': 'unsupported-language'},
        {'path': 'notes.md', 'reason': 'unsupported-language'},
    ]


def test_added_code_uses_the_same_tokens_as_line_contributions():
    lines = ['const total = price + price;', '  // comment', 'const total = price + price;']
    code = jitline_package.added_code(lines)
    contributions = jitline.token_contributions(lines[0], {'total': 0.5, 'price': 0.25})
    assert [token for _, token, _ in contributions] == ['total', 'price', 'price']
    expected = sorted({jitline.preprocess_code_line(line) for line in lines})
    assert code.split(' \n ') == expected
    assert code.count('const total = price + price') == 1
    assert jitline_package.added_code([]) == ''


def _background_rows(count=300):
    words = ['alpha', 'beta', 'gamma', 'delta', 'epsilon', 'zeta']
    values = ['one', 'two', 'three', 'four', 'five']
    return [{'code': f'{words[index % 6]} {values[index % 5]}',
             'features': {name: float(index % 3) for name in jitline.METRIC_FEATURES}}
            for index in range(count)]


def _write_package(directory, languages=('javascript', 'python')):
    rows = _background_rows()
    vectorizer = CountVectorizer(min_df=3)
    vectorizer.fit([row['code'] for row in rows])
    matrix = jitline.input_matrix(vectorizer, rows)
    labels = np.array([int('beta' in row['code']) for row in rows])
    model = RandomForestClassifier(n_estimators=50, random_state=42).fit(matrix, labels)
    names = [*vectorizer.get_feature_names_out(), *jitline.METRIC_FEATURES]
    directory = directory / 'package'
    directory.mkdir(parents=True)
    joblib.dump({'model': model, 'vectorizer': vectorizer, 'featureNames': names,
                 'metrics': jitline.METRIC_FEATURES}, directory / jitline_package.WEIGHTS)
    save_npz(directory / jitline_package.BACKGROUND, jitline.sample_background(matrix, 42))
    manifest = {
        'format': jitline_package.LOCAL_METHOD, 'inputSchema': jitline_package.LOCAL_SCHEMA,
        'languages': list(languages), 'features': jitline.METRIC_FEATURES,
        'dataset': {'variant': 'test', 'split': 'temporal-70-15-15', 'featureSchema': 'kamei14-git-v2',
                    'codeInput': 'normalized-distinct-added-lines',
                    'sources': {language: {'trainPositives': 1, 'trainRows': 2} for language in languages},
                    'modelParameters': {'seed': 42}},
        'dependencies': jitline_package._versions(), 'explanation': jitline_package.EXPLANATION,
        'files': {name: jitline_package.digest(directory / name)
                  for name in (jitline_package.WEIGHTS, jitline_package.BACKGROUND)},
    }
    (directory / jitline_package.MANIFEST).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return directory, hashlib.sha256((directory / jitline_package.MANIFEST).read_bytes()).hexdigest()


def test_package_load_binds_declared_languages_and_applies_lime(tmp_path):
    directory, digest = _write_package(tmp_path)
    vectorizer, model, names, background, manifest = jitline_package.load(directory, digest)
    assert manifest['languages'] == ['javascript', 'python']
    score, = jitline_package.predict(
        (vectorizer, model, names, background, manifest),
        [{'id': 'a' * 40, 'code': 'beta one',
          'features': {name: 1.0 for name in jitline.METRIC_FEATURES},
          'lines': [{'path': 'app.js', 'side': 'head', 'line': 1, 'text': 'beta one',
                     'revision': 'a' * 40, 'headLine': 1}]}])
    assert 0 <= score['score'] <= 1
    assert score['coverage'] == {'candidates': 1, 'covered': 1}
    assert score['lines'][0]['tokens']


def test_tampered_language_declaration_is_rejected(tmp_path):
    directory, digest = _write_package(tmp_path, languages=('javascript', 'not-a-language'))
    with pytest.raises(BaselineError) as error:
        jitline_package.load(directory, digest)
    assert error.value.code == 'ARTIFACT_INVALID'
