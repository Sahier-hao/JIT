"""Persistent collection-only dataset build tasks, isolated from project analysis."""

# 文件用途：
# 管理“只做仓库采集、不做训练/评分”的数据集构建任务（dataset_build_task）。
# 任务把某个公开仓库分支在时间窗口内的提交采集为数据集版本，写 CSV 与旁车文件，
# 并登记到数据集目录。
#
# 数据流：
# 1. 路由（管理端项目数据集构建/用户端数据集构建）调用 create / create_url / retry；
# 2. _payload 校验分支、时间窗口、提交上限、是否采集文本；validate_source 校验仓库地址；
# 3. _enqueue 先 find_active 做活跃任务去重，再写入 queued 行并提交执行器；
# 4. _execute 原子抢占任务，生产环境启动 dataset_build_worker 子进程；
# 5. _run 调用 collect 采集，persist_collected_dataset 落盘并登记数据集版本；
# 6. 成功后任务行记录 datasetVersion、manifest 路径与摘要、质量信息和复用标记。
#
# 账户隔离：
# - 普通用户入口由 user_api 传入 owner_user_id=用户名，并使用 user_get/user_cancel/user_retry，
#   这些方法通过 owned() 或 owner_user_id=? 过滤任务归属；
# - 新建数据集版本时 owner_user_id 归属当前用户，且受 USER_DATASET_LIMIT 配额限制；
# - 复用已经存在的数据集版本不会改变原归属（不会把共享版本变成当前用户的）；
# - 管理端/项目级仓库构建按 repository_id 查询，created_by/owner_user_id 可能为 None；
#   注意：按 repository_id 的 get/pages/cancel/retry 本身不校验 owner_user_id，
#   其访问边界由路由层负责（用户端必须走 user_* 方法）。

import json
# json 用于序列化任务质量、采集配置等结构化字段。
# 以下导入采集器、存储、错误类型、配额常量、进程隔离工具及数据集登记公共函数。
import sys
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import collect
from ..catalog_storage import CatalogStorage, utc_now
from ..config import BACKEND, USER_DATASET_LIMIT, env_positive_int
from ..data import BaselineError, sha256
from ..datasets import load_manifest
from ..repository_probe import probe_repository
from ..task_process import OwnedProcess
from .repository_datasets import dataset_manifest_path, persist_collected_dataset

# 状态分组：ACTIVE 为排队/执行中，TERMINAL 为终态，RETRYABLE 为可重试的终态。
ACTIVE = ("queued", "running")
TERMINAL = ("completed", "failed", "cancelled", "interrupted")
RETRYABLE = ("failed", "cancelled", "interrupted")
# 单次构建默认最多采集 50000 个提交，最大允许值也是 50000。
DEFAULT_LIMIT = 50000
MAX_LIMIT = 50000
# 构建默认超时时间（秒），可由 JIT_DATASET_BUILD_TIMEOUT 覆盖。
BUILD_TIMEOUT = 600

# dataset_build_task 表允许读写的全部列名（白名单）。
COLUMNS = (
    "id", "repository_id", "repository_url", "branch", "since", "until", "commit_limit",
    "status", "stage", "error_code", "error_message", "parent_task_id", "created_by",
    "request_id", "dataset_name", "dataset_version", "dataset_manifest", "manifest_sha256",
    "quality_json", "collection_json", "reused", "head_commit", "created_at", "updated_at",
    "started_at", "deadline_at", "cancel_requested_at", "completed_at", "owner_user_id",
    "with_text",
)


# 生成数据集构建子进程启动命令：当前 Python 解释器运行 dataset_build_worker 模块。
# 输出：供 OwnedProcess 使用的命令参数列表。
def worker_command():
    return [sys.executable, "-m", "jit_baseline.dataset_build_worker"]


# 把可选 JSON 文本列解析为 Python 对象；空字符串/None 返回 None。
def _json(value):
    return json.loads(value) if value else None


