"""Orchestration for post-hoc probability calibration of registered models."""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from pathlib import Path

from ..api_errors import RequestError
from ..catalog_storage import utc_now
from ..data import BaselineError, sha256
from ..ml import calibration
from ..ml.artifacts import read_json, verify_run
from ..ml.catalog import PR_TRIAL_SCHEMAS, REPOSITORY_SCHEMAS, SEMANTIC_SCHEMAS, ModelCatalog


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
        entry = identity.get("calibration")
        calibrated = isinstance(entry, dict) and calibration.calibration_problem(entry) is None
        result = {
            "available": False,
            "code": None,
            "reason": None,
            "calibrated": calibrated,
            "parentModelId": entry.get("parentModelId") if calibrated else None,
            "method": entry.get("method") if calibrated else None,
            "validation": None,
            "test": None,
        }
        if calibrated:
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
            summary = read_json(directory / "summary.json")
            partitions = split.get("partitions") if isinstance(split, dict) else None
            declared = summary.get("split") if isinstance(summary, dict) else None
        except BaselineError as exc:
            result.update(code=exc.code, reason="模型运行缺少可读取的冻结切分或分区摘要")
            return result
        if not isinstance(partitions, dict) or not isinstance(declared, dict):
            result.update(code="ARTIFACT_INVALID", reason="冻结切分或分区摘要格式无效")
            return result
        counts = {}
        seen = set()
        for name in calibration.PARTITIONS:
            label = calibration.PARTITION_LABELS[name]
            part = partitions.get(name)
            ids = part.get("ids") if isinstance(part, dict) else None
            if (not isinstance(ids, list) or not ids
                    or any(not isinstance(value, str) or not value for value in ids)
                    or len(ids) != len(set(ids))):
                result.update(code="ARTIFACT_INVALID", reason=f"{label}分区冻结成员无效")
                return result
            if seen & set(ids):
                result.update(code="ARTIFACT_INVALID",
                              reason=f"{label}分区与其他分区存在重叠成员")
                return result
            seen.update(ids)
            part_declared = declared.get(name)
            positives = part.get("positiveCount")
            if (part.get("count") != len(ids) or not isinstance(positives, int)
                    or isinstance(positives, bool) or not 0 <= positives <= len(ids)
                    or not isinstance(part_declared, dict)
                    or part_declared.get("count") != len(ids)
                    or part_declared.get("positiveCount") != positives):
                result.update(code="ARTIFACT_INVALID",
                              reason=f"{label}分区成员数或正例数与冻结摘要不一致")
                return result
            counts[name] = {"records": len(ids), "positives": positives,
                            "negatives": len(ids) - positives}
        source = summary.get("source") if isinstance(summary, dict) else None
        source_sha = source.get("sha256") if isinstance(source, dict) else None
        if (not isinstance(source_sha, str) or source_sha != dataset.get("sourceSha256")
                or summary.get("datasetVersion") != dataset_version):
            result.update(code="ARTIFACT_INVALID",
                          reason="父模型声明的训练输入与本机登记的数据版本来源不一致")
            return result
        result["validation"] = counts["validation"]
        result["test"] = counts["test"]
        gate = calibration.gate_counts(
            counts["validation"]["records"],
            counts["validation"]["positives"],
            counts["validation"]["negatives"])
        if gate["status"] != "available":
            result.update(code="CALIBRATION_UNAVAILABLE",
                          reason=f"验证分区不可拟合：{gate['reason']}")
            return result
        gate = calibration.gate_counts(
            counts["test"]["records"],
            counts["test"]["positives"],
            counts["test"]["negatives"])
        if gate["status"] != "available":
            result.update(code="CALIBRATION_UNAVAILABLE",
                          reason=f"测试分区不可报告：{gate['reason']}")
            return result
        result.update(available=True, reason=None)
        return result

    # --- write path ------------------------------------------------------------
    def calibrate(self, model_id, *, channel, require_owner=None):
        identity = self.catalog.identity(model_id)
        owner_user_id = identity.get("ownerUserId")
        if require_owner is not None and owner_user_id != require_owner:
            raise RequestError("MODEL_FORBIDDEN")
        # Idempotency: return the existing derived model before re-fitting.
        for model in self.catalog.registered_models():
            entry = model.get("calibration")
            if (isinstance(entry, dict) and entry.get("parentModelId") == model_id
                    and model.get("ownerUserId") == owner_user_id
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
            if exc.code in ("INTEGRITY_ERROR", "ARTIFACT_INVALID", "ARTIFACT_UNAVAILABLE"):
                raise BaselineError(exc.code, f"父模型产物校验失败，无法校准：{exc}") from exc
            raise BaselineError("CALIBRATION_UNAVAILABLE", "父模型不可用，无法校准") from exc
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
        commits = self.catalog.store.commits(dataset_version)
        if commits is None:
            raise BaselineError("CALIBRATION_UNAVAILABLE", "训练数据版本没有可读取的提交记录")
        # 冻结成员从父产物声明且校验通过的训练输入重建，并与本机登记的提交逐条核对，
        # 防止同名数据版本、被对调的标签或被改动的特征进入校准。
        frozen = calibration.frozen_partitions(
            snapshot, split, directory=directory, commits=commits)
        if frozen["datasetVersion"] != dataset_version or frozen["schema"] != schema.name:
            raise BaselineError("ARTIFACT_INVALID", "父模型声明的训练输入与本机登记的数据版本不一致")
        if frozen["sourceSha256"] != dataset.get("sourceSha256"):
            raise BaselineError("ARTIFACT_INVALID", "本机登记的训练数据来源与父模型声明的训练输入不一致")
        partition_records = frozen["partitions"]
        partitions = split["partitions"]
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
            entry = result["calibration"]
            preferred = str(uuid.uuid5(
                uuid.NAMESPACE_URL, f"jit-calibration:{model_id}:{entry['calibratorSha256']}"))
            # 同一个派生身份只发布一个目录。模型序列化字节可能不同，
            # 并发请求须以最先完成原子发布的产物为准。
            artifact_key = f"calibrated/{preferred}"
            target = root / artifact_key
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(staging_run, target)
            except OSError:
                if not target.exists():
                    raise
                manifest = verify_run(target)
                published = manifest["config"].get("calibration")
                identity_fields = (
                    "parentModelId", "parentRunId", "parentModelSha256", "calibratorSha256",
                )
                if not isinstance(published, dict) or any(
                    published.get(field) != entry[field] for field in identity_fields
                ):
                    raise BaselineError("CALIBRATION_ARTIFACT_CONFLICT",
                                        "校准产物位置已有不同派生身份，不能覆盖")
            manifest_hash = sha256((target / "manifest.json").read_bytes())
            candidate_id = self.catalog._candidate_id(artifact_key)
            registered = self.catalog.register(
                candidate_id, manifest_hash, channel=channel,
                request_id=str(uuid.uuid4()), preferred_model_id=preferred,
                owner_user_id=owner_user_id, allow_default=False)
            model = dict(registered["model"], calibrationEligibility={
                             "available": False,
                             "code": "CALIBRATION_UNAVAILABLE",
                             "reason": "该模型已是校准派生模型",
                             "calibrated": True,
                             "parentModelId": model_id,
                             "method": entry["method"],
                         })
            return {"created": registered["created"], "model": model,
                    "calibration": read_json(target / "summary.json")["calibration"],
                    "eligibility": self._eligibility(identity)}
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def calibration_identity(identity):
    """Project only user-visible calibration facts from a validated declaration."""
    entry = identity.get("calibration")
    if not isinstance(entry, dict) or calibration.calibration_problem(entry) is not None:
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
