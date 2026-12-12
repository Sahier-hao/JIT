"""Orchestration for post-hoc probability calibration of registered models."""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from ..api_errors import RequestError
from ..catalog_storage import utc_now
from ..data import BaselineError, sha256
from ..ml import calibration
from ..ml.artifacts import read_json, verify_run
from ..ml.catalog import PR_TRIAL_SCHEMAS, REPOSITORY_SCHEMAS, SEMANTIC_SCHEMAS, ModelCatalog

PARTITIONS = ("train", "validation", "test")


class ModelCalibrationService:
    def __init__(self, catalog: ModelCatalog):
        self.catalog = catalog

    # --- read-only eligibility -------------------------------------------------
    def eligibility(self, model_id):
        """Cheap UI hint; the write path re-verifies the parent artifact."""
        try:
            identity = self.catalog.identity(model_id)
        except BaselineError as exc:
            return {"available": False, "code": exc.code, "reason": "模型不存在"}
        return self._eligibility(identity)

    def _eligibility(self, identity):
        schema = identity.get("featureSchemaVersion")
        result = {
            "available": False,
            "code": None,
            "reason": None,
            "calibrated": isinstance(identity.get("calibration"), dict),
            "parentModelId": (identity.get("calibration") or {}).get("parentModelId")
            if isinstance(identity.get("calibration"), dict) else None,
            "method": (identity.get("calibration") or {}).get("method")
            if isinstance(identity.get("calibration"), dict) else None,
            "validation": None,
            "test": None,
        }
        if result["calibrated"]:
            result.update(code="CALIBRATION_UNAVAILABLE",
                          reason="该模型已是校准派生模型，不能再次作为父模型")
            return result
        if identity.get("state") != "ready":
            result.update(code="MODEL_NOT_READY", reason="模型产物未通过校验，不能校准")
            return result
        if not identity.get("enabled"):
            result.update(code="MODEL_DISABLED", reason="模型已停用，不能校准")
            return result
        if schema in PR_TRIAL_SCHEMAS:
            result.update(code="CALIBRATION_UNAVAILABLE",
                          reason="PR 研究试用包没有冻结的提交级验证/测试分区，不能校准")
            return result
        if schema in SEMANTIC_SCHEMAS or schema not in REPOSITORY_SCHEMAS:
            result.update(code="CALIBRATION_UNAVAILABLE",
                          reason=f"特征口径 {schema} 没有可由本机数据重建的冻结分区，不能校准")
            return result
        dataset_version = identity.get("artifactDatasetVersion")
        dataset = self.catalog.store.dataset(dataset_version) if dataset_version else None
        if dataset is None:
            result.update(
                code="CALIBRATION_UNAVAILABLE",
                reason=(f"训练数据版本 {dataset_version or '未记录'} 未在本机登记，"
                        "无法重建验证与测试成员"),
            )
            return result
        try:
            directory = Path(self.catalog.model_directory(identity["modelId"]))
            split = read_json(directory / "split.json")
            partitions = split.get("partitions") or {}
        except (BaselineError, KeyError, TypeError, ValueError):
            result.update(code="ARTIFACT_UNAVAILABLE", reason="模型运行缺少可读取的冻结切分")
            return result
        counts = {}
        for name in ("validation", "test"):
            part = partitions.get(name) or {}
            ids = part.get("ids")
            if not isinstance(ids, list) or not ids:
                result.update(code="CALIBRATION_UNAVAILABLE",
                              reason=f"{name} 分区没有冻结成员，不能校准")
                return result
            counts[name] = {"records": len(ids),
                            "labels": 0}
        # Labels are not stored in split.json; report the declared split summary.
        summary = read_json(directory / "summary.json")
        declared = (summary or {}).get("split") or {}
        for name in ("validation", "test"):
            part = declared.get(name) or {}
            if isinstance(part.get("count"), int) and isinstance(part.get("positiveCount"), int):
                counts[name] = {"records": part["count"], "positives": part["positiveCount"],
                                "negatives": part["count"] - part["positiveCount"]}
        result["validation"] = counts["validation"]
        result["test"] = counts["test"]
        gate = calibration.gate_counts(
            counts["validation"]["records"],
            counts["validation"].get("positives") or 0,
            counts["validation"].get("negatives") or 0)
        if gate["status"] != "available":
            result.update(code="CALIBRATION_UNAVAILABLE",
                          reason=f"验证分区不可拟合：{gate['reason']}")
            return result
        gate = calibration.gate_counts(
            counts["test"]["records"], counts["test"].get("positives") or 0,
            counts["test"].get("negatives") or 0)
        if gate["status"] != "available":
            result.update(code="CALIBRATION_UNAVAILABLE",
                          reason=f"测试分区不可报告：{gate['reason']}")
            return result
        result.update(available=True, reason=None)
        return result

    # --- write path ------------------------------------------------------------
    def calibrate(self, model_id, *, channel, owner_user_id=None, require_owner=None):
        identity = self.catalog.identity(model_id)
        if require_owner is not None and identity.get("ownerUserId") != require_owner:
            raise RequestError("MODEL_FORBIDDEN")
        # Idempotency: return the existing derived model before re-fitting.
        for model in self.catalog.registered_models():
            entry = model.get("calibration")
            if (isinstance(entry, dict) and entry.get("parentModelId") == model_id
                    and model.get("state") == "ready"):
                return {"created": False, "model": model, "calibration": entry,
                        "eligibility": self._eligibility(identity)}
        eligibility = self._eligibility(identity)
        if not eligibility["available"]:
            raise BaselineError(eligibility.get("code") or "CALIBRATION_UNAVAILABLE",
                                eligibility.get("reason") or "该模型不能校准")
        try:
            snapshot, payload = self.catalog.load_model(model_id)
        except BaselineError as exc:
            raise BaselineError("CALIBRATION_UNAVAILABLE", f"父模型不可用：{exc}") from exc
        if isinstance(payload.get("calibration"), dict):
            raise BaselineError("CALIBRATION_UNAVAILABLE", "校准派生模型不能再作为父模型")
        schema = snapshot.schema
        if schema.name not in REPOSITORY_SCHEMAS or schema.semantic is not None:
            raise BaselineError("CALIBRATION_UNAVAILABLE",
                                f"特征口径 {schema.name} 不能从本机数据重建冻结分区")
        dataset_version = payload.get("artifactDatasetVersion")
        dataset = self.catalog.store.dataset(dataset_version) if dataset_version else None
        if dataset is None:
            raise BaselineError(
                "CALIBRATION_UNAVAILABLE",
                f"训练数据版本 {dataset_version or '未记录'} 未在本机登记，无法重建验证与测试成员")
        directory = Path(self.catalog.model_directory(model_id))
        split = read_json(directory / "split.json")
        partitions = split.get("partitions") or {}
        commits = self.catalog.store.commits(dataset_version)
        if commits is None:
            raise BaselineError("CALIBRATION_UNAVAILABLE", "训练数据版本没有可读取的提交记录")
        by_id = {commit["commitId"]: commit for commit in commits}
        names = list(schema.in_model_names())
        partition_records = {}
        for name in PARTITIONS:
            part = partitions.get(name) or {}
            ids = part.get("ids")
            if not isinstance(ids, list) or not ids:
                raise BaselineError("CALIBRATION_UNAVAILABLE", f"{name} 分区没有冻结成员")
            records = []
            for commit_id in ids:
                commit = by_id.get(commit_id)
                if commit is None:
                    raise BaselineError(
                        "CALIBRATION_UNAVAILABLE",
                        f"{name} 分区成员 {str(commit_id)[:12]} 不在训练数据版本中")
                try:
                    metrics = {field: commit["features"][field] for field in names}
                    features = [float(metrics[field]) for field in names]
                except (KeyError, TypeError, ValueError) as exc:
                    raise BaselineError(
                        "CALIBRATION_UNAVAILABLE",
                        f"{name} 分区成员 {str(commit_id)[:12]} 缺少模型输入字段") from exc
                label = commit.get("label")
                if label not in (0, 1):
                    raise BaselineError("CALIBRATION_UNAVAILABLE",
                                        f"{name} 分区包含无效标签，不能校准")
                try:
                    epoch = int(datetime.fromisoformat(
                        str(commit["authorTime"]).replace("Z", "+00:00")).timestamp())
                except (KeyError, TypeError, ValueError) as exc:
                    raise BaselineError("CALIBRATION_UNAVAILABLE",
                                        f"{name} 分区提交时间不可解析") from exc
                records.append({
                    "id": commit_id,
                    "time": commit["authorTime"],
                    "epoch": epoch,
                    "metrics": metrics,
                    "features": features,
                    "label": int(label),
                })
            partition_records[name] = records
        for name in ("validation", "test"):
            gate = calibration.availability(partition_records[name])
            if gate["status"] != "available":
                raise BaselineError("CALIBRATION_UNAVAILABLE",
                                    f"{name} 分区不可用：{gate['reason']}")
        root = Path(self.catalog.root)
        root.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".calibration-", dir=root))
        staging_run = staging / "run"
        try:
            result = calibration.build_calibrated_run(
                snapshot, payload, directory, partitions, staging_run,
                partition_records=partition_records, created_at=utc_now())
            run_id = result["runId"]
            calibrator_hash = result["calibration"]["calibratorSha256"]
            target = root / "calibrated" / run_id
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                verify_run(target)
                existing = read_json(target / "manifest.json")
                if existing.get("runId") != run_id:
                    raise BaselineError("CALIBRATION_ARTIFACT_CONFLICT",
                                        "校准产物位置已有不同运行，不能覆盖")
                shutil.rmtree(staging_run, ignore_errors=True)
            else:
                try:
                    os.replace(staging_run, target)
                except OSError:
                    if not target.exists():
                        raise
                    verify_run(target)
                    shutil.rmtree(staging_run, ignore_errors=True)
            manifest_hash = sha256((target / "manifest.json").read_bytes())
            candidate_id = self.catalog._candidate_id(f"calibrated/{run_id}")
            preferred = str(uuid.uuid5(
                uuid.NAMESPACE_URL, f"jit-calibration:{model_id}:{calibrator_hash}"))
            registered = self.catalog.register(
                candidate_id, manifest_hash, channel=channel,
                request_id=str(uuid.uuid4()), preferred_model_id=preferred,
                owner_user_id=owner_user_id, allow_default=False)
            model = dict(registered["model"],
                         calibration=result["calibration"],
                         calibrationEligibility={
                             "available": False,
                             "code": "CALIBRATION_UNAVAILABLE",
                             "reason": "该模型已是校准派生模型",
                             "calibrated": True,
                             "parentModelId": model_id,
                             "method": result["calibration"]["method"],
                         })
            return {"created": registered["created"], "model": model,
                    "calibration": dict(result["summary"].get("calibration")
                                        or result["calibration"]),
                    "eligibility": self._eligibility(identity)}
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def calibration_identity(identity):
    """Project only user-visible calibration facts from a model payload."""
    entry = identity.get("calibration")
    if not isinstance(entry, dict):
        return None
    return {
        "calibrated": True,
        "method": entry.get("method"),
        "methodLabel": entry.get("methodLabel"),
        "calibratorSha256": entry.get("calibratorSha256"),
        "parentModelId": entry.get("parentModelId"),
        "parentName": entry.get("parentName"),
        "parentRunId": entry.get("parentRunId"),
    }
