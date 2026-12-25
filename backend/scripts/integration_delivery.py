# ============================================================================
# 文件导读：集成测试交付执行器（命令行工具，负责用例执行、矩阵/报告与交付打包）
# ----------------------------------------------------------------------------
# 本文件不是测试用例本身，而是「集成测试运行与交付」工具，属于四类测试中的
# 集成测试（API 契约级）执行基础设施。主要职责：
#   · generate-cases / validate-cases：生成并校验 OpenAPI 接口 x 6 场景的用例目录；
#   · run-cases：在进程内启动隔离 FastAPI 应用（TestClient + 临时 SQLite + 复制
#     的数据集与模型产物），逐条执行用例并输出 JSONL 结果；
#   · build-matrix / generate-review / validate-review / validate-provenance / report：
#     校验结果绑定当前提交、生成与校验人工复核清单、校验来源清单并产出交付报告；
#   · package / verify-package：把源码与证据复制进 integration_test 交付目录并校验。
# 依赖：httpx（含 MockTransport 假 DeepSeek）、fastapi.testclient（运行时导入），
#       以及 backend/jit_baseline 下的 integration_delivery（目录与校验器）、api、
#       catalog_storage 等模块。
# 运行方式（在 backend 目录下）：
#   python scripts/integration_delivery.py validate-cases --require-ready
#   python scripts/integration_delivery.py run-cases --output <结果.jsonl>
#   python scripts/integration_delivery.py validate-provenance --manifest <manifest.json>
#   python scripts/integration_delivery.py verify-package
# ============================================================================
"""Manage the hardened integration-test case catalog and deliverable."""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import hmac
import io
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import httpx

# 仓库根目录（backend/scripts 向上两级），并把 backend 加入 sys.path 以便导入 jit_baseline。
ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from jit_baseline import integration_delivery as delivery  # noqa: E402

# 交付包源码副本映射：左为仓库内源文件，右为 integration_test 交付目录内的相对路径。
# package 子命令按此表复制并在 MANIFEST.json 记录哈希；verify-package 据此检查副本漂移。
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
# 可选证据产物映射：E2E 运行产生的截图与证据 JSON，源文件存在时才复制到 integration_test/evidence。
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


# 读取当前仓库 HEAD 提交哈希；结果会写入执行结果与清单，用于判定结果是否绑定当前提交。
def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.strip()


# 计算文件 SHA-256，委托给校验模块的同一实现，保证打包与校验口径一致。
def _sha256(path: Path) -> str:
    return delivery._sha256(path)


# 扫描 integration_test 目录下除 MANIFEST.json 外的全部文件，生成带逐文件哈希的提交清单与整体指纹。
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


# 打包交付：按 SOURCE_COPIES 复制源码、按 OPTIONAL_ARTIFACT_COPIES 复制存在的证据，
# 再生成并写出 MANIFEST.json（含 sourceCopies 漂移核对表），返回清单对象。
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


# 校验交付目录完整性，返回问题列表（空列表表示通过）：
# 文件齐全且哈希未变、无未登记文件、源码与副本一致、脱敏网络证据非空、
# 证据目录中未残留 Authorization / Cookie / Set-Cookie / password / access_token 等敏感字段。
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


# 把一次 HTTP 响应整理为断言使用的观测字典（状态码、请求 ID、内容类型、错误码/消息、
# 响应顶层键、以 id 结尾的业务字段、bodySha256 与原始 _body）；后者写证据前会被剔除。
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


# 深度优先遍历任意嵌套的 JSON 值（dict / list），逐个 yield 每个节点。
def _walk(value):
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


# 提取响应中的业务结构摘要（id 类字段 + count/status/state/stage/total），用于比较并发两次响应的业务结果。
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


# 只提取 id 类字段的摘要，用于核对并发创建是否指向同一个持久化对象。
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


# 提取排除时间戳字段和 id 类字段后的摘要，用于并发场景核对两次响应是否出现额外副作用。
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


# 按点分路径（如 items.0.modelId）读取嵌套 JSON 中的值；任意一段不存在时返回 None。
def _value_at_path(value, path: str):
    current = value
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            if index >= len(current):
                return None
            current = current[index]
        else:
            return None
    return current


# 把断言里的 {{response:path}} 占位符替换为前一步响应 body 中对应路径的值，供 followup 断言沿用上一步输出。
def _replace_response_tokens(value, body):
    if isinstance(value, str):
        def repl(match):
            resolved = _value_at_path(body or {}, match.group(1))
            if resolved is None:
                return ""
            if isinstance(resolved, bool):
                return "true" if resolved else "false"
            return str(resolved)
        return re.sub(r"\{\{response:([^}]+)\}\}", repl, value)
    if isinstance(value, list):
        return [_replace_response_tokens(item, body) for item in value]
    if isinstance(value, dict):
        return {
            key: _replace_response_tokens(item, body)
            for key, item in value.items()
        }
    return value


# 先解析夹具占位符，再替换响应占位符，得到断言实际要比较的数值。
def _resolve_with_response(value, body, case, fixtures):
    resolved = _resolve_fixture(value, _case_fixtures(case, fixtures))
    return _replace_response_tokens(resolved, body)


# 判定 followup 断言里单条检查是否通过：支持 status、field_equals、field_present、
# list_min_length / list_length / list_contains、number_range 与 error_envelope。
def _followup_check_passes(check, fb, body):
    op = check.get("op")
    payload = fb.get("_body") if isinstance(fb.get("_body"), dict) else None
    if op == "status":
        return fb.get("status") in (check.get("statuses") or [])
    if op == "field_equals":
        return _value_at_path(body, check.get("path") or "") == check.get("value")
    if op == "field_present":
        paths = check.get("paths") or []
        return bool(paths) and all(
            _value_at_path(body, path) not in (None, "") for path in paths)
    if op == "list_min_length":
        value = _value_at_path(body, check.get("path") or "")
        return isinstance(value, list) and len(value) >= check.get("minimum", 0)
    if op == "list_length":
        value = _value_at_path(body, check.get("path") or "")
        return isinstance(value, list) and len(value) == check.get("value")
    if op == "list_contains":
        value = _value_at_path(body, check.get("path") or "")
        if not isinstance(value, list):
            return False
        match = check.get("match") or {}
        count = sum(
            1 for item in value
            if isinstance(item, dict)
            and all(item.get(key) == expected for key, expected in match.items())
        )
        return count >= check.get("minimum", 1)
    if op == "number_range":
        value = _value_at_path(body, check.get("path") or "")
        minimum = check.get("minimum")
        maximum = check.get("maximum")
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and (minimum is None or value >= minimum)
            and (maximum is None or value <= maximum)
        )
    if op == "error_envelope":
        return bool(
            fb.get("errorCode") == check.get("code")
            and fb.get("requestId")
            and isinstance(payload, dict)
            and isinstance(payload.get("error"), dict)
        )
    return False


# 用与后端一致的 PBKDF2-HMAC-SHA256 参数（600000 轮）重算密码哈希并做常量时间比较，验证落库密码。
def _password_matches(salt_hex, expected_hash, password):
    if not isinstance(password, str) or not salt_hex or not expected_hash:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt_hex), 600_000,
    ).hex()
    return hmac.compare_digest(digest, expected_hash)


# 直接查询 SQLite 的 user_account 表，核对指定账号当前密码是否等于给定明文。
def _account_password_matches(storage, username, password):
    with storage.connection() as db:
        row = db.execute(
            "SELECT salt,password_hash FROM user_account WHERE username=?",
            (username,),
        ).fetchone()
    if row is None:
        return False
    return _password_matches(row[0], row[1], password)


# 收集请求中长度 >= 8 的字符串/数字身份值（ID 等），
# 供 business_identity 断言判断响应是否原样回显请求里的对象身份。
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


# 递归替换 {{fixture:key}} 占位符（可嵌在更长的字符串中）；
# 遇到未知夹具名直接抛出 KeyError，防止用例静默使用错误数据。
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


# 为当前接口/场景挑选专属夹具：校准模型按场景切换父模型，取消/重试/查询类接口
# 分别指向进行中、已失败或已完成的任务与批次，确保 6 个场景互不串扰。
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


# 真正发出 HTTP 请求：解析夹具、渲染路径参数、组装查询串/JSON/二进制请求体与上传文件，
# 返回 (response, 耗时毫秒, 实际请求路径)。compareRuns、importDataset、无标签预测有专用请求构造。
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
    body_fixture = request.get("bodyFixture")
    if body_fixture:
        payload = fixtures.get(body_fixture)
        if not isinstance(payload, (bytes, bytearray)):
            raise RuntimeError(f"unknown binary fixture: {body_fixture}")
        kwargs["content"] = bytes(payload)
        content_type = request.get("contentType")
        if content_type:
            kwargs["headers"] = {"Content-Type": str(content_type)}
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


