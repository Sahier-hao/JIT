"""静态候选位置：只识别受支持的 Python 和 Java 规则，不把候选变成模型分数。"""
import json
from types import SimpleNamespace

from jit_baseline.candidate import analyze
from jit_baseline.catalog_storage import CatalogStorage, utc_now
from jit_baseline.pr_review import PullRequestReview


def test_python_rules_return_lines_and_evidence():
    content = ("def f(items=[]):\n"
               "    try:\n"
               "        eval('1')\n"
               "    except:\n"
               "        pass\n")
    items, error = analyze('pkg/a.py', 'head', content)
    assert error is None
    rules = {item['ruleId'] for item in items}
    assert {'py-mutable-default', 'py-bare-except', 'py-eval-exec'} <= rules
    assert all(item['side'] == 'head' and item['path'] == 'pkg/a.py' for item in items)
    assert all(item['line'] > 0 and item['evidence'] for item in items)


def test_each_rule_gets_a_different_suggestion_without_patching_code():
    from jit_baseline.candidate import suggestion
    content = ("def f(items=[]):\n"
               "    try:\n"
               "        eval('1')\n"
               "    except:\n"
               "        pass\n")
    items, _ = analyze('pkg/a.py', 'head', content)
    by_rule = {item['ruleId']: suggestion(item) for item in items}
    assert by_rule['py-mutable-default']['example']['after'].startswith('def handle(items=None)')
    assert by_rule['py-bare-except']['manualChecks']
    assert by_rule['py-eval-exec']['example'] is None
    assert len({entry['title'] for entry in by_rule.values()}) == 3
    assert all(entry['location']['path'] == 'pkg/a.py' and entry['location']['side'] == 'head'
               and entry['location']['line'] > 0 for entry in by_rule.values())


def test_unsupported_or_invalid_file_is_not_guessed():
    assert analyze('pkg/a.js', 'head', 'const x = 1') == ([], 'unsupported-language')
    assert analyze('pkg/a.py', 'head', 'def broken(:') == ([], 'parse-failed')


def test_new_rules_detect_only_high_confidence_calls_and_keep_templates():
    from jit_baseline.candidate import RULE_VERSION, suggestion
    content = (
        "subprocess.run('git status', shell=True)\n"
        "data = yaml.load(text)\n"
        "requests.get(url, verify=False)\n"
        "path = tempfile.mktemp()\n"
        "subprocess.run(['git', 'status'], shell=False)\n"
        "data = yaml.load(text, Loader=yaml.SafeLoader)\n"
        "requests.get(url, verify=True)\n"
        "with tempfile.NamedTemporaryFile() as handle:\n"
        "    pass\n"
    )
    items, error = analyze('pkg/a.py', 'head', content)
    assert error is None
    by_rule = {item['ruleId']: item for item in items}
    assert set(by_rule) == {
        'py-subprocess-shell-true', 'py-yaml-unsafe-load',
        'py-requests-verify-false', 'py-tempfile-mktemp',
    }
    assert {name: item['line'] for name, item in by_rule.items()} == {
        'py-subprocess-shell-true': 1, 'py-yaml-unsafe-load': 2,
        'py-requests-verify-false': 3, 'py-tempfile-mktemp': 4,
    }
    assert all(item['ruleVersion'] == RULE_VERSION for item in by_rule.values())
    for name, item in by_rule.items():
        advice = suggestion(item)
        assert advice['ruleId'] == name
        assert advice['ruleVersion'] == RULE_VERSION
        assert advice['title'] and advice['rationale']
        assert advice['manualChecks'] and advice['example']
    assert suggestion({'ruleId': 'py-unregistered', 'ruleVersion': RULE_VERSION,
                       'path': 'pkg/a.py', 'line': 1, 'side': 'head'}) is None


