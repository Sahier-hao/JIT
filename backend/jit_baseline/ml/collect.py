"""从 Git 仓库采集提交，计算 Kamei 14 维特征并生成 SZZ 标签（RCL-01..RCL-06）。

默认使用行级 SZZ（szz-line-v1）：修复提交按关键词与 issue 引用识别，删除/修改行用
git blame 回溯到引入提交并保留原始行号；`szz="simple"` 保留文件级兼容规则。只读仓库：
本地路径不修改，远程来源克隆到临时目录采集后删除。产物是与 `kamei14-git-v1` 对齐的 CSV
与数据集描述文件，复用 `store.register` / `store.import_dataset` 进入既有登记、入库与训练链路。
"""
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlparse

from ..errors import BaselineError
from ..multilang_languages import language_summary
from ..schemas import resolve
from . import admission
from . import defect_types as defect_type_rules
from .szz import SZZ_FULL_LIMITATIONS, SZZ_FULL_RULE, SZZ_LINE_LIMITATIONS, SZZ_LINE_RULE, build_resolver, commit_bodies
from .szz import label_repository as label_repository_lines

SCHEMA_NAME = "kamei14-git-v2"
REXP_DECAY_SCHEMA = "kamei14-git-v3"
SUPPORTED_SCHEMAS = (SCHEMA_NAME, REXP_DECAY_SCHEMA)
LEGACY_SCHEMA_NAME = "kamei14-git-v1"
SZZ_RULE = "szz-simple-v1"
SZZ_PATTERN = r"(?i)\b(fix(?:es|ed)?|hotfix|bug(?:fix)?|defect|issue)\b"
RECENT_DAYS = 90
REXP_DECAY_YEAR_DAYS = 365.25
REXP_RULES = {
    SCHEMA_NAME: "同一作者在父链历史上最近 90 天内的提交数",
    REXP_DECAY_SCHEMA: "同一作者父链历史提交的 1/(1+ageDays/365.25) 累加",
}
MAX_COMMITS = 50000
TEXT_RULE = "diff-bound-v1"
TEXT_MAX_LINES_PER_FILE = 80
TEXT_MAX_BYTES_PER_COMMIT = 8192
LIMITATIONS = (
    "特征为提交级聚合，与 Kamei 论文的文件级样本单位不同。",
    "标签由简化 SZZ 生成，未处理重命名、跨文件传播与 issue 关联，不是完整 SZZ。",
    "历史只沿第一父链推进；合并提交不进入记录，合并分支的变化不会汇入主线历史。",
)
MAX_EPOCH = 2_147_483_647
CACHE_DIR_ENV = "JIT_REPO_CACHE_DIR"
CACHE_LIMIT_ENV = "JIT_REPO_CACHE_LIMIT_MB"
CACHE_TTL_ENV = "JIT_REPO_CACHE_TTL_SECONDS"
CACHE_ENABLED_ENV = "JIT_REPO_CACHE"
DEFAULT_CACHE_LIMIT_MB = 4096
DEFAULT_CACHE_TTL = 900
_CACHE_LOCK = threading.RLock()
_CACHE_LEASES = {}
# git 自身不读 Windows 系统代理：浏览器能打开 GitHub 时克隆仍会直连并长时间卡住。
# 显式环境变量优先，其次系统代理设置；两者都没有时保持直连。
PROXY_ENV = ("JIT_GIT_PROXY", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")
# 传输速度持续低于该阈值即判定网络停滞，避免干等到 900 秒命令超时。
STALL_LIMIT = 1024
STALL_SECONDS = 60
# 秒数可覆盖：慢速但存活的链路把阈值放宽，设 0 关闭停滞判定。
STALL_ENV = "JIT_GIT_STALL_SECONDS"


def normalize_proxy(value):
    """把代理设置规范成 git 可用的 URL；空值返回 None。"""
    text = str(value or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = "http://" + text
    return text


def _proxy_from_server(server):
    """解析 WinINET 的 ProxyServer：可能是 host:port，也可能是 http=h:p;https=h:p。"""
    text = str(server or "").strip()
    if "=" in text:
        entries = {}
        for item in text.split(";"):
            name, _, value = item.partition("=")
            if value.strip():
                entries[name.strip().lower()] = value.strip()
        text = entries.get("https") or entries.get("http") or ""
    return normalize_proxy(text)


def windows_proxy():
    """读取当前用户 Windows 系统代理；未启用或非 Windows 返回 None。"""
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as key:
            enabled = winreg.QueryValueEx(key, "ProxyEnable")[0]
            server = winreg.QueryValueEx(key, "ProxyServer")[0]
    except (OSError, TypeError):
        return None
    return _proxy_from_server(server) if enabled else None


def proxy_url():
    """采集使用的代理地址：环境变量优先，其次 Windows 系统代理。"""
    for name in PROXY_ENV:
        value = normalize_proxy(os.environ.get(name))
        if value:
            return value
    return windows_proxy()


def stall_seconds():
    """停滞判定秒数：默认 `STALL_SECONDS`，可由环境变量覆盖，`0` 表示关闭判定。

    慢速但存活的链路（大仓库、限速出口）需要放宽或关掉，否则 60 秒就会被判停滞；
    取值非法时退回默认，不因为一个坏配置把采集变成无保护。
    """
    raw = os.environ.get(STALL_ENV)
    if raw is None or not str(raw).strip():
        return STALL_SECONDS
    try:
        value = int(str(raw).strip())
    except ValueError:
        return STALL_SECONDS
    return value if value >= 0 else STALL_SECONDS


def git_tls_args():
    """Windows 上优先使用 Git 自带的 OpenSSL TLS 后端。

    Schannel 在无用户证书凭据的采集进程里会报
    `AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS`，
    导致代理和直连都无法建立 HTTPS 连接；OpenSSL 后端不依赖该凭据。
    """
    if os.name == "nt":
        return ["-c", "http.sslBackend=openssl"]
    return []


def _command(cwd, args, use_proxy=True):
    """git 命令：附带代理与停滞阈值，确保克隆既走代理也不会无限等待。

    `use_proxy=False` 生成显式直连命令（不带 `http.proxy`），供代理失败后回退使用。
    """
    command = ["git", "--no-pager", "-c", "core.quotepath=false", *git_tls_args()]
    seconds = stall_seconds()
    if seconds:
        command += ["-c", f"http.lowSpeedLimit={STALL_LIMIT}",
                    "-c", f"http.lowSpeedTime={seconds}"]
    proxy = proxy_url() if use_proxy else None
    if proxy:
        command += ["-c", f"http.proxy={proxy}"]
    return command + ["-C", str(cwd)] + [str(arg) for arg in args]


def _run(cwd, args, check=True, use_proxy=True, timeout=900):
    command = _command(cwd, args, use_proxy=use_proxy)
    try:
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=timeout, check=False)
    except OSError as exc:
        raise BaselineError("REPOSITORY_UNAVAILABLE", "找不到 git 可执行文件") from exc
    except subprocess.TimeoutExpired as exc:
        raise BaselineError("REPOSITORY_UNAVAILABLE", "git 命令超时，请缩小范围") from exc
    if check and completed.returncode != 0:
        lines = [line for line in (completed.stderr or "").splitlines() if line.strip()]
        raise BaselineError("REPOSITORY_UNAVAILABLE",
                            f"git 命令失败：{lines[-1] if lines else completed.returncode}")
    return completed


def repository(path):
    """校验并返回仓库路径；不是 Git 仓库即失败，不退回其它来源。"""
    path = Path(path).resolve()
    if not path.is_dir():
        raise BaselineError("REPOSITORY_UNAVAILABLE", f"仓库路径不可用：{path}")
    result = _run(path, ["rev-parse", "--git-dir"], check=False)
    if result.returncode != 0:
        raise BaselineError("REPOSITORY_UNAVAILABLE", f"不是 Git 仓库：{path.name}")
    return path


def head(repo, branch="HEAD"):
    result = _run(repo, ["rev-parse", branch], check=False)
    if result.returncode != 0:
        raise BaselineError("REPOSITORY_UNAVAILABLE", _missing_revision_message(repo, branch))
    return result.stdout.strip()


def git_version():
    result = _run(Path.cwd(), ["version"], check=False)
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def parse_time(text):
    """把 `YYYY-MM-DD` 或 ISO 时间解析成 UTC epoch；无时区按 UTC。"""
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(text))
    except ValueError as exc:
        raise BaselineError("INPUT_INVALID", f"时间格式无效：{text}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp())


def _inside(epoch, start, end):
    return (start is None or epoch >= start) and (end is None or epoch < end)


def _entries(repo, branch):
    """一次 `git log` 取回提交、父提交、作者、作者时间与 numstat。

    使用拓扑顺序（父先子后）；保留合并提交用于推进第一父历史，但采集记录会跳过它们。
    """
    text = _run(repo, ["log", branch, "--topo-order", "--reverse", "--no-renames", "--numstat",
                       "--format=%x01%H%x02%P%x02%an%x02%ae%x02%aI%x02%s"]).stdout
    commits, unparsed = [], 0
    current = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("\x01"):
            parts = line[1:].split("\x02")
            if len(parts) != 6:
                unparsed += 1
                current = None
                continue
            identity, parents, author, email, moment, subject = parts
            try:
                parsed = datetime.fromisoformat(moment)
            except ValueError:
                unparsed += 1
                current = None
                continue
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            current = {"id": identity, "parents": parents.split(), "author": author, "email": email,
                       "time": parsed.astimezone(timezone.utc), "epoch": int(parsed.timestamp()),
                       "subject": subject, "files": []}
            commits.append(current)
            continue
        if current is None:
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            unparsed += 1
            continue
        added, deleted, path = parts
        binary = added == "-" or deleted == "-"
        if binary:
            current["files"].append({"path": path, "added": 0, "deleted": 0, "binary": True})
            continue
        try:
            current["files"].append({"path": path, "added": int(added), "deleted": int(deleted), "binary": False})
        except ValueError:
            unparsed += 1
    return commits, unparsed


def _merge_epochs(repo, branch):
    result = _run(repo, ["log", branch, "--merges", "--format=%aI"], check=False)
    if result.returncode != 0:
        return []
    epochs = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = datetime.fromisoformat(line)
        except ValueError:
            continue
        epochs.append(int(parsed.timestamp()))
    return epochs


def _subsystem(path):
    return path.split("/", 1)[0] if "/" in path else ""


def _directory(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _patch_by_commit(repo, branch):
    """一次 `git log -p` 取回每个提交的补丁文本。"""
    text = _run(repo, ["log", branch, "--reverse", "--no-merges", "--no-renames",
                       "--patch", "--unified=0", "--format=%x01%H"]).stdout
    patches, current = {}, None
    for line in text.splitlines():
        if line.startswith("\x01"):
            current = line[1:].strip()
            patches[current] = []
        elif current is not None:
            patches[current].append(line)
    return patches


def _bound_patch(lines):
    """按固定规则截断一个提交的补丁：每文件 80 行、每提交 8KB、跳过二进制。"""
    files, current = [], None
    for line in lines:
        if line.startswith("diff --git "):
            path = line.split(" b/", 1)[-1] if " b/" in line else line
            current = {"path": path, "lines": []}
            files.append(current)
        elif current is not None:
            current["lines"].append(line)
    kept, skipped, truncated, used = [], [], False, 0
    for index, item in enumerate(files):
        if any("Binary files" in line for line in item["lines"]):
            skipped.append(item["path"])
            continue
        clipped = item["lines"][:TEXT_MAX_LINES_PER_FILE]
        if len(clipped) < len(item["lines"]):
            truncated = True
        chunk = f"diff --git a/{item['path']} b/{item['path']}\n" + "\n".join(clipped)
        encoded = chunk.encode("utf-8")
        separator = 1 if kept else 0
        remaining = TEXT_MAX_BYTES_PER_COMMIT - used - separator
        if len(encoded) <= remaining:
            kept.append(chunk)
            used += separator + len(encoded)
            continue
        # 首文件或后续文件的 80 行片段超过字节配额时，保留配额内的确定性前缀，
        # 而不是清空整个提交；截断按 UTF-8 完整字符边界回退。
        truncated = True
        prefix = encoded[:max(remaining, 0)].decode("utf-8", "ignore")
        if prefix:
            kept.append(prefix)
        # 配额耗尽时当前文件也没有写入，剩余文件均计入跳过清单。
        skipped.extend(rest["path"] for rest in files[index + int(bool(prefix)):])
        break
    return "\n".join(kept), truncated, skipped


def text_entries(repo, branch, records):
    """为每个纳入提交生成有界文本记录，顺序与 records 一致。"""
    patches = _patch_by_commit(repo, branch)
    entries = []
    for record in records:
        diff, truncated, skipped = _bound_patch(patches.get(record["id"], []))
        entries.append({"commit_id": record["id"], "subject": record["subject"],
                        "diff": diff, "truncated": truncated, "skippedFiles": skipped})
    return entries


def _jsonl_bytes(entries):
    if not entries:
        return b""
    return b"\n".join(json.dumps(entry, ensure_ascii=False, sort_keys=True).encode("utf-8")
                      for entry in entries) + b"\n"


class _History:
    """单条父链上的历史状态；分支点按需复制，线性历史原地推进。"""

    def __init__(self):
        self.file_lines = {}
        self.file_last = {}
        self.file_authors = {}
        self.file_count = {}
        self.author_epochs = {}
        self.author_dirs = {}

    def clone(self):
        copy = _History()
        copy.file_lines = dict(self.file_lines)
        copy.file_last = dict(self.file_last)
        copy.file_authors = {key: set(value) for key, value in self.file_authors.items()}
        copy.file_count = dict(self.file_count)
        copy.author_epochs = {key: list(value) for key, value in self.author_epochs.items()}
        copy.author_dirs = dict(self.author_dirs)
        return copy

    def advance(self, commit):
        paths = [item["path"] for item in commit["files"]]
        for item in commit["files"]:
            path = item["path"]
            self.file_last[path] = (commit["id"], commit["epoch"])
            self.file_authors.setdefault(path, set()).add(commit["email"])
            self.file_count[path] = self.file_count.get(path, 0) + 1
            before = self.file_lines.get(path, 0)
            self.file_lines[path] = max(0, before + item["added"] - item["deleted"])
        self.author_epochs.setdefault(commit["email"], []).append(commit["epoch"])
        for subsystem in {_subsystem(path) for path in paths}:
            key = (commit["email"], subsystem)
            self.author_dirs[key] = self.author_dirs.get(key, 0) + 1

    def features(self, commit, *, schema=SCHEMA_NAME):
        files = commit["files"]
        paths = [item["path"] for item in files]
        subsystems = {_subsystem(path) for path in paths}
        directories = {_directory(path) for path in paths}
        added = sum(item["added"] for item in files)
        deleted = sum(item["deleted"] for item in files)
        churn = [item["added"] + item["deleted"] for item in files]
        total = sum(churn)
        entropy = 0.0
        if total > 0:
            entropy = -sum((value / total) * math.log(value / total) for value in churn if value > 0)
        raw_ages = [(commit["epoch"] - self.file_last[path][1]) / 86400
                    for path in paths if path in self.file_last]
        # 作者日期可被 rebase/cherry-pick 改写，可能早于第一父链上文件的上次修改时间。
        # 文件年龄物理上不能为负，按 0 处理，并把被钳制的文件数写入采集证据。
        negative_ages = sum(1 for value in raw_ages if value < 0)
        ages = [max(0.0, value) for value in raw_ages]
        author_epochs = self.author_epochs.get(commit["email"], [])
        recent = commit["epoch"] - RECENT_DAYS * 86400
        negative_author_ages = 0
        if schema == REXP_DECAY_SCHEMA:
            rexp = 0.0
            for epoch in author_epochs:
                age_days = (commit["epoch"] - epoch) / 86400
                if age_days < 0:
                    negative_author_ages += 1
                    continue
                rexp += 1.0 / (1.0 + age_days / REXP_DECAY_YEAR_DAYS)
        else:
            rexp = sum(1 for epoch in author_epochs if epoch >= recent)
        return {
            "ns": len(subsystems),
            "nd": len(directories),
            "nf": len(files),
            "entropy": entropy,
            "la": added,
            "ld": deleted,
            "lt": sum(self.file_lines.get(path, 0) for path in paths),
            "fix": 1 if re.search(SZZ_PATTERN, commit["subject"] or "") else 0,
            "ndev": sum(len(self.file_authors.get(path, ())) for path in paths),
            "age": (sum(ages) / len(ages)) if ages else 0.0,
            "nuc": sum(self.file_count.get(path, 0) for path in paths),
            "exp": len(author_epochs),
            "rexp": rexp,
            "sexp": sum(self.author_dirs.get((commit["email"], subsystem), 0) for subsystem in subsystems),
            "_negativeFileAges": negative_ages,
            "_negativeAuthorAges": negative_author_ages,
        }


def _revision_info(repo, ref):
    """固定本次采集使用的提交：返回提交 SHA 与其作者时间。"""
    identity = head(repo, ref)
    result = _run(repo, ["show", "-s", "--format=%at", identity], check=False)
    epoch = None
    if result.returncode == 0 and result.stdout.strip().isdigit():
        epoch = int(result.stdout.strip())
    return identity, epoch


def _first_commit_info(repo, revision):
    """固定 revision 上最早的根提交事实；缺失时返回空，不推断。"""
    result = _run(repo, ["rev-list", "--max-parents=0", "--timestamp", revision], check=False)
    best = None
    if result.returncode == 0:
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) != 2 or not parts[0].isdigit() or not re.fullmatch(r"[0-9a-f]{40,64}", parts[1]):
                continue
            epoch = int(parts[0])
            if best is None or epoch < best[0]:
                best = (epoch, parts[1])
    if best is None:
        return {}
    return {"firstCommitSha": best[1], "firstCommitEpoch": best[0],
            "firstCommitTime": _iso_epoch(best[0])}


def _history_status(repo, entries):
    """仓库历史完整性：浅克隆或第一条提交仍有父提交时不能声明完整历史。"""
    result = _run(repo, ["rev-parse", "--is-shallow-repository"], check=False)
    if result.returncode == 0 and result.stdout.strip().lower() == "true":
        return "shallow"
    if entries and entries[0]["parents"]:
        return "partial"
    return "complete"


def _iso_epoch(epoch):
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")


def collect(repo, since=None, until=None, branch="HEAD", limit=None, with_text=False, szz="full",
            observe_through=None, revision=None, maturity_days=RECENT_DAYS,
            schema=SCHEMA_NAME, language_hint=None,
            defect_type_rule=defect_type_rules.RULE):
    """采集一个仓库的提交窗口；返回记录、标签统计、采集证据与 CSV 字节。

    `since`/`until` 只决定哪些提交进入样本；`observe_through` 决定修复观察到哪个时刻，
    可以晚于样本截止，从而让样本截止之后发生的修复为原纳入提交提供证据。未提供观察
    终点时只声明实际执行到的范围，不虚构更长的观察时间。
    `revision` 固定采集使用的提交；省略时把 `branch` 解析成具体 SHA 并贯穿本次采集。
    `szz="full"` 使用完整流程（szz-full-v1）；`szz="line"` 行级兼容；`szz="simple"` 文件级兼容。
    `defect_type_rule` 默认冻结的 defect-type-rules-v1；v2 必须显式传入才会启用。
    """
    if schema not in SUPPORTED_SCHEMAS:
        raise BaselineError("SCHEMA_UNKNOWN", f"仓库采集不支持 schema：{schema}")
    if language_hint not in (None, "c", "cpp"):
        raise BaselineError("INPUT_INVALID", "language_hint 只支持 c 或 cpp")
    if szz not in ("full", "line", "simple"):
        raise BaselineError("INPUT_INVALID", "标签规则必须是 full、line 或 simple")
    if defect_type_rule not in defect_type_rules.RULES:
        raise BaselineError("INPUT_INVALID", f"未登记的缺陷类型规则：{defect_type_rule}")
    if not isinstance(maturity_days, int) or isinstance(maturity_days, bool) or maturity_days < 0:
        raise BaselineError("INPUT_INVALID", "成熟期必须是非负整数天")
    repo = repository(repo)
    start, end = parse_time(since), parse_time(until)
    if start is not None and end is not None and start >= end:
        raise BaselineError("INPUT_INVALID", "起始时间必须早于结束时间")
    requested_observation = parse_time(observe_through)
    if start is not None and requested_observation is not None and requested_observation < start:
        raise BaselineError("INPUT_INVALID", "观察终点必须不早于采集起始时间")
    pinned, revision_epoch = _revision_info(repo, revision or branch)
    entries, unparsed = _entries(repo, pinned)
    history_status = _history_status(repo, entries)
    # 浅克隆的根提交只是历史边界，不是仓库首提交；缺失时报告显示「未记录」。
    first_commit = _first_commit_info(repo, pinned) if history_status == "complete" else {}
    non_merge = [commit for commit in entries if len(commit["parents"]) <= 1]
    excluded = {"merges": sum(1 for commit in entries
                              if len(commit["parents"]) > 1 and _inside(commit["epoch"], start, end)),
                "empty": 0, "outsideWindow": 0, "unparsed": unparsed}
    window = [commit for commit in non_merge if _inside(commit["epoch"], start, end)]
    excluded["outsideWindow"] = len(non_merge) - len(window)
    if not window:
        raise BaselineError("DATASET_INVALID",
                            "采集范围内没有提交，请调整起始日期、结束日期或分支")
    if limit is not None and len(window) > limit:
        raise BaselineError("DATASET_INVALID",
                            f"范围内提交数 {len(window)} 超过上限 {limit}，请缩小范围")
    observed_through = end if end is not None else max(commit["epoch"] for commit in window)
    if requested_observation is not None:
        observed_through = requested_observation
    history_bounded = False
    if revision_epoch is not None and observed_through > revision_epoch:
        # 请求的观察终点晚于固定 revision：只能声明 revision 实际覆盖到的历史。
        observed_through = revision_epoch
        history_bounded = True

    # 每个提交只沿第一父链取得状态；分支点复制状态，线性历史原地推进。
    remaining = {commit["id"]: 0 for commit in entries}
    for commit in entries:
        if commit["parents"]:
            parent = commit["parents"][0]
            if parent in remaining:
                remaining[parent] += 1
    states = {}

    def take(parent):
        if parent not in states:
            return _History()
        if remaining[parent] > 1:
            remaining[parent] -= 1
            return states[parent].clone()
        remaining[parent] -= 1
        return states.pop(parent)

    labels, evidence, records = set(), [], []
    skipped = {"noEarlierChange": 0, "outsideWindow": 0}
    negative_file_ages = 0
    negative_author_ages = 0
    fix_commits = 0
    simple_fix_commits = []
    for commit in entries:
        parent = commit["parents"][0] if commit["parents"] else None
        state = take(parent) if parent is not None else _History()
        in_sample = _inside(commit["epoch"], start, end)
        in_observation = ((start is None or commit["epoch"] >= start)
                          and (observed_through is None or commit["epoch"] <= observed_through))
        if len(commit["parents"]) > 1:
            # 合并提交不进入记录，也不把两个父的状态相加；只把第一父状态交给后续提交。
            states[commit["id"]] = state
            if remaining[commit["id"]] == 0:
                states.pop(commit["id"], None)
            continue
        if (szz == "simple" and in_observation and commit["files"]
                and re.search(SZZ_PATTERN, commit["subject"] or "")):
            fix_commits += 1
            simple_fix_commits.append(commit)
            for item in commit["files"]:
                previous = state.file_last.get(item["path"])
                if previous is None:
                    skipped["noEarlierChange"] += 1
                    continue
                identity, epoch = previous
                if start is not None and epoch < start:
                    skipped["outsideWindow"] += 1
                    continue
                labels.add(identity)
                evidence.append({"introducedCommit": identity,
                                 "fixCommit": commit["id"],
                                 "path": item["path"],
                                 "fixTime": commit["time"].isoformat(timespec="seconds").replace("+00:00", "Z")})
        if in_sample:
            if not commit["files"]:
                excluded["empty"] += 1
            else:
                metrics = state.features(commit, schema=schema)
                negative_file_ages += metrics.pop("_negativeFileAges", 0)
                negative_author_ages += metrics.pop("_negativeAuthorAges", 0)
                languages = language_summary(
                    [item["path"] for item in commit["files"]], commit["files"],
                    hint=language_hint,
                )
                records.append({"id": commit["id"], "epoch": commit["epoch"],
                                "time": commit["time"].isoformat(timespec="seconds").replace("+00:00", "Z"),
                                "subject": commit["subject"], "authorName": commit["author"],
                                "filePaths": [item["path"] for item in commit["files"]],
                                "metrics": metrics, **languages})
        state.advance(commit)
        states[commit["id"]] = state
        if remaining[commit["id"]] == 0:
            states.pop(commit["id"], None)

    line_result = None
    if szz in ("full", "line"):
        resolver = build_resolver(repo) if szz == "full" else None
        included = {record["id"] for record in records
                    if record["metrics"]["la"] > 0
                    and record["metrics"]["la"] + record["metrics"]["ld"] <= 10000
                    and record["metrics"]["nf"] <= 100}
        line_result = label_repository_lines(repo, entries, included,
                                             start, observed_through, mode=szz, resolver=resolver,
                                             defect_type_rule=defect_type_rule)
        labels = line_result.labels
        evidence = line_result.evidence
        fix_commits = line_result.fix_commits
        skipped = {"noEarlierChange": 0, "outsideWindow": line_result.outside_window,
                   "unresolvedRanges": line_result.unresolved_ranges,
                   "skippedFiles": line_result.skipped_files,
                   "skippedExcluded": line_result.skipped_excluded,
                   "skippedWhitespace": line_result.skipped_whitespace}
    defect_records = list(line_result.defect_types) if line_result is not None else []
    if szz == "simple" and simple_fix_commits:
        bodies = commit_bodies(repo, [commit["id"] for commit in simple_fix_commits])
        by_fix = {}
        for commit in simple_fix_commits:
            record = defect_type_rules.classify_fix(
                commit["id"], subject=commit.get("subject") or "",
                body=bodies.get(commit["id"]) or "",
                issue_metadata="not-queried",
                rule=defect_type_rule,
                fix_time=commit["time"].isoformat(timespec="seconds").replace("+00:00", "Z"))
            defect_records.append(record)
            by_fix[commit["id"]] = record
        for item in evidence:
            record = by_fix.get(item.get("fixCommit"))
            if record is not None:
                item["defectTypes"] = list(record["types"])
                item["defectTypePrimary"] = record["primary"]
                item["defectTypeConfidence"] = record["confidence"]
    defect_summary = dict(defect_type_rules.summary(defect_records, rule=defect_type_rule),
                          available=True, source="szz")
    types_by_commit = {}
    for item in evidence:
        primary = item.get("defectTypePrimary")
        if primary is None:
            continue
        values = types_by_commit.setdefault(item["introducedCommit"], set())
        values.update(item.get("defectTypes") or [])
        if not item.get("defectTypes"):
            values.add(primary)
    types_by_commit = {commit: defect_type_rules.csv_types(values)
                       for commit, values in types_by_commit.items()}
    truncated = bool(line_result.truncated) if line_result is not None else False
    coverage = {
        "complete": history_status == "complete" and not truncated,
        "truncated": truncated,
        "historyBounded": history_bounded,
        "unresolvedRanges": (line_result.unresolved_ranges if line_result is not None else 0),
        "reason": (None if history_status == "complete" and not truncated else
                   "history" if history_status != "complete" else "szz-budget"),
    }
    rule = (SZZ_FULL_RULE if line_result is not None and szz == "full" else
            SZZ_LINE_RULE if line_result is not None else SZZ_RULE)
    names = resolve(schema).in_model_names()
    for record in records:
        record["label"] = 1 if record["id"] in labels else 0
        record["labelRule"] = rule if record["label"] else None
        record["labelStatus"] = ("positive" if record["label"] else
                                 "immature" if observed_through - record["epoch"] < maturity_days * 86400
                                 else "unobserved")
        record["observedThroughEpoch"] = observed_through
        record["maturityDays"] = maturity_days
        record["labelNote"] = (None if record["label"]
                               else ("未观测到缺陷引入（完整 SZZ），不等于已证实无缺陷"
                                     if line_result is not None and szz == "full" else
                                     "未观测到缺陷引入（行级 SZZ），不等于已证实无缺陷"
                                     if line_result is not None
                                     else "未观测到缺陷引入（简化 SZZ），不等于已证实无缺陷"))
        record["features"] = [record["metrics"][name] for name in names]

    status_counts = {"positive": 0, "unobserved": 0, "immature": 0}
    for record in records:
        status_counts[record["labelStatus"]] += 1
    status_records = [record for record in records
                      if record["metrics"]["la"] > 0
                      and record["metrics"]["la"] + record["metrics"]["ld"] <= 10000
                      and record["metrics"]["nf"] <= 100]
    status_entries = admission.build_status(
        status_records, observed_through if history_status == "complete" else None, maturity_days)
    sample_window = {"since": since, "until": until, "startEpoch": start, "endEpoch": end}
    observation = {
        "protocol": admission.PROTOCOL,
        "labelRule": rule,
        "sampleWindow": sample_window,
        "observationWindow": {"fromEpoch": start, "throughEpoch": observed_through,
                              "through": _iso_epoch(observed_through)},
        "observedThrough": observed_through,
        "observedThroughIso": _iso_epoch(observed_through),
        "requestedThrough": requested_observation,
        "maturityDays": maturity_days,
        "revision": pinned,
        "revisionEpoch": revision_epoch,
        "historyStatus": history_status,
        "coverage": coverage,
        "statusRule": admission.STATUS_RULE,
        "counts": admission.count_summary(status_entries),
    }
    blob = _csv_bytes(records, names, defect_types=types_by_commit)
    label_kind = ("szz-full" if line_result is not None and szz == "full" else
                  "szz-line" if line_result is not None else "simplified-szz")
    limitations = (list((LIMITATIONS[0], *SZZ_FULL_LIMITATIONS, LIMITATIONS[2]))
                   if line_result is not None and szz == "full" else
                   list((LIMITATIONS[0], *SZZ_LINE_LIMITATIONS, LIMITATIONS[2]))
                   if line_result is not None else list(LIMITATIONS))
    szz_info = (line_result.stats() if line_result is not None else
                {"rule": SZZ_RULE, "pattern": SZZ_PATTERN, "fixCommits": fix_commits,
                 "labeledCommits": len(labels), "unresolved": dict(skipped),
                 "truncated": truncated,
                 "defectTypeRule": (defect_type_rules.rule_of(defect_records)
                                    or defect_type_rule),
                 "defectTypes": defect_summary})
    language_counts = {}
    file_language_counts = {}
    files_by_language = {}
    unknown_files = 0
    mixed_commits = 0
    for record in records:
        for language in record["commitLanguages"]:
            language_counts[language] = language_counts.get(language, 0) + 1
        if record["mixedLanguage"]:
            mixed_commits += 1
        unknown_files += record["unknownLanguageFiles"]
        for path, language in record["languageByPath"].items():
            file_language_counts[language] = file_language_counts.get(language, 0) + 1
            files_by_language.setdefault(language, set()).add(path)
    collection = {
        "kind": "git-repository",
        "repository": {"path": str(repo), "head": pinned, "branch": branch,
                       "resolvedBranch": _run(repo, ['rev-parse', '--abbrev-ref', branch]).stdout.strip(),
                       "revision": pinned, "revisionEpoch": revision_epoch,
                       **first_commit},
        "window": {"since": since, "until": until, "startEpoch": start, "endEpoch": end},
        "observation": observation,
        "gitVersion": git_version(),
        "label": {"kind": label_kind, "rule": rule, "version": rule,
                  "observedThrough": observed_through, "maturityDays": maturity_days,
                  "protocol": admission.PROTOCOL, "statusCounts": status_counts,
                  "binarizationRule": "label = 1 when introduced by an observed fix commit; otherwise 0",
                  "limitations": limitations},
        "labelEvidence": evidence,
        "fixSignals": (line_result.fix_signal_evidence[:500] if line_result is not None else []),
        "defectTypes": defect_summary,
        "szz": szz_info,
        "featureSchema": {
            "name": schema,
            "rexpRule": REXP_RULES[schema],
            "decayYearDays": (REXP_DECAY_YEAR_DAYS
                              if schema == REXP_DECAY_SCHEMA else None),
        },
        "languages": {
            "hint": language_hint,
            "commitLanguageCounts": dict(sorted(language_counts.items())),
            "fileLanguageCounts": dict(sorted(file_language_counts.items())),
            "uniqueFilesByLanguage": {key: len(value)
                                      for key, value in sorted(files_by_language.items())},
            "unknownLanguageFiles": unknown_files,
            "mixedLanguageCommits": mixed_commits,
        },
        "counts": {"commitsInWindow": len(window), "records": len(records),
                   "datasetRecords": len(status_records),
                   "excluded": excluded,
                   "negativeFileAgeFiles": negative_file_ages,
                   "negativeAuthorAgeCommits": negative_author_ages,
                   "binaryFiles": sum(1 for commit in window for item in commit["files"]
                                      if item["binary"])},
        "limitations": limitations,
    }
    text = None
    if with_text:
        entries_text = text_entries(repo, pinned, records)
        text = {"records": entries_text, "bytes": _jsonl_bytes(entries_text), "rule": TEXT_RULE,
                "truncated": sum(1 for entry in entries_text if entry["truncated"]),
                "skippedFiles": sum(len(entry["skippedFiles"]) for entry in entries_text)}
    return {"records": records, "csv": blob, "collection": collection, "excluded": excluded,
            "skipped": skipped, "fixCommits": fix_commits, "labeled": len(labels), "text": text,
            "labelEvidence": evidence, "status": status_entries,
            "observation": observation, "defectTypes": defect_records}



def _csv_bytes(records, names, defect_types=None):
    """CSV 只增加标签派生的 `defect_types` 列；它不是任何 schema 的入模字段。"""
    defect_types = defect_types or {}
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["commit_id", "author_date", "bugcount"] + list(names) + ["defect_types"])
    for record in records:
        cells = [record["id"], record["epoch"], record["label"]]
        for name in names:
            value = record["metrics"][name]
            cells.append(repr(value) if isinstance(value, float) else value)
        cells.append(defect_types.get(record["id"], ""))
        writer.writerow(cells)
    return stream.getvalue().encode("utf-8")