# 断言完成后生成可写入结果的观测摘要：去掉原始 _body，并把并发签名字符串替换为其哈希，
# 避免把响应正文、本地路径等敏感信息写进证据文件。
def _public_observation(actual: dict) -> dict:
    """断言完成后仅保留并发签名摘要，避免把响应中的本地路径写入证据。"""
    public = {key: value for key, value in actual.items()
              if key not in {"_body", "bodySha256", "_parallelBodies"}}
    for key in ("parallelBusinessSignatures", "parallelIdentitySignatures",
                "parallelEffectSignatures"):
        if key in public:
            public[key] = [hashlib.sha256(value.encode("utf-8")).hexdigest()
                           for value in public[key]]
    return public


# 核心函数：执行单条用例并返回结果对象。
# 1) 若断言含 no_side_effect，先通过 _storage 统计相关表的行数，执行后再对比；
# 2) concurrency_failure 场景用 ThreadPoolExecutor 并发发出 2 个相同请求并提取并发观测；
#    普通场景直接调用 _call 一次；
# 3) 逐条求值断言（状态码、错误码、字段相等、专有契约、followup 等）；
# 4) 汇总 assertionSummary 与 passed/failed，并附带 gitHead 与耗时。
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
    # 并发场景：2 路并行请求。AI 审查创建接口额外用 threading.Event 闸门让第一个请求保持“在途”，
    # 直到两次请求都返回，避免把“完成后的再次生成”误判为并发去重。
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
        observations = [_actual(item[0]) for item in responses]

        def _is_winning_success(item, obs) -> bool:
            if not (200 <= item[0].status_code < 300):
                return False
            if item[0].status_code == 201:
                return True
            body = obs.get("_body")
            if not isinstance(body, dict):
                return False
            if body.get("created") is True:
                return True
            items = body.get("items")
            return isinstance(items, list) and any(
                isinstance(entry, dict) and entry.get("status") == "registered"
                for entry in items
            )

        selected_idx = next(
            (idx for idx, (item, obs) in enumerate(zip(responses, observations))
             if _is_winning_success(item, obs)),
            next(
                (idx for idx, item in enumerate(responses)
                 if 200 <= item[0].status_code < 300),
                0,
            ),
        )
        response, elapsed_ms, request_path = responses[selected_idx]
        actual = _actual(response)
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
    # 逐条执行用例声明的断言；每条记录 kind/passed 及必要细节，最终全部通过才把用例判为 passed。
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
                if isinstance(item.get("status"), int)
                and 200 <= item.get("status") < 300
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
        elif kind == "list_contains":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            value = _value_at_path(actual.get("_body"), resolved.get("path") or "")
            match = resolved.get("match") or {}
            count = sum(
                1 for item in (value if isinstance(value, list) else [])
                if isinstance(item, dict)
                and all(item.get(key) == expected
                        for key, expected in match.items())
            ) if isinstance(value, list) else 0
            passed = bool(match) and count >= resolved.get("minimum", 1)
        elif kind == "list_length":
            value = _value_at_path(actual.get("_body"), assertion.get("path") or "")
            passed = isinstance(value, list) and len(value) == assertion.get("value")
        elif kind == "followup":
            path = _resolve_with_response(
                assertion.get("path"), actual.get("_body"), case, fixtures,
            )
            query = _resolve_with_response(
                assertion.get("query") or {}, actual.get("_body"), case, fixtures,
            )
            response_followup = client.request(
                assertion.get("method") or "GET", path, params=query or None,
            )
            fb = _actual(response_followup)
            checks = _resolve_with_response(
                assertion.get("checks") or [], actual.get("_body"), case, fixtures,
            )
            passed = bool(checks) and all(
                _followup_check_passes(check, fb, fb.get("_body"))
                for check in checks
            )
            if not passed:
                problems = [
                    check for check in checks
                    if not _followup_check_passes(check, fb, fb.get("_body"))
                ]
        elif kind == "binary_zip_contract":
            disposition = actual.get("contentDisposition") or ""
            content_type = actual.get("contentType") or ""
            includes = assertion.get("dispositionIncludes") or []
            if isinstance(includes, str):
                includes = [includes]
            includes = [
                _resolve_with_response(item, actual.get("_body"), case, fixtures)
                for item in includes
            ]
            members = [
                _resolve_with_response(item, actual.get("_body"), case, fixtures)
                for item in assertion.get("members") or []
            ]
            forbidden = [
                _resolve_with_response(item, actual.get("_body"), case, fixtures)
                for item in assertion.get("forbiddenMembers") or []
            ]
            passed = (
                content_type.startswith("application/zip")
                and all(str(item) in disposition for item in includes)
            )
            if passed:
                try:
                    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                        names = set(archive.namelist())
                except (zipfile.BadZipFile, ValueError, OSError):
                    names = set()
                passed = bool(names) and all(str(item) in names for item in members) \
                    and not any(str(item) in names for item in forbidden)
        elif kind == "password_state":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            storage = fixtures["_storage"]
            old_ok = _account_password_matches(
                storage, resolved["username"], resolved["oldPassword"])
            new_ok = _account_password_matches(
                storage, resolved["username"], resolved["newPassword"])
            passed = (
                old_ok is resolved.get("oldMatches")
                and new_ok is resolved.get("newMatches")
            )
        elif kind == "parallel_password_change":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            statuses = actual.get("parallelStatuses") or []
            storage = fixtures["_storage"]
            old_ok = _account_password_matches(
                storage, resolved["username"], resolved["oldPassword"])
            new_ok = _account_password_matches(
                storage, resolved["username"], resolved["newPassword"])
            passed = (
                bool(statuses)
                and all(code in (200, 401) for code in statuses)
                and any(code == 200 for code in statuses)
                and old_ok is False and new_ok is True
            )
        elif kind == "single_user_account":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            username = resolved["username"]
            with fixtures["_storage"].connection() as db:
                count = db.execute(
                    "SELECT COUNT(*) FROM user_account WHERE username=?",
                    (username,),
                ).fetchone()[0]
            statuses = actual.get("parallelStatuses") or []
            errors = actual.get("parallelErrors") or []
            conflict = any(
                item.get("status") == 409
                and item.get("code") == resolved.get("conflictCode")
                for item in errors
            )
            created = any(code == resolved.get("createdStatus", 201) for code in statuses)
            passed = count == 1 and created and conflict
        elif kind == "dataset_shared_state":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            passed = (
                fixtures["_storage"].dataset_shared(resolved["version"])
                is bool(resolved.get("shared"))
            )
        elif kind == "single_curated_dataset":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            from jit_baseline import datasets as dataset_registry
            registry = dataset_registry.load_all(fixtures["_datasetRoot"])
            matches = [
                version for version, manifest in registry.items()
                if (manifest.get("curation") or {}).get("sourceVersion")
                == resolved["sourceVersion"]
                and (manifest.get("curation") or {}).get("recipeSha256")
                == resolved["recipeSha256"]
            ]
            expected_version = resolved.get("expectedVersion")
            bodies = actual.get("_parallelBodies") or [actual.get("_body")]
            statuses = actual.get("parallelStatuses") or [actual.get("status")]
            versions = [
                _value_at_path(body, "dataset.version")
                for body, code in zip(bodies, statuses)
                if 200 <= code < 300
            ]
            passed = (
                len(matches) == 1
                and matches[0] == expected_version
                and bool(versions)
                and all(version == expected_version for version in versions)
            )
        elif kind == "pr_candidates_contract":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            body = actual.get("_body")
            candidates = body.get("candidates") if isinstance(body, dict) else None
            coverage = body.get("coverage") if isinstance(body, dict) else None
            files = coverage.get("files") if isinstance(coverage, dict) else None
            passed = (
                isinstance(body, dict)
                and body.get("snapshotId") == resolved.get("snapshotId")
                and isinstance(coverage, dict)
                and (resolved.get("coverageSide") is None
                     or coverage.get("side") == resolved.get("coverageSide"))
                and isinstance(files, list)
                and any(isinstance(item, dict)
                        and item.get("path") == resolved.get("path")
                        for item in files)
                and isinstance(candidates, list)
                and any(
                    isinstance(item, dict)
                    and item.get("path") == resolved.get("path")
                    and item.get("ruleId") == resolved.get("ruleId")
                    and item.get("line") == resolved.get("line")
                    and item.get("ruleVersion") == resolved.get("ruleVersion")
                    for item in candidates
                )
            )
        elif kind == "line_score_contract":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            body = actual.get("_body")
            lines = body.get("lines") if isinstance(body, dict) else None
            model = body.get("model") if isinstance(body, dict) else None
            ordered = sorted(
                lines or [],
                key=lambda item: (-item.get("score", 0), item.get("line", 0)),
            )
            ranks = [item.get("rank") for item in (lines or [])]
            passed = (
                isinstance(body, dict)
                and body.get("schema") == "line-preview-score-v1"
                and body.get("language") == resolved.get("language")
                and body.get("count") == resolved.get("count")
                and body.get("skippedBlank") == resolved.get("skippedBlank")
                and body.get("contributionUnit") == "logit"
                and isinstance(model, dict)
                and model.get("id") == resolved.get("modelId")
                and model.get("artifactSha256") == resolved.get("modelSha256")
                and isinstance(lines, list)
                and len(lines) == resolved.get("count")
                and ranks == list(range(1, len(lines or []) + 1))
                and all(
                    isinstance(item.get("score"), (int, float))
                    and 0 <= item.get("score") <= 1
                    and isinstance(item.get("contributions"), list)
                    for item in lines
                )
                and [item.get("line") for item in lines]
                == [item.get("line") for item in ordered]
            )
        elif kind == "concurrent_delete":
            resolved = _resolve_with_response(
                assertion, actual.get("_body"), case, fixtures,
            )
            statuses = actual.get("parallelStatuses") or []
            success = set(resolved.get("successStatuses") or [])
            absent = set(resolved.get("absentStatuses") or [])
            passed = (
                bool(statuses)
                and set(statuses) <= success | absent
                and any(code in success for code in statuses)
            )
            if passed:
                path = _resolve_with_response(
                    resolved.get("followupPath"), actual.get("_body"), case, fixtures,
                )
                response_followup = client.get(path)
                fb = _actual(response_followup)
                passed = fb.get("status") in set(
                    resolved.get("followupStatuses") or [])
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
        if kind == "followup" and not passed:
            failed_checks = [
                check for check in checks
                if not _followup_check_passes(check, fb, fb.get("_body"))
            ] if "checks" in locals() else []
            summary["problems"] = [{
                "status": fb.get("status"),
                "errorCode": fb.get("errorCode"),
                "bodyKeys": fb.get("bodyKeys"),
                "failedChecks": failed_checks[:5],
            }]
        if kind == "no_side_effect" and side_effect_tables:
            summary["storageCounts"] = {
                "before": before_counts,
                "after": after_counts,
            }
        assertion_summary.append(summary)
    # 全部断言通过才记为 passed，并组装带 gitHead、请求路径与耗时信息的结果对象。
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
        "actual": _public_observation(actual),
        "assertionSummary": assertion_summary,
        "status": status,
    }


