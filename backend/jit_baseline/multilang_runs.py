"""运行目录契约：多语言方法矩阵只从真实运行产物派生。

每个运行目录保存 `run.json`、`metrics.json`、`predictions.jsonl`、
`environment.json` 和 `run.log`；行级运行追加 `line-predictions.jsonl`。
失败运行同样落盘，相同材料与配置生成相同运行标识，非空目录默认拒绝覆盖。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .author_repro.common import (digest_json, environment, utc_now,
                                  write_json, write_jsonl)
from .config import BACKEND
from .data import BaselineError, sha256

RUN_SCHEMA = "multilanguage-method-run-v1"
RUN_ROOT = BACKEND / "artifacts" / "multilang" / "runs"
RUN_FILE = "run.json"
METRICS_FILE = "metrics.json"
PREDICTIONS_FILE = "predictions.jsonl"
LINE_PREDICTIONS_FILE = "line-predictions.jsonl"
ENVIRONMENT_FILE = "environment.json"
LOG_FILE = "run.log"


def _identity(method: str, language: str, dataset_variant: str | None,
              material_hashes: dict, config: dict, split: dict, seed: int,
              command: list[str], source_run: str | None) -> dict:
    return {
        "schema": RUN_SCHEMA,
        "method": method,
        "language": language,
        "datasetVariant": dataset_variant,
        "materialHashes": material_hashes,
        "config": config,
        "split": split,
        "seed": seed,
        "command": command,
        "sourceRun": source_run,
    }


def start_run(method: str, language: str, *, dataset_variant: str | None,
              smoke_type: str, author_protocol: bool, material_hashes: dict,
              config: dict, split: dict, seed: int, command: list[str],
              root: str | Path | None = None, resume: bool = False,
              source_run: str | None = None,
              extra: dict | None = None) -> dict:
    """创建或复用运行目录；返回运行记录（含 `directory`）。"""
    if smoke_type not in ("a", "b", "c"):
        raise BaselineError("MULTILANG_RUN_INVALID", f"未知 smokeType：{smoke_type}")
    base = Path(root) if root is not None else RUN_ROOT
    identity = _identity(method, language, dataset_variant, material_hashes,
                         config, split, seed, list(command), source_run)
    run_id = digest_json(identity)[:20]
    directory = base / language / method / run_id
    run_path = directory / RUN_FILE
    if directory.exists() and any(directory.iterdir()):
        if not resume:
            raise BaselineError(
                "MULTILANG_RUN_EXISTS",
                f"运行目录已存在且非空，拒绝覆盖：{directory}")
        if not run_path.is_file():
            raise BaselineError(
                "MULTILANG_RUN_INVALID", f"续跑目录缺少 {RUN_FILE}：{directory}")
        record = json.loads(run_path.read_text(encoding="utf-8"))
        if record.get("runId") != run_id:
            raise BaselineError(
                "MULTILANG_RUN_IDENTITY_MISMATCH",
                "续跑目录的运行身份与当前材料或配置不一致")
        record["directory"] = str(directory)
        record["resumedAt"] = utc_now()
        _write_run(record)
        _append_log(record, "resume")
        return record
    directory.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": RUN_SCHEMA,
        "runId": run_id,
        "method": method,
        "language": language,
        "datasetVariant": dataset_variant,
        "smokeType": smoke_type,
        "authorProtocol": bool(author_protocol),
        "materialHashes": material_hashes,
        "config": config,
        "split": split,
        "seed": seed,
        "command": list(command),
        "sourceRun": source_run,
        "status": "running",
        "startedAt": utc_now(),
        "updatedAt": utc_now(),
        "directory": str(directory),
    }
    if extra:
        record.update(extra)
    _write_run(record)
    write_json(directory / ENVIRONMENT_FILE, environment())
    (directory / LOG_FILE).touch()
    _append_log(record, "start")
    return record


def _write_run(record: dict) -> None:
    payload = {key: value for key, value in record.items() if key != "directory"}
    write_json(Path(record["directory"]) / RUN_FILE, payload)


def _append_log(record: dict, message: str) -> None:
    path = Path(record["directory"]) / LOG_FILE
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"{utc_now()} {message}\n")


def log(record: dict, message: str) -> None:
    _append_log(record, message)


def complete_run(record: dict, metrics: dict, *, predictions=None,
                 line_predictions=None, summary: dict | None = None) -> dict:
    directory = Path(record["directory"])
    write_json(directory / METRICS_FILE, metrics)
    if predictions is not None:
        write_jsonl(directory / PREDICTIONS_FILE, predictions)
    if line_predictions is not None:
        write_jsonl(directory / LINE_PREDICTIONS_FILE, line_predictions)
    record.update({
        "status": "completed",
        "completedAt": utc_now(),
        "updatedAt": utc_now(),
        "summary": summary or {},
    })
    record.pop("failure", None)
    _write_run(record)
    _append_log(record, "completed")
    return record


def fail_run(record: dict, code: str, message: str) -> dict:
    record.update({
        "status": "failed",
        "failure": {"code": code, "message": message},
        "completedAt": utc_now(),
        "updatedAt": utc_now(),
    })
    _write_run(record)
    _append_log(record, f"failed {code}: {message}")
    return record


def load_runs(root: str | Path | None = None) -> list[dict]:
    """读取运行目录；无效清单返回失败记录而不是静默忽略。"""
    base = Path(root) if root is not None else RUN_ROOT
    if not base.is_dir():
        return []
    runs = []
    for path in sorted(base.glob("*/*/*/run.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            runs.append({
                "schema": RUN_SCHEMA,
                "status": "invalid",
                "runId": path.parent.name,
                "directory": str(path.parent),
                "failure": {"code": "MULTILANG_RUN_INVALID", "message": str(exc)},
            })
            continue
        if record.get("schema") != RUN_SCHEMA:
            runs.append({
                "schema": RUN_SCHEMA,
                "status": "invalid",
                "runId": path.parent.name,
                "directory": str(path.parent),
                "failure": {"code": "MULTILANG_RUN_SCHEMA_MISMATCH",
                            "message": f"不支持的运行 schema：{record.get('schema')}"},
            })
            continue
        if record.get("runId") != path.parent.name:
            record["status"] = "invalid"
            record["failure"] = {
                "code": "MULTILANG_RUN_IDENTITY_MISMATCH",
                "message": "runId 与目录名不一致",
            }
        record["directory"] = str(path.parent)
        runs.append(record)
    return runs


def select_run(runs: list[dict], method: str, language: str,
               dataset_variant: str | None = None) -> dict | None:
    matches = [run for run in runs
               if run.get("method") == method and run.get("language") == language
               and run.get("status") == "completed"]
    if dataset_variant is not None:
        matches = [run for run in matches
                   if run.get("datasetVariant") == dataset_variant]
    if not matches:
        return None
    return sorted(
        matches,
        key=lambda item: (int(item.get("evidenceScore") or 0),
                          item.get("completedAt") or ""),
        reverse=True,
    )[0]


def read_metrics(run: dict) -> dict:
    path = Path(run["directory"]) / METRICS_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError("MULTILANG_RUN_INVALID",
                            f"运行指标不可读：{path}：{exc}") from exc


def register_author_run(source: str | Path, *, method: str, language: str,
                        dataset_variant: str, smoke_type: str,
                        author_protocol: bool, material_hashes: dict,
                        config: dict | None = None, split: dict | None = None,
                        seed: int = 42, message_only: bool = False,
                        code_level_author_protocol: bool = False,
                        blocker: str | None = None,
                        evidence_score: int = 0,
                        run_scope: str | None = None,
                        root: str | Path | None = None) -> dict:
    """把已有作者运行登记为多语言运行，保留源运行身份和文件哈希。"""
    source = Path(source)
    source_run = source / RUN_FILE
    if not source_run.is_file():
        raise BaselineError("MULTILANG_RUN_INVALID",
                            f"作者运行缺少 {RUN_FILE}：{source}")
    source_record = json.loads(source_run.read_text(encoding="utf-8"))
    identity = {
        "sourceRunId": source_record.get("runId"),
        "sourceRunSha256": sha256(source_run.read_bytes()),
        "method": method,
        "language": language,
        "datasetVariant": dataset_variant,
    }
    run_id = digest_json(identity)[:20]
    base = Path(root) if root is not None else RUN_ROOT
    directory = base / language / method / run_id
    if directory.exists() and any(directory.iterdir()):
        record = json.loads((directory / RUN_FILE).read_text(encoding="utf-8"))
        record["directory"] = str(directory)
        return record
    directory.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": RUN_SCHEMA,
        "runId": run_id,
        "method": method,
        "language": language,
        "datasetVariant": dataset_variant,
        "smokeType": smoke_type,
        "authorProtocol": bool(author_protocol),
        "messageOnly": bool(message_only),
        "codeLevelAuthorProtocol": bool(code_level_author_protocol),
        "methodVersion": source_record.get("methodVersion"),
        "fidelity": source_record.get("fidelity"),
        "evidenceScore": int(evidence_score),
        "runScope": run_scope,
        "materialHashes": material_hashes,
        "config": config or {},
        "split": split or {},
        "seed": seed,
        "command": source_record.get("command") or [],
        "sourceRun": {
            "runId": source_record.get("runId"),
            "schema": source_record.get("schema"),
            "path": str(source),
            "runJsonSha256": sha256(source_run.read_bytes()),
        },
        "blocker": blocker,
        "status": "completed",
        "startedAt": utc_now(),
        "completedAt": utc_now(),
        "updatedAt": utc_now(),
        "directory": str(directory),
    }
    _write_run(record)
    if (source / ENVIRONMENT_FILE).is_file():
        shutil.copy2(source / ENVIRONMENT_FILE, directory / ENVIRONMENT_FILE)
    else:
        write_json(directory / ENVIRONMENT_FILE,
                   source_record.get("environment") or environment())
    for name in (METRICS_FILE, PREDICTIONS_FILE, LINE_PREDICTIONS_FILE, LOG_FILE):
        if (source / name).is_file():
            shutil.copy2(source / name, directory / name)
    _append_log(record, f"registered from {source}")
    return record