def cohort(since=None, until=None):
    """采集数据集采用的纳入规则：时间窗来自采集参数，阈值沿用固定口径。"""
    return {"startEpochInclusive": parse_time(since) or 0,
            "endEpochExclusive": parse_time(until) or MAX_EPOCH,
            "addedLinesGreaterThan": 0, "maxChurnInclusive": 10000, "maxFilesInclusive": 100}


def dataset_name(repo):
    """仓库名派生数据集名：小写，非字母数字转连字符。"""
    stem = Path(str(repo).rstrip("/\\")).stem or "repository"
    name = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    return name or "repository"


def _is_remote(repo):
    text = str(repo)
    return text.startswith(("http://", "https://", "git@", "ssh://", "git://"))


def _private_host(host):
    """判断主机名是否指向本机或内网，避免把非公开地址当作仓库来源。"""
    try:
        address = ip_address(host)
    except ValueError:
        name = host.lower().rstrip(".")
        return name == "localhost" or name.endswith((".localhost", ".local", ".internal"))
    return (address.is_private or address.is_loopback or address.is_link_local
            or address.is_reserved or address.is_multicast or address.is_unspecified)


def validate_source(repo, allow_local=True):
    """校验同步来源；返回可用于采集的地址或路径（RCL-07、D6）。

    只接受公开的 HTTP(S) 地址；`file://`、`ssh://`、`git@host:path` 等协议一律拒绝。
    允许本地路径时供 CLI 与测试使用，同步接口调用方应传 `allow_local=False`。
    """
    text = str(repo).strip()
    if not text:
        raise BaselineError("INPUT_INVALID", "仓库地址不能为空")
    lowered = text.lower()
    if lowered.startswith(("http://", "https://")):
        parsed = urlparse(text)
        host = parsed.hostname or ""
        if not host:
            raise BaselineError("INPUT_INVALID", f"仓库地址缺少主机名：{text}")
        if _private_host(host):
            raise BaselineError("REPOSITORY_UNAVAILABLE",
                                "仓库地址必须是公开地址，不能指向本机或内网")
        if not parsed.path.strip("/"):
            raise BaselineError("INPUT_INVALID", f"仓库地址缺少仓库路径：{text}")
        return text
    if "://" in text or re.match(r"^[^/\\@]+@[^/\\@]+:", text):
        raise BaselineError("REPOSITORY_UNAVAILABLE",
                            "只支持公开的 HTTP(S) 仓库地址；不支持 file、ssh、git 等协议")
    if not allow_local:
        raise BaselineError("INPUT_INVALID", "请填写公开的 HTTP(S) 仓库地址")
    return text