# 按用例要求准备会话状态：需要匿名访问的 missing_required / invalid_input 场景清除会话 Cookie，
# 其余场景先用夹具管理员登录，角色为 user 或 public 时再登录夹具普通用户。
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


# 返回需要以特定普通用户身份执行的用例凭据（各场景使用不同账号，避免并发、改密等互相影响）；
# 返回 None 表示沿用默认会话。
def _case_credentials(case: dict, fixtures: dict) -> tuple[str, str] | None:
    operation = case["operationId"]
    scenario = case["scenario"]
    if operation == "changeUserPassword":
        suffix = {
            "normal": "Normal",
            "business_assertion": "Business",
            "concurrency_failure": "Concurrent",
        }.get(scenario, "Shared")
        return (
            fixtures[f"changePassword{suffix}Username"],
            fixtures[f"changePassword{suffix}OldPassword"],
        )
    if operation == "updateUserProfile":
        suffix = {
            "normal": "Normal",
            "missing_required": "Missing",
            "invalid_input": "Invalid",
            "boundary": "Boundary",
            "business_assertion": "Business",
            "concurrency_failure": "Concurrent",
        }[scenario]
        return fixtures[f"profileUpdate{suffix}Username"], fixtures["profileUpdatePassword"]
    if operation == "getUserProfile":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            return None
        return fixtures["profileUserUsername"], fixtures["profileUserPassword"]
    if operation == "linkUserGithub":
        if scenario in {"missing_required", "invalid_input"}:
            return None
        suffix = {
            "normal": "Normal",
            "boundary": "Boundary",
            "business_assertion": "Business",
            "concurrency_failure": "Concurrent",
        }[scenario]
        return fixtures[f"github{suffix}Username"], fixtures["githubUserPassword"]
    if operation == "createUserTrainingExperiment":
        suffix = {
            "normal": "Normal",
            "business_assertion": "Business",
            "concurrency_failure": "Concurrent",
        }.get(scenario)
        if suffix:
            return (
                fixtures[f"userTraining{suffix}Username"],
                fixtures["userTrainingPassword"],
            )
        return None
    if operation == "registerUserTrainingExperiment":
        suffix = {
            "normal": "Normal",
            "business_assertion": "Business",
            "concurrency_failure": "Concurrent",
            "boundary": "Boundary",
        }.get(scenario)
        if suffix:
            return (
                fixtures[f"registerExp{suffix}Username"],
                fixtures["registerExpPassword"],
            )
        return None
    return None


# 按用例构造/切换 Cookie 会话（例如设置无效会话令牌、登出边界清除会话、以场景专属账号登录）。
def _apply_case_session(client, case: dict, fixtures: dict) -> None:
    operation = case["operationId"]
    scenario = case["scenario"]
    if operation == "getUserSession":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            client.cookies.delete("jit_user_session")
        if scenario == "invalid_input":
            client.cookies.set("jit_user_session", "invalid-session-token", path="/api")
        return
    if operation == "userLogout" and scenario == "boundary":
        client.cookies.delete("jit_user_session")
        return
    if operation == "getUserProfile" and scenario in {"missing_required", "invalid_input"}:
        return
    if operation == "getUserProfile" and scenario == "boundary":
        client.cookies.delete("jit_user_session")
        return
    credentials = _case_credentials(case, fixtures)
    if credentials is None:
        return
    response = client.post("/api/user/login", json={
        "username": credentials[0], "password": credentials[1],
    })
    if response.status_code not in (200, 201):
        raise RuntimeError(
            f"case user login failed: {credentials[0]} "
            f"{response.status_code} {response.text}"
        )


@contextmanager
# 上下文管理器：临时替换接口内部依赖以避免真实外部调用——
# linkUserGithub 场景注入假的 GitHub token/用户信息（边界场景无 token）；
# startUserDatasetImport 并发场景把后台导入 worker 换成同步桩，保证并发用例可稳定观测去重；
# 退出时恢复原实现。
def _case_dependencies(app, case: dict, fixtures: dict):
    operation = case["operationId"]
    scenario = case["scenario"]
    if operation == "linkUserGithub":
        from jit_baseline.services import user_api
        previous_token = user_api.github_token
        previous_request = user_api.github_request
        if scenario == "boundary":
            def no_token():
                return None
            def unexpected(path):
                raise RuntimeError(f"unexpected GitHub request: {path}")
            user_api.github_token = no_token
            user_api.github_request = unexpected
        else:
            login_key = {
                "normal": "githubNormalLogin",
                "business_assertion": "githubBusinessLogin",
                "concurrency_failure": "githubConcurrentLogin",
            }.get(scenario)
            login = fixtures.get(login_key, "integration-link-default")
            def fake_token():
                return "integration-test-github-token"
            def fake_request(path, selected=login):
                if path == "/user":
                    return {"login": selected}
                raise RuntimeError(f"unexpected GitHub request: {path}")
            user_api.github_token = fake_token
            user_api.github_request = fake_request
        try:
            yield
        finally:
            user_api.github_token = previous_token
            user_api.github_request = previous_request
        return
    if operation == "startUserDatasetImport" and scenario == "concurrency_failure":
        imports = app.state.dataset_imports
        previous = imports._worker

        class _Deferred:
            def submit(self, function, *args):
                future = Future()
                future.set_result(None)
                return future

            def shutdown(self, wait=True, **kwargs):
                return None

        imports._worker = _Deferred()
        try:
            yield
        finally:
            imports._worker = previous
        return
    yield


# 预置核心夹具：登记并共享默认模型、加载数据集、写入各类报告/证据文件，
# 返回 fixtures 字典（模型、数据集版本、提交、预测批次等 ID 与凭据），供后续所有用例共用。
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


# 用已登录会话创建带认证的核心夹具：普通用户预测批次、管理员预测批次、报告与评估证据 ID、
# 跨账户数据集归属与私有校准父模型（供越权 403 场景使用）。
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


# 在临时目录写出最小可用的多项目训练报告与评估证据 JSON 文件，返回 (报告根目录, 证据根目录)。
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


# 假 GitHub 远端替身：为固定 PR 1/2/3 提供确定的分支、文件列表、patch 与文件内容，测试全程不访问外网。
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


# 读取仓库内冻结的 JS/TS 行级研究模型身份（ID、方法、名称、SHA-256、输入模式），不训练也不替换模型。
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


