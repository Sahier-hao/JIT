"""从固定 PR 版本读取 Git 输入，供无需标签的提交模型使用。"""
from __future__ import annotations

import math
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.request import proxy_bypass

from ..errors import BaselineError
from ..ml import collect
from ..multilang_languages import header_language_hint, language_for_path
from ..research.line_candidates import _generated_path
from ..research.line_dataset import _is_source_path
from .pr_review import github_source

SHA = re.compile(r"[0-9a-f]{40}")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
MAX_PATCH_BYTES = 2 * 1024 * 1024
MAX_CHANGED_FILES = 150
MAX_COMMITS = 30


def _sha(value):
    if not isinstance(value, str) or SHA.fullmatch(value) is None:
        raise BaselineError("CONTEXT_MISMATCH", "PR 缺少固定 Git 提交")
    return value


def _github_url(repository):
    owner, name, number = github_source(f"https://github.com/{repository}")
    if number is not None:
        raise BaselineError("CONTEXT_MISMATCH", "PR 的 Git 仓库身份无效")
    return f"https://github.com/{owner}/{name}.git"


def _seed_from_cache(repo, base_url):
    """用平台已有的仓库缓存补齐历史对象，避免大仓库冷启动重复下载全量历史。

    仓库缓存是采集/分支分析留下的公开仓库裸克隆；只复制本地对象，不替代对远端
    base/head 的固定提交校验。缓存不存在或不可读时静默跳过，由网络抓取兜底。
    """
    if not collect._cache_enabled():
        return False
    for url in dict.fromkeys((base_url, base_url.removesuffix('.git'))):
        cache = collect._cache_root() / f'{collect._cache_key(url)}.git'
        if not cache.is_dir() or cache.is_symlink():
            continue
        try:
            result = collect._run(repo, ["fetch", "--quiet", "--no-tags", "--no-recurse-submodules",
                                         "--no-write-fetch-head", str(cache),
                                         "+refs/heads/*:refs/jit/seed/*"], check=False, timeout=120)
        except BaselineError:
            continue
        if result.returncode == 0:
            return True
    return False


def _fetch(repo, remote, *refs):
    use_proxy = collect.proxy_url() and not proxy_bypass("github.com")
    for proxy in ([True, False] if use_proxy else [False]):
        proxy_args = [] if proxy else ["-c", "http.proxy="]
        try:
            result = collect._run(repo, [*proxy_args, "-c", "credential.interactive=false",
                                         "-c", "credential.helper=", "fetch", "--quiet", "--no-tags",
                                         "--no-recurse-submodules", "--no-write-fetch-head", remote, *refs],
                                  check=False, use_proxy=proxy, timeout=90)
        except BaselineError:
            if proxy:
                continue
            raise
        if result.returncode == 0:
            return True
        if not collect._retryable(result):
            break
    return False


@contextmanager
def fixed_repository(snapshot):
    base, head = _sha(snapshot.get("baseSha")), _sha(snapshot.get("headSha"))
    number = snapshot.get("number")
    if type(number) is not int or number < 1:
        raise BaselineError("CONTEXT_MISMATCH", "PR 编号无效")
    base_url = _github_url(snapshot.get("baseRepository"))
    head_repository = snapshot.get("headRepository")
    head_url = _github_url(head_repository) if head_repository else None
    root = collect._cache_root().resolve() / 'pr-snapshots'
    root.mkdir(parents=True, exist_ok=True)
    key = collect._cache_key(f'{base_url}:{base}:{head}')
    target = root / f'{key}.git'

    def pinned(path):
        return path.is_dir() and not path.is_symlink() and all(
            collect._cache_has(path, commit) for commit in (base, head))

    if collect._cache_enabled() and pinned(target):
        os.utime(target, None)
        yield target
        return
    with tempfile.TemporaryDirectory(prefix="fixed-pr-", dir=root) as working:
        repo = Path(working)
        collect._run(repo, ["init", "--bare", "--quiet", "."])
        _seed_from_cache(repo, base_url)
        if not all(collect._cache_has(repo, commit) for commit in (base, head)):
            if not _fetch(repo, base_url, f"{base}:refs/jit/base", f"{head}:refs/jit/head"):
                if not _fetch(repo, base_url, f"{base}:refs/jit/base"):
                    raise BaselineError("PR_SOURCE_UNAVAILABLE", "无法获取固定 base，请稍后重试")
                _fetch(repo, base_url, f"+refs/pull/{number}/head:refs/jit/remote-head")
                if not collect._cache_has(repo, head) and head_url and head_url != base_url:
                    _fetch(repo, head_url, f"{head}:refs/jit/head")
        if not all(collect._cache_has(repo, commit) for commit in (base, head)):
            raise BaselineError("PR_SOURCE_UNAVAILABLE", "无法获取固定 head，请刷新 PR 后重试")
        if collect._cache_enabled() and not target.exists():
            try:
                os.replace(repo, target)
            except OSError:
                if not pinned(target):
                    raise
            yield target
            collect._cache_evict(root)
            return
        yield repo