def _clone_detail(result):
    """克隆失败时取 git 的最后一行输出，没有输出就用返回码。"""
    lines = [line for line in (result.stderr or "").splitlines() if line.strip()]
    return lines[-1] if lines else result.returncode


NO_RETRY_MARKERS = ("not found", "404", "authentication failed", "could not read username")


def _retryable(result):
    """代理失败是否值得回退直连：仓库不存在、地址写错或需要凭证时换通道也没用。

    直连被墙的机器上，这类失败再试一次要等上几分钟的连接超时，只会把「地址不对」
    拖成「等了半天才报错」。
    """
    text = (result.stderr or "").lower()
    return not any(marker in text for marker in NO_RETRY_MARKERS)


def _clone_bare(repo, clone):
    """克隆裸仓库，返回实际走通的通道（`"proxy"` 或 `"direct"`）。

    当前没有配置代理时只尝试直连；配了代理则先走代理，失败后回退直连再试一次——
    系统代理可能残留失效（`ProxyEnable=1` 但端口已无人监听），此时直连往往仍然可用。
    仓库不存在或需要凭证时不回退（换通道不会成功，只会多等一次连接超时）。两次都
    失败才抛错，并分别带上每条通道的最后一行输出，便于区分「代理不通」与「仓库不可
    达」。每次尝试前清掉上一次的半成品目录，否则 git 会拒绝写非空目录。
    """
    attempts = [("proxy", True)] if proxy_url() else []
    attempts.append(("direct", False))
    failures = []
    for name, use_proxy in attempts:
        _remove_tree(clone)
        args = ["clone", "--bare", "--quiet", "--no-tags", str(repo), str(clone)]
        result = _run(Path(tempfile.gettempdir()), args, check=False, use_proxy=use_proxy)
        if result.returncode == 0:
            return name
        failures.append((name, _clone_detail(result)))
        if not _retryable(result):
            break
    detail = "；".join(f"{'代理' if name == 'proxy' else '直连'}：{last}"
                      for name, last in failures)
    hint = "" if proxy_url() else "；如网络需要代理请设置 JIT_GIT_PROXY"
    raise BaselineError("REPOSITORY_UNAVAILABLE", f"仓库克隆失败，可重试（{detail}）{hint}")