# 审查建议模板所需的 Kamei 特征白名单与字段别名（ent -> entropy），用于计算模板期望值与核对断言。
_REVIEW_KAMEI_FEATURES = {
    "ns", "nd", "nf", "entropy", "la", "ld", "lt", "fix", "ndev",
    "age", "nuc", "exp", "rexp", "sexp",
}
_REVIEW_FEATURE_ALIASES = {"ent": "entropy"}


# 把数值规整为可比较的 int/float（拒绝布尔、NaN/Inf 等非有限值），供审查建议数值核对使用。
def _review_number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        return None
    return int(value) if float(value).is_integer() else float(value)


# 按冻结规则从已保存解释中读取贡献绝对值最大的 Kamei 字段（同值取较早条目），
# 独立重算期望的模板建议（不使用建议服务自身实现），作为目录/断言期望值。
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


# 根据文件状态与 patch 完整性推导行级排序期望的文件状态（deleted / patch-incomplete / not-in-analysis）。
def _expected_line_ranking_file_status(file: dict) -> str:
    if file.get("status") in ("removed", "deleted"):
        return "deleted"
    if not file.get("patchComplete"):
        return "patch-incomplete"
    return "not-in-analysis"


# 通过真实快照刷新、真实 sync.create/sync.complete 与冻结行级模型，
# 落库一份可由 getPRLineRanking 查询的行级排序证据（不手写行分数、不替换 API）；
# prefix 用于区分正常/边界等不同夹具。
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


# 为扩展接口预置夹具：同步/构建/训练任务状态、仓库与 PR 候选、数据集整理与共享、
# 用户数据集的导入导出与构建等，写入真实数据库并回填 fixtures 中的各类 ID。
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

        def shutdown(self, wait=True, **kwargs):
            self.tasks.clear()

    class _DeferredExecutor:
        def submit(self, function, *args):
            future = Future()
            future.set_result(None)
            return future

        def shutdown(self, wait=True, **kwargs):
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
            fixtures.get("_datasetRoot", BACKEND / "data" / "datasets")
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

    # 用例需要稳定验证进行中任务的去重逻辑。
    # 如果失败任务在两次并发请求之间提前结束，
    # 能否复用就取决于执行时序。
    app.state.sync._executor.shutdown(wait=True)
    app.state.sync._executor = _DeferredExecutor()
    app.state.dataset_builds._executor.shutdown(wait=True)
    app.state.dataset_builds._executor = _DeferredExecutor()
    app.state.training._executor.shutdown(wait=True)
    app.state.training._executor = _DeferredExecutor()
    app.state.dataset_imports._worker.shutdown(wait=True, cancel_futures=True)
    app.state.dataset_imports._worker = _Worker()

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


# MockTransport 假 DeepSeek 服务：测试不访问外网，也不读取真实密钥。
# 收到 ping 时校验假密钥（含 rate 关键字的密钥返回 429）；收到审查请求时返回固定建议
# （含一条越界行以验证过滤逻辑）；并发闸门用于让第一个请求保持“在途”。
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


# 预置 AI 审查夹具：公开/私有 PR 快照、规则命中、DeepSeek 假密钥与限流密钥、AI 请求初始状态等。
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