# 把数据库行转换为 API 视图字典。
# 输入：row dataset_build_task 表一行；输出：任务字典（任务 ID、仓库/分支/时间窗口、
# 提交上限、是否采集文本 withText、状态/阶段、错误、数据集版本/清单/质量、
# 是否复用 reused、完成时间、队列位置占位等）。
# 注意：owner_user_id 不直接暴露；created_by 记录创建者显示名。
def _view(row):
    item = dict(row)
    return {
        "taskId": item["id"],
        "repositoryId": item["repository_id"],
        "repositoryUrl": item["repository_url"],
        "branch": item["branch"],
        "since": item["since"],
        "until": item["until"],
        "commitLimit": item["commit_limit"],
        "withText": bool(item.get("with_text")),
        "status": item["status"],
        "stage": item["stage"],
        "error": ({"code": item["error_code"], "message": item["error_message"]}
                  if item["error_code"] else None),
        "parentTaskId": item["parent_task_id"],
        "createdBy": item["created_by"],
        "requestId": item["request_id"],
        "datasetName": item["dataset_name"],
        "datasetVersion": item["dataset_version"],
        "datasetManifest": item["dataset_manifest"],
        "manifestSha256": item["manifest_sha256"],
        "quality": _json(item["quality_json"]),
        "collection": _json(item["collection_json"]),
        "reused": bool(item["reused"]),
        "headCommit": item["head_commit"],
        "createdAt": item["created_at"],
        "updatedAt": item["updated_at"],
        "startedAt": item["started_at"],
        "deadlineAt": item["deadline_at"],
        "cancelRequestedAt": item["cancel_requested_at"],
        "completedAt": item["completed_at"],
        "queuePosition": None,
    }