def _remove_tree(path):
    """Windows 上 git 对象常为只读；删除前恢复写权限，避免缓存淘汰静默失败。"""
    def onerror(function, name, _exc):
        try:
            os.chmod(name, 0o666)
            function(name)
        except OSError:
            pass
    if not os.path.exists(path):
        return
    try:
        shutil.rmtree(path, onerror=onerror)
    except FileNotFoundError:
        pass


def _cache_enabled():
    return str(os.environ.get(CACHE_ENABLED_ENV, "1")).strip().lower() not in ("0", "false", "no")


def _cache_root():
    configured = str(os.environ.get(CACHE_DIR_ENV, "")).strip()
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / ".cache" / "repositories"


def _cache_limit_bytes():
    try:
        megabytes = int(os.environ.get(CACHE_LIMIT_ENV, DEFAULT_CACHE_LIMIT_MB))
    except (TypeError, ValueError):
        megabytes = DEFAULT_CACHE_LIMIT_MB
    return max(0, megabytes) * 1024 * 1024


def _cache_ttl():
    try:
        return max(0, int(os.environ.get(CACHE_TTL_ENV, DEFAULT_CACHE_TTL)))
    except (TypeError, ValueError):
        return DEFAULT_CACHE_TTL


def _cache_key(url):
    return hashlib.sha256(str(url).strip().rstrip("/").lower().encode("utf-8")).hexdigest()[:16]


