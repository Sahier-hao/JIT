"""Persistent administrator training jobs and their process lifecycle."""

# 文件用途：
# 管理训练任务（training_task）与多方法训练实验（training_experiment）的落库、
# 排队、后台执行、取消、重试、失败恢复、进度记录、实验比较以及阈值评估入口。
#
# 数据流（普通训练任务）：
# 1. 路由/用户接口收到请求 -> create / retry / create_experiment；
# 2. _payload 或 _experiment_payload 校验字段并规范化参数；
# 3. _prepare_dataset 校验数据集 schema 与冻结切分预览；
# 4. _plan_task 先查相同配置的活跃任务做去重，再生成 queued 任务行；
# 5. 任务行写入 SQLite 后提交给单线程 ThreadPoolExecutor；
# 6. _execute 原子抢占任务（start）并在独立子进程或当前进程运行 _run；
# 7. runner 训练完成后把指标、切分、成熟策略、产物运行 ID 等写入任务行；
# 8. evaluate_experiment_thresholds 把实验视图交给 training_evaluation 做阈值评估。
#
# 状态机：
# queued -> running -> succeeded / failed / cancelled / interrupted。
# 取消通过 cancel_requested_at 标记，由 _execute 轮询或 finish 统一转换为 cancelled。
#
# 账户隔离：
# - owner_user_id 为 None 表示管理端/项目级任务；
# - 普通用户任务由 user_api 传入用户名作为 owner_user_id，并在用户端路由中校验归属；
# - find_active / experiment_pages / experiments 都按 owner_user_id 过滤或区分；
# - _check_user_limits 仅对非空 owner_user_id 的普通用户生效（限制方法数、轮数、树数和并发实验数）。
# - 管理端任务的访问控制由路由层管理员会话负责（见 auth/admin.py 的 protected 路径列表）。

import json
# json 用于把任务指标、切分、进度等结构化字段序列化后存进 SQLite 文本列。
# 下面导入参数/算法、目录存储、错误类型、数据集登记、切分策略与子进程执行工具。
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..algorithms import get_algorithm, param_specs, resolve_params
from ..catalog import TRAINING_SCHEMAS, ModelCatalog
from ..catalog_storage import CatalogStorage, utc_now
from ..config import BACKEND, env_positive_int
from ..data import BaselineError, sha256
from ..datasets import load_all, load_manifest, manifest_relative
from ..label_maturity import resolve_policy
from ..metrics import get_metric_set
from ..research.methods import RESEARCH_METHODS, is_research_method
from ..split_preview import validate_dataset_split
from ..splits import resolve_preset, resolve_split
from ..task_process import OwnedProcess
from ..training import TrainingExecutor
from .training_evaluation import evaluate_thresholds, split_member_sha

# 任务状态分组：ACTIVE 表示仍在占用执行器/队列的状态；
# TERMINAL 表示已经结束；RETRYABLE 表示允许用户/管理员显式重试的状态。
ACTIVE = ("queued", "running")
TERMINAL = ("succeeded", "failed", "cancelled", "interrupted")
RETRYABLE = ("failed", "cancelled", "interrupted")
# 单个训练任务默认最长执行时间（秒），可由环境变量 JIT_TRAINING_TIMEOUT 覆盖。
TRAINING_TIMEOUT = 1800

# training_task 表允许读写的全部列名。
# 所有插入和更新都会检查字段白名单，防止拼错字段或写入未授权列。
COLUMNS = (
    "id", "dataset_version", "dataset_manifest", "manifest_sha256", "algorithm",
    "metric_set", "status", "stage", "error_code", "error_message", "parent_task_id",
    "created_by", "request_id", "artifact_key", "artifact_run_id", "run_id", "model_id",
    "feature_schema_version", "metrics_json", "created_at", "updated_at", "started_at",
    "deadline_at", "cancel_requested_at", "completed_at", "class_policy_json",
    "class_policy_summary_json", "metrics_by_partition_json", "split_json", "split_rule",
    "data_scale_json", "training_performance_json", "split_preset", "split_policy_json",
    "maturity_policy", "maturity_json",
    "release_policy", "release_status", "release_report_id", "release_json",
    "experiment_id", "params_json", "history_json", "owner_user_id",
    "progress_json", "schemes_json", "encoder_json",
)

# training_experiment 表的允许列名。
EXPERIMENT_COLUMNS = (
    "id", "dataset_version", "dataset_manifest", "manifest_sha256", "metric_set",
    "split_preset", "class_policy_json", "seed", "signature", "request_id",
    "created_by", "created_at", "owner_user_id",
)

# 多方法实验默认随机种子；写入实验记录，便于复现和比较。
DEFAULT_EXPERIMENT_SEED = 2026


# 取训练方法的元信息：研究方法来自 RESEARCH_METHODS，内置算法来自 get_algorithm。
# 输入：method 方法标识字符串；输出：包含 label/category 等信息的字典。
def _method_meta(method):
    return RESEARCH_METHODS[method] if is_research_method(method) else get_algorithm(method)


# 校验并规范化方法参数覆盖。
# 输入：method 方法名；params 客户端传入的参数覆盖字典或 None。
# 输出：(resolved 规范化后的参数, 默认值字典) 二元组。
# 关键判断：用户研究方法当前不接受参数覆盖；内置算法必须已注册并满足参数契约。
def _method_params(method, params):
    if is_research_method(method):
        if params not in (None, {}):
            raise BaselineError("INPUT_INVALID", "研究方法当前不接受参数覆盖")
        return {}, {}
    get_algorithm(method)
    return resolve_params(method, params)


# 生成训练子进程启动命令：使用当前 Python 解释器运行 jit_baseline.training_worker。
# 输出：命令参数列表，供 OwnedProcess 启动隔离的 worker 使用。
def worker_command():
    return [sys.executable, "-m", "jit_baseline.training_worker"]


# 把数据库中的一行训练任务转换成给路由/前端使用的字典视图。
# 输入：row sqlite Row（training_task 表一行）。
# 输出：API 视图字典。
# 关键处理：
# - 把 *_json 文本列解析回对象；
# - 把 error_code/error_message 合并成 error 字典；
# - 给旧记录补默认值（splitPreset=temporal-70-15-15、maturityPolicy=mature-only、
#   releaseStatus=not-evaluated）；
# - ownerUserId 原样返回，供用户端做归属校验。
def _view(row):
    item = dict(row)
    # error_code 用于错误码；error_message 是给用户看的中文说明。
    error = None
    if item["error_code"]:
        error = {"code": item["error_code"], "message": item["error_message"]}
    # 下面把数据库中存成 JSON 文本的列解析成 Python 对象；空值保持 None。
    metrics = json.loads(item["metrics_json"]) if item.get("metrics_json") else None
    metrics_by_partition = (json.loads(item["metrics_by_partition_json"])
                            if item.get("metrics_by_partition_json") else None)
    split = json.loads(item["split_json"]) if item.get("split_json") else None
    split_policy = (json.loads(item["split_policy_json"])
                    if item.get("split_policy_json") else None)
    data_scale = json.loads(item["data_scale_json"]) if item.get("data_scale_json") else None
    training_performance = (json.loads(item["training_performance_json"])
                            if item.get("training_performance_json") else None)
    parameters = json.loads(item["params_json"]) if item.get("params_json") else None
    training_history = (json.loads(item["history_json"])
                        if item.get("history_json") else None)
    progress = json.loads(item["progress_json"]) if item.get("progress_json") else None
    schemes = json.loads(item["schemes_json"]) if item.get("schemes_json") else None
    encoder = json.loads(item["encoder_json"]) if item.get("encoder_json") else None
    return {
        "taskId": item["id"],
        "datasetVersion": item["dataset_version"],
        "datasetManifest": item["dataset_manifest"],
        "manifestSha256": item["manifest_sha256"],
        "method": item["algorithm"],
        "metricSet": item["metric_set"],
        "status": item["status"],
        "stage": item["stage"],
        "error": error,
        "parentTaskId": item.get("parent_task_id"),
        "createdBy": item["created_by"],
        "requestId": item.get("request_id"),
        "artifactKey": item.get("artifact_key"),
        "artifactRunId": item.get("artifact_run_id"),
        "runId": item.get("run_id"),
        "modelId": item.get("model_id"),
        "featureSchemaVersion": item.get("feature_schema_version"),
        # 指标与分区指标是后续阈值评估的输入之一（validation.thresholdPreview 存在其中）。
        "metrics": metrics,
        "metricsByPartition": metrics_by_partition,
        "split": split,
        "splitPreset": item.get("split_preset") or "temporal-70-15-15",
        # splitPolicy 保存冻结分区成员摘要 memberSha256，供训练后评估核对身份。
        "splitPolicy": split_policy,
        "maturityPolicy": item.get("maturity_policy") or "mature-only",
        # maturity 保存标签成熟策略的实际生效与排除计数，正式评估会检查它。
        "maturity": (json.loads(item["maturity_json"])
                     if item.get("maturity_json") else None),
        "releasePolicy": item.get("release_policy"),
        "releaseStatus": item.get("release_status") or "not-evaluated",
        "releaseReportId": item.get("release_report_id"),
        "release": (json.loads(item["release_json"])
                    if item.get("release_json") else None),
        "splitRule": item.get("split_rule"),
        "dataScale": data_scale,
        "trainingPerformance": training_performance,
        "experimentId": item.get("experiment_id"),
        # ownerUserId 为 None 表示管理端任务；非空表示普通用户任务，用于账户隔离校验。
        "ownerUserId": item.get("owner_user_id"),
        "parameters": parameters,
        "trainingHistory": training_history,
        "progress": progress,
        "schemes": schemes,
        "encoder": encoder,
        "classPolicy": json.loads(item["class_policy_json"]) if item.get("class_policy_json") else None,
        "classPolicySummary": (json.loads(item["class_policy_summary_json"])
                               if item.get("class_policy_summary_json") else None),
        "createdAt": item["created_at"],
        "updatedAt": item["updated_at"],
        "startedAt": item.get("started_at"),
        "deadlineAt": item.get("deadline_at"),
        "cancelRequestedAt": item.get("cancel_requested_at"),
        "completedAt": item.get("completed_at"),
        "queuePosition": None,
    }


