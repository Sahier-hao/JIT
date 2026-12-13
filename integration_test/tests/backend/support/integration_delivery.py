"""Integration-test case catalog and evidence validation."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OPENAPI = ROOT / "docs" / "api" / "openapi.yaml"
DEFAULT_CASE_CATALOG = ROOT / "integration_test" / "cases" / "api-cases.json"
METHODS = ("get", "post", "put", "patch", "delete")
SCENARIOS = (
    "normal",
    "missing_required",
    "invalid_input",
    "boundary",
    "business_assertion",
    "concurrency_failure",
)
ADMIN_AUTH_OPERATION_IDS = {
    "adminSetup",
    "adminLogin",
    "adminSession",
    "adminLogout",
}
AUTH_ONLY_MISSING_OPERATION_IDS = {
    "configureProjectPRTracking",
    "configureRepositoryUpdates",
    # 质量报告读取先检查相应会话，再检查数据版本。
    "getAdminDatasetQualityReport",
    "getUserDatasetQualityReport",
    # 校准接口没有请求体，缺失场景只表达未登录。
    "calibrateModel",
    "calibrateUserModel",
    # 密钥状态/保存/测试在缺失场景先验证未登录，避免把空正文误当校验错误。
    "getUserDeepSeekSettings",
    "saveUserDeepSeekKey",
    "deleteUserDeepSeekKey",
    "testUserDeepSeekKey",
}
QUALITY_REPORT_OPERATION_IDS = {
    "getAdminDatasetQualityReport",
    "getUserDatasetQualityReport",
}
CALIBRATION_OPERATION_IDS = {
    "calibrateModel",
    "calibrateUserModel",
}
LINE_RANKING_OPERATION_ID = "getPRLineRanking"
LINE_RANKING_RULE = {
    "id": "pr-line-tier-v1",
    "population": "fixed-patch-head-added-lines",
    "topPercent": 10,
    "elevatedPercent": 30,
    "order": ["score-desc", "path-asc", "line-asc"],
    "ties": "same-score-lowest-qualifying-tier",
}
LINE_RANKING_TIERS = ("top", "elevated", "baseline")
REVIEW_SUGGESTION_OPERATION_ID = "getRepositoryReviewSuggestions"
REVIEW_SUGGESTION_TEMPLATE_VERSION = "commit-template-v1"
REVIEW_SUGGESTION_SOURCES = {
    "rule": {"implemented": True, "version": "rule-suggestions-v1"},
    "template": {"implemented": True, "version": "commit-template-v1"},
    "llm": {"implemented": False, "version": None},
}
REVIEW_SUGGESTION_KAMEI_FEATURES = frozenset((
    "ns", "nd", "nf", "entropy", "la", "ld", "lt", "fix", "ndev",
    "age", "nuc", "exp", "rexp", "sexp",
))
REVIEW_SUGGESTION_TOP_LEVEL_FIELDS = frozenset((
    "repositoryId", "viewSyncId", "commitId", "path", "explanation",
    "templateVersion", "suggestionSources", "suggestions", "defectTypes",
    "limitations",
))
REVIEW_SUGGESTION_EXPLANATION_FIELDS = frozenset((
    "status", "method", "unit", "generatedAt", "reasonCode", "reason",
))
REVIEW_SUGGESTION_ITEM_FIELDS = frozenset((
    "source", "templateVersion", "suggestionId", "title", "rationale",
    "feature", "featureLabel", "value", "baseline", "delta", "direction",
    "explanationMethod",
))
REVIEW_SUGGESTION_DEFECT_TYPES_FIELDS = frozenset((
    "status", "scope", "path", "types", "evidenceCount",
))
REVIEW_SUGGESTION_DEFECT_TYPE_FIELDS = frozenset((
    "type", "label", "count", "confidence", "confidenceLabel", "fixCommits",
))
REVIEW_SUGGESTION_UNITS = frozenset(("probability", "logit", "local-weight", "gradient"))
REVIEW_SUGGESTION_CONFIDENCE = frozenset(("high", "medium", "low", "none"))
DEEPSEEK_SETTINGS_OPERATION_ID = "getUserDeepSeekSettings"
DEEPSEEK_SAVE_OPERATION_ID = "saveUserDeepSeekKey"
DEEPSEEK_DELETE_OPERATION_ID = "deleteUserDeepSeekKey"
DEEPSEEK_TEST_OPERATION_ID = "testUserDeepSeekKey"
AI_REVIEW_CREATE_OPERATION_ID = "createUserAiReviewRequest"
AI_REVIEW_LIST_OPERATION_ID = "listUserAiReviewRequests"
DEEPSEEK_OPERATION_IDS = frozenset((
    DEEPSEEK_SETTINGS_OPERATION_ID, DEEPSEEK_SAVE_OPERATION_ID,
    DEEPSEEK_DELETE_OPERATION_ID, DEEPSEEK_TEST_OPERATION_ID,
))
AI_REVIEW_OPERATION_IDS = frozenset((
    AI_REVIEW_CREATE_OPERATION_ID, AI_REVIEW_LIST_OPERATION_ID,
))
AI_REVIEW_TEMPLATE_VERSION = "fix-suggest-v1"
AI_REVIEW_TABLES = frozenset((
    "ai_review_request", "ai_review_suggestion", "user_deepseek_key",
    "repository_public_state", "pr_snapshot", "pr_latest",
))
SIDE_EFFECT_TABLES = frozenset((
    "repository_explanation", "repository_commit", "repository_sync",
))
READ_ONLY_TABLE_SETS = {
    REVIEW_SUGGESTION_OPERATION_ID: SIDE_EFFECT_TABLES,
    DEEPSEEK_SETTINGS_OPERATION_ID: AI_REVIEW_TABLES,
    AI_REVIEW_LIST_OPERATION_ID: AI_REVIEW_TABLES,
}


def expected_side_effect_tables(operation_id: str) -> frozenset[str]:
    """只读操作必须核对的固定表集合；其他操作不参与行数核对。"""
    return READ_ONLY_TABLE_SETS.get(operation_id, frozenset())


CALIBRATION_ERROR_CODES = {
    ("calibrateModel", 401): "AUTH_REQUIRED",
    ("calibrateModel", 404): "NOT_FOUND",
    ("calibrateModel", 422): "CALIBRATION_UNAVAILABLE",
    ("calibrateUserModel", 401): "AUTH_REQUIRED",
    ("calibrateUserModel", 403): "MODEL_FORBIDDEN",
    ("calibrateUserModel", 404): "NOT_FOUND",
}
FORBIDDEN_ASSERTION_KINDS = {
    "response-not-empty",
    "route-exists",
    "called-once",
    "always-true",
}
HIGH_RISK_DOMAINS = {
    "auth-permissions",
    "sync-control",
    "training",
    "model-registry",
    "pr-analysis-report",
    "dataset-import",
    "explanation",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_openapi(path: Path = DEFAULT_OPENAPI) -> dict:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("paths"), dict):
        raise ValueError(f"无效 OpenAPI：{path}")
    return document


def _response_status(operation: dict, scenario: str, *, invalid_request: bool = True) -> int:
    responses = operation.get("responses") or {}
    if scenario in {"normal", "business_assertion", "concurrency_failure"}:
        success = sorted(
            int(code) for code in responses
            if str(code).isdigit() and 200 <= int(code) < 300
        )
        if success:
            return success[0]
    if scenario in {"missing_required", "invalid_input"}:
        return 422 if "422" in responses else (
            400 if "400" in responses else 401 if "401" in responses else 404
        )
    if scenario == "boundary" and invalid_request:
        return 422 if "422" in responses else 400
    return _response_status(operation, "normal", invalid_request=False)


def _response_statuses(operation: dict, statuses: list[int]) -> list[int]:
    documented = {
        int(code) for code in (operation.get("responses") or {})
        if str(code).isdigit()
    }
    return sorted(set(statuses) & documented)


def _response_fields(document: dict, operation: dict, status: int) -> list[str]:
    response = (operation.get("responses") or {}).get(str(status), {})
    content = (response.get("content") or {}).get("application/json", {})
    schema = content.get("schema") or {}
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = (document.get("components", {}).get("schemas", {}).get(name, {}))
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict):
        return []
    required = schema.get("required") if isinstance(schema, dict) else None
    if isinstance(required, list) and required:
        return sorted(name for name in required if name in properties)
    return sorted(properties)


def _resolve_schema(document: dict, schema: dict) -> dict:
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return document.get("components", {}).get("schemas", {}).get(name, {})
    if "allOf" in schema:
        merged = {"type": "object", "properties": {}, "required": []}
        for item in schema["allOf"]:
            resolved = _resolve_schema(document, item)
            merged["properties"].update(resolved.get("properties", {}))
            merged["required"].extend(resolved.get("required", []))
        return merged
    for key in ("oneOf", "anyOf"):
        if schema.get(key):
            return _resolve_schema(document, schema[key][0])
    return schema


FIXTURE_VALUES = {
    "repositoryId": "{{fixture:repositoryId}}",
    "syncId": "{{fixture:syncId}}",
    "viewSyncId": "{{fixture:viewSyncId}}",
    "baseSyncId": "{{fixture:baseSyncId}}",
    "targetSyncId": "{{fixture:syncId}}",
    "modelId": "{{fixture:modelId}}",
    "runId": "{{fixture:runId}}",
    "runIds": ["{{fixture:runId}}"],
    "datasetVersion": "{{fixture:datasetVersion}}",
    "version": "{{fixture:datasetVersion}}",
    "featureSchemaVersion": "{{fixture:featureSchemaVersion}}",
    "commitId": "{{fixture:commitId}}",
    "recordId": "{{fixture:commitId}}",
    "snapshotId": "{{fixture:snapshotId}}",
    "batchId": "{{fixture:batchId}}",
    "predictionId": "{{fixture:predictionId}}",
    "viewId": "{{fixture:viewId}}",
    "taskId": "{{fixture:taskId}}",
    "experimentId": "{{fixture:experimentId}}",
    "reportId": "{{fixture:reportId}}",
    "evidenceId": "{{fixture:evidenceId}}",
    "candidateId": "{{fixture:candidateId}}",
    "expectedManifestSha256": "{{fixture:candidateManifestSha256}}",
    "username": "{{fixture:username}}",
    "password": "{{fixture:password}}",
}


def _example_value(document: dict, schema: dict, *, depth: int = 0, name: str | None = None):
    if depth > 8 or not isinstance(schema, dict):
        return None
    schema = _resolve_schema(document, schema)
    if name in FIXTURE_VALUES:
        return copy.deepcopy(FIXTURE_VALUES[name])
    if "example" in schema:
        return copy.deepcopy(schema["example"])
    if "default" in schema:
        return copy.deepcopy(schema["default"])
    if schema.get("enum"):
        return copy.deepcopy(schema["enum"][0])
    kind = schema.get("type")
    if kind == "object":
        required = schema.get("required") or list((schema.get("properties") or {}).keys())
        return {
            name: _example_value(
                document, (schema.get("properties") or {}).get(name, {}),
                depth=depth + 1, name=name,
            )
            for name in required
        }
    if kind == "array":
        minimum = schema.get("minItems")
        return [_example_value(document, schema.get("items") or {}, depth=depth + 1)] \
            if isinstance(minimum, int) and minimum > 0 else []
    if kind == "integer":
        minimum = schema.get("minimum")
        return int(minimum) if isinstance(minimum, (int, float)) else 1
    if kind == "number":
        minimum = schema.get("minimum")
        return float(minimum) if isinstance(minimum, (int, float)) else 0.1
    if kind == "boolean":
        return False
    fmt = schema.get("format")
    if name == "repositoryUrl" or name == "url":
        return "https://github.com/example/integration"
    if name in {"owner"}:
        return "example"
    if name in {"name"}:
        return "{{fixture:name}}"
    if name in {"path"}:
        return "{{fixture:path}}"
    if name in {"side"}:
        return "head"
    if name in {"method"}:
        return "logistic-regression-l2-v1"
    if name in {"protocolVersion", "schema"}:
        return "openstack-six-v1"
    if name in {"metricSet"}:
        return "metric-set-v2"
    if fmt == "uuid":
        return "{{fixture:uuid}}"
    if fmt == "date-time":
        return "2026-01-01T00:00:00Z"
    if fmt == "date":
        return "2026-01-01"
    return "fixture"


def _parameters(document: dict, entry: dict) -> list[dict]:
    path_item = document["paths"].get(entry["path"]) or {}
    values = list(path_item.get("parameters") or [])
    values.extend(entry["operation"].get("parameters") or [])
    result = []
    for parameter in values:
        if "$ref" in parameter:
            name = parameter["$ref"].rsplit("/", 1)[-1]
            resolved = (
                document.get("components", {}).get("parameters", {}).get(name, {})
            )
        else:
            resolved = parameter
        result.append(resolved)
    return result


def _request_template(document: dict, entry: dict) -> dict:
    path_params, query = {}, {}
    for parameter in _parameters(document, entry):
        name = parameter.get("name")
        if not isinstance(name, str):
            continue
        value = _example_value(document, parameter.get("schema") or {}, name=name)
        if parameter.get("in") == "path":
            path_params[name] = value
        elif parameter.get("in") == "query" and parameter.get("required"):
            query[name] = value
    body_schema = (
        (((entry["operation"].get("requestBody") or {}).get("content") or {})
         .get("application/json") or {})
        .get("schema")
    )
    payload = _example_value(document, body_schema) if body_schema else None
    return {"pathParams": path_params, "query": query, "json": payload}


def _auth_requirements(operation: dict) -> dict:
    security = operation.get("security") or []
    admin = any(
        isinstance(item, dict) and "AdminSession" in item
        for item in security
    )
    user = any(
        isinstance(item, dict) and "UserSession" in item
        for item in security
    )
    return {"admin": admin, "user": user}


def _has_request_input(request: dict) -> bool:
    return bool(
        request.get("pathParams")
        or request.get("query")
        or request.get("json") is not None
    )


def _first_required(properties: dict, required: list[str]) -> str | None:
    return required[0] if required else (next(iter(properties), None))


def _scenario_request_override(entry: dict, scenario: str) -> dict | None:
    """质量报告六场景需要真实的账户、共享与版本夹具，逐个场景显式给出请求。"""
    operation_id = entry["operationId"]
    if operation_id == "getUserDatasetQualityReport":
        versions = {
            "normal": "{{fixture:userQualityOwnVersion}}",
            "missing_required": "{{fixture:userQualityOwnVersion}}",
            "invalid_input": "{{fixture:userQualityMissingVersion}}",
            "boundary": "{{fixture:userQualitySharedVersion}}",
            "business_assertion": "{{fixture:userQualityForeignVersion}}",
            "concurrency_failure": "{{fixture:userQualityOwnVersion}}",
        }
        query = (
            {"compareTo": "{{fixture:userQualityOwnVersion}}"}
            if scenario == "boundary" else {}
        )
        return {"pathParams": {"version": versions[scenario]}, "query": query, "json": None}
    if operation_id == "getAdminDatasetQualityReport":
        version = (
            [] if scenario == "invalid_input"
            else "{{fixture:adminQualityVersion}}"
        )
        if scenario == "boundary":
            query = {"compareTo": "{{fixture:adminQualityVersion}}"}
        elif scenario == "business_assertion":
            query = {"compareTo": "{{fixture:adminQualityCompareVersion}}"}
        else:
            query = {}
        return {
            "pathParams": {"dataset_version": version},
            "query": query,
            "json": None,
        }
    if operation_id == "calibrateModel":
        parents = {
            "normal": "{{fixture:calibrationAdminNormalParentId}}",
            "missing_required": "{{fixture:calibrationAdminNormalParentId}}",
            "invalid_input": "{{fixture:calibrationUnknownModelId}}",
            "boundary": "{{fixture:calibrationUnavailableModelId}}",
            "business_assertion": "{{fixture:calibrationAdminNormalParentId}}",
            "concurrency_failure": "{{fixture:calibrationAdminConcurrentParentId}}",
        }
        return {"pathParams": {"modelId": parents[scenario]}, "query": {}, "json": None}
    if operation_id == "calibrateUserModel":
        parents = {
            "normal": "{{fixture:calibrationUserNormalParentId}}",
            "missing_required": "{{fixture:calibrationUserNormalParentId}}",
            "invalid_input": "{{fixture:calibrationUnknownModelId}}",
            # 另一账户的私有父模型，当前账户不能校准。
            "boundary": "{{fixture:calibrationOutsiderParentId}}",
            "business_assertion": "{{fixture:calibrationUserNormalParentId}}",
            "concurrency_failure": "{{fixture:calibrationUserConcurrentParentId}}",
        }
        return {"pathParams": {"modelId": parents[scenario]}, "query": {}, "json": None}
    if operation_id == "getPRLineRanking":
        # 只读取已保存的行级模型证据：成功与并发使用两文件固定运行，
        # 业务边界使用含删除与 patch 不完整文件的第二份固定快照，
        # 能力边界复用已完成但没有行级证据的普通 PR 分析。
        requests = {
            "normal": ("lineRankingSnapshotId", "lineRankingSyncId"),
            "missing_required": ("lineRankingSnapshotId", None),
            "invalid_input": ("lineRankingSnapshotId", "lineRankingUnknownSyncId"),
            "boundary": ("snapshotId", "lineRankingUnavailableSyncId"),
            "business_assertion": (
                "lineRankingBoundarySnapshotId", "lineRankingBoundarySyncId",
            ),
            "concurrency_failure": ("lineRankingSnapshotId", "lineRankingSyncId"),
        }
        snapshot_key, sync_key = requests[scenario]
        query = (
            {} if sync_key is None
            else {"syncId": "{{fixture:" + sync_key + "}}"}
        )
        return {
            "pathParams": {"snapshotId": "{{fixture:" + snapshot_key + "}}"},
            "query": query,
            "json": None,
        }
    if operation_id == REVIEW_SUGGESTION_OPERATION_ID:
        # 六场景分别读取同一固定分析的真实已保存解释、去掉必填查询、
        # 传入未注册方法、读取没有已保存解释的固定提交，以及受控 SZZ
        # 文件证据分析；并发场景重复固定分析的普通读取。
        core = {
            "repositoryId": "{{fixture:repositoryId}}",
            "commitId": "{{fixture:commitId}}",
        }
        view = {"viewSyncId": "{{fixture:viewSyncId}}"}
        if scenario == "business_assertion":
            path_params = {
                "repositoryId": "{{fixture:reviewSuggestionRepositoryId}}",
                "commitId": "{{fixture:reviewSuggestionCommitId}}",
            }
            query = {
                "viewSyncId": "{{fixture:reviewSuggestionSyncId}}",
                "method": "{{fixture:reviewSuggestionMethod}}",
                "path": "{{fixture:reviewSuggestionPath}}",
            }
        elif scenario == "boundary":
            path_params = {
                "repositoryId": "{{fixture:repositoryId}}",
                "commitId": "{{fixture:reviewBoundaryCommitId}}",
            }
            query = dict(view)
        elif scenario == "invalid_input":
            path_params = dict(core)
            query = {**view, "method": "not-a-registered-method"}
        elif scenario == "missing_required":
            path_params = dict(core)
            query = {}
        else:
            path_params = dict(core)
            query = dict(view)
        return {"pathParams": path_params, "query": query, "json": None}
    if operation_id in DEEPSEEK_OPERATION_IDS or operation_id in AI_REVIEW_OPERATION_IDS:
        return _deepseek_request(operation_id, scenario)
    return None


def _deepseek_request(operation_id: str, scenario: str) -> dict:
    """六场景使用固定假密钥、公开/私有仓库快照和已完成请求夹具。"""
    if operation_id == DEEPSEEK_SETTINGS_OPERATION_ID:
        snapshots = {
            "normal": "aiPublicSnapshotId",
            "missing_required": "aiPublicSnapshotId",
            "invalid_input": "aiMissingSnapshotId",
            "boundary": "aiPrivateSnapshotId",
            "business_assertion": "aiPublicSnapshotId",
            "concurrency_failure": "aiPublicSnapshotId",
        }
        query = (
            {} if scenario == "missing_required"
            else {"snapshotId": "{{fixture:" + snapshots[scenario] + "}}"}
        )
        return {"pathParams": {}, "query": query, "json": None}
    if operation_id == DEEPSEEK_SAVE_OPERATION_ID:
        if scenario == "missing_required":
            body = None
        elif scenario == "invalid_input":
            body = {"apiKey": "", "model": "deepseek-chat"}
        elif scenario == "boundary":
            body = {"apiKey": "{{fixture:aiTestKey}}", "model": "deepseek-unknown"}
        elif scenario == "business_assertion":
            # 省略 model 时应落库默认 deepseek-chat。
            body = {"apiKey": "{{fixture:aiTestKey}}"}
        else:
            body = {"apiKey": "{{fixture:aiTestKey}}", "model": "deepseek-chat"}
        return {"pathParams": {}, "query": {}, "json": body}
    if operation_id == DEEPSEEK_DELETE_OPERATION_ID:
        return {"pathParams": {}, "query": {}, "json": None}
    if operation_id == DEEPSEEK_TEST_OPERATION_ID:
        if scenario == "missing_required":
            body = None
        elif scenario == "invalid_input":
            body = {"apiKey": "short", "model": "deepseek-chat"}
        elif scenario == "boundary":
            body = {"apiKey": "{{fixture:aiRateLimitedKey}}", "model": "deepseek-chat"}
        elif scenario == "business_assertion":
            body = {"model": "deepseek-chat"}
        else:
            body = {"apiKey": "{{fixture:aiTestKey}}", "model": "deepseek-chat"}
        return {"pathParams": {}, "query": {}, "json": body}
    if operation_id == AI_REVIEW_CREATE_OPERATION_ID:
        body = {
            "snapshotId": "{{fixture:aiPublicSnapshotId}}",
            "path": "{{fixture:aiPath}}",
            "side": "head",
            "startLine": 4,
            "endLine": 4,
        }
        if scenario == "missing_required":
            body.pop("snapshotId")
        elif scenario == "invalid_input":
            body["path"] = "not/covered.java"
        elif scenario == "boundary":
            body["snapshotId"] = "{{fixture:aiPrivateSnapshotId}}"
        return {"pathParams": {}, "query": {}, "json": body}
    if operation_id == AI_REVIEW_LIST_OPERATION_ID:
        public = "{{fixture:aiPublicSnapshotId}}"
        if scenario == "missing_required":
            query = {}
        elif scenario == "invalid_input":
            query = {"snapshotId": "{{fixture:aiMissingSnapshotId}}"}
        elif scenario == "boundary":
            query = {"snapshotId": public, "path": "not/covered.java"}
        else:
            query = {"snapshotId": public}
        return {"pathParams": {}, "query": query, "json": None}
    raise AssertionError(operation_id)


def _scenario_request(document: dict, entry: dict, scenario: str) -> dict:
    exact = _scenario_request_override(entry, scenario)
    if exact is not None:
        return exact
    override = _operation_request_override(entry, "normal")
    request = override if override is not None else _request_template(document, entry)
    if scenario in {"normal", "business_assertion", "concurrency_failure"}:
        return request
    if scenario == "missing_required":
        if request["query"]:
            request["query"].pop(next(iter(request["query"])))
        elif isinstance(request["json"], dict) and request["json"]:
            body_schema = (
                (((entry["operation"].get("requestBody") or {}).get("content") or {})
                 .get("application/json") or {})
                .get("schema")
            )
            resolved_body = _resolve_schema(document, body_schema or {})
            required = resolved_body.get("required") or []
            if required:
                request["json"].pop(required[0], None)
            elif request["pathParams"]:
                request["pathParams"][next(iter(request["pathParams"]))] = (
                    "11111111-1111-4111-8111-111111111111"
                )
            else:
                request["json"] = {}
        elif request["pathParams"]:
            request["pathParams"][next(iter(request["pathParams"]))] = (
                "11111111-1111-4111-8111-111111111111"
            )
        return request
    if scenario == "invalid_input":
        if request["pathParams"]:
            request["pathParams"][next(iter(request["pathParams"]))] = []
        elif request["query"]:
            request["query"][next(iter(request["query"]))] = []
        elif isinstance(request["json"], dict):
            if request["json"]:
                request["json"][next(iter(request["json"]))] = {"invalid": True}
            else:
                request["json"] = []
        return request
    if scenario == "boundary":
        if request["query"]:
            parameter_names = {
                parameter.get("name")
                for parameter in _parameters(document, entry)
            }
            if "limit" in parameter_names:
                request["query"]["limit"] = 0
            elif "side" in parameter_names:
                request["query"]["side"] = "boundary"
        elif isinstance(request["json"], dict):
            key = next(iter(request["json"]), None)
            if key and isinstance(request["json"].get(key), bool):
                request["json"][key] = "not-a-boolean"
            elif key and isinstance(request["json"].get(key), (int, float)):
                request["json"][key] = 0
            elif key:
                request["json"][key] = ""
        return request
    return request


def _operation_request_override(entry: dict, scenario: str) -> dict | None:
    operation_id = entry["operationId"]
    if operation_id == "adminSetup":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "username": "{{fixture:newAdminUsername}}",
                "password": "{{fixture:newAdminPassword}}",
            },
        }
    if operation_id == "adminLogin":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "username": "{{fixture:username}}",
                "password": "{{fixture:password}}",
            },
        }
    if operation_id == "createRepository":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "repositoryUrl": "https://github.com/example/case-created",
                "autoUpdate": False,
            },
        }
    if operation_id == "createRepositorySync":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "repositoryUrl": "https://github.com/example/integration",
                "branch": "main",
                "commitLimit": 1,
                "strategy": "generic-model",
                "modelId": "{{fixture:modelId}}",
            },
        }
    if operation_id == "createPrediction":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "modelId": "{{fixture:modelId}}",
                "featureSchemaVersion": "{{fixture:featureSchemaVersion}}",
                "project": "integration-fixture",
                "record": {
                    "recordId": "{{fixture:commitId}}",
                    "features": "{{fixture:modelFeatures}}",
                },
            },
        }
    if operation_id == "createPredictionBatch":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "modelId": "{{fixture:modelId}}",
                "featureSchemaVersion": "{{fixture:featureSchemaVersion}}",
                "project": "integration-fixture",
                "records": [{
                    "recordId": "{{fixture:commitId}}",
                    "features": "{{fixture:modelFeatures}}",
                }],
            },
        }
    if operation_id == "createTrainingTask":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "datasetVersion": "{{fixture:trainingDatasetVersion}}",
                "method": "logistic-regression-l2-v1",
                "metricSet": "metric-set-v2",
            },
        }
    if operation_id in {
        "evaluateTrainingExperimentThresholds",
        "evaluateUserTrainingExperimentThresholds",
    }:
        return {
            "pathParams": {"experimentId": "{{fixture:experimentId}}"},
            "query": {},
            "json": {
                "taskIds": ["{{fixture:experimentTaskId}}"],
                "strategy": "max-f1",
            },
        }
    if operation_id in {"createExperiment", "createUserTrainingExperiment"}:
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "datasetVersion": "{{fixture:trainingDatasetVersion}}",
                "methods": [{"method": "logistic-regression-l2-v1"}],
                "metricSet": "metric-set-v2",
            },
        }
    if operation_id == "createUserPredictionBatch":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "datasetVersion": "{{fixture:datasetVersion}}",
                "modelId": "{{fixture:modelId}}",
            },
        }
    if operation_id == "createUserSinglePrediction":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "modelId": "{{fixture:modelId}}",
                "source": {
                    "kind": "dataset",
                    "datasetVersion": "{{fixture:datasetVersion}}",
                    "recordId": "{{fixture:datasetCommitId}}",
                },
            },
        }
    if operation_id == "createProjectTrendView":
        return {
            "pathParams": {"repositoryId": "{{fixture:repositoryId}}"},
            "query": {},
            "json": {
                "sourceSyncId": "{{fixture:syncId}}",
                "start": "2013-11-10",
                "end": "2013-11-14",
            },
        }
    if operation_id == "createProjectDatasetBuild":
        return {
            "pathParams": {"repositoryId": "{{fixture:repositoryId}}"},
            "query": {},
            "json": {"branch": "main", "commitLimit": 1},
        }
    if operation_id == "configureProjectPRTracking":
        return {
            "pathParams": {"repositoryId": "{{fixture:repositoryId}}"},
            "query": {},
            "json": {
                "enabled": True,
                "modelId": "{{fixture:modelId}}",
                "confirmExisting": True,
            },
        }
    if operation_id == "configureRepositoryUpdates":
        return {
            "pathParams": {"repositoryId": "{{fixture:repositoryId}}"},
            "query": {},
            "json": {"enabled": True, "branch": "main", "intervalSeconds": 3600},
        }
    if operation_id == "analyzeRepositoryPullRequests":
        return {
            "pathParams": {"repositoryId": "{{fixture:repositoryId}}"},
            "query": {},
            "json": {
                "modelId": "{{fixture:modelId}}",
                "scope": {"kind": "all"},
            },
        }
    if operation_id == "analyzeRepositoryPullRequest":
        return {
            "pathParams": {"repositoryId": "{{fixture:repositoryId}}", "number": 1},
            "query": {},
            "json": {"modelId": "{{fixture:modelId}}", "retry": False},
        }
    if operation_id == "createPRModelClues":
        return {
            "pathParams": {"snapshotId": "{{fixture:snapshotId}}"},
            "query": {},
            "json": {"modelId": "{{fixture:modelId}}", "retry": False},
        }
    if operation_id == "refreshPublicPR":
        return {
            "pathParams": {"owner": "example", "name": "integration", "number": 1},
            "query": {},
            "json": {"repositoryId": "{{fixture:repositoryId}}"},
        }
    if operation_id == "preparePublicPRSource":
        return {
            "pathParams": {},
            "query": {},
            "json": {"url": "https://github.com/example/integration"},
        }
    if operation_id == "promoteExperimentRuns":
        return {
            "pathParams": {},
            "query": {},
            "json": {"items": [{
                "candidateId": "{{fixture:candidateId}}",
                "expectedManifestSha256": "{{fixture:candidateManifestSha256}}",
            }]},
        }
    if operation_id == "registerExistingModel":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "candidateId": "{{fixture:candidateId}}",
                "expectedManifestSha256": "{{fixture:candidateManifestSha256}}",
            },
        }
    if operation_id == "updateModelPolicy":
        return {
            "pathParams": {"modelId": "{{fixture:modelId}}"},
            "query": {},
            "json": {"enabled": True},
        }
    if operation_id == "updateModelSharing":
        return {
            "pathParams": {"modelId": "{{fixture:modelId}}"},
            "query": {},
            "json": {"shared": True},
        }
    if operation_id == "pruneDatasets":
        return {
            "pathParams": {},
            "query": {},
            "json": {"versions": ["integration-prunable-v1"]},
        }
    if operation_id == "saveUserReviewWork":
        return {
            "pathParams": {},
            "query": {},
            "json": {
                "key": "{{fixture:reviewWorkKey}}",
                "work": "{{fixture:reviewWork}}",
                "force": True,
            },
        }
    if operation_id == "importUserReviewWorks":
        return {
            "pathParams": {},
            "query": {},
            "json": {"works": [{
                "key": "{{fixture:reviewWorkKey}}",
                "work": "{{fixture:reviewWork}}",
            }]},
        }
    if operation_id == "uploadModelEvaluationReport":
        return {
            "pathParams": {"modelId": "{{fixture:researchModelId}}"},
            "query": {},
            "json": {"report": "{{fixture:researchReport}}"},
        }
    if operation_id == "updateModelLifecycle":
        return {
            "pathParams": {"modelId": "{{fixture:researchModelId}}"},
            "query": {},
            "json": {"state": "trial"},
        }
    return None


def operation_inventory(document: dict) -> list[dict]:
    operations = []
    for path, item in document["paths"].items():
        if not isinstance(item, dict):
            continue
        for method in METHODS:
            operation = item.get(method)
            if not isinstance(operation, dict):
                continue
            operation_id = operation.get("operationId")
            if not isinstance(operation_id, str) or not operation_id:
                raise ValueError(f"缺少 operationId：{method.upper()} {path}")
            domain = _risk_domain(path)
            operations.append({
                "operationId": operation_id,
                "method": method.upper(),
                "path": path,
                "role": "admin" if path.startswith("/api/admin") else (
                    "user" if "/user/" in path else "public"
                ),
                "adminAuth": operation_id in ADMIN_AUTH_OPERATION_IDS,
                "riskDomain": domain,
                "riskTier": "high" if domain in HIGH_RISK_DOMAINS else (
                    "medium" if method in {"post", "put", "patch", "delete"} else "low"
                ),
                "operation": operation,
            })
    operations.sort(key=lambda item: (item["path"], item["method"]))
    ids = [item["operationId"] for item in operations]
    if len(ids) != len(set(ids)):
        raise ValueError("OpenAPI operationId 必须唯一")
    return operations


def _risk_domain(path: str) -> str:
    if "explanation" in path:
        return "explanation"
    if any(token in path for token in ("/repository-syncs", "/refresh", "/updates")):
        return "sync-control"
    if any(token in path for token in (
        "/training-tasks", "/training-methods", "/training-experiments",
        "/experiment-runs", "/experiments", "/comparison/thresholds",
    )):
        return "training"
    if any(token in path for token in (
        "/models", "/model-candidates", "/model-cards", "/repository-models", "/model-coverage",
    )):
        return "model-registry"
    if any(token in path for token in (
        "/pull-request", "/pr-tracking", "/pr-snapshots", "/review-sources", "/pr-sources",
    )):
        return "pr-analysis-report"
    if any(token in path for token in ("/datasets", "/feature-schemas", "/dataset-builds")):
        return "dataset-import"
    if path.startswith("/api/admin") or "/user/" in path:
        return "auth-permissions"
    if "/prediction" in path:
        return "prediction"
    if any(token in path for token in ("/trends", "/trend-views", "/trend-groups", "/comparison")):
        return "trend-comparison"
    if "/project-events" in path or "/events" in path:
        return "project-events"
    return "repository-read"


def _quality_report_assertions(
    entry: dict,
    status: int,
    request: dict | None,
) -> list[dict]:
    """质量报告是只读聚合结果：断言报告身份、维度与检查项，以及来源对比。"""
    if 200 <= status < 300:
        assertions = [
            {"kind": "field_equals", "path": "reportId", "value": "dataset-quality-v1"},
            {"kind": "field_equals", "path": "schemaName", "value": "kamei14-git-v1"},
            {"kind": "list_min_length", "path": "dimensions", "minimum": 3},
            {"kind": "list_min_length", "path": "checks", "minimum": 6},
        ]
        path_params = (request or {}).get("pathParams") or {}
        version = next(iter(path_params.values()), None)
        if isinstance(version, str) and version:
            assertions.append({
                "kind": "field_equals", "path": "datasetVersion", "value": version,
            })
        compare_to = ((request or {}).get("query") or {}).get("compareTo")
        if compare_to is not None:
            assertions.extend([
                {"kind": "field_equals", "path": "comparison.available", "value": True},
                {"kind": "field_equals", "path": "comparison.sourceVersion", "value": compare_to},
            ])
        return assertions
    error_codes = {
        ("getUserDatasetQualityReport", 401): "AUTH_REQUIRED",
        ("getUserDatasetQualityReport", 403): "DATASET_FORBIDDEN",
        ("getUserDatasetQualityReport", 404): "NOT_FOUND",
        ("getAdminDatasetQualityReport", 401): "AUTH_REQUIRED",
        ("getAdminDatasetQualityReport", 404): "NOT_FOUND",
        ("getAdminDatasetQualityReport", 422): "INPUT_INVALID",
    }
    code = error_codes.get((entry["operationId"], status))
    return [{"kind": "error_code", "value": code}] if code else []


def _calibration_assertions(
    document: dict,
    entry: dict,
    scenario: str,
    status: int,
    statuses: list[int],
    request: dict | None,
) -> list[dict]:
    """校准写操作断言派生身份、报告与权限/资格错误，而不是只看状态码。"""
    assertions = [{"kind": "status", "expected": status, "statuses": statuses}]
    if 400 <= status < 500:
        assertions.append(
            {"kind": "error_envelope", "codePresent": True, "requestIdMatches": True})
        code = CALIBRATION_ERROR_CODES.get((entry["operationId"], status))
        if code:
            assertions.append({"kind": "error_code", "value": code})
        return assertions
    parent = ((request or {}).get("pathParams") or {}).get("modelId")
    fields = _response_fields(document, entry["operation"], status)
    if not fields:
        fields = ["calibration", "created", "model"]
    assertions.extend([
        {"kind": "schema_fields", "fields": fields},
        {"kind": "field_equals", "path": "model.calibration.parentModelId",
         "value": parent},
        {"kind": "field_equals", "path": "calibration.parentModelId", "value": parent},
        {"kind": "field_equals", "path": "calibration.format",
         "value": "probability-calibration-v1"},
        {"kind": "field_in", "path": "calibration.method",
         "values": ["platt", "isotonic"]},
        {"kind": "list_min_length", "path": "calibration.candidates", "minimum": 2},
        {"kind": "number_range", "path": "calibration.validation.records",
         "minimum": 100},
        {"kind": "number_range", "path": "calibration.test.records", "minimum": 100},
        {"kind": "number_range", "path": "calibration.validation.brier",
         "minimum": 0, "maximum": 1},
        {"kind": "number_range", "path": "calibration.test.before.brier",
         "minimum": 0, "maximum": 1},
        {"kind": "number_range", "path": "calibration.test.after.brier",
         "minimum": 0, "maximum": 1},
        {"kind": "field_equals", "path": "calibration.test.before.status",
         "value": "computed"},
        {"kind": "field_equals", "path": "calibration.test.after.status",
         "value": "computed"},
        {"kind": "field_present", "paths": [
            "model.modelId", "model.runId", "calibration.calibratorSha256",
            "calibration.test.before.logLoss", "calibration.test.after.logLoss",
        ]},
        {"kind": "field_equals", "path": "model.state", "value": "ready"},
        {"kind": "field_equals", "path": "model.isDefault", "value": False},
    ])
    if scenario in {"normal", "business_assertion"}:
        # 私有父模型的派生模型沿用同一所有者，管理员发起时也不改归属。
        assertions.append({
            "kind": "field_equals", "path": "model.ownerUserId",
            "value": "{{fixture:calibrationParentOwner}}",
        })
    if scenario == "normal":
        assertions.insert(0, {"kind": "field_equals", "path": "created", "value": True})
    elif scenario == "business_assertion":
        # normal 已登记同一父模型的派生身份；重试必须返回既有模型而不是再拟合。
        assertions.insert(0, {"kind": "field_equals", "path": "created", "value": False})
    elif scenario == "concurrency_failure":
        # 两个真实并发请求都必须成功，且共享同一持久派生身份。
        assertions.extend([
            {"kind": "parallel_requests", "minimum": 2},
            {"kind": "persistent_identity", "minimum": 2, "paths": [
                "model.modelId", "model.calibration.parentModelId",
                "model.calibration.calibratorSha256", "calibration.parentModelId",
                "calibration.calibratorSha256",
            ]},
            {"kind": "single_persisted_derived_model", "parentModelId": parent},
        ])
    return assertions


def _finite_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def line_ranking_problems(
    payload,
    *,
    snapshot_id: str | None = None,
    sync_id: str | None = None,
    model_id: str | None = None,
    model_sha256: str | None = None,
    added_lines: dict | None = None,
    counts: dict | None = None,
    statuses: dict | None = None,
    min_scored_files: int = 0,
) -> list[str]:
    """独立复核 PR 范围行级排序的母数、跨文件计数、档位与身份。

    这里不调用服务端排序实现，而是按冻结规则从响应自身重算档位、
    并列组与文件计数，避免把同一实现再跑一遍当作业务验证。
    """
    if not isinstance(payload, dict):
        return ["响应不是对象"]
    problems: list[str] = []
    if payload.get("schema") != "pr-line-ranking-v1":
        problems.append("排序 schema 不是 pr-line-ranking-v1")
    if snapshot_id is not None and payload.get("snapshotId") != snapshot_id:
        problems.append("快照身份与请求不一致")
    if sync_id is not None and payload.get("syncId") != sync_id:
        problems.append("运行身份与请求不一致")
    for key in ("baseSha", "headSha"):
        value = payload.get(key)
        if not isinstance(value, str) or len(value) < 7:
            problems.append(f"{key} 不是有效提交")
    model = payload.get("model")
    if not isinstance(model, dict):
        problems.append("缺少模型身份")
    else:
        if model_id is not None and model.get("modelId") != model_id:
            problems.append("模型身份与固定运行不一致")
        if model_sha256 is not None and model.get("sha256") != model_sha256:
            problems.append("模型产物哈希与固定运行不一致")
        for key in ("modelId", "method", "name"):
            if not isinstance(model.get(key), str) or not model[key]:
                problems.append(f"模型缺少 {key}")
        if model.get("releaseState") not in {"trial", "candidate", "released"}:
            problems.append("模型生命周期状态无效")
    if payload.get("rule") != LINE_RANKING_RULE:
        problems.append("排序规则与冻结契约不一致")
    if not isinstance(payload.get("explanation"), dict):
        problems.append("缺少解释元数据")
    input_schema = payload.get("inputSchema")
    if input_schema is not None and not isinstance(input_schema, str):
        problems.append("inputSchema 类型无效")
    lines = payload.get("lines")
    files = payload.get("files")
    population = payload.get("population")
    if (not isinstance(lines, list) or not isinstance(files, list)
            or not isinstance(population, dict)):
        return problems + ["缺少 lines、files 或 population"]
    total = len(lines)
    if total == 0:
        return problems + ["没有可排序的行"]
    for row in lines:
        if not isinstance(row, dict):
            problems.append("排序行不是对象")
            continue
        path, line, score = row.get("path"), row.get("line"), row.get("score")
        if not isinstance(path, str) or not path:
            problems.append("排序行缺少路径")
        if not isinstance(line, int) or isinstance(line, bool) or line < 1:
            problems.append("排序行号无效")
        if not _finite_number(score):
            problems.append("排序行分数不是有限数值")
        if row.get("tier") not in LINE_RANKING_TIERS:
            problems.append("排序行档位无效")
        for key in ("rank", "tieGroupSize"):
            value = row.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                problems.append(f"排序行 {key} 无效")
        if not isinstance(row.get("commitId"), str) or not row["commitId"]:
            problems.append("排序行缺少提交身份")
        if not isinstance(row.get("text"), str):
            problems.append("排序行缺少文本")
    if problems and not all(isinstance(row, dict) for row in lines):
        return problems
    tiers = {
        tier: sum(1 for row in lines if row.get("tier") == tier)
        for tier in LINE_RANKING_TIERS
    }
    if population.get("scoredLines") != total:
        problems.append("PR 总母数与排序行数不一致")
    for tier in LINE_RANKING_TIERS:
        if population.get(tier) != tiers[tier]:
            problems.append(f"档位计数与排序行不一致：{tier}")
    all_tied = total > 1 and len({row.get("score") for row in lines}) == 1
    if population.get("allTied") is not all_tied:
        problems.append("并列标记与分数分布不一致")
    try:
        ordered = sorted(
            lines, key=lambda row: (-row["score"], row["path"], row["line"]),
        )
    except (KeyError, TypeError):
        ordered = None
        problems.append("排序行缺少可排序字段")
    if ordered is not None and ordered != lines:
        problems.append("行未按分数降序、路径与行号升序排列")
    index = 0
    while index < total:
        end = index + 1
        while (
            end < total
            and isinstance(lines[end], dict)
            and lines[end].get("score") == lines[index].get("score")
        ):
            end += 1
        if (end - 1) * 10 < total:
            tier = "top"
        elif (end - 1) * 10 < 3 * total:
            tier = "elevated"
        else:
            tier = "baseline"
        for row in lines[index:end]:
            if not isinstance(row, dict):
                continue
            if row.get("tier") != tier:
                problems.append(
                    f"{row.get('path')}:{row.get('line')} 档位不符合 PR 总分母规则")
            if row.get("rank") != index + 1:
                problems.append(
                    f"{row.get('path')}:{row.get('line')} 排名不是连续序号")
            if row.get("tieGroupSize") != end - index:
                problems.append(
                    f"{row.get('path')}:{row.get('line')} 并列组大小不一致")
        index = end
    by_path: dict[str, dict] = {}
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
            problems.append("files 条目缺少路径")
            continue
        path = item["path"]
        if path in by_path:
            problems.append(f"重复文件：{path}")
        by_path[path] = item
        for key in ("reasonCodes", "scoredLines", "unscoredLines", "unmappedLines"):
            if key not in item:
                problems.append(f"{path} 缺少 {key}")
        if not isinstance(item.get("reasonCodes"), list):
            problems.append(f"{path} reasonCodes 不是数组")
        for key in ("scoredLines", "unscoredLines", "unmappedLines"):
            value = item.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                problems.append(f"{path} {key} 无效")
        if not isinstance(item.get("patchComplete"), bool):
            problems.append(f"{path} patchComplete 不是布尔值")
    line_counts = Counter(
        row.get("path") for row in lines if isinstance(row, dict)
    )
    if set(line_counts) - set(by_path):
        problems.append("排序行引用了未列出的文件")
    for path, item in by_path.items():
        scored = item.get("scoredLines")
        if scored != line_counts.get(path, 0):
            problems.append(f"{path} 文件计数与排序行不一致")
        if isinstance(scored, int) and scored > 0:
            if item.get("status") != "scored":
                problems.append(f"{path} 有已排序行但状态不是 scored")
            if item.get("patchComplete") is not True:
                problems.append(f"{path} 有已排序行但 patch 不完整")
    file_total = sum(
        item.get("scoredLines", 0) for item in by_path.values()
        if isinstance(item.get("scoredLines"), int)
    )
    if file_total != total:
        problems.append("跨文件计数之和与 PR 总母数不一致")
    scored_files = [
        path for path, item in by_path.items()
        if isinstance(item.get("scoredLines"), int) and item["scoredLines"] > 0
    ]
    if len(scored_files) < min_scored_files:
        problems.append("参与排序的文件数少于固定补丁要求")
    if added_lines is not None:
        if not isinstance(added_lines, dict):
            problems.append("预期新增行映射无效")
        else:
            expected: dict[str, set[int]] = {}
            for path, rows in added_lines.items():
                if not isinstance(path, str) or not isinstance(rows, list):
                    problems.append("预期新增行映射条目无效")
                    continue
                expected[path] = {
                    number for number in rows
                    if isinstance(number, int) and not isinstance(number, bool)
                }
            for row in lines:
                if not isinstance(row, dict):
                    continue
                if row.get("line") not in expected.get(row.get("path"), set()):
                    problems.append(
                        f"{row.get('path')}:{row.get('line')} 不在固定 patch 的新增行内")
    if counts is not None:
        if not isinstance(counts, dict):
            problems.append("预期文件计数无效")
        else:
            for path, value in counts.items():
                item = by_path.get(path)
                if item is None:
                    problems.append(f"缺少文件计数：{path}")
                elif item.get("scoredLines") != value:
                    problems.append(f"{path} 文件计数与固定证据不一致")
    if statuses is not None:
        if not isinstance(statuses, dict):
            problems.append("预期文件状态无效")
        else:
            for path, value in statuses.items():
                item = by_path.get(path)
                if item is None:
                    problems.append(f"缺少文件状态：{path}")
                elif item.get("status") != value:
                    problems.append(f"{path} 文件状态与固定证据不一致")
    unique: list[str] = []
    for problem in problems:
        if problem not in unique:
            unique.append(problem)
    return unique


def _line_ranking_assertions(
    entry: dict,
    scenario: str,
    status: int,
    statuses: list[int],
    request: dict | None,
) -> list[dict]:
    """行级排序只读固定证据：成功断言身份、母数与分档，错误断言业务代码。"""
    assertions = [{"kind": "status", "expected": status, "statuses": statuses}]
    if 400 <= status < 500:
        assertions.append(
            {"kind": "error_envelope", "codePresent": True, "requestIdMatches": True})
        codes = {
            "missing_required": "INPUT_INVALID",
            "invalid_input": "NOT_FOUND",
            "boundary": "LINE_RANKING_UNAVAILABLE",
        }
        code = codes.get(scenario)
        if code:
            assertions.append({"kind": "error_code", "value": code})
        return assertions
    snapshot_id = ((request or {}).get("pathParams") or {}).get("snapshotId")
    sync_id = ((request or {}).get("query") or {}).get("syncId")
    if snapshot_id:
        assertions.append(
            {"kind": "field_equals", "path": "snapshotId", "value": snapshot_id})
    if sync_id:
        assertions.append({"kind": "field_equals", "path": "syncId", "value": sync_id})
    prefix = "lineRankingBoundary" if scenario == "business_assertion" else "lineRanking"

    def fixture(name: str) -> str:
        return "{{fixture:" + prefix + name + "}}"

    assertions.extend([
        {"kind": "field_equals", "path": "schema", "value": "pr-line-ranking-v1"},
        {"kind": "field_equals", "path": "baseSha", "value": fixture("BaseSha")},
        {"kind": "field_equals", "path": "headSha", "value": fixture("HeadSha")},
        {"kind": "field_equals", "path": "model.modelId", "value": fixture("ModelId")},
        {"kind": "field_equals", "path": "model.method", "value": fixture("ModelMethod")},
        {"kind": "field_equals", "path": "model.sha256", "value": fixture("ModelSha256")},
        {"kind": "field_equals", "path": "model.releaseState", "value": "trial"},
        {"kind": "field_present", "paths": ["model.name", "rule.order"]},
        {"kind": "field_equals", "path": "rule.id", "value": "pr-line-tier-v1"},
        {"kind": "field_equals", "path": "rule.population",
         "value": "fixed-patch-head-added-lines"},
        {"kind": "field_equals", "path": "rule.topPercent", "value": 10},
        {"kind": "field_equals", "path": "rule.elevatedPercent", "value": 30},
        {"kind": "field_equals", "path": "rule.ties",
         "value": "same-score-lowest-qualifying-tier"},
        {"kind": "field_equals", "path": "population", "value": fixture("Population")},
        {"kind": "list_min_length", "path": "lines", "minimum": 2},
        {"kind": "list_min_length", "path": "files", "minimum": 2},
        {"kind": "line_ranking_contract", "snapshotId": snapshot_id,
         "syncId": sync_id, "modelId": fixture("ModelId"),
         "modelSha256": fixture("ModelSha256"),
         "addedLines": fixture("AddedLines"), "counts": fixture("Counts"),
         "statuses": fixture("Statuses"),
         "minScoredFiles": 1 if scenario == "business_assertion" else 2},
    ])
    if scenario == "concurrency_failure":
        assertions.extend([
            {"kind": "parallel_requests", "minimum": 2},
            {"kind": "no_side_effect", "forReadOnly": True},
        ])
    return assertions


_UNSET = object()


def _review_number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        return None
    return int(value) if float(value).is_integer() else float(value)


def _review_same_number(left, right) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return False
    if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
        return left == right
    return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)


def _review_suggestion_item_problems(item, payload, explanation) -> list[str]:
    problems = []
    if not isinstance(item, dict):
        return ["建议条目不是对象"]
    if set(item) != REVIEW_SUGGESTION_ITEM_FIELDS:
        problems.append("建议字段集合与契约不一致")
    source = item.get("source")
    if source not in {"rule", "template", "llm"}:
        problems.append("建议来源无效")
    feature = item.get("feature")
    if not isinstance(feature, str) or not feature:
        problems.append("建议缺少特征")
        feature = None
    if feature is not None and feature not in REVIEW_SUGGESTION_KAMEI_FEATURES:
        problems.append("建议特征不是 Kamei 字段")
    if not isinstance(item.get("featureLabel"), str) or not item["featureLabel"]:
        problems.append("建议缺少特征标签")
    for key in ("suggestionId", "title", "rationale"):
        if not isinstance(item.get(key), str) or not item[key]:
            problems.append(f"建议缺少 {key}")
    if item.get("templateVersion") != REVIEW_SUGGESTION_TEMPLATE_VERSION:
        problems.append("建议模板版本与契约不一致")
    if item.get("templateVersion") != payload.get("templateVersion"):
        problems.append("建议模板版本与响应不一致")
    delta = item.get("delta")
    if not _finite_number(delta) or delta == 0:
        problems.append("建议贡献不是非零有限数值")
        delta = None
    direction = item.get("direction")
    if direction not in {"increases", "decreases"}:
        problems.append("建议贡献方向无效")
    elif delta is not None and (delta > 0) != (direction == "increases"):
        problems.append("建议贡献方向与符号不一致")
    for key in ("value", "baseline"):
        value = item.get(key)
        if not _finite_number(value):
            problems.append(f"建议 {key} 不是有限数值")
    if feature is not None and isinstance(item.get("suggestionId"), str):
        if item["suggestionId"] != f"commit-template-{feature}-v1":
            problems.append("建议标识与特征不一致")
    if isinstance(explanation, dict) and explanation.get("method") is not None:
        if item.get("explanationMethod") != explanation.get("method"):
            problems.append("建议解释方法与响应不一致")
    rationale = item.get("rationale")
    if isinstance(rationale, str) and feature is not None:
        label = item.get("featureLabel")
        if isinstance(label, str) and label not in rationale:
            problems.append("建议理由缺少特征标签")
        if f"（{feature}）" not in rationale:
            problems.append("建议理由缺少特征标识")
        value = item.get("value")
        baseline = item.get("baseline")
        if delta is not None:
            contribution = (
                f"{delta:+.3f}" if abs(delta) >= 0.001 else f"{delta:+.3g}"
            )
            if f"贡献 {contribution}" not in rationale:
                problems.append("建议理由缺少贡献数值或方向")
        if _finite_number(value) and f"本次值 {value:.6g}" not in rationale:
            problems.append("建议理由缺少本次值")
        if _finite_number(baseline) and f"基线 {baseline:.6g}" not in rationale:
            problems.append("建议理由缺少基线")
    return problems


def _review_defect_types_problems(value, payload_path, expected) -> list[str]:
    problems = []
    if not isinstance(value, dict):
        return ["缺少缺陷类型对象"]
    if set(value) != REVIEW_SUGGESTION_DEFECT_TYPES_FIELDS:
        problems.append("缺陷类型字段集合与契约不一致")
    status = value.get("status")
    if status not in {"available", "no-evidence", "no-type-info", "file-not-covered"}:
        problems.append("缺陷类型状态无效")
    scope = value.get("scope")
    if scope not in {"file", "commit"}:
        problems.append("缺陷类型范围无效")
    expected_scope = "file" if payload_path is not None else "commit"
    if scope != expected_scope:
        problems.append("缺陷类型范围与 path 不一致")
    if value.get("path") != payload_path:
        problems.append("缺陷类型路径与响应不一致")
    evidence_count = value.get("evidenceCount")
    if (
        not isinstance(evidence_count, int)
        or isinstance(evidence_count, bool)
        or evidence_count < 0
    ):
        problems.append("缺陷类型证据数无效")
        evidence_count = None
    types = value.get("types")
    if not isinstance(types, list):
        problems.append("缺陷类型列表无效")
        types = None
    if status == "available":
        if not types:
            problems.append("缺陷类型可用但没有类型")
    elif types:
        problems.append("缺陷类型不可用但存在类型")
    total = 0
    if types is not None:
        for item in types:
            if not isinstance(item, dict):
                problems.append("缺陷类型条目不是对象")
                continue
            if set(item) != REVIEW_SUGGESTION_DEFECT_TYPE_FIELDS:
                problems.append("缺陷类型字段集合与契约不一致")
            if not isinstance(item.get("type"), str) or not item["type"]:
                problems.append("缺陷类型缺少标识")
            if not isinstance(item.get("label"), str) or not item["label"]:
                problems.append("缺陷类型缺少标签")
            count = item.get("count")
            if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                problems.append("缺陷类型计数无效")
            else:
                total += count
            if item.get("confidence") not in REVIEW_SUGGESTION_CONFIDENCE:
                problems.append("缺陷类型置信度无效")
            if not isinstance(item.get("confidenceLabel"), str) or not item["confidenceLabel"]:
                problems.append("缺陷类型缺少置信度标签")
            fixes = item.get("fixCommits")
            if not isinstance(fixes, list) or any(
                not isinstance(fix, str) or not fix for fix in fixes
            ):
                problems.append("缺陷类型修复提交无效")
    if evidence_count is not None and total > evidence_count:
        problems.append("缺陷类型计数超过证据数")
    if expected is not _UNSET and value != expected:
        problems.append("缺陷类型与固定证据不一致")
    return problems


def review_suggestion_problems(
    payload,
    *,
    repository_id=_UNSET,
    view_sync_id=_UNSET,
    commit_id=_UNSET,
    path=_UNSET,
    explanation_status=_UNSET,
    explanation_method=_UNSET,
    explanation_unit=_UNSET,
    explanation_reason_code=_UNSET,
    suggestion=_UNSET,
    defect_types=_UNSET,
) -> list[str]:
    """独立复核提交级建议响应：身份、解释来源、贡献方向、来源边界与缺陷类型。

    这里不调用服务端模板实现，而是按冻结契约从响应自身校验字段、
    符号与文件范围，避免把同一实现再跑一遍当作业务验证。
    """
    if not isinstance(payload, dict):
        return ["响应不是对象"]
    problems: list[str] = []
    if set(payload) != REVIEW_SUGGESTION_TOP_LEVEL_FIELDS:
        problems.append("响应字段集合与契约不一致")
    for label, expected, key in (
        ("仓库", repository_id, "repositoryId"),
        ("分析", view_sync_id, "viewSyncId"),
        ("提交", commit_id, "commitId"),
    ):
        if expected is not _UNSET and payload.get(key) != expected:
            problems.append(f"{label}身份与请求不一致")
    if path is not _UNSET and payload.get("path") != path:
        problems.append("path 与请求不一致")
    if payload.get("path") is not None and not isinstance(payload.get("path"), str):
        problems.append("path 类型无效")
    if payload.get("templateVersion") != REVIEW_SUGGESTION_TEMPLATE_VERSION:
        problems.append("模板版本与契约不一致")
    if payload.get("suggestionSources") != REVIEW_SUGGESTION_SOURCES:
        problems.append("建议来源边界与契约不一致")
    explanation = payload.get("explanation")
    if not isinstance(explanation, dict):
        return problems + ["缺少解释来源"]
    if set(explanation) != REVIEW_SUGGESTION_EXPLANATION_FIELDS:
        problems.append("解释字段集合与契约不一致")
    status = explanation.get("status")
    if status not in {"supported", "not-generated", "not-supported"}:
        problems.append("解释状态无效")
    method = explanation.get("method")
    unit = explanation.get("unit")
    generated_at = explanation.get("generatedAt")
    reason_code = explanation.get("reasonCode")
    reason = explanation.get("reason")
    if method is not None and (not isinstance(method, str) or not method):
        problems.append("解释方法无效")
    if unit is not None and unit not in REVIEW_SUGGESTION_UNITS:
        problems.append("解释单位无效")
    if generated_at is not None and (
        not isinstance(generated_at, str) or not generated_at
    ):
        problems.append("解释生成时间无效")
    if (reason_code is None) != (reason is None):
        problems.append("解释原因码与原因不成对")
    if status == "supported":
        if not isinstance(method, str) or not method:
            problems.append("可用解释缺少方法")
        if unit is None:
            problems.append("可用解释缺少单位")
        if not isinstance(generated_at, str) or not generated_at:
            problems.append("可用解释缺少生成时间")
        if reason_code is not None or reason is not None:
            problems.append("可用解释不应带失败原因")
    elif status in {"not-generated", "not-supported"}:
        if unit is not None or generated_at is not None:
            problems.append("不可用解释不应带单位或生成时间")
        if not isinstance(reason_code, str) or not reason_code:
            problems.append("不可用解释缺少原因码")
        if not isinstance(reason, str) or not reason:
            problems.append("不可用解释缺少原因")
    if explanation_status is not _UNSET and status != explanation_status:
        problems.append("解释状态与固定证据不一致")
    if explanation_method is not _UNSET and method != explanation_method:
        problems.append("解释方法与固定证据不一致")
    if explanation_unit is not _UNSET and unit != explanation_unit:
        problems.append("解释单位与固定证据不一致")
    if (
        explanation_reason_code is not _UNSET
        and reason_code != explanation_reason_code
    ):
        problems.append("解释原因码与固定证据不一致")
    suggestions = payload.get("suggestions")
    if not isinstance(suggestions, list):
        problems.append("建议列表无效")
        suggestions = None
    elif len(suggestions) > 1:
        problems.append("建议数量超过契约上限")
    elif suggestions and status != "supported":
        problems.append("解释不可用却存在建议")
    if suggestions is not None:
        for item in suggestions:
            problems.extend(_review_suggestion_item_problems(item, payload, explanation))
    if suggestion is not _UNSET and suggestions is not None:
        if suggestion is None:
            if suggestions:
                problems.append("固定证据预期没有建议")
        elif len(suggestions) != 1:
            problems.append("固定证据预期一条建议")
        else:
            item = suggestions[0]
            for key, expected in suggestion.items():
                if key not in item:
                    problems.append(f"建议缺少固定字段：{key}")
                elif key in {"value", "baseline"}:
                    if not _review_same_number(item.get(key), expected):
                        problems.append(f"建议 {key} 与固定证据不一致")
                elif key == "delta":
                    if not _review_same_number(item.get(key), expected):
                        problems.append("建议贡献与固定解释不一致")
                elif item.get(key) != expected:
                    problems.append(f"建议 {key} 与固定证据不一致")
    problems.extend(
        _review_defect_types_problems(
            payload.get("defectTypes"), payload.get("path"), defect_types,
        )
    )
    limitations = payload.get("limitations")
    if not isinstance(limitations, list) or not limitations or any(
        not isinstance(item, str) or not item for item in limitations
    ):
        problems.append("来源限制说明缺失")
    else:
        text = "\n".join(limitations)
        if "模板" not in text or "SZZ" not in text:
            problems.append("来源限制未说明模板或 SZZ 边界")
    unique: list[str] = []
    for problem in problems:
        if problem not in unique:
            unique.append(problem)
    return unique


def _review_suggestion_assertions(
    entry: dict,
    scenario: str,
    status: int,
    statuses: list[int],
    request: dict | None,
) -> list[dict]:
    """审查建议六场景：成功断言已保存解释与模板来源，错误断言业务代码。"""
    assertions = [{"kind": "status", "expected": status, "statuses": statuses}]
    if 400 <= status < 500:
        assertions.append(
            {"kind": "error_envelope", "codePresent": True, "requestIdMatches": True})
        code = {
            "missing_required": "INPUT_INVALID",
            "invalid_input": "EXPLANATION_METHOD_UNKNOWN",
        }.get(scenario)
        if code:
            assertions.append({"kind": "error_code", "value": code})
        return assertions
    path_params = (request or {}).get("pathParams") or {}
    query = (request or {}).get("query") or {}
    if scenario == "business_assertion":
        expectation = {
            "explanationStatus": "supported",
            "explanationMethod": "{{fixture:reviewSuggestionMethod}}",
            "explanationUnit": "logit",
            "explanationReasonCode": None,
            "suggestion": "{{fixture:reviewSuggestionExpected}}",
            "defectTypes": "{{fixture:reviewSuggestionDefectTypes}}",
        }
    elif scenario == "boundary":
        expectation = {
            "explanationStatus": "not-generated",
            "explanationMethod": None,
            "explanationUnit": None,
            "explanationReasonCode": "EXPLANATION_NOT_GENERATED",
            "suggestion": None,
            "defectTypes": "{{fixture:reviewCoreDefectTypes}}",
        }
    else:
        expectation = {
            "explanationStatus": "supported",
            "explanationMethod": "{{fixture:reviewCoreMethod}}",
            "explanationUnit": "{{fixture:reviewCoreUnit}}",
            "explanationReasonCode": None,
            "suggestion": "{{fixture:reviewCoreSuggestion}}",
            "defectTypes": "{{fixture:reviewCoreDefectTypes}}",
        }
    assertions.append({
        "kind": "review_suggestion_contract",
        "repositoryId": path_params.get("repositoryId"),
        "viewSyncId": query.get("viewSyncId"),
        "commitId": path_params.get("commitId"),
        "path": query.get("path"),
        **expectation,
    })
    if scenario == "concurrency_failure":
        assertions.extend([
            {"kind": "parallel_requests", "minimum": 2},
            {"kind": "no_side_effect", "forReadOnly": True,
             "tables": sorted(SIDE_EFFECT_TABLES)},
        ])
    return assertions


def same_review_reads(
    hashes: list,
    before: dict | None,
    after: dict | None,
    expected_tables: frozenset[str] = SIDE_EFFECT_TABLES,
) -> bool:
    """两次读取正文相同，且核对表恰为操作固定预期集合、行数不变。"""
    expected = set(expected_tables)
    return bool(
        len(hashes) == 2 and hashes[0] and hashes[0] == hashes[1]
        and before and after
        and set(before) == expected and set(after) == expected
        and before == after
    )


def table_counts(storage, tables: list[str]) -> dict[str, int]:
    """读取只读案例前后的持久化行数，用于核对读取接口没有副作用。"""
    allowed = SIDE_EFFECT_TABLES | AI_REVIEW_TABLES
    unsupported = [name for name in tables if name not in allowed]
    if unsupported:
        raise ValueError(f"未登记的副作用核对表：{unsupported}")
    if storage is None:
        return {}
    counts = {}
    with storage.connection() as db:
        for name in tables:
            counts[name] = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    return counts


def _deepseek_assertions(entry: dict, scenario: str, status: int,
                         statuses: list[int], request: dict | None) -> list[dict]:
    """用户密钥与 AI 建议六场景：成功断言脱敏/持久化，错误断言业务代码。"""
    operation_id = entry["operationId"]
    assertions = [{"kind": "status", "expected": status, "statuses": statuses}]
    if 400 <= status < 500:
        assertions.append(
            {"kind": "error_envelope", "codePresent": True, "requestIdMatches": True})
        codes = {
            (DEEPSEEK_SETTINGS_OPERATION_ID, "missing_required"): "AUTH_REQUIRED",
            (DEEPSEEK_SETTINGS_OPERATION_ID, "invalid_input"): "NOT_FOUND",
            (DEEPSEEK_SAVE_OPERATION_ID, "missing_required"): "AUTH_REQUIRED",
            (DEEPSEEK_SAVE_OPERATION_ID, "invalid_input"): "INPUT_INVALID",
            (DEEPSEEK_SAVE_OPERATION_ID, "boundary"): "INPUT_INVALID",
            (DEEPSEEK_DELETE_OPERATION_ID, "missing_required"): "AUTH_REQUIRED",
            (DEEPSEEK_DELETE_OPERATION_ID, "invalid_input"): "AUTH_REQUIRED",
            (DEEPSEEK_TEST_OPERATION_ID, "missing_required"): "AUTH_REQUIRED",
            (DEEPSEEK_TEST_OPERATION_ID, "invalid_input"): "INPUT_INVALID",
            (AI_REVIEW_CREATE_OPERATION_ID, "missing_required"): "INPUT_INVALID",
            (AI_REVIEW_CREATE_OPERATION_ID, "invalid_input"): "INPUT_INVALID",
            (AI_REVIEW_CREATE_OPERATION_ID, "boundary"): "AI_PUBLIC_REPOSITORY_REQUIRED",
            (AI_REVIEW_LIST_OPERATION_ID, "missing_required"): "INPUT_INVALID",
            (AI_REVIEW_LIST_OPERATION_ID, "invalid_input"): "NOT_FOUND",
        }
        code = codes.get((operation_id, scenario))
        if code:
            assertions.append({"kind": "error_code", "value": code})
        return assertions
    if operation_id == DEEPSEEK_SETTINGS_OPERATION_ID:
        if scenario in {"normal", "business_assertion"}:
            assertions.append({
                "kind": "deepseek_settings_contract", "configured": True,
                "maskedSuffix": "{{fixture:aiTestKeyLast4}}",
                "model": "deepseek-chat",
            })
        if scenario == "boundary":
            assertions.append({
                "kind": "deepseek_availability_contract", "state": "private",
                "eligible": False, "reasonCode": "AI_PUBLIC_REPOSITORY_REQUIRED",
            })
        if scenario == "business_assertion":
            assertions.append({
                "kind": "deepseek_availability_contract", "state": "public",
                "eligible": True, "reasonCode": None,
            })
    elif operation_id == DEEPSEEK_SAVE_OPERATION_ID:
        if scenario in {"normal", "business_assertion", "concurrency_failure"}:
            assertions.append({
                "kind": "deepseek_settings_contract", "configured": True,
                "maskedSuffix": "{{fixture:aiTestKeyLast4}}",
                "model": "deepseek-chat",
            })
        if scenario == "business_assertion":
            assertions.append({"kind": "deepseek_key_persisted",
                               "key": "{{fixture:aiTestKey}}"})
        if scenario == "concurrency_failure":
            assertions.append({"kind": "deepseek_key_single_row",
                               "key": "{{fixture:aiTestKey}}"})
    elif operation_id == DEEPSEEK_DELETE_OPERATION_ID:
        assertions.append({"kind": "deepseek_key_deleted"})
        if scenario == "business_assertion":
            assertions[-1]["requireSuggestions"] = True
    elif operation_id == DEEPSEEK_TEST_OPERATION_ID:
        assertions.append({
            "kind": "deepseek_test_contract",
            "status": "rate-limited" if scenario == "boundary" else "available",
            "model": "deepseek-chat",
        })
        if scenario == "business_assertion":
            assertions.append({"kind": "deepseek_test_persisted"})
    elif operation_id == AI_REVIEW_CREATE_OPERATION_ID:
        if scenario == "normal":
            assertions.append({
                "kind": "ai_review_contract", "status": "running",
                "path": "{{fixture:aiPath}}", "startLine": 4, "endLine": 4,
                "templateVersion": AI_REVIEW_TEMPLATE_VERSION,
                "suggestions": False,
            })
        if scenario == "business_assertion":
            assertions.append({
                "kind": "ai_review_completed", "line": 4, "droppedCount": 1,
                "snapshotId": "{{fixture:aiPublicSnapshotId}}",
                "path": "{{fixture:aiPath}}",
            })
        if scenario == "concurrency_failure":
            assertions.append({"kind": "ai_review_single_request"})
    elif operation_id == AI_REVIEW_LIST_OPERATION_ID:
        minimum = 0 if scenario == "boundary" else 1
        assertions.append({
            "kind": "ai_review_list_contract", "minimum": minimum,
            "snapshotId": "{{fixture:aiPublicSnapshotId}}",
            "path": None if scenario == "boundary" else "{{fixture:aiPath}}",
        })
    assertions.append({"kind": "no_plaintext_key", "value": "{{fixture:aiTestKey}}"})
    if scenario == "concurrency_failure":
        assertions.append({"kind": "parallel_requests", "minimum": 2})
        if operation_id in {DEEPSEEK_SETTINGS_OPERATION_ID, AI_REVIEW_LIST_OPERATION_ID}:
            assertions.append({
                "kind": "no_side_effect", "forReadOnly": True,
                "tables": sorted(AI_REVIEW_TABLES),
            })
    return assertions


def _assertions_for(
    document: dict,
    entry: dict,
    scenario: str,
    status: int,
    statuses: list[int],
    request: dict | None = None,
) -> list[dict]:
    operation = entry["operation"]
    if entry["operationId"] in DEEPSEEK_OPERATION_IDS or entry["operationId"] in AI_REVIEW_OPERATION_IDS:
        return _deepseek_assertions(entry, scenario, status, statuses, request)
    if entry["operationId"] in CALIBRATION_OPERATION_IDS:
        return _calibration_assertions(
            document, entry, scenario, status, statuses, request)
    if entry["operationId"] == LINE_RANKING_OPERATION_ID:
        return _line_ranking_assertions(entry, scenario, status, statuses, request)
    if entry["operationId"] == REVIEW_SUGGESTION_OPERATION_ID:
        return _review_suggestion_assertions(
            entry, scenario, status, statuses, request)
    assertions = [{"kind": "status", "expected": status, "statuses": statuses}]
    if 400 <= status < 500:
        assertions.append({"kind": "error_envelope", "codePresent": True, "requestIdMatches": True})
    else:
        fields = _response_fields(document, operation, status)
        if fields:
            assertions.append({"kind": "schema_fields", "fields": fields})
        if (
            scenario in {"business_assertion", "concurrency_failure"}
            and "{" in entry["path"]
            and 200 <= status < 300
            and entry["operationId"] not in {
                "countRepositoryPullRequests",
                "exportUserPredictionBatch",
                "registerUserTrainingExperimentTask",
            }
        ):
            assertions.append({"kind": "business_identity", "source": "request"})
    if entry["operationId"] in QUALITY_REPORT_OPERATION_IDS:
        assertions.extend(_quality_report_assertions(entry, status, request))
    if (
        entry["operationId"] == "exportUserPredictionBatch"
        and scenario in {"business_assertion", "concurrency_failure"}
    ):
        assertions.append({"kind": "content_type", "prefix": "text/csv"})
    response_identities = {
        "preparePublicPRSource": ["repositoryId"],
        "refreshPublicPR": ["snapshot.snapshotId", "snapshotId"],
        "refreshRepositoryPullRequests": ["repositoryId"],
        "registerUserTrainingExperimentTask": ["modelId", "runId"],
    }
    if (
        scenario == "business_assertion"
        and entry["operationId"] in response_identities
    ):
        assertions.append({
            "kind": "response_identity",
            "paths": response_identities[entry["operationId"]],
        })
    if entry["operationId"] == "countRepositoryPullRequests" and scenario == "business_assertion":
        assertions.append({"kind": "nonnegative_number", "field": "count"})
    if (
        scenario == "business_assertion"
        and entry["method"] in {"POST", "PUT", "PATCH", "DELETE"}
        and entry["operationId"] not in {
            "adminLogout",
            "preparePublicPRSource",
            "refreshPublicPR",
            "refreshRepositoryPullRequests",
        }
    ):
        assertions.append({"kind": "state_transition", "mustBePersisted": True})
    if entry["operationId"] == "adminLogout" and scenario == "business_assertion":
        assertions.append({"kind": "session_invalidated", "path": "/api/admin/session"})
    if scenario == "concurrency_failure":
        assertions.extend([
            {"kind": "parallel_requests", "minimum": 2},
            {"kind": "no_side_effect", "forReadOnly": True},
        ])
    return assertions


def build_case_skeleton(document: dict, source_path: Path = DEFAULT_OPENAPI) -> dict:
    cases = []
    for entry in operation_inventory(document):
        operation = entry["operation"]
        for scenario in SCENARIOS:
            request = _scenario_request(document, entry, scenario)
            normal_request = _scenario_request(document, entry, "normal")
            normal_has_input = (
                _has_request_input(normal_request)
                or entry["operationId"] in {
                    "importDataset",
                    "createUserUnlabeledPrediction",
                }
            )
            auth = _auth_requirements(operation)
            auth_boundary = (
                scenario in {"missing_required", "invalid_input"}
                and (
                    not normal_has_input
                    or (
                        scenario == "missing_required"
                        and entry["operationId"] in AUTH_ONLY_MISSING_OPERATION_IDS
                    )
                )
                and (auth["admin"] or auth["user"])
                and entry["operationId"] not in ADMIN_AUTH_OPERATION_IDS
            )
            if auth_boundary:
                statuses = [401]
            elif (
                scenario in {"missing_required", "invalid_input"}
                and not normal_has_input
            ):
                statuses = sorted(
                    int(code) for code in (operation.get("responses") or {})
                    if str(code).isdigit() and 200 <= int(code) < 300
                )
            elif scenario in {"missing_required", "invalid_input"}:
                candidates = [400, 422]
                if request.get("pathParams"):
                    candidates = [404, 409, 400, 422, 502]
                statuses = _response_statuses(operation, candidates)
            else:
                changed = scenario == "boundary" and request != normal_request
                statuses = (
                    _response_statuses(operation, [400, 404, 422])
                    if changed
                    else sorted(
                        int(code) for code in (operation.get("responses") or {})
                        if str(code).isdigit() and 200 <= int(code) < 300
                    )
                )
            if entry["operationId"] == "importDataset" and scenario in {
                "missing_required", "invalid_input", "boundary",
            }:
                statuses = _response_statuses(operation, [422])
                status = 422
            if entry["operationId"] == "compareRuns" and scenario == "boundary":
                statuses = _response_statuses(operation, [422])
                status = 422
            if entry["operationId"] == "adminLogin" and scenario in {
                "missing_required", "invalid_input", "boundary",
            }:
                statuses = _response_statuses(operation, [401])
            if entry["operationId"] == "adminSetup" and scenario == "concurrency_failure":
                statuses = _response_statuses(operation, [201, 409])
            if (
                entry["operationId"] == "createProjectDatasetBuild"
                and scenario == "boundary"
            ):
                statuses = sorted(
                    int(code) for code in (operation.get("responses") or {})
                    if str(code).isdigit() and 200 <= int(code) < 300
                )
            if (
                entry["operationId"] in {
                    "retryTrainingTask",
                    "retryProjectDatasetBuild",
                }
                and scenario == "concurrency_failure"
            ):
                statuses = _response_statuses(operation, [200, 202])
            if entry["operationId"] == "getUserDatasetQualityReport":
                # 本人/显式共享版本可读；跨账户版本按权限拒绝；未知版本不存在。
                quality_statuses = {
                    "missing_required": [401],
                    "invalid_input": [404],
                    "boundary": [200],
                    "business_assertion": [403],
                }
                if scenario in quality_statuses:
                    statuses = _response_statuses(
                        operation, quality_statuses[scenario],
                    )
            if entry["operationId"] == "getAdminDatasetQualityReport":
                # 管理认证、未知版本、compareTo 自比对与同规范来源对比。
                quality_statuses = {
                    "missing_required": [401],
                    "invalid_input": [404],
                    "boundary": [422],
                    "business_assertion": [200],
                }
                if scenario in quality_statuses:
                    statuses = _response_statuses(
                        operation, quality_statuses[scenario],
                    )
            if entry["operationId"] in CALIBRATION_OPERATION_IDS:
                # 每个场景使用独立父模型：成功创建、幂等重试与并发创建互不借用状态。
                calibration_statuses = {
                    "calibrateModel": {
                        "normal": [201],
                        "missing_required": [401],
                        "invalid_input": [404],
                        "boundary": [422],
                        "business_assertion": [200],
                        "concurrency_failure": [200, 201],
                    },
                    "calibrateUserModel": {
                        "normal": [201],
                        "missing_required": [401],
                        "invalid_input": [404],
                        "boundary": [403],
                        "business_assertion": [200],
                        "concurrency_failure": [200, 201],
                    },
                }
                statuses = _response_statuses(
                    operation,
                    calibration_statuses[entry["operationId"]][scenario],
                )
            if entry["operationId"] == LINE_RANKING_OPERATION_ID:
                # 成功读取两文件固定运行；缺失参数、未知运行、没有行级结果
                # 与文件排除边界分别使用独立夹具，错误码由契约固定。
                line_ranking_statuses = {
                    "normal": [200],
                    "missing_required": [422],
                    "invalid_input": [404],
                    "boundary": [409],
                    "business_assertion": [200],
                    "concurrency_failure": [200],
                }
                statuses = _response_statuses(
                    operation, line_ranking_statuses[scenario],
                )
            if entry["operationId"] == REVIEW_SUGGESTION_OPERATION_ID:
                # 成功读取已保存解释；缺少 viewSyncId 与未注册方法都是 422，
                # 没有已保存解释的固定提交仍返回 200 的明确降级结果。
                review_suggestion_statuses = {
                    "normal": [200],
                    "missing_required": [422],
                    "invalid_input": [422],
                    "boundary": [200],
                    "business_assertion": [200],
                    "concurrency_failure": [200],
                }
                statuses = _response_statuses(
                    operation, review_suggestion_statuses[scenario],
                )
            if entry["operationId"] in DEEPSEEK_OPERATION_IDS or entry["operationId"] in AI_REVIEW_OPERATION_IDS:
                deepseek_statuses = {
                    DEEPSEEK_SETTINGS_OPERATION_ID: {
                        "normal": [200], "missing_required": [401],
                        "invalid_input": [404], "boundary": [200],
                        "business_assertion": [200], "concurrency_failure": [200],
                    },
                    DEEPSEEK_SAVE_OPERATION_ID: {
                        "normal": [200], "missing_required": [401],
                        "invalid_input": [422], "boundary": [422],
                        "business_assertion": [200], "concurrency_failure": [200],
                    },
                    DEEPSEEK_DELETE_OPERATION_ID: {
                        "normal": [200], "missing_required": [401],
                        "invalid_input": [401], "boundary": [200],
                        "business_assertion": [200], "concurrency_failure": [200],
                    },
                    DEEPSEEK_TEST_OPERATION_ID: {
                        "normal": [200], "missing_required": [401],
                        "invalid_input": [422], "boundary": [200],
                        "business_assertion": [200], "concurrency_failure": [200],
                    },
                    AI_REVIEW_CREATE_OPERATION_ID: {
                        "normal": [202], "missing_required": [422],
                        "invalid_input": [422], "boundary": [409],
                        "business_assertion": [202], "concurrency_failure": [202],
                    },
                    AI_REVIEW_LIST_OPERATION_ID: {
                        "normal": [200], "missing_required": [422],
                        "invalid_input": [404], "boundary": [200],
                        "business_assertion": [200], "concurrency_failure": [200],
                    },
                }
                statuses = _response_statuses(
                    operation, deepseek_statuses[entry["operationId"]][scenario],
                )
            status = statuses[0] if statuses else _response_status(operation, scenario)
            case_id = f"{entry['operationId']}-{scenario}"
            cases.append({
                "caseId": case_id,
                "operationId": entry["operationId"],
                "scenario": scenario,
                "method": entry["method"],
                "path": entry["path"],
                "role": entry["role"],
                "adminAuth": entry["adminAuth"],
                "auth": auth,
                "normalHasInput": normal_has_input,
                "request": request,
                "expected": {"status": status, "statuses": statuses},
                "assertions": _assertions_for(
                    document, entry, scenario, status, statuses, request,
                ),
                "parallelCalls": 2 if scenario == "concurrency_failure" else 1,
                "faultInjection": scenario == "concurrency_failure",
                "implementationStatus": "ready",
            })
    return {
        "format": "integration-test-cases-v1",
        "generatedAt": _now(),
        "source": source_path.relative_to(ROOT).as_posix(),
        "sourceSha256": _sha256(source_path),
        "scenarios": list(SCENARIOS),
        "operationCount": len(operation_inventory(document)),
        "businessOperationCount": sum(
            not item["adminAuth"] for item in operation_inventory(document)
        ),
        "adminAuthOperationCount": len(ADMIN_AUTH_OPERATION_IDS),
        "caseCount": len(cases),
        "cases": cases,
    }
def validate_case_catalog(
    catalog: dict,
    document: dict,
    *,
    require_ready: bool = False,
) -> list[str]:
    problems = []
    expected_operations = operation_inventory(document)
    expected_ids = {item["operationId"] for item in expected_operations}
    expected_admin = {
        item["operationId"] for item in expected_operations if item["adminAuth"]
    }
    cases = catalog.get("cases")
    if not isinstance(cases, list):
        return ["案例目录缺少 cases 数组"]
    if catalog.get("scenarios") != list(SCENARIOS):
        problems.append("场景集合与六场景契约不一致")
    if catalog.get("operationCount") != len(expected_operations):
        problems.append("操作总数与当前 OpenAPI 不一致")
    if catalog.get("adminAuthOperationCount") != len(expected_admin):
        problems.append("admin 认证操作数与当前 OpenAPI 不一致")
    if catalog.get("caseCount") != len(cases):
        problems.append("caseCount 与 cases 数组长度不一致")
    if len(cases) != len(expected_operations) * len(SCENARIOS):
        problems.append("案例总数必须等于操作数乘六")

    seen_ids = set()
    seen_keys = set()
    by_operation = {operation_id: set() for operation_id in expected_ids}
    for index, case in enumerate(cases, start=1):
        label = case.get("caseId") or f"第 {index} 条案例"
        case_id = case.get("caseId")
        operation_id = case.get("operationId")
        scenario = case.get("scenario")
        if not isinstance(case_id, str) or not case_id:
            problems.append(f"{label} 缺少 caseId")
            continue
        triple = (operation_id, scenario, case_id)
        if case_id in seen_ids:
            problems.append(f"重复 caseId：{case_id}")
        if triple in seen_keys:
            problems.append(f"重复案例主键：{triple}")
        seen_ids.add(case_id)
        seen_keys.add(triple)
        if operation_id not in expected_ids:
            problems.append(f"{label} 引用未知 operationId：{operation_id}")
            continue
        if scenario not in SCENARIOS:
            problems.append(f"{label} 使用未知场景：{scenario}")
            continue
        if scenario in by_operation[operation_id]:
            problems.append(f"{operation_id} 重复场景：{scenario}")
        by_operation[operation_id].add(scenario)
        if case.get("method") not in {method.upper() for method in METHODS}:
            problems.append(f"{label} method 无效")
        if not isinstance(case.get("path"), str) or not case["path"].startswith("/"):
            problems.append(f"{label} path 无效")
        expected = case.get("expected") or {}
        status = expected.get("status")
        statuses = expected.get("statuses") or [status]
        if (
            not isinstance(statuses, list)
            or not statuses
            or any(not isinstance(item, int) or not 100 <= item <= 599 for item in statuses)
        ):
            problems.append(f"{label} expected.statuses invalid")
        if not isinstance(status, int) or not 100 <= status <= 599:
            problems.append(f"{label} expected.status 无效")
        assertions = case.get("assertions")
        if not isinstance(assertions, list) or not assertions:
            problems.append(f"{label} 缺少业务断言")
        else:
            kinds = {item.get("kind") for item in assertions if isinstance(item, dict)}
            if not kinds or kinds <= FORBIDDEN_ASSERTION_KINDS:
                problems.append(f"{label} 只有无效断言")
            expected_tables = expected_side_effect_tables(operation_id)
            declared_tables = [
                set(item.get("tables") or [])
                for item in assertions
                if isinstance(item, dict)
                and item.get("kind") == "no_side_effect"
            ]
            if any(
                tables and tables != set(expected_tables)
                for tables in declared_tables
            ):
                problems.append(f"{label} 副作用核对表与操作固定集合不一致")
            if (
                scenario == "concurrency_failure"
                and expected_tables
                and not any(declared_tables)
            ):
                problems.append(f"{label} 只读操作缺少固定表集合")
        if scenario == "concurrency_failure":
            if case.get("parallelCalls", 0) < 2 and not case.get("faultInjection"):
                problems.append(f"{label} 并发或故障证据不足")
        if require_ready and case.get("implementationStatus") != "ready":
            problems.append(f"{label} 尚未实现")
        if case.get("kind") == "not-applicable":
            problems.append(f"{label} 不得标记不适用")

    for operation_id, scenarios in by_operation.items():
        missing = set(SCENARIOS) - scenarios
        if missing:
            problems.append(f"{operation_id} 缺少场景：{', '.join(sorted(missing))}")
    return problems


def build_matrix_from_results(
    results: list[dict],
    document: dict,
    *,
    git_head: str,
    source_sha256: str,
) -> dict:
    expected = operation_inventory(document)
    operations = []
    result_by_key = {}
    duplicate_keys = []
    for result in results:
        key = (result.get("operationId"), result.get("scenario"))
        if key in result_by_key:
            duplicate_keys.append(key)
        result_by_key[key] = result
    for entry in expected:
        cells = {}
        for scenario in SCENARIOS:
            result = result_by_key.get((entry["operationId"], scenario))
            if result is None:
                cells[scenario] = {
                    "status": "missing",
                    "reason": "当前提交没有执行结果",
                }
            else:
                cells[scenario] = {
                    "caseId": result.get("caseId"),
                    "status": result.get("status", "failed"),
                    "assertionSummary": result.get("assertionSummary", []),
                    "httpStatus": (result.get("actual") or {}).get("status"),
                    "requestId": (result.get("actual") or {}).get("requestId"),
                    "errorCode": (result.get("actual") or {}).get("errorCode"),
                }
        operations.append({
            "operationId": entry["operationId"],
            "method": entry["method"],
            "path": entry["path"],
            "role": entry["role"],
            "adminAuth": entry["adminAuth"],
            "riskDomain": entry["riskDomain"],
            "riskTier": entry["riskTier"],
            "cells": cells,
        })
    counts = {scenario: {"passed": 0, "failed": 0, "missing": 0, "skipped": 0}
              for scenario in SCENARIOS}
    for operation in operations:
        for scenario, cell in operation["cells"].items():
            status = cell["status"]
            counts[scenario][status] = counts[scenario].get(status, 0) + 1
    problems = [f"重复执行结果：{operationId}/{scenario}" for operationId, scenario in duplicate_keys]
    for operation in operations:
        for scenario, cell in operation["cells"].items():
            if cell["status"] != "passed":
                problems.append(
                    f"{operation['operationId']} {scenario}: {cell['status']} "
                    f"{cell.get('reason') or cell.get('errorCode') or ''}".strip()
                )
    return {
        "format": "integration-test-matrix-v2",
        "generatedAt": _now(),
        "gitHead": git_head,
        "sourceSha256": source_sha256,
        "scenarios": list(SCENARIOS),
        "operationCount": len(operations),
        "caseCount": len(operations) * len(SCENARIOS),
        "summary": counts,
        "problems": problems,
        "passed": not problems,
        "operations": operations,
    }


def validate_execution_results(
    results: list[dict],
    document: dict,
    *,
    expected_git_head: str | None = None,
) -> list[str]:
    problems = []
    expected = operation_inventory(document)
    expected_keys = {
        (entry["operationId"], scenario)
        for entry in expected for scenario in SCENARIOS
    }
    actual_keys = set()
    for result in results:
        key = (result.get("operationId"), result.get("scenario"))
        if key in actual_keys:
            problems.append(f"重复结果：{key[0]}/{key[1]}")
        actual_keys.add(key)
        if key not in expected_keys:
            problems.append(f"未知结果：{key[0]}/{key[1]}")
        if expected_git_head and result.get("gitHead") != expected_git_head:
            problems.append(f"{key[0]}/{key[1]} 绑定旧提交")
        if result.get("status") not in {"passed", "failed", "skipped"}:
            problems.append(f"{key[0]}/{key[1]} 结果状态无效")
        if key[1] == "concurrency_failure":
            actual = result.get("actual") or {}
            if actual.get("parallelObservations", 0) < 2 and not actual.get("faultInjected"):
                problems.append(f"{key[0]}/{key[1]} 缺少并发或故障证据")
    for operation_id, scenario in sorted(expected_keys - actual_keys):
        problems.append(f"缺少执行结果：{operation_id}/{scenario}")
    return problems


def validate_provenance(manifest_path: Path) -> list[str]:
    problems = []
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    integration_root = manifest_path.parent.parent
    prompt_path = integration_root / manifest.get("prompt", "")
    output_path = integration_root / manifest.get("outputSummary", "")
    for label, path in (("提示词", prompt_path), ("模型输出摘要", output_path)):
        if not path.is_file():
            problems.append(f"{label}文件缺失：{path}")
            continue
        text = path.read_text(encoding="utf-8")
        required = (
            ("提示词原文", "工具与模型", "模型输出摘要", "人工选择与修改")
            if label == "提示词"
            else ("模型输出摘要",)
        )
        for heading in required:
            if heading not in text:
                problems.append(f"{label}缺少章节：{heading}")
    for entry in manifest.get("files", []):
        path = ROOT / entry.get("path", "")
        if not path.is_file():
            problems.append(f"来源文件缺失：{entry.get('path')}")
            continue
        text = path.read_text(encoding="utf-8")
        header = "\n".join(text.splitlines()[:12])
        count_patterns = {
            "ai": r"\[AI生成\]:?\s*(\d+)\s*条",
            "aiModified": r"\[AI生成-人工修改\]:?\s*(\d+)\s*条",
            "handwritten": r"\[手写\]:?\s*(\d+)\s*条",
        }
        actual_counts = {}
        for key, pattern in count_patterns.items():
            match = re.search(pattern, header)
            if not match:
                problems.append(f"{entry.get('path')} 缺少来源汇总：{key}")
                actual_counts[key] = 0
            else:
                actual_counts[key] = int(match.group(1))
        expected_counts = entry.get("counts") or {}
        if actual_counts != expected_counts:
            problems.append(f"{entry.get('path')} 来源数量与清单不一致")
        tests = entry.get("tests") or []
        if len(tests) != sum(actual_counts.values()):
            problems.append(f"{entry.get('path')} 文件汇总与逐条来源数量不一致")
        if any(not any(label in item for label in ("[AI生成]", "[AI生成-人工修改]", "[手写]"))
               for item in tests):
            problems.append(f"{entry.get('path')} 存在未标注用例")
    return problems


def build_review_checklist(document: dict, catalog: dict) -> dict:
    cases_by_key = {(case["operationId"], case["scenario"]): case for case in catalog["cases"]}
    operations = []
    for entry in operation_inventory(document):
        scenario_reviews = {}
        for scenario in SCENARIOS:
            case = cases_by_key[(entry["operationId"], scenario)]
            scenario_reviews[scenario] = {
                "caseId": case["caseId"],
                "expected": case["expected"],
                "assertions": case["assertions"],
                "conclusion": None,
                "coreAssertionsReviewed": False,
                "notes": None,
            }
        operations.append({
            "operationId": entry["operationId"],
            "method": entry["method"],
            "path": entry["path"],
            "scenarios": scenario_reviews,
        })
    return {
        "format": "integration-test-human-review-v1",
        "reviewer": None,
        "reviewedAt": None,
        "status": "pending",
        "finalConclusion": None,
        "coreAssertionsReviewed": False,
        "operations": operations,
    }


def validate_human_review(review: dict, document: dict) -> list[str]:
    problems = []
    reviewer = review.get("reviewer")
    if review.get("status") != "completed":
        problems.append("人工复核未完成")
    if not isinstance(reviewer, str) or not reviewer.strip():
        problems.append("缺少真人审核人")
    elif re.search(r"\b(AI|Codex|model|assistant)\b", reviewer, re.IGNORECASE):
        problems.append("审核人不能是 AI 或模型")
    if not isinstance(review.get("reviewedAt"), str) or not review["reviewedAt"].strip():
        problems.append("缺少复核日期")
    if review.get("finalConclusion") not in {"accepted", "rejected"}:
        problems.append("缺少最终审核结论")
    if review.get("coreAssertionsReviewed") is not True:
        problems.append("核心业务断言尚未逐条复核")
    expected = [item["operationId"] for item in operation_inventory(document)]
    by_id = {item.get("operationId"): item for item in review.get("operations", [])}
    for operation_id in expected:
        operation = by_id.get(operation_id)
        if operation is None:
            problems.append(f"复核缺少操作：{operation_id}")
            continue
        scenarios = operation.get("scenarios") or {}
        for scenario in SCENARIOS:
            item = scenarios.get(scenario)
            if not isinstance(item, dict):
                problems.append(f"{operation_id} 复核缺少场景：{scenario}")
                continue
            if item.get("conclusion") not in {"accepted", "rejected"}:
                problems.append(f"{operation_id} {scenario} 未给出审核结论")
            if item.get("coreAssertionsReviewed") is not True:
                problems.append(f"{operation_id} {scenario} 核心断言未复核")
    return problems


def build_delivery_report(
    results: list[dict],
    document: dict,
    *,
    git_head: str,
    provenance_manifest: Path,
    review_record: Path,
) -> dict:
    matrix = build_matrix_from_results(
        results,
        document,
        git_head=git_head,
        source_sha256=_sha256(DEFAULT_OPENAPI),
    )
    execution_problems = validate_execution_results(
        results, document, expected_git_head=git_head,
    )
    provenance_problems = validate_provenance(provenance_manifest)
    review = json.loads(review_record.read_text(encoding="utf-8"))
    review_problems = validate_human_review(review, document)
    machine_problems = [
        *execution_problems,
        *matrix["problems"],
        *provenance_problems,
    ]
    machine_checks_passed = not machine_problems
    human_review_complete = not review_problems
    high_risk = [
        item for item in matrix["operations"] if item.get("riskTier") == "high"
    ]
    return {
        "format": "integration-test-delivery-report-v2",
        "change": "harden-integration-test-delivery-evidence",
        "generatedAt": _now(),
        "gitHead": git_head,
        "sourceSha256": _sha256(DEFAULT_OPENAPI),
        "operationCount": matrix["operationCount"],
        "businessOperationCount": sum(
            not item["adminAuth"] for item in operation_inventory(document)
        ),
        "adminAuthOperationCount": len(ADMIN_AUTH_OPERATION_IDS),
        "caseCount": matrix["caseCount"],
        "scenarioSummary": matrix["summary"],
        "highRiskOperations": len(high_risk),
        "highRiskPassed": sum(
            all(cell["status"] == "passed" for cell in item["cells"].values())
            for item in high_risk
        ),
        "machineChecksPassed": machine_checks_passed,
        "humanReviewComplete": human_review_complete,
        "passed": machine_checks_passed and human_review_complete,
        "machineProblems": machine_problems,
        "humanReviewProblems": review_problems,
        "reviewer": review.get("reviewer"),
        "reviewedAt": review.get("reviewedAt"),
        "matrix": matrix,
    }


def report_markdown(report: dict) -> str:
    lines = [
        "# 集成测试交付报告",
        "",
        f"- 提交：`{report['gitHead']}`",
        f"- OpenAPI SHA-256：`{report['sourceSha256']}`",
        f"- 操作数：{report['operationCount']}",
        f"- 业务操作：{report['businessOperationCount']}",
        f"- admin 认证：{report['adminAuthOperationCount']}",
        f"- 六场景案例：{report['caseCount']}",
        f"- 高风险操作：{report['highRiskPassed']}/{report['highRiskOperations']} 完成",
        f"- 机器检查：{'通过' if report['machineChecksPassed'] else '未通过'}",
        f"- 人工复核：{'完成' if report['humanReviewComplete'] else '未完成'}",
        f"- 最终状态：{'通过' if report['passed'] else '未通过'}",
        "",
        "## 场景汇总",
        "",
        "| 场景 | 通过 | 失败 | 缺失 | 跳过 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for scenario, counts in report["scenarioSummary"].items():
        lines.append(
            f"| {scenario} | {counts.get('passed', 0)} | {counts.get('failed', 0)} | "
            f"{counts.get('missing', 0)} | {counts.get('skipped', 0)} |"
        )
    lines.extend(["", "## 机器缺口", ""])
    lines.extend(f"- {item}" for item in report["machineProblems"][:100])
    if not report["machineProblems"]:
        lines.append("- 无")
    lines.extend(["", "## 人工复核", ""])
    if report["humanReviewComplete"]:
        lines.append(f"- 审核人：{report['reviewer']}")
        lines.append(f"- 日期：{report['reviewedAt']}")
    else:
        lines.extend(f"- {item}" for item in report["humanReviewProblems"][:30])
    lines.extend([
        "",
        "## 状态说明",
        "",
        "本地机器检查通过不等于正式交付完成。人工复核未完成时，本报告必须保持未通过。",
        "",
    ])
    return "\n".join(lines)


def results_junit(results: list[dict]) -> ET.ElementTree:
    failures = sum(item.get("status") == "failed" for item in results)
    skipped = sum(item.get("status") == "skipped" for item in results)
    suite = ET.Element("testsuite", {
        "name": "integration-test-operation-cases",
        "tests": str(len(results)),
        "failures": str(failures),
        "errors": "0",
        "skipped": str(skipped),
    })
    for result in results:
        case = ET.SubElement(suite, "testcase", {
            "classname": f"integration.{result.get('operationId', 'unknown')}",
            "name": f"{result.get('scenario', 'unknown')}.{result.get('caseId', 'unknown')}",
            "time": f"{float(result.get('durationMs') or 0) / 1000:.3f}",
        })
        status = result.get("status")
        if status == "failed":
            failure = ET.SubElement(case, "failure", {"message": "业务断言未通过"})
            failure.text = json.dumps({
                "actual": result.get("actual"),
                "assertions": result.get("assertionSummary"),
            }, ensure_ascii=False, indent=2)
        elif status == "skipped":
            ET.SubElement(case, "skipped")
    return ET.ElementTree(suite)


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