def _cache_valid(target, url):
    result = _run(target, ["rev-parse", "--is-bare-repository"], check=False)
    if result.returncode != 0 or result.stdout.strip() != "true":
        return False
    remote = _run(target, ["config", "--get", "remote.origin.url"], check=False)
    return remote.returncode == 0 and remote.stdout.strip().rstrip("/").lower() == str(url).rstrip("/").lower()


def _cache_has(target, branch):
    result = _run(target, ["rev-parse", "--verify", f"{branch}^{{commit}}"], check=False)
    return result.returncode == 0


def _cache_branch_names(target):
    """列出缓存里的本地分支，供“分支不存在”提示说明可选分支。"""
    result = _run(target, ["for-each-ref", "--format=%(refname:short)", "refs/heads"], check=False)
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _missing_revision_message(target, branch, refresh_failed=False):
    """区分“分支/提交不存在”和真正的缓存或网络故障。"""
    if branch.upper() == "HEAD":
        return "仓库没有任何提交或默认分支不可用"
    names = _cache_branch_names(target)
    label = "提交" if re.fullmatch(r"[0-9a-fA-F]{7,64}", branch) else "分支"
    if not names:
        return "仓库没有任何提交，无法采集"
    shown = "、".join(names[:8])
    if len(names) > 8:
        shown += f" 等 {len(names)} 个"
    source = "远端刷新失败，以下为本地缓存分支" if refresh_failed else "可用分支"
    return f"{label} {branch} 不存在；{source}：{shown}"