# 训练任务与实验的 SQLite 持久化访问层。
# 只负责数据库读写，不启动训练、不做业务限额判断；连接由 CatalogStorage 提供。
class TrainingTaskStorage:
    def __init__(self, storage=None):
        self.storage = storage if storage is not None else CatalogStorage()

    # 把一条任务记录插入 training_task 表。
    # 输入：db 写连接；row 字段字典。
    # 关键判断：未知字段直接报错；缺省成熟策略为 mature-only，发布状态为 not-evaluated，
    # 这样旧调用方不传这些字段时也能得到明确默认值。
    @staticmethod
    def _insert_task(db, row):
        row = {
            "maturity_policy": "mature-only",
            "release_status": "not-evaluated",
            **row,
        }
        unknown = set(row) - set(COLUMNS)
        if unknown:
            raise ValueError(f"未知训练任务字段：{sorted(unknown)}")
        db.execute(
            f"INSERT INTO training_task ({','.join(COLUMNS)}) "
            f"VALUES ({','.join('?' for _ in COLUMNS)})",
            tuple(row.get(name) for name in COLUMNS),
        )

    # 新开写事务插入一条任务。
    def create(self, row):
        with self.storage.connection(write=True) as db:
            self._insert_task(db, row)

    # 更新任务字段并自动刷新 updated_at。
    # 输入：task_id 任务主键；**fields 需要更新的列。
    # 关键判断：空更新直接返回；字段必须在 COLUMNS 白名单内。
    def update(self, task_id, **fields):
        if not fields:
            return
        unknown = set(fields) - set(COLUMNS)
        if unknown:
            raise ValueError(f"未知训练任务字段：{sorted(unknown)}")
        fields["updated_at"] = utc_now()
        assignments = ", ".join(f"{name}=?" for name in fields)
        with self.storage.connection(write=True) as db:
            db.execute(f"UPDATE training_task SET {assignments} WHERE id=?",
                       (*fields.values(), task_id))

    # 读取数据库原始行（未转换）；任务不存在返回 None。
    def raw(self, task_id):
        with self.storage.connection() as db:
            return db.execute("SELECT * FROM training_task WHERE id=?", (task_id,)).fetchone()

    # 读取并转换为 API 视图；不存在返回 None。
    def get(self, task_id):
        row = self.raw(task_id)
        return _view(row) if row is not None else None

    # 查找与本次请求完全相同的“活跃任务”，用于幂等去重。
    # 输入：数据集版本、算法、指标集、类别策略 JSON、切分预设、成熟策略、
    #       参数 JSON、owner_user_id（None 也可作为等值比较条件）。
    # 关键判断：使用 IS ? 让 NULL 也能正确比较；只在 ACTIVE 状态里查；
    # owner_user_id 参与条件，避免把别人正在跑的任务复用到当前用户名下。
    # 输出：最新一条匹配任务的视图，没有则 None。
    def find_active(self, dataset_version, algorithm, metric_set, class_policy_json=None,
                    split_preset=None, maturity_policy=None, params_json=None,
                    owner_user_id=None):
        placeholders = ",".join("?" for _ in ACTIVE)
        with self.storage.connection() as db:
            row = db.execute(
                "SELECT * FROM training_task WHERE dataset_version=? AND algorithm=? "
                f"AND metric_set=? AND class_policy_json IS ? "
                "AND COALESCE(split_preset,'temporal-70-15-15') IS ? "
                "AND COALESCE(maturity_policy,'mature-only') IS ? "
                "AND params_json IS ? AND owner_user_id IS ? "
                f"AND status IN ({placeholders}) "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
                (dataset_version, algorithm, metric_set, class_policy_json, split_preset,
                 maturity_policy, params_json, owner_user_id, *ACTIVE),
            ).fetchone()
        return _view(row) if row is not None else None

    # 查找某个任务已经创建过的重试子任务。
    # 输入：parent_task_id 原任务 ID；输出：最早创建的子任务视图或 None。
    # 用途：重复点击重试时复用已存在的子任务，避免同一失败任务被无限派生。
    def find_retry_child(self, parent_task_id):
        with self.storage.connection() as db:
            row = db.execute(
                "SELECT * FROM training_task WHERE parent_task_id=? "
                "ORDER BY created_at ASC, id ASC LIMIT 1",
                (parent_task_id,),
            ).fetchone()
        return _view(row) if row is not None else None

    # 在同一事务中创建实验记录、各方法任务以及实验-任务关联表。
    # 输入：row 实验字段字典；tasks 列表元素为 (task_id, task_row 或 None)，
    #       task_row 为 None 表示复用了已有活跃任务，只需建立关联。
    def experiment_create(self, row, tasks):
        unknown = set(row) - set(EXPERIMENT_COLUMNS)
        if unknown:
            raise ValueError(f"未知实验字段：{sorted(unknown)}")
        with self.storage.connection(write=True) as db:
            db.execute(
                f"INSERT INTO training_experiment ({','.join(EXPERIMENT_COLUMNS)}) "
                f"VALUES ({','.join('?' for _ in EXPERIMENT_COLUMNS)})",
                tuple(row.get(name) for name in EXPERIMENT_COLUMNS),
            )
            for task_id, task_row in tasks:
                if task_row is not None:
                    self._insert_task(db, task_row)
                db.execute(
                    "INSERT INTO training_experiment_task (experiment_id, task_id, created_at) "
                    "VALUES (?, ?, ?)",
                    (row["id"], task_id, utc_now()),
                )

    # 读取一条实验原始记录，不存在返回 None。
    def experiment_get(self, experiment_id):
        with self.storage.connection() as db:
            row = db.execute("SELECT * FROM training_experiment WHERE id=?",
                             (experiment_id,)).fetchone()
        return dict(row) if row is not None else None

    # 按配置签名查找实验，用于重复提交同一实验时的幂等复用。
    def experiment_find_signature(self, signature):
        with self.storage.connection() as db:
            return db.execute(
                "SELECT * FROM training_experiment WHERE signature=? "
                "ORDER BY created_at DESC LIMIT 1", (signature,)).fetchone()

    # 分页列出某个用户名下的实验。
    # 输入：owner_user_id 用户名；limit/offset 分页参数。
    # 输出：(rows 原始字典列表, total 总数)。
    # 账户隔离：SQL 里直接以 owner_user_id=? 过滤，用户无法看到其他人的实验。
    def experiment_pages(self, owner_user_id, limit=20, offset=0):
        with self.storage.connection() as db:
            rows = db.execute(
                "SELECT * FROM training_experiment WHERE owner_user_id=? "
                "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (owner_user_id, limit, offset)).fetchall()
            total = db.execute(
                "SELECT COUNT(*) FROM training_experiment WHERE owner_user_id=?",
                (owner_user_id,)).fetchone()[0]
        return [dict(row) for row in rows], total

    # 读取实验下每个原始方法当前应展示的任务尝试。
    # 输入：experiment_id 实验 ID；输出：任务视图列表。
    # 关键 SQL 逻辑：
    # - 每个原始任务可能有多次重试（parent_task_id 链），通过子查询挑一条代表尝试；
    # - 优先取仍在 queued/running 的尝试，其次取 succeeded，最后取其他；
    # - 同样优先级下按 created_at、rowid 倒序取最新；
    # - 最后按实验-任务关联创建顺序返回，保证方法展示顺序稳定。
    def experiment_tasks(self, experiment_id):
        with self.storage.connection() as db:
            rows = db.execute(
                "SELECT t.* FROM training_experiment_task e "
                "JOIN training_task original ON original.id=e.task_id "
                "JOIN training_task t ON t.id=("
                "  SELECT attempt.id FROM training_task attempt WHERE attempt.id=original.id "
                "  OR (attempt.experiment_id=e.experiment_id AND attempt.algorithm=original.algorithm "
                "      AND attempt.parent_task_id IS NOT NULL) "
                "  ORDER BY CASE WHEN attempt.status IN ('queued','running') THEN 0 "
                "    WHEN attempt.status='succeeded' THEN 1 ELSE 2 END, "
                "    attempt.created_at DESC, attempt.rowid DESC LIMIT 1"
                ") WHERE e.experiment_id=? ORDER BY e.created_at, original.rowid", (experiment_id,)
            ).fetchall()
        return [_view(row) for row in rows]

    # 分页列出所有训练任务（管理端视图，不按 owner_user_id 过滤）。
    # 注意：管理端路由通过管理员会话保护；普通用户接口不要直接调用本方法。
    def pages(self, limit=20, offset=0):
        with self.storage.connection() as db:
            rows = db.execute(
                "SELECT * FROM training_task ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            total = db.execute("SELECT COUNT(*) FROM training_task").fetchone()[0]
        return [_view(row) for row in rows], total

    # 计算所有 queued 任务的排队序号（1 开始，按插入顺序 rowid）。
    # 输出：{taskId: 排队位置} 字典，供前端展示。
    def queue_positions(self):
        with self.storage.connection() as db:
            return {
                row[0]: index
                for index, row in enumerate(
                    db.execute("SELECT id FROM training_task WHERE status='queued' ORDER BY rowid"),
                    1,
                )
            }

    # 原子地把 queued 任务切换为 running，并写入开始时间与截止时间。
    # 返回值：True 表示抢占成功；False 表示任务已不在 queued 或已经请求取消。
    # 关键判断：WHERE 条件同时检查 status='queued' 与 cancel_requested_at IS NULL，
    # 避免已取消的任务被工作线程重新启动。
    def start(self, task_id, timeout):
        now = datetime.now(timezone.utc)
        with self.storage.connection(write=True) as db:
            return db.execute(
                "UPDATE training_task SET status='running',stage='training',started_at=?,"
                "deadline_at=?,updated_at=? WHERE id=? AND status='queued' "
                "AND cancel_requested_at IS NULL",
                (
                    now.isoformat(),
                    (now + timedelta(seconds=timeout)).isoformat(),
                    utc_now(),
                    task_id,
                ),
            ).rowcount == 1

    # 记录训练历史（例如神经网络每个 epoch 的损失/指标）。
    # 只在任务仍为 running 且未请求取消时写入，防止取消后的旧线程覆盖最终状态。
    def record_history(self, task_id, history):
        with self.storage.connection(write=True) as db:
            db.execute(
                "UPDATE training_task SET history_json=?,updated_at=? "
                "WHERE id=? AND status='running' AND cancel_requested_at IS NULL",
                (json.dumps(history, ensure_ascii=False, allow_nan=False), utc_now(), task_id),
            )

    # 请求取消任务。
    # 输入：task_id 任务 ID。
    # 行为：
    # - 任务不存在：NOT_FOUND；
    # - 已经 cancelled：幂等返回；
    # - 已经结束（非 ACTIVE）：TASK_NOT_ACTIVE；
    # - 已经请求过取消：幂等返回；
    # - queued 任务：立即改写为 cancelled 并写入错误码/时间；
    # - running 任务：只写 cancel_requested_at，由 _execute 轮询到后停止子进程并 finish。
    def cancel(self, task_id):
        with self.storage.connection(write=True) as db:
            row = db.execute("SELECT * FROM training_task WHERE id=?", (task_id,)).fetchone()
            if row is None:
                raise BaselineError("NOT_FOUND", "训练任务不存在")
            if row["status"] == "cancelled":
                return
            if row["status"] not in ACTIVE:
                raise BaselineError("TASK_NOT_ACTIVE", "训练任务已经结束，请刷新记录")
            if row["cancel_requested_at"]:
                return
            now = utc_now()
            db.execute(
                "UPDATE training_task SET cancel_requested_at=?,updated_at=? WHERE id=?",
                (now, now, task_id),
            )
            if row["status"] == "queued":
                db.execute(
                    "UPDATE training_task SET status='cancelled',stage='cancelled',"
                    "completed_at=?,error_code='TRAINING_CANCELLED',"
                    "error_message='排队训练已取消' WHERE id=?",
                    (now, task_id),
                )

    # 结束任务：写入终态、错误码、错误信息与附加字段。
    # 输入：task_id；status 目标终态；code/message 错误信息；**fields 其他要落库的列。
    # 输出：True 表示成功更新；False 表示任务不存在或已不在 ACTIVE（防止重复终态）。
    # 关键判断：如果 cancel_requested_at 已设置，即使用户/工作线程想写 succeeded/failed，
    # 也强制改写为 cancelled，保证取消语义优先。
    def finish(self, task_id, status, code=None, message=None, **fields):
        with self.storage.connection(write=True) as db:
            row = db.execute("SELECT * FROM training_task WHERE id=?", (task_id,)).fetchone()
            if row is None or row["status"] not in ACTIVE:
                return False
            if row["cancel_requested_at"]:
                status, code, message = "cancelled", "TRAINING_CANCELLED", "训练已取消"
            now = utc_now()
            if status in ("cancelled", "interrupted") and "stage" not in fields:
                fields["stage"] = status
            fields.update(
                status=status,
                error_code=code,
                error_message=message,
                completed_at=now,
                updated_at=now,
            )
            unknown = set(fields) - set(COLUMNS)
            if unknown:
                raise ValueError(f"未知训练任务字段：{sorted(unknown)}")
            assignments = ", ".join(f"{name}=?" for name in fields)
            db.execute(
                f"UPDATE training_task SET {assignments} WHERE id=?",
                (*fields.values(), task_id),
            )
        return True

    # 服务启动恢复：把上次进程遗留的 queued/running 任务标记为终态。
    # 已经请求取消的改为 cancelled；否则改为 interrupted 并提示显式重试。
    # 输出：受影响的行数。
    def interrupted(self):
        placeholders = ",".join("?" for _ in ACTIVE)
        now = utc_now()
        with self.storage.connection(write=True) as db:
            return db.execute(
                "UPDATE training_task SET status=CASE WHEN cancel_requested_at IS NOT NULL "
                "THEN 'cancelled' ELSE 'interrupted' END, stage=CASE WHEN "
                "cancel_requested_at IS NOT NULL THEN 'cancelled' ELSE 'interrupted' END, "
                "error_code=CASE WHEN cancel_requested_at IS NOT NULL THEN 'TRAINING_CANCELLED' "
                "ELSE 'TRAINING_INTERRUPTED' END, error_message=CASE WHEN "
                "cancel_requested_at IS NOT NULL THEN '训练已取消' ELSE "
                "'服务重启时训练尚未完成，请显式重试' END, completed_at=?,updated_at=? "
                f"WHERE status IN ({placeholders})",
                (now, now, *ACTIVE),
            ).rowcount


# 训练任务业务服务：对外提供参数校验、去重、入队、重试、取消、实验管理与评估入口。
# 账户隔离约定：调用方传入 owner_user_id；管理端调用不传（None），普通用户调用传用户名。
class TrainingTaskService:
    def __init__(self, storage=None, catalog=None, artifact_root=None,
                 dataset_root=None, timeout=None, runner=None):
        # storage 负责 SQLite；catalog 负责模型目录与产物登记；artifact_root 是训练产物根目录。
        self.storage = storage if storage is not None else CatalogStorage()
        self.tasks = TrainingTaskStorage(self.storage)
        self.catalog = catalog or ModelCatalog(self.storage, artifact_root)
        self.artifact_root = Path(
            artifact_root if artifact_root is not None else BACKEND / "artifacts").resolve()
        # dataset_root 为空时使用默认数据集登记目录（datasets.load_all 内部处理）。
        self.dataset_root = Path(dataset_root) if dataset_root is not None else None
        self.timeout = (env_positive_int("JIT_TRAINING_TIMEOUT", TRAINING_TIMEOUT)
                        if timeout is None else timeout)
        # runner 可注入测试/自定义执行器；生产环境为 None，会走独立子进程隔离执行。
        self._runner = runner
        self.training = TrainingExecutor(self.catalog, self.artifact_root)
        # _isolated=True 表示没有注入 runner，生产路径会启动 jit_baseline.training_worker 子进程。
        self._isolated = runner is None
        # 单线程执行器：同一时间只执行一个训练任务，其余任务保持 queued 并显示排队位置。
        self._executor = ThreadPoolExecutor(max_workers=1)
        # 可重入锁保护 create/retry/create_experiment 的入队过程，避免重复去重产生竞态。
        self._lock = threading.RLock()
        # 服务关闭标记：入队前检查，执行循环也会轮询它。
        self._closing = threading.Event()

    # 关闭服务：设置关闭标记并等待执行器结束。
    def close(self):
        with self._lock:
            self._closing.set()
        self._executor.shutdown(wait=True)

    # 启动恢复：把遗留活跃任务标记为中断/取消。
    # 存储不可用时（例如库尚未初始化）返回 0，不阻断应用启动。
    def recover(self):
        try:
            return self.tasks.interrupted()
        except BaselineError as exc:
            if exc.code == "STORAGE_UNAVAILABLE":
                return 0
            raise

    # 给任务列表补上排队位置；只有 queued 状态才有 queuePosition。
    def _positions(self, items):
        positions = self.tasks.queue_positions()
        for item in items:
            item["queuePosition"] = (
                positions.get(item["taskId"]) if item["status"] == "queued" else None
            )
        return items

    # 按 ID 查询单个任务；不存在抛 NOT_FOUND，并补上排队位置。
    def get(self, task_id):
        item = self.tasks.get(task_id)
        if item is None:
            raise BaselineError("NOT_FOUND", "训练任务不存在")
        return self._positions([item])[0]

    # 分页查询全部训练任务（管理端列表）。
    # 输入：limit 默认 20（必须 1~100）；offset 不能为负。
    def pages(self, limit=20, offset=0):
        if not 1 <= limit <= 100:
            raise BaselineError("INPUT_INVALID", "limit 必须在 1 到 100 之间")
        if offset < 0:
            raise BaselineError("INPUT_INVALID", "offset 不能为负")
        items, total = self.tasks.pages(limit, offset)
        return {
            "tasks": self._positions(items),
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    # 校验并规范化“单个训练任务”的请求体。
    # 输入：payload 字典；只允许 datasetVersion、method、metricSet、classPolicy、
    #       splitPreset、splitRatios、maturityPolicy、params 这些键。
    # 输出：(datasetVersion, method, metricSet, classPolicy, splitPreset,
    #        maturityPolicy, resolved_params) 七元组。
    # 关键判断：拒绝未知字段；校验方法/指标集/切分/成熟策略/类别策略/参数契约。
    @staticmethod
    def _payload(payload):
        if not isinstance(payload, dict) or set(payload) - {
            "datasetVersion", "method", "metricSet", "classPolicy", "splitPreset",
            "splitRatios", "maturityPolicy", "params",
        }:
            raise BaselineError(
                "INPUT_INVALID",
                "训练任务只接受数据集、方法、指标、类别策略、切分预设、成熟策略和参数覆盖")
        dataset_version = payload.get("datasetVersion")
        method = payload.get("method")
        metric_set = payload.get("metricSet") or "metric-set-v2"
        class_policy = payload.get("classPolicy")
        # resolve_split 会同时校验 splitPreset 与 splitRatios 的组合。
        split_preset = resolve_split(payload.get("splitPreset"), payload.get("splitRatios"))
        maturity_policy = resolve_policy(payload.get("maturityPolicy"))
        if not isinstance(dataset_version, str) or not dataset_version.strip():
            raise BaselineError("INPUT_INVALID", "缺少数据集版本")
        if not isinstance(method, str) or not method.strip():
            raise BaselineError("INPUT_INVALID", "缺少训练方法")
        _method_meta(method)
        get_metric_set(metric_set)
        class_policy = TrainingTaskService._class_policy(class_policy)
        resolved, _ = _method_params(method, payload.get("params"))
        return (dataset_version.strip(), method, metric_set, class_policy, split_preset,
                maturity_policy, resolved)

    # 校验类别不平衡处理策略。
    # 输入：class_policy 为 None 或 {'kind': 'weights' | 'sample', ...}。
    # 输出：原字典；关键判断：kind 只允许两种；sample 的随机种子必须是非负整数（bool 不算）。
    @staticmethod
    def _class_policy(class_policy):
        if class_policy is not None:
            if not isinstance(class_policy, dict) or class_policy.get("kind") not in ("weights", "sample"):
                raise BaselineError("INPUT_INVALID", "classPolicy.kind 必须是 weights 或 sample")
            if class_policy["kind"] == "sample":
                seed = class_policy.get("seed", 0)
                if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
                    raise BaselineError("INPUT_INVALID", "采样种子必须是非负整数")
        return class_policy

    # 读取某个数据集版本的 manifest 并计算 manifest 文件摘要。
    # 输入：dataset_version 数据集版本字符串。
    # 输出：(manifest 字典, manifest 路径, sha256 摘要)。
    # 关键判断：数据集必须在登记表中；错误分别映射为 DATASET_REGISTRY_EMPTY / DATASET_INVALID。
    # 该摘要会写入任务的 manifest_sha256，训练与后续评估都靠它确认数据身份一致。
    def _dataset(self, dataset_version):
        try:
            registered = load_all(self.dataset_root)
        except BaselineError as exc:
            raise BaselineError("DATASET_REGISTRY_EMPTY", str(exc)) from exc
        dataset = registered.get(dataset_version)
        if dataset is None:
            raise BaselineError("DATASET_INVALID", "数据集版本未登记")
        path = Path(dataset["manifestPath"])
        path = path if path.is_absolute() else BACKEND / path
        manifest = load_manifest(path)
        digest = sha256(path.read_bytes())
        return manifest, path, digest

    # 研究类训练任务入队前的统一准入检查。
    # 输入：dataset_version、method、split_preset、maturity_policy，可选已加载 dataset。
    # 关键判断：
    # - 非研究方法直接放行；
    # - 研究方法必须使用带文本旁车的数据集（require_text_dataset）；
    # - 语义方法还要满足 semantic_training.availability 对切分和成熟策略的要求。
    def _research_admission(self, dataset_version, method, split_preset, maturity_policy,
                            dataset=None):
        """计划研究任务前的统一准入：文本旁车、编码器与请求的切分/成熟策略。"""
        if not is_research_method(method):
            return
        from ..research.methods import is_semantic_method
        from ..research.user_training import require_text_dataset

        if dataset is None:
            dataset, _, _ = self._dataset(dataset_version)
        require_text_dataset(dataset)
        if not is_semantic_method(method):
            return
        from ..research import semantic_training

        reason = semantic_training.availability(
            dataset, dataset_root=self.dataset_root, dataset_version=dataset_version,
            split_preset=split_preset, maturity_policy=maturity_policy)
        if reason:
            raise BaselineError("INPUT_SCHEMA_MISMATCH", reason)

    # 只保留“显式偏离默认值且属于方法参数契约”的参数覆盖。
    # 输入：method、params 原始参数；输出：精简后的 overrides 字典。
    # 研究方法不接受覆盖，直接返回空字典；未声明或等于默认值的参数被丢弃，
    # 这样默认参数的任务不会因为客户端多传了默认值而被误判为不同任务。
    @staticmethod
    def _overrides(method, params):
        """只保留与冻结声明不同、且受契约声明的参数键。"""
        if is_research_method(method):
            return {}
        defaults = get_algorithm(method)["params"]
        specs = param_specs(method)
        return {key: value for key, value in (params or {}).items()
                if key in specs and defaults.get(key) != value}

    # 入队前准备数据集：校验 schema 并生成/校验冻结切分预览。
    # 输入：dataset_version、split_preset、maturity_policy。
    # 输出：(相对 manifest 路径, manifest sha256, split_policy 切分策略字典)。
    # 关键判断：数据集 schema 必须在 TRAINING_SCHEMAS 中；切分预览校验失败会直接报错，
    # 从而保证稍后实际训练得到的成员摘要与现在预览/落库的策略一致。
    def _prepare_dataset(self, dataset_version, split_preset, maturity_policy):
        dataset, path, digest = self._dataset(dataset_version)
        if dataset["schemaName"] not in TRAINING_SCHEMAS:
            raise BaselineError("INPUT_SCHEMA_MISMATCH", "数据集 schema 不支持批量训练")
        preview = validate_dataset_split(self.dataset_root, dataset_version, split_preset,
                                         maturity_policy, manifest=dataset)
        return manifest_relative(path), digest, preview["policy"]

    # 构造一条 queued 任务行（先在内存中，不写库也不提交执行器）。
    # 输入：数据集版本/manifest 路径与摘要、方法、指标集、创建人、请求 ID、切分与成熟策略、
    #       可选父任务 ID、类别策略、参数、实验 ID、owner_user_id、切分策略。
    # 输出：(task_id, row 新任务字典 或 None)。
    # 关键判断：先按全部配置维度 + owner_user_id 调 find_active 做幂等去重；
    # 若已有相同的活跃任务，直接返回已有 taskId 和 None，不重复创建也不重复训练。
    # artifact_key 用任务 UUID 前 8 位生成单级安全目录名；owner_user_id 决定账户归属。
    def _plan_task(self, *, dataset_version, manifest_path, digest, method, metric_set,
                   created_by, request_id, split_preset, maturity_policy,
                   parent_task_id=None, class_policy=None, params=None,
                   experiment_id=None, owner_user_id=None, split_policy=None):
        class_policy_json = json.dumps(class_policy, ensure_ascii=False, sort_keys=True) if class_policy else None
        overrides = self._overrides(method, params)
        params_json = (json.dumps(params, ensure_ascii=False, sort_keys=True)
                       if overrides else None)
        active = self.tasks.find_active(dataset_version, method, metric_set, class_policy_json,
                                        split_preset, maturity_policy, params_json,
                                        owner_user_id)
        if active is not None:
            return active["taskId"], None
        task_id = str(uuid.uuid4())
        now = utc_now()
        return task_id, {
            "id": task_id,
            "dataset_version": dataset_version,
            "dataset_manifest": manifest_path,
            "manifest_sha256": digest,
            "algorithm": method,
            "metric_set": metric_set,
            "status": "queued",
            "stage": "queued",
            "parent_task_id": parent_task_id,
            "created_by": created_by,
            "request_id": request_id,
            "artifact_key": f"training-task-{task_id[:8]}",
            "created_at": now,
            "updated_at": now,
            "class_policy_json": class_policy_json,
            "split_preset": split_preset,
            "split_policy_json": (json.dumps(split_policy, ensure_ascii=False, sort_keys=True)
                                  if split_policy is not None else None),
            "maturity_policy": maturity_policy,
            "experiment_id": experiment_id,
            "params_json": params_json,
            "owner_user_id": owner_user_id,
        }

    # 完成一次入队：规范化策略、准备数据、计划任务、写库并提交执行器。
    # 输入：dataset_version、可选 split_preset/maturity_policy 以及其他任务字段。
    # 输出：(任务视图, created 是否新建)。
    # 数据流：解析预设和成熟策略 -> _prepare_dataset -> _plan_task 去重 ->
    #         tasks.create 写入数据库 -> executor.submit 异步执行 -> get 返回最新视图。
    # 调用方必须持有 self._lock（create/retry/create_experiment 都在锁内调用）。
    def _enqueue(self, *, dataset_version, split_preset=None, maturity_policy="mature-only", **task):
        split_preset = resolve_preset(split_preset)
        maturity_policy = resolve_policy(maturity_policy)
        manifest_path, digest, split_policy = self._prepare_dataset(
            dataset_version, split_preset, maturity_policy)
        task_id, row = self._plan_task(
            dataset_version=dataset_version, manifest_path=manifest_path, digest=digest,
            split_preset=split_preset, maturity_policy=maturity_policy,
            split_policy=split_policy, **task,
        )
        if row is not None:
            self.tasks.create(row)
            self._executor.submit(self._execute, task_id)
        return self.get(task_id), row is not None

    # 创建单个训练任务（管理端默认 owner_user_id=None，普通用户传用户名）。
    # 输入：payload 请求体；request_id 幂等/追踪 ID；created_by 创建人；owner_user_id 归属用户。
    # 输出：(任务视图, created 是否新建)。
    def create(self, payload, request_id=None, *, created_by, owner_user_id=None):
        (dataset_version, method, metric_set, class_policy, split_preset,
         maturity_policy, params) = self._payload(payload)
        with self._lock:
            # 服务正在停止时拒绝新任务，避免提交到已关闭的线程池。
            if self._closing.is_set():
                raise BaselineError("TASK_SERVICE_STOPPING", "训练服务正在停止，请稍后重试")
            # 研究类方法必须先通过文本旁车/语义可用性准入。
            self._research_admission(dataset_version, method, split_preset, maturity_policy)
            return self._enqueue(
                dataset_version=dataset_version,
                method=method,
                metric_set=metric_set,
                created_by=created_by,
                request_id=request_id,
                class_policy=class_policy,
                split_preset=split_preset,
                maturity_policy=maturity_policy,
                params=params,
                owner_user_id=owner_user_id,
            )

    # 重试一个失败/取消/中断的任务。
    # 输入：task_id 原任务 ID；request_id；created_by 当前操作人。
    # 输出：(任务视图, created 是否新建)。
    # 关键判断：
    # - 只有 RETRYABLE 状态可重试；
    # - 如果原任务属于多方法实验，先找到该实验该方法的当前代表尝试，
    #   若当前代表已成功/仍在运行，则直接返回该尝试，不再派生；
    # - 若已存在重试子任务（parent_task_id 指向原任务），复用并返回；
    # - 重新执行研究准入，并复制原任务的配置、实验 ID 和 owner_user_id，
    #   保证重试不会把任务归属改给其他人。
    def retry(self, task_id, request_id=None, *, created_by):
        with self._lock:
            if self._closing.is_set():
                raise BaselineError("TASK_SERVICE_STOPPING", "训练服务正在停止，请稍后重试")
            source = self.get(task_id)
            if source["status"] not in RETRYABLE:
                raise BaselineError("TASK_NOT_RETRYABLE", "只有失败、取消或中断的训练任务可以重试")
            if source["experimentId"]:
                current = next((task for task in self.tasks.experiment_tasks(source["experimentId"])
                                if task["method"] == source["method"]), source)
                if current["status"] not in RETRYABLE:
                    return self.get(current["taskId"]), False
                source = current
            existing = self.tasks.find_retry_child(source["taskId"])
            if existing is not None:
                return existing, False
            self._research_admission(source["datasetVersion"], source["method"],
                                     source.get("splitPreset") or "temporal-70-15-15",
                                     source.get("maturityPolicy") or "mature-only")
            return self._enqueue(
                dataset_version=source["datasetVersion"],
                method=source["method"],
                metric_set=source["metricSet"],
                created_by=created_by,
                request_id=request_id,
                parent_task_id=source["taskId"],
                class_policy=source.get("classPolicy"),
                split_preset=source.get("splitPreset"),
                maturity_policy=source.get("maturityPolicy"),
                params=source.get("parameters"),
                experiment_id=source.get("experimentId"),
                owner_user_id=source.get("ownerUserId"),
            )

    # 取消任务并返回取消后的任务视图。
    def cancel(self, task_id):
        self.tasks.cancel(task_id)
        return self.get(task_id)

    # 单个多方法实验最多允许的方法数量。
    MAX_EXPERIMENT_METHODS = 8

    # 校验并规范化“多方法实验”的请求体。
    # 输入：payload 字典；只允许 datasetVersion、metricSet、classPolicy、splitPreset、
    #       splitRatios、maturityPolicy、methods 这些键。
    # 输出：(datasetVersion, metricSet, classPolicy, splitPreset, maturityPolicy, items) 六元组；
    #       items 是 [{'method': 方法名, 'params': 规范化参数}] 列表。
    # 关键判断：至少 1 个、最多 8 个方法；方法名不能重复；每个方法只接受 method/params 两键；
    # 方法和参数都必须通过 _method_meta / _method_params 校验。
    @staticmethod
    def _experiment_payload(payload):
        allowed = {"datasetVersion", "metricSet", "classPolicy", "splitPreset", "splitRatios",
                   "maturityPolicy", "methods"}
        if not isinstance(payload, dict) or set(payload) - allowed:
            raise BaselineError(
                "INPUT_INVALID",
                "实验只接受数据集、指标、类别策略、切分、成熟策略和方法")
        dataset_version = payload.get("datasetVersion")
        if not isinstance(dataset_version, str) or not dataset_version.strip():
            raise BaselineError("INPUT_INVALID", "缺少数据集版本")
        metric_set = payload.get("metricSet") or "metric-set-v2"
        get_metric_set(metric_set)
        class_policy = TrainingTaskService._class_policy(payload.get("classPolicy"))
        split_preset = resolve_split(payload.get("splitPreset"), payload.get("splitRatios"))
        maturity_policy = resolve_policy(payload.get("maturityPolicy"))
        methods = payload.get("methods")
        if not isinstance(methods, list) or not methods:
            raise BaselineError("INPUT_INVALID", "实验至少需要一个训练方法")
        if len(methods) > TrainingTaskService.MAX_EXPERIMENT_METHODS:
            raise BaselineError("INPUT_INVALID", f"一次实验最多 {TrainingTaskService.MAX_EXPERIMENT_METHODS} 个方法")
        items, seen = [], set()
        for entry in methods:
            if not isinstance(entry, dict) or set(entry) - {"method", "params"}:
                raise BaselineError("INPUT_INVALID", "每个方法只接受 method 和 params")
            method = entry.get("method")
            if not isinstance(method, str) or not method.strip():
                raise BaselineError("INPUT_INVALID", "缺少训练方法")
            if method in seen:
                raise BaselineError("INPUT_INVALID", f"方法重复：{method}")
            seen.add(method)
            _method_meta(method)
            resolved, _ = _method_params(method, entry.get("params"))
            items.append({"method": method, "params": resolved})
        return (dataset_version.strip(), metric_set, class_policy, split_preset,
                maturity_policy, items)

    # 计算实验配置签名，用于识别“同一用户重复提交完全相同的实验”。
    # 输入：数据集版本与 manifest 摘要、指标集、类别策略、切分预设、成熟策略、
    #       方法及参数列表、owner_user_id。
    # 输出：规范化 JSON 的 SHA-256 十六进制字符串。
    # 关键判断：签名包含 owner_user_id，因此不同用户的相同配置不会被当成同一实验，
    # 这与账户隔离一致；也不包含 request_id，避免每次请求都生成新签名。
    def _experiment_signature(self, dataset_version, digest, metric_set, class_policy,
                              split_preset, maturity_policy, items, owner_user_id=None):
        record = {
            "datasetVersion": dataset_version,
            "manifestSha256": digest,
            "metricSet": metric_set,
            "splitPreset": split_preset,
            "maturityPolicy": maturity_policy,
            "classPolicy": class_policy,
            "ownerUserId": owner_user_id,
            "methods": [{"method": item["method"], "params": item["params"]} for item in items],
        }
        return sha256(json.dumps(record, sort_keys=True, ensure_ascii=False,
                                 separators=(",", ":")).encode("utf-8"))

    # 把实验数据库行组装成 API 视图。
    # 输入：row training_experiment 原始行。
    # 输出：包含实验配置、ownerUserId、status、statusCounts 和 tasks 的字典。
    # 关键判断：
    # - 聚合状态：有活跃任务时为 running/queued；无任务为 empty；全部成功为 succeeded；
    #   没有成功且存在 failed 为 failed，其次 interrupted，其次 cancelled；部分成功为 partial；
    # - maturityPolicy 取第一个任务的值展示；ownerUserId 仅在列存在时读取，兼容旧库表结构。
    def _experiment_view(self, row):
        tasks = self._positions(self.tasks.experiment_tasks(row["id"]))
        counts = {status: 0 for status in ("queued", "running", "succeeded", "failed",
                                           "cancelled", "interrupted")}
        for task in tasks:
            counts[task["status"]] = counts.get(task["status"], 0) + 1
        if any(task["status"] in ACTIVE for task in tasks):
            status = "running" if any(task["status"] == "running" for task in tasks) else "queued"
        elif not tasks:
            status = "empty"
        elif counts["succeeded"] == len(tasks):
            status = "succeeded"
        elif counts["succeeded"] == 0:
            status = ("failed" if counts["failed"] else
                      "interrupted" if counts["interrupted"] else "cancelled")
        else:
            status = "partial"
        return {
            "experimentId": row["id"],
            "datasetVersion": row["dataset_version"],
            "datasetManifest": row["dataset_manifest"],
            "manifestSha256": row["manifest_sha256"],
            "metricSet": row["metric_set"],
            "splitPreset": row["split_preset"],
            "maturityPolicy": tasks[0]["maturityPolicy"] if tasks else "mature-only",
            "classPolicy": json.loads(row["class_policy_json"]) if row["class_policy_json"] else None,
            "seed": row["seed"],
            "requestId": row["request_id"],
            "createdBy": row["created_by"],
            # 普通用户通过 user_api 按 ownerUserId == 用户名 判断实验归属；
            # 管理员实验该字段为 None。
            "ownerUserId": row["owner_user_id"] if "owner_user_id" in row.keys() else None,
            "createdAt": row["created_at"],
            "status": status,
            "statusCounts": counts,
            "tasks": tasks,
        }

    # 普通用户训练资源配额常量。
    MAX_USER_METHODS = 4
    MAX_USER_EPOCHS = 50
    MAX_USER_TREES = 300
    MAX_USER_ITER = 3000
    MAX_USER_DEPTH = 16

    # 对普通用户施加训练参数与并发上限；管理员任务 owner_user_id 为 None 直接跳过。
    # 输入：owner_user_id 用户名或 None；items 方法列表（每项含 params）。
    # 关键判断：
    # - 一次实验最多 4 个方法；
    # - epochs <= 50、n_estimators <= 300、max_iter <= 3000、max_depth <= 16；
    # - 同一用户同时最多有 1 个活跃实验（按 DISTINCT experiment_id 统计 queued/running 任务）。
    # 注意：这里只检查限额，真正的归属校验由路由层 _owned_experiment/_owned_task 完成。
    def _check_user_limits(self, owner_user_id, items):
        if not owner_user_id:
            return
        if len(items) > self.MAX_USER_METHODS:
            raise BaselineError("QUOTA_EXCEEDED",
                                f"普通用户一次最多 {self.MAX_USER_METHODS} 个方法")
        for item in items:
            params = item["params"]
            if params.get("epochs", 0) > self.MAX_USER_EPOCHS:
                raise BaselineError("QUOTA_EXCEEDED",
                                    f"普通用户 epochs 不能超过 {self.MAX_USER_EPOCHS}")
            if params.get("n_estimators", 0) > self.MAX_USER_TREES:
                raise BaselineError("QUOTA_EXCEEDED",
                                    f"普通用户树的数量不能超过 {self.MAX_USER_TREES}")
            if params.get("max_iter", 0) > self.MAX_USER_ITER:
                raise BaselineError("QUOTA_EXCEEDED",
                                    f"普通用户 max_iter 不能超过 {self.MAX_USER_ITER}")
            if params.get("max_depth", 0) > self.MAX_USER_DEPTH:
                raise BaselineError("QUOTA_EXCEEDED",
                                    f"普通用户树深度不能超过 {self.MAX_USER_DEPTH}")
        with self.storage.connection() as db:
            active = db.execute(
                "SELECT COUNT(DISTINCT experiment_id) FROM training_task "
                "WHERE owner_user_id=? AND experiment_id IS NOT NULL "
                "AND status IN ('queued','running')", (owner_user_id,)).fetchone()[0]
        if active >= 1:
            raise BaselineError("QUOTA_EXCEEDED", "同一时间只能运行一个实验，请等待当前实验结束")

    # 创建一个多方法训练实验。
    # 输入：payload 实验请求体；request_id 追踪 ID；created_by 创建人；owner_user_id 归属用户。
    # 输出：(实验视图, created 是否产生了新任务)。
    # 数据流：
    # 1) 校验请求体得到数据集、指标、切分、成熟策略与各方法配置；
    # 2) 研究方法需校验文本数据集并逐个通过 _research_admission；
    # 3) 准备数据集并计算实验签名；
    # 4) 若同签名实验仍存在且所有任务均活跃，直接返回旧实验（幂等）；
    # 5) 对普通用户检查资源配额；
    # 6) 为每个方法 _plan_task（可与已有活跃任务去重），在同一事务创建实验和任务关联；
    # 7) 只对新建任务提交执行器，最后返回最新实验视图。
    def create_experiment(self, payload, request_id=None, *, created_by, owner_user_id=None):
        dataset_version, metric_set, class_policy, split_preset, maturity_policy, items = (
            self._experiment_payload(payload))
        with self._lock:
            if self._closing.is_set():
                raise BaselineError("TASK_SERVICE_STOPPING", "训练服务正在停止，请稍后重试")
            research = [item["method"] for item in items if is_research_method(item["method"])]
            if research:
                from ..research.user_training import require_text_dataset

                dataset, _, _ = self._dataset(dataset_version)
                require_text_dataset(dataset)
                for method in research:
                    self._research_admission(dataset_version, method, split_preset,
                                             maturity_policy, dataset=dataset)
            manifest_path, digest, split_policy = self._prepare_dataset(
                dataset_version, split_preset, maturity_policy)
            signature = self._experiment_signature(dataset_version, digest, metric_set,
                                                   class_policy, split_preset,
                                                   maturity_policy, items,
                                                   owner_user_id)
            existing = self.tasks.experiment_find_signature(signature)
            if existing is not None:
                view = self._experiment_view(existing)
                if view["tasks"] and all(task["status"] in ACTIVE for task in view["tasks"]):
                    return view, False
            self._check_user_limits(owner_user_id, items)
            experiment_id = str(uuid.uuid4())
            now = utc_now()
            tasks = [
                self._plan_task(
                    dataset_version=dataset_version, manifest_path=manifest_path, digest=digest,
                    method=item["method"], metric_set=metric_set,
                    created_by=created_by, request_id=request_id,
                    class_policy=class_policy, split_preset=split_preset,
                    maturity_policy=maturity_policy, params=item["params"],
                    experiment_id=experiment_id, owner_user_id=owner_user_id,
                    split_policy=split_policy,
                )
                for item in items
            ]
            self.tasks.experiment_create({
                "id": experiment_id,
                "dataset_version": dataset_version,
                "dataset_manifest": manifest_path,
                "manifest_sha256": digest,
                "metric_set": metric_set,
                "split_preset": split_preset,
                "class_policy_json": (json.dumps(class_policy, ensure_ascii=False, sort_keys=True)
                                      if class_policy else None),
                "seed": DEFAULT_EXPERIMENT_SEED,
                "signature": signature,
                "request_id": request_id,
                "created_by": created_by,
                "created_at": now,
                "owner_user_id": owner_user_id,
            }, tasks)
            new_tasks = [task_id for task_id, row in tasks if row is not None]
            for task_id in new_tasks:
                self._executor.submit(self._execute, task_id)
            return self._experiment_view(self.tasks.experiment_get(experiment_id)), bool(new_tasks)

    # 按 ID 查询实验视图；不存在抛 NOT_FOUND。
    def get_experiment(self, experiment_id):
        row = self.tasks.experiment_get(experiment_id)
        if row is None:
            raise BaselineError("NOT_FOUND", "训练实验不存在")
        return self._experiment_view(row)

    # 分页列出某个用户名下的实验。
    # 输入：owner_user_id 用户名；limit 1~100；offset 非负。
    # 账户隔离：底层 experiment_pages 直接用 owner_user_id=? 过滤，不返回其他用户的实验。
    def experiments(self, owner_user_id, limit=20, offset=0):
        if not 1 <= limit <= 100:
            raise BaselineError("INPUT_INVALID", "limit 必须在 1 到 100 之间")
        if offset < 0:
            raise BaselineError("INPUT_INVALID", "offset 不能为负")
        rows, total = self.tasks.experiment_pages(owner_user_id, limit, offset)
        return {"experiments": [self._experiment_view(row) for row in rows],
                "total": total, "limit": limit, "offset": offset}

    # 生成实验内多方法的比较表。
    # 输入：experiment_id 实验 ID；输出：training-experiment-comparison-v1 字典。
    # 关键判断：
    # - 每行汇总方法、状态、指标、参数、训练耗时、模型/产物 ID、分区成员摘要等；
    # - 只有所有成功任务的 (manifestSha256, splitPreset, metricSet, classPolicy) 指纹
    #   以及 splitMemberSha256 都一致时 comparable=True，否则只作状态记录并给出提示。
    def compare_experiment(self, experiment_id):
        view = self.get_experiment(experiment_id)
        rows = []
        for task in view["tasks"]:
            performance = task.get("trainingPerformance") or {}
            algorithm = _method_meta(task["method"])
            rows.append({
                "taskId": task["taskId"],
                "method": task["method"],
                "methodName": algorithm["label"],
                "category": algorithm["category"],
                "parameters": task.get("parameters"),
                "status": task["status"],
                "stage": task["stage"],
                "error": task.get("error"),
                "metrics": task.get("metrics"),
                "metricsByPartition": task.get("metricsByPartition"),
                "trainingSeconds": performance.get("durationSeconds"),
                "runId": task.get("runId"),
                "artifactRunId": task.get("artifactRunId"),
                "modelId": task.get("modelId"),
                "manifestSha256": task["manifestSha256"],
                "splitMemberSha256": split_member_sha(task),
                "splitPreset": task.get("splitPreset"),
                "maturityPolicy": task.get("maturityPolicy"),
                "classPolicy": task.get("classPolicy"),
                "metricSet": task["metricSet"],
            })
        successful = [row for row in rows if row["status"] == "succeeded"]
        fingerprints = {(row["manifestSha256"], row["splitPreset"], row["metricSet"],
                         json.dumps(row["classPolicy"], sort_keys=True)) for row in successful}
        member_sets = {row["splitMemberSha256"] for row in successful if row["splitMemberSha256"]}
        comparable = len(fingerprints) <= 1 and len(member_sets) <= 1
        notes = []
        if len(successful) < 2:
            notes.append("成功子任务少于两个，比较表仅作状态记录")
        if not comparable:
            notes.append("成功子任务的数据或切分身份不同，不可直接比较")
        return {
            "format": "training-experiment-comparison-v1",
            "experimentId": view["experimentId"],
            "datasetVersion": view["datasetVersion"],
            "manifestSha256": view["manifestSha256"],
            "metricSet": view["metricSet"],
            "splitPreset": view["splitPreset"],
            "maturityPolicy": view["maturityPolicy"],
            "classPolicy": view["classPolicy"],
            "seed": view["seed"],
            "status": view["status"],
            "comparable": comparable,
            "notes": notes,
            "methods": rows,
        }

    # 阈值评估入口：取实验视图，交给 training_evaluation.evaluate_thresholds。
    # 输入：experiment_id 实验 ID；request 包含 taskIds 与阈值策略。
    # 输出：training-threshold-evaluation-v1 字典；实验不存在则 NOT_FOUND。
    # 说明：本方法只读任务记录与冻结产物，不会修改任务或重新训练。
    def evaluate_experiment_thresholds(self, experiment_id, request):
        return evaluate_thresholds(self.get_experiment(experiment_id), request, self.artifact_root)

    # 执行“用户研究方法”（JITLine / DeepJIT / 语义方法）的训练任务。
    # 输入：task_id 任务 ID；item 数据库原始行。
    # 说明：
    # - 语义方法走 semantic_training.run 并支持进度回调写作 progress_json；
    # - 非语义研究方法走 research.user_training.run，并记录训练历史；
    # - 结果与内置训练类似写入 metrics / metricsByPartition / split / maturity 等列，
    #   但不会写 release 资格报告（仅内置 TrainingExecutor 路径会写发布资格报告）。
    def _run_research(self, task_id, item):
        from ..research.methods import is_semantic_method
        from ..research.user_training import run as run_research

        # 数据集 manifest 路径可能是相对仓库后端的路径，统一解析成绝对路径。
        manifest_path = Path(item["dataset_manifest"])
        manifest_path = manifest_path if manifest_path.is_absolute() else BACKEND / manifest_path
        self.tasks.update(task_id, stage="training")
        try:
            # 训练历史回调：通过 record_history 写入任务行，供前端轮询显示。
            def publish_history(history):
                self.tasks.record_history(task_id, dict(history, complete=False,
                                                        method=item["algorithm"]))

            if is_semantic_method(item["algorithm"]):
                from ..research import semantic_training

                # 语义方法会先编码再训练，进度里记录 phase 与进度百分比。
                def publish_progress(progress):
                    phase = progress.get("phase")
                    self.tasks.update(
                        task_id,
                        stage="encoding" if phase == "encoding" else "training",
                        progress_json=json.dumps(progress, ensure_ascii=False,
                                                 sort_keys=True),
                    )

                result = semantic_training.run(
                    manifest_path, item["algorithm"], artifact_root=self.artifact_root,
                    output_key=item["artifact_key"],
                    split_preset=item["split_preset"] or "temporal-70-15-15",
                    progress_callback=publish_progress,
                )
                # 语义方法额外保存方案列表与编码器信息，便于卡片展示。
                extra_fields = {
                    "schemes_json": json.dumps(result.get("schemes"), ensure_ascii=False,
                                               sort_keys=True),
                    "encoder_json": json.dumps(result.get("encoder"), ensure_ascii=False,
                                               sort_keys=True),
                }
            else:
                result = run_research(
                    manifest_path, item["algorithm"], artifact_root=self.artifact_root,
                    output_key=item["artifact_key"],
                    split_preset=item["split_preset"] or "temporal-70-15-15",
                    history_callback=publish_history,
                )
                extra_fields = {}
            # 训练成功：把结果写回任务行。注意 artifact_key 在入队时已确定，
            # 这里保存 artifact_run_id（研究包为 manifest 哈希）和 feature_schema_version。
            self.tasks.finish(
                task_id, "succeeded", None, None, stage="completed",
                artifact_run_id=result.get("artifactRunId"),
                feature_schema_version=result.get("featureSchemaVersion"),
                metrics_json=json.dumps(result.get("metrics"), ensure_ascii=False,
                                        sort_keys=True),
                metrics_by_partition_json=json.dumps(result.get("metricsByPartition"),
                                                     ensure_ascii=False, sort_keys=True),
                split_json=json.dumps(result.get("split"), ensure_ascii=False, sort_keys=True),
                split_policy_json=json.dumps(result.get("splitPolicy"), ensure_ascii=False,
                                             sort_keys=True),
                data_scale_json=json.dumps(result.get("dataScale"), ensure_ascii=False,
                                           sort_keys=True),
                training_performance_json=json.dumps(result.get("trainingPerformance"),
                                                     ensure_ascii=False, sort_keys=True),
                history_json=(json.dumps(result.get("trainingHistory"), ensure_ascii=False,
                                         sort_keys=True)
                              if result.get("trainingHistory") else None),
                maturity_json=json.dumps(result.get("maturity"), ensure_ascii=False,
                                         sort_keys=True),
                progress_json=None,
                **extra_fields,
            )
        except BaselineError as exc:
            self.tasks.finish(task_id, "failed", exc.code, str(exc))
        except Exception:
            self.tasks.finish(task_id, "failed", "INTERNAL_ERROR",
                              "研究训练过程中出现未预期错误，请重试或联系维护者")

    # 在工作进程中真正执行一个训练任务（内置算法或研究方法）。
    # 输入：task_id 任务 ID。
    # 流程：读取数据库行 -> 分派研究方法 -> 内置算法调用 TrainingExecutor.run ->
    #       校验训练得到的冻结分区摘要与入队预览一致 -> 生成发布资格报告 ->
    #       把指标/切分/成熟策略/产物 ID 等写入任务行并标记 succeeded。
    # 关键判断：
    # - register=True 仅用于单任务（非多方法实验），实验任务需后续显式登记模型；
    # - include_threshold_preview=True 只在生产路径（未注入 runner）开启，
    #   它会保存 validation.thresholdPreview，供训练后阈值评估使用；
    # - 若训练实际分区成员摘要与入队时预览不一致，直接失败并停止发布模型。
    def _run(self, task_id):
        item = self.tasks.raw(task_id)
        if item is None:
            return
        if is_research_method(item["algorithm"]):
            return self._run_research(task_id, item)
        # manifest 路径可能存的是相对后端目录的相对路径，这里统一解析。
        manifest_path = Path(item["dataset_manifest"])
        manifest_path = manifest_path if manifest_path.is_absolute() else BACKEND / manifest_path
        try:
            runner = self._runner or self.training.run
            # 组装传给 TrainingExecutor.run 的可选参数：类别策略、切分预设、
            # 成熟策略，以及经过白名单过滤的参数覆盖。
            extra = {}
            if item["class_policy_json"]:
                extra["class_policy"] = json.loads(item["class_policy_json"])
            extra["split_preset"] = item["split_preset"] or "temporal-70-15-15"
            extra["maturity_policy"] = item["maturity_policy"] or "mature-only"
            if item["params_json"]:
                overrides = self._overrides(item["algorithm"],
                                            json.loads(item["params_json"]))
                if overrides:
                    extra["params"] = overrides
            # 多方法实验只产出并校验运行；显式登记由管理员在实验登记页完成。
            extra["register"] = item["experiment_id"] is None
            # 生产路径开启验证集阈值预览，让训练后的阈值评估有数据可用。
            if self._runner is None:
                extra["include_threshold_preview"] = True
            # 深度模型训练较慢，最多每秒回写一次训练历史，避免频繁写库。
            if self._runner is None and get_algorithm(item["algorithm"])["category"] == "deep":
                last_report = None

                def publish_history(history):
                    nonlocal last_report
                    now = time.monotonic()
                    if (last_report is None or now - last_report >= 1
                            or len(history["entries"]) == history["epochs"]):
                        self.tasks.record_history(
                            task_id, dict(history, complete=False, method=item["algorithm"]))
                        last_report = now

                extra["history_callback"] = publish_history
            result = runner(
                manifest_path,
                item["algorithm"],
                item["metric_set"],
                output_key=item["artifact_key"],
                channel="training-task",
                request_id=item["request_id"],
                **extra,
            )
            result = dict(result)
            # snapshot 是内存对象，不写入数据库。
            result.pop("snapshot", None)
            # 校验实际训练使用的冻结分区成员与入队时预览的 splitPolicy 一致，
            # 防止训练数据被替换或切分规则漂移后仍然发布模型。
            expected_split = (json.loads(item["split_policy_json"])
                              if "split_policy_json" in item.keys()
                              and item["split_policy_json"] else None)
            actual_split = result.get("splitPolicy")
            expected_members = (expected_split or {}).get("memberSha256")
            actual_members = (actual_split or {}).get("memberSha256")
            if expected_members and actual_members != expected_members:
                raise BaselineError(
                    "SPLIT_MEMBER_MISMATCH",
                    "训练实际分区成员与预览摘要不一致，已停止发布模型",
                )
            # 训练产物存在时生成发布资格报告（标签成熟度、数据规模等门槛）。
            # 生成失败不会中断任务成功，但会把 release_status 标成 unqualified 并记录错误。
            release_report = None
            release_status = "not-evaluated"
            release_report_id = None
            release_error = None
            artifact_dir = self.artifact_root / result["artifactKey"]
            if artifact_dir.is_dir():
                from ..release_qualification import write_release_report
                try:
                    release_report, _ = write_release_report(
                        artifact_dir,
                    )
                    release_status = release_report["status"]
                    release_report_id = release_report["reportId"]
                except BaselineError as exc:
                    release_status = "unqualified"
                    release_error = {"code": exc.code, "message": str(exc)}
            # 如果 runner 返回了类别策略摘要，单独写回该列。
            if result.get("classPolicy") is not None:
                self.tasks.update(task_id, class_policy_summary_json=json.dumps(
                    result["classPolicy"], ensure_ascii=False, sort_keys=True))
            maturity_json = (
                json.dumps(result["maturity"], ensure_ascii=False, sort_keys=True)
                if result.get("maturity") is not None else None
            )
            split_policy_json = (
                json.dumps(result["splitPolicy"], ensure_ascii=False, sort_keys=True)
                if result.get("splitPolicy") is not None else None
            )
            # 任务成功的完整落库：产物与模型身份、指标、切片与成熟策略、发布资格、训练历史。
            # 训练后阈值评估会读取 metrics_by_partition_json（含 thresholdPreview）与
            # split_policy_json（含 memberSha256）。
            self.tasks.finish(
                task_id,
                "succeeded",
                None,
                None,
                stage="completed",
                artifact_run_id=result["artifactRunId"],
                run_id=result["runId"],
                model_id=result["modelId"],
                feature_schema_version=result["featureSchemaVersion"],
                metrics_json=json.dumps(
                    result["metrics"], ensure_ascii=False, sort_keys=True, allow_nan=False
                ),
                metrics_by_partition_json=json.dumps(
                    result.get("metricsByPartition"), ensure_ascii=False,
                    sort_keys=True, allow_nan=False),
                split_json=json.dumps(
                    result.get("split"), ensure_ascii=False, sort_keys=True, allow_nan=False),
                split_rule=result.get("splitRule"),
                data_scale_json=json.dumps(
                    result.get("dataScale"), ensure_ascii=False,
                    sort_keys=True, allow_nan=False),
                training_performance_json=json.dumps(
                    result.get("trainingPerformance"), ensure_ascii=False,
                    sort_keys=True, allow_nan=False),
                split_policy_json=split_policy_json,
                maturity_json=maturity_json,
                release_policy=(release_report["assessment"]["policy"]["id"]
                                if release_report else None),
                release_status=release_status,
                release_report_id=release_report_id,
                release_json=json.dumps(
                    release_report if release_report else {"error": release_error},
                    ensure_ascii=False, sort_keys=True, allow_nan=False,
                ),
                history_json=(json.dumps(result["trainingHistory"], ensure_ascii=False,
                                         sort_keys=True, allow_nan=False)
                              if result.get("trainingHistory") is not None else None),
            )
        except BaselineError as exc:
            self.tasks.finish(task_id, "failed", exc.code, str(exc))
        except Exception:
            self.tasks.finish(
                task_id,
                "failed",
                "INTERNAL_ERROR",
                "训练过程中出现未预期错误，请重试或联系维护者",
            )

    # 执行器线程入口：负责启动、隔离、监控与终止训练任务。
    # 输入：task_id 任务 ID。
    # 流程：
    # 1) 服务正在关闭 -> 任务标记 interrupted；
    # 2) tasks.start 原子抢占 queued 任务并写入 deadline；
    # 3) 非隔离模式（注入 runner 的测试/自定义模式）直接在当前线程 _run；
    # 4) 生产隔离模式创建临时工作目录并启动 OwnedProcess 子进程，
    #    每 0.1 秒轮询：服务关闭、取消请求、任务已非 ACTIVE、超时、子进程退出；
    # 5) finally 确保关闭子进程，避免遗留孤儿进程。
    def _execute(self, task_id):
        process = None
        try:
            if self._closing.is_set():
                self.tasks.finish(
                    task_id, "interrupted", "TRAINING_INTERRUPTED", "服务已停止，请重试"
                )
                return
            if not self.tasks.start(task_id, self.timeout):
                return
            if not self._isolated:
                self._run(task_id)
                return
            with tempfile.TemporaryDirectory(prefix="jit-training-") as work:
                try:
                    # 子进程通过数据库和 artifactRoot 读写状态，任务 ID 与工作目录由命令行参数传入。
                    process = OwnedProcess(
                        worker_command(),
                        {
                            "database": str(self.storage.path),
                            "artifactRoot": str(self.artifact_root),
                            "taskId": task_id,
                            "workRoot": str(work),
                        },
                        cwd=BACKEND,
                    )
                    while True:
                        item = self.get(task_id)
                        if self._closing.is_set():
                            process.close()
                            self.tasks.finish(
                                task_id,
                                "interrupted",
                                "TRAINING_INTERRUPTED",
                                "服务已停止，请重试",
                            )
                            return
                        if item["cancelRequestedAt"]:
                            process.close()
                            self.tasks.finish(
                                task_id, "cancelled", "TRAINING_CANCELLED", "训练已取消"
                            )
                            return
                        if item["status"] not in ACTIVE:
                            return
                        if datetime.now(timezone.utc) >= datetime.fromisoformat(
                                item["deadlineAt"]):
                            process.close()
                            self.tasks.finish(
                                task_id,
                                "failed",
                                "TRAINING_TIMEOUT",
                                "训练超过执行时限，已停止",
                            )
                            return
                        if process.poll() is not None:
                            # 子进程自己退出但任务行仍为 ACTIVE：说明 worker 异常退出，
                            # 没有机会在 _run 中写终态，这里兜底标记失败。
                            self.tasks.finish(
                                task_id,
                                "failed",
                                "TRAINING_WORKER_EXITED",
                                "训练进程意外退出，请重试",
                            )
                            return
                        self._closing.wait(0.1)
                finally:
                    if process is not None:
                        process.close()
        except Exception:
            self.tasks.finish(
                task_id,
                "failed",
                "TRAINING_WORKER_EXITED",
                "训练进程无法继续，请重试",
            )
