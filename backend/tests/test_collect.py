"""仓库采集（repository-collection）的行为测试。

用临时 git 仓库验证：提交遍历与排除、Kamei 指标口径、简化 SZZ 标签、二进制改动、
窗口上限，以及登记出的描述文件带上采集证据。
"""

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone

import pytest

from jit_baseline import datasets, errors
from jit_baseline.collect import cohort, collect, collect_repository
from jit_baseline.data import parse_source

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="系统缺少 git 命令")

LINES = "\n".join(f"line {index}" for index in range(100)) + "\n"


def _git(repo, *args, env=None):
    completed = subprocess.run(["git", "-C", str(repo), *args], check=True,
                               capture_output=True, text=True, env=env)
    return completed.stdout.strip()


def _make_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "author@example.com")
    _git(path, "config", "user.name", "Author")
    return path


def _commit(repo, subject, files, moment):
    for name, content in files.items():
        target = repo / name
        if content is None:
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    env = dict(os.environ, GIT_AUTHOR_DATE=moment, GIT_COMMITTER_DATE=moment)
    _git(repo, "commit", "-q", "-m", subject, env=env)
    return _git(repo, "rev-parse", "HEAD")


def _merge(repo, branch, moment):
    env = dict(os.environ, GIT_AUTHOR_DATE=moment, GIT_COMMITTER_DATE=moment)
    _git(repo, "merge", "--no-ff", "-q", "-m", f"merge {branch}", branch, env=env)