# 为后续新增的接口批量预置夹具（个人资料、数据集整理/共享/划分、导入任务、构建任务、
# 训练实验、模型校准等），生成各类 ID 与凭据并写入 fixtures。
def _seed_new_operation_fixtures(client, app, fixtures: dict, dataset_root: Path,
                                 artifact_root: Path) -> None:
    from jit_baseline import admission, collect, datasets
    from jit_baseline.data import parse_source, sha256
    from jit_baseline.ml import curation
    from jit_baseline.ml.artifacts import build_run
    from jit_baseline.ml.split_preview import dataset_split_preview
    from jit_baseline.research import line_preview
    from jit_baseline.schemas import resolve
    from jit_baseline.services.dataset_import_jobs import import_csv, import_projects

    storage = app.state.storage
    reader = fixtures["userUsername"]
    outsider = "integration-outsider"
    training = app.state.training
    dataset_registry = datasets.load_all(dataset_root)

    def create_user(username, password, *, display_name=None, github_login=None):
        salt = os.urandom(16).hex()
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), 600_000,
        ).hex()
        with storage.connection(write=True) as db:
            existing = db.execute(
                "SELECT 1 FROM user_account WHERE username=?", (username,),
            ).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO user_account"
                    "(username,salt,password_hash,created_at,display_name,github_login) "
                    "VALUES (?,?,?,?,?,?)",
                    (username, salt, digest, time.time(), display_name, github_login),
                )
        return username

    fixtures.update({
        "unknownRepositoryId": "11111111-1111-4111-8111-111111111111",
        "unknownSyncId": "22222222-2222-4222-8222-222222222222",
        "unknownSnapshotId": "33333333-3333-4333-8333-333333333333",
        "unknownTaskId": "44444444-4444-4444-8444-444444444444",
        "unknownExperimentId": "55555555-5555-4555-8555-555555555555",
        "unknownBuildTaskId": "66666666-6666-4666-8666-666666666666",
        "unknownImportTaskId": "ffffffffffffffffffffffffffffffff",
    })

    # ---- 认证与个人资料测试数据 ----
    fixtures["loginUserUsername"] = create_user("fixture-login-user", "login-user-password")
    fixtures["loginUserPassword"] = "login-user-password"
    fixtures["profileUserUsername"] = create_user(
        "fixture-profile-user", "profile-user-password", display_name="集成审阅者",
    )
    fixtures["profileUserPassword"] = "profile-user-password"
    fixtures["profileDisplayName"] = "集成审阅者"
    fixtures["profileDatasetCount"] = 1
    fixtures["profileModelCount"] = 0
    fixtures["profileExperimentCount"] = 0
    fixtures["registerPassword"] = "register-password-1"
    fixtures["registerNormalUsername"] = "fixture-register-user-normal"
    fixtures["registerBusinessUsername"] = "fixture-register-user-business"
    fixtures["registerConcurrentUsername"] = "fixture-register-user-concurrent"
    fixtures["profileUpdatePassword"] = "profile-update-password"
    for suffix, display in (
        ("Normal", "正常初始"), ("Missing", "清除前名称"),
        ("Invalid", "无效初始"), ("Boundary", "边界初始"),
        ("Business", "业务初始"), ("Concurrent", "并发初始"),
    ):
        fixtures[f"profileUpdate{suffix}Username"] = create_user(
            f"fixture-profile-update-{suffix.lower()}",
            fixtures["profileUpdatePassword"], display_name=display,
        )
    fixtures["changePasswordSharedUsername"] = create_user(
        "fixture-password-shared", "shared-old-password",
    )
    fixtures["changePasswordSharedOldPassword"] = "shared-old-password"
    for suffix, old, new in (
        ("Normal", "normal-old-password", "normal-new-password"),
        ("Business", "business-old-password", "business-new-password"),
        ("Concurrent", "concurrent-old-password", "concurrent-new-password"),
    ):
        username = f"fixture-password-{suffix.lower()}"
        create_user(username, old)
        fixtures[f"changePassword{suffix}Username"] = username
        fixtures[f"changePassword{suffix}OldPassword"] = old
        fixtures[f"changePassword{suffix}NewPassword"] = new
    fixtures["githubUserPassword"] = "github-user-password"
    for suffix, login in (
        ("Normal", "integration-link-normal"),
        ("Boundary", "integration-link-boundary"),
        ("Business", "integration-link-business"),
        ("Concurrent", "integration-link-concurrent"),
    ):
        fixtures[f"github{suffix}Username"] = create_user(
            f"fixture-github-{suffix.lower()}", fixtures["githubUserPassword"],
        )
        fixtures[f"github{suffix}Login"] = login
    fixtures["userTrainingPassword"] = "training-user-password"
    for suffix in ("Normal", "Business", "Concurrent"):
        fixtures[f"userTraining{suffix}Username"] = create_user(
            f"fixture-training-{suffix.lower()}", fixtures["userTrainingPassword"],
        )
    fixtures["registerExpPassword"] = "register-exp-password"
    for suffix in ("Normal", "Business", "Concurrent", "Boundary"):
        fixtures[f"registerExp{suffix}Username"] = create_user(
            f"fixture-register-exp-{suffix.lower()}", fixtures["registerExpPassword"],
        )

    # ---- CSV 和 ZIP 导入请求体 ----
    def openstack_csv(dataset, rows=30, start_epoch=1_350_000_000, step=86_400 * 2):
        seed = hashlib.sha1(dataset.encode()).hexdigest()[:8]
        stream = io.StringIO()
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["commit_id", "author_date", "bugcount",
                        "ns", "nd", "nf", "ent", "la", "ld"])
        for index in range(rows):
            writer.writerow([
                f"{seed}{index + 1:032x}",
                str(start_epoch + index * step),
                str(index % 2), "1", "2", "3", "0.5",
                str(index + 1), "1",
            ])
        return stream.getvalue().encode("utf-8")

    def expected_openstack_version(blob, dataset):
        manifest, records = datasets.describe_source(
            blob, Path(f"{dataset}.csv"), schema="openstack-six-v1", dataset=dataset,
        )
        return manifest["version"], len(records)

    for key, dataset in (
        ("userImportNormalCsvBytes", "fixture-import-normal"),
        ("userImportBoundaryCsvBytes", "fixture-import-boundary"),
        ("userImportBusinessCsvBytes", "fixture-import-business"),
        ("userImportConcurrentCsvBytes", "fixture-import-concurrent"),
    ):
        blob = openstack_csv(dataset)
        fixtures[key] = blob
        version, _ = expected_openstack_version(blob, dataset)
        suffix = {
            "userImportNormalCsvBytes": "userImportNormalVersion",
            "userImportBoundaryCsvBytes": "userImportBoundaryVersion",
            "userImportBusinessCsvBytes": "userImportBusinessVersion",
            "userImportConcurrentCsvBytes": "userImportConcurrentVersion",
        }[key]
        fixtures[suffix] = version
    fixtures["userImportRowCount"] = 30
    fixtures["emptyBytes"] = b""
    boundary_manifests, _ = import_csv(
        storage, dataset_root, reader, "boundary.csv",
        fixtures["userImportBoundaryCsvBytes"], schema="openstack-six-v1",
        dataset="fixture-import-boundary",
    )
    fixtures["userImportBoundaryVersion"] = boundary_manifests[0]["version"]
    for key, dataset in (
        ("userImportTaskNormalCsvBytes", "fixture-import-task-normal"),
        ("userImportTaskBusinessCsvBytes", "fixture-import-task-business"),
        ("userImportTaskConcurrentCsvBytes", "fixture-import-task-concurrent"),
    ):
        blob = openstack_csv(dataset)
        fixtures[key] = blob
        version, _ = expected_openstack_version(blob, dataset)
        fixtures[{
            "userImportTaskNormalCsvBytes": "userImportTaskNormalVersion",
            "userImportTaskBusinessCsvBytes": "userImportTaskBusinessVersion",
            "userImportTaskConcurrentCsvBytes": "userImportTaskConcurrentVersion",
        }[key]] = version

    def project_zip_bytes(project, marker):
        stream = io.StringIO()
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "transactionid commitdate ns nm nf entropy la ld lt fix ndev pd npt "
            "exp rexp sexp bug".split())
        for number in range(1, 21):
            writer.writerow((
                number + marker, f"2001/1/{number} 12:00", 1, 2, 3, 0.4,
                0.12, 0.2, 123.2, 0, 2, 50, 0.5, 3, 2.2, 1,
                (number + marker) % 2,
            ))
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr(f"{project}.csv", stream.getvalue())
        return archive.getvalue()

    fixtures["userZipNormalBytes"] = project_zip_bytes("bugzilla", 100)
    fixtures["userZipBoundaryBytes"] = project_zip_bytes("bugzilla", 200)
    fixtures["userZipBusinessBytes"] = project_zip_bytes("bugzilla", 300)
    fixtures["userZipConcurrentBytes"] = project_zip_bytes("bugzilla", 400)
    boundary_versions, _ = import_projects(
        storage, dataset_root, reader, "boundary.zip",
        fixtures["userZipBoundaryBytes"], zipped=True,
    )
    fixtures["userZipBoundaryVersion"] = boundary_versions[0]["version"]
    fixtures["userZipRowCount"] = boundary_versions[0]["quality"]["includedRows"]

    # ---- 个人账户拥有的数据集 ----
    profile_blob = openstack_csv("fixture-profile-dataset", rows=12)
    profile_manifests, _ = import_csv(
        storage, dataset_root, fixtures["profileUserUsername"],
        "profile.csv", profile_blob, schema="openstack-six-v1",
        dataset="fixture-profile-dataset",
    )
    fixtures["profileDatasetVersion"] = profile_manifests[0]["version"]

    # ---- 数据整理的来源、处理方案与派生测试数据 ----
    curation_dataset = "integration-curation-source"
    curation_room = dataset_root / curation_dataset
    curation_room.mkdir(parents=True, exist_ok=True)
    curation_blob = openstack_csv(curation_dataset)
    curation_csv = curation_room / f"{curation_dataset}.csv"
    curation_csv.write_bytes(curation_blob)
    registered = datasets.register(
        curation_csv, schema="openstack-six-v1", dataset=curation_dataset,
        root=dataset_root,
        provenance={
            "publisher": "integration-fixture", "revision": "0" * 40,
            "url": "https://github.com/example/integration",
            "citation": "integration curation fixture",
        },
    )
    curation_version = registered["version"]
    fixtures["curationSourceVersion"] = curation_version
    fixtures["curationSourceCsvName"] = curation_csv.name
    fixtures["curationSourceRecords"] = 30
    with storage.connection(write=True) as db:
        if db.execute(
            "SELECT 1 FROM dataset_owner WHERE dataset_version=? AND username=?",
            (curation_version, reader),
        ).fetchone() is None:
            db.execute(
                "INSERT INTO dataset_owner VALUES (?,?,?)",
                (curation_version, reader, delivery._now()),
            )

    def la_recipe(threshold):
        return {"version": 2, "rules": [
            {"id": "max-value", "field": "la", "value": threshold},
        ]}

    def curation_expectation(recipe):
        result = curation.preview(curation_version, recipe, dataset_root)
        manifest, csv_path = curation._manifest(curation_version, dataset_root)
        records, _ = parse_source(
            csv_path.read_bytes(), manifest["schemaName"], manifest["cohort"],
        )
        names = resolve(manifest["schemaName"]).in_model_names()
        kept, excluded, _ = curation.apply_steps(records, result["recipe"], names)
        kept = sorted(kept, key=lambda item: (item["time"], item["id"]))
        days = [item["time"][:10] for item in kept]
        derived = (
            f"{manifest['dataset']}-{min(days)}_{max(days)}-"
            f"{result['recipeSha256'][:8]}"
        )
        return {
            "Recipe": recipe,
            "Sha": result["recipeSha256"],
            "Included": result["stats"]["includedRows"],
            "Excluded": result["stats"]["excludedRows"],
            "Version": derived,
            "DerivedVersion": derived,
        }

    for prefix, threshold in (
        ("curationUserPreviewNormal", 20),
        ("curationUserPreviewBusiness", 15),
        ("curationUserDeriveNormal", 18),
        ("curationUserDeriveBusiness", 16),
        ("curationUserDeriveConcurrent", 14),
        ("curationAdminPreviewNormal", 22),
        ("curationAdminPreviewBusiness", 24),
        ("curationAdminDeriveNormal", 12),
        ("curationAdminDeriveBusiness", 10),
        ("curationAdminDeriveConcurrent", 8),
        ("curationAdminCompare", 6),
    ):
        expectation = curation_expectation(la_recipe(threshold))
        for suffix, value in expectation.items():
            fixtures[prefix + suffix] = value
    derived_result = curation.derive(
        curation_version, fixtures["curationAdminCompareRecipe"], dataset_root,
    )
    if derived_result["dataset"]["version"] != fixtures["curationAdminCompareDerivedVersion"]:
        raise RuntimeError("admin compare derived version mismatch")
    fixtures["curationAdminCompareDerivedVersion"] = derived_result["dataset"]["version"]

    # ---- 用于共享和划分预览的带标签训练数据集 ----
    def labeled_records(count=120, seed_prefix="sharing"):
        names = resolve("kamei14-git-v2").in_model_names()
        base = dict(ns=1, nd=2, nf=3, entropy=0.5, la=10, ld=1, lt=100,
                    fix=0, ndev=2, age=3, nuc=2, exp=4, rexp=1, sexp=2)
        records = []
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        prefix = hashlib.sha1(seed_prefix.encode()).hexdigest()[:8]
        for index in range(count):
            moment = start + timedelta(days=index)
            records.append({
                "id": f"{prefix}{index + 1:032x}",
                "epoch": int(moment.timestamp()),
                "time": moment.isoformat(timespec="seconds").replace("+00:00", "Z"),
                "label": index % 2,
                "metrics": dict(base),
            })
        return names, records

    def register_labeled(dataset, seed_prefix):
        names, records = labeled_records(seed_prefix=seed_prefix)
        cohort = collect.cohort("2020-01-01", "2030-01-01")
        room = dataset_root / dataset
        room.mkdir(parents=True, exist_ok=True)
        csv_path = room / f"{dataset}.csv"
        csv_path.write_bytes(collect._csv_bytes(records, names))
        observed = max(record["epoch"] for record in records) + 90 * 86_400
        status = admission.build_status(records, observed, 90)
        status_bytes = admission.status_bytes(status)
        digest = hashlib.sha256(status_bytes).hexdigest()
        status_path = room / f"{dataset}-label-status-{digest[:16]}.jsonl"
        status_path.write_bytes(status_bytes)
        status_meta = {
            "path": datasets.manifest_relative(status_path),
            "sha256": digest, "records": len(status),
            "rule": admission.STATUS_RULE,
        }
        labeling = admission.declaration(
            label_rule="szz-full-v1",
            sample_window={"since": None, "until": None,
                           "startEpoch": None, "endEpoch": None},
            observation_window={"fromEpoch": None, "throughEpoch": observed,
                                "through": None},
            observed_through=observed, maturity_days=90,
            revision="a" * 40, revision_epoch=observed,
            history_status="complete",
            coverage={"complete": True, "truncated": False,
                      "historyBounded": False, "unresolvedRanges": 0,
                      "reason": None},
            entries=status, status_file=status_meta,
        )
        result = datasets.register(
            csv_path, schema="kamei14-git-v2", dataset=dataset,
            root=dataset_root, cohort=cohort,
            extra={"labeling": labeling, "labelStatusFile": status_meta},
        )
        return result["version"]

    fixtures["sharingFixtureVersion"] = register_labeled(
        "integration-sharing-demo", "share")
    fixtures["sharingOwnedVersion"] = register_labeled(
        "integration-sharing-owned", "shar1")
    with storage.connection(write=True) as db:
        if db.execute(
            "SELECT 1 FROM dataset_owner WHERE dataset_version=? AND username=?",
            (fixtures["sharingOwnedVersion"], reader),
        ).fetchone() is None:
            db.execute(
                "INSERT INTO dataset_owner VALUES (?,?,?)",
                (fixtures["sharingOwnedVersion"], reader, delivery._now()),
            )
    default_preview = dataset_split_preview(dataset_root, fixtures["sharingFixtureVersion"])
    if not default_preview.get("available"):
        raise RuntimeError(f"sharing fixture split unavailable: {default_preview.get('reason')}")
    fixtures["splitDatasetRecords"] = default_preview["datasetRecords"]
    fixtures["splitEligibleRecords"] = default_preview["eligibleRecords"]
    p80 = dataset_split_preview(
        dataset_root, fixtures["sharingFixtureVersion"], "temporal-80-10-10",
    )
    if not p80.get("available"):
        raise RuntimeError(f"80/10/10 split unavailable: {p80.get('reason')}")
    fixtures["splitTrainRecords"] = p80["partitions"]["train"]["records"]
    fixtures["splitValidationRecords"] = p80["partitions"]["validation"]["records"]
    fixtures["splitTestRecords"] = p80["partitions"]["test"]["records"]

    # ---- 一次性用户数据集 ----
    delete_versions = {}
    for key, dataset in (
        ("deleteOwnNormalVersion", "fixture-delete-normal"),
        ("deleteOwnBusinessVersion", "fixture-delete-business"),
        ("deleteOwnConcurrentVersion", "fixture-delete-concurrent"),
    ):
        blob = openstack_csv(dataset, rows=8)
        manifests, _ = import_csv(
            storage, dataset_root, reader, f"{dataset}.csv", blob,
            schema="openstack-six-v1", dataset=dataset,
        )
        delete_versions[key] = manifests[0]["version"]
    fixtures.update(delete_versions)

    # ---- 仓库与同步测试数据 ----
    def create_repository(url):
        repo, _ = app.state.sync.create_repository({"repositoryUrl": url})
        return repo["repositoryId"]

    def seed_sync(repo_id, url, status, branch):
        sync_id = str(uuid4())
        now = delivery._now()
        app.state.sync.sync.create({
            "id": sync_id, "repository_url": url, "repository_id": repo_id,
            "branch": branch, "since": "2013-11-01", "until": "2013-12-01",
            "commit_limit": 10, "requested_strategy": "generic-model",
            "status": status, "stage": status, "model_strategy": "generic-model",
            "created_at": now, "updated_at": now,
        })
        if status in {"completed", "failed"}:
            app.state.sync.sync.update(
                sync_id, status=status, stage=status, completed_at=now,
            )
        return sync_id

    fixtures["updateRepoNormalId"] = create_repository(
        "https://github.com/example/update-repo-normal")
    fixtures["updateRepoBoundaryId"] = create_repository(
        "https://github.com/example/update-repo-boundary")
    fixtures["updateRepoBusinessId"] = create_repository(
        "https://github.com/example/update-repo-business")
    fixtures["updateRepoConcurrentId"] = create_repository(
        "https://github.com/example/update-repo-concurrent")
    fixtures["updateRepoActiveSyncId"] = seed_sync(
        fixtures["updateRepoBoundaryId"],
        "https://github.com/example/update-repo-boundary", "queued", "active",
    )
    fixtures["deleteRepoNormalId"] = create_repository(
        "https://github.com/example/delete-repo-normal")
    fixtures["deleteRepoBoundaryId"] = create_repository(
        "https://github.com/example/delete-repo-boundary")
    fixtures["deleteRepoBusinessId"] = create_repository(
        "https://github.com/example/delete-repo-business")
    fixtures["deleteRepoConcurrentId"] = create_repository(
        "https://github.com/example/delete-repo-concurrent")
    seed_sync(
        fixtures["deleteRepoBoundaryId"],
        "https://github.com/example/delete-repo-boundary", "queued", "active",
    )
    fixtures["deleteRepoBusinessSyncId"] = seed_sync(
        fixtures["deleteRepoBusinessId"],
        "https://github.com/example/delete-repo-business", "completed", "main",
    )
    sync_repo_url = "https://github.com/example/sync-fixtures"
    sync_repo_id = create_repository(sync_repo_url)
    fixtures["deleteSyncNormalId"] = seed_sync(
        sync_repo_id, sync_repo_url, "completed", "delete-normal")
    fixtures["deleteSyncActiveId"] = seed_sync(
        sync_repo_id, sync_repo_url, "queued", "delete-active")
    fixtures["deleteSyncBusinessId"] = seed_sync(
        sync_repo_id, sync_repo_url, "completed", "delete-business")
    fixtures["deleteSyncConcurrentId"] = seed_sync(
        sync_repo_id, sync_repo_url, "completed", "delete-concurrent")

    # ---- PR 候选快照 ----
    candidate_path = "src/candidate_demo.py"
    candidate_content = "try:\n    pass\nexcept:\n    pass\n"
    candidate_patch = (
        "@@ -0,0 +1,4 @@\n"
        "+try:\n+    pass\n+except:\n+    pass\n"
    )

    def seed_candidate_snapshot(key, number, analyze=False):
        snapshot_id = f"candidate-{key}-snapshot"
        base = hashlib.sha256(f"base-{key}".encode()).hexdigest()[:40]
        head = hashlib.sha256(f"head-{key}".encode()).hexdigest()[:40]
        now = delivery._now()
        payload = {
            "snapshotId": snapshot_id,
            "repositoryId": fixtures["repositoryId"],
            "owner": "example", "name": "integration", "number": number,
            "title": "Candidate fixture", "author": "integration-author",
            "url": f"https://github.com/example/integration/pull/{number}",
            "updatedAt": now, "draft": False, "remoteState": "open",
            "baseSha": base, "headSha": head, "baseBranch": "main",
            "headBranch": "feature",
            "baseRepository": "example/integration",
            "headRepository": "example/integration",
            "capturedAt": now, "body": "",
            "files": [{
                "path": candidate_path, "previousPath": None,
                "blobSha": "d" * 40, "status": "modified",
                "additions": 4, "deletions": 0,
                "patch": candidate_patch, "patchComplete": True,
            }],
            "totalFiles": 1, "filesComplete": True,
            "commits": [{"sha": head, "message": "candidate fixture"}],
            "totalCommits": 1, "commitsComplete": True,
            "previousSnapshotId": None, "historyRelation": "first",
        }
        with storage.connection(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO pr_snapshot"
                "(id,repository_id,owner,name,number,base_sha,head_sha,payload_json,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (snapshot_id, fixtures["repositoryId"], "example", "integration",
                 number, base, head, json.dumps(payload, ensure_ascii=False), now),
            )
            for side, ref, text in (
                ("base", base, "x = 1\n"),
                ("head", head, candidate_content),
            ):
                content = {
                    "snapshotId": snapshot_id, "path": candidate_path,
                    "side": side, "ref": ref, "absent": False,
                    "content": text, "totalLines": len(text.splitlines()),
                    "complete": True,
                }
                db.execute(
                    "INSERT OR REPLACE INTO pr_file_content"
                    "(snapshot_id,path,side,payload_json) VALUES (?,?,?,?)",
                    (snapshot_id, candidate_path, side,
                     json.dumps(content, ensure_ascii=False)),
                )
        if analyze:
            result = app.state.pr_review.candidates(snapshot_id, [candidate_path], "head")
            if not result["candidates"]:
                raise RuntimeError("candidate fixture did not produce any rule hit")
            first = result["candidates"][0]
            fixtures.update({
                "candidatePath": first["path"],
                "candidateRuleId": first["ruleId"],
                "candidateLine": first["line"],
                "candidateRuleVersion": first["ruleVersion"],
            })
        return snapshot_id

    fixtures["candidateNormalSnapshotId"] = seed_candidate_snapshot(
        "normal", 201, analyze=True)
    fixtures["candidateBusinessSnapshotId"] = seed_candidate_snapshot(
        "business", 202, analyze=True)
    fixtures["candidateConcurrentSnapshotId"] = seed_candidate_snapshot(
        "concurrent", 203, analyze=False)
    fixtures["candidateEmptySnapshotId"] = seed_candidate_snapshot(
        "empty", 204, analyze=False)

    # ---- 行级研究模型标识 ----
    for key, language in (("Default", "typescript"), ("Java", "java")):
        model = line_preview.load_model(None, language)
        identity = line_preview.model_identity(model)
        fixtures[f"lineModel{key}Id"] = identity["id"]
        fixtures[f"lineModel{key}Sha"] = (
            identity.get("artifactSha256") or model.get("artifactSha256")
        )

    # ---- 训练实验与任务测试数据 ----
    manifest_path, digest, split_policy = training._prepare_dataset(
        fixtures["trainingDatasetVersion"], "temporal-70-15-15", "mature-only",
    )
    created_at = delivery._now()

    def seed_training_task(key, status, owner, method="logistic-regression-l2-v1"):
        task_id, row = training._plan_task(
            dataset_version=fixtures["trainingDatasetVersion"],
            manifest_path=manifest_path, digest=digest,
            method=method, metric_set="metric-set-v2",
            created_by=owner, request_id=str(uuid4()),
            split_preset="temporal-70-15-15", maturity_policy="mature-only",
            owner_user_id=f"seed-{key}", split_policy=split_policy,
        )
        if row is None:
            raise RuntimeError(f"training task fixture collision: {key}")
        training.tasks.create(row)
        stage = {
            "queued": "queued", "failed": "failed",
            "cancelled": "cancelled", "succeeded": "completed",
        }[status]
        fields = {"status": status, "stage": stage, "owner_user_id": owner}
        if status in {"failed", "cancelled", "succeeded"}:
            fields["completed_at"] = created_at
        if status == "failed":
            fields.update(error_code="TRAINING_WORKER_EXITED",
                          error_message="integration fixture failure")
        if status == "cancelled":
            fields.update(error_code="TRAINING_CANCELLED",
                          error_message="integration fixture cancelled")
        training.tasks.update(task_id, **fields)
        return task_id

    fixtures["cancelUserTaskNormalId"] = seed_training_task(
        "cancel-normal", "queued", reader, method="mlp-v1")
    fixtures["cancelUserTaskBusinessId"] = seed_training_task(
        "cancel-business", "queued", reader, method="tabular-resnet-v1")
    fixtures["cancelUserTaskConcurrentId"] = seed_training_task(
        "cancel-concurrent", "queued", reader, method="wide-deep-v1")
    fixtures["cancelUserTaskCompletedId"] = seed_training_task(
        "cancel-completed", "succeeded", reader)
    fixtures["retryUserTaskNormalId"] = seed_training_task(
        "retry-normal", "failed", reader, method="logistic-regression-l2-v1")
    fixtures["retryUserTaskBusinessId"] = seed_training_task(
        "retry-business", "cancelled", reader, method="decision-tree-v1")
    fixtures["retryUserTaskConcurrentId"] = seed_training_task(
        "retry-concurrent", "failed", reader, method="random-forest-v1")
    fixtures["retryUserTaskBoundaryId"] = seed_training_task(
        "retry-boundary", "succeeded", reader, method="gaussian-naive-bayes-v1")

    def seed_experiment(key, owner, task_status, artifact_key=None, method="logistic-regression-l2-v1"):
        experiment_id = str(uuid4())
        task_id, row = training._plan_task(
            dataset_version=fixtures["trainingDatasetVersion"],
            manifest_path=manifest_path, digest=digest,
            method=method, metric_set="metric-set-v2",
            created_by=owner, request_id=str(uuid4()),
            split_preset="temporal-70-15-15", maturity_policy="mature-only",
            experiment_id=experiment_id,
            owner_user_id=f"seed-{key}", split_policy=split_policy,
        )
        if row is None:
            raise RuntimeError(f"experiment fixture task collision: {key}")
        if artifact_key:
            row["artifact_key"] = artifact_key
        if task_status == "succeeded":
            row.update(status="succeeded", stage="completed",
                       completed_at=created_at)
        else:
            row.update(status="failed", stage="failed",
                       completed_at=created_at,
                       error_code="TRAINING_WORKER_EXITED",
                       error_message="integration fixture failure")
        row["owner_user_id"] = owner
        training.tasks.experiment_create({
            "id": experiment_id,
            "dataset_version": fixtures["trainingDatasetVersion"],
            "dataset_manifest": manifest_path,
            "manifest_sha256": digest,
            "metric_set": "metric-set-v2",
            "split_preset": "temporal-70-15-15",
            "class_policy_json": None,
            "seed": 2026,
            "signature": sha256(experiment_id.encode()),
            "request_id": str(uuid4()),
            "created_by": owner,
            "created_at": created_at,
            "owner_user_id": owner,
        }, [(task_id, row)])
        return experiment_id

    for index, scenario in enumerate(("Normal", "Business", "Concurrent"), start=1):
        artifact_key = f"fixture-register-{scenario.lower()}"
        build_run(
            BACKEND / "data/openstack", artifact_root / artifact_key,
            algorithm="logistic-regression-l2-v1", params={"C": 1.0 + index / 10},
        )
        runs = app.state.catalog.experiment_runs(registration_state="unregistered")["runs"]
        matched = next(
            (item for item in runs if item.get("artifactKey") == artifact_key), None,
        )
        if matched is None:
            matched = next(
                (item for item in runs if item.get("displayName") == artifact_key), None)
        if matched is None:
            raise RuntimeError(
                f"register experiment artifact missing: {artifact_key}; "
                f"runs={[item.get('artifactKey') for item in runs]}; "
                f"dirs={sorted(p.name for p in artifact_root.iterdir())}; "
                f"root={app.state.catalog.root}"
            )
        candidate_id = matched.get("candidateId")
        if not candidate_id:
            candidate_id = app.state.catalog._candidate_id(artifact_key)
        fixtures[f"registerExp{scenario}CandidateId"] = candidate_id
        fixtures[f"registerExp{scenario}ArtifactKey"] = artifact_key
        fixtures[f"registerExp{scenario}ExperimentId"] = seed_experiment(
            f"register-{scenario.lower()}",
            fixtures[f"registerExp{scenario}Username"],
            "succeeded", artifact_key=artifact_key,
        )
    fixtures["registerExpBoundaryExperimentId"] = seed_experiment(
        "register-boundary", fixtures["registerExpBoundaryUsername"], "failed",
        method="gaussian-naive-bayes-v1",
    )
    fixtures["failedExperimentId"] = seed_experiment(
        "admin-failed", fixtures["username"], "failed", method="decision-tree-v1",
    )
    fixtures["outsiderExperimentId"] = seed_experiment(
        "outsider", outsider, "succeeded", method="random-forest-v1",
    )

    # ---- 用户数据集构建任务测试数据 ----
    def seed_build(key, status, owner, branch, dataset_version=None, **extra):
        task_id = str(uuid4())
        stage = {
            "queued": "queued", "running": "collecting",
            "failed": "failed", "cancelled": "cancelled",
            "completed": "completed",
        }[status]
        row = {
            "id": task_id,
            "repository_id": fixtures["repositoryId"],
            "repository_url": "https://github.com/example/integration",
            "branch": branch, "since": None, "until": None,
            "commit_limit": 100, "with_text": 0,
            "status": status, "stage": stage,
            "error_code": None, "error_message": None,
            "created_by": owner, "request_id": str(uuid4()),
            "dataset_name": "integration-build",
            "dataset_version": dataset_version,
            "reused": 0,
            "created_at": created_at, "updated_at": created_at,
            "completed_at": created_at if status in {
                "failed", "cancelled", "completed"} else None,
            "owner_user_id": owner,
        }
        if status == "failed":
            row.update(error_code="DATASET_BUILD_WORKER_EXITED",
                       error_message="integration fixture failure")
        if status == "cancelled":
            row.update(error_code="DATASET_BUILD_CANCELLED",
                       error_message="integration fixture cancelled")
        row.update(extra)
        app.state.dataset_builds.tasks.create(row)
        return task_id

    manifest_relative_path = dataset_registry[fixtures["datasetVersion"]]["manifestPath"]
    manifest_file = (manifest_relative_path
                     if Path(manifest_relative_path).is_absolute()
                     else BACKEND / manifest_relative_path)
    openstack_digest = sha256(manifest_file.read_bytes())
    fixtures["userBuildCompletedId"] = seed_build(
        "user-build-completed", "completed", reader,
        "fixture-build-completed", dataset_version=fixtures["datasetVersion"],
        dataset_manifest=manifest_relative_path,
        manifest_sha256=openstack_digest,
        head_commit="f" * 40,
    )
    fixtures["userBuildForeignId"] = seed_build(
        "user-build-foreign", "completed", outsider,
        "fixture-build-foreign", dataset_version=fixtures["datasetVersion"],
    )
    fixtures["cancelUserBuildNormalId"] = seed_build(
        "cancel-build-normal", "queued", reader, "cancel-build-normal")
    fixtures["cancelUserBuildBusinessId"] = seed_build(
        "cancel-build-business", "queued", reader, "cancel-build-business")
    fixtures["cancelUserBuildConcurrentId"] = seed_build(
        "cancel-build-concurrent", "queued", reader, "cancel-build-concurrent")
    fixtures["cancelUserBuildCompletedId"] = seed_build(
        "cancel-build-completed", "completed", reader, "cancel-build-completed")
    fixtures["retryUserBuildNormalId"] = seed_build(
        "retry-build-normal", "failed", reader, "retry-build-normal")
    fixtures["retryUserBuildBusinessId"] = seed_build(
        "retry-build-business", "cancelled", reader, "retry-build-business")
    fixtures["retryUserBuildConcurrentId"] = seed_build(
        "retry-build-concurrent", "failed", reader, "retry-build-concurrent")
    fixtures["retryUserBuildBoundaryId"] = seed_build(
        "retry-build-boundary", "completed", reader, "retry-build-boundary",
        dataset_version=fixtures["datasetVersion"],
    )

    # ---- 数据集导入任务测试数据 ----
    imports = app.state.dataset_imports
    seeded_blob = openstack_csv("fixture-import-seeded", rows=10)
    seeded_task = imports.create(
        reader, seeded_blob, filename="seeded-import.csv", kind="csv",
        schema="openstack-six-v1", dataset="fixture-import-seeded",
    )
    fixtures["userImportCompletedTaskId"] = seeded_task["taskId"]
    seeded_detail = imports.get(reader, seeded_task["taskId"])
    if seeded_detail["status"] != "completed":
        raise RuntimeError("seeded import task did not complete")
    fixtures["userImportCompletedVersion"] = seeded_detail["preferredVersion"]
    foreign_blob = openstack_csv("fixture-import-foreign", rows=10)
    foreign_task = imports.create(
        outsider, foreign_blob, filename="foreign-import.csv", kind="csv",
        schema="openstack-six-v1", dataset="fixture-import-foreign",
    )
    fixtures["userImportForeignTaskId"] = foreign_task["taskId"]