def test_candidates_are_persisted_and_coverage_is_reported(tmp_path, monkeypatch):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    snapshot = {'owner': 'example', 'name': 'repo', 'number': 1, 'title': 'demo',
                'url': 'https://github.com/example/repo/pull/1', 'baseSha': 'a' * 40,
                'headSha': 'b' * 40, 'totalFiles': 4, 'filesComplete': True,
                'commits': [], 'totalCommits': 0,
                'files': [{'path': 'pkg/a.py', 'previousPath': None, 'blobSha': 'c' * 40,
                           'status': 'modified', 'additions': 1, 'deletions': 0,
                           'patch': None, 'patchComplete': False}]}
    for path in ('pkg/clean.py', 'pkg/truncated.py', 'pkg/unsupported.js'):
        snapshot['files'].append(dict(snapshot['files'][0], path=path))
    with storage.connection(write=True) as db:
        db.execute("INSERT INTO repository(id,url,display_name,default_branch,commit_count,high_count,"
                   "medium_count,low_count,unknown_count,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   ('repo1', 'https://github.com/example/repo', 'repo', 'main', 0, 0, 0, 0, 0,
                    utc_now(), utc_now()))
        db.execute("INSERT INTO pr_snapshot(id,repository_id,owner,name,number,base_sha,head_sha,"
                   "payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   ('snap1', 'repo1', 'example', 'repo', 1, 'a' * 40, 'b' * 40,
                    json.dumps(snapshot), utc_now()))
    review = PullRequestReview(SimpleNamespace(sync=SimpleNamespace(storage=storage)))
    def context(snapshot_id, path, side):
        content = 'x = 1\n' if path == 'pkg/clean.py' or side == 'base' else 'def f(items=[], cache={}):\n    pass\n'
        return {'absent': False, 'content': content, 'complete': path != 'pkg/truncated.py'}

    monkeypatch.setattr(review, 'context', context)
    result = review.candidates('snap1', ['pkg/a.py'], 'head')
    assert [item['path'] for item in result['coverage']['files']] == ['pkg/a.py']
    assert result['coverage']['files'][0]['analyzerVersion'] == 'python-ast-v2'
    assert result['coverage']['files'][0]['language'] == 'python'
    assert result['ruleSets'] == [{
        'analyzerVersion': 'python-ast-v2', 'ruleVersion': '2',
        'status': 'current', 'language': 'python',
    }]
    assert len(result['candidates']) == 1
    assert result['candidates'][0]['ruleId'] == 'py-mutable-default'
    assert result['candidates'][0]['suggestion']['title']
    stored = review.stored_candidates('snap1')
    assert [item['path'] for item in stored['coverage']['files']] == ['pkg/a.py']
    assert len(stored['candidates']) == 1
    assert stored['candidates'][0]['suggestion']['manualChecks']
    review.candidates('snap1', ['pkg/clean.py'], 'head')
    review.candidates('snap1', ['pkg/a.py'], 'base')
    review.candidates('snap1', ['pkg/truncated.py', 'pkg/unsupported.js'], 'head')
    stored = review.stored_candidates('snap1')
    files = {(item['path'], item['side']): item['reason'] for item in stored['coverage']['files']}
    assert files == {('pkg/a.py', 'head'): None, ('pkg/a.py', 'base'): None,
                     ('pkg/clean.py', 'head'): None, ('pkg/truncated.py', 'head'): 'incomplete-content',
                     ('pkg/unsupported.js', 'head'): 'unsupported-language'}
    assert [(item['path'], item['side']) for item in stored['candidates']] == [('pkg/a.py', 'head')]
    unsupported = next(
        item for item in stored['coverage']['files'] if item['path'] == 'pkg/unsupported.js')
    assert unsupported['analyzerVersion'] == 'rule-coverage-v1'
    assert unsupported['language'] is None