def _cache_fetch(target):
    attempts = [True, False] if proxy_url() else [False]
    for use_proxy in attempts:
        result = _run(target, ["fetch", "--prune", "--quiet", "origin",
                               "+refs/heads/*:refs/heads/*"], check=False, use_proxy=use_proxy)
        if result.returncode == 0:
            try:
                os.utime(target, None)
            except OSError:
                pass
            return True
    return False


def _cache_stale(target):
    try:
        return time.time() - target.stat().st_mtime > _cache_ttl()
    except OSError:
        return True


def _cache_ensure(url, target, branch):
    """准备缓存副本；返回是否命中已有副本。损坏或来源不匹配时重建。"""
    hit = target.exists()
    if hit and not _cache_valid(target, url):
        _remove_tree(target)
        hit = False
    if target.exists():
        refresh_failed = False
        if _cache_stale(target) or not _cache_has(target, branch):
            refresh_failed = not _cache_fetch(target)
        if not _cache_has(target, branch):
            raise BaselineError(
                "REPOSITORY_UNAVAILABLE",
                _missing_revision_message(target, branch, refresh_failed),
            )
        return hit

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        _clone_bare(url, temporary)
        try:
            os.replace(temporary, target)
        except OSError:
            if not target.exists():
                raise
    finally:
        _remove_tree(temporary)
    if not _cache_has(target, branch):
        message = _missing_revision_message(target, branch)
        _remove_tree(target)
        raise BaselineError("REPOSITORY_UNAVAILABLE", message)
    return False