# 确保夹具中存在一条已完成的 AI 审查请求：没有则保存假密钥、发起请求并轮询到终态，返回 requestId。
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


# 执行 AI 相关用例前重置现场：记录调用计数、保存假密钥，并按接口与场景准备前置 AI 请求。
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


# 评测 AI 相关专用断言（DeepSeek 设置/密钥持久化与可用性、AI 审查契约、完成状态、
# 单请求去重、列表契约、明文密钥不外泄等），返回是否通过。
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


# 端到端隔离运行器：
# 1) 设置隔离用密钥，运行时导入 FastAPI TestClient 与 create_app；
# 2) 在 backend 下创建临时目录与空 SQLite（默认权限，兼容 Windows 沙箱），
#    复制数据集与模型产物，写入报告/证据夹具并初始化 CatalogStorage；
# 3) 用会抛错的同步/训练/构建 runner 构造服务，确保用例不真正访问网络或启动后台任务；
# 4) 通过 TestClient 初始化管理员与普通用户、预置各组夹具、把 DeepSeek 换为 MockTransport；
# 5) 逐条执行用例（adminSetup 的 normal/business_assertion/concurrency_failure 用全新空库单独执行）；
# 6) 写出 JSONL 结果、打印汇总 JSON 并返回 summary；finally 中清理临时目录。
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
    # 在 Windows 验证沙箱中，tempfile.mkdtemp 设置的目录权限
    # 会使 SQLite 无法重新打开数据库。这里改用默认权限创建
    # 可写子目录，并在隔离运行结束后移除。
    temp_root = ROOT / "backend" / f"integration-cases-{uuid4().hex}"
    temp_root.mkdir()
    database = temp_root / "catalog.sqlite3"
    artifact_root = temp_root / "artifacts"
    artifact_root.mkdir(parents=True)
    dataset_root = temp_root / "datasets"
    shutil.copytree(ROOT / "backend" / "data" / "datasets", dataset_root)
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
        fixtures["_datasetRoot"] = dataset_root
        fixtures["_artifactRoot"] = artifact_root
        # 在进程内以 TestClient 驱动应用：先初始化管理员与普通用户，再按顺序预置各组夹具与假 AI 服务。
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
            _seed_new_operation_fixtures(client, app, fixtures, dataset_root, artifact_root)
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
                    # adminSetup 的首次设置用例需要全新空数据库，单独建临时 SQLite 与 TestClient 执行后跳过通用流程。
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
                # 普通用例：准备 AI 前置、切换会话、进入场景依赖上下文后执行并记录结果。
                _prepare_ai_case(app, case, fixtures)
                _ensure_sessions(client, case)
                _apply_case_session(client, case, fixtures)
                with _case_dependencies(app, case, fixtures):
                    results.append(_evaluate(client, case, fixtures, git_head))
    finally:
        # 无论成功失败都清理临时数据库与复制出来的数据集/模型目录。
        shutil.rmtree(temp_root, ignore_errors=True)
    # 写出每行一条用例结果的 JSONL，并打印汇总（总数、通过数、失败断言摘要）。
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