def _features(repo, head, wanted, *, schema):
    entries, unparsed = collect._entries(repo, head)
    if unparsed or collect._history_status(repo, entries) != "complete":
        raise BaselineError("PR_SOURCE_UNAVAILABLE", "固定提交的 Git 历史不完整，无法计算历史特征")
    remaining = {row["id"]: 0 for row in entries}
    for row in entries:
        if row["parents"]:
            parent = row["parents"][0]
            if parent not in remaining:
                raise BaselineError("PR_SOURCE_UNAVAILABLE", "固定提交的第一父版本缺失")
            remaining[parent] += 1
    states, selected = {}, {}
    for row in entries:
        parent = row["parents"][0] if row["parents"] else None
        if parent is None:
            history = collect._History()
        else:
            remaining[parent] -= 1
            history = states[parent].clone() if remaining[parent] else states.pop(parent)
        if row["id"] in wanted:
            features = history.features(row, schema=schema)
            if schema == collect.REXP_DECAY_SCHEMA:
                features["entropy"] /= math.log(2)
            selected[row["id"]] = dict(row, features={key: value for key, value in features.items()
                                                       if not key.startswith("_")})
        if len(row["parents"]) > 1:
            # 与仓库采集一致：合并提交不推进第一父历史，只把父状态交给后续提交。
            if remaining[row["id"]]:
                states[row["id"]] = history
            continue
        history.advance(row)
        if remaining[row["id"]]:
            states[row["id"]] = history
    return selected


def _lines(patch):
    old = new = None
    for raw in patch.split("\n"):
        hunk = HUNK.match(raw)
        if hunk:
            old, new = int(hunk[1]), int(hunk[3])
        elif new is not None:
            if raw.startswith("+"):
                yield "head", new, raw[1:]
                new += 1
            elif raw.startswith("-"):
                yield "base", old, raw[1:]
                old += 1
            elif raw.startswith(" "):
                old += 1
                new += 1
            elif not raw.startswith("\\"):
                old = new = None


def _renames(repo, before, after):
    if before == after or before is None:
        return {}
    output = collect._run(repo, ['diff', '--name-status', '--find-renames', '-z', before, after]).stdout
    fields = iter(output.rstrip('\0').split('\0')) if output else iter(())
    result = {}
    for status in fields:
        path = next(fields)
        if status.startswith(('R', 'C')):
            destination = next(fields)
            if status.startswith('R'):
                result[path] = destination
    return result


def _hunks(patch):
    return [(int(hunk[1]), int(hunk[2] or '1'), int(hunk[4] or '1'))
            for line in patch.split('\n') if (hunk := HUNK.match(line))]


def _head_line(original_line, hunks):
    offset = 0
    for start, removed, added in hunks:
        first_changed = start if removed else start + 1
        if original_line < first_changed:
            break
        if original_line < first_changed + removed:
            return None
        offset += added - removed
    return original_line + offset


def _file_patch(repo, before, after, paths):
    common = ['--find-renames', '--no-ext-diff', '--no-textconv', '--unified=0']
    command = ['diff', *common, before, after] if before else ['diff-tree', '--root', '--no-commit-id', '-p', *common, after]
    return collect._run(repo, [*command, '--', *(f':(literal){path}' for path in paths)]).stdout