def test_stored_legacy_rule_results_are_read_as_v1_and_marked_legacy(tmp_path):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    snapshot = {'owner': 'example', 'name': 'repo', 'number': 2, 'title': 'legacy',
                'url': 'https://github.com/example/repo/pull/2', 'baseSha': 'a' * 40,
                'headSha': 'b' * 40, 'totalFiles': 1, 'filesComplete': True,
                'commits': [], 'totalCommits': 0,
                'files': [{'path': 'pkg/a.py', 'previousPath': None, 'blobSha': 'c' * 40,
                           'status': 'modified', 'additions': 1, 'deletions': 0,
                           'patch': None, 'patchComplete': False}]}
    coverage = {'analyzerVersion': 'python-ast-v1', 'side': 'head',
                'analyzed': ['pkg/a.py'], 'skipped': [], 'selected': 1, 'totalFiles': 1}
    with storage.connection(write=True) as db:
        db.execute("INSERT INTO repository(id,url,display_name,default_branch,commit_count,high_count,"
                   "medium_count,low_count,unknown_count,created_at,updated_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   ('repo2', 'https://github.com/example/repo', 'repo', 'main', 0, 0, 0, 0, 0,
                    utc_now(), utc_now()))
        db.execute("INSERT INTO pr_snapshot(id,repository_id,owner,name,number,base_sha,head_sha,"
                   "payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   ('snap2', 'repo2', 'example', 'repo', 2, 'a' * 40, 'b' * 40,
                    json.dumps(snapshot), utc_now()))
        db.execute("INSERT INTO pr_candidate_run VALUES (?,?,?,?,?)",
                   ('snap2', 'python-ast-v1', 'complete', json.dumps(coverage), utc_now()))
        db.execute("INSERT INTO pr_candidate VALUES (?,?,?,?,?,?,?,?,?)",
                   ('snap2', 'python-ast-v1', 'head', 'pkg/a.py', 3,
                    'py-bare-except', '1', '裸 except', 'except:'))
    review = PullRequestReview(SimpleNamespace(sync=SimpleNamespace(storage=storage)))
    result = review.stored_candidates('snap2')
    assert result['ruleSets'] == [{
        'analyzerVersion': 'python-ast-v1',
        'ruleVersion': '1',
        'status': 'legacy',
        'language': 'python',
    }]
    assert result['coverage']['files'][0]['analyzerVersion'] == 'python-ast-v1'
    assert result['coverage']['files'][0]['status'] == 'legacy'
    assert result['candidates'][0]['ruleVersion'] == '1'
    assert result['candidates'][0]['suggestion']['ruleVersion'] == '1'


JAVA_RULES_SOURCE = '''
import java.io.*;
class ReviewHandler {
  void handle(String name, Integer box, java.util.List<String> items) {
    try { run(); } catch (Exception e) { }
    try { run(); } catch (Throwable t) { logNothing(); }
    if (name == "admin") { allow(); }
    BufferedReader reader = new BufferedReader(new FileReader("x"));
    try { run(); } catch (IOException e) { e.printStackTrace(); }
    synchronized (box) { }
    synchronized ("lock") { }
    if (name.equals("admin")) { allow(); }
    String result = "";
    for (String item : items) { result += item; }
  }
}
'''

JAVA_CLEAN_SOURCE = '''
import java.io.*;
class CleanHandler {
  private final Object lock = new Object();
  void f(String name, java.util.List<String> items) throws IOException {
    try { run(); } catch (IOException e) { logger.error("run failed", e); }
    try { run(); } catch (Exception e) { throw new IllegalStateException(e); }
    if ("admin".equals(name)) { allow(); }
    if (java.util.Objects.equals(name, "admin")) { allow(); }
    try (BufferedReader reader = new BufferedReader(new FileReader("x"))) { reader.readLine(); }
    synchronized (lock) { }
    StringBuilder result = new StringBuilder();
    for (String item : items) { result.append(item); }
  }
}
'''


JAVA_STRING_VAR_SOURCE = (
    "class StringCompare {\n"
    "  private String field;\n"
    "  void f(String a, String b, Object other) {\n"
    "    if (a == b) { allow(); }\n"
    "    if (a != b) { allow(); }\n"
    "    if (a == null) { allow(); }\n"
    "    if (null != b) { allow(); }\n"
    "    if (a == other) { allow(); }\n"
    "  }\n"
    "  void g(java.lang.String a, java.lang.String b) {\n"
    "    if (this.field == a) { allow(); }\n"
    "  }\n"
    "}\n"
)

JAVA_SCOPE_SOURCE = (
    "import java.io.*;\n"
    "class ScopeHandler {\n"
    "  private String result;\n"
    "  private Integer lock;\n"
    "  void concatAndLock(java.util.List<String> items) {\n"
    "    for (String item : items) {\n"
    "      int result = 0;\n"
    "      result += 1;\n"
    "    }\n"
    "    Object lock = new Object();\n"
    "    synchronized (lock) { }\n"
    "  }\n"
    "  void closesReader() throws IOException {\n"
    "    BufferedReader reader = new BufferedReader(new FileReader(\"x\"));\n"
    "    reader.close();\n"
    "  }\n"
    "  void leaksReader() throws IOException {\n"
    "    BufferedReader reader = new BufferedReader(new FileReader(\"y\"));\n"
    "    reader.readLine();\n"
    "  }\n"
    "}\n"
)