# 命令行入口：解析参数后分发子命令；校验/报告类子命令返回 0 表示通过、1 表示存在问题。
# 子命令：generate-cases、validate-cases、run-cases、build-matrix、generate-review、
# validate-provenance、validate-review、report、package、verify-package。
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

    # generate-cases：读取 OpenAPI 文档，生成包含全部接口 x 6 场景的用例目录 JSON。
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

    # run-cases：加载用例目录 JSON，调用隔离运行器执行；有失败用例时返回退出码 1。
    if args.command == "run-cases":
        catalog = json.loads(args.cases.read_text(encoding="utf-8"))
        summary = _run_cases(
            catalog,
            args.output,
            limit=args.limit,
            operation_ids=args.operation_id,
        )
        return 0 if summary["failed"] == 0 else 1

    # 以下子命令都先加载 OpenAPI 文档，用于生成/校验复核清单、目录与结果矩阵。
    document = delivery.load_openapi()
    # generate-review：生成人工复核清单（每个接口的 6 个场景待人工签署）。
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
    # validate-provenance：校验来源清单 manifest.json 的标签、提示词文件与输出摘要。
    if args.command == "validate-provenance":
        problems = delivery.validate_provenance(args.manifest.resolve())
        print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    # validate-review：校验人工复核记录是否已覆盖并签署所有接口的全部场景。
    if args.command == "validate-review":
        review_value = json.loads(args.review.read_text(encoding="utf-8"))
        problems = delivery.validate_human_review(review_value, document)
        print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    # report：汇总执行结果、来源清单与人工复核记录，写出 JSON 报告、Markdown 报告与 JUnit XML。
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
    # package：复制源码与可选证据到 integration_test 交付目录并生成 MANIFEST.json。
    if args.command == "package":
        manifest = _package()
        print(json.dumps({"fileCount": manifest["fileCount"], "sourceRunId": manifest["sourceRunId"]}, indent=2))
        return 0
    # verify-package：校验交付目录完整性与敏感信息扫描，有问题时返回退出码 1。
    if args.command == "verify-package":
        problems = _verify_package()
        print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    # build-matrix：校验结果是否绑定当前 HEAD，并输出每个接口/场景通过情况的执行矩阵。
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

    # 默认分支（validate-cases）：校验用例目录结构；带 --require-ready 时还要求所有用例已实现。
    catalog = json.loads(args.cases.read_text(encoding="utf-8"))
    problems = delivery.validate_case_catalog(
        catalog, document, require_ready=args.require_ready,
    )
    print(json.dumps({"passed": not problems, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


# 直接运行脚本时，以 main() 的返回值作为进程退出码。
if __name__ == "__main__":
    raise SystemExit(main())