def _cache_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def _cache_evict(root):
    limit = _cache_limit_bytes()
    if limit <= 0:
        return
    entries = []
    for path in root.glob("*.git"):
        if not path.is_dir():
            continue
        entries.append((path.stat().st_mtime, path))
    if sum(_cache_size(path) for _, path in entries) <= limit:
        return
    with _CACHE_LOCK:
        leased = {key for key, count in _CACHE_LEASES.items() if count > 0}
        for _, path in sorted(entries):
            if path.stem in leased:
                continue
            _remove_tree(path)
            if sum(_cache_size(item) for _, item in entries if item.exists()) <= limit:
                return


@contextmanager
def _cache_lease(url, branch):
    """按公开仓库地址租用本地裸克隆；结束时释放并做容量淘汰。"""
    root = _cache_root()
    root.mkdir(parents=True, exist_ok=True)
    key = _cache_key(url)
    with _CACHE_LOCK:
        _CACHE_LEASES[key] = _CACHE_LEASES.get(key, 0) + 1
    try:
        target = root / f"{key}.git"
        hit = _cache_ensure(url, target, branch)
        yield {"path": target, "hit": hit}
    finally:
        with _CACHE_LOCK:
            remaining = _CACHE_LEASES.get(key, 1) - 1
            if remaining > 0:
                _CACHE_LEASES[key] = remaining
            else:
                _CACHE_LEASES.pop(key, None)
        try:
            _cache_evict(root)
        except OSError:
            pass


def _publish_output(path, blob):
    """把 CSV 写到指定路径；已存在且内容不同时改用带哈希的相邻路径，不覆盖旧文件。"""
    digest = hashlib.sha256(blob).hexdigest()
    candidates = [path, path.with_name(f"{path.stem}-{digest[:8]}{path.suffix}")]
    for candidate in candidates:
        if candidate.exists():
            if candidate.read_bytes() == blob:
                return candidate
            continue
        candidate.parent.mkdir(parents=True, exist_ok=True)
        temporary = candidate.with_name(candidate.name + ".tmp")
        temporary.write_bytes(blob)
        temporary.replace(candidate)
        return candidate
    raise BaselineError("DATASET_EXISTS", f"目标文件已存在且内容不同，不覆盖：{path.name}")


def _relative_backend(path):
    from ..config import BACKEND
    resolved = Path(path).resolve()
    return (resolved.relative_to(BACKEND.resolve()).as_posix()
            if resolved.is_relative_to(BACKEND.resolve()) else resolved.as_posix())


def _write_sidecar(path, blob):
    """写旁车文件；已存在且内容不同即失败，不覆盖旧证据。"""
    if path.exists() and path.read_bytes() != blob:
        raise BaselineError("DATASET_EXISTS", f"旁车文件已存在且内容不同，不覆盖：{path.name}")
    if not path.exists():
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_bytes(blob)
        temporary.replace(path)
    return path