JAVA_CLOSE_SOURCE = (
    "import java.io.*;\n"
    "class CloseHandler {\n"
    "  void f() throws IOException {\n"
    "    // reader.close();\n"
    "    String hint = \"reader.close()\";\n"
    "    BufferedReader reader = new BufferedReader(new FileReader(\"x\"));\n"
    "    reader.readLine();\n"
    "  }\n"
    "  private BufferedReader fieldReader;\n"
    "  void g() throws IOException {\n"
    "    fieldReader = new BufferedReader(new FileReader(\"z\"));\n"
    "    this.fieldReader.close();\n"
    "  }\n"
    "}\n"
)

JAVA_LOOP_CATCH_SOURCE = (
    "class LoopCatch {\n"
    "  void f() {\n"
    "    for (int i = 0; i < 2; i++) {\n"
    "      try { run(); } catch (Exception first) { }\n"
    "    }\n"
    "    try { run(); } catch (Exception second) { }\n"
    "  }\n"
    "}\n"
)

JAVA_NOARG_NEW_SOURCE = (
    "import java.io.*;\n"
    "class NoArgNew {\n"
    "  void f() throws IOException {\n"
    "    PipedReader reader = new PipedReader();\n"
    "  }\n"
    "  void g() throws IOException {\n"
    "    PipedReader other;\n"
    "    other = new PipedReader();\n"
    "  }\n"
    "}\n"
)

# 与 tests/project_review_preview.py 的 PR 3 夹具一致，对应 01-java-rules.png 的 9 处命中。
JAVA_FIXTURE_SOURCE = (
    'package demo;\n\n'
    'import java.io.BufferedReader;\nimport java.io.FileReader;\nimport java.util.List;\n\n'
    'public class ReviewHandler {\n'
    '    private String name;\n'
    '    private Integer counter;\n\n'
    '    public void handle(List<String> items) {\n'
    '        try {\n            run();\n        } catch (Exception error) {\n        }\n'
    '        try {\n            run();\n        } catch (Throwable error) {\n            recover();\n        }\n'
    '        if (name == "admin") {\n            allow();\n        }\n'
    '        BufferedReader reader = new BufferedReader(new FileReader("config.txt"));\n'
    '        try {\n            run();\n        } catch (java.io.IOException error) {\n            error.printStackTrace();\n        }\n'
    '        synchronized (counter) {\n            counter = counter + 1;\n        }\n'
    '        synchronized ("lock") {\n            counter = counter + 1;\n        }\n'
    '        if (name.equals("admin")) {\n            allow();\n        }\n'
    '        String output = "";\n'
    '        for (String item : items) {\n            output += item;\n        }\n'
    '    }\n\n'
    '    private void run() throws java.io.IOException { }\n'
    '    private void recover() { }\n'
    '    private void allow() { }\n'
    '}\n'
)


def test_java_string_variables_compare_by_content_and_skip_null():
    items, error = analyze('src/StringCompare.java', 'head', JAVA_STRING_VAR_SOURCE)
    assert error is None
    assert [(item['line'], item['ruleId']) for item in items] == [
        (4, 'java-string-equality'),
        (5, 'java-string-equality'),
        (11, 'java-string-equality'),
    ]


def test_java_rule_scopes_do_not_leak_across_methods():
    items, error = analyze('src/ScopeHandler.java', 'head', JAVA_SCOPE_SOURCE)
    assert error is None
    # 局部 int result 覆盖字段 String result；局部 Object lock 覆盖字段 Integer lock。
    assert [(item['line'], item['ruleId']) for item in items] == [
        (18, 'java-io-without-try-with-resources'),
    ]


def test_java_explicit_fields_and_unrelated_close_do_not_use_local_types():
    source = '''class Example {
    String name;
    Integer lock;
    void run(Object name, Object lock, String value, String... rest) throws Exception {
        if (this.name == value) {}
        synchronized (this.lock) {}
        synchronized (lock) {}
        String names[] = rest;
        if (names == rest) {}
        BufferedReader reader = new BufferedReader(new FileReader("x"));
        other.reader.close();
    }
}'''
    items, error = analyze('src/Example.java', 'head', source)
    assert error is None
    assert [(item['line'], item['ruleId']) for item in items] == [
        (5, 'java-string-equality'),
        (6, 'java-synchronized-boxed-or-literal'),
        (10, 'java-io-without-try-with-resources'),
    ]