def _changes(repo, revision, head, snapshot_paths, *, languages=('java',), header_hint=None,
             header_state='no-source-hint'):
    sha = revision["id"]
    parent = revision["parents"][0] if revision["parents"] else None
    if len(revision["parents"]) > 1:
        return [], [{"reason": "merge-commit"}]
    files = revision["files"]
    if len(files) > MAX_CHANGED_FILES:
        raise BaselineError("PR_SOURCE_TOO_LARGE", "单个提交改动文件数超出试用上限")
    result, skipped, size = [], [], 0
    renamed = _renames(repo, parent, sha)
    previous_paths = {target: source for source, target in renamed.items()}
    head_paths = _renames(repo, sha, head)
    for file in files:
        path = file["path"]
        if path in renamed:
            continue
        previous = previous_paths.get(path, path)
        reason = None
        language = language_for_path(path, hint=header_hint)
        if language not in languages:
            if Path(path).suffix.lower() in ('.h', '.hh', '.hpp', '.hxx'):
                reason = ('header-language-ambiguous' if header_state == 'ambiguous-source-extensions'
                          else 'header-language-unknown')
            else:
                reason = "unsupported-language"
        elif not _is_source_path(path) or _generated_path(path):
            reason = "generated-or-skipped-path"
        elif file["binary"]:
            reason = "binary"
        if reason:
            skipped.append({"path": path, "reason": reason})
            continue
        patch = _file_patch(repo, parent, sha, dict.fromkeys((previous, path)))
        size += len(patch.encode("utf-8"))
        if size > MAX_PATCH_BYTES:
            raise BaselineError("PR_SOURCE_TOO_LARGE", "单个提交文本改动超出试用上限")
        lines = list(_lines(patch))
        # 零上下文补丁与 `git log --numstat` 的默认 diff 算法对相邻改动可能给出不同行数，
        # 不能用两者相等判断完整性；这里只确认预期改动确实读到了内容。
        if previous == path and (file["added"] or file["deleted"]) and not lines:
            raise BaselineError("PR_SOURCE_UNAVAILABLE", "Git 文件差异为空，无法读取固定改动")
        target = head_paths.get(path, path)
        visible = target in snapshot_paths
        target_hunks = _hunks(_file_patch(repo, sha, head, dict.fromkeys((path, target)))) if visible and sha != head else []
        for side, number, code in lines:
            mapped = _head_line(number, target_hunks) if side == 'head' and visible else None
            source_path = path if side == 'head' else previous
            row = {'path': source_path, 'side': side, 'line': number, 'text': code,
                   'revision': sha if side == 'head' else parent, 'headLine': mapped}
            if mapped is not None and target != path:
                row['headPath'] = target
            elif mapped is None and side == 'head':
                row['mappingReason'] = 'rewritten' if visible else 'absent-from-snapshot'
            result.append(row)
    return result, skipped


def read_pr_features(repo, snapshot, *, schema=collect.SCHEMA_NAME):
    head = _sha(snapshot.get("headSha"))
    if not snapshot.get("commitsComplete"):
        raise BaselineError("PR_SOURCE_UNAVAILABLE", "PR 提交列表不完整，请刷新后重试")
    wanted = list(dict.fromkeys(_sha(row.get("sha")) for row in snapshot["commits"]))
    if not wanted:
        raise BaselineError("PR_SOURCE_UNAVAILABLE", "PR 没有固定提交可分析")
    selected = _features(repo, head, set(wanted), schema=schema)
    if selected.keys() != set(wanted):
        raise BaselineError("CONTEXT_MISMATCH", "PR 提交不属于固定 head 的历史")
    return [selected[sha] for sha in wanted]


def read_trial_commits(repo, snapshot, *, languages, schema=collect.REXP_DECAY_SCHEMA,
                       header_hint=None, header_state=None):
    head = _sha(snapshot.get('headSha'))
    if len(snapshot['commits']) > MAX_COMMITS:
        raise BaselineError('PR_SOURCE_TOO_LARGE', 'PR 提交数超出试用上限（30）')
    snapshot_paths = {file['path'] for file in snapshot['files']}
    rows = read_pr_features(repo, snapshot, schema=schema)
    if header_state is None:
        paths = [file['path'] for row in rows for file in row['files']]
        paths.extend(snapshot_paths)
        inferred, header_state = header_language_hint(paths, languages)
        if header_hint is None:
            header_hint = inferred
    for row in rows:
        sha = row['id']
        lines, skipped = _changes(repo, row, head, snapshot_paths, languages=languages,
                                  header_hint=header_hint, header_state=header_state)
        message = collect._run(repo, ["show", "-s", "--format=%B", sha]).stdout.rstrip("\n")
        yield dict(row, message=message, lines=lines, skipped=skipped)


def read_java_commits(repo, snapshot):
    return read_trial_commits(repo, snapshot, languages=('java',))


def _bounded_commit_text(repo, revision):
    """按训练侧 diff-bound-v1 规则生成一个固定提交的有界 diff 文本。"""
    sha = revision["id"]
    parent = revision["parents"][0] if revision["parents"] else None
    common = ['--no-renames', '--no-ext-diff', '--no-textconv', '--unified=0']
    command = ['diff', *common, parent, sha] if parent else [
        'diff-tree', '--root', '--no-commit-id', '-p', *common, sha]
    patch = collect._run(repo, command).stdout
    diff, truncated, skipped = collect._bound_patch(patch.splitlines())
    return diff, truncated, skipped


def read_semantic_commits(repo, snapshot):
    """固定 PR 的语义输入：v2 专家特征 + 与训练一致的标题与有界 diff。"""
    rows = read_pr_features(repo, snapshot, schema=collect.SCHEMA_NAME)
    for row in rows:
        subject = row.get("subject") or ""
        if len(row.get("parents") or ()) > 1:
            yield dict(row, subject=subject, text="", textAvailable=False,
                       truncated=False, skippedFiles=[], scoreReason="合并提交未进入语义评分范围")
            continue
        diff, truncated, skipped = _bounded_commit_text(repo, row)
        text = f"{subject}\n{diff}"
        yield dict(row, subject=subject, text=text, textAvailable=bool(diff.strip()),
                   truncated=truncated, skippedFiles=skipped)