# 计算并规范化采集时间窗口。
# 输入：payload 中的 since/until 可选字符串；now 可注入当前时间（测试用）。
# 输出：(sinceIso, untilIso) 两个 UTC ISO 时间字符串，按整天边界对齐。
# 关键判断：since 为空从 0 开始；until 为空取今天结束；start >= end 报 INPUT_INVALID。
def _window(payload, now=None):
    now = now or datetime.now(timezone.utc)
    since, until = payload.get("since"), payload.get("until")
    start = 0 if since is None else (int(collect.parse_time(since)) // 86400) * 86400
    end = (((int(collect.parse_time(until)) if until is not None else int(now.timestamp()))
            // 86400) * 86400 + 86400)
    if start >= end:
        raise BaselineError("INPUT_INVALID", "起始日期必须早于结束日期")
    return (datetime.fromtimestamp(start, timezone.utc).isoformat(timespec="seconds"),
            datetime.fromtimestamp(end, timezone.utc).isoformat(timespec="seconds"))


# 数据集构建任务的 SQLite 持久化访问层。
# 只负责表读写与状态迁移，不校验仓库地址、不执行采集。
class DatasetBuildStorage:
    def __init__(self, storage=None):
        self.storage = storage if storage is not None else CatalogStorage()

    # 插入一条构建任务。
    # 输入：row 字段字典；with_text 缺省为 0（不采集文本）。
    # 关键判断：未知字段直接报错，防止写错列。
    def create(self, row):
        row = {"with_text": 0, **row}
        unknown = set(row) - set(COLUMNS)
        if unknown:
            raise ValueError(f"未知数据集构建任务字段：{sorted(unknown)}")
        with self.storage.connection(write=True) as db:
            db.execute(
                f"INSERT INTO dataset_build_task ({','.join(COLUMNS)}) "
                f"VALUES ({','.join('?' for _ in COLUMNS)})",
                tuple(row.get(name) for name in COLUMNS),
            )

    # 更新任务字段并自动刷新 updated_at；字段必须属于 COLUMNS 白名单。
    def update(self, task_id, **fields):
        if not fields:
            return
        unknown = set(fields) - set(COLUMNS)
        if unknown:
            raise ValueError(f"未知数据集构建任务字段：{sorted(unknown)}")
        fields["updated_at"] = utc_now()
        with self.storage.connection(write=True) as db:
            db.execute(
                f"UPDATE dataset_build_task SET {','.join(f'{name}=?' for name in fields)} WHERE id=?",
                (*fields.values(), task_id),
            )

    # 读取任务原始行；不存在返回 None。
    def raw(self, task_id):
        with self.storage.connection() as db:
            return db.execute("SELECT * FROM dataset_build_task WHERE id=?", (task_id,)).fetchone()

    # 读取任务视图；不存在返回 None。
    def get(self, task_id):
        row = self.raw(task_id)
        return _view(row) if row is not None else None

    # 查找相同仓库/分支/时间窗口/提交上限/归属用户/文本选项的活跃任务，用于幂等去重。
    # 输入：repository_id（可为 None，表示按 URL 直接构建）、branch、since、until、
    #       commit_limit、owner_user_id、with_text。
    # 输出：最新一条匹配任务的视图或 None。
    # 关键判断：包含 owner_user_id；只查 ACTIVE；IS ? 让 NULL 值也能等值比较。
    def find_active(self, repository_id, branch, since, until, commit_limit, owner_user_id=None,
                    with_text=False):
        with self.storage.connection() as db:
            row = db.execute(
                "SELECT * FROM dataset_build_task WHERE repository_id IS ? AND branch=? "
                "AND since IS ? AND until IS ? AND commit_limit=? AND owner_user_id IS ? "
                "AND with_text=? "
                f"AND status IN ({','.join('?' for _ in ACTIVE)}) "
                "ORDER BY created_at DESC,id DESC LIMIT 1",
                (repository_id, branch, since, until, commit_limit, owner_user_id,
                 int(bool(with_text)), *ACTIVE),
            ).fetchone()
        return _view(row) if row is not None else None

    # 按 repository_id 分页查询任务（管理端/项目视图，不按 owner 过滤）。
    # 输出：(任务视图列表, total)。
    def pages(self, repository_id, limit=20, offset=0):
        with self.storage.connection() as db:
            rows = db.execute(
                "SELECT * FROM dataset_build_task WHERE repository_id=? "
                "ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
                (repository_id, limit, offset),
            ).fetchall()
            total = db.execute(
                "SELECT COUNT(*) FROM dataset_build_task WHERE repository_id=?",
                (repository_id,),
            ).fetchone()[0]
        return [_view(row) for row in rows], total

    # 按用户名分页查询其构建任务（用户端列表）。
    # 账户隔离：SQL 以 owner_user_id=? 过滤，只返回当前用户名下的任务。
    def user_pages(self, username, limit=20, offset=0):
        with self.storage.connection() as db:
            rows = db.execute(
                "SELECT * FROM dataset_build_task WHERE owner_user_id=? "
                "ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
                (username, limit, offset),
            ).fetchall()
            total = db.execute(
                "SELECT COUNT(*) FROM dataset_build_task WHERE owner_user_id=?",
                (username,),
            ).fetchone()[0]
        return [_view(row) for row in rows], total

    # 读取属于指定用户的任务；不存在或不属于该用户都返回 NOT_FOUND（避免泄露任务存在性）。
    # 输入：task_id、username；输出：任务视图。
    def owned(self, task_id, username):
        with self.storage.connection() as db:
            row = db.execute(
                "SELECT * FROM dataset_build_task WHERE id=? AND owner_user_id=?",
                (task_id, username),
            ).fetchone()
        if row is None:
            raise BaselineError("NOT_FOUND", "数据集构建任务不存在")
        return _view(row)

    # 原子地把 queued 任务切换为 running 并写入 deadline。
    # 返回值：True 抢占成功；False 任务不在 queued 或已请求取消。
    def start(self, task_id, timeout):
        now = datetime.now(timezone.utc)
        with self.storage.connection(write=True) as db:
            return db.execute(
                "UPDATE dataset_build_task SET status='running',stage='collecting',"
                "started_at=?,deadline_at=?,updated_at=? WHERE id=? AND status='queued' "
                "AND cancel_requested_at IS NULL",
                (now.isoformat(), (now + timedelta(seconds=timeout)).isoformat(),
                 utc_now(), task_id),
            ).rowcount == 1

    # 请求取消任务。
    # 任务不存在 NOT_FOUND；已是 cancelled 直接返回；非 ACTIVE 报 TASK_NOT_ACTIVE；
    # queued 任务立即改为 cancelled；running 任务仅写 cancel_requested_at 等待 _execute 终止。
    def cancel(self, task_id):
        with self.storage.connection(write=True) as db:
            row = db.execute("SELECT * FROM dataset_build_task WHERE id=?", (task_id,)).fetchone()
            if row is None:
                raise BaselineError("NOT_FOUND", "数据集构建任务不存在")
            if row["status"] == "cancelled":
                return
            if row["status"] not in ACTIVE:
                raise BaselineError("TASK_NOT_ACTIVE", "数据集构建任务已经结束，请刷新记录")
            if row["cancel_requested_at"]:
                return
            now = utc_now()
            db.execute(
                "UPDATE dataset_build_task SET cancel_requested_at=?,updated_at=? WHERE id=?",
                (now, now, task_id),
            )
            if row["status"] == "queued":
                db.execute(
                    "UPDATE dataset_build_task SET status='cancelled',stage='cancelled',"
                    "error_code='DATASET_BUILD_CANCELLED',error_message='排队构建已取消',"
                    "completed_at=? WHERE id=?",
                    (now, task_id),
                )

    # 写入任务终态并附加结果字段。
    # 输入：task_id；status 终态；code/message 错误；**fields 附加列。
    # 输出：True 更新成功；False 任务不存在或已经结束（防重复写终态）。
    # 关键判断：若已有 cancel_requested_at，则强制写为 cancelled，取消优先。
    def finish(self, task_id, status, code=None, message=None, **fields):
        with self.storage.connection(write=True) as db:
            row = db.execute("SELECT * FROM dataset_build_task WHERE id=?", (task_id,)).fetchone()
            if row is None or row["status"] not in ACTIVE:
                return False
            if row["cancel_requested_at"]:
                status, code, message = (
                    "cancelled", "DATASET_BUILD_CANCELLED", "数据集构建已取消")
            now = utc_now()
            if status in ("cancelled", "interrupted") and "stage" not in fields:
                fields["stage"] = status
            fields.update(status=status, error_code=code, error_message=message,
                          completed_at=now, updated_at=now)
            unknown = set(fields) - set(COLUMNS)
            if unknown:
                raise ValueError(f"未知数据集构建任务字段：{sorted(unknown)}")
            db.execute(
                f"UPDATE dataset_build_task SET "
                f"{','.join(f'{name}=?' for name in fields)} WHERE id=?",
                (*fields.values(), task_id),
            )
        return True

    # 服务重启恢复：活跃任务中请求过取消的标为 cancelled，其余标为 interrupted。
    # 输出：受影响行数。
    def interrupted(self):
        now = utc_now()
        with self.storage.connection(write=True) as db:
            return db.execute(
                "UPDATE dataset_build_task SET "
                "status=CASE WHEN cancel_requested_at IS NOT NULL THEN 'cancelled' ELSE 'interrupted' END,"
                "stage=CASE WHEN cancel_requested_at IS NOT NULL THEN 'cancelled' ELSE 'interrupted' END,"
                "error_code=CASE WHEN cancel_requested_at IS NOT NULL "
                "THEN 'DATASET_BUILD_CANCELLED' ELSE 'DATASET_BUILD_INTERRUPTED' END,"
                "error_message=CASE WHEN cancel_requested_at IS NOT NULL "
                "THEN '数据集构建已取消' ELSE '服务重启时数据集构建尚未完成，请显式重试' END,"
                "completed_at=?,updated_at=? "
                f"WHERE status IN ({','.join('?' for _ in ACTIVE)})",
                (now, now, *ACTIVE),
            ).rowcount


# 数据集构建业务服务：校验请求、去重入队、隔离执行、取消与重试。
# 账户隔离约定：普通用户通过 user_api 传入 username 作为 owner_user_id；
# 管理端/项目级构建的 owner_user_id 可能为 None（配额检查仅对非空 owner 生效）。
class DatasetBuildService:
    def __init__(self, storage=None, dataset_root=None, *, allow_local=False,
                 timeout=None, collect_fn=None, runner=None, probe=None):
        self.storage = storage if storage is not None else CatalogStorage()
        self.tasks = DatasetBuildStorage(self.storage)
        # dataset_root 为空时使用数据集模块默认根目录；用于把新版本写入数据集登记目录。
        self.dataset_root = Path(dataset_root) if dataset_root is not None else None
        # allow_local 控制是否允许采集本地仓库路径（默认只允许公开 HTTP(S) 仓库）。
        self.allow_local = allow_local
        self.timeout = (env_positive_int("JIT_DATASET_BUILD_TIMEOUT", BUILD_TIMEOUT)
                        if timeout is None else timeout)
        # collect_fn/probe/runner 支持测试注入；生产环境分别使用真实采集器与仓库探测。
        self.collect = collect_fn or collect.collect_repository
        self.probe = probe or (lambda url, branch: probe_repository(
            url, branch, threading.Event(), allow_local=self.allow_local))
        self._runner = runner
        # 只有未注入任何测试钩子时才使用独立子进程隔离执行。
        self._isolated = runner is None and collect_fn is None
        # 单线程执行器：一次只跑一个构建任务，其余保持 queued。
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._lock = threading.RLock()
        self._closing = threading.Event()

    # 关闭服务：设置关闭标记并等待执行器退出。
    def close(self):
        with self._lock:
            self._closing.set()
        self._executor.shutdown(wait=True)

    # 启动恢复：把上次进程遗留的活跃任务标记为 interrupted/cancelled。
    # 存储不可用时返回 0，不阻断应用启动。
    def recover(self):
        try:
            return self.tasks.interrupted()
        except BaselineError as exc:
            if exc.code == "STORAGE_UNAVAILABLE":
                return 0
            raise

    # 按项目 ID 读取仓库记录；不存在报 REPOSITORY_UNKNOWN。
    def _repository(self, repository_id):
        with self.storage.connection() as db:
            row = db.execute("SELECT * FROM repository WHERE id=?", (repository_id,)).fetchone()
        if row is None:
            raise BaselineError("REPOSITORY_UNKNOWN", "项目不存在")
        return row

    # 校验并规范化构建请求体。
    # 输入：payload 字典；只允许 branch、since、until、commitLimit、withText 五个键。
    # 输出：规范化后的请求字典（branch 默认 HEAD，commitLimit 默认 50000，withText 默认 False，
    #       since/until 经 _window 按天对齐）。
    # 关键判断：commitLimit 必须是 1~50000 的 int（排除 bool）；withText 必须是 bool。
    @staticmethod
    def _payload(payload):
        if not isinstance(payload, dict) or set(payload) - {
                "branch", "since", "until", "commitLimit", "withText"}:
            raise BaselineError(
                "INPUT_INVALID",
                "数据集构建只接受当前项目公开仓库的分支、范围、提交上限与文本采集选项",
            )
        branch = payload.get("branch")
        if branch is None:
            branch = "HEAD"
        if not isinstance(branch, str):
            raise BaselineError("INPUT_INVALID", "分支必须是字符串")
        branch = branch.strip() or "HEAD"
        limit = payload.get("commitLimit", DEFAULT_LIMIT)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
            raise BaselineError("INPUT_INVALID", f"提交上限必须是 1 到 {MAX_LIMIT} 之间的整数")
        with_text = payload.get("withText", False)
        if type(with_text) is not bool:
            raise BaselineError("INPUT_INVALID", "文本采集选项必须是布尔值")
        # _window 会把起止时间按 UTC 整天边界规范化，非法时间范围在这里报错。
        since, until = _window(payload)
        return {
            "branch": branch,
            "since": since,
            "until": until,
            "commitLimit": limit,
            "withText": with_text,
        }

    # 把空白或 HEAD 解析成远端默认分支名，便于展示、复用和按原参数重试。
    # 输入：repository_url 仓库地址；branch 用户请求的分支名（可能为 HEAD）。
    # 输出：非 HEAD 原样返回；HEAD 时探测远端默认分支，失败抛 BaselineError。
    # 关键判断：把默认分支名固化到任务行里，后续去重和重试才能稳定匹配同一分支。
    def _resolve_branch(self, repository_url, branch):
        """把空白或 HEAD 解析成远端默认分支名，便于展示、复用和按原参数重试。"""
        if branch != "HEAD":
            return branch
        try:
            resolved = self.probe(repository_url, "HEAD").get("branch") or "HEAD"
        except BaselineError as exc:
            raise BaselineError(exc.code, f"无法读取仓库默认分支：{exc}") from exc
        return resolved

    # 给任务列表补上排队位置：只有 queued 状态有 queuePosition（按 rowid 顺序从 1 开始）。
    def _positions(self, items):
        with self.storage.connection() as db:
            positions = {
                row[0]: index
                for index, row in enumerate(
                    db.execute(
                        "SELECT id FROM dataset_build_task WHERE status='queued' ORDER BY rowid"),
                    1,
                )
            }
        for item in items:
            item["queuePosition"] = (
                positions.get(item["taskId"]) if item["status"] == "queued" else None)
        return items

    # 按 repository_id + task_id 读取任务，并校验任务确实属于该仓库。
    # 注意：本方法不校验 owner_user_id；用户端应使用 user_get 以保证账户隔离。
    def get(self, repository_id, task_id):
        item = self.tasks.get(task_id)
        if item is None or item["repositoryId"] != repository_id:
            raise BaselineError("NOT_FOUND", "数据集构建任务不存在")
        return self._positions([item])[0]

    # 用户端读取任务：tasks.owned 同时按 task_id 和 owner_user_id 过滤。
    # 不属于当前用户的任务返回 NOT_FOUND，不泄露其存在。
    def user_get(self, task_id, username):
        return self._positions([self.tasks.owned(task_id, username)])[0]

    # 用户端分页列表：按用户名过滤，limit 1~100，offset 非负。
    def user_pages(self, username, limit=20, offset=0):
        if not 1 <= limit <= 100 or offset < 0:
            raise BaselineError("INPUT_INVALID", "分页参数无效")
        items, total = self.tasks.user_pages(username, limit, offset)
        return {
            "tasks": self._positions(items),
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    # 管理端/项目端按仓库分页列出构建任务（不按 owner 过滤）。
    # 先校验 repository_id 存在，再读取分页数据并补排队位置。
    def pages(self, repository_id, limit=20, offset=0):
        if not 1 <= limit <= 100 or offset < 0:
            raise BaselineError("INPUT_INVALID", "分页参数无效")
        self._repository(repository_id)
        items, total = self.tasks.pages(repository_id, limit, offset)
        return {
            "tasks": self._positions(items),
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    # 把一次构建请求变成 queued 任务并提交执行器。
    # 输入：repository（至少含 id/url）、data 规范化请求、request_id、created_by、
    #       可选 parent_task_id 与 owner_user_id。
    # 输出：(任务视图, created 是否新建)。
    # 关键判断：
    # - 先按仓库/分支/时间窗口/提交上限/owner/文本选项查 find_active，命中则直接返回旧任务；
    # - 只有新建任务才 submit 到单线程执行器；
    # - 任务行 owner_user_id 记录归属，供用户端隔离与配额使用。
    # 调用方需持有 self._lock。
    def _enqueue(self, repository, data, *, request_id, created_by, parent_task_id=None,
                 owner_user_id=None):
        active = self.tasks.find_active(
            repository["id"], data["branch"], data["since"], data["until"],
            data["commitLimit"], owner_user_id, data["withText"])
        if active is not None:
            return self._positions([active])[0], False
        task_id, now = str(uuid.uuid4()), utc_now()
        self.tasks.create({
            "id": task_id,
            "repository_id": repository["id"],
            "repository_url": repository["url"],
            "branch": data["branch"],
            "since": data["since"],
            "until": data["until"],
            "commit_limit": data["commitLimit"],
            "with_text": int(data["withText"]),
            "status": "queued",
            "stage": "queued",
            "parent_task_id": parent_task_id,
            "created_by": created_by,
            "request_id": request_id,
            "created_at": now,
            "updated_at": now,
            "reused": 0,
            "owner_user_id": owner_user_id,
        })
        self._executor.submit(self._execute, task_id)
        return self._positions([self.tasks.get(task_id)])[0], True

    # 为已有项目创建数据集构建任务（管理端/项目路由）。
    # 流程：读取项目仓库 -> 校验地址允许采集 -> 校验请求体 -> 解析默认分支
    #       -> 加锁检查服务状态与用户配额 -> 入队。
    # 关键判断：owner_user_id 非空时才检查“每人最多保留 USER_DATASET_LIMIT 个数据版本”；
    # 管理端调用不传 owner_user_id（None），不占用个人配额。
    def create(self, repository_id, payload, request_id=None, *, created_by, owner_user_id=None):
        repository = self._repository(repository_id)
        collect.validate_source(repository["url"], allow_local=self.allow_local)
        data = self._payload(payload)
        data["branch"] = self._resolve_branch(repository["url"], data["branch"])
        with self._lock:
            if self._closing.is_set():
                raise BaselineError("TASK_SERVICE_STOPPING", "数据集构建服务正在停止")
            if owner_user_id and self.storage.dataset_owner_count(owner_user_id) >= USER_DATASET_LIMIT:
                raise BaselineError("QUOTA_EXCEEDED", f"每人最多保留 {USER_DATASET_LIMIT} 个数据版本，请先清理")
            return self._enqueue(
                repository, data, request_id=request_id, created_by=created_by,
                owner_user_id=owner_user_id)

    # 用户端按任意公开仓库 URL 创建构建任务。
    # 输入：repository_url、payload、request_id、created_by、owner_user_id。
    # 与 create 的区别：不要求仓库已存在项目记录，任务行 repository_id 为 None，只保存 URL。
    # 账户隔离：先校验公开仓库地址，再检查该用户的数据版本配额；owner_user_id 写入任务行。
    def create_url(self, repository_url, payload, request_id=None, *, created_by, owner_user_id=None):
        """从任意公开仓库 URL 采集，不创建或修改项目记录。"""
        collect.validate_source(repository_url, allow_local=self.allow_local)
        data = self._payload(payload)
        data["branch"] = self._resolve_branch(repository_url, data["branch"])
        repository = {"id": None, "url": repository_url}
        with self._lock:
            if self._closing.is_set():
                raise BaselineError("TASK_SERVICE_STOPPING", "数据集构建服务正在停止")
            if owner_user_id and self.storage.dataset_owner_count(owner_user_id) >= USER_DATASET_LIMIT:
                raise BaselineError("QUOTA_EXCEEDED", f"每人最多保留 {USER_DATASET_LIMIT} 个数据版本，请先清理")
            return self._enqueue(
                repository, data, request_id=request_id, created_by=created_by,
                owner_user_id=owner_user_id)

    # 按 repository_id + task_id 重试任务（管理端/项目路径）。
    # 只允许 RETRYABLE 状态；复制原任务的分支/时间窗口/提交上限/文本选项，
    # 以原任务 ID 作为 parent_task_id，并用调用方传入的 owner_user_id（默认 None）入队。
    # 注意：本方法没有校验原任务的 owner_user_id；用户端必须走 user_retry。
    def retry(self, repository_id, task_id, request_id=None, *, created_by, owner_user_id=None):
        source = self.get(repository_id, task_id)
        if source["status"] not in RETRYABLE:
            raise BaselineError("TASK_NOT_RETRYABLE", "只有失败、取消或中断的任务可以重试")
        repository = self._repository(repository_id)
        data = {
            "branch": source["branch"],
            "since": source["since"],
            "until": source["until"],
            "commitLimit": source["commitLimit"],
            "withText": bool(source.get("withText")),
        }
        with self._lock:
            return self._enqueue(
                repository, data, request_id=request_id, created_by=created_by,
                parent_task_id=task_id, owner_user_id=owner_user_id)

    # 按 repository_id + task_id 取消任务（管理端/项目路径），返回取消后的视图。
    # 注意：本方法按仓库定位任务，不按 owner_user_id 过滤；用户端应使用 user_cancel。
    def cancel(self, repository_id, task_id):
        self.get(repository_id, task_id)
        self.tasks.cancel(task_id)
        return self.get(repository_id, task_id)

    # 用户端取消任务：先用 user_get 确认任务归属当前用户名，再取消。
    def user_cancel(self, task_id, username):
        self.user_get(task_id, username)
        self.tasks.cancel(task_id)
        return self.user_get(task_id, username)

    # 用户端重试任务：只允许任务所有者重试。
    # 输入：task_id；request_id；created_by 操作人；owner_user_id 必须等于当前用户名。
    # 数据流：user_get 校验归属 -> 检查状态是否重试 -> 复制原参数 -> _enqueue。
    # 新的任务行 owner_user_id 仍为原用户，parent_task_id 指向原任务；
    # repository_id 传 None 并保留原 URL，因为用户端构建可能没有项目记录。
    def user_retry(self, task_id, request_id=None, *, created_by, owner_user_id):
        source = self.user_get(task_id, owner_user_id)
        if source["status"] not in RETRYABLE:
            raise BaselineError("TASK_NOT_RETRYABLE", "只有失败、取消或中断的任务可以重试")
        data = {
            "branch": source["branch"],
            "since": source["since"],
            "until": source["until"],
            "commitLimit": source["commitLimit"],
            "withText": bool(source.get("withText")),
        }
        with self._lock:
            return self._enqueue(
                {"id": None, "url": source["repositoryUrl"]}, data,
                request_id=request_id, created_by=created_by,
                parent_task_id=task_id, owner_user_id=owner_user_id)

    # 检查任务当前是否允许继续执行。
    # 输入：task_id；输出：数据库原始行。
    # 关键判断：任务不存在或不在 ACTIVE -> DATASET_BUILD_CANCELLED；
    # 已请求取消 -> DATASET_BUILD_CANCELLED；超过 deadline -> DATASET_BUILD_TIMEOUT。
    def _check(self, task_id):
        row = self.tasks.raw(task_id)
        if row is None or row["status"] not in ACTIVE:
            raise BaselineError("DATASET_BUILD_CANCELLED", "数据集构建已结束")
        if row["cancel_requested_at"]:
            raise BaselineError("DATASET_BUILD_CANCELLED", "数据集构建已取消")
        if row["deadline_at"] and datetime.now(timezone.utc) >= datetime.fromisoformat(
                row["deadline_at"]):
            raise BaselineError("DATASET_BUILD_TIMEOUT", "数据集构建超过执行时限")
        return row

    # 实际执行采集与登记（可在当前进程或独立 worker 进程中被调用）。
    # 输入：task_id 任务 ID。
    # 流程：
    # 1) 读取任务行并 _check；
    # 2) 调用 collect 采集器（return_blob=True 拿原始 CSV 字节，可带 with_text）；
    # 3) 再次 _check（采集耗时较长，期间可能被取消/超时）；
    # 4) stage=registering，调用 persist_collected_dataset 写入 CSV/旁车/清单并登记；
    # 5) 只有本次“新创建”的版本才把 owner_user_id 记到该用户名下，
    #    复用已有版本不改归属（保持共享范围，也避免统计重复）；
    # 6) finish completed，记录数据集名称/版本/manifest 路径与摘要/质量/采集信息/reused/head。
    # 错误处理：BaselineError 为 DATASET_BUILD_CANCELLED 时标 cancelled，其余标 failed；
    # 其他未预期异常标 failed INTERNAL_ERROR（不向用户暴露内部堆栈）。
    def _run(self, task_id):
        row = self.tasks.raw(task_id)
        if row is None:
            return
        try:
            self._check(task_id)
            runner = self._runner or self.collect
            collected = runner(
                row["repository_url"], since=row["since"], until=row["until"],
                branch=row["branch"], limit=row["commit_limit"],
                allow_local=self.allow_local, return_blob=True,
                **({"with_text": True} if row["with_text"] else {}),
            )
            self._check(task_id)
            self.tasks.update(task_id, stage="registering")
            manifest_path, version, _, created, admission_view = persist_collected_dataset(
                self.storage, self.dataset_root,
                repository_url=row["repository_url"], since=row["since"], until=row["until"],
                collected=collected, usage="branch", source_id=task_id,
            )
            manifest = load_manifest(dataset_manifest_path(manifest_path))
            # 只有本次新生成的版本归属用户；复用已登记版本保持原有共享范围。
            if created and row["owner_user_id"]:
                self.storage.add_dataset_owner(version, row["owner_user_id"], limit=USER_DATASET_LIMIT)
            self.tasks.finish(
                task_id, "completed", None, None, stage="completed",
                dataset_name=manifest["dataset"],
                dataset_version=version,
                dataset_manifest=str(Path(manifest_path)),
                manifest_sha256=sha256(dataset_manifest_path(manifest_path).read_bytes()),
                quality_json=json.dumps(
                    manifest["quality"], ensure_ascii=False, sort_keys=True),
                collection_json=json.dumps(
                    manifest.get("collection"), ensure_ascii=False, sort_keys=True),
                reused=0 if created else 1,
                head_commit=(manifest.get("collection") or {}).get("repository", {}).get("head"),
            )
        except BaselineError as exc:
            self.tasks.finish(
                task_id,
                "cancelled" if exc.code == "DATASET_BUILD_CANCELLED" else "failed",
                exc.code, str(exc),
            )
        except Exception:
            self.tasks.finish(
                task_id, "failed", "INTERNAL_ERROR",
                "数据集构建过程中出现未预期错误，请重试或联系维护者",
            )

    # 执行器线程入口：抢占任务后运行构建，并监控取消/超时/进程退出。
    # 输入：task_id 任务 ID。
    # 关键流程：
    # - 服务正在关闭 -> 直接 interrupted；
    # - tasks.start 原子地把 queued 改为 running（防止并发重复执行）；
    # - 非隔离模式直接调用 _run；
    # - 生产隔离模式在临时目录中启动 OwnedProcess 子进程，把数据库路径、数据集根目录、
    #   是否允许本地仓库、任务 ID 与工作目录通过命令行传入；
    # - 每 0.1 秒轮询：关闭服务、用户取消、任务状态非 ACTIVE、超过 deadline、
    #   子进程提前退出；分别写入对应终态并关闭子进程；
    # - finally 确保 OwnedProcess 被 close，避免僵尸进程。
    def _execute(self, task_id):
        process = None
        try:
            if self._closing.is_set():
                self.tasks.finish(
                    task_id, "interrupted", "DATASET_BUILD_INTERRUPTED", "服务已停止，请重试")
                return
            if not self.tasks.start(task_id, self.timeout):
                return
            if not self._isolated:
                self._run(task_id)
                return
            with tempfile.TemporaryDirectory(prefix="jit-dataset-build-") as work:
                try:
                    process = OwnedProcess(
                        worker_command(),
                        {
                            "database": str(self.storage.path),
                            "datasetRoot": str(
                                self.dataset_root.resolve()
                                if self.dataset_root is not None else ""),
                            "allowLocal": self.allow_local,
                            "taskId": task_id,
                            "workRoot": str(work),
                        },
                        cwd=BACKEND,
                    )
                    while True:
                        item = self.tasks.get(task_id)
                        if self._closing.is_set():
                            process.close()
                            self.tasks.finish(
                                task_id, "interrupted", "DATASET_BUILD_INTERRUPTED",
                                "服务已停止，请重试")
                            return
                        if item["cancelRequestedAt"]:
                            process.close()
                            self.tasks.finish(
                                task_id, "cancelled", "DATASET_BUILD_CANCELLED",
                                "数据集构建已取消")
                            return
                        if item["status"] not in ACTIVE:
                            return
                        if datetime.now(timezone.utc) >= datetime.fromisoformat(
                                item["deadlineAt"]):
                            process.close()
                            self.tasks.finish(
                                task_id, "failed", "DATASET_BUILD_TIMEOUT",
                                "数据集构建超过执行时限，已停止")
                            return
                        if process.poll() is not None:
                            self.tasks.finish(
                                task_id, "failed", "DATASET_BUILD_WORKER_EXITED",
                                "数据集构建进程意外退出，请重试")
                            return
                        self._closing.wait(0.1)
                finally:
                    if process is not None:
                        process.close()
        except Exception:
            self.tasks.finish(
                task_id, "failed", "DATASET_BUILD_WORKER_EXITED",
                "数据集构建进程无法继续，请重试")