def collect_repository(repo, since=None, until=None, branch="HEAD", output=None,
                       dataset=None, register=False, limit=None, root=None,
                       allow_local=True, return_blob=False, with_text=False, szz="full",
                       observe_through=None, revision=None, maturity_days=RECENT_DAYS,
                       storage=None, schema=SCHEMA_NAME, language_hint=None,
                       defect_type_rule=defect_type_rules.RULE):
    """采集 → 写 CSV 与逐提交状态旁车 → 可选登记；远程来源克隆到临时目录并在结束时清理。

    `allow_local=False` 时只接受公开 HTTP(S) 地址（同步接口使用）；
    `return_blob=True` 时把 CSV 字节与逐条记录一并返回，供同步编排直接落库。
    观察终点可以晚于样本截止；`revision` 固定采集使用的提交。
    `storage` 给出时，登记成功后同步写入目录库，供共享、训练和引用检查使用。
    """
    repo = validate_source(repo, allow_local=allow_local)
    temporary = None
    lease = None
    cache_hit = False
    try:
        target = repo
        if _is_remote(repo):
            if _cache_enabled():
                lease = _cache_lease(repo, branch)
                cached = lease.__enter__()
                target, cache_hit = cached["path"], cached["hit"]
            else:
                temporary = tempfile.mkdtemp(prefix="jit-collect-")
                clone = Path(temporary) / "repository.git"
                _clone_bare(repo, clone)
                target = clone
        collected = collect(target, since, until, branch, limit, with_text=with_text, szz=szz,
                            observe_through=observe_through, revision=revision,
                            maturity_days=maturity_days, schema=schema,
                            language_hint=language_hint, defect_type_rule=defect_type_rule)
        if not collected["records"]:
            raise BaselineError("DATASET_INVALID", "采集范围内没有可纳入的提交")
        blob = collected["csv"]
        path = Path(output) if output is not None else None
        default_name = dataset_name(repo)
        if schema == REXP_DECAY_SCHEMA:
            default_name += "-decay"
        dataset_name_value = dataset or default_name
        days = [record["time"][:10] for record in collected["records"]]
        version = f"{dataset_name_value}-{min(days)}_{max(days)}"
        if path is not None and not register:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.read_bytes() != blob:
                raise BaselineError("DATASET_EXISTS", f"目标文件已存在且内容不同，不覆盖：{path.name}")
            if not path.exists():
                temporary_csv = path.with_name(path.name + ".tmp")
                temporary_csv.write_bytes(blob)
                temporary_csv.replace(path)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        if register and path is not None:
            path = _publish_output(path, blob)
        text_meta = None
        text_payload = None
        if with_text:
            text_bytes = collected["text"]["bytes"]
            text_payload = text_bytes
            text_meta = {"sha256": hashlib.sha256(text_bytes).hexdigest(),
                         "bytes": len(text_bytes), "rule": TEXT_RULE,
                         "records": len(collected["text"]["records"]),
                         "truncated": collected["text"]["truncated"],
                         "skippedFiles": collected["text"]["skippedFiles"]}
            if path is not None:
                text_path = path.with_name(path.stem + ".text.jsonl")
                _write_sidecar(text_path, text_bytes)
                text_meta["path"] = _relative_backend(text_path)
            elif not return_blob:
                raise BaselineError("INPUT_INVALID", "文本采集需要 --output 指定 CSV 路径")
        evidence_meta = None
        evidence = collected.get("labelEvidence") or []
        if evidence and path is not None:
            evidence_path = path.with_name(path.stem + ".label-evidence.jsonl")
            evidence_bytes = _jsonl_bytes(evidence)
            _write_sidecar(evidence_path, evidence_bytes)
            evidence_meta = {"path": _relative_backend(evidence_path),
                             "sha256": hashlib.sha256(evidence_bytes).hexdigest(),
                             "records": len(evidence),
                             "rule": collected["observation"]["labelRule"]}
        defect_meta = None
        defect_records = collected.get("defectTypes") or []
        if defect_records and path is not None:
            defect_path = path.with_name(path.stem + ".defect-types.jsonl")
            defect_bytes = _jsonl_bytes(defect_records)
            _write_sidecar(defect_path, defect_bytes)
            defect_meta = {"path": _relative_backend(defect_path),
                           "sha256": hashlib.sha256(defect_bytes).hexdigest(),
                           "records": len(defect_records),
                           "rule": (defect_type_rules.rule_of(defect_records)
                                    or defect_type_rule)}
        status_meta, labeling = _status_sidecar(path, collected)
        result = {"kind": "repository-collected", "repository": str(repo),
                  "records": len(collected["records"]), "fixCommits": collected["fixCommits"],
                  "labeled": collected["labeled"], "skipped": collected["skipped"],
                  "excluded": collected["excluded"], "collection": collected["collection"],
                  "cacheHit": cache_hit, "text": text_meta,
                  "observation": collected["observation"],
                  "admission": admission.summary(collected["observation"],
                                                 collected["status"])}
        if return_blob:
            result["blob"] = blob
            result["rawRecords"] = collected["records"]
            result["status"] = collected["status"]
            result["defectTypes"] = defect_records
            if text_payload is not None:
                result["textPayload"] = text_payload
            result["statusEntries"] = collected["status"]
            result["labeling"] = labeling
        if path is not None:
            result["csv"] = {"path": str(path.resolve()), "bytes": len(blob)}
        if register:
            from .. import store

            if path is None:
                raise BaselineError("INPUT_INVALID", "登记需要 --output 指定 CSV 路径")
            register_kwargs = dict(
                schema=schema, dataset=dataset_name_value,
                cohort=cohort(since, until), root=root,
                extra={"collection": collected["collection"],
                       "labeling": labeling,
                       **({"text": text_meta} if text_meta else {}),
                       **({"labelStatusFile": status_meta} if status_meta else {}),
                       **({"labelEvidenceFile": evidence_meta} if evidence_meta else {}),
                       **({"defectTypesFile": defect_meta} if defect_meta else {})},
                provenance={"publisher": "collected",
                            "revision": collected["collection"]["repository"]["head"],
                            "url": str(repo),
                            "citation": "由本地 Git 仓库采集生成"})
            try:
                published = store.register(path, version=version, **register_kwargs)
            except BaselineError as exc:
                if exc.code != "DATASET_EXISTS":
                    raise
                published = store.register(
                    path, version=f"{version}-{labeling['identity'][:8]}",
                    **register_kwargs)
            if storage is not None:
                manifest_path = Path(published["path"])
                if not manifest_path.is_absolute():
                    from ..config import BACKEND as _BACKEND
                    manifest_path = _BACKEND / manifest_path
                store.import_dataset(path, manifest_path, storage)
            result["dataset"] = published
            result["csv"] = {"path": str(path.resolve()), "bytes": len(blob)}
        return result
    finally:
        if lease is not None:
            lease.__exit__(None, None, None)
        if temporary is not None:
            _remove_tree(temporary)


def _status_sidecar(path, collected):
    """写逐提交状态旁车并返回描述文件记录与观察声明；无输出路径时只构造声明。"""
    entries = collected["status"]
    status_bytes_value = admission.status_bytes(entries)
    status_meta = None
    if path is not None:
        status_path = path.with_name(path.stem + ".label-status.jsonl")
        _write_sidecar(status_path, status_bytes_value)
        status_meta = {"path": _relative_backend(status_path),
                       "sha256": hashlib.sha256(status_bytes_value).hexdigest(),
                       "records": len(entries), "rule": admission.STATUS_RULE}
    observation = collected["observation"]
    labeling = admission.declaration(
        label_rule=observation["labelRule"],
        sample_window=observation["sampleWindow"],
        observation_window=observation["observationWindow"],
        observed_through=observation["observedThrough"],
        maturity_days=observation["maturityDays"],
        revision=observation["revision"],
        revision_epoch=observation["revisionEpoch"],
        history_status=observation["historyStatus"],
        coverage=observation["coverage"],
        entries=entries,
        status_file=status_meta,
        requested_through=observation.get("requestedThrough"),
    )
    return status_meta, labeling
