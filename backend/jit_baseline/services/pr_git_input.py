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
from ..research.line_candidates import _generated_path
from ..research.line_dataset import _is_source_path
from .pr_review import github_source

SHA = re.compile(r"[0-9a-f]{40}")
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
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


def _features(repo, head, wanted):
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
            features = history.features(row, schema=collect.REXP_DECAY_SCHEMA)
            features["entropy"] /= math.log(2)
            selected[row["id"]] = dict(row, features={key: value for key, value in features.items()
                                                       if not key.startswith("_")})
        history.advance(row)
        if remaining[row["id"]]:
            states[row["id"]] = history
    return selected


def _lines(patch):
    old = new = None
    for raw in patch.split("\n"):
        hunk = HUNK.match(raw)
        if hunk:
            old, new = map(int, hunk.groups())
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


def _same_blob(repo, original, head, path):
    if original == head:
        return True
    ids = [collect._run(repo, ["rev-parse", "--verify", f"{commit}:{path}"], check=False)
           for commit in (original, head)]
    return all(result.returncode == 0 for result in ids) and ids[0].stdout == ids[1].stdout


def _changes(repo, revision, head, snapshot_paths):
    sha = revision["id"]
    parent = revision["parents"][0] if revision["parents"] else None
    if len(revision["parents"]) > 1:
        return [], [{"reason": "merge-commit"}]
    files = revision["files"]
    if len(files) > MAX_CHANGED_FILES:
        raise BaselineError("PR_SOURCE_TOO_LARGE", "单个提交改动文件数超出试用上限")
    result, skipped, size = [], [], 0
    for file in files:
        path = file["path"]
        reason = None
        if not path.lower().endswith(".java"):
            reason = "unsupported-language"
        elif not _is_source_path(path) or _generated_path(path):
            reason = "generated-or-skipped-path"
        elif file["binary"]:
            reason = "binary"
        if reason:
            skipped.append({"path": path, "reason": reason})
            continue
        args = ["diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--unified=0", parent, sha] if parent else [
            "diff-tree", "--root", "--no-commit-id", "-p", "--no-renames", "--no-ext-diff", "--unified=0", sha]
        patch = collect._run(repo, [*args, "--", f":(literal){path}"]).stdout
        size += len(patch.encode("utf-8"))
        if size > MAX_PATCH_BYTES:
            raise BaselineError("PR_SOURCE_TOO_LARGE", "单个提交文本改动超出试用上限")
        lines = list(_lines(patch))
        additions = sum(side == "head" for side, _, _ in lines)
        if additions != file["added"] or len(lines) - additions != file["deleted"]:
            raise BaselineError("PR_SOURCE_UNAVAILABLE", "Git 文件差异与变更总数不一致")
        same = path in snapshot_paths and _same_blob(repo, sha, head, path)
        result.extend({"path": path, "side": side, "line": line, "text": text,
                       "revision": sha if side == "head" else parent,
                       "headLine": line if side == "head" and same else None}
                      for side, line, text in lines)
    return result, skipped


def read_java_commits(repo, snapshot):
    head = _sha(snapshot.get("headSha"))
    if not snapshot.get("commitsComplete"):
        raise BaselineError("PR_SOURCE_UNAVAILABLE", "PR 提交列表不完整，请刷新后重试")
    wanted = list(dict.fromkeys(_sha(row.get("sha")) for row in snapshot["commits"]))
    if not wanted or len(wanted) > MAX_COMMITS:
        raise BaselineError("PR_SOURCE_TOO_LARGE", "PR 提交数超出 JITLine 试用上限（30）")
    selected = _features(repo, head, set(wanted))
    if selected.keys() != set(wanted):
        raise BaselineError("CONTEXT_MISMATCH", "PR 提交不属于固定 head 的历史")
    snapshot_paths = {file["path"] for file in snapshot["files"]}
    for sha in wanted:
        row = selected[sha]
        lines, skipped = _changes(repo, row, head, snapshot_paths)
        message = collect._run(repo, ["show", "-s", "--format=%B", sha]).stdout.rstrip("\n")
        yield dict(row, message=message, lines=lines, skipped=skipped)