def test_java_close_in_comment_or_string_is_not_a_call():
    items, error = analyze('src/CloseHandler.java', 'head', JAVA_CLOSE_SOURCE)
    assert error is None
    assert [(item['line'], item['ruleId']) for item in items] == [
        (6, 'java-io-without-try-with-resources'),
    ]


def test_java_catch_lines_and_noarg_new_keep_real_positions():
    items, error = analyze('src/LoopCatch.java', 'head', JAVA_LOOP_CATCH_SOURCE)
    assert error is None
    assert [(item['line'], item['ruleId']) for item in items] == [
        (4, 'java-empty-catch'),
        (6, 'java-empty-catch'),
    ]
    items, error = analyze('src/NoArgNew.java', 'head', JAVA_NOARG_NEW_SOURCE)
    assert error is None
    assert [(item['line'], item['ruleId']) for item in items] == [
        (4, 'java-io-without-try-with-resources'),
        (8, 'java-io-without-try-with-resources'),
    ]


def test_java_fixture_keeps_nine_hits_at_expected_lines():
    items, error = analyze(
        'src/main/java/demo/ReviewHandler.java', 'head', JAVA_FIXTURE_SOURCE)
    assert error is None
    assert [(item['line'], item['ruleId']) for item in items] == [
        (14, 'java-empty-catch'),
        (18, 'java-swallow-exception'),
        (21, 'java-string-equality'),
        (24, 'java-io-without-try-with-resources'),
        (28, 'java-print-stack-trace'),
        (30, 'java-synchronized-boxed-or-literal'),
        (33, 'java-synchronized-boxed-or-literal'),
        (36, 'java-equals-null-order'),
        (41, 'java-string-concat-in-loop'),
    ]


def test_java_rules_have_positive_and_negative_examples():
    from jit_baseline.candidate import analyze, analyzer_for, suggestion
    items, error = analyze('src/ReviewHandler.java', 'head', JAVA_RULES_SOURCE)
    assert error is None
    by_rule = {}
    for item in items:
        by_rule.setdefault(item['ruleId'], item)
    assert set(by_rule) == {
        'java-empty-catch',
        'java-swallow-exception',
        'java-string-equality',
        'java-io-without-try-with-resources',
        'java-print-stack-trace',
        'java-synchronized-boxed-or-literal',
        'java-equals-null-order',
        'java-string-concat-in-loop',
    }
    assert all(item['ruleVersion'] == '1' and item['evidence'] for item in items)
    assert analyzer_for('src/ReviewHandler.java')['analyzerVersion'] == 'java-rules-v1'
    for item in by_rule.values():
        advice = suggestion(item)
        assert advice['source'] == 'rule'
        assert advice['title'] and advice['rationale']
        assert advice['manualChecks'] and advice['example']
        assert advice['location'] == {'path': item['path'], 'line': item['line'], 'side': 'head'}

    clean, clean_error = analyze('src/CleanHandler.java', 'head', JAVA_CLEAN_SOURCE)
    assert clean_error is None
    assert clean == []
    assert analyze('src/Point.java', 'head', 'record Point(int x, int y) {}\n') == (
        [], 'parse-failed')
    assert analyze('src/app.ts', 'head', 'const x = 1\n') == ([], 'unsupported-language')


def test_java_recorded_and_returned_exceptions_are_not_swallowed():
    source = '''class Example {
    Exception parse() {
        try { run(); } catch (Exception e) { System.err.println(e.getMessage()); }
        try { run(); } catch (Exception e) { return e; }
        try { run(); } catch (Exception e) { return null; }
        try { run(); } catch (Exception e) { /* 有说明但无可执行语句 */ }
        return null;
    }
}'''
    items, error = analyze('Example.java', 'head', source)
    assert error is None
    assert [(i['line'], i['ruleId']) for i in items] == [
        (5, 'java-swallow-exception'), (6, 'java-empty-catch')]
    assert '没有可执行语句' in items[1]['message']


def test_java_standard_streams_and_scanner_strings_are_not_owned_files():
    source = '''class Example {
    void read(String input, File file) {
        PrintWriter out = new PrintWriter(System.out);
        Scanner in = new Scanner(System.in);
        PrintWriter err = new PrintWriter(java.lang.System.err);
        Scanner text = new Scanner("a,b,c");
        Scanner parsed = new Scanner(input);
        Scanner fromDisk = new Scanner(file);
    }
}'''
    items, error = analyze('Example.java', 'head', source)
    assert error is None
    assert [(i['line'], i['ruleId']) for i in items] == [(8, 'java-io-without-try-with-resources')]


