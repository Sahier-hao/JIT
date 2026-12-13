"""Manage the hardened integration-test case catalog and deliverable."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from jit_baseline import integration_delivery as delivery  # noqa: E402

SOURCE_COPIES = {
    "backend/jit_baseline/integration_delivery.py": "tests/backend/support/integration_delivery.py",
    "backend/scripts/integration_delivery.py": "scripts/integration_delivery.py",
    "backend/tests/test_integration_delivery.py": "tests/backend/test_integration_delivery.py",
    "frontend/e2e/training-model-evaluation.spec.ts": "tests/e2e/training-model-evaluation.spec.ts",
    "frontend/e2e/prediction-workflows.spec.ts": "tests/e2e/prediction-workflows.spec.ts",
    "frontend/e2e/guided-model-review-evidence.spec.ts": "tests/e2e/guided-model-review-evidence.spec.ts",
    "frontend/e2e/support/network-evidence.ts": "tests/e2e/support/network-evidence.ts",
    "frontend/scripts/sanitize-network-evidence.mjs": "scripts/sanitize-network-evidence.mjs",
}
OPTIONAL_ARTIFACT_COPIES = {
    "docs/evidence/_run/screenshots/training-evaluation-1440-training-evaluation.png": "evidence/screenshots/training-evaluation-1440.png",
    "docs/evidence/_run/screenshots/training-evaluation-1280-training-evaluation.png": "evidence/screenshots/training-evaluation-1280.png",
    "docs/evidence/_run/screenshots/training-evaluation-390-training-evaluation.png": "evidence/screenshots/training-evaluation-390.png",
    "docs/evidence/_run/screenshots/prediction-result-1440.png": "evidence/screenshots/prediction-result-1440.png",
    "docs/evidence/_run/screenshots/prediction-evaluation-1440.png": "evidence/screenshots/prediction-evaluation-1440.png",
    "docs/evidence/_run/screenshots/prediction-evaluation-390.png": "evidence/screenshots/prediction-evaluation-390.png",
    "docs/evidence/_run/screenshots/ide-plugin-guide-guided-evidence.png": "evidence/screenshots/ide-plugin-guided-evidence.png",
    "docs/evidence/_run/screenshots/commit-line-evidence-guided-evidence.png": "evidence/screenshots/commit-line-evidence-guided-evidence.png",
    "docs/evidence/_run/screenshots/pr-line-evidence-guided-evidence.png": "evidence/screenshots/pr-line-evidence-guided-evidence.png",
    "docs/evidence/_run/browser-results.json": "evidence/browser-results-training-evaluation.json",
    "docs/evidence/_run/regression-pr/results.json": "evidence/browser-results-guided.json",
    "docs/evidence/_run/training-model-evaluation.json": "evidence/training-model-evaluation.json",
    "docs/evidence/_run/prediction-workflows.json": "evidence/prediction-workflows.json",
    "docs/evidence/_run/guided-model-review-evidence.json": "evidence/guided-model-review-evidence.json",
}


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.strip()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _package_manifest() -> dict:
    target = ROOT / "integration_test"
    files = []
    for path in sorted(target.rglob("*")):
        if not path.is_file() or path.name == "MANIFEST.json":
            continue
        files.append({
            "path": path.relative_to(target).as_posix(),
            "sha256": _sha256(path),
        })
    identity = hashlib.sha256(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()
    return {
        "format": "integration-test-submission-manifest-v1",
        "gitHead": _git_head(),
        "generatedAt": delivery._now(),
        "sourceRunId": identity,
        "fileCount": len(files),
        "files": files,
    }


def _package() -> dict:
    target = ROOT / "integration_test"
    target.mkdir(parents=True, exist_ok=True)
    mappings = []
    for source_text, destination_text in SOURCE_COPIES.items():
        source = ROOT / source_text
        destination = target / destination_text
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        mappings.append({
            "source": source_text,
            "destination": destination_text,
            "sha256": _sha256(source),
        })
    for source_text, destination_text in OPTIONAL_ARTIFACT_COPIES.items():
        source = ROOT / source_text
        if not source.is_file():
            continue
        destination = target / destination_text
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        mappings.append({
            "source": source_text,
            "destination": destination_text,
            "sha256": _sha256(source),
            "optional": True,
        })
    manifest = _package_manifest()
    manifest["sourceCopies"] = mappings
    delivery.write_json(target / "MANIFEST.json", manifest)
    return manifest


def _verify_package() -> list[str]:
    target = ROOT / "integration_test"
    manifest_path = target / "MANIFEST.json"
    if not manifest_path.is_file():
        return ["缺少 MANIFEST.json"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = []
    listed = {item["path"]: item["sha256"] for item in manifest.get("files", [])}
    for path, digest in listed.items():
        item = target / path
        if not item.is_file():
            problems.append(f"提交目录缺少文件：{path}")
        elif _sha256(item) != digest:
            problems.append(f"提交目录文件已修改：{path}")
    for path in target.rglob("*"):
        if path.is_file() and path.name != "MANIFEST.json":
            relative = path.relative_to(target).as_posix()
            if relative not in listed:
                problems.append(f"提交目录存在未登记文件：{relative}")
    for mapping in manifest.get("sourceCopies", []):
        source = ROOT / mapping["source"]
        destination = target / mapping["destination"]
        if mapping.get("optional") and not source.is_file():
            continue
        if not source.is_file() or not destination.is_file():
            problems.append(f"源码副本缺失：{mapping['source']}")
        elif _sha256(source) != _sha256(destination):
            problems.append(f"源码副本漂移：{mapping['destination']}")
    network_manifest = target / "evidence" / "network-manifest.json"
    if not network_manifest.is_file():
        problems.append("缺少脱敏网络证据清单")
    else:
        network = json.loads(network_manifest.read_text(encoding="utf-8"))
        if not network.get("files") or not any(item.get("entries", 0) > 0 for item in network["files"]):
            problems.append("HAR 为空或没有 API 请求")
    for path in (target / "evidence").rglob("*"):
        if not path.is_file() or path.suffix not in {".json", ".jsonl", ".har"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if any(token in text for token in ('"Authorization"', '"Cookie"', '"Set-Cookie"', '"password"', '"access_token"')):
            problems.append(f"敏感字段扫描失败：{path.relative_to(target)}")
    return problems


def _actual(response) -> dict:
    try:
        body = response.json()
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    return {
        "status": response.status_code,
        "requestId": response.headers.get("X-Request-Id"),
        "contentType": response.headers.get("Content-Type"),
        "contentDisposition": response.headers.get("Content-Disposition"),
        "errorCode": error.get("code") if isinstance(error, dict) else None,
        "errorMessage": error.get("message") if isinstance(error, dict) else None,
        "bodyKeys": sorted(body) if isinstance(body, dict) else [],
        "businessIds": {
            key: value for key, value in (body.items() if isinstance(body, dict) else [])
            if key.lower().endswith("id") and isinstance(value, (str, int))
        },
        "_body": body,
        "bodySha256": delivery.hashlib.sha256(response.content).hexdigest(),
    }


def _walk(value):
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def _business_signature(value):
    if isinstance(value, dict):
        return {
            key: _business_signature(item)
            for key, item in value.items()
            if key.lower().endswith("id")
            or key in {"count", "status", "state", "stage", "total"}
        }
    if isinstance(value, list):
        return [_business_signature(item) for item in value]
    return value


def _identity_signature(value):
    if isinstance(value, dict):
        return {
            key: _identity_signature(item)
            for key, item in value.items()
            if key.lower().endswith("id")
        }
    if isinstance(value, list):
        return [_identity_signature(item) for item in value]
    return value


def _effect_signature(value):
    if isinstance(value, dict):
        return {
            key: _effect_signature(item)
            for key, item in value.items()
            if key.lower() not in {
                "requestid", "createdat", "updatedat", "generatedat",
                "checkedat", "queueposition", "capturedat",
            }
            and not key.lower().endswith("id")
        }
    if isinstance(value, list):
        return [_effect_signature(item) for item in value]
    return value


def _value_at_path(value, path: str):
    current = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _request_identities(case: dict, fixtures: dict) -> set[str]:
    request = _resolve_fixture(case.get("request") or {}, _case_fixtures(case, fixtures))
    values = set()
    for value in _walk({
        "path": request.get("pathParams") or {},
        "query": request.get("query") or {},
        "json": request.get("json"),
    }):
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            text = str(value).strip()
            if len(text) >= 8 and text not in {"invalid", "fixture"}:
                values.add(text)
    return values


def _resolve_fixture(value, fixtures: dict):
    if isinstance(value, list):
        return [_resolve_fixture(item, fixtures) for item in value]
    if isinstance(value, dict):
        return {
            key: _resolve_fixture(item, fixtures)
            for key, item in value.items()
        }
    if not isinstance(value, str):
        return value
    if value.startswith("{{fixture:") and value.endswith("}}"):
        key = value[len("{{fixture:"):-2]
        if key not in fixtures:
            raise KeyError(f"unknown fixture: {key}")
        return fixtures[key]
    for key, replacement in fixtures.items():
        marker = "{{fixture:" + key + "}}"
        if marker in value:
            value = value.replace(marker, str(replacement))
    return value


def _case_fixtures(case: dict, fixtures: dict) -> dict:
    values = dict(fixtures)
    operation_id = case["operationId"]
    calibration_fixtures = {
        "calibrateModel": {
            "normal": "calibrationAdminNormalParentId",
            "missing_required": "calibrationAdminNormalParentId",
            "invalid_input": "calibrationUnknownModelId",
            "boundary": "calibrationUnavailableModelId",
            "business_assertion": "calibrationAdminNormalParentId",
            "concurrency_failure": "calibrationAdminConcurrentParentId",
        },
        "calibrateUserModel": {
            "normal": "calibrationUserNormalParentId",
            "missing_required": "calibrationUserNormalParentId",
            "invalid_input": "calibrationUnknownModelId",
            "boundary": "calibrationOutsiderParentId",
            "business_assertion": "calibrationUserNormalParentId",
            "concurrency_failure": "calibrationUserConcurrentParentId",
        },
    }
    if operation_id in calibration_fixtures:
        values["modelId"] = fixtures[
            calibration_fixtures[operation_id][case["scenario"]]
        ]
    if operation_id == "getCommit":
        values["commitId"] = fixtures["datasetCommitId"]
    if operation_id == "listDatasetVersions":
        values["name"] = fixtures["datasetName"]
    if operation_id in {"getExperiment", "getExperimentReport"}:
        values["runId"] = fixtures["experimentId"]
    if operation_id == "getTrend":
        values["runId"] = fixtures["suiteRunId"]
    if operation_id == "compareRuns":
        values["runIds"] = fixtures["runIds"]
    if operation_id in {"getPRFileContext", "getPRLineEvidence"}:
        values["path"] = fixtures["prPath"]
    if operation_id == "getRepositoryCommitLineEvidence":
        values["path"] = fixtures["repositoryLinePath"]
    if operation_id == "cancelRepositorySync":
        suffix = case["scenario"].title().replace("_", "")
        values["syncId"] = fixtures.get(
            f"activeSync{suffix}Id",
            fixtures["syncId"],
        )
    if operation_id in {
        "getUserPredictionBatch",
        "getUserPredictionEvaluation",
        "exportUserPredictionBatch",
        "listUserPredictionExplanationMethods",
        "listUserPredictionExplanations",
        "generateUserPredictionExplanation",
        "generateUserPredictionExplanationNarrative",
    }:
        values["batchId"] = fixtures["userBatchId"]
        values["predictionId"] = fixtures.get(
            "userPredictionId", fixtures.get("predictionId"),
        )
    elif operation_id in {
        "getPredictionBatch",
        "getExplanation",
        "createPredictionBatch",
    }:
        values["batchId"] = fixtures.get("predictionBatchId") or fixtures["batchId"]
    if operation_id == "cancelTrainingTask":
        values["taskId"] = fixtures.get("activeTrainingTaskId", fixtures["taskId"])
    elif operation_id == "retryTrainingTask":
        values["taskId"] = fixtures.get("failedTrainingTaskId", fixtures["taskId"])
    elif operation_id == "getTrainingTask":
        values["taskId"] = fixtures.get(
            "completedTrainingTaskId",
            fixtures["taskId"],
        )
    elif operation_id == "registerUserTrainingExperimentTask":
        values["taskId"] = fixtures.get(
            "experimentTaskId",
            fixtures["taskId"],
        )
    if operation_id == "cancelProjectDatasetBuild":
        values["taskId"] = fixtures.get(
            "activeDatasetBuildId",
            fixtures["taskId"],
        )
    elif operation_id == "retryProjectDatasetBuild":
        values["taskId"] = fixtures.get(
            "failedDatasetBuildId",
            fixtures["taskId"],
        )
    elif operation_id == "getProjectDatasetBuild":
        values["taskId"] = fixtures.get(
            "completedDatasetBuildId",
            fixtures["taskId"],
        )
    if operation_id == "cancelRepositoryPullRequestBatch":
        values["batchId"] = fixtures.get("activePRBatchId", fixtures["batchId"])
    elif operation_id == "retryRepositoryPullRequestBatch":
        values["batchId"] = fixtures.get("failedPRBatchId", fixtures["batchId"])
    elif operation_id in {
        "getRepositoryPullRequestBatch",
        "getLatestRepositoryPullRequestBatch",
    }:
        values["batchId"] = fixtures.get(
            "completedPRBatchId",
            fixtures["batchId"],
        )
    if operation_id == "exportPRAnalysis":
        values["syncId"] = fixtures["prAnalysisId"]
    return values


def _call(client, case: dict, fixtures: dict, *, suffix: str = ""):
    fixtures = _case_fixtures(case, fixtures)
    request = _resolve_fixture(case.get("request") or {}, fixtures)
    path = case["path"]
    for name, value in request.get("pathParams", {}).items():
        rendered = "" if value is None else str(value)
        path = path.replace("{" + name + "}", rendered)
    kwargs = {}
    query = request.get("query") or {}
    if case["operationId"] == "compareRuns":
        if case["scenario"] == "missing_required":
            kwargs["params"] = {}
        elif case["scenario"] == "invalid_input":
            kwargs["params"] = {"runIds": "not-a-uuid"}
        elif case["scenario"] == "boundary":
            kwargs["params"] = {"runIds": fixtures["runIds"][0]}
        else:
            kwargs["params"] = {"runIds": ",".join(fixtures["runIds"])}
    elif query:
        kwargs["params"] = query
    body = request.get("json")
    if body is not None:
        kwargs["json"] = body
    if case["operationId"] == "importDataset":
        descriptor = fixtures["importDescriptor"]
        payload = fixtures.get("datasetCsv", b"")
        if case["scenario"] == "missing_required":
            kwargs = {"data": {"descriptor": json.dumps(descriptor)}}
        else:
            if case["scenario"] == "invalid_input":
                payload = b"invalid"
            elif case["scenario"] == "boundary":
                descriptor = {}
            kwargs = {
                "files": {"file": ("integration.csv", payload, "text/csv")},
                "data": {
                    "descriptor": json.dumps(descriptor, ensure_ascii=False),
                },
            }
    elif case["operationId"] == "createUserUnlabeledPrediction":
        payload = fixtures["unlabeledCsv"]
        kwargs["content"] = payload
        kwargs["headers"] = {"Content-Type": "text/csv"}
    started = time.monotonic()
    response = client.request(case["method"], path, **kwargs)
    elapsed_ms = round((time.monotonic() - started) * 1000, 2)
    return response, elapsed_ms, path


def _evaluate(client, case: dict, fixtures: dict, git_head: str) -> dict:
    side_effect_tables = sorted({
        table
        for assertion in case.get("assertions", [])
        if assertion.get("kind") == "no_side_effect"
        for table in (assertion.get("tables") or [])
    })
    before_counts = (
        delivery.table_counts(fixtures.get("_storage"), side_effect_tables)
        if side_effect_tables else None
    )
    if case["scenario"] == "concurrency_failure":
        # 保持第一次生成在途，直到两次创建请求都返回，避免把完成后的重新生成当成重复点击。
        gate = None
        if case["operationId"] == delivery.AI_REVIEW_CREATE_OPERATION_ID:
            gate = fixtures["_ai_response_gate"] = threading.Event()
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(_call, client, case, fixtures) for _ in range(2)]
                responses = [future.result() for future in futures]
        finally:
            if gate is not None:
                gate.set()
                fixtures.pop("_ai_response_gate", None)
        response, elapsed_ms, request_path = next(
            (item for item in responses if 200 <= item[0].status_code < 300),
            responses[0],
        )
        actual = _actual(response)
        observations = [_actual(item[0]) for item in responses]
        actual["parallelObservations"] = len(responses)
        actual["parallelStatuses"] = [item[0].status_code for item in responses]
        actual["parallelBodySha256"] = [item["bodySha256"] for item in observations]
        actual["parallelBusinessSignatures"] = [
            json.dumps(
                _business_signature(item["_body"]),
                ensure_ascii=False,
                sort_keys=True,
            )
            for item in observations
        ]
        actual["parallelIdentitySignatures"] = [
            json.dumps(
                _identity_signature(item["_body"]),
                ensure_ascii=False,
                sort_keys=True,
            )
            for item in observations
        ]
        actual["parallelEffectSignatures"] = [
            json.dumps(
                _effect_signature(item["_body"]),
                ensure_ascii=False,
                sort_keys=True,
            )
            for item in observations
        ]
        actual["_parallelBodies"] = [item["_body"] for item in observations]
        actual["parallelErrors"] = [
            {
                "status": item["status"],
                "code": item["errorCode"],
                "message": item["errorMessage"],
            }
            for item in observations
        ]
        actual["faultInjected"] = False
    else:
        response, elapsed_ms, request_path = _call(client, case, fixtures)
        actual = _actual(response)
    expected = case.get("expected", {})
    assertion_summary = []
    for assertion in case.get("assertions", []):
        kind = assertion.get("kind")
        passed = True
        if kind == "status":
            statuses = expected.get("statuses") or [expected.get("status")]
            observed = (
                actual.get("parallelStatuses")
                if case["scenario"] == "concurrency_failure"
                else [actual["status"]]
            )
            passed = bool(observed) and all(status in statuses for status in observed)
        elif kind == "error_envelope":
            passed = bool(actual.get("errorCode") and actual.get("requestId"))
            if passed and case["operationId"] in (
                delivery.AI_REVIEW_OPERATION_IDS | delivery.DEEPSEEK_OPERATION_IDS
                | {delivery.REVIEW_SUGGESTION_OPERATION_ID}
            ):
                passed = bool(
                    actual["errorMessage"]
                    and actual["_body"]["error"].get("requestId") == actual["requestId"]
                )
        elif kind == "schema_fields":
            required = set(assertion.get("fields") or [])
            passed = required <= set(actual.get("bodyKeys") or [])
        elif kind == "parallel_requests":
            passed = actual.get("parallelObservations", 0) >= assertion.get("minimum", 2)
        elif kind == "business_identity":
            identities = _request_identities(case, fixtures)
            body_values = {
                str(value) for value in _walk(actual.get("_body"))
                if isinstance(value, (str, int)) and not isinstance(value, bool)
            }
            passed = bool(identities) and bool(identities & body_values)
        elif kind == "response_identity":
            passed = any(
                _value_at_path(actual.get("_body"), path) not in (None, "")
                for path in assertion.get("paths") or []
            )
        elif kind == "nonnegative_number":
            value = _value_at_path(actual.get("_body"), assertion.get("field") or "")
            passed = (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and value >= 0
            )
        elif kind == "field_equals":
            value = _value_at_path(actual.get("_body"), assertion.get("path") or "")
            expected_value = _resolve_fixture(
                assertion.get("value"), _case_fixtures(case, fixtures),
            )
            passed = value == expected_value
        elif kind == "field_in":
            value = _value_at_path(actual.get("_body"), assertion.get("path") or "")
            allowed = {
                _resolve_fixture(item, _case_fixtures(case, fixtures))
                for item in assertion.get("values") or []
            }
            passed = value in allowed
        elif kind == "field_present":
            body = actual.get("_body")
            paths = assertion.get("paths") or []
            passed = bool(paths) and all(
                _value_at_path(body, path) not in (None, "") for path in paths
            )
        elif kind == "number_range":
            value = _value_at_path(actual.get("_body"), assertion.get("path") or "")
            minimum = assertion.get("minimum")
            maximum = assertion.get("maximum")
            passed = (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and (minimum is None or value >= minimum)
                and (maximum is None or value <= maximum)
            )
        elif kind == "persistent_identity":
            bodies = actual.get("_parallelBodies") or []
            errors = actual.get("parallelErrors") or []
            paths = assertion.get("paths") or []
            minimum = assertion.get("minimum", 2)
            success_bodies = [
                body for body, item in zip(bodies, errors)
                if item.get("status") in (200, 201)
            ]
            signatures = [
                tuple(_value_at_path(body, path) for path in paths)
                for body in success_bodies
            ]
            passed = (
                len(bodies) >= minimum
                and bool(paths)
                and bool(signatures)
                and all(
                    all(value not in (None, "") for value in signature)
                    for signature in signatures
                )
                and len(set(signatures)) == 1
            )
        elif kind == "single_persisted_derived_model":
            parent = _resolve_fixture(
                assertion.get("parentModelId"), _case_fixtures(case, fixtures),
            )
            response = client.get("/api/v1/models", params={"view": "registered"})
            passed = False
            if response.status_code == 200:
                models = response.json().get("models") or []
                derived = [
                    model for model in models
                    if isinstance(model.get("calibration"), dict)
                    and model["calibration"].get("parentModelId") == parent
                ]
                if len(derived) == 1:
                    persisted = derived[0].get("modelId")
                    bodies = actual.get("_parallelBodies") or []
                    errors = actual.get("parallelErrors") or []
                    success_ids = [
                        _value_at_path(body, "model.modelId")
                        for body, item in zip(bodies, errors)
                        if item.get("status") in (200, 201)
                    ]
                    passed = bool(success_ids) and all(
                        value == persisted for value in success_ids
                    )
        elif kind == "list_min_length":
            value = _value_at_path(actual.get("_body"), assertion.get("path") or "")
            passed = (
                isinstance(value, list)
                and len(value) >= assertion.get("minimum", 0)
            )
        elif kind == "error_code":
            expected_code = _resolve_fixture(
                assertion.get("value"), _case_fixtures(case, fixtures),
            )
            passed = actual.get("errorCode") == expected_code
        elif kind == "content_type":
            passed = (
                isinstance(actual.get("contentType"), str)
                and actual["contentType"].startswith(assertion.get("prefix") or "")
            )
        elif kind == "state_transition":
            body = actual.get("_body")
            state_fields = (
                "status", "state", "stage", "authenticated", "available",
                "explanationStatus", "enabled", "created", "reused",
                "deleted", "skipped", "shared", "taskId", "experimentId",
                "batchId", "snapshotId", "analysisStatus", "viewId",
                "registered", "failed", "items", "lifecycleState", "eventIds",
                "revision",
                "dataset", "version", "quality", "repositoryId", "viewSyncId",
            )
            passed = (
                case.get("method") in {"POST", "PUT", "PATCH", "DELETE"}
                and isinstance(body, dict)
                and any(field in body for field in state_fields)
            )
        elif kind == "session_invalidated":
            response = client.get(assertion.get("path") or "/api/admin/session")
            if response.status_code == 401:
                passed = (
                    isinstance(response.json().get("error"), dict)
                )
            else:
                passed = (
                    response.status_code == 200
                    and response.json().get("authenticated") is False
                )
        elif kind == "line_ranking_contract":
            resolved = _resolve_fixture(assertion, _case_fixtures(case, fixtures))
            problems = delivery.line_ranking_problems(
                actual.get("_body"),
                snapshot_id=resolved.get("snapshotId"),
                sync_id=resolved.get("syncId"),
                model_id=resolved.get("modelId"),
                model_sha256=resolved.get("modelSha256"),
                added_lines=resolved.get("addedLines"),
                counts=resolved.get("counts"),
                statuses=resolved.get("statuses"),
                min_scored_files=resolved.get("minScoredFiles", 0),
            )
            passed = not problems
        elif kind == "review_suggestion_contract":
            resolved = _resolve_fixture(assertion, _case_fixtures(case, fixtures))
            names = {
                "repositoryId": "repository_id",
                "viewSyncId": "view_sync_id",
                "commitId": "commit_id",
                "path": "path",
                "explanationStatus": "explanation_status",
                "explanationMethod": "explanation_method",
                "explanationUnit": "explanation_unit",
                "explanationReasonCode": "explanation_reason_code",
                "suggestion": "suggestion",
                "defectTypes": "defect_types",
            }
            problems = delivery.review_suggestion_problems(
                actual.get("_body"),
                **{
                    names[key]: value
                    for key, value in resolved.items()
                    if key in names
                },
            )
            passed = not problems
        elif kind in {
            "deepseek_settings_contract", "deepseek_availability_contract",
            "deepseek_key_persisted", "deepseek_key_single_row",
            "deepseek_key_deleted", "deepseek_test_contract",
            "deepseek_test_persisted", "ai_review_contract",
            "ai_review_completed", "ai_review_single_request",
            "ai_review_list_contract", "no_plaintext_key",
        }:
            passed = _ai_assertion(kind, assertion, actual, case, fixtures, client)
        elif kind == "no_side_effect":
            signatures = actual.get("parallelBodySha256") or []
            business_signatures = actual.get("parallelBusinessSignatures") or []
            identity_signatures = actual.get("parallelIdentitySignatures") or []
            effect_signatures = actual.get("parallelEffectSignatures") or []
            statuses = actual.get("parallelStatuses") or []
            same_business_fact = (
                len(business_signatures) >= 2
                and len(set(business_signatures)) == 1
            )
            same_response = len(signatures) >= 2 and len(set(signatures)) == 1
            same_effect = (
                len(effect_signatures) >= 2
                and len(set(effect_signatures)) == 1
            )
            same_business_identity = (
                len(identity_signatures) >= 2
                and len(set(identity_signatures)) == 1
                and identity_signatures[0] not in {"{}", "[]", "null"}
            )
            passed = (
                same_response
                or same_business_fact
                or same_business_identity
                or same_effect
                or (
                    any(200 <= status < 300 for status in statuses)
                    and any(status in {409, 422} for status in statuses)
                )
            )
            # 只读接口还必须保持操作固定表集合的行数不变，避免仅凭响应相同
            # 或任意相等子集推断无副作用。
            if side_effect_tables:
                expected_tables = delivery.expected_side_effect_tables(
                    case["operationId"])
                after_counts = delivery.table_counts(
                    fixtures.get("_storage"), side_effect_tables)
                passed = delivery.same_review_reads(
                    signatures, before_counts, after_counts, expected_tables)
        else:
            passed = False
        summary = {"kind": kind, "passed": passed}
        if kind == "line_ranking_contract" and not passed:
            summary["problems"] = problems[:10]
        if kind == "review_suggestion_contract" and not passed:
            summary["problems"] = problems[:10]
        if kind == "no_side_effect" and side_effect_tables:
            summary["storageCounts"] = {
                "before": before_counts,
                "after": after_counts,
            }
        assertion_summary.append(summary)
    status = "passed" if all(item["passed"] for item in assertion_summary) else "failed"
    return {
        "format": "integration-case-result-v1",
        "gitHead": git_head,
        "caseId": case["caseId"],
        "operationId": case["operationId"],
        "scenario": case["scenario"],
        "method": case["method"],
        "path": case["path"],
        "requestPath": request_path,
        "durationMs": elapsed_ms,
        "actual": {
            **{
                key: value for key, value in actual.items()
                if key not in {"_body", "bodySha256", "_parallelBodies"}
            },
        },
        "assertionSummary": assertion_summary,
        "status": status,
    }


def _ensure_sessions(client, case: dict) -> None:
    request = case.get("request") or {}
    auth = case.get("auth") or {}
    has_input = bool(
        request.get("pathParams")
        or request.get("query")
        or request.get("json") is not None
    )
    if (
        case.get("scenario") in {"missing_required", "invalid_input"}
        and (
            not case.get("normalHasInput", has_input)
            or (
                case.get("scenario") == "missing_required"
                and case.get("operationId") in delivery.AUTH_ONLY_MISSING_OPERATION_IDS
            )
        )
        and (auth.get("admin") or auth.get("user"))
        and case.get("operationId") not in delivery.ADMIN_AUTH_OPERATION_IDS
    ):
        client.cookies.delete("jit_admin_session")
        client.cookies.delete("jit_user_session")
        return
    if case["operationId"] == "adminSetup":
        return
    admin_login = client.post("/api/admin/login", json={
        "username": "integration-maintainer",
        "password": "integration-maintainer-password-2026",
    })
    if admin_login.status_code not in (200, 201):
        raise RuntimeError(f"admin login failed: {admin_login.status_code} {admin_login.text}")
    if case["role"] in {"user", "public"}:
        user_login = client.post("/api/user/login", json={
            "username": "integration-reader",
            "password": "integration-reader-password-2026",
        })
        if user_login.status_code not in (200, 201):
            raise RuntimeError(f"user login failed: {user_login.status_code} {user_login.text}")


def _seed_core_fixtures(app, storage, dataset_root: Path, artifact_root: Path) -> dict:
    from jit_baseline import datasets
    from jit_baseline.model import predict_risks
    from jit_baseline.services.repository_explanation import RepositoryExplanationService
    from jit_baseline.storage import store

    catalog = app.state.catalog
    model = catalog.register_key("baseline")["model"]
    catalog.update_policy(model["modelId"], {"isDefault": True})
    storage.set_model_share(model["modelId"], True, "integration-maintainer")

    registered = datasets.load_all(dataset_root)
    openstack_version, openstack = next(
        (version, manifest)
        for version, manifest in registered.items()
        if manifest.get("schemaName") == "openstack-six-v1"
    )
    manifest_path = Path(openstack["manifestPath"])
    if not manifest_path.is_absolute():
        manifest_path = BACKEND / manifest_path
    dataset_source = Path(openstack["file"]["path"])
    if not dataset_source.is_absolute():
        dataset_source = BACKEND / dataset_source
    store.import_dataset(None, manifest_path, storage)
    storage.set_dataset_share(openstack_version, True, "integration-maintainer")

    # 概率校准案例按场景隔离父模型：成功创建、幂等重试与并发创建各自使用
    # 未校准过的父模型，避免前一个场景的派生结果掩盖后一个场景的实际行为。
    from jit_baseline.artifacts import build_run
    calibration_models = {}
    for key, method, owner in (
        ("calibration-admin-normal", "decision-tree-v1", "integration-reader"),
        ("calibration-admin-concurrent", "logistic-regression-l2-v1", None),
        ("calibration-user-normal", "gaussian-naive-bayes-v1", "integration-reader"),
        ("calibration-user-concurrent", "gradient-boosting-v1", "integration-reader"),
    ):
        build_run(BACKEND / "data/openstack", artifact_root / key, algorithm=method)
        calibration_models[key] = catalog.register_key(
            key, owner_user_id=owner)["model"]
    # 跨账户边界需要另一账户的私有模型；产物先构建，账户创建后再登记。
    build_run(
        BACKEND / "data/openstack", artifact_root / "calibration-outsider-parent",
        algorithm="logistic-regression-l2-v1", params={"C": 2.0},
    )

    # 质量报告案例需要可区分归属的同一 schema 版本：本人、显式共享与跨账户。
    quality_versions = {
        "userQualityOwnVersion": "kamei14-git-v1-cc-switch-2026-10-28_2026-10-28",
        "userQualitySharedVersion": "kamei14-git-v1-cc-switch-2026-08-01_2026-10-30",
        "userQualityForeignVersion": "kamei14-git-v1-cc-switch-2026-10-29_2026-10-29",
    }
    for key, version in quality_versions.items():
        if version not in registered:
            raise RuntimeError(f"quality fixture dataset is missing: {key}={version}")
    shared_manifest = registered[quality_versions["userQualitySharedVersion"]]
    shared_manifest_path = Path(shared_manifest["manifestPath"])
    if not shared_manifest_path.is_absolute():
        shared_manifest_path = BACKEND / shared_manifest_path
    store.import_dataset(None, shared_manifest_path, storage)
    storage.set_dataset_share(
        quality_versions["userQualitySharedVersion"],
        True,
        "integration-maintainer",
    )
    training_version, training = next(
        (version, manifest)
        for version, manifest in registered.items()
        if version == "jit-current-v2-pooled-2022-01-01_2024-12-25"
    )

    snapshot, _ = catalog.load_model(model["modelId"])
    names = snapshot.schema.in_model_names()
    records = storage.commits(openstack_version, limit=6)
    if len(records) < 4:
        raise RuntimeError("OpenStack fixture dataset has fewer than four records")
    feature_records = []
    for record in records[:4]:
        features = dict(record["features"])
        if "ent" in features and "entropy" not in features:
            features["entropy"] = features["ent"]
        vector = [
            features.get("entropy", features.get("ent")) if name == "ent" else features[name]
            for name in names
        ]
        risk = predict_risks(snapshot.model, [{"features": vector}], snapshot.schema)[0]
        feature_records.append({
            "id": record["commitId"],
            "epoch": int(datetime.fromisoformat(
                record["authorTime"].replace("Z", "+00:00")
            ).timestamp()),
            "risk": risk,
            "addedLines": int(features["la"]),
            "deletedLines": int(features["ld"]),
            "files": int(features["nf"]),
            "features": features,
            "label": record["label"],
            "filePaths": ["src/app.py"],
            "subject": "integration fixture",
        })

    repository, _ = app.state.sync.create_repository({
        "repositoryUrl": "https://github.com/example/integration",
    })
    repository_id = repository["repositoryId"]
    sync_ids = []
    commit_ids = [f"{index:040x}" for index in range(1, 5)]
    for offset, pair in enumerate((feature_records[:2], feature_records[2:4])):
        sync_id = str(uuid4())
        now = delivery._now()
        app.state.sync.sync.create({
            "id": sync_id,
            "repository_url": repository["url"],
            "repository_id": repository_id,
            "branch": "main",
            "since": "2013-11-01",
            "until": "2013-12-01",
            "commit_limit": 10,
            "requested_strategy": "generic-model",
            "status": "scoring",
            "stage": "scoring",
            "model_strategy": "generic-model",
            "created_at": now,
            "updated_at": now,
        })
        rows = []
        for index, item in enumerate(pair, start=offset * 2):
            rows.append({
                **item,
                "id": commit_ids[index],
            })
        app.state.sync.sync.complete(
            sync_id,
            repository_id,
            rows,
            head_commit=commit_ids[offset * 2 + 1],
            dataset_version=openstack_version,
            run_id=model["runId"],
            model_id=model["modelId"],
            analysis_branch="main",
            feature_schema_version="openstack-six-v1",
        )
        sync_ids.append(sync_id)

    active_sync_ids = {}
    cancel_repository, _ = app.state.sync.create_repository({
        "repositoryUrl": "https://github.com/example/cancel-fixtures",
    })
    for scenario in ("normal", "boundary", "business_assertion", "concurrency_failure"):
        active_sync_id = str(uuid4())
        now = delivery._now()
        app.state.sync.sync.create({
            "id": active_sync_id,
            "repository_url": cancel_repository["url"],
            "repository_id": cancel_repository["repositoryId"],
            "branch": f"cancel-{scenario}",
            "since": "2013-11-01",
            "until": "2013-12-01",
            "commit_limit": 10,
            "requested_strategy": "generic-model",
            "status": "queued",
            "stage": "queued",
            "model_strategy": "generic-model",
            "created_at": now,
            "updated_at": now,
        })
        active_sync_ids[f"activeSync{scenario.title().replace('_', '')}Id"] = active_sync_id

    trend = app.state.project_trends.create(repository_id, {
        "sourceSyncId": sync_ids[-1],
        "start": "2013-11-10",
        "end": "2013-11-14",
    })
    explanation_service = RepositoryExplanationService(app.state.sync, catalog)
    explanation = explanation_service.generate(
        repository_id,
        commit_ids[2],
        sync_ids[-1],
        "linear-logodds-v1",
    )
    if explanation["explanationStatus"] != "supported":
        raise RuntimeError(f"explanation fixture failed: {explanation.get('reasonCode')}")
    # 默认读取优先选择已保存的遮挡均值解释；显式方法读取再回到线性分解。
    default_explanation = explanation_service.generate(
        repository_id,
        commit_ids[2],
        sync_ids[-1],
        None,
    )
    if default_explanation["explanationStatus"] != "supported":
        raise RuntimeError(
            f"default explanation fixture failed: "
            f"{default_explanation.get('reasonCode')}")

    first = feature_records[0]
    model_features = {
        name: (
            first["features"].get("entropy", first["features"].get("ent"))
            if name == "ent" else first["features"][name]
        )
        for name in names
    }

    # 提交级建议需要一个带 SZZ 缺陷类型的正例提交。仓库内数据集没有
    # 标签证据文件，因此在一次性临时库中为该数据集版本补一条受控证据：
    # 不改主数据集、不写正式存储，解释仍由真实服务生成并保存。
    with storage.connection() as db:
        positive = db.execute(
            "SELECT commit_id FROM commit_record "
            "WHERE dataset_version=? AND label=1 "
            "ORDER BY author_time, commit_id LIMIT 1",
            (openstack_version,),
        ).fetchone()
    if positive is None:
        raise RuntimeError("review suggestion fixture has no positive commit")
    review_commit_id = positive[0]
    review_record = storage.commit(openstack_version, review_commit_id)
    review_features = dict(review_record["features"])
    if "ent" in review_features and "entropy" not in review_features:
        review_features["entropy"] = review_features["ent"]
    review_values = [
        review_features.get("entropy", review_features.get("ent"))
        if name == "ent" else review_features[name]
        for name in names
    ]
    review_risk = predict_risks(
        snapshot.model, [{"features": review_values}], snapshot.schema)[0]
    review_repository, _ = app.state.sync.create_repository({
        "repositoryUrl": "https://github.com/example/review-suggestion-fixture",
    })
    review_repository_id = review_repository["repositoryId"]
    review_sync_id = str(uuid4())
    review_path = "src/main/java/demo/ReviewHandler.java"
    review_clean_path = "src/main/java/demo/CleanHandler.java"
    now = delivery._now()
    app.state.sync.sync.create({
        "id": review_sync_id,
        "repository_url": review_repository["url"],
        "repository_id": review_repository_id,
        "branch": "main",
        "commit_limit": 1,
        "requested_strategy": "generic-model",
        "status": "scoring",
        "stage": "scoring",
        "model_id": model["modelId"],
        "model_strategy": "generic-model",
        "requested_model_id": model["modelId"],
        "resolved_model_id": model["modelId"],
        "created_at": now,
        "updated_at": now,
    })
    app.state.sync.sync.complete(
        review_sync_id,
        review_repository_id,
        [{
            "id": review_commit_id,
            "epoch": int(datetime.fromisoformat(
                review_record["authorTime"].replace("Z", "+00:00")
            ).timestamp()),
            "risk": review_risk,
            "addedLines": int(review_record["features"]["la"]),
            "deletedLines": int(review_record["features"]["ld"]),
            "files": 2,
            "features": review_features,
            "label": 1,
            "labelNote": "integration-fixture",
            "subject": "review suggestion fixture",
            "authorName": "integration-author",
            "filePaths": [review_path, review_clean_path],
        }],
        head_commit=review_commit_id,
        dataset_version=openstack_version,
        run_id=model["runId"],
        model_id=model["modelId"],
        analysis_branch="main",
        feature_schema_version=snapshot.schema.name,
    )
    review_evidence = [
        ("e" * 40, review_path, ["performance"], "performance", "medium"),
        ("f" * 40, review_path, ["performance", "network"], "performance", "high"),
        ("d" * 40, review_clean_path, ["security"], "security", "low"),
    ]
    with storage.connection(write=True) as db:
        db.executemany(
            "INSERT INTO commit_label_evidence("
            "dataset_version,commit_id,fix_commit_id,path,fix_time,rule_version,"
            "line_ranges_json,parent_ranges_json,defect_types_json,"
            "defect_type_primary,defect_type_confidence) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(
                openstack_version, review_commit_id, fix, path,
                "2026-01-01T00:00:00Z", "review-suggestion-fixture",
                None, None, json.dumps(types, ensure_ascii=False),
                primary, confidence,
            ) for fix, path, types, primary, confidence in review_evidence],
        )
    review_explanation = explanation_service.generate(
        review_repository_id, review_commit_id, review_sync_id,
        "linear-logodds-v1",
    )
    if review_explanation["explanationStatus"] != "supported":
        raise RuntimeError(
            f"review suggestion explanation fixture failed: "
            f"{review_explanation.get('reasonCode')}")
    review_expected = _review_template_expectation(review_explanation)
    review_defect_types = {
        "status": "available",
        "scope": "file",
        "path": review_path,
        "types": [{
            "type": "performance",
            "label": "性能",
            "count": 2,
            "confidence": "high",
            "confidenceLabel": "高",
            "fixCommits": ["e" * 40, "f" * 40],
        }],
        "evidenceCount": 2,
    }
    core_expected = _review_template_expectation(default_explanation)
    core_defect_types = {
        "status": "no-evidence",
        "scope": "commit",
        "path": None,
        "types": [],
        "evidenceCount": 0,
    }
    candidates = catalog.candidates()
    if not candidates:
        raise RuntimeError("artifact candidate fixture is empty")
    candidate = next(
        (item for item in candidates if item.get("method") == "decision-tree-v1"),
        candidates[0],
    )
    return {
        "username": "integration-maintainer",
        "password": "integration-maintainer-password-2026",
        "userUsername": "integration-reader",
        "userPassword": "integration-reader-password-2026",
        "newAdminUsername": "integration-second-admin",
        "newAdminPassword": "integration-second-admin-password-2026",
        "repositoryId": repository_id,
        "syncId": sync_ids[-1],
        "baseSyncId": sync_ids[0],
        "viewSyncId": sync_ids[-1],
        "commitId": commit_ids[2],
        "reviewCoreMethod": default_explanation["explanationMethod"],
        "reviewCoreUnit": default_explanation["explanationUnit"],
        "reviewCoreSuggestion": core_expected,
        "reviewCoreDefectTypes": core_defect_types,
        "reviewBoundaryCommitId": commit_ids[3],
        "reviewSuggestionRepositoryId": review_repository_id,
        "reviewSuggestionCommitId": review_commit_id,
        "reviewSuggestionSyncId": review_sync_id,
        "reviewSuggestionMethod": "linear-logodds-v1",
        "reviewSuggestionPath": review_path,
        "reviewSuggestionExpected": review_expected,
        "reviewSuggestionDefectTypes": review_defect_types,
        "modelId": model["modelId"],
        "calibrationAdminNormalParentId": calibration_models["calibration-admin-normal"]["modelId"],
        "calibrationAdminConcurrentParentId": calibration_models["calibration-admin-concurrent"]["modelId"],
        "calibrationUserNormalParentId": calibration_models["calibration-user-normal"]["modelId"],
        "calibrationUserConcurrentParentId": calibration_models["calibration-user-concurrent"]["modelId"],
        "calibrationParentOwner": "integration-reader",
        "calibrationUnknownModelId": "11111111-1111-4111-8111-111111111111",
        "runId": model["runId"],
        "artifactRunId": model.get("artifactRunId", model["runId"]),
        "runIds": [model["runId"]],
        "featureSchemaVersion": "openstack-six-v1",
        "datasetVersion": openstack_version,
        "datasetName": openstack["dataset"],
        "name": openstack["dataset"],
        "datasetCommitId": records[0]["commitId"],
        "repositoryLinePath": "src/app.py",
        "trainingDatasetVersion": training_version,
        "trainingDatasetSchema": training["schemaName"],
        "candidateId": candidate["candidateId"],
        "candidateManifestSha256": candidate["manifestSha256"],
        "modelFeatures": model_features,
        "viewId": trend["viewId"],
        **quality_versions,
        "userQualityMissingVersion": "11111111-1111-4111-8111-111111111111",
        "adminQualityVersion": quality_versions["userQualityOwnVersion"],
        "adminQualityCompareVersion": quality_versions["userQualitySharedVersion"],
        **active_sync_ids,
        "taskId": "",
        "experimentId": "",
        "batchId": "",
        "snapshotId": "",
        "reportId": "",
        "evidenceId": "",
        "uuid": str(uuid4()),
        "datasetCsv": dataset_source.read_bytes(),
        "importDescriptor": {
            "name": openstack["dataset"],
            "sourceKey": openstack["dataset"],
            "sourceUrl": "https://github.com/example/dataset",
            "revision": "a" * 40,
            "sourceSha256": openstack["file"]["sha256"],
            "citation": "Integration fixture",
            "featureSchemaVersion": openstack["schemaName"],
            "idField": "commit_id",
            "timeField": "author_date",
            "timeFormat": "iso8601",
            "labelRule": {"kind": "bugcount-positive"},
        },
        "unlabeledCsv": (
            "recordId,ns,nd,nf,ent,la,ld\n"
            "integration-row,1,2,3,0.5,10,1\n"
        ).encode("utf-8"),
    }


def _seed_authenticated_fixtures(client, app, fixtures: dict) -> None:
    user = {
        "username": fixtures["userUsername"],
        "password": fixtures["userPassword"],
    }
    response = client.post("/api/user/login", json=user)
    if response.status_code not in (200, 201):
        raise RuntimeError(f"user fixture login failed: {response.status_code} {response.text}")
    prediction = client.post("/api/v1/user/prediction-batches", json={
        "datasetVersion": fixtures["datasetVersion"],
        "modelId": fixtures["modelId"],
    })
    if prediction.status_code != 201:
        raise RuntimeError(f"user prediction fixture failed: {prediction.status_code} {prediction.text}")
    fixtures["batchId"] = prediction.json()["batchId"]
    fixtures["userBatchId"] = fixtures["batchId"]
    user_prediction = client.get(
        f"/api/v1/user/prediction-batches/{fixtures['userBatchId']}?limit=1",
    )
    if user_prediction.status_code != 200:
        raise RuntimeError(
            f"user prediction detail fixture failed: "
            f"{user_prediction.status_code} {user_prediction.text}"
        )
    user_records = user_prediction.json().get("records") or []
    if user_records:
        fixtures["userPredictionId"] = user_records[0]["predictionId"]

    admin = client.post("/api/admin/login", json={
        "username": fixtures["username"],
        "password": fixtures["password"],
    })
    if admin.status_code != 200:
        raise RuntimeError(f"admin fixture login failed: {admin.status_code} {admin.text}")
    prediction = client.post("/api/v1/predictions", json={
        "modelId": fixtures["modelId"],
        "featureSchemaVersion": fixtures["featureSchemaVersion"],
        "project": "integration-fixture",
        "record": {
            "recordId": fixtures["commitId"],
            "features": fixtures["modelFeatures"],
        },
    })
    if prediction.status_code != 201:
        raise RuntimeError(f"prediction fixture failed: {prediction.status_code} {prediction.text}")
    prediction_body = prediction.json()
    fixtures["predictionBatchId"] = prediction_body["batchId"]
    records = prediction_body.get("records") or []
    if records:
        fixtures["predictionId"] = (
            records[0].get("predictionId") or records[0].get("id")
        )

    reports = app.state.multi_project_reports.list()["reports"]
    if reports:
        fixtures["reportId"] = reports[0]["reportId"]
    evidence = client.get("/api/admin/evaluation-evidence")
    if evidence.status_code == 200 and evidence.json().get("evidence"):
        fixtures["evidenceId"] = evidence.json()["evidence"][0]["evidenceId"]

    # 跨账户质量报告必须面对真实存在的其他账户；归属行同时受外键约束。
    outsider = {
        "username": "integration-outsider",
        "password": fixtures["userPassword"],
    }
    registered = client.post("/api/user/register", json=outsider)
    if registered.status_code not in (200, 201):
        raise RuntimeError(
            f"outsider fixture registration failed: "
            f"{registered.status_code} {registered.text}"
        )
    storage = app.state.storage
    storage.add_dataset_owner(
        fixtures["userQualityOwnVersion"], fixtures["userUsername"],
    )
    storage.add_dataset_owner(
        fixtures["userQualityForeignVersion"], outsider["username"],
    )
    # 另一账户的私有校准父模型：用户跨账户请求必须被服务端拒绝。
    outsider_model = app.state.catalog.register_key(
        "calibration-outsider-parent", owner_user_id=outsider["username"])["model"]
    fixtures["calibrationOutsiderParentId"] = outsider_model["modelId"]


def _write_report_fixtures(root: Path) -> tuple[Path, Path]:
    report_root = root / "multi-project"
    report_root.mkdir()
    report = {
        "kind": "multi-project-training-report",
        "reportVersion": 1,
        "generatedUtc": "2026-12-02T00:00:00Z",
        "schema": "kamei14-git-v1",
        "metricSet": "metric-set-v2",
        "protocols": [],
        "methods": [],
        "projects": [],
        "failures": [],
        "results": {"logistic-regression-l2-v1": {"local": {
            "status": "complete",
            "targets": [],
        }}},
        "boundary": {},
    }
    (report_root / "multi-project-report.json").write_text(
        json.dumps(report, ensure_ascii=False),
        encoding="utf-8",
    )
    evidence_root = root / "evaluation-evidence"
    evidence_root.mkdir()
    evidence = {
        "format": "evaluation-matrix-v2",
        "generatedUtc": "2026-12-02T00:00:00Z",
        "datasets": [],
        "withinRepo": [],
        "leaveOneRepoOut": [],
        "baselines": [],
        "failures": [],
        "protocolSha256": "0" * 64,
        "protocol": {
            "budgetProtocolSha256": "0" * 64,
            "budgetProtocol": {"name": "integration-budget"},
            "datasets": [],
        },
    }
    (evidence_root / "integration-evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False),
        encoding="utf-8",
    )
    return report_root, evidence_root


class _FakeGitHub:
    """固定远端夹具：PR 1 保留原有单文件场景，PR 2/3 提供行级排序补丁。"""

    _BRANCHES = {
        1: ("e" * 40, "f" * 40),
        2: ("a2" * 20, "b2" * 20),
        3: ("a3" * 20, "b3" * 20),
    }
    _FILES = {
        1: [{
            "filename": "src/integration.py",
            "sha": "d" * 40,
            "status": "modified",
            "additions": 1,
            "deletions": 1,
            "patch": "@@ -1 +1 @@\n-old = 1\n+new = 2",
        }],
        2: [
            {
                "filename": "src/alpha.ts",
                "sha": "c2" * 20,
                "status": "modified",
                "additions": 6,
                "deletions": 0,
                "patch": (
                    "@@ -0,0 +1,6 @@\n"
                    "+const alpha = 1;\n"
                    "+function alphaValue(input: number) {\n"
                    "+  if (input > 0) {\n"
                    "+    return input * 2;\n"
                    "+  }\n"
                    "+}\n"
                ),
            },
            {
                "filename": "src/beta.ts",
                "sha": "d2" * 20,
                "status": "modified",
                "additions": 4,
                "deletions": 0,
                "patch": (
                    "@@ -0,0 +1,4 @@\n"
                    "+export function beta(items: string[]) {\n"
                    "+  for (const item of items) { console.log(item); }\n"
                    "+  return items.length;\n"
                    "+}\n"
                ),
            },
        ],
        3: [
            {
                "filename": "lib/gamma.ts",
                "sha": "c3" * 20,
                "status": "modified",
                "additions": 2,
                "deletions": 0,
                "patch": (
                    "@@ -0,0 +1,2 @@\n"
                    "+const gamma = () => 3;\n"
                    "+export default gamma;\n"
                ),
            },
            {
                "filename": "lib/delta.ts",
                "sha": "d3" * 20,
                "status": "removed",
                "additions": 0,
                "deletions": 2,
                "patch": (
                    "@@ -1,2 +0,0 @@\n"
                    "-const delta = 1;\n"
                    "-export default delta;\n"
                ),
            },
            {
                # additions 与 patch 不一致：固定快照读取会标记 patch 不完整。
                "filename": "lib/epsilon.ts",
                "sha": "e3" * 20,
                "status": "modified",
                "additions": 2,
                "deletions": 0,
                "patch": "@@ -0,0 +1 @@\n+const epsilon = 4;\n",
            },
        ],
    }

    def __init__(self):
        self.base, self.head = self._BRANCHES[1]

    def _pull_request(self, number=1):
        base, head = self._BRANCHES[number]
        return {
            "number": number,
            "title": (
                "Integration fixture" if number == 1
                else f"Line ranking fixture {number}"
            ),
            "body": (
                "Public fixture pull request" if number == 1
                else "Two-file fixed patch for PR line ranking"
            ),
            "state": "open",
            "merged": False,
            "draft": False,
            "user": {"login": "integration-author"},
            "updated_at": f"2026-12-0{number}T00:00:00Z",
            "base": {
                "sha": base,
                "ref": "main",
                "repo": {"full_name": "example/integration", "private": False},
            },
            "head": {
                "sha": head,
                "ref": f"feature-{number}",
                "repo": {"full_name": "example/integration", "private": False},
            },
            "changed_files": len(self._FILES[number]),
            "commits": 1,
        }

    def _commits(self, number):
        _, head = self._BRANCHES[number]
        return [{
            "sha": head,
            "commit": {
                "message": (
                    "integration change" if number == 1
                    else f"line ranking fixture {number}"
                ),
                "author": {"date": f"2026-12-0{number}T00:00:00Z"},
            },
        }]

    def __call__(self, path: str):
        if "/search/issues" in path:
            return {"total_count": 1}
        if path.rstrip("/") == "/repos/example/integration":
            return {"private": False}
        if "/pulls?" in path:
            return [self._pull_request(1)]
        if "/compare/" in path:
            return {"status": "ahead"}
        if "/pulls/" in path:
            tail = path.split("/pulls/", 1)[1]
            number_text = tail.split("/", 1)[0].split("?", 1)[0]
            if number_text.isdigit():
                number = int(number_text)
                if number in self._BRANCHES:
                    if tail == number_text:
                        return self._pull_request(number)
                    if "/files" in tail:
                        return self._FILES[number]
                    if "/commits" in tail:
                        return self._commits(number)
        if "/contents/" in path:
            content = b"old = 1\n" if "ref=" + self.base in path else b"new = 2\n"
            return {
                "type": "file",
                "encoding": "base64",
                "size": len(content),
                "content": base64.b64encode(content).decode("ascii"),
                "sha": self.head,
            }
        raise RuntimeError(f"unexpected GitHub fixture path: {path}")


def _line_ranking_model_identity() -> dict:
    """读取仓库内冻结的 JS/TS 行级研究模型身份，不训练也不替换模型。"""
    from jit_baseline.research import line_preview

    model = line_preview.load_model(None, "typescript")
    identity = line_preview.model_identity(model)
    return {
        "modelId": identity["id"],
        "method": identity["method"],
        "name": identity["name"],
        "sha256": identity["artifactSha256"],
        "releaseState": "trial",
        "inputSchema": identity.get("version") or "line-preview-model-v1",
    }


_REVIEW_KAMEI_FEATURES = {
    "ns", "nd", "nf", "entropy", "la", "ld", "lt", "fix", "ndev",
    "age", "nuc", "exp", "rexp", "sexp",
}
_REVIEW_FEATURE_ALIASES = {"ent": "entropy"}


def _review_number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        return None
    return int(value) if float(value).is_integer() else float(value)


def _review_template_expectation(explanation: dict) -> dict:
    """按冻结规则从已保存解释读取贡献最大的 Kamei 字段，作为断言期望。

    这里只读取保存产物并重算“绝对值最大、同值取较早条目”，不调用
    建议服务的模板选择逻辑，避免用同一实现证明自身。
    """
    candidates = []
    for index, item in enumerate(explanation.get("explanation") or []):
        if not isinstance(item, dict):
            continue
        feature = _REVIEW_FEATURE_ALIASES.get(
            item.get("feature"), item.get("feature"))
        if feature not in _REVIEW_KAMEI_FEATURES:
            continue
        delta = item.get("delta")
        if (
            isinstance(delta, bool)
            or not isinstance(delta, (int, float))
            or not math.isfinite(delta)
            or delta == 0
        ):
            continue
        candidates.append((abs(float(delta)), index, feature, item))
    if not candidates:
        raise RuntimeError("review suggestion fixture has no Kamei contribution")
    _, _, feature, item = max(candidates, key=lambda entry: (entry[0], -entry[1]))
    delta = float(item["delta"])
    direction = item.get("direction")
    value = _review_number(item.get("value"))
    baseline = _review_number(item.get("baseline"))
    if (
        value is None
        or baseline is None
        or direction != ("increases" if delta > 0 else "decreases")
    ):
        raise RuntimeError("review suggestion fixture contribution is incomplete")
    return {
        "source": "template",
        "templateVersion": delivery.REVIEW_SUGGESTION_TEMPLATE_VERSION,
        "suggestionId": f"commit-template-{feature}-v1",
        "feature": feature,
        "value": value,
        "baseline": baseline,
        "delta": delta,
        "direction": direction,
        "explanationMethod": explanation.get("explanationMethod"),
    }


def _expected_line_ranking_file_status(file: dict) -> str:
    if file.get("status") in ("removed", "deleted"):
        return "deleted"
    if not file.get("patchComplete"):
        return "patch-incomplete"
    return "not-in-analysis"


def _seed_line_ranking_run(app, fixtures: dict, repository_id: str, number: int, prefix: str) -> None:
    """用真实快照、真实行级模型与真实完成路径保存一份可排序的集成证据。

    行级分数由 ``build_line_evidence`` 使用仓库内冻结的行级模型从固定
    patch 计算；同步记录通过真实 ``sync.create`` 与 ``sync.complete``
    发布，不替换 API，也不手写行分数。
    """
    from jit_baseline.research.line_evidence import build_line_evidence
    from jit_baseline.research.pr_line_ranking import added_head_lines, build_line_ranking

    prepared = app.state.pr_review.refresh(
        "example", "integration", number, repository_id,
    )
    snapshot = prepared["snapshot"]
    model = _line_ranking_model_identity()
    sync_id = str(uuid4())
    now = delivery._now()
    app.state.sync.sync.create({
        "id": sync_id,
        "repository_url": "https://github.com/example/integration",
        "repository_id": repository_id,
        "branch": snapshot["headSha"],
        "commit_limit": 5000,
        "requested_strategy": "generic-model",
        "status": "scoring",
        "stage": "scoring",
        "model_id": model["modelId"],
        "model_strategy": "generic-model",
        "requested_model_id": model["modelId"],
        "resolved_model_id": model["modelId"],
        "head_commit": snapshot["headSha"],
        "analysis_branch": snapshot["headBranch"],
        "feature_schema_version": model["inputSchema"],
        "created_at": now,
        "updated_at": now,
        "source_kind": "pr",
        "source_snapshot_id": snapshot["snapshotId"],
    })
    added_lines, ranked_lines = {}, []
    for file in snapshot["files"]:
        if (
            file.get("status") in ("removed", "deleted")
            or not file.get("patchComplete")
        ):
            continue
        parsed = added_head_lines(file.get("patch"))
        if not parsed or not parsed[0]:
            continue
        evidence = build_line_evidence(
            source_kind="pr-snapshot",
            resource_id=snapshot["snapshotId"],
            repository_id=repository_id,
            commit_id=snapshot["headSha"],
            ref=snapshot["headSha"],
            path=file["path"],
            side="head",
            patch=file.get("patch"),
            patch_status=file.get("status") or "modified",
            patch_complete=True,
            expected_additions=file.get("additions"),
        )
        if evidence["status"] != "supported" or not evidence["lines"]:
            raise RuntimeError(
                f"line ranking fixture could not score {file['path']}: "
                f"{evidence['status']} {evidence.get('reason')}"
            )
        added_lines[file["path"]] = sorted(parsed[0])
        for item in evidence["lines"]:
            ranked_lines.append({
                "path": file["path"],
                "side": "head",
                "line": item["line"],
                "text": item["text"],
                "revision": snapshot["headSha"],
                "headLine": item["line"],
                "score": item["score"],
                "tokens": [],
            })
    evidence = {
        "schema": "pr-model-evidence-v1",
        "snapshotId": snapshot["snapshotId"],
        "baseSha": snapshot["baseSha"],
        "headSha": snapshot["headSha"],
        "syncId": sync_id,
        "model": {
            key: model[key]
            for key in ("modelId", "method", "name", "sha256", "releaseState")
        },
        "explanation": {
            "kind": "linear-logodds-line-v1", "unit": "logit", "available": True,
        },
        "inputSchema": model["inputSchema"],
        "commits": [{
            "commitId": snapshot["headSha"],
            "skippedFiles": [],
            "lines": ranked_lines,
        }],
    }
    app.state.sync.sync.complete(
        sync_id,
        repository_id,
        [{
            "id": snapshot["headSha"],
            "epoch": 1764547200,
            "risk": None,
            "scoreReason": "行级排序夹具：提交级分数不在本用例范围",
            "addedLines": sum(len(value) for value in added_lines.values()),
            "deletedLines": 0,
            "files": len(snapshot["files"]),
            "features": {},
            "label": 0,
            "labelNote": "not-observed",
            "subject": "line ranking fixture",
            "authorName": "integration-author",
        }],
        head_commit=snapshot["headSha"],
        dataset_version=None,
        run_id=f"fixture-{sync_id}",
        model_id=model["modelId"],
        analysis_branch=snapshot["headBranch"],
        feature_schema_version=model["inputSchema"],
        feature_source_json=json.dumps({
            "kind": "line-research-model", "modelSha256": model["sha256"],
        }),
        model_evidence=evidence,
    )
    ranking = build_line_ranking(
        snapshot,
        evidence,
        sync_id=sync_id,
        model_id=model["modelId"],
        model_sha256=model["sha256"],
    )
    fixtures.update({
        f"{prefix}SnapshotId": snapshot["snapshotId"],
        f"{prefix}SyncId": sync_id,
        f"{prefix}BaseSha": snapshot["baseSha"],
        f"{prefix}HeadSha": snapshot["headSha"],
        f"{prefix}ModelId": model["modelId"],
        f"{prefix}ModelMethod": model["method"],
        f"{prefix}ModelSha256": model["sha256"],
        f"{prefix}Population": ranking["population"],
        f"{prefix}AddedLines": added_lines,
        f"{prefix}Counts": {
            file["path"]: len(added_lines.get(file["path"], []))
            for file in snapshot["files"]
        },
        f"{prefix}Statuses": {
            file["path"]: (
                "scored" if file["path"] in added_lines
                else _expected_line_ranking_file_status(file)
            )
            for file in snapshot["files"]
        },
    })


def _seed_extended_fixtures(client, app, fixtures: dict) -> None:
    from jit_baseline import datasets as dataset_module
    from jit_baseline.data import parse_source, sha256
    from jit_baseline.ml.artifacts import Snapshot
    from jit_baseline.ml.model import predict_risks
    from jit_baseline.ml.training import validation_threshold_preview

    storage = app.state.storage
    now = delivery._now()
    for key, sync_id in fixtures.items():
        if key.startswith("activeSync") and key.endswith("Id"):
            app.state.sync.sync.update(
                sync_id,
                status="queued",
                stage="queued",
                error_code=None,
                error_message=None,
                completed_at=None,
                cancel_requested_at=None,
            )

    class _Worker:
        def __init__(self):
            self.tasks = []

        def submit(self, function, *args):
            self.tasks.append((function, args))
            future = Future()
            future.set_result(function(*args))
            return future

        def shutdown(self, wait=True):
            self.tasks.clear()

    class _DeferredExecutor:
        def submit(self, function, *args):
            future = Future()
            future.set_result(None)
            return future

        def shutdown(self, wait=True):
            return None

    from concurrent.futures import Future
    provider = _FakeGitHub()
    app.state.pr_review.request = provider
    app.state.pr_updates.executor.shutdown(wait=True)
    app.state.pr_updates.executor = _Worker()
    app.state.sync._executor.shutdown(wait=True)
    app.state.sync._executor = _Worker()
    app.state.updates.executor.shutdown(wait=True)
    app.state.updates.executor = _Worker()
    app.state.updates.probe = lambda url, branch, stop: {
        "head": "f" * 40,
        "branch": branch if branch != "HEAD" else "main",
    }
    prepared = app.state.pr_review.refresh(
        "example",
        "integration",
        1,
        fixtures["repositoryId"],
    )
    fixtures["snapshotId"] = prepared["snapshot"]["snapshotId"]
    fixtures["prPath"] = "src/integration.py"
    analyzed = app.state.pr_review.analyze(
        fixtures["snapshotId"],
        {"modelId": fixtures["modelId"]},
        authorize=lambda _model_id: None,
        can_view=lambda _model_id: True,
    )
    analysis = analyzed["analyses"][0]
    if analysis["sync"]["status"] != "completed":
        sync_id = analysis["sync"]["syncId"]
        snapshot, model_payload = app.state.catalog.load_model(fixtures["modelId"])
        dataset_record = app.state.storage.commit(
            fixtures["datasetVersion"],
            fixtures["datasetCommitId"],
        )
        names = snapshot.schema.in_model_names()
        values = [
            dataset_record["features"].get(
                "entropy", dataset_record["features"].get("ent"),
            )
            if name == "ent" else dataset_record["features"][name]
            for name in names
        ]
        risk = predict_risks(
            snapshot.model,
            [{"features": values}],
            snapshot.schema,
        )[0]
        app.state.sync.sync.update(
            sync_id,
            status="scoring",
            stage="scoring",
            error_code=None,
            error_message=None,
            completed_at=None,
        )
        app.state.sync.sync.complete(
            sync_id,
            fixtures["repositoryId"],
            [{
                "id": prepared["snapshot"]["headSha"],
                "epoch": 1764547200,
                "risk": risk,
                "addedLines": 1,
                "deletedLines": 1,
                "files": 1,
                "features": dataset_record["features"],
                "label": 0,
            }],
            head_commit=prepared["snapshot"]["headSha"],
            dataset_version=fixtures["datasetVersion"],
            run_id=model_payload["runId"],
            model_id=fixtures["modelId"],
            analysis_branch=prepared["snapshot"]["headBranch"],
            feature_schema_version=snapshot.schema.name,
        )
        analysis = app.state.pr_review.analyses(fixtures["snapshotId"])["analyses"][0]
        if analysis["sync"]["status"] != "completed":
            raise RuntimeError("PR analysis fixture completion failed")
    fixtures["prAnalysisId"] = analysis["sync"]["syncId"]
    # 行级排序：成功与并发使用两文件真实固定补丁；业务边界使用含删除与
    # patch 不完整文件的第二份固定快照；能力边界复用已完成但没有行级
    # 证据的普通 PR 分析。
    fixtures["lineRankingUnavailableSyncId"] = fixtures["prAnalysisId"]
    fixtures["lineRankingUnknownSyncId"] = str(uuid4())
    _seed_line_ranking_run(app, fixtures, fixtures["repositoryId"], 2, "lineRanking")
    _seed_line_ranking_run(
        app, fixtures, fixtures["repositoryId"], 3, "lineRankingBoundary",
    )

    training = app.state.training
    manifest = next(
        item for version, item in dataset_module.load_all(
            BACKEND / "data" / "datasets"
        ).items()
        if version == fixtures["trainingDatasetVersion"]
    )
    manifest_path = Path(manifest["manifestPath"])
    if not manifest_path.is_absolute():
        manifest_path = BACKEND / manifest_path
    digest = sha256(manifest_path.read_bytes())
    split_preset = "temporal-70-15-15"
    maturity_policy = "mature-only"
    artifact_key = "jit-current-v2-pooled-logistic-regression-l2-v1"
    suite_manifest = json.loads(
        (BACKEND / "artifacts" / artifact_key / "manifest.json").read_text(
            encoding="utf-8",
        )
    )
    compare_manifest = json.loads(
        (
            BACKEND / "artifacts" /
            "jit-current-v2-pooled-decision-tree-v1" / "manifest.json"
        ).read_text(encoding="utf-8")
    )
    fixtures["suiteRunId"] = suite_manifest["runId"]
    fixtures["runIds"] = [suite_manifest["runId"], compare_manifest["runId"]]
    suite_summary = json.loads(
        (BACKEND / "artifacts" / artifact_key / "summary.json").read_text(
            encoding="utf-8",
        )
    )
    artifact_dir = BACKEND / "artifacts" / artifact_key
    snapshot = Snapshot.load(artifact_dir)
    split_document = json.loads(
        (artifact_dir / "split.json").read_text(encoding="utf-8")
    )
    source_manifest = Path(manifest["file"]["path"])
    if not source_manifest.is_absolute():
        source_manifest = BACKEND / source_manifest
    source_records, _ = parse_source(
        source_manifest.read_bytes(),
        manifest["schemaName"],
        manifest["cohort"],
    )
    by_id = {record["id"]: record for record in source_records}
    validation_ids = split_document["partitions"]["validation"]["ids"]
    validation_records = [by_id[record_id] for record_id in validation_ids]
    names = snapshot.schema.in_model_names()
    risks = predict_risks(
        snapshot.model,
        [{
            "features": [
                record["metrics"]["entropy" if name == "ent" else name]
                for name in names
            ],
        } for record in validation_records],
        snapshot.schema,
    )
    suite_summary["metricsByPartition"]["validation"]["thresholdPreview"] = (
        validation_threshold_preview(validation_records, risks)
    )
    suite_fields = {
        "artifact_key": artifact_key,
        "artifact_run_id": suite_manifest["runId"],
        "run_id": suite_summary["runId"],
        "feature_schema_version": suite_summary["featureSchema"]["name"],
        "metrics_json": json.dumps(suite_summary["metrics"], sort_keys=True),
        "metrics_by_partition_json": json.dumps(
            suite_summary["metricsByPartition"],
            sort_keys=True,
        ),
        "split_json": json.dumps(suite_summary["split"], sort_keys=True),
        "split_policy_json": json.dumps(
            suite_summary["splitPolicy"],
            sort_keys=True,
        ),
        "maturity_json": json.dumps(suite_summary["maturity"], sort_keys=True),
        "data_scale_json": json.dumps(suite_summary["dataScale"], sort_keys=True),
        "training_performance_json": json.dumps(
            suite_summary["trainingPerformance"],
            sort_keys=True,
        ),
    }
    task_ids = {}
    task_rows = {}
    for key, method, status in (
        ("activeTrainingTaskId", "logistic-regression-l2-v1", "queued"),
        ("failedTrainingTaskId", "decision-tree-v1", "failed"),
        ("completedTrainingTaskId", "random-forest-v1", "succeeded"),
    ):
        task_id, row = training._plan_task(
            dataset_version=fixtures["trainingDatasetVersion"],
            manifest_path=str(manifest["manifestPath"]),
            digest=digest,
            method=method,
            metric_set="metric-set-v2",
            created_by="integration-maintainer",
            request_id=str(uuid4()),
            split_preset=split_preset,
            maturity_policy=maturity_policy,
        )
        row["status"] = status
        row["stage"] = "queued" if status == "queued" else (
            "failed" if status == "failed" else "completed"
        )
        task_rows[key] = row
        training.tasks.create(row)
        task_ids[key] = task_id
        if status != "queued":
            training.tasks.update(
                task_id,
                error_code="TRAINING_WORKER_EXITED" if status == "failed" else None,
                error_message="integration fixture" if status == "failed" else None,
                completed_at=now,
            )
    fixtures.update(task_ids)
    fixtures["taskId"] = task_ids["failedTrainingTaskId"]
    training.tasks.update(
        task_ids["completedTrainingTaskId"],
        owner_user_id=fixtures["userUsername"],
        model_id=fixtures["modelId"],
        **suite_fields,
    )

    experiment_id = str(uuid4())
    experiment_task_id, experiment_task_row = training._plan_task(
        dataset_version=fixtures["trainingDatasetVersion"],
        manifest_path=str(manifest["manifestPath"]),
        digest=digest,
        method="logistic-regression-l2-v1",
        metric_set="metric-set-v2",
        created_by="integration-maintainer",
        request_id=str(uuid4()),
        split_preset=split_preset,
        maturity_policy=maturity_policy,
        experiment_id=experiment_id,
        owner_user_id=fixtures["userUsername"],
    )
    training.tasks.experiment_create({
        "id": experiment_id,
        "dataset_version": fixtures["trainingDatasetVersion"],
        "dataset_manifest": str(manifest["manifestPath"]),
        "manifest_sha256": digest,
        "metric_set": "metric-set-v2",
        "split_preset": split_preset,
        "class_policy_json": None,
        "seed": 2026,
        "signature": sha256(experiment_id.encode()),
        "request_id": str(uuid4()),
        "created_by": "integration-maintainer",
        "created_at": now,
        "owner_user_id": fixtures["userUsername"],
    }, [(experiment_task_id, experiment_task_row)])
    training.tasks.update(
        experiment_task_id,
        status="succeeded",
        stage="completed",
        completed_at=now,
        model_id=fixtures["modelId"],
        **suite_fields,
    )
    fixtures["experimentId"] = experiment_id
    fixtures["experimentTaskId"] = experiment_task_id

    build_ids = {}
    for key, status in (
        ("activeDatasetBuildId", "queued"),
        ("failedDatasetBuildId", "failed"),
        ("completedDatasetBuildId", "completed"),
    ):
        task_id = str(uuid4())
        app.state.dataset_builds.tasks.create({
            "id": task_id,
            "repository_id": fixtures["repositoryId"],
            "repository_url": "https://github.com/example/integration",
            "branch": "main",
            "since": None,
            "until": None,
            "commit_limit": 100,
            "status": status,
            "stage": "queued" if status == "queued" else (
                "failed" if status == "failed" else "completed"
            ),
            "error_code": "DATASET_BUILD_WORKER_EXITED" if status == "failed" else None,
            "error_message": "integration fixture" if status == "failed" else None,
            "created_by": "integration-maintainer",
            "request_id": str(uuid4()),
            "dataset_name": "integration-build",
            "dataset_version": fixtures["datasetVersion"] if status == "completed" else None,
            "reused": 0,
            "created_at": now,
            "updated_at": now,
            "completed_at": now if status != "queued" else None,
        })
        build_ids[key] = task_id
    fixtures.update(build_ids)

    batch_ids = {}
    for key, status in (
        ("activePRBatchId", "running"),
        ("failedPRBatchId", "failed"),
        ("completedPRBatchId", "completed"),
    ):
        batch_id = str(uuid4())
        with storage.connection(write=True) as db:
            db.execute(
                "INSERT INTO pr_batch("
                "id,repository_id,model_id,status,discovery_complete,discovered,"
                "error_code,error_message,retry_of,request_id,created_at,"
                "updated_at,completed_at"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    batch_id,
                    fixtures["repositoryId"],
                    fixtures["modelId"],
                    status,
                    1,
                    1,
                    "PR_SOURCE_UNAVAILABLE" if status == "failed" else None,
                    "integration fixture" if status == "failed" else None,
                    None,
                    str(uuid4()),
                    now,
                    now,
                    now if status not in {"running"} else None,
                ),
            )
            db.execute(
                "INSERT INTO pr_batch_item VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    batch_id,
                    1,
                    "failed" if status == "failed" else "submitted",
                    fixtures["snapshotId"],
                    None,
                    fixtures["modelId"],
                    "PR_SOURCE_UNAVAILABLE" if status == "failed" else None,
                    "integration fixture" if status == "failed" else None,
                    now,
                ),
            )
        batch_ids[key] = batch_id
    fixtures.update(batch_ids)

    # Case execution must observe the same active-work deduplication contract
    # consistently; failing workers would otherwise finish between concurrent
    # requests and turn a reuse assertion into a race.
    app.state.sync._executor.shutdown(wait=True)
    app.state.sync._executor = _DeferredExecutor()
    app.state.dataset_builds._executor.shutdown(wait=True)
    app.state.dataset_builds._executor = _DeferredExecutor()

    # 生命周期与发布评价只对 PR 研究模型开放。集成测试不携带真实训练产物，
    # 因此登记一行结构完整的 PR 试跑模型夹具；API 行为（状态机、报告校验）
    # 仍由真实服务代码验证，夹具只替代模型包文件。
    research_model_id = str(uuid4())
    research_run_id = str(uuid4())
    research_artifact_run = sha256(b"integration-research-run")
    research_dataset_id = str(uuid4())
    research_dataset_version = "jitline:integration:fixture"
    research_schema = {
        "version": "jitline-git-java-v1",
        "jsonPredictionSupported": False,
        "input": "pinned-git-commit",
    }
    research_payload = {
        "modelId": research_model_id,
        "runId": research_run_id,
        "datasetVersion": research_dataset_id,
        "artifactRunId": research_artifact_run,
        "artifactDatasetVersion": research_dataset_version,
        "artifactModelId": "jitline-java-trial-v1",
        "method": "jitline-java-trial-v1",
        "name": "JITLine · Java 试用（集成夹具）",
        "sha256": sha256(b"integration-research-model"),
        "featureSchemaVersion": "jitline-git-java-v1",
        "featureSchema": research_schema,
        "jsonPredictionSupported": False,
        "ownerUserId": None,
        "origin": "local",
        "trainingEnvironment": {},
        "verificationEnvironment": {},
        "reproducibility": {"status": "trial"},
        "languages": ["java"],
        "tasks": ["commit-score", "line-ranking"],
        "releaseState": "trial",
        "explanationKind": "lime-token-contribution",
        "limitations": ["集成测试夹具，不代表真实训练产物。"],
    }
    research_location_id = str(uuid4())
    with storage.connection(write=True) as db:
        db.execute(
            "INSERT INTO dataset_version VALUES (?,?,?)",
            (research_dataset_id, research_dataset_version, "{}"),
        )
        db.execute(
            "INSERT INTO experiment_run VALUES (?,?,?,?,?)",
            (
                research_run_id,
                research_artifact_run,
                research_dataset_id,
                "{}",
                json.dumps(research_schema),
            ),
        )
        db.execute(
            "INSERT INTO run_location VALUES (?,?,?,?,?,?,?)",
            (
                research_location_id,
                research_run_id,
                "integration-research-model",
                json.dumps({
                    "manifest": {"dataset": {}, "format": "jitline"},
                    "sha256": research_artifact_run,
                }),
                "{}",
                "{}",
                delivery._now(),
            ),
        )
        db.execute(
            "INSERT INTO model_version "
            "(id,run_id,preferred_location_id,state,error_code,payload_json,owner_user_id,lifecycle_state) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                research_model_id,
                research_run_id,
                research_location_id,
                "ready",
                None,
                json.dumps(research_payload, ensure_ascii=False),
                None,
                "trial",
            ),
        )
    fixtures["researchModelId"] = research_model_id
    # PR 研究试用包没有冻结的验证/测试分区，是管理员校准的不可校准边界。
    fixtures["calibrationUnavailableModelId"] = research_model_id
    fixtures["researchReport"] = {
        "kind": "research-model-evaluation-report",
        "reportVersion": 1,
        "model": {
            "modelId": research_model_id,
            "artifactRunId": research_artifact_run,
            "modelSha256": research_payload["sha256"],
        },
        "protocol": {
            "name": "integration-evaluation",
            "version": "1",
            "description": "集成测试评价协议",
        },
        "sample": {
            "repositories": [{
                "name": "example/integration",
                "url": "https://github.com/example/integration",
                "revision": "main",
            }],
            "commitCount": 100,
            "positiveCount": 10,
            "lineCount": None,
        },
        "languages": ["java"],
        "commitMetrics": {
            "averagePrecision": 0.5,
            "rocAuc": 0.7,
            "recall20Loc": 0.4,
            "popt": 0.3,
        },
        "metricReasons": {},
        "lineMetrics": {
            "available": False,
            "reason": "集成测试不评价行级指标",
        },
        "latency": {
            "p50Ms": None,
            "p95Ms": None,
            "reason": "集成测试未测量延迟",
        },
        "sampleThresholds": {
            "minCommits": 10,
            "minPositiveCommits": 1,
            "met": True,
            "reasons": [],
        },
        "conclusion": {
            "status": "unqualified",
            "summary": "集成测试样本，仅用于接口交付验证",
            "reasons": [],
        },
        "approvedBy": "integration-maintainer",
        "generatedAt": "2026-01-01T00:00:00Z",
    }

    # 审查工作单与提醒已读按账户保存；案例使用 reader 账户的真实归属。
    review_key = "example/integration#1"
    fixtures["reviewWorkKey"] = review_key
    fixtures["reviewWork"] = {
        "key": review_key,
        "owner": "example",
        "name": "integration",
        "number": 1,
        "interest": "active",
        "revision": 0,
        "latestSnapshotId": "snapshot-integration",
        "viewedSnapshotId": "snapshot-integration",
        "rounds": {
            "snapshot-integration": {
                "source": {"snapshotId": "snapshot-integration"},
                "questions": [],
                "progress": {},
            },
        },
    }
    with storage.connection(write=True) as db:
        db.execute(
            "UPDATE repository SET owner_user_id=? WHERE id=?",
            (fixtures["userUsername"], fixtures["repositoryId"]),
        )
        db.execute(
            "UPDATE user_account SET github_login=? WHERE username=?",
            ("integration-reader-gh", fixtures["userUsername"]),
        )


def _deepseek_handler(fixtures: dict):
    """MockTransport 假 DeepSeek：测试不访问真实网络，也不读取真实密钥。"""

    def handle(request: httpx.Request):
        key = request.headers.get("Authorization", "")
        body = json.loads(request.content or b"{}")
        messages = body.get("messages") or []
        if len(messages) == 1 and messages[0].get("content") == "ping":
            if "rate" in key:
                return httpx.Response(429, json={"error": "rate limited"})
            return httpx.Response(200, json={
                "choices": [{"message": {"content": '{"ok":true}'}}],
            })
        prompt = messages[-1].get("content", "") if messages else ""
        line = 4
        if "\n" in prompt:
            try:
                line = int(json.loads(prompt.split("\n", 1)[1])["target"]["startLine"])
            except (ValueError, KeyError, TypeError):
                line = 4
        fixtures.setdefault("_ai_calls", []).append(line)
        gate = fixtures.get("_ai_response_gate")
        if gate is not None and not gate.wait(timeout=15):
            raise AssertionError("等待两次创建请求返回超时")
        content = json.dumps({"suggestions": [
            {"line": line, "problem": "空 catch 忽略异常",
             "suggestion": "记录并重新抛出", "risk": "medium"},
            {"line": 999999, "problem": "越界行", "suggestion": "不应保存",
             "risk": "low"},
        ]}, ensure_ascii=False)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 22,
                      "total_tokens": 33},
        })

    return handle


def _seed_ai_review_fixtures(app, fixtures: dict) -> None:
    """一次性库中的公开/私有 PR 快照、规则命中与公开状态缓存。"""
    storage = app.state.storage
    now = delivery._now()
    patch = """@@ -1,4 +1,6 @@
 public class ReviewHandler {
-    void run() {}
+    void run() {
+        try { work(); }
+        catch (Exception e) { }
+    }
 }"""
    path = "src/main/java/demo/ReviewHandler.java"
    for visibility, number in (("public", 101), ("private", 102)):
        repository, _ = app.state.sync.create_repository({
            "repositoryUrl": f"https://github.com/example/ai-review-{visibility}",
        })
        snapshot_id = f"ai-{visibility}-snapshot"
        head = ("a1" if visibility == "public" else "b1") * 20
        payload = {
            "snapshotId": snapshot_id,
            "repositoryId": repository["repositoryId"],
            "owner": "example",
            "name": f"ai-review-{visibility}",
            "number": number,
            "title": "AI review fixture",
            "author": "integration-author",
            "url": f"https://github.com/example/ai-review-{visibility}/pull/{number}",
            "updatedAt": now,
            "draft": False,
            "remoteState": "open",
            "baseSha": "c" * 40,
            "headSha": head,
            "baseBranch": "main",
            "headBranch": "feature",
            "baseRepository": f"example/ai-review-{visibility}",
            "headRepository": f"example/ai-review-{visibility}",
            "capturedAt": now,
            "body": "",
            "files": [{
                "path": path, "previousPath": None, "blobSha": "d" * 40,
                "status": "modified", "additions": 5, "deletions": 1,
                "patch": patch, "patchComplete": True,
            }],
            "totalFiles": 1,
            "filesComplete": True,
            "commits": [{"sha": head, "message": "handle review"}],
            "totalCommits": 1,
            "commitsComplete": True,
            "previousSnapshotId": None,
            "historyRelation": "first",
        }
        with storage.connection(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO pr_snapshot"
                "(id,repository_id,owner,name,number,base_sha,head_sha,payload_json,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (snapshot_id, repository["repositoryId"], payload["owner"],
                 payload["name"], number, payload["baseSha"], head,
                 json.dumps(payload, ensure_ascii=False), now),
            )
            db.execute(
                "INSERT OR REPLACE INTO pr_latest"
                "(repository_id,owner,name,number,snapshot_id,remote_state,checked_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (repository["repositoryId"], payload["owner"], payload["name"],
                 number, snapshot_id, "open", now),
            )
            if visibility == "public":
                coverage = {"files": [{
                    "path": path, "side": "head", "reason": None,
                    "analyzerVersion": "java-rules-v1", "ruleVersion": "1",
                    "status": "current", "language": "java",
                }]}
                db.execute(
                    "INSERT OR REPLACE INTO pr_candidate_run"
                    "(snapshot_id,analyzer_version,status,coverage_json,created_at) "
                    "VALUES (?,?,?,?,?)",
                    (snapshot_id, "java-rules-v1", "complete",
                     json.dumps(coverage, ensure_ascii=False), now),
                )
                db.execute(
                    "INSERT OR REPLACE INTO pr_candidate"
                    "(snapshot_id,analyzer_version,side,path,line,rule_id,"
                    "rule_version,message,evidence) VALUES (?,?,?,?,?,?,?,?,?)",
                    (snapshot_id, "java-rules-v1", "head", path, 4,
                     "java-empty-catch", "1", "空 catch 块",
                     "catch (Exception e) { }"),
                )
                db.execute(
                    "INSERT OR REPLACE INTO repository_public_state"
                    "(owner,name,is_public,checked_at,payload_json) VALUES (?,?,?,?,?)",
                    ("example", "ai-review-public", 1, now,
                     json.dumps({"private": False, "visibility": "public",
                                 "fullName": "example/ai-review-public"},
                                ensure_ascii=False)),
                )
        fixtures[f"ai{visibility.title()}SnapshotId"] = snapshot_id
    fixtures["aiPath"] = path
    fixtures["aiMissingSnapshotId"] = "missing-ai-snapshot"
    fixtures["aiTestKey"] = "sk-" + "test-only-" + "x" * 32
    fixtures["aiTestKeyLast4"] = fixtures["aiTestKey"][-4:]
    fixtures["aiRateLimitedKey"] = "sk-rate-limited-" + "x" * 24
    fixtures["aiRequestId"] = ""
    fixtures.setdefault("_ai_calls", [])


def _ensure_ai_request(app, fixtures: dict) -> str:
    if fixtures.get("aiRequestId"):
        return fixtures["aiRequestId"]
    username = fixtures["userUsername"]
    app.state.deepseek_keys.save(username, fixtures["aiTestKey"], "deepseek-chat")
    result = app.state.ai_review.create(username, {
        "snapshotId": fixtures["aiPublicSnapshotId"],
        "path": fixtures["aiPath"], "side": "head",
        "startLine": 4, "endLine": 4,
    })
    request_id = result["request"]["requestId"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        request = app.state.ai_review.get(username, request_id)["request"]
        if request["status"] != "running":
            break
        time.sleep(0.02)
    fixtures["aiRequestId"] = request_id
    return request_id


def _prepare_ai_case(app, case: dict, fixtures: dict) -> None:
    operation = case["operationId"]
    if operation not in delivery.DEEPSEEK_OPERATION_IDS and operation not in delivery.AI_REVIEW_OPERATION_IDS:
        return
    username = fixtures["userUsername"]
    fixtures["_ai_calls_before_case"] = len(fixtures.get("_ai_calls") or [])
    app.state.deepseek_keys.save(username, fixtures["aiTestKey"], "deepseek-chat")
    scenario = case["scenario"]
    if operation == delivery.AI_REVIEW_LIST_OPERATION_ID and scenario in {
            "normal", "business_assertion", "concurrency_failure"}:
        _ensure_ai_request(app, fixtures)
    if operation == delivery.DEEPSEEK_DELETE_OPERATION_ID and scenario == "business_assertion":
        _ensure_ai_request(app, fixtures)
        app.state.deepseek_keys.save(username, fixtures["aiTestKey"], "deepseek-chat")


def _ai_assertion(kind: str, assertion: dict, actual: dict, case: dict,
                  fixtures: dict, client) -> bool:
    resolved = _resolve_fixture(assertion, _case_fixtures(case, fixtures))
    body = actual.get("_body") or {}
    bodies = actual.get("_parallelBodies") or []
    username = fixtures["userUsername"]
    key = fixtures["aiTestKey"]

    def status_body():
        response = client.get("/api/v1/user/deepseek")
        return response.json() if response.status_code == 200 else {}

    if kind == "deepseek_settings_contract":
        masked = body.get("maskedKey")
        suffix = resolved.get("maskedSuffix")
        return bool(
            body.get("configured") is resolved.get("configured")
            and body.get("needsReentry") is False
            and body.get("model") == resolved.get("model")
            and (suffix is None or masked == "sk-…" + str(suffix))
            and key not in json.dumps(body, ensure_ascii=False)
        )
    if kind == "deepseek_availability_contract":
        availability = body.get("availability") or {}
        repository = availability.get("repository") or {}
        return bool(
            repository.get("state") == resolved.get("state")
            and availability.get("eligible") is resolved.get("eligible")
            and availability.get("reasonCode") == resolved.get("reasonCode")
            and availability.get("snapshotId") == fixtures[
                "aiPrivateSnapshotId" if resolved["state"] == "private" else "aiPublicSnapshotId"]
        )
    if kind == "deepseek_key_persisted":
        with fixtures["_storage"].connection() as db:
            row = db.execute(
                "SELECT ciphertext,model,key_last4 FROM user_deepseek_key "
                "WHERE username=?", (username,)).fetchone()
        return bool(
            row is not None
            and key not in row["ciphertext"]
            and row["key_last4"] == key[-4:]
            and row["model"] == "deepseek-chat"
            and status_body().get("configured") is True
        )
    if kind == "deepseek_key_single_row":
        with fixtures["_storage"].connection() as db:
            rows = db.execute(
                "SELECT ciphertext,key_last4 FROM user_deepseek_key "
                "WHERE username=?", (username,)).fetchall()
        return bool(
            len(rows) == 1 and key not in rows[0]["ciphertext"]
            and rows[0]["key_last4"] == key[-4:]
        )
    if kind == "deepseek_key_deleted":
        with fixtures["_storage"].connection() as db:
            row = db.execute(
                "SELECT 1 FROM user_deepseek_key WHERE username=?",
                (username,)).fetchone()
            suggestions = db.execute(
                "SELECT COUNT(*) FROM ai_review_suggestion s "
                "JOIN ai_review_request r ON r.id=s.request_id "
                "WHERE r.username=? AND r.snapshot_id=?",
                (username, fixtures["aiPublicSnapshotId"])).fetchone()[0]
        passed = row is None and status_body().get("configured") is False
        if assertion.get("requireSuggestions"):
            passed = passed and suggestions > 0
        return passed
    if kind == "deepseek_test_contract":
        return bool(
            body.get("status") == resolved.get("status")
            and body.get("model") == resolved.get("model")
            and isinstance(body.get("message"), str) and body["message"]
            and key not in json.dumps(body, ensure_ascii=False)
        )
    if kind == "deepseek_test_persisted":
        state = status_body()
        return bool(
            state.get("lastVerifiedStatus") == "available"
            and state.get("lastVerifiedAt")
        )
    if kind == "ai_review_contract":
        request = body.get("request") or {}
        suggestions = request.get("suggestions")
        passed = bool(
            request.get("status") == resolved.get("status")
            and request.get("source") == "llm"
            and request.get("verified") is False
            and "未验证" in (request.get("label") or "")
            and request.get("path") == resolved.get("path")
            and request.get("startLine") == resolved.get("startLine")
            and request.get("endLine") == resolved.get("endLine")
            and request.get("templateVersion") == resolved.get("templateVersion")
            and key not in json.dumps(body, ensure_ascii=False)
        )
        if resolved.get("suggestions") is False:
            passed = passed and suggestions == []
        return passed
    if kind == "ai_review_completed":
        request_id = ((body.get("request") or {}).get("requestId"))
        if not request_id:
            return False
        deadline = time.monotonic() + 10
        request = {}
        while time.monotonic() < deadline:
            response = client.get(
                "/api/v1/user/ai-review-requests",
                params={"snapshotId": resolved.get("snapshotId"),
                        "requestId": request_id})
            if response.status_code != 200:
                return False
            request = response.json().get("request") or {}
            if request.get("status") != "running":
                break
            time.sleep(0.02)
        suggestions = request.get("suggestions") or []
        return bool(
            request.get("status") == "completed"
            and any(item.get("line") == resolved.get("line") for item in suggestions)
            and request.get("droppedCount") == resolved.get("droppedCount")
            and request.get("source") == "llm"
            and key not in json.dumps(request, ensure_ascii=False)
        )
    if kind == "ai_review_single_request":
        ids = [
            ((item.get("request") or {}).get("requestId"))
            for item in bodies
        ]
        if not ids or not ids[0]:
            return False
        deadline = time.monotonic() + 10
        status = None
        while time.monotonic() < deadline:
            response = client.get(
                "/api/v1/user/ai-review-requests",
                params={"snapshotId": fixtures["aiPublicSnapshotId"],
                        "requestId": ids[0]})
            if response.status_code != 200:
                return False
            status = (response.json().get("request") or {}).get("status")
            if status != "running":
                break
            time.sleep(0.02)
        delta = len(fixtures.get("_ai_calls") or []) - fixtures.get("_ai_calls_before_case", 0)
        return bool(
            len(ids) == 2 and all(ids) and len(set(ids)) == 1
            and all(item.get("source") == "llm"
                    for item in ((entry.get("request") or {}) for entry in bodies))
            and sum(entry.get("reused") is True for entry in bodies) == 1
            and sum(entry.get("reused") is False for entry in bodies) == 1
            and status == "completed" and delta == 1
            and key not in json.dumps(bodies, ensure_ascii=False)
        )
    if kind == "ai_review_list_contract":
        requests = body.get("requests")
        if not isinstance(requests, list) or len(requests) < resolved.get("minimum", 0):
            return False
        if body.get("snapshotId") != resolved["snapshotId"]:
            return False
        if case["scenario"] == "boundary":
            return requests == []
        path = resolved.get("path")
        matching = [item for item in requests if item.get("path") == path]
        return bool(
            matching and matching[0].get("status") == "completed"
            and matching[0].get("source") == "llm"
            and matching[0].get("suggestions")
            and key not in json.dumps(body, ensure_ascii=False)
        )
    if kind == "no_plaintext_key":
        value = resolved.get("value")
        serialized = json.dumps({"body": body, "parallel": bodies}, ensure_ascii=False)
        return bool(value and value not in serialized
                    and fixtures["aiRateLimitedKey"] not in serialized)
    return False


def _run_cases(
    catalog: dict,
    output: Path,
    *,
    limit: int | None = None,
    operation_ids: list[str] | None = None,
) -> dict:
    logging.getLogger("jit.catalog").setLevel(logging.WARNING)
    os.environ["JIT_SECRET_KEY"] = base64.urlsafe_b64encode(b"p6b-integration-master-key!").decode()
    from fastapi.testclient import TestClient

    from jit_baseline.api import create_app

    git_head = _git_head()
    # ``tempfile.mkdtemp`` creates directories with an ACL that SQLite cannot
    # reopen in the Windows sandbox used for verification. A default-created
    # child directory is writable and is removed after the isolated run.
    temp_root = ROOT / "backend" / f"integration-cases-{uuid4().hex}"
    temp_root.mkdir()
    database = temp_root / "catalog.sqlite3"
    artifact_root = temp_root / "artifacts"
    artifact_root.mkdir(parents=True)
    dataset_root = ROOT / "backend" / "data" / "datasets"
    report_root, evidence_root = _write_report_fixtures(temp_root)
    os.environ["JIT_MULTI_PROJECT_REPORT_ROOT"] = str(report_root)
    from jit_baseline.reports import evaluation_evidence
    evaluation_evidence.DEFAULT_ROOTS = (evidence_root,)
    from jit_baseline.catalog_storage import CatalogStorage
    storage = CatalogStorage(database)
    storage.initialize()
    shutil.copytree(BACKEND / "artifacts" / "baseline", artifact_root / "baseline")
    shutil.copytree(
        BACKEND / "artifacts" / "jit-current-v2-pooled-logistic-regression-l2-v1",
        artifact_root / "jit-current-v2-pooled-logistic-regression-l2-v1",
    )
    shutil.copytree(
        BACKEND / "artifacts" / "jit-current-v2-pooled-decision-tree-v1",
        artifact_root / "jit-current-v2-pooled-decision-tree-v1",
    )
    results = []
    try:
        from jit_baseline.catalog import ModelCatalog
        from jit_baseline.errors import BaselineError
        from jit_baseline.services.dataset_builds import DatasetBuildService
        from jit_baseline.services.sync import SyncService
        from jit_baseline.services.training_tasks import TrainingTaskService

        catalog_object = ModelCatalog(storage, artifact_root)

        def fail_sync(*_args, **_kwargs):
            raise BaselineError("REPOSITORY_UNAVAILABLE", "isolated sync fixture stops before network")

        def fail_training(*_args, **_kwargs):
            raise BaselineError("TRAINING_WORKER_EXITED", "isolated training fixture stops before execution")

        def fail_build(*_args, **_kwargs):
            raise BaselineError("DATASET_BUILD_WORKER_EXITED", "isolated build fixture stops before network")

        sync_service = SyncService(
            storage,
            catalog_object,
            dataset_root=dataset_root,
            artifact_root=artifact_root,
            allow_local=True,
            collect_fn=fail_sync,
        )
        training_service = TrainingTaskService(
            storage,
            catalog_object,
            artifact_root=artifact_root,
            dataset_root=dataset_root,
            runner=fail_training,
        )
        dataset_build_service = DatasetBuildService(
            storage,
            dataset_root,
            allow_local=True,
            runner=fail_build,
            probe=lambda url, branch: {"head": "a" * 40, "branch": branch},
        )
        app = create_app(
            database=database,
            artifact_root=artifact_root,
            dataset_root=dataset_root,
            sync_service=sync_service,
            training_service=training_service,
            dataset_build_service=dataset_build_service,
        )
        fixtures = _seed_core_fixtures(app, storage, dataset_root, artifact_root)
        fixtures["_storage"] = storage
        with TestClient(app) as client:
            credentials = {
                "username": fixtures["username"],
                "password": fixtures["password"],
            }
            admin = client.post("/api/admin/setup", json=credentials)
            if admin.status_code == 409:
                admin = client.post("/api/admin/login", json=credentials)
            if admin.status_code not in (200, 201):
                raise RuntimeError(f"admin setup failed: {admin.status_code} {admin.text}")
            user = {
                "username": fixtures["userUsername"],
                "password": fixtures["userPassword"],
            }
            registered = client.post("/api/user/register", json=user)
            if registered.status_code not in (200, 201):
                raise RuntimeError(f"user registration failed: {registered.status_code} {registered.text}")
            _seed_authenticated_fixtures(client, app, fixtures)
            _seed_extended_fixtures(client, app, fixtures)
            _seed_ai_review_fixtures(app, fixtures)
            from jit_baseline.services.deepseek_client import DeepSeekClient
            app.state.ai_review.client = DeepSeekClient(
                transport=httpx.MockTransport(_deepseek_handler(fixtures)))
            app.state.ai_review.github_metadata = lambda owner, name: {
                "private": name == "ai-review-private",
                "visibility": "private" if name == "ai-review-private" else "public",
                "full_name": f"{owner}/{name}",
            }
            cases = catalog["cases"]
            if operation_ids:
                wanted = set(operation_ids)
                cases = [case for case in cases if case["operationId"] in wanted]
            if limit:
                cases = cases[:limit]
            for case in cases:
                if (
                    case["operationId"] == "adminSetup"
                    and case["scenario"] in {
                        "normal", "business_assertion", "concurrency_failure",
                    }
                ):
                    setup_database = (
                        temp_root / f"admin-setup-{case['scenario']}.sqlite3"
                    )
                    setup_storage = CatalogStorage(setup_database)
                    setup_storage.initialize()
                    setup_app = create_app(
                        database=setup_database,
                        artifact_root=artifact_root,
                        dataset_root=dataset_root,
                    )
                    with TestClient(setup_app) as setup_client:
                        results.append(
                            _evaluate(setup_client, case, fixtures, git_head)
                        )
                    continue
                _prepare_ai_case(app, case, fixtures)
                _ensure_sessions(client, case)
                results.append(_evaluate(client, case, fixtures, git_head))
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in results) + "\n",
        encoding="utf-8",
    )
    summary = {
        "cases": len(results),
        "passed": sum(item["status"] == "passed" for item in results),
        "failed": sum(item["status"] != "passed" for item in results),
        "failures": [
            {
                "caseId": item["caseId"],
                "status": item["status"],
                "assertions": [
                    assertion
                    for assertion in item.get("assertionSummary", [])
                    if not assertion.get("passed")
                ],
                "actualStatus": (item.get("actual") or {}).get("status"),
                "parallelStatuses": (item.get("actual") or {}).get("parallelStatuses"),
            }
            for item in results
            if item["status"] != "passed"
        ],
    }
    print(json.dumps({"summary": summary, "output": str(output)}, ensure_ascii=False, indent=2))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="集成测试案例与交付包工具")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate-cases")
    generate.add_argument("--openapi", type=Path, default=delivery.DEFAULT_OPENAPI)
    generate.add_argument("--output", type=Path, default=delivery.DEFAULT_CASE_CATALOG)
    validate = commands.add_parser("validate-cases")
    validate.add_argument("--openapi", type=Path, default=delivery.DEFAULT_OPENAPI)
    validate.add_argument("--cases", type=Path, default=delivery.DEFAULT_CASE_CATALOG)
    validate.add_argument("--require-ready", action="store_true")
    run_cases = commands.add_parser("run-cases")
    run_cases.add_argument("--cases", type=Path, default=delivery.DEFAULT_CASE_CATALOG)
    run_cases.add_argument("--output", type=Path, required=True)
    run_cases.add_argument("--limit", type=int, default=None)
    run_cases.add_argument("--operation-id", action="append", default=None)
    matrix = commands.add_parser("build-matrix")
    matrix.add_argument("--results", type=Path, required=True)
    matrix.add_argument("--output", type=Path, required=True)
    review = commands.add_parser("generate-review")
    review.add_argument("--cases", type=Path, default=delivery.DEFAULT_CASE_CATALOG)
    review.add_argument("--output", type=Path, required=True)
    provenance = commands.add_parser("validate-provenance")
    provenance.add_argument("--manifest", type=Path, required=True)
    human = commands.add_parser("validate-review")
    human.add_argument("--review", type=Path, required=True)
    report = commands.add_parser("report")
    report.add_argument("--results", type=Path, required=True)
    report.add_argument("--provenance", type=Path, required=True)
    report.add_argument("--review", type=Path, required=True)
    report.add_argument("--json", type=Path, required=True)
    report.add_argument("--markdown", type=Path, required=True)
    commands.add_parser("package")
    commands.add_parser("verify-package")
    args = parser.parse_args()

    if args.command == "generate-cases":
        document = delivery.load_openapi(args.openapi.resolve())
        catalog = delivery.build_case_skeleton(document, args.openapi.resolve())
        delivery.write_json(args.output, catalog)
        print(json.dumps({
            "operations": catalog["operationCount"],
            "businessOperations": catalog["businessOperationCount"],
            "adminAuthOperations": catalog["adminAuthOperationCount"],
            "cases": catalog["caseCount"],
            "output": str(args.output),
        }, ensure_ascii=False, indent=2))
        return 0

    if args.command == "run-cases":
        catalog = json.loads(args.cases.read_text(encoding="utf-8"))
        summary = _run_cases(
            catalog,
            args.output,
            limit=args.limit,
            operation_ids=args.operation_id,
        )
        return 0 if summary["failed"] == 0 else 1

    document = delivery.load_openapi()
    if args.command == "generate-review":
        catalog = json.loads(args.cases.read_text(encoding="utf-8"))
        checklist = delivery.build_review_checklist(document, catalog)
        delivery.write_json(args.output, checklist)
        print(json.dumps({
            "operations": len(checklist["operations"]),
            "scenarios": sum(len(item["scenarios"]) for item in checklist["operations"]),
            "status": checklist["status"],
            "output": str(args.output),
        }, ensure_ascii=False, indent=2))
        return 0
    if args.command == "validate-provenance":
        problems = delivery.validate_provenance(args.manifest.resolve())
        print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    if args.command == "validate-review":
        review_value = json.loads(args.review.read_text(encoding="utf-8"))
        problems = delivery.validate_human_review(review_value, document)
        print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    if args.command == "report":
        results = [
            json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        report_value = delivery.build_delivery_report(
            results,
            document,
            git_head=_git_head(),
            provenance_manifest=args.provenance.resolve(),
            review_record=args.review.resolve(),
        )
        delivery.write_json(args.json, report_value)
        args.markdown.write_text(delivery.report_markdown(report_value), encoding="utf-8")
        junit_path = args.json.parent / "junit.xml"
        delivery.results_junit(results).write(junit_path, encoding="utf-8", xml_declaration=True)
        print(json.dumps({
            "passed": report_value["passed"],
            "machineChecksPassed": report_value["machineChecksPassed"],
            "humanReviewComplete": report_value["humanReviewComplete"],
            "machineProblems": len(report_value["machineProblems"]),
            "humanReviewProblems": len(report_value["humanReviewProblems"]),
        }, ensure_ascii=False, indent=2))
        return 0 if report_value["passed"] else 1
    if args.command == "package":
        manifest = _package()
        print(json.dumps({"fileCount": manifest["fileCount"], "sourceRunId": manifest["sourceRunId"]}, indent=2))
        return 0
    if args.command == "verify-package":
        problems = _verify_package()
        print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    if args.command == "build-matrix":
        results = [
            json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        problems = delivery.validate_execution_results(
            results, document, expected_git_head=_git_head(),
        )
        matrix_value = delivery.build_matrix_from_results(
            results,
            document,
            git_head=_git_head(),
            source_sha256=delivery._sha256(delivery.DEFAULT_OPENAPI),
        )
        matrix_value["problems"] = [*problems, *matrix_value["problems"]]
        matrix_value["passed"] = not matrix_value["problems"]
        delivery.write_json(args.output, matrix_value)
        print(json.dumps({
            "passed": matrix_value["passed"],
            "operations": matrix_value["operationCount"],
            "cases": matrix_value["caseCount"],
            "problems": matrix_value["problems"][:30],
        }, ensure_ascii=False, indent=2))
        return 0 if matrix_value["passed"] else 1

    catalog = json.loads(args.cases.read_text(encoding="utf-8"))
    problems = delivery.validate_case_catalog(
        catalog, document, require_ready=args.require_ready,
    )
    print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