def test_collect_computes_declared_metrics(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    first = _commit(repo, "add module", {"pkg/a.py": LINES}, "2024-01-01T00:00:00+00:00")
    second = _commit(repo, "fix: correct first line", {"pkg/a.py": "line 0 fixed\n" + LINES.split("\n", 1)[1]},
                     "2024-01-02T00:00:00+00:00")
    _commit(repo, "add docs", {"README.md": "docs\n"}, "2024-01-03T00:00:00+00:00")

    collected = collect(repo, since="2024-01-01", until="2024-01-05")
    by_id = {record["id"]: record for record in collected["records"]}

    introduced = by_id[first]["metrics"]
    assert introduced["nf"] == 1 and introduced["la"] == 100 and introduced["ld"] == 0
    assert introduced["lt"] == 0 and introduced["ns"] == 1 and introduced["nd"] == 1
    assert introduced["entropy"] == 0 and introduced["nuc"] == 0

    modified = by_id[second]["metrics"]
    assert modified["la"] == 1 and modified["ld"] == 1 and modified["lt"] == 100
    assert modified["nuc"] == 1 and modified["ndev"] == 1 and modified["exp"] == 1


def test_collect_records_earliest_root_commit(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    first = _commit(repo, "add module", {"pkg/a.py": LINES}, "2024-01-01T00:00:00+00:00")
    _commit(repo, "add helper", {"pkg/b.py": "helper\n"}, "2024-01-02T00:00:00+00:00")

    collected = collect(repo, since="2024-01-01", until="2024-01-05")
    repository = collected["collection"]["repository"]

    assert repository["firstCommitSha"] == first
    assert repository["firstCommitEpoch"] == int(
        datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp())
    assert repository["firstCommitTime"] == "2024-01-01T00:00:00Z"


def test_collect_v3_uses_decay_rexp_without_changing_v2(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add module", {"pkg/a.py": "value = 1\n"},
            "2024-01-01T00:00:00+00:00")
    second = _commit(repo, "fix: adjust", {"pkg/a.py": "value = 2\n"},
                     "2025-01-01T00:00:00+00:00")

    v2 = collect(repo, since="2024-01-01", until="2025-01-10", szz="simple")
    v3 = collect(repo, since="2024-01-01", until="2025-01-10", szz="simple",
                 schema="kamei14-git-v3")
    v2_record = next(record for record in v2["records"] if record["id"] == second)
    v3_record = next(record for record in v3["records"] if record["id"] == second)

    # The prior commit is outside v2's 90-day window but still contributes
    # one year's decayed weight under v3.
    assert v2_record["metrics"]["rexp"] == 0
    assert v3_record["metrics"]["rexp"] == pytest.approx(
        1.0 / (1.0 + 366.0 / 365.25), rel=1e-12)
    assert v3["collection"]["featureSchema"]["name"] == "kamei14-git-v3"
    assert v3["collection"]["featureSchema"]["decayYearDays"] == 365.25
    assert v3["collection"]["counts"]["negativeAuthorAgeCommits"] == 0


def test_collect_records_mixed_language_metadata_and_header_hint(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add source", {"include/a.h": "int a;\n", "src/a.go": "package a\n"},
            "2024-01-01T00:00:00+00:00")
    collected = collect(repo, since="2024-01-01", until="2024-01-05",
                        szz="simple", language_hint="c")
    record = collected["records"][0]
    assert record["commitLanguages"] == ["c", "go"]
    assert record["languageByPath"]["include/a.h"] == "c"
    assert record["mixedLanguage"] is True
    assert collected["collection"]["languages"]["commitLanguageCounts"] == {"c": 1, "go": 1}


def test_szz_labels_the_previous_modification(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    first = _commit(repo, "add module", {"pkg/a.py": LINES}, "2024-01-01T00:00:00+00:00")
    _commit(repo, "bugfix: adjust first line", {"pkg/a.py": "line 0 fixed\n" + LINES.split("\n", 1)[1]},
            "2024-01-02T00:00:00+00:00")

    collected = collect(repo, since="2024-01-01", until="2024-01-05")
    by_id = {record["id"]: record for record in collected["records"]}

    assert by_id[first]["label"] == 1
    assert by_id[first]["labelRule"]
    assert by_id[first]["labelNote"] is None
    assert collected["labeled"] == 1 and collected["fixCommits"] == 1


def test_merge_commit_is_excluded(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add module", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "add feature", {"b.py": "b\n"}, "2024-01-02T00:00:00+00:00")
    _git(repo, "checkout", "-q", "main")
    _merge(repo, "feature", "2024-01-03T00:00:00+00:00")

    collected = collect(repo, since="2024-01-01", until="2024-01-05")

    assert [record["subject"] for record in collected["records"]] == ["add module", "add feature"]
    assert collected["excluded"]["merges"] == 1


def test_binary_change_counts_no_lines(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add assets", {"logo.bin": b"\x00\x01\x02"}, "2024-01-01T00:00:00+00:00")

    collected = collect(repo, since="2024-01-01", until="2024-01-05")

    metrics = collected["records"][0]["metrics"]
    assert metrics["nf"] == 1 and metrics["la"] == 0 and metrics["ld"] == 0
    assert collected["collection"]["counts"]["binaryFiles"] == 1


def test_window_limit_is_rejected(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "one", {"a.py": "1\n"}, "2024-01-01T00:00:00+00:00")
    _commit(repo, "two", {"b.py": "2\n"}, "2024-01-02T00:00:00+00:00")

    with pytest.raises(errors.BaselineError) as raised:
        collect(repo, since="2024-01-01", until="2024-01-05", limit=1)
    assert raised.value.code == "DATASET_INVALID"


def test_collect_registers_manifest_with_evidence(tmp_path):
    from jit_baseline.catalog_storage import CatalogStorage

    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add module", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    second = _commit(repo, "fix: adjust", {"a.py": "b\n"}, "2024-01-02T00:00:00+00:00")
    registry = tmp_path / "datasets"
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()

    result = collect_repository(repo, since="2024-01-01", until="2024-01-05",
                                output=tmp_path / "repo.csv", dataset="demo",
                                register=True, root=registry, storage=storage)

    manifest_path = result["dataset"]["path"]
    manifest = json.loads(open(manifest_path, encoding="utf-8").read())
    datasets.validate_manifest(manifest)
    assert manifest["schemaName"] == "kamei14-git-v2"
    assert manifest["dataset"] == "demo"
    assert manifest["collection"]["kind"] == "git-repository"
    assert manifest["collection"]["window"]["since"] == "2024-01-01"
    assert manifest["collection"]["counts"]["records"] == 2
    assert manifest["revision"] == second
    assert len(manifest["fields"]) == 14
    assert manifest["quality"]["includedRows"] == 2
    assert result["dataset"]["created"] is True
    assert storage.dataset(manifest["version"]) is not None


def _clear_proxy_env(monkeypatch):
    from jit_baseline import collect as module
    for name in module.PROXY_ENV:
        monkeypatch.delenv(name, raising=False)
    return module


def test_proxy_prefers_explicit_environment(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    monkeypatch.setenv("JIT_GIT_PROXY", "127.0.0.1:7890")
    monkeypatch.setattr(module, "windows_proxy", lambda: "http://system.example:9000")

    assert module.proxy_url() == "http://127.0.0.1:7890"


def test_proxy_falls_back_to_environment_then_system(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("https_proxy", "proxy.example:8080")
    monkeypatch.setattr(module, "windows_proxy", lambda: "http://system.example:9000")

    assert module.proxy_url() == "http://proxy.example:8080"

    monkeypatch.delenv("https_proxy")
    assert module.proxy_url() == "http://system.example:9000"


def test_proxy_server_variants():
    from jit_baseline import collect as module

    assert module._proxy_from_server("http=10.0.0.1:80;https=10.0.0.2:443") == "http://10.0.0.2:443"
    assert module._proxy_from_server("10.0.0.1:7890") == "http://10.0.0.1:7890"
    assert module._proxy_from_server("") is None
    assert module.normalize_proxy("   ") is None


def test_command_carries_proxy_and_stall_limits(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("JIT_GIT_PROXY", "127.0.0.1:7890")

    command = module._command("C:/repo", ["clone", "url", "target"])

    assert "http.proxy=http://127.0.0.1:7890" in command
    assert "http.lowSpeedLimit=1024" in command and "http.lowSpeedTime=60" in command
    assert command[-3:] == ["clone", "url", "target"]


def test_command_without_proxy_keeps_options(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setattr(module, "windows_proxy", lambda: None)

    command = module._command("C:/repo", ["version"])

    assert not any(part.startswith("http.proxy=") for part in command)
    assert command[:4] == ["git", "--no-pager", "-c", "core.quotepath=false"]


def test_command_uses_openssl_tls_backend_on_windows(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setattr(module.os, "name", "nt")
    monkeypatch.setattr(module, "windows_proxy", lambda: None)

    command = module._command("C:/repo", ["version"])

    assert "http.sslBackend=openssl" in command


def test_command_keeps_default_tls_backend_off_windows(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setattr(module.os, "name", "posix")
    monkeypatch.setattr(module, "windows_proxy", lambda: None)

    command = module._command("C:/repo", ["version"])

    assert not any(part.startswith("http.sslBackend=") for part in command)


def test_stall_seconds_defaults_and_overrides(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.delenv(module.STALL_ENV, raising=False)
    assert module.stall_seconds() == 60

    monkeypatch.setenv(module.STALL_ENV, "120")
    assert module.stall_seconds() == 120

    monkeypatch.setenv(module.STALL_ENV, "0")
    assert module.stall_seconds() == 0

    monkeypatch.setenv(module.STALL_ENV, "   ")
    assert module.stall_seconds() == 60

    monkeypatch.setenv(module.STALL_ENV, "early")
    assert module.stall_seconds() == 60

    monkeypatch.setenv(module.STALL_ENV, "-5")
    assert module.stall_seconds() == 60


def test_command_drops_stall_limits_when_disabled(monkeypatch):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setattr(module, "windows_proxy", lambda: None)
    monkeypatch.setenv(module.STALL_ENV, "0")

    command = module._command("C:/repo", ["clone", "url", "target"])

    assert not any(part.startswith("http.lowSpeed") for part in command)


class _Result:
    def __init__(self, returncode, stderr=""):
        self.returncode = returncode
        self.stderr = stderr


def test_clone_falls_back_to_direct_when_proxy_fails(monkeypatch, tmp_path):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("JIT_GIT_PROXY", "127.0.0.1:7890")
    monkeypatch.setattr(module, "windows_proxy", lambda: None)

    calls = []

    def fake_run(cwd, args, check=True, use_proxy=True):
        calls.append(use_proxy)
        if len(calls) == 1:
            return _Result(128, "fatal: unable to access 'url': Failed to connect")
        return _Result(0)

    monkeypatch.setattr(module, "_run", fake_run)

    assert module._clone_bare("https://example.com/repo.git", tmp_path / "repository.git") == "direct"
    assert calls == [True, False]


def test_clone_skips_proxy_attempt_without_proxy(monkeypatch, tmp_path):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setattr(module, "windows_proxy", lambda: None)

    calls = []

    def fake_run(cwd, args, check=True, use_proxy=True):
        calls.append(use_proxy)
        return _Result(0)

    monkeypatch.setattr(module, "_run", fake_run)

    assert module._clone_bare("https://example.com/repo.git", tmp_path / "repository.git") == "direct"
    assert calls == [False]


def test_clone_reports_both_channels(monkeypatch, tmp_path):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("JIT_GIT_PROXY", "127.0.0.1:7890")
    monkeypatch.setattr(module, "windows_proxy", lambda: None)

    def fake_run(cwd, args, check=True, use_proxy=True):
        if use_proxy:
            return _Result(128, "fatal: unable to access 'url': Failed to connect")
        return _Result(128, "fatal: repository 'https://example.com/repo.git/' not found")

    monkeypatch.setattr(module, "_run", fake_run)

    with pytest.raises(errors.BaselineError) as caught:
        module._clone_bare("https://example.com/repo.git", tmp_path / "repository.git")

    message = str(caught.value)
    assert caught.value.code == "REPOSITORY_UNAVAILABLE"
    assert "代理：fatal: unable to access 'url': Failed to connect" in message
    assert "直连：fatal: repository 'https://example.com/repo.git/' not found" in message
    assert "JIT_GIT_PROXY" not in message


def test_retryable_classifies_clone_failures(monkeypatch):
    module = _clear_proxy_env(monkeypatch)

    assert module._retryable(_Result(128, "fatal: unable to access 'url': Failed to connect")) is True
    assert module._retryable(_Result(128, "The requested URL returned error: 404")) is False
    assert module._retryable(_Result(128, "fatal: Authentication failed for 'url'")) is False


def test_clone_stops_without_fallback_when_repository_missing(monkeypatch, tmp_path):
    module = _clear_proxy_env(monkeypatch)
    monkeypatch.setenv("JIT_GIT_PROXY", "127.0.0.1:7890")
    monkeypatch.setattr(module, "windows_proxy", lambda: None)

    calls = []

    def fake_run(cwd, args, check=True, use_proxy=True):
        calls.append(use_proxy)
        return _Result(128, "fatal: repository 'https://example.com/missing.git/' not found")

    monkeypatch.setattr(module, "_run", fake_run)

    with pytest.raises(errors.BaselineError) as caught:
        module._clone_bare("https://example.com/missing.git", tmp_path / "repository.git")

    assert calls == [True]
    assert caught.value.code == "REPOSITORY_UNAVAILABLE"
    assert "代理：fatal: repository" in str(caught.value)
    assert "直连：" not in str(caught.value)


def test_text_sidecar_is_deterministic_and_bounded(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    long_file = "\n".join(f"line {index}" for index in range(200)) + "\n"
    _commit(repo, "feat: add long file", {"pkg/a.py": long_file}, "2024-01-01T10:00:00+0000")
    _commit(repo, "fix: repair and add binary",
            {"pkg/a.py": long_file.replace("line 1\n", "line one\n"),
             "pkg/blob.bin": b"\x00\x01\x02"}, "2024-01-02T10:00:00+0000")
    first = collect(repo, since="2023-01-01", until="2025-01-01", with_text=True)
    second = collect(repo, since="2023-01-01", until="2025-01-01", with_text=True)
    assert first["text"]["bytes"] == second["text"]["bytes"]
    assert first["text"]["rule"] == "diff-bound-v1"
    entries = first["text"]["records"]
    assert [entry["commit_id"] for entry in entries] == [record["id"] for record in first["records"]]
    assert any(entry["diff"] for entry in entries)
    assert any(entry["truncated"] for entry in entries)
    assert any(entry["skippedFiles"] for entry in entries)


def test_bound_patch_keeps_excerpt_when_first_file_exceeds_budget():
    """首个文件 80 行仍超过 8KB 时保留配额内前缀，不清空整个提交。"""
    from jit_baseline.ml import collect as collect_module

    long_line = "public void method() { // " + "x" * 220
    lines = ["diff --git a/src/Big.java b/src/Big.java", "--- a/src/Big.java",
             "+++ b/src/Big.java", "@@ -1,0 +1,100 @@"]
    lines.extend("+" + long_line for _ in range(100))
    diff, truncated, skipped = collect_module._bound_patch(lines)
    assert diff
    assert truncated is True
    assert skipped == []
    assert len(diff.encode("utf-8")) <= collect_module.TEXT_MAX_BYTES_PER_COMMIT

    chinese = "中文注释" * 200
    lines = ["diff --git a/src/Big.java b/src/Big.java", "--- a/src/Big.java",
             "+++ b/src/Big.java", "@@ -1,0 +1,100 @@"]
    lines.extend("+" + chinese for _ in range(100))
    diff, truncated, _ = collect_module._bound_patch(lines)
    diff.encode("utf-8").decode("utf-8")
    assert diff
    assert truncated is True
    assert len(diff.encode("utf-8")) <= collect_module.TEXT_MAX_BYTES_PER_COMMIT


def test_bound_patch_counts_skipped_files_at_exact_byte_limit(monkeypatch):
    from jit_baseline.ml import collect as collect_module

    first = ["diff --git a/a b/a", "+中文"]
    expected = "\n".join(first)
    monkeypatch.setattr(collect_module, "TEXT_MAX_BYTES_PER_COMMIT", len(expected.encode("utf-8")))
    lines = first + ["diff --git a/b b/b", "+b", "diff --git a/c b/c", "Binary files a/c and b/c differ"]
    assert collect_module._bound_patch(lines) == (expected, True, ["b", "c"])


def test_collect_repository_writes_text_sidecar_and_registers_it(tmp_path):
    import hashlib
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "fix: repair", {"a.py": "x\n"}, "2024-01-01T10:00:00+0000")
    _commit(repo, "feat: add", {"a.py": "x\ny\n"}, "2024-01-02T10:00:00+0000")
    output = tmp_path / "out" / "repo.csv"
    root = tmp_path / "registry"
    result = collect_repository(repo, since="2023-01-01", until="2025-01-01",
                                output=output, dataset="repo-text", register=True,
                                root=root, with_text=True)
    text_path = output.with_name(output.stem + ".text.jsonl")
    assert text_path.is_file()
    assert result["text"]["rule"] == "diff-bound-v1"
    assert result["text"]["records"] == result["records"]
    assert result["text"]["sha256"] == hashlib.sha256(text_path.read_bytes()).hexdigest()
    manifests = list(root.rglob("*.json"))
    assert len(manifests) == 1
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["text"]["sha256"] == result["text"]["sha256"]
    assert manifest["text"]["path"].endswith(".text.jsonl")


def test_parallel_branches_use_their_own_parent_history(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "base", {"a.py": LINES}, "2024-01-01T00:00:00+00:00")
    _git(repo, "checkout", "-q", "-b", "feature")
    feature = _commit(repo, "feature shrink", {"a.py": "line 0\n"}, "2024-01-03T00:00:00+00:00")
    _git(repo, "checkout", "-q", "main")
    main = _commit(repo, "main grow", {"a.py": LINES + "extra\n"}, "2024-01-02T00:00:00+00:00")

    feature_metrics = {record["id"]: record["metrics"]
                       for record in collect(repo, branch="feature",
                                             since="2024-01-01", until="2024-01-05")["records"]}
    main_metrics = {record["id"]: record["metrics"]
                    for record in collect(repo, branch="main",
                                          since="2024-01-01", until="2024-01-05")["records"]}

    assert feature_metrics[feature]["lt"] == 100
    assert main_metrics[main]["lt"] == 100


def test_merge_uses_first_parent_history_and_discloses_limit(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "base", {"a.py": LINES}, "2024-01-01T00:00:00+00:00")
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature add", {"b.py": "b\n"}, "2024-01-02T00:00:00+00:00")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "main grow", {"a.py": LINES + "extra\n"}, "2024-01-03T00:00:00+00:00")
    _merge(repo, "feature", "2024-01-04T00:00:00+00:00")
    after = _commit(repo, "post merge", {"a.py": LINES + "extra2\n"}, "2024-01-05T00:00:00+00:00")

    collected = collect(repo, branch="main", since="2024-01-01", until="2024-01-06")
    metrics = {record["id"]: record["metrics"] for record in collected["records"]}

    assert metrics[after]["lt"] == 101
    assert any("合并提交" in item for item in collected["collection"]["limitations"])


def test_negative_file_age_is_clamped_and_counted(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add module", {"a.py": LINES}, "2024-01-02T00:00:00+00:00")
    rewritten = _commit(repo, "rewritten date", {"a.py": "line 0 fixed\n" + LINES.split("\n", 1)[1]},
                        "2024-01-01T00:00:00+00:00")

    collected = collect(repo, since="2024-01-01", until="2024-01-05")
    by_id = {record["id"]: record for record in collected["records"]}

    assert by_id[rewritten]["metrics"]["age"] == 0.0
    assert collected["collection"]["counts"]["negativeFileAgeFiles"] == 1
    records, _ = parse_source(collected["csv"], "kamei14-git-v2",
                              cohort("2024-01-01", "2024-01-05"))
    assert {record["id"] for record in records} == set(by_id)


def test_repository_cache_reuses_clone_and_fetches_new_commits(tmp_path, monkeypatch):
    from jit_baseline import collect as module
    repo = _make_repo(tmp_path / "source")
    first = _commit(repo, "one", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    monkeypatch.setenv(module.CACHE_DIR_ENV, str(tmp_path / "cache"))
    monkeypatch.setenv(module.CACHE_TTL_ENV, "0")

    with module._cache_lease(repo, "main") as first_lease:
        assert first_lease["hit"] is False
        with module._cache_lease(repo, "main") as second_lease:
            assert second_lease["hit"] is True
            assert second_lease["path"] == first_lease["path"]
        assert module._run(first_lease["path"], ["rev-parse", "main"], check=False).stdout.strip() == first

    second = _commit(repo, "two", {"b.py": "b\n"}, "2024-01-02T00:00:00+00:00")
    with module._cache_lease(repo, "main") as refreshed:
        assert module._run(refreshed["path"], ["rev-parse", "main"], check=False).stdout.strip() == second


def test_repository_cache_rebuilds_corrupted_clone(tmp_path, monkeypatch):
    from jit_baseline import collect as module
    repo = _make_repo(tmp_path / "source")
    _commit(repo, "one", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    monkeypatch.setenv(module.CACHE_DIR_ENV, str(tmp_path / "cache"))

    with module._cache_lease(repo, "main") as first:
        (first["path"] / "HEAD").unlink()
    with module._cache_lease(repo, "main") as rebuilt:
        assert rebuilt["hit"] is False
        assert module._run(rebuilt["path"], ["rev-parse", "main"], check=False).returncode == 0


def test_repository_cache_eviction_skips_leased_clone(tmp_path, monkeypatch):
    from jit_baseline import collect as module
    first_repo = _make_repo(tmp_path / "first")
    _commit(first_repo, "one", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    second_repo = _make_repo(tmp_path / "second")
    _commit(second_repo, "one", {"b.py": "b\n"}, "2024-01-01T00:00:00+00:00")
    cache = tmp_path / "cache"
    monkeypatch.setenv(module.CACHE_DIR_ENV, str(cache))
    monkeypatch.setenv(module.CACHE_LIMIT_ENV, "1")

    with module._cache_lease(first_repo, "main") as first:
        with module._cache_lease(second_repo, "main") as second:
            pass
        for lease in (first, second):
            (lease["path"] / "blob.bin").write_bytes(b"x" * 700_000)
        module._cache_evict(cache)
        assert first["path"].exists()
        assert not second["path"].exists()


def test_local_repository_is_not_written_to_cache(tmp_path, monkeypatch):
    from jit_baseline import collect as module
    repo = _make_repo(tmp_path / "source")
    _commit(repo, "one", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    cache = tmp_path / "cache"
    monkeypatch.setenv(module.CACHE_DIR_ENV, str(cache))

    collect_repository(repo, since="2024-01-01", until="2024-01-05")

    assert not cache.exists() or not list(cache.glob("*.git"))


def test_repository_cache_rejects_missing_branch_without_other_source(tmp_path, monkeypatch):
    from jit_baseline import collect as module
    repo = _make_repo(tmp_path / "source")
    _commit(repo, "one", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    monkeypatch.setenv(module.CACHE_DIR_ENV, str(tmp_path / "cache"))

    with pytest.raises(errors.BaselineError) as raised:
        with module._cache_lease(repo, "missing"):
            pass

    assert raised.value.code == "REPOSITORY_UNAVAILABLE"
    message = str(raised.value)
    assert "分支 missing 不存在" in message
    assert "可用分支" in message
    assert "main" in message


def test_recent_unobserved_commit_is_immature(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "add module", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")

    collected = collect(repo, since="2024-01-01", until="2024-01-02")
    record = collected["records"][0]

    assert record["label"] == 0
    assert record["labelStatus"] == "immature"
    assert collected["collection"]["label"]["statusCounts"] == {
        "positive": 0, "unobserved": 0, "immature": 1,
    }


def test_collect_repository_does_not_overwrite_existing_output(tmp_path):
    repo = _make_repo(tmp_path / "repo")
    _commit(repo, "one", {"a.py": "a\n"}, "2024-01-01T00:00:00+00:00")
    output = tmp_path / "repo.csv"
    collect_repository(repo, since="2024-01-01", until="2024-01-05", output=output)
    original = output.read_bytes()

    _commit(repo, "two", {"b.py": "b\n"}, "2024-01-02T00:00:00+00:00")
    with pytest.raises(errors.BaselineError) as raised:
        collect_repository(repo, since="2024-01-01", until="2024-01-05", output=output)

    assert raised.value.code == "DATASET_EXISTS"
    assert output.read_bytes() == original