def test_java_rule_failure_is_distinct_from_parse_failure(monkeypatch, caplog):
    from jit_baseline.services.rules import java_rules

    def fail(*args):
        raise RuntimeError('private-content')

    monkeypatch.setattr(java_rules, '_walk', fail)
    assert analyze('private-name.java', 'head', 'class Example {}') == ([], 'analysis-failed')
    assert 'RuntimeError' in caplog.text
    assert 'private-' not in caplog.text


def test_java_parser_unavailable_is_a_visible_reason(monkeypatch):
    import sys

    from jit_baseline.candidate import analyze
    monkeypatch.setitem(sys.modules, 'javalang', None)
    assert analyze('src/A.java', 'head', 'class A {}\n') == ([], 'parser-unavailable')


def test_java_and_python_candidates_coexist_per_analyzer(tmp_path, monkeypatch):
    storage = CatalogStorage(tmp_path / 'catalog.sqlite3')
    storage.initialize()
    snapshot = {'owner': 'example', 'name': 'repo', 'number': 3, 'title': 'mixed',
                'url': 'https://github.com/example/repo/pull/3', 'baseSha': 'a' * 40,
                'headSha': 'b' * 40, 'totalFiles': 3, 'filesComplete': True,
                'commits': [], 'totalCommits': 0,
                'files': [
                    {'path': 'pkg/a.py', 'previousPath': None, 'blobSha': 'c' * 40,
                     'status': 'modified', 'additions': 1, 'deletions': 0,
                     'patch': None, 'patchComplete': False},
                    {'path': 'src/ReviewHandler.java', 'previousPath': None, 'blobSha': 'd' * 40,
                     'status': 'added', 'additions': 1, 'deletions': 0,
                     'patch': None, 'patchComplete': False},
                    {'path': 'web/app.ts', 'previousPath': None, 'blobSha': 'e' * 40,
                     'status': 'added', 'additions': 1, 'deletions': 0,
                     'patch': None, 'patchComplete': False},
                ]}
    with storage.connection(write=True) as db:
        db.execute("INSERT INTO repository(id,url,display_name,default_branch,commit_count,high_count,"
                   "medium_count,low_count,unknown_count,created_at,updated_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   ('repo3', 'https://github.com/example/repo', 'repo', 'main', 0, 0, 0, 0, 0,
                    utc_now(), utc_now()))
        db.execute("INSERT INTO pr_snapshot(id,repository_id,owner,name,number,base_sha,head_sha,"
                   "payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   ('snap3', 'repo3', 'example', 'repo', 3, 'a' * 40, 'b' * 40,
                    json.dumps(snapshot), utc_now()))
    review = PullRequestReview(SimpleNamespace(sync=SimpleNamespace(storage=storage)))

    def context(snapshot_id, path, side):
        if path.endswith('.java'):
            return {'absent': False, 'content': JAVA_RULES_SOURCE, 'complete': True}
        return {'absent': False, 'content': 'def f(items=[]):\n    pass\n', 'complete': True}

    monkeypatch.setattr(review, 'context', context)
    result = review.candidates('snap3', ['pkg/a.py', 'src/ReviewHandler.java', 'web/app.ts'], 'head')
    versions = {item['path']: item['analyzerVersion'] for item in result['coverage']['files']}
    assert versions == {
        'pkg/a.py': 'python-ast-v2',
        'src/ReviewHandler.java': 'java-rules-v1',
        'web/app.ts': 'rule-coverage-v1',
    }
    assert {item['analyzerVersion'] for item in result['ruleSets']} == {
        'python-ast-v2', 'java-rules-v1'}
    rule_ids = {item['ruleId'] for item in result['candidates']}
    assert 'py-mutable-default' in rule_ids
    assert 'java-empty-catch' in rule_ids
    stored = review.stored_candidates('snap3')
    assert {item['analyzerVersion'] for item in stored['ruleSets']} == {
        'python-ast-v2', 'java-rules-v1'}
    assert {item['ruleId'] for item in stored['candidates']} == rule_ids
