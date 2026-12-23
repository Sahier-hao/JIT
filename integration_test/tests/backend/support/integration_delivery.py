# ============================================================================
# 文件导读：集成测试用例目录、断言生成与证据校验核心库
# ----------------------------------------------------------------------------
# 本模块被 backend/scripts/integration_delivery.py（执行器 CLI）与单元测试共同导入，
# 属于四类测试中的集成测试（API 契约级）基础设施，本身不发起网络或数据库请求。
# 核心能力：
#   · 读取 OpenAPI，把每个接口展开为固定的 6 个场景（normal / missing_required /
#     invalid_input / boundary / business_assertion / concurrency_failure），生成
#     请求夹具引用、预期状态码与业务断言，组成用例目录 api-cases.json；
#   · 提供行级排序、审查建议、DeepSeek/AI 审查、校准模型等专用契约校验函数；
#   · 校验用例目录、执行结果、执行矩阵、来源清单（provenance）与人工复核记录；
#   · 生成交付报告（JSON + Markdown）与 JUnit XML。
# 依赖：PyYAML（读取 OpenAPI）与 Python 标准库。
# 运行方式：由 backend/scripts/integration_delivery.py 的各子命令调用；
# 也可在 backend 目录下运行 python -m pytest tests/test_integration_delivery.py。
# ============================================================================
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

# 仓库根目录，以及默认 OpenAPI 文档与默认用例目录路径；METHODS 为遍历 OpenAPI 时识别的 HTTP 方法顺序。
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OPENAPI = ROOT / "docs" / "api" / "openapi.yaml"
DEFAULT_CASE_CATALOG = ROOT / "integration_test" / "cases" / "api-cases.json"
METHODS = ("get", "post", "put", "patch", "delete")
# 每条接口固定生成的 6 个测试场景：正常、缺必填参数、非法输入、边界、业务断言、并发失败；
# 目录校验要求每个接口恰好覆盖这 6 个场景。
SCENARIOS = (
    "normal",
    "missing_required",
    "invalid_input",
    "boundary",
    "business_assertion",
    "concurrency_failure",
)
# 管理员认证流程的 4 个接口（setup/login/session/logout），在目录统计中单独计数。
ADMIN_AUTH_OPERATION_IDS = {
    "adminSetup",
    "adminLogin",
    "adminSession",
    "adminLogout",
}
# 这些接口的 missing_required 场景实际考察“未登录返回 401”，而不是缺少请求体/参数。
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
# 质量报告读取接口集合，使用 _quality_report_assertions 生成专用断言。
QUALITY_REPORT_OPERATION_IDS = {
    "getAdminDatasetQualityReport",
    "getUserDatasetQualityReport",
}
# 模型校准写接口集合（管理员校准与用户校准），使用 _calibration_assertions 生成专用断言。
CALIBRATION_OPERATION_IDS = {
    "calibrateModel",
    "calibrateUserModel",
}
# 行级排序接口 ID 与冻结的排名规则（top 10%、elevated 30%、按分数降序/路径/行号排序、
# 并列取最低合格档），前后端、用例与校验器共用同一口径。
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
# 提交级审查建议接口的模板版本、来源边界（rule/template 已实现、llm 未实现）、
# Kamei 特征白名单与响应各层字段契约常量。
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
# DeepSeek 密钥与 AI 审查接口 ID、模板版本，以及只读操作核对副作用时使用的
# 数据表集合（AI_REVIEW_TABLES 与 SIDE_EFFECT_TABLES）。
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
# 只读操作核对副作用时统计的三张表；READ_ONLY_TABLE_SETS 规定各只读操作
# 必须核对的固定表集合（审查建议三表、AI 设置/列表接口用 AI_REVIEW_TABLES，其余为空）。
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


# 校准接口按（接口, 状态码）约定的业务错误码表。
CALIBRATION_ERROR_CODES = {
    ("calibrateModel", 401): "AUTH_REQUIRED",
    ("calibrateModel", 404): "NOT_FOUND",
    ("calibrateModel", 422): "CALIBRATION_UNAVAILABLE",
    ("calibrateUserModel", 401): "AUTH_REQUIRED",
    ("calibrateUserModel", 403): "MODEL_FORBIDDEN",
    ("calibrateUserModel", 404): "NOT_FOUND",
}
# 禁止出现在用例中的“空壳断言”种类，目录校验遇到只有这类断言会直接报错。
FORBIDDEN_ASSERTION_KINDS = {
    "response-not-empty",
    "route-exists",
    "called-once",
    "always-true",
}
# 高风险领域集合；命中领域的接口在交付报告中单独统计高风险通过率。
HIGH_RISK_DOMAINS = {
    "auth-permissions",
    "sync-control",
    "training",
    "model-registry",
    "pr-analysis-report",
    "dataset-import",
    "explanation",
}


# 返回当前 UTC 时间的 ISO 8601 字符串，用于结果与报告时间戳。
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# 计算文本文件 SHA-256 前先把 CRLF 归一为 LF，避免不同平台检出换行导致来源身份变化（二进制文件保持原样）。
def _sha256(path: Path) -> str:
    """按 LF 字节计算文本文件摘要，避免检出换行差异改变来源身份。"""
    data = path.read_bytes()
    if b"\x00" not in data[:4096]:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


# 读取并解析 OpenAPI YAML 文档，必须包含 paths 字典，否则抛出 ValueError。
def load_openapi(path: Path = DEFAULT_OPENAPI) -> dict:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("paths"), dict):
        raise ValueError(f"无效 OpenAPI：{path}")
    return document


# 按场景与接口文档推导默认预期状态码（成功取最小 2xx，缺失/非法优先 422/400/401/404，边界含 422）。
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


# 把候选状态码与 OpenAPI 文档实际声明的响应码取交集并排序，保证预期状态码不超出文档。
def _response_statuses(operation: dict, statuses: list[int]) -> list[int]:
    documented = {
        int(code) for code in (operation.get("responses") or {})
        if str(code).isdigit()
    }
    return sorted(set(statuses) & documented)


# 读取指定状态码 JSON 响应 schema 的字段列表（优先 required，否则全部 properties），用于 schema_fields 断言。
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


# 解析 $ref、allOf、oneOf/anyOf，得到可直接用于生成示例值的 schema。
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


# 字段名 -> 夹具占位符映射：生成请求模板时，这些字段直接替换为真实夹具名而非通用示例值。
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


# 按 schema 递归生成请求示例值（优先夹具映射，其次 example/default/enum，最后按类型给默认值），depth>8 防止递归爆炸。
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


# 合并 path 级与 operation 级 parameters，并解析 $ref 参数引用。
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


# 根据 OpenAPI 参数与请求体 schema 生成 normal 场景请求模板，结构为 {pathParams, query, json}。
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


# 根据 security 声明判断接口是否需要管理员会话（AdminSession）或用户会话（UserSession）。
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


# 判断请求模板是否带有任何输入（路径参数、查询、JSON、二进制体或 contentType）。
def _has_request_input(request: dict) -> bool:
    return bool(
        request.get("pathParams")
        or request.get("query")
        or request.get("json") is not None
        or request.get("bodyFixture")
        or request.get("contentType")
    )


# 取第一个必填字段名；没有必填声明则取第一个属性名。
def _first_required(properties: dict, required: list[str]) -> str | None:
    return required[0] if required else (next(iter(properties), None))


# 质量报告等接口需要真实账户、共享与版本夹具，按场景显式给出请求（其余接口返回 None）。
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


# DeepSeek 密钥与 AI 审查接口按场景构造请求体（假密钥、缺字段、限流密钥、越界行等）。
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


# 生成指定接口/场景的请求：优先查专用请求覆盖表，否则以 normal 模板为基准；
# missing_required 删除必填项，invalid_input 改为非法值，boundary 改为边界值。
def _scenario_request(document: dict, entry: dict, scenario: str) -> dict:
    exact = _extra_scenario_request(entry["operationId"], scenario)
    if exact is None:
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


# 逐接口覆盖 normal 请求体（认证、仓库、预测、训练等接口使用真实夹具值而非通用示例）。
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


# 生成夹具占位符字符串 {{fixture:name}} 的简写。
def _fx(name: str) -> str:
    return "{{fixture:" + name + "}}"


# 构造标准请求字典的工具函数，可选附带二进制请求体夹具名与 contentType。
def _extra_request(path_params=None, query=None, json_body=None,
                   body_fixture=None, content_type=None) -> dict:
    request = {
        "pathParams": dict(path_params or {}),
        "query": dict(query or {}),
        "json": json_body,
    }
    if body_fixture is not None:
        request["bodyFixture"] = body_fixture
    if content_type is not None:
        request["contentType"] = content_type
    return request


# 认证与个人资料类接口六个场景的显式请求体表（登录、注册、改密、资料、GitHub 绑定等）。
AUTH_EXTRA_REQUESTS = {
    "userLogin": {
        "normal": {"username": _fx("loginUserUsername"), "password": _fx("loginUserPassword")},
        "missing_required": {"username": _fx("loginUserUsername")},
        "invalid_input": {"username": _fx("loginUserUsername"), "password": "wrong-login-password"},
        "boundary": {"username": "", "password": ""},
        "business_assertion": {"username": _fx("loginUserUsername"), "password": _fx("loginUserPassword")},
        "concurrency_failure": {"username": _fx("loginUserUsername"), "password": _fx("loginUserPassword")},
    },
    "registerUser": {
        "normal": {"username": _fx("registerNormalUsername"), "password": _fx("registerPassword")},
        "missing_required": {"username": _fx("registerNormalUsername")},
        "invalid_input": {"username": _fx("registerNormalUsername"), "password": "short"},
        "boundary": {"username": "u" * 81, "password": _fx("registerPassword")},
        "business_assertion": {"username": _fx("registerBusinessUsername"), "password": _fx("registerPassword")},
        "concurrency_failure": {"username": _fx("registerConcurrentUsername"), "password": _fx("registerPassword")},
    },
    "changeUserPassword": {
        "normal": {
            "currentPassword": _fx("changePasswordNormalOldPassword"),
            "newPassword": _fx("changePasswordNormalNewPassword"),
        },
        "missing_required": {"currentPassword": _fx("changePasswordSharedOldPassword")},
        "invalid_input": {
            "currentPassword": "wrong-current-password",
            "newPassword": "valid-new-password",
        },
        "boundary": {
            "currentPassword": _fx("changePasswordSharedOldPassword"),
            "newPassword": "short",
        },
        "business_assertion": {
            "currentPassword": _fx("changePasswordBusinessOldPassword"),
            "newPassword": _fx("changePasswordBusinessNewPassword"),
        },
        "concurrency_failure": {
            "currentPassword": _fx("changePasswordConcurrentOldPassword"),
            "newPassword": _fx("changePasswordConcurrentNewPassword"),
        },
    },
    "updateUserProfile": {
        "normal": {"displayName": "  集成正常名称  "},
        "missing_required": {},
        "invalid_input": {"displayName": {"invalid": True}},
        "boundary": {"displayName": "x" * 41},
        "business_assertion": {"displayName": "集成业务名称"},
        "concurrency_failure": {"displayName": "集成并发名称"},
    },
}

# 仓库、同步、PR、项目报告与行级模型类接口六个场景的显式请求表。
REPO_EXTRA_REQUESTS = {
    "deleteRepository": {
        "normal": _extra_request({"repositoryId": _fx("deleteRepoNormalId")}),
        "missing_required": _extra_request({"repositoryId": _fx("unknownRepositoryId")}),
        "invalid_input": _extra_request({"repositoryId": "not-a-repository-id"}),
        "boundary": _extra_request({"repositoryId": _fx("deleteRepoBoundaryId")}),
        "business_assertion": _extra_request({"repositoryId": _fx("deleteRepoBusinessId")}),
        "concurrency_failure": _extra_request({"repositoryId": _fx("deleteRepoConcurrentId")}),
    },
    "updateRepository": {
        "normal": _extra_request(
            {"repositoryId": _fx("updateRepoNormalId")},
            json_body={"displayName": "  集成项目正常  "},
        ),
        "missing_required": _extra_request(
            {"repositoryId": _fx("updateRepoNormalId")}, json_body={},
        ),
        "invalid_input": _extra_request(
            {"repositoryId": _fx("updateRepoNormalId")},
            json_body={"displayName": 123},
        ),
        "boundary": _extra_request(
            {"repositoryId": _fx("updateRepoBoundaryId")},
            json_body={"viewSyncId": _fx("updateRepoActiveSyncId")},
        ),
        "business_assertion": _extra_request(
            {"repositoryId": _fx("updateRepoBusinessId")},
            json_body={"displayName": "集成业务项目"},
        ),
        "concurrency_failure": _extra_request(
            {"repositoryId": _fx("updateRepoConcurrentId")},
            json_body={"displayName": "集成并发项目"},
        ),
    },
    "listRepositorySyncHistory": {
        "normal": _extra_request({"repositoryId": _fx("repositoryId")}),
        "missing_required": _extra_request({"repositoryId": _fx("unknownRepositoryId")}),
        "invalid_input": _extra_request(
            {"repositoryId": _fx("repositoryId")}, query={"limit": 0},
        ),
        "boundary": _extra_request(
            {"repositoryId": _fx("repositoryId")}, query={"limit": 1},
        ),
        "business_assertion": _extra_request({"repositoryId": _fx("repositoryId")}),
        "concurrency_failure": _extra_request({"repositoryId": _fx("repositoryId")}),
    },
    "deleteRepositorySync": {
        "normal": _extra_request({"syncId": _fx("deleteSyncNormalId")}),
        "missing_required": _extra_request({"syncId": _fx("unknownSyncId")}),
        "invalid_input": _extra_request({"syncId": "not-a-sync-id"}),
        "boundary": _extra_request({"syncId": _fx("deleteSyncActiveId")}),
        "business_assertion": _extra_request({"syncId": _fx("deleteSyncBusinessId")}),
        "concurrency_failure": _extra_request({"syncId": _fx("deleteSyncConcurrentId")}),
    },
    "getPRCandidates": {
        "normal": _extra_request({"snapshotId": _fx("candidateNormalSnapshotId")}),
        "missing_required": _extra_request({"snapshotId": _fx("unknownSnapshotId")}),
        "invalid_input": _extra_request({"snapshotId": "not-a-snapshot-id"}),
        "boundary": _extra_request({"snapshotId": _fx("candidateEmptySnapshotId")}),
        "business_assertion": _extra_request({"snapshotId": _fx("candidateBusinessSnapshotId")}),
        "concurrency_failure": _extra_request({"snapshotId": _fx("candidateNormalSnapshotId")}),
    },
    "analyzePRCandidates": {
        "normal": _extra_request(
            {"snapshotId": _fx("candidateNormalSnapshotId")},
            json_body={"paths": ["src/candidate_demo.py"], "side": "head"},
        ),
        "missing_required": _extra_request(
            {"snapshotId": _fx("candidateNormalSnapshotId")}, json_body=None,
        ),
        "invalid_input": _extra_request(
            {"snapshotId": _fx("candidateNormalSnapshotId")},
            json_body={"paths": "not-a-list"},
        ),
        "boundary": _extra_request(
            {"snapshotId": _fx("candidateEmptySnapshotId")},
            json_body={"paths": ["src/absent_candidate.py"], "side": "head"},
        ),
        "business_assertion": _extra_request(
            {"snapshotId": _fx("candidateBusinessSnapshotId")},
            json_body={"paths": ["src/candidate_demo.py"], "side": "head"},
        ),
        "concurrency_failure": _extra_request(
            {"snapshotId": _fx("candidateConcurrentSnapshotId")},
            json_body={"paths": ["src/candidate_demo.py"], "side": "head"},
        ),
    },
    "getResearchLineModel": {
        "normal": _extra_request(query={"language": "typescript"}),
        "missing_required": _extra_request(),
        "invalid_input": _extra_request(query={"language": "python"}),
        "boundary": _extra_request(query={"language": "java"}),
        "business_assertion": _extra_request(),
        "concurrency_failure": _extra_request(query={"language": "typescript"}),
    },
    "scoreResearchLineModel": {
        "normal": {
            "pathParams": {}, "query": {},
            "json": {
                "code": "const alpha = 1;\nfunction beta(value: number) {\n  return value * 2;\n}\n",
                "language": "typescript",
            },
        },
        "missing_required": {
            "pathParams": {}, "query": {},
            "json": {"language": "typescript"},
        },
        "invalid_input": {
            "pathParams": {}, "query": {},
            "json": {"code": "const value = 1;\n", "language": "python"},
        },
        "boundary": {
            "pathParams": {}, "query": {},
            "json": {"code": "   \n\t\n", "language": "typescript"},
        },
        "business_assertion": {
            "pathParams": {}, "query": {},
            "json": {
                "code": "public class Demo {\n  public int value(int x) {\n    return x + 1;\n  }\n}\n",
                "language": "java",
            },
        },
        "concurrency_failure": {
            "pathParams": {}, "query": {},
            "json": {
                "code": "const alpha = 1;\nfunction beta(value: number) {\n  return value * 2;\n}\n",
                "language": "typescript",
            },
        },
    },
}


# 数据集整理、共享、划分、导入导出、构建与训练类接口六个场景的显式请求表。
CURATION_EXTRA_REQUESTS = {
    "previewCurationVersion": {
        "normal": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
            "recipe": _fx("curationAdminPreviewNormalRecipe"),
        }),
        "missing_required": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
        }),
        "invalid_input": _extra_request(json_body={
            "datasetVersion": {"invalid": True},
            "recipe": _fx("curationAdminPreviewNormalRecipe"),
        }),
        "boundary": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
            "recipe": {"version": 2, "rules": [
                {"id": "min-value", "field": "la", "value": 9999},
            ]},
        }),
        "business_assertion": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
            "recipe": _fx("curationAdminPreviewBusinessRecipe"),
        }),
        "concurrency_failure": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
            "recipe": _fx("curationAdminPreviewNormalRecipe"),
        }),
    },
    "deriveCurationVersion": {
        "normal": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
            "recipe": _fx("curationAdminDeriveNormalRecipe"),
        }),
        "missing_required": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
        }),
        "invalid_input": _extra_request(json_body={
            "datasetVersion": {"invalid": True},
            "recipe": _fx("curationAdminDeriveNormalRecipe"),
        }),
        "boundary": _extra_request(json_body={
            "datasetVersion": "missing-curation-version",
            "recipe": _fx("curationAdminDeriveNormalRecipe"),
        }),
        "business_assertion": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
            "recipe": _fx("curationAdminDeriveBusinessRecipe"),
        }),
        "concurrency_failure": _extra_request(json_body={
            "datasetVersion": _fx("curationSourceVersion"),
            "recipe": _fx("curationAdminDeriveConcurrentRecipe"),
        }),
    },
    "compareCurationVersions": {
        "normal": _extra_request(query={
            "source": _fx("curationSourceVersion"),
            "derived": _fx("curationAdminCompareDerivedVersion"),
        }),
        "missing_required": _extra_request(query={
            "source": _fx("curationSourceVersion"),
        }),
        "invalid_input": _extra_request(query={
            "source": _fx("curationSourceVersion"),
            "derived": _fx("curationSourceVersion"),
        }),
        "boundary": _extra_request(query={
            "source": _fx("datasetVersion"),
            "derived": _fx("curationAdminCompareDerivedVersion"),
        }),
        "business_assertion": _extra_request(query={
            "source": _fx("curationSourceVersion"),
            "derived": _fx("curationAdminCompareDerivedVersion"),
        }),
        "concurrency_failure": _extra_request(query={
            "source": _fx("curationSourceVersion"),
            "derived": _fx("curationAdminCompareDerivedVersion"),
        }),
    },
    "exportCurationVersion": {
        "normal": _extra_request(query={"version": _fx("curationAdminCompareDerivedVersion")}),
        "missing_required": _extra_request(),
        "invalid_input": _extra_request(query={"version": "missing-curation-version"}),
        "boundary": _extra_request(query={"version": _fx("curationSourceVersion")}),
        "business_assertion": _extra_request(query={"version": _fx("curationAdminCompareDerivedVersion")}),
        "concurrency_failure": _extra_request(query={"version": _fx("curationAdminCompareDerivedVersion")}),
    },
    "updateDatasetSharing": {
        "normal": _extra_request(
            {"datasetVersion": _fx("sharingFixtureVersion")}, json_body={"shared": True},
        ),
        "missing_required": _extra_request(
            {"datasetVersion": _fx("sharingFixtureVersion")}, json_body={},
        ),
        "invalid_input": _extra_request(
            {"datasetVersion": _fx("sharingFixtureVersion")},
            json_body={"shared": "not-a-boolean"},
        ),
        "boundary": _extra_request(
            {"datasetVersion": _fx("sharingOwnedVersion")}, json_body={"shared": True},
        ),
        "business_assertion": _extra_request(
            {"datasetVersion": _fx("sharingFixtureVersion")}, json_body={"shared": False},
        ),
        "concurrency_failure": _extra_request(
            {"datasetVersion": _fx("sharingFixtureVersion")}, json_body={"shared": True},
        ),
    },
    "previewUserDatasetCuration": {
        "normal": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": _fx("curationUserPreviewNormalRecipe")},
        ),
        "missing_required": _extra_request(
            {"version": _fx("curationSourceVersion")}, json_body={},
        ),
        "invalid_input": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": {"version": 2, "rules": [{"id": "unknown-rule"}]}},
        ),
        "boundary": _extra_request(
            {"version": _fx("userQualityForeignVersion")},
            json_body={"recipe": _fx("curationUserPreviewNormalRecipe")},
        ),
        "business_assertion": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": _fx("curationUserPreviewBusinessRecipe")},
        ),
        "concurrency_failure": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": _fx("curationUserPreviewNormalRecipe")},
        ),
    },
    "deriveUserDatasetCuration": {
        "normal": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": _fx("curationUserDeriveNormalRecipe")},
        ),
        "missing_required": _extra_request(
            {"version": _fx("curationSourceVersion")}, json_body={},
        ),
        "invalid_input": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": {"version": 2, "rules": [{"id": "unknown-rule"}]}},
        ),
        "boundary": _extra_request(
            {"version": _fx("userQualityForeignVersion")},
            json_body={"recipe": _fx("curationUserDeriveNormalRecipe")},
        ),
        "business_assertion": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": _fx("curationUserDeriveBusinessRecipe")},
        ),
        "concurrency_failure": _extra_request(
            {"version": _fx("curationSourceVersion")},
            json_body={"recipe": _fx("curationUserDeriveConcurrentRecipe")},
        ),
    },
    "exportUserDataset": {
        "normal": _extra_request({"version": _fx("curationSourceVersion")}),
        "missing_required": _extra_request({"version": "missing-version-export"}),
        "invalid_input": _extra_request({"version": "not-a-registered-version"}),
        "boundary": _extra_request({"version": _fx("userQualityForeignVersion")}),
        "business_assertion": _extra_request({"version": _fx("curationSourceVersion")}),
        "concurrency_failure": _extra_request({"version": _fx("curationSourceVersion")}),
    },
    "deleteUserDataset": {
        "normal": _extra_request({"version": _fx("deleteOwnNormalVersion")}),
        "missing_required": _extra_request({"version": "missing-delete-version"}),
        "invalid_input": _extra_request({"version": _fx("userQualityForeignVersion")}),
        "boundary": _extra_request({"version": _fx("datasetVersion")}),
        "business_assertion": _extra_request({"version": _fx("deleteOwnBusinessVersion")}),
        "concurrency_failure": _extra_request({"version": _fx("deleteOwnConcurrentVersion")}),
    },
    "previewUserDatasetSplit": {
        "normal": _extra_request({"version": _fx("sharingFixtureVersion")}),
        "missing_required": _extra_request({"version": "missing-split-version"}),
        "invalid_input": _extra_request(
            {"version": _fx("sharingFixtureVersion")}, query={"preset": "random"},
        ),
        "boundary": _extra_request({"version": _fx("userQualityForeignVersion")}),
        "business_assertion": _extra_request(
            {"version": _fx("sharingFixtureVersion")},
            query={"preset": "temporal-80-10-10"},
        ),
        "concurrency_failure": _extra_request({"version": _fx("sharingFixtureVersion")}),
    },
    "importUserDatasetCsv": {
        "normal": _extra_request(
            query={
                "dataset": "fixture-import-normal",
                "schema": "openstack-six-v1",
                "filename": "normal.csv",
            },
            body_fixture="userImportNormalCsvBytes", content_type="text/csv",
        ),
        "missing_required": _extra_request(
            query={
                "dataset": "fixture-import-missing",
                "schema": "openstack-six-v1",
                "filename": "missing.csv",
            },
            body_fixture="emptyBytes", content_type="text/csv",
        ),
        "invalid_input": _extra_request(
            query={
                "dataset": "fixture-import-invalid",
                "schema": "openstack-six-v1",
                "filename": "invalid.json",
            },
            body_fixture="userImportNormalCsvBytes", content_type="application/json",
        ),
        "boundary": _extra_request(
            query={
                "dataset": "fixture-import-boundary",
                "schema": "openstack-six-v1",
                "filename": "boundary.csv",
            },
            body_fixture="userImportBoundaryCsvBytes", content_type="text/csv",
        ),
        "business_assertion": _extra_request(
            query={
                "dataset": "fixture-import-business",
                "schema": "openstack-six-v1",
                "filename": "business.csv",
            },
            body_fixture="userImportBusinessCsvBytes", content_type="text/csv",
        ),
        "concurrency_failure": _extra_request(
            query={
                "dataset": "fixture-import-concurrent",
                "schema": "openstack-six-v1",
                "filename": "concurrent.csv",
            },
            body_fixture="userImportConcurrentCsvBytes", content_type="text/csv",
        ),
    },
    "importUserDatasetZip": {
        "normal": _extra_request(
            query={"filename": "normal.zip"},
            body_fixture="userZipNormalBytes", content_type="application/zip",
        ),
        "missing_required": _extra_request(
            query={"filename": "missing.zip"},
            body_fixture="emptyBytes", content_type="application/zip",
        ),
        "invalid_input": _extra_request(
            query={"filename": "invalid.zip"},
            body_fixture="userZipNormalBytes", content_type="text/csv",
        ),
        "boundary": _extra_request(
            query={"filename": "boundary.zip"},
            body_fixture="userZipBoundaryBytes", content_type="application/zip",
        ),
        "business_assertion": _extra_request(
            query={"filename": "business.zip"},
            body_fixture="userZipBusinessBytes", content_type="application/zip",
        ),
        "concurrency_failure": _extra_request(
            query={"filename": "concurrent.zip"},
            body_fixture="userZipConcurrentBytes", content_type="application/zip",
        ),
    },
    "startUserDatasetImport": {
        "normal": _extra_request(
            query={
                "format": "csv", "filename": "task-normal.csv",
                "schema": "openstack-six-v1", "dataset": "fixture-import-task-normal",
            },
            body_fixture="userImportTaskNormalCsvBytes", content_type="text/csv",
        ),
        "missing_required": _extra_request(
            query={"filename": "missing-format.csv"},
            body_fixture="userImportTaskNormalCsvBytes", content_type="text/csv",
        ),
        "invalid_input": _extra_request(
            query={
                "format": "csv", "filename": "invalid-import.csv",
                "schema": "openstack-six-v1", "dataset": "fixture-import-task-invalid",
            },
            body_fixture="userImportTaskNormalCsvBytes", content_type="application/json",
        ),
        "boundary": _extra_request(
            query={
                "format": "csv", "filename": "task-normal.csv",
                "schema": "openstack-six-v1", "dataset": "fixture-import-task-normal",
            },
            body_fixture="userImportTaskNormalCsvBytes", content_type="text/csv",
        ),
        "business_assertion": _extra_request(
            query={
                "format": "csv", "filename": "task-business.csv",
                "schema": "openstack-six-v1", "dataset": "fixture-import-task-business",
            },
            body_fixture="userImportTaskBusinessCsvBytes", content_type="text/csv",
        ),
        "concurrency_failure": _extra_request(
            query={
                "format": "csv", "filename": "task-concurrent.csv",
                "schema": "openstack-six-v1", "dataset": "fixture-import-task-concurrent",
            },
            body_fixture="userImportTaskConcurrentCsvBytes", content_type="text/csv",
        ),
    },
    "listUserDatasetImports": {
        "normal": _extra_request(),
        "missing_required": _extra_request(),
        "invalid_input": _extra_request(),
        "boundary": _extra_request(query={"activeOnly": True}),
        "business_assertion": _extra_request(),
        "concurrency_failure": _extra_request(),
    },
    "getUserDatasetImport": {
        "normal": _extra_request({"taskId": _fx("userImportCompletedTaskId")}),
        "missing_required": _extra_request({"taskId": _fx("unknownImportTaskId")}),
        "invalid_input": _extra_request({"taskId": "not-a-valid-task-id"}),
        "boundary": _extra_request({"taskId": _fx("userImportForeignTaskId")}),
        "business_assertion": _extra_request({"taskId": _fx("userImportCompletedTaskId")}),
        "concurrency_failure": _extra_request({"taskId": _fx("userImportCompletedTaskId")}),
    },
    "listUserDatasetBuilds": {
        "normal": _extra_request(),
        "missing_required": _extra_request(),
        "invalid_input": _extra_request(),
        "boundary": _extra_request(query={"limit": 0}),
        "business_assertion": _extra_request(query={"limit": 1}),
        "concurrency_failure": _extra_request(),
    },
    "createUserDatasetBuild": {
        "normal": _extra_request(json_body={
            "repositoryUrl": "https://github.com/example/build-normal",
            "branch": "fixture-build-normal", "since": "2013-11-01",
            "until": "2013-12-01", "commitLimit": 10, "withText": False,
        }),
        "missing_required": _extra_request(json_body={}),
        "invalid_input": _extra_request(json_body={"repositoryUrl": 123}),
        "boundary": _extra_request(json_body={
            "repositoryUrl": "https://github.com/example/build-boundary",
            "branch": "fixture-build-boundary", "since": "2013-12-01",
            "until": "2013-01-01",
        }),
        "business_assertion": _extra_request(json_body={
            "repositoryUrl": "https://github.com/example/build-business",
            "branch": "fixture-build-business", "since": "2013-11-01",
            "until": "2013-12-01", "commitLimit": 5, "withText": True,
        }),
        "concurrency_failure": _extra_request(json_body={
            "repositoryUrl": "https://github.com/example/build-concurrent",
            "branch": "fixture-build-concurrent", "since": "2013-11-01",
            "until": "2013-12-01", "commitLimit": 3,
        }),
    },
    "getUserDatasetBuild": {
        "normal": _extra_request({"taskId": _fx("userBuildCompletedId")}),
        "missing_required": _extra_request({"taskId": _fx("unknownBuildTaskId")}),
        "invalid_input": _extra_request({"taskId": "not-a-build-task"}),
        "boundary": _extra_request({"taskId": _fx("userBuildForeignId")}),
        "business_assertion": _extra_request({"taskId": _fx("userBuildCompletedId")}),
        "concurrency_failure": _extra_request({"taskId": _fx("userBuildCompletedId")}),
    },
    "cancelUserDatasetBuild": {
        "normal": _extra_request({"taskId": _fx("cancelUserBuildNormalId")}),
        "missing_required": _extra_request({"taskId": _fx("unknownBuildTaskId")}),
        "invalid_input": _extra_request({"taskId": "not-a-build-task"}),
        "boundary": _extra_request({"taskId": _fx("cancelUserBuildCompletedId")}),
        "business_assertion": _extra_request({"taskId": _fx("cancelUserBuildBusinessId")}),
        "concurrency_failure": _extra_request({"taskId": _fx("cancelUserBuildConcurrentId")}),
    },
    "retryUserDatasetBuild": {
        "normal": _extra_request({"taskId": _fx("retryUserBuildNormalId")}),
        "missing_required": _extra_request({"taskId": _fx("unknownBuildTaskId")}),
        "invalid_input": _extra_request({"taskId": "not-a-build-task"}),
        "boundary": _extra_request({"taskId": _fx("retryUserBuildBoundaryId")}),
        "business_assertion": _extra_request({"taskId": _fx("retryUserBuildBusinessId")}),
        "concurrency_failure": _extra_request({"taskId": _fx("retryUserBuildConcurrentId")}),
    },
    "listUserTrainingExperiments": {
        "normal": _extra_request(),
        "missing_required": _extra_request(),
        "invalid_input": _extra_request(),
        "boundary": _extra_request(query={"limit": 0}),
        "business_assertion": _extra_request(query={"limit": 1, "offset": 0}),
        "concurrency_failure": _extra_request(),
    },
    "createUserTrainingExperiment": {
        "normal": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "logistic-regression-l2-v1"}],
            "metricSet": "metric-set-v2",
        }),
        "missing_required": _extra_request(json_body={
            "methods": [{"method": "logistic-regression-l2-v1"}],
            "metricSet": "metric-set-v2",
        }),
        "invalid_input": _extra_request(json_body={
            "datasetVersion": {"invalid": True},
            "methods": [{"method": "logistic-regression-l2-v1"}],
        }),
        "boundary": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "not-a-method"}],
            "metricSet": "metric-set-v2",
        }),
        "business_assertion": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "decision-tree-v1"}],
            "metricSet": "metric-set-v2",
        }),
        "concurrency_failure": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "gradient-boosting-v1"}],
            "metricSet": "metric-set-v2",
        }),
    },
    "getUserTrainingExperiment": {
        "normal": _extra_request({"experimentId": _fx("experimentId")}),
        "missing_required": _extra_request({"experimentId": _fx("unknownExperimentId")}),
        "invalid_input": _extra_request({"experimentId": "not-an-experiment"}),
        "boundary": _extra_request({"experimentId": _fx("outsiderExperimentId")}),
        "business_assertion": _extra_request({"experimentId": _fx("experimentId")}),
        "concurrency_failure": _extra_request({"experimentId": _fx("experimentId")}),
    },
    "getUserTrainingExperimentComparison": {
        "normal": _extra_request({"experimentId": _fx("experimentId")}),
        "missing_required": _extra_request({"experimentId": _fx("unknownExperimentId")}),
        "invalid_input": _extra_request({"experimentId": "not-an-experiment"}),
        "boundary": _extra_request({"experimentId": _fx("outsiderExperimentId")}),
        "business_assertion": _extra_request({"experimentId": _fx("experimentId")}),
        "concurrency_failure": _extra_request({"experimentId": _fx("experimentId")}),
    },
    "registerUserTrainingExperiment": {
        "normal": _extra_request({"experimentId": _fx("registerExpNormalExperimentId")}),
        "missing_required": _extra_request({"experimentId": _fx("unknownExperimentId")}),
        "invalid_input": _extra_request({"experimentId": "not-an-experiment"}),
        "boundary": _extra_request({"experimentId": _fx("registerExpBoundaryExperimentId")}),
        "business_assertion": _extra_request({"experimentId": _fx("registerExpBusinessExperimentId")}),
        "concurrency_failure": _extra_request({"experimentId": _fx("registerExpConcurrentExperimentId")}),
    },
    "cancelUserTrainingTask": {
        "normal": _extra_request({"taskId": _fx("cancelUserTaskNormalId")}),
        "missing_required": _extra_request({"taskId": _fx("unknownTaskId")}),
        "invalid_input": _extra_request({"taskId": "not-a-training-task"}),
        "boundary": _extra_request({"taskId": _fx("cancelUserTaskCompletedId")}),
        "business_assertion": _extra_request({"taskId": _fx("cancelUserTaskBusinessId")}),
        "concurrency_failure": _extra_request({"taskId": _fx("cancelUserTaskConcurrentId")}),
    },
    "retryUserTrainingTask": {
        "normal": _extra_request({"taskId": _fx("retryUserTaskNormalId")}),
        "missing_required": _extra_request({"taskId": _fx("unknownTaskId")}),
        "invalid_input": _extra_request({"taskId": "not-a-training-task"}),
        "boundary": _extra_request({"taskId": _fx("retryUserTaskBoundaryId")}),
        "business_assertion": _extra_request({"taskId": _fx("retryUserTaskBusinessId")}),
        "concurrency_failure": _extra_request({"taskId": _fx("retryUserTaskConcurrentId")}),
    },
    "createTrainingExperiment": {
        "normal": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "random-forest-v1"}],
            "metricSet": "metric-set-v2",
        }),
        "missing_required": _extra_request(json_body={
            "methods": [{"method": "logistic-regression-l2-v1"}],
            "metricSet": "metric-set-v2",
        }),
        "invalid_input": _extra_request(json_body={
            "datasetVersion": {"invalid": True},
            "methods": [{"method": "logistic-regression-l2-v1"}],
        }),
        "boundary": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "not-a-method"}],
            "metricSet": "metric-set-v2",
        }),
        "business_assertion": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "gaussian-naive-bayes-v1"}],
            "metricSet": "metric-set-v2",
        }),
        "concurrency_failure": _extra_request(json_body={
            "datasetVersion": _fx("trainingDatasetVersion"),
            "methods": [{"method": "gradient-boosting-v1"}],
            "metricSet": "metric-set-v2",
        }),
    },
    "getTrainingExperiment": {
        "normal": _extra_request({"experimentId": _fx("experimentId")}),
        "missing_required": _extra_request({"experimentId": _fx("unknownExperimentId")}),
        "invalid_input": _extra_request({"experimentId": "not-an-experiment"}),
        "boundary": _extra_request({"experimentId": _fx("failedExperimentId")}),
        "business_assertion": _extra_request({"experimentId": _fx("experimentId")}),
        "concurrency_failure": _extra_request({"experimentId": _fx("experimentId")}),
    },
    "getTrainingExperimentComparison": {
        "normal": _extra_request({"experimentId": _fx("experimentId")}),
        "missing_required": _extra_request({"experimentId": _fx("unknownExperimentId")}),
        "invalid_input": _extra_request({"experimentId": "not-an-experiment"}),
        "boundary": _extra_request({"experimentId": _fx("failedExperimentId")}),
        "business_assertion": _extra_request({"experimentId": _fx("experimentId")}),
        "concurrency_failure": _extra_request({"experimentId": _fx("experimentId")}),
    },
    "getUserDataset": {
        "normal": _extra_request({"version": _fx("datasetVersion")}),
        "missing_required": _extra_request({"version": "missing-dataset-version"}),
        "invalid_input": _extra_request({"version": "not-a-registered-version"}),
        "boundary": _extra_request({"version": _fx("userQualityForeignVersion")}),
        "business_assertion": _extra_request({"version": _fx("curationSourceVersion")}),
        "concurrency_failure": _extra_request({"version": _fx("datasetVersion")}),
    },
    "getUserDatasetRows": {
        "normal": _extra_request({"version": _fx("curationSourceVersion")}),
        "missing_required": _extra_request({"version": "missing-dataset-version"}),
        "invalid_input": _extra_request(
            {"version": _fx("curationSourceVersion")}, query={"limit": 0},
        ),
        "boundary": _extra_request(
            {"version": _fx("curationSourceVersion")}, query={"offset": 29, "limit": 1},
        ),
        "business_assertion": _extra_request(
            {"version": _fx("curationSourceVersion")}, query={"offset": 0, "limit": 5},
        ),
        "concurrency_failure": _extra_request({"version": _fx("curationSourceVersion")}),
    },
    "listUserDatasets": {
        "normal": _extra_request(),
        "missing_required": _extra_request(),
        "invalid_input": _extra_request(),
        "boundary": _extra_request(query={"scope": "mine"}),
        "business_assertion": _extra_request(query={"scope": "usable"}),
        "concurrency_failure": _extra_request(),
    },
    "getProjectAnalysisDataset": {
        "normal": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("syncId")}),
        "missing_required": _extra_request(
            {"repositoryId": _fx("unknownRepositoryId"), "syncId": _fx("syncId")},
        ),
        "invalid_input": _extra_request({"repositoryId": "bad", "syncId": _fx("unknownSyncId")}),
        "boundary": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("baseSyncId")}),
        "business_assertion": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("syncId")}),
        "concurrency_failure": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("syncId")}),
    },
    "exportProjectAnalysisDataset": {
        "normal": _extra_request({
            "repositoryId": _fx("repositoryId"), "syncId": _fx("syncId"), "format": "zip",
        }),
        "missing_required": _extra_request({
            "repositoryId": _fx("unknownRepositoryId"), "syncId": _fx("syncId"), "format": "zip",
        }),
        "invalid_input": _extra_request({
            "repositoryId": _fx("repositoryId"), "syncId": _fx("syncId"), "format": "json",
        }),
        "boundary": _extra_request({
            "repositoryId": _fx("repositoryId"), "syncId": _fx("baseSyncId"), "format": "zip",
        }),
        "business_assertion": _extra_request({
            "repositoryId": _fx("repositoryId"), "syncId": _fx("syncId"), "format": "zip",
        }),
        "concurrency_failure": _extra_request({
            "repositoryId": _fx("repositoryId"), "syncId": _fx("syncId"), "format": "zip",
        }),
    },
    "getProjectAnalysisDatasetSzzFlow": {
        "normal": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("syncId")}),
        "missing_required": _extra_request({
            "repositoryId": _fx("unknownRepositoryId"), "syncId": _fx("syncId"),
        }),
        "invalid_input": _extra_request({
            "repositoryId": _fx("repositoryId"), "syncId": _fx("syncId"),
        }, query={"offset": -1}),
        "boundary": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("baseSyncId")}),
        "business_assertion": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("syncId")}),
        "concurrency_failure": _extra_request({"repositoryId": _fx("repositoryId"), "syncId": _fx("syncId")}),
    },
}


# 与 SCENARIOS 顺序一致的场景元组，供状态码表按位置打包。
ALL_SCENARIOS = ("normal", "missing_required", "invalid_input", "boundary", "business_assertion", "concurrency_failure")


# 把六个场景的预期状态码列表依次打包为字典，减少扩展状态码表的重复书写。
def _status_row(normal, missing, invalid, boundary, business, concurrent):
    return dict(zip(ALL_SCENARIOS, (normal, missing, invalid, boundary, business, concurrent)))


# 扩展接口逐接口逐场景的预期状态码覆盖表（比 OpenAPI 通用推导更精确）。
EXTRA_STATUSES = {
    "userLogin": _status_row([200], [401], [401], [401], [200], [200]),
    "userLogout": _status_row([204], [204], [204], [204], [204], [204]),
    "registerUser": _status_row([201], [422], [422], [422], [201], [201, 409]),
    "changeUserPassword": _status_row([200], [422], [401], [422], [200], [200, 401]),
    "getUserSession": _status_row([200], [200], [200], [200], [200], [200]),
    "getUserProfile": _status_row([200], [401], [401], [401], [200], [200]),
    "updateUserProfile": _status_row([200], [200], [422], [422], [200], [200]),
    "linkUserGithub": _status_row([200], [401], [401], [409], [200], [200]),
    "listUserModels": _status_row([200], [401], [401], [200], [200], [200]),
    "getHealth": _status_row([200], [200], [200], [200], [200], [200]),
    "deleteRepository": _status_row([204], [404], [404], [409], [204], [204, 404]),
    "updateRepository": _status_row([200], [422], [422], [409], [200], [200]),
    "listRepositorySyncHistory": _status_row([200], [404], [422], [200], [200], [200]),
    "deleteRepositorySync": _status_row([204], [404], [404], [409], [204], [204, 404]),
    "getPRCandidates": _status_row([200], [404], [404], [200], [200], [200]),
    "analyzePRCandidates": _status_row([200], [422], [422], [200], [200], [200]),
    "getResearchLineModel": _status_row([200], [200], [422], [200], [200], [200]),
    "scoreResearchLineModel": _status_row([200], [422], [422], [422], [200], [200]),
    "previewCurationVersion": _status_row([200], [422], [422], [422], [200], [200]),
    "deriveCurationVersion": _status_row([200], [422], [422], [422], [200], [200]),
    "compareCurationVersions": _status_row([200], [422], [422], [422], [200], [200]),
    "exportCurationVersion": _status_row([200], [422], [422], [200], [200], [200]),
    "updateDatasetSharing": _status_row([200], [422], [422], [409], [200], [200]),
    "previewUserDatasetCuration": _status_row([200], [422], [422], [403], [200], [200]),
    "deriveUserDatasetCuration": _status_row([200], [422], [422], [403], [200], [200]),
    "exportUserDataset": _status_row([200], [404], [404], [403], [200], [200]),
    "deleteUserDataset": _status_row([200], [404], [403], [403], [200], [200, 404]),
    "previewUserDatasetSplit": _status_row([200], [404], [422], [403], [200], [200]),
    "importUserDatasetCsv": _status_row([201], [422], [422], [201], [201], [201]),
    "importUserDatasetZip": _status_row([201], [422], [422], [200], [201], [200, 201]),
    "startUserDatasetImport": _status_row([202], [422], [422], [202], [202], [202]),
    "listUserDatasetImports": _status_row([200], [401], [401], [200], [200], [200]),
    "getUserDatasetImport": _status_row([200], [404], [404], [404], [200], [200]),
    "listUserDatasetBuilds": _status_row([200], [401], [401], [422], [200], [200]),
    "createUserDatasetBuild": _status_row([202], [422], [422], [422], [202], [200, 202]),
    "getUserDatasetBuild": _status_row([200], [404], [404], [404], [200], [200]),
    "cancelUserDatasetBuild": _status_row([200], [404], [404], [409], [200], [200]),
    "retryUserDatasetBuild": _status_row([202], [404], [404], [409], [202], [200, 202]),
    "listUserTrainingExperiments": _status_row([200], [401], [401], [422], [200], [200]),
    "createUserTrainingExperiment": _status_row([202], [422], [422], [404], [202], [200, 202]),
    "getUserTrainingExperiment": _status_row([200], [404], [404], [404], [200], [200]),
    "getUserTrainingExperimentComparison": _status_row([200], [404], [404], [404], [200], [200]),
    "registerUserTrainingExperiment": _status_row([200], [404], [404], [200], [200], [200]),
    "cancelUserTrainingTask": _status_row([200], [404], [404], [409], [200], [200]),
    "retryUserTrainingTask": _status_row([202], [404], [404], [409], [202], [200, 202]),
    "createTrainingExperiment": _status_row([202], [422], [422], [404], [202], [200, 202]),
    "getTrainingExperiment": _status_row([200], [404], [404], [200], [200], [200]),
    "getTrainingExperimentComparison": _status_row([200], [404], [404], [200], [200], [200]),
    "getUserDataset": _status_row([200], [404], [404], [403], [200], [200]),
    "getUserDatasetRows": _status_row([200], [404], [422], [200], [200], [200]),
    "listUserDatasets": _status_row([200], [401], [401], [200], [200], [200]),
    "getProjectAnalysisDataset": _status_row([200], [404], [404], [200], [200], [200]),
    "exportProjectAnalysisDataset": _status_row([200], [404], [422], [200], [200], [200]),
    "getProjectAnalysisDatasetSzzFlow": _status_row([200], [404], [422], [200], [200], [200]),
}


# 在扩展请求表中查找指定接口/场景的显式请求，找不到返回 None。
def _extra_scenario_request(operation_id: str, scenario: str) -> dict | None:
    if operation_id in AUTH_EXTRA_REQUESTS:
        return _extra_request(
            json_body=copy.deepcopy(AUTH_EXTRA_REQUESTS[operation_id][scenario]),
        )
    for table in (REPO_EXTRA_REQUESTS, CURATION_EXTRA_REQUESTS):
        if operation_id in table:
            return copy.deepcopy(table[operation_id][scenario])
    if operation_id == "userLogout":
        return _extra_request()
    if operation_id == "getUserSession":
        return _extra_request()
    if operation_id == "getUserProfile":
        return _extra_request()
    if operation_id == "linkUserGithub":
        return _extra_request()
    if operation_id == "listUserModels":
        return _extra_request()
    if operation_id == "getHealth":
        return _extra_request()
    return None


# 从 OpenAPI 提取全部接口清单（operationId、方法、路径、角色、是否管理员认证、
# 风险领域与风险等级），按路径与方法排序，并校验 operationId 唯一。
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


# 按路径关键字把接口归入风险领域（解释、同步控制、训练、模型库、PR 分析、数据集导入、认证权限等）。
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


# 质量报告读取接口的专用断言：报告身份与 schema、维度/检查项数量、来源版本对比或业务错误码。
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


# 模型校准接口的专用断言：派生模型身份、父模型关联、校准格式/方法/候选与指标范围，
# 错误时断言业务错误码（权限、资格、模型不存在等）。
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


# 判断是否为非布尔的有限数值（排除 True/False、NaN、Inf）。
def _finite_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


# 独立复核行级排序响应：按固定规则从行分数与文件证据重算档位、并列组大小、
# 跨文件计数与固定 patch 新增行，返回问题列表（空表示通过）。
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


# 行级排序接口六场景断言生成：成功断言快照/同步/模型身份、母数与分档契约，错误断言业务错误码。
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


# 把数值规整为可比较的 int/float（拒绝布尔与 NaN/Inf 等非有限值）。
def _review_number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        return None
    return int(value) if float(value).is_integer() else float(value)


# 以相对/绝对容差 1e-9 比较两个数是否视为相同（布尔值不参与数值容差）。
def _review_same_number(left, right) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return False
    if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
        return left == right
    return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)


# 校验单条审查建议：来源与模板版本、贡献方向与符号、理由文本中的数值、解释方法一致性等。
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


# 校验建议响应中的缺陷类型对象：状态、范围与 path 自洽、类型集合范围及与期望摘要的一致性。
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


# 独立复核提交级审查建议响应（仓库/同步/提交身份、已保存解释来源、贡献方向、
# 来源边界、模板字段与缺陷类型范围），返回问题列表。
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


# 审查建议接口六场景断言生成：成功断言已保存解释与模板来源夹具，错误断言业务错误码。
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


# 判定并发两次只读响应正文相同，且核对表的集合恰为操作固定预期集合、前后行数不变。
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


# 统计只读操作执行前后指定数据表的行数；未登记的表名直接报错，避免漏核对或核对错表。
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


# DeepSeek 密钥与 AI 审查接口六场景断言生成：成功时断言脱敏展示、持久化、
# 调用契约与单请求去重，错误时断言业务错误码，并始终检查明文密钥不外泄。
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


# 断言统一入口：按接口分派到专用断言生成器（扩展接口、DeepSeek/AI、校准、行级排序、审查建议），
# 其余接口按状态码生成通用断言（状态码、错误封装、schema 字段、业务身份、状态迁移、并发观察）。
def _assertions_for(
    document: dict,
    entry: dict,
    scenario: str,
    status: int,
    statuses: list[int],
    request: dict | None = None,
) -> list[dict]:
    operation = entry["operation"]
    if entry["operationId"] in EXTRA_STATUSES:
        return _extra_assertions(
            document, entry, scenario, status, statuses, request,
        )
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


# 以下 _st/_schema_assertion/_err/_eq/_present/_list_* 等是构造断言字典的简写工具，减少样板代码。
def _st(status, statuses):
    return {"kind": "status", "expected": status, "statuses": statuses}


def _schema_assertion(document, entry, status):
    fields = _response_fields(document, entry["operation"], status)
    return [{"kind": "schema_fields", "fields": fields}] if fields else []


def _err(code=None):
    result = [{"kind": "error_envelope", "codePresent": True, "requestIdMatches": True}]
    if code is not None:
        result.append({"kind": "error_code", "value": code})
    return result


def _eq(path, value):
    return {"kind": "field_equals", "path": path, "value": value}


def _present(*paths):
    return {"kind": "field_present", "paths": list(paths)}


def _list_contains(path, match, minimum=1):
    return {"kind": "list_contains", "path": path, "match": match, "minimum": minimum}


def _list_length(path, value):
    return {"kind": "list_length", "path": path, "value": value}


def _list_min_length(path, minimum):
    return {"kind": "list_min_length", "path": path, "minimum": minimum}


def _followup(path, checks, *, method="GET", query=None):
    return {"kind": "followup", "method": method, "path": path,
            "query": dict(query or {}), "checks": list(checks)}


def _c_status(*statuses):
    return {"op": "status", "statuses": list(statuses)}


def _c_eq(path, value):
    return {"op": "field_equals", "path": path, "value": value}


def _c_present(*paths):
    return {"op": "field_present", "paths": list(paths)}


def _c_minlen(path, minimum):
    return {"op": "list_min_length", "path": path, "minimum": minimum}


def _c_contains(path, match, minimum=1):
    return {"op": "list_contains", "path": path, "match": match, "minimum": minimum}


def _c_numrange(path, minimum=None, maximum=None):
    return {"op": "number_range", "path": path, "minimum": minimum, "maximum": maximum}


def _c_len(path, value):
    return {"op": "list_length", "path": path, "value": value}


# 扩展接口断言的分类分派：认证类、仓库/PR/行级模型类、数据集与训练类。
def _extra_assertions(document, entry, scenario, status, statuses, request):
    operation_id = entry["operationId"]
    if operation_id in AUTH_EXTRA_REQUESTS or operation_id in {
        "userLogout", "getUserSession", "getUserProfile", "linkUserGithub",
        "listUserModels", "getHealth",
    }:
        return _extra_auth_assertions(document, entry, scenario, status, statuses)
    if operation_id in REPO_EXTRA_REQUESTS or operation_id in {
        "getPRCandidates", "analyzePRCandidates",
        "getResearchLineModel", "scoreResearchLineModel",
        "getUserDataset", "getUserDatasetRows", "listUserDatasets",
        "getProjectAnalysisDataset", "exportProjectAnalysisDataset",
        "getProjectAnalysisDatasetSzzFlow",
    }:
        return _extra_repo_assertions(document, entry, scenario, status, statuses)
    return _extra_dataset_training_assertions(
        document, entry, scenario, status, statuses)


# 认证与个人资料类扩展接口的逐场景断言（状态码、错误码、字段值、会话失效与并发注册唯一账号等）。
def _extra_auth_assertions(document, entry, scenario, status, statuses):
    operation_id = entry["operationId"]
    base_schema = _schema_assertion(document, entry, status)
    if operation_id == "userLogin":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("AUTH_INVALID")]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["authenticated", "username"]},
                _followup("/api/user/session", [
                    _c_status(200),
                    _c_eq("authenticated", True),
                    _c_eq("username", _fx("loginUserUsername")),
                ]),
            ]
        result = [
            _st(status, statuses), *base_schema,
            _eq("authenticated", True),
            _eq("username", _fx("loginUserUsername")),
            _followup("/api/user/session", [
                _c_status(200),
                _c_eq("authenticated", True),
                _c_eq("username", _fx("loginUserUsername")),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "userLogout":
        result = [_st(status, statuses),
                  {"kind": "session_invalidated", "path": "/api/user/session"}]
        if scenario == "business_assertion":
            result.append(_followup("/api/v1/user/profile", [
                _c_status(401),
                {"op": "error_envelope", "code": "AUTH_REQUIRED"},
            ]))
        if scenario == "concurrency_failure":
            result.append({"kind": "parallel_requests", "minimum": 2})
        return result
    if operation_id == "registerUser":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "single_user_account",
                 "username": _fx("registerConcurrentUsername"),
                 "createdStatus": 201, "conflictCode": "USERNAME_TAKEN"},
                _eq("username", _fx("registerConcurrentUsername")),
            ]
        username = _fx(
            "registerNormalUsername" if scenario == "normal" else "registerBusinessUsername")
        result = [
            _st(status, statuses), *base_schema,
            _eq("authenticated", True), _eq("username", username),
            _followup("/api/user/session", [
                _c_status(200), _c_eq("authenticated", True), _c_eq("username", username),
            ]),
        ]
        if scenario == "business_assertion":
            result.append(_followup("/api/v1/user/profile", [
                _c_status(200), _c_eq("username", username),
            ]))
        return result
    if operation_id == "changeUserPassword":
        if scenario in {"missing_required", "boundary"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "invalid_input":
            return [
                _st(status, statuses), *_err("AUTH_INVALID"),
                {"kind": "password_state",
                 "username": _fx("changePasswordSharedUsername"),
                 "oldPassword": _fx("changePasswordSharedOldPassword"),
                 "newPassword": "valid-new-password",
                 "oldMatches": True, "newMatches": False},
            ]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                _eq("username", _fx("changePasswordConcurrentUsername")),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "parallel_password_change",
                 "username": _fx("changePasswordConcurrentUsername"),
                 "oldPassword": _fx("changePasswordConcurrentOldPassword"),
                 "newPassword": _fx("changePasswordConcurrentNewPassword")},
            ]
        suffix = "Normal" if scenario == "normal" else "Business"
        username = _fx(f"changePassword{suffix}Username")
        result = [
            _st(status, statuses), *base_schema,
            _eq("authenticated", True), _eq("username", username),
            {"kind": "password_state", "username": username,
             "oldPassword": _fx(f"changePassword{suffix}OldPassword"),
             "newPassword": _fx(f"changePassword{suffix}NewPassword"),
             "oldMatches": False, "newMatches": True},
            _followup("/api/v1/user/profile", [
                _c_status(200), _c_eq("username", username),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "getUserSession":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            result = [_st(status, statuses), *base_schema,
                      _eq("authenticated", False), _eq("username", None)]
            if scenario == "concurrency_failure":
                pass
            return result
        result = [
            _st(status, statuses), *base_schema,
            _eq("authenticated", True), _eq("username", _fx("userUsername")),
        ]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "getUserProfile":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("AUTH_REQUIRED")]
        result = [
            _st(status, statuses), *base_schema,
            _eq("username", _fx("profileUserUsername")),
            _eq("displayName", _fx("profileDisplayName")),
            _eq("datasetCount", _fx("profileDatasetCount")),
            _eq("modelCount", _fx("profileModelCount")),
            _eq("experimentCount", _fx("profileExperimentCount")),
            _eq("github.connected", False),
            _eq("github.login", None),
        ]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "updateUserProfile":
        if scenario in {"invalid_input", "boundary"}:
            initial = ("无效初始" if scenario == "invalid_input" else "边界初始")
            username = _fx(
                "profileUpdateInvalidUsername" if scenario == "invalid_input"
                else "profileUpdateBoundaryUsername")
            return [
                _st(status, statuses), *_err("INPUT_INVALID"),
                _followup("/api/v1/user/profile", [
                    _c_status(200), _c_eq("displayName", initial),
                ]),
            ]
        if scenario == "missing_required":
            username = _fx("profileUpdateMissingUsername")
            return [
                _st(status, statuses), *base_schema,
                _eq("displayName", None),
                _followup("/api/v1/user/profile", [
                    _c_status(200), _c_eq("username", username),
                    _c_eq("displayName", None),
                ]),
            ]
        if scenario == "concurrency_failure":
            username = _fx("profileUpdateConcurrentUsername")
            return [
                _st(status, statuses), *base_schema,
                _eq("username", username), _eq("displayName", "集成并发名称"),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["username", "displayName"]},
                _followup("/api/v1/user/profile", [
                    _c_status(200), _c_eq("displayName", "集成并发名称"),
                ]),
            ]
        suffix = "Normal" if scenario == "normal" else "Business"
        username = _fx(f"profileUpdate{suffix}Username")
        display = "集成正常名称" if scenario == "normal" else "集成业务名称"
        return [
            _st(status, statuses), *base_schema,
            _eq("username", username), _eq("displayName", display),
            _followup("/api/v1/user/profile", [
                _c_status(200), _c_eq("username", username),
                _c_eq("displayName", display),
            ]),
        ]
    if operation_id == "linkUserGithub":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("AUTH_REQUIRED")]
        if scenario == "boundary":
            return [
                _st(status, statuses), *_err("GITHUB_CONNECTION_REQUIRED"),
                _followup("/api/v1/user/profile", [
                    _c_status(200), _c_eq("github.connected", False),
                ]),
            ]
        if scenario == "concurrency_failure":
            login = _fx("githubConcurrentLogin")
            return [
                _st(status, statuses), *base_schema,
                _eq("connected", True), _eq("login", login),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["connected", "login"]},
                _followup("/api/v1/user/profile", [
                    _c_status(200), _c_eq("github.login", login),
                ]),
            ]
        suffix = "Normal" if scenario == "normal" else "Business"
        login = _fx(f"github{suffix}Login")
        return [
            _st(status, statuses), *base_schema,
            _eq("connected", True), _eq("login", login),
            _followup("/api/v1/user/profile", [
                _c_status(200), _c_eq("github.connected", True),
                _c_eq("github.login", login),
            ]),
        ]
    if operation_id == "listUserModels":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("AUTH_REQUIRED")]
        result = [_st(status, statuses), *base_schema]
        if scenario == "business_assertion":
            result.append(_list_contains(
                "models", {"modelId": _fx("calibrationUserNormalParentId"), "mine": True}))
        else:
            result.append(_list_contains(
                "models", {"modelId": _fx("modelId"), "mine": False, "shared": True}))
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "getHealth":
        result = [_st(status, statuses), *base_schema, _eq("status", "ok")]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    raise AssertionError(operation_id)


# 构造二进制 ZIP 下载契约断言：Content-Disposition 需包含的文件名、必需成员与禁止成员。
def _zip_contract(disposition_includes, members, forbidden=()):
    return {
        "kind": "binary_zip_contract",
        "dispositionIncludes": disposition_includes,
        "members": list(members),
        "forbiddenMembers": list(forbidden),
    }


# 构造“先发跟进 GET 请求再检查结果”的 followup 断言快捷函数。
def _repo_followup(path, checks, query=None):
    return _followup(path, checks, query=query)


# 仓库、同步、PR、行级模型与项目分析数据集类扩展接口的逐场景断言。
def _extra_repo_assertions(document, entry, scenario, status, statuses):
    operation_id = entry["operationId"]
    base_schema = _schema_assertion(document, entry, status)
    if operation_id == "deleteRepository":
        if scenario == "missing_required" or scenario == "invalid_input":
            return [_st(status, statuses), *_err("REPOSITORY_UNKNOWN")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("CONFLICT_ACTIVE_SYNC")]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "concurrent_delete", "successStatuses": [204],
                 "absentStatuses": [404],
                 "followupPath": "/api/v1/repositories/" + _fx("deleteRepoConcurrentId"),
                 "followupStatuses": [404]},
            ]
        key = ("deleteRepoNormalId" if scenario == "normal" else "deleteRepoBusinessId")
        result = [
            _st(status, statuses),
            _followup("/api/v1/repositories/" + _fx(key), [_c_status(404)]),
        ]
        if scenario == "business_assertion":
            result.append(_followup(
                "/api/v1/repository-syncs/" + _fx("deleteRepoBusinessSyncId"),
                [_c_status(404)],
            ))
        return result
    if operation_id == "updateRepository":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("CONFLICT_ACTIVE_SYNC")]
        if scenario == "concurrency_failure":
            repo_id = _fx("updateRepoConcurrentId")
            return [
                _st(status, statuses), *base_schema,
                _eq("repositoryId", repo_id), _eq("displayName", "集成并发项目"),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["repositoryId", "displayName"]},
                _followup("/api/v1/repositories/" + repo_id, [
                    _c_status(200), _c_eq("displayName", "集成并发项目"),
                ]),
            ]
        suffix = "Normal" if scenario == "normal" else "Business"
        repo_id = _fx(f"updateRepo{suffix}Id")
        display = "集成项目正常" if scenario == "normal" else "集成业务项目"
        result = [
            _st(status, statuses), *base_schema,
            _eq("repositoryId", repo_id), _eq("displayName", display),
            _followup("/api/v1/repositories/" + repo_id, [
                _c_status(200), _c_eq("displayName", display),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "listRepositorySyncHistory":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("REPOSITORY_UNKNOWN")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        result = [
            _st(status, statuses), *base_schema,
            _eq("repositoryId", _fx("repositoryId")),
        ]
        if scenario == "boundary":
            result.extend([
                _eq("limit", 1), _eq("offset", 0),
                {"kind": "number_range", "path": "total", "minimum": 2},
                _list_length("syncs", 1),
            ])
            return result
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
                _list_contains("syncs", {"syncId": _fx("syncId")}),
            ])
            return result
        result.extend([
            {"kind": "number_range", "path": "total", "minimum": 2},
            _list_contains("syncs", {"syncId": _fx("syncId")}),
            _list_contains("syncs", {"syncId": _fx("baseSyncId")}),
        ])
        if scenario == "business_assertion":
            result.extend([_eq("limit", 20), _eq("offset", 0),
                           _list_length("syncs", 2)])
        return result
    if operation_id == "deleteRepositorySync":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("CONFLICT_ACTIVE_SYNC")]
        if scenario == "concurrency_failure":
            sync_id = _fx("deleteSyncConcurrentId")
            return [
                _st(status, statuses),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "concurrent_delete", "successStatuses": [204],
                 "absentStatuses": [404],
                 "followupPath": "/api/v1/repository-syncs/" + sync_id,
                 "followupStatuses": [404]},
            ]
        sync_id = _fx("deleteSyncNormalId" if scenario == "normal" else "deleteSyncBusinessId")
        result = [
            _st(status, statuses),
            _followup("/api/v1/repository-syncs/" + sync_id, [_c_status(404)]),
        ]
        if scenario == "business_assertion":
            result.append(_followup(
                "/api/v1/repository-syncs/" + sync_id + "/commits",
                [_c_status(404)],
            ))
        return result
    if operation_id == "getPRCandidates":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [
                _st(status, statuses), *base_schema,
                _eq("snapshotId", _fx("candidateEmptySnapshotId")),
                _eq("coverage", None), _eq("candidates", []), _eq("ruleSets", []),
            ]
        snapshot = _fx(
            "candidateNormalSnapshotId" if scenario != "business_assertion"
            else "candidateBusinessSnapshotId")
        result = [
            _st(status, statuses), *base_schema,
            {"kind": "pr_candidates_contract",
             "snapshotId": snapshot,
             "path": _fx("candidatePath"),
             "ruleId": _fx("candidateRuleId"),
             "line": _fx("candidateLine"),
             "ruleVersion": _fx("candidateRuleVersion")},
        ]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "analyzePRCandidates":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [
                _st(status, statuses), *base_schema,
                _eq("snapshotId", _fx("candidateEmptySnapshotId")),
                _eq("coverage.side", "head"),
                _eq("coverage.files", []),
                _eq("candidates", []), _eq("ruleSets", []),
            ]
        snapshot_key = {
            "normal": "candidateNormalSnapshotId",
            "business_assertion": "candidateBusinessSnapshotId",
            "concurrency_failure": "candidateConcurrentSnapshotId",
        }[scenario]
        result = [
            _st(status, statuses), *base_schema,
            {"kind": "pr_candidates_contract",
             "snapshotId": _fx(snapshot_key),
             "path": _fx("candidatePath"),
             "ruleId": _fx("candidateRuleId"),
             "line": _fx("candidateLine"),
             "ruleVersion": _fx("candidateRuleVersion"),
             "coverageSide": "head"},
            _followup("/api/v1/pr-snapshots/" + _fx(snapshot_key) + "/candidates", [
                _c_status(200),
                _c_contains("candidates", {
                    "path": _fx("candidatePath"),
                    "ruleId": _fx("candidateRuleId"),
                    "line": _fx("candidateLine"),
                }),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity",
                 "paths": ["snapshotId", "candidates.0.ruleId"]},
            ])
        return result
    if operation_id == "getResearchLineModel":
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("LINE_PREVIEW_LANGUAGE")]
        if scenario == "boundary":
            return [
                _st(status, statuses), *base_schema,
                _eq("available", True),
                _eq("identity.id", _fx("lineModelJavaId")),
                _eq("artifactSha256", _fx("lineModelJavaSha")),
            ]
        result = [
            _st(status, statuses), *base_schema,
            _eq("available", True),
            _eq("identity.id", _fx("lineModelDefaultId")),
            _eq("artifactSha256", _fx("lineModelDefaultSha")),
        ]
        if scenario == "business_assertion":
            result.extend([
                _present("model", "features", "metrics", "training", "holdout",
                         "limits", "caveats", "coefficientCount"),
                {"kind": "number_range", "path": "coefficientCount", "minimum": 1},
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "scoreResearchLineModel":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("LINE_PREVIEW_LANGUAGE")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        java = scenario == "business_assertion"
        contract = {
            "kind": "line_score_contract",
            "language": "java" if java else "typescript",
            "count": 5 if java else 4,
            "skippedBlank": 0,
            "modelId": _fx("lineModelJavaId" if java else "lineModelDefaultId"),
            "modelSha256": _fx("lineModelJavaSha" if java else "lineModelDefaultSha"),
        }
        result = [_st(status, statuses), *base_schema, contract]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "getUserDataset":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_FORBIDDEN")]
        if scenario == "business_assertion":
            result = [
                _st(status, statuses), *base_schema,
                _eq("version", _fx("curationSourceVersion")),
                _eq("dataset", "integration-curation-source"),
                _eq("schema", "openstack-six-v1"),
                _eq("mine", True), _eq("shared", False),
                _present("featureFields", "quality", "file", "source"),
            ]
            return result
        result = [
            _st(status, statuses), *base_schema,
            _eq("version", _fx("datasetVersion")),
            _eq("mine", False), _eq("shared", True),
            _present("featureFields", "quality", "file", "source"),
        ]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "getUserDatasetRows":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        result = [
            _st(status, statuses), *base_schema,
            _eq("version", _fx("curationSourceVersion")),
            _eq("total", _fx("curationSourceRecords")),
        ]
        if scenario == "boundary":
            result.extend([
                _eq("offset", 29), _eq("limit", 1), _list_length("rows", 1),
            ])
        elif scenario == "business_assertion":
            result.extend([
                _eq("offset", 0), _eq("limit", 5), _list_length("rows", 5),
                _present("columns", "rows", "total"),
            ])
        else:
            result.extend([
                _eq("offset", 0), _eq("limit", 50),
                {"kind": "number_range", "path": "total", "minimum": 1},
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "listUserDatasets":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("AUTH_REQUIRED")]
        result = [_st(status, statuses), *base_schema]
        if scenario == "boundary":
            result.append(_list_contains(
                "datasets", {"version": _fx("curationSourceVersion"), "mine": True}))
        elif scenario == "business_assertion":
            result.extend([
                _list_contains("datasets", {
                    "version": _fx("curationSourceVersion"), "mine": True}),
                _list_contains("datasets", {
                    "version": _fx("datasetVersion"), "shared": True}),
            ])
        else:
            result.append(_list_contains(
                "datasets", {"version": _fx("datasetVersion"), "shared": True}))
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "getProjectAnalysisDataset":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("REPOSITORY_ANALYSIS_UNKNOWN")]
        sync_key = "baseSyncId" if scenario == "boundary" else "syncId"
        result = [
            _st(status, statuses), *base_schema,
            _eq("syncId", _fx(sync_key)),
            _eq("version", _fx("datasetVersion")),
            _eq("schema", "openstack-six-v1"),
            _present("datasetId", "quality", "file", "source"),
        ]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "exportProjectAnalysisDataset":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("REPOSITORY_ANALYSIS_UNKNOWN")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        contract = _zip_contract(
            [_fx("datasetVersion"), ".zip"],
            ["openstack.csv", _fx("datasetVersion") + ".json", "SHA256SUMS"],
        )
        result = [_st(status, statuses), contract]
        if scenario == "business_assertion":
            result.append({"kind": "content_type", "prefix": "application/zip"})
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "getProjectAnalysisDatasetSzzFlow":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("REPOSITORY_ANALYSIS_UNKNOWN")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        result = [
            _st(status, statuses), *base_schema,
            _eq("version", _fx("datasetVersion")),
            _present("available", "flow", "stats", "labelCounts", "defectTypes",
                     "windows", "evidence", "comparisons", "signals", "gaps"),
        ]
        if scenario == "business_assertion":
            result.append(_eq("schema", "dataset-szz-flow-v1"))
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    raise AssertionError(operation_id)


# 数据集整理“预览”类接口的断言模板：来源版本、配方哈希、包含/排除行数与阶段字段。
def _preview_assertions(prefix, scenario, status, statuses, base_schema):
    result = [
        _st(status, statuses), *base_schema,
        _eq("sourceVersion", _fx("curationSourceVersion")),
        _eq("recipeSha256", _fx(prefix + "Sha")),
        _eq("stats.includedRows", _fx(prefix + "Included")),
        _eq("stats.excludedRows", _fx(prefix + "Excluded")),
        _present("steps", "featureComparison", "recipe", "beforeStats", "stats"),
    ]
    if scenario == "concurrency_failure":
        result.extend([
            {"kind": "parallel_requests", "minimum": 2},
            {"kind": "no_side_effect", "forReadOnly": True},
        ])
    return result


# 数据集整理“派生”类接口的断言模板：派生版本、预览信息、created 标记与并发持久化身份。
def _derive_assertions(prefix, scenario, status, statuses, base_schema):
    result = [
        _st(status, statuses), *base_schema,
        _eq("dataset.version", _fx(prefix + "Version")),
        _eq("preview.sourceVersion", _fx("curationSourceVersion")),
        _eq("preview.recipeSha256", _fx(prefix + "Sha")),
        _eq("preview.stats.includedRows", _fx(prefix + "Included")),
        _eq("preview.stats.excludedRows", _fx(prefix + "Excluded")),
    ]
    if scenario != "concurrency_failure":
        result.append(_eq("dataset.created", True))
    if scenario == "concurrency_failure":
        result.extend([
            {"kind": "parallel_requests", "minimum": 2},
            {"kind": "persistent_identity", "paths": ["dataset.version"]},
            {"kind": "single_curated_dataset",
             "sourceVersion": _fx("curationSourceVersion"),
             "recipeSha256": _fx(prefix + "Sha"),
             "expectedVersion": _fx(prefix + "Version")},
        ])
    return result


# 数据集整理/共享/划分、导入导出、构建与训练类扩展接口的逐场景断言。
def _extra_dataset_training_assertions(document, entry, scenario, status, statuses):
    operation_id = entry["operationId"]
    base_schema = _schema_assertion(document, entry, status)
    if operation_id == "previewCurationVersion":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_INVALID")]
        prefix = ("curationAdminPreviewNormal" if scenario != "business_assertion"
                  else "curationAdminPreviewBusiness")
        return _preview_assertions(prefix, scenario, status, statuses, base_schema)
    if operation_id == "deriveCurationVersion":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_INVALID")]
        prefix = {
            "normal": "curationAdminDeriveNormal",
            "business_assertion": "curationAdminDeriveBusiness",
            "concurrency_failure": "curationAdminDeriveConcurrent",
        }[scenario]
        result = _derive_assertions(
            prefix, scenario, status, statuses, base_schema)
        if scenario == "business_assertion":
            result.append(_followup(
                "/api/admin/curation/compare",
                [
                    _c_status(200),
                    _c_eq("recipeSha256", _fx(prefix + "Sha")),
                ],
                query={
                    "source": _fx("curationSourceVersion"),
                    "derived": _fx(prefix + "Version"),
                },
            ))
        if scenario == "concurrency_failure":
            result.append(_followup(
                "/api/admin/curation/compare",
                [
                    _c_status(200),
                    _c_eq("recipeSha256", _fx(prefix + "Sha")),
                ],
                query={
                    "source": _fx("curationSourceVersion"),
                    "derived": _fx(prefix + "Version"),
                },
            ))
        return result
    if operation_id == "compareCurationVersions":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario in {"invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("DATASET_INVALID")]
        result = [
            _st(status, statuses), *base_schema,
            _eq("source.version", _fx("curationSourceVersion")),
            _eq("derived.version", _fx("curationAdminCompareDerivedVersion")),
            _eq("recipeSha256", _fx("curationAdminCompareSha")),
            _eq("decisions.includedRows", _fx("curationAdminCompareIncluded")),
            _eq("decisions.excludedRows", _fx("curationAdminCompareExcluded")),
            _present("source.quality", "derived.quality", "recipe", "decisions"),
        ]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "exportCurationVersion":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("DATASET_INVALID")]
        if scenario == "boundary":
            version = _fx("curationSourceVersion")
            contract = _zip_contract(
                [version, ".zip"],
                [_fx("curationSourceCsvName"), version + ".json", "SHA256SUMS"],
                forbidden=[version + ".curation.jsonl"],
            )
        else:
            version = _fx("curationAdminCompareDerivedVersion")
            contract = _zip_contract(
                [version, ".zip"],
                [version + ".csv", version + ".json",
                 version + ".curation.jsonl", "SHA256SUMS"],
            )
        result = [_st(status, statuses), contract]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "updateDatasetSharing":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_OWNED")]
        shared = scenario != "business_assertion"
        version = _fx("sharingFixtureVersion")
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                _eq("version", version), _eq("shared", True),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["version", "shared"]},
                {"kind": "dataset_shared_state", "version": version, "shared": True},
            ]
        result = [
            _st(status, statuses), *base_schema,
            _eq("version", version), _eq("shared", shared),
            {"kind": "dataset_shared_state", "version": version, "shared": shared},
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "previewUserDatasetCuration":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_FORBIDDEN")]
        prefix = ("curationUserPreviewNormal" if scenario != "business_assertion"
                  else "curationUserPreviewBusiness")
        result = _preview_assertions(
            prefix, scenario, status, statuses, base_schema)
        if scenario == "business_assertion":
            result.append(_followup(
                "/api/v1/user/datasets/" + _fx(prefix + "DerivedVersion"),
                [_c_status(404)],
            ))
        return result
    if operation_id == "deriveUserDatasetCuration":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_FORBIDDEN")]
        prefix = {
            "normal": "curationUserDeriveNormal",
            "business_assertion": "curationUserDeriveBusiness",
            "concurrency_failure": "curationUserDeriveConcurrent",
        }[scenario]
        result = _derive_assertions(
            prefix, scenario, status, statuses, base_schema)
        result.append(_followup(
            "/api/v1/user/datasets/" + _fx(prefix + "Version"),
            [
                _c_status(200),
                _c_eq("version", _fx(prefix + "Version")),
                _c_eq("mine", True),
            ],
        ))
        if scenario == "business_assertion":
            result.append(_followup(
                "/api/v1/user/datasets/" + _fx(prefix + "Version"),
                [
                    _c_status(200),
                    _c_present("curation"),
                    _c_eq("curation.recipeSha256", _fx(prefix + "Sha")),
                ],
            ))
        return result
    if operation_id == "exportUserDataset":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_FORBIDDEN")]
        version = _fx("curationSourceVersion")
        contract = _zip_contract(
            [version, ".zip"],
            [_fx("curationSourceCsvName"), version + ".json", "SHA256SUMS"],
            forbidden=[version + ".curation.jsonl"],
        )
        result = [_st(status, statuses), contract]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "deleteUserDataset":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario in {"invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("DATASET_FORBIDDEN")]
        if scenario == "concurrency_failure":
            version = _fx("deleteOwnConcurrentVersion")
            return [
                _st(status, statuses),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "concurrent_delete", "successStatuses": [200],
                 "absentStatuses": [404],
                 "followupPath": "/api/v1/user/datasets/" + version,
                 "followupStatuses": [404]},
            ]
        version = _fx(
            "deleteOwnNormalVersion" if scenario == "normal"
            else "deleteOwnBusinessVersion")
        result = [
            _st(status, statuses), *base_schema,
            _eq("deleted", version),
            _followup("/api/v1/user/datasets/" + version, [_c_status(404)]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "previewUserDatasetSplit":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("SPLIT_POLICY_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("DATASET_FORBIDDEN")]
        if scenario == "business_assertion":
            return [
                _st(status, statuses), *base_schema,
                _eq("datasetVersion", _fx("sharingFixtureVersion")),
                _eq("available", True),
                _eq("preset.id", "temporal-80-10-10"),
                _eq("partitions.train.records", _fx("splitTrainRecords")),
                _eq("partitions.validation.records", _fx("splitValidationRecords")),
                _eq("partitions.test.records", _fx("splitTestRecords")),
                _present("admission", "policy", "maturity", "partitions"),
            ]
        result = [
            _st(status, statuses), *base_schema,
            _eq("datasetVersion", _fx("sharingFixtureVersion")),
            _eq("available", True),
            _eq("preset.id", "temporal-70-15-15"),
            _eq("datasetRecords", _fx("splitDatasetRecords")),
            _eq("eligibleRecords", _fx("splitEligibleRecords")),
            _present("admission", "policy", "maturity", "partitions"),
        ]
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "importUserDatasetCsv":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            version = _fx("userImportBoundaryVersion")
            return [
                _st(status, statuses), *base_schema,
                _eq("version", version), _eq("mine", True),
                _followup("/api/v1/user/datasets/" + version, [
                    _c_status(200), _c_eq("version", version), _c_eq("mine", True),
                ]),
            ]
        if scenario == "concurrency_failure":
            version = _fx("userImportConcurrentVersion")
            return [
                _st(status, statuses), *base_schema,
                _eq("version", version), _eq("mine", True),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["version"]},
                _followup("/api/v1/user/datasets/" + version, [
                    _c_status(200), _c_eq("version", version), _c_eq("mine", True),
                ]),
            ]
        version = _fx(
            "userImportNormalVersion" if scenario == "normal"
            else "userImportBusinessVersion")
        result = [
            _st(status, statuses), *base_schema,
            _eq("version", version), _eq("mine", True),
            _followup("/api/v1/user/datasets/" + version, [
                _c_status(200), _c_eq("version", version), _c_eq("mine", True),
            ]),
        ]
        if scenario == "business_assertion":
            result.extend([
                _eq("dataset", "fixture-import-business"),
                _eq("source.publisher", "user-upload"),
                _followup("/api/v1/user/datasets/" + version + "/rows", [
                    _c_status(200),
                    _c_eq("total", _fx("userImportRowCount")),
                    _c_len("rows", 30),
                ]),
                {"kind": "state_transition", "mustBePersisted": True},
            ])
        return result
    if operation_id == "importUserDatasetZip":
        if scenario == "missing_required":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "invalid_input":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            version = _fx("userZipBoundaryVersion")
            return [
                _st(status, statuses), *base_schema,
                _eq("createdCount", 0),
                _list_length("datasets", 1),
                _eq("datasets.0.version", version),
                _followup("/api/v1/user/datasets/" + version, [
                    _c_status(200), _c_eq("mine", True),
                ]),
            ]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["datasets.0.version"]},
                _followup("/api/v1/user/datasets/{{response:datasets.0.version}}", [
                    _c_status(200), _c_eq("mine", True),
                ]),
            ]
        result = [
            _st(status, statuses), *base_schema,
            _eq("createdCount", 1),
            _list_length("datasets", 1),
            _eq("datasets.0.mine", True),
            _followup("/api/v1/user/datasets/{{response:datasets.0.version}}", [
                _c_status(200), _c_eq("mine", True),
            ]),
        ]
        if scenario == "business_assertion":
            result.append(_followup(
                "/api/v1/user/datasets/{{response:datasets.0.version}}/rows",
                [_c_status(200), _c_eq("total", _fx("userZipRowCount"))],
            ))
        return result
    if operation_id == "startUserDatasetImport":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                _eq("status", "queued"),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["taskId"]},
                _followup("/api/v1/user/dataset-imports/{{response:taskId}}",
                          [_c_status(200), _c_eq("status", "queued")]),
            ]
        if scenario == "boundary":
            return [
                _st(status, statuses), *base_schema,
                _eq("status", "queued"),
                _followup("/api/v1/user/dataset-imports/{{response:taskId}}", [
                    _c_status(200), _c_eq("status", "completed"),
                    _c_eq("createdCount", 0),
                    _c_eq("preferredVersion", _fx("userImportTaskNormalVersion")),
                ]),
            ]
        prefix = ("userImportTaskNormal" if scenario == "normal"
                  else "userImportTaskBusiness")
        result = [
            _st(status, statuses), *base_schema,
            _eq("status", "queued"),
            _followup("/api/v1/user/dataset-imports/{{response:taskId}}", [
                _c_status(200), _c_eq("status", "completed"),
                _c_eq("createdCount", 1),
                _c_eq("preferredVersion", _fx(prefix + "Version")),
                _c_minlen("versions", 1),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "listUserDatasetImports":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("AUTH_REQUIRED")]
        if scenario == "boundary":
            return [_st(status, statuses), *base_schema, _eq("tasks", [])]
        result = [
            _st(status, statuses), *base_schema,
            _list_contains("tasks", {
                "taskId": _fx("userImportCompletedTaskId"), "status": "completed",
            }),
        ]
        if scenario == "business_assertion":
            result.extend([
                _list_min_length("tasks", 1),
                _list_contains("tasks", {
                    "taskId": _fx("userImportCompletedTaskId"),
                    "preferredVersion": _fx("userImportCompletedVersion"),
                    "createdCount": 1,
                }),
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "getUserDatasetImport":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        result = [
            _st(status, statuses), *base_schema,
            _eq("taskId", _fx("userImportCompletedTaskId")),
            _eq("status", "completed"),
            _eq("preferredVersion", _fx("userImportCompletedVersion")),
            _eq("createdCount", 1),
            _eq("format", "csv"),
            _eq("schema", "openstack-six-v1"),
            _list_min_length("versions", 1),
        ]
        if scenario == "business_assertion":
            result.extend([
                _eq("filename", "seeded-import.csv"),
                _list_contains("versions", {
                    "version": _fx("userImportCompletedVersion")}),
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "listUserDatasetBuilds":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("AUTH_REQUIRED")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        result = [_st(status, statuses), *base_schema]
        if scenario == "business_assertion":
            result.extend([
                _eq("limit", 1), _eq("offset", 0),
                _list_length("tasks", 1),
                {"kind": "number_range", "path": "total", "minimum": 1},
                _present("tasks.0.taskId"),
            ])
        else:
            result.extend([
                _eq("limit", 20), _eq("offset", 0),
                _list_contains("tasks", {
                    "taskId": _fx("userBuildCompletedId"), "status": "completed",
                }),
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "createUserDatasetBuild":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                _eq("status", "queued"),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["taskId"]},
                {"kind": "no_side_effect", "forReadOnly": True},
                _followup("/api/v1/user/dataset-builds/{{response:taskId}}", [
                    _c_status(200), _c_eq("status", "queued"),
                    _c_eq("branch", "fixture-build-concurrent"),
                ]),
            ]
        branch = ("fixture-build-normal" if scenario == "normal"
                  else "fixture-build-business")
        result = [
            _st(status, statuses), *base_schema,
            _eq("status", "queued"), _eq("branch", branch),
            _followup("/api/v1/user/dataset-builds/{{response:taskId}}", [
                _c_status(200), _c_eq("status", "queued"),
                _c_eq("branch", branch), _c_present("taskId"),
            ]),
        ]
        if scenario == "business_assertion":
            result.extend([
                _eq("withText", True), _eq("commitLimit", 5),
                {"kind": "state_transition", "mustBePersisted": True},
            ])
        return result
    if operation_id == "getUserDatasetBuild":
        if scenario in {"missing_required", "invalid_input", "boundary"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        result = [
            _st(status, statuses), *base_schema,
            _eq("taskId", _fx("userBuildCompletedId")),
            _eq("status", "completed"),
            _eq("datasetVersion", _fx("datasetVersion")),
            _present("datasetManifest", "manifestSha256", "headCommit"),
        ]
        if scenario == "business_assertion":
            result.extend([
                _eq("repositoryId", _fx("repositoryId")),
                _eq("repositoryUrl", "https://github.com/example/integration"),
                _eq("createdBy", _fx("userUsername")),
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "cancelUserDatasetBuild":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("TASK_NOT_ACTIVE")]
        if scenario == "concurrency_failure":
            return [
                _st(status, statuses), *base_schema,
                _eq("status", "cancelled"),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["taskId", "status"]},
                _followup(
                    "/api/v1/user/dataset-builds/" + _fx("cancelUserBuildConcurrentId"),
                    [_c_status(200), _c_eq("status", "cancelled")],
                ),
            ]
        task_id = _fx(
            "cancelUserBuildNormalId" if scenario == "normal"
            else "cancelUserBuildBusinessId")
        result = [
            _st(status, statuses), *base_schema,
            _eq("status", "cancelled"), _present("cancelRequestedAt"),
            _followup("/api/v1/user/dataset-builds/" + task_id, [
                _c_status(200), _c_eq("status", "cancelled"),
                _c_present("cancelRequestedAt"),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "retryUserDatasetBuild":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("TASK_NOT_RETRYABLE")]
        source = _fx({
            "normal": "retryUserBuildNormalId",
            "business_assertion": "retryUserBuildBusinessId",
            "concurrency_failure": "retryUserBuildConcurrentId",
        }[scenario])
        result = [
            _st(status, statuses), *base_schema,
            _eq("status", "queued"), _eq("parentTaskId", source),
            _followup("/api/v1/user/dataset-builds/{{response:taskId}}", [
                _c_status(200), _c_eq("status", "queued"),
                _c_eq("parentTaskId", source),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity",
                 "paths": ["taskId", "parentTaskId"]},
            ])
        return result
    if operation_id == "listUserTrainingExperiments":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("AUTH_REQUIRED")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        result = [_st(status, statuses), *base_schema]
        if scenario == "business_assertion":
            result.extend([
                _eq("limit", 1), _eq("offset", 0),
                _list_length("experiments", 1),
                {"kind": "number_range", "path": "total", "minimum": 1},
            ])
        else:
            result.extend([
                {"kind": "number_range", "path": "total", "minimum": 1},
                _list_contains("experiments", {
                    "experimentId": _fx("experimentId"),
                    "ownerUserId": _fx("userUsername"),
                }),
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id in {"createUserTrainingExperiment", "createTrainingExperiment"}:
        is_user = operation_id == "createUserTrainingExperiment"
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("INPUT_INVALID")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("ALGORITHM_UNKNOWN")]
        method = {
            "normal": ("random-forest-v1" if not is_user
                       else "logistic-regression-l2-v1"),
            "business_assertion": (
                "decision-tree-v1" if is_user else "gaussian-naive-bayes-v1"),
            "concurrency_failure": "gradient-boosting-v1",
        }[scenario]
        owner = None if not is_user else _fx({
            "normal": "userTrainingNormalUsername",
            "business_assertion": "userTrainingBusinessUsername",
            "concurrency_failure": "userTrainingConcurrentUsername",
        }[scenario])
        detail_path = (
            "/api/v1/user/training-experiments/{{response:experimentId}}"
            if is_user else "/api/v1/training-experiments/{{response:experimentId}}")
        result = [
            _st(status, statuses), *base_schema,
            _eq("status", "queued"), _eq("ownerUserId", owner),
            _list_contains("tasks", {"method": method}),
            _list_min_length("tasks", 1),
            _followup(detail_path, [
                _c_status(200), _c_eq("status", "queued"),
                _c_minlen("tasks", 1),
            ]),
        ]
        if scenario == "business_assertion":
            result.extend([
                _eq("datasetVersion", _fx("trainingDatasetVersion")),
                {"kind": "state_transition", "mustBePersisted": True},
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["experimentId"]},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id in {"getUserTrainingExperiment", "getTrainingExperiment"}:
        is_user = operation_id == "getUserTrainingExperiment"
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if is_user and scenario == "boundary":
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if not is_user and scenario == "boundary":
            return [
                _st(status, statuses), *base_schema,
                _eq("experimentId", _fx("failedExperimentId")),
                _eq("status", "failed"),
                _list_contains("tasks", {"status": "failed"}),
            ]
        experiment_id = _fx("experimentId")
        result = [
            _st(status, statuses), *base_schema,
            _eq("experimentId", experiment_id),
            _eq("ownerUserId", _fx("userUsername")),
            _eq("status", "succeeded"),
            _list_contains("tasks", {
                "method": "logistic-regression-l2-v1", "status": "succeeded",
            }),
        ]
        if scenario == "business_assertion":
            result.extend([
                _eq("datasetVersion", _fx("trainingDatasetVersion")),
                _present("manifestSha256", "datasetManifest", "splitPreset",
                         "maturityPolicy", "metricSet", "tasks"),
                _list_min_length("tasks", 1),
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id in {
        "getUserTrainingExperimentComparison", "getTrainingExperimentComparison",
    }:
        is_user = operation_id == "getUserTrainingExperimentComparison"
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if is_user and scenario == "boundary":
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [
                _st(status, statuses), *base_schema,
                _eq("experimentId", _fx("failedExperimentId")),
            ]
        result = [
            _st(status, statuses), *base_schema,
            _eq("experimentId", _fx("experimentId")),
            _eq("comparable", True),
            _list_contains("methods", {"method": "logistic-regression-l2-v1"}),
        ]
        if scenario == "business_assertion":
            result.extend([
                _eq("datasetVersion", _fx("trainingDatasetVersion")),
                _eq("metricSet", "metric-set-v2"),
                _list_min_length("methods", 1),
            ])
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "no_side_effect", "forReadOnly": True},
            ])
        return result
    if operation_id == "registerUserTrainingExperiment":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [
                _st(status, statuses), *base_schema,
                _eq("registered", 0), _eq("failed", 0), _eq("items", []),
            ]
        prefix = {
            "normal": "registerExpNormal",
            "business_assertion": "registerExpBusiness",
            "concurrency_failure": "registerExpConcurrent",
        }[scenario]
        experiment_id = _fx(prefix + "ExperimentId")
        candidate_id = _fx(prefix + "CandidateId")
        result = [
            _st(status, statuses), *base_schema,
            _eq("registered", 1), _eq("failed", 0),
            _list_min_length("items", 1),
            _list_contains("items", {
                "candidateId": candidate_id, "status": "registered",
            }),
            _present("items.0.modelId"),
            _followup(
                "/api/v1/user/training-experiments/" + experiment_id,
                [_c_status(200), _c_present("tasks.0.modelId")],
            ),
        ]
        if scenario == "business_assertion":
            result.extend([
                _followup("/api/v1/user/profile", [
                    _c_status(200),
                    _c_numrange("modelCount", minimum=1),
                ]),
                {"kind": "state_transition", "mustBePersisted": True},
            ])
        if scenario == "concurrency_failure":
            result.append({"kind": "parallel_requests", "minimum": 2})
        return result
    if operation_id == "cancelUserTrainingTask":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("TASK_NOT_ACTIVE")]
        if scenario == "concurrency_failure":
            task_id = _fx("cancelUserTaskConcurrentId")
            return [
                _st(status, statuses), *base_schema,
                _eq("status", "cancelled"),
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity", "paths": ["taskId", "status"]},
                _followup("/api/v1/training-tasks/" + task_id, [
                    _c_status(200), _c_eq("status", "cancelled"),
                ]),
            ]
        task_id = _fx(
            "cancelUserTaskNormalId" if scenario == "normal"
            else "cancelUserTaskBusinessId")
        result = [
            _st(status, statuses), *base_schema,
            _eq("taskId", task_id), _eq("status", "cancelled"),
            _present("cancelRequestedAt"),
            _followup("/api/v1/training-tasks/" + task_id, [
                _c_status(200), _c_eq("status", "cancelled"),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        return result
    if operation_id == "retryUserTrainingTask":
        if scenario in {"missing_required", "invalid_input"}:
            return [_st(status, statuses), *_err("NOT_FOUND")]
        if scenario == "boundary":
            return [_st(status, statuses), *_err("TASK_NOT_RETRYABLE")]
        source = _fx({
            "normal": "retryUserTaskNormalId",
            "business_assertion": "retryUserTaskBusinessId",
            "concurrency_failure": "retryUserTaskConcurrentId",
        }[scenario])
        result = [
            _st(status, statuses), *base_schema,
            _eq("status", "queued"), _eq("parentTaskId", source),
            _followup("/api/v1/training-tasks/{{response:taskId}}", [
                _c_status(200), _c_eq("status", "queued"),
                _c_eq("parentTaskId", source),
            ]),
        ]
        if scenario == "business_assertion":
            result.append({"kind": "state_transition", "mustBePersisted": True})
        if scenario == "concurrency_failure":
            result.extend([
                {"kind": "parallel_requests", "minimum": 2},
                {"kind": "persistent_identity",
                 "paths": ["taskId", "parentTaskId"]},
            ])
        return result
    raise AssertionError(operation_id)


# 生成完整用例目录：对每个接口 x 6 场景生成 caseId、请求、预期状态码与断言，
# 并附带 OpenAPI 指纹、接口数与用例数等汇总信息，输出格式为 integration-test-cases-v1。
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
            if entry["operationId"] in EXTRA_STATUSES:
                statuses = _response_statuses(
                    operation, EXTRA_STATUSES[entry["operationId"]][scenario],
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
# 校验用例目录：必须覆盖全部接口 x 6 场景、caseId 唯一、场景与状态码合法、
# 断言非空壳、副作用核对表与操作固定集合一致、并发证据充分；
# require_ready=True 时还要求每条用例 implementationStatus 为 ready。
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


# 把执行结果组织成按接口/场景的矩阵，统计各场景 passed/failed/missing/skipped 数量，
# 列出所有非 passed 单元格的问题并给出整体 passed。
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


# 校验执行结果：覆盖全部接口 x 6 场景、无重复或未知结果、绑定当前提交、状态有效，
# 并检查并发场景至少观察到 2 次并行请求或有故障注入证据。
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


# 校验来源清单：提示词与模型输出摘要文件及必需章节齐全；各源文件头部
# [AI生成]/[AI生成-人工修改]/[手写] 数量汇总与清单一致；每条用例都带来源标签。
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


# 根据用例目录生成人工复核清单：每个接口 6 个场景列出 caseId、预期与断言，结论初始为空、状态 pending。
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


# 校验人工复核记录：审核人不能是 AI/模型、日期与总结论齐全、每个接口每个场景
# 都给出 accepted/rejected 结论并声明已复核核心断言。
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


# 汇总执行矩阵、执行结果校验、来源清单校验与人工复核校验，产出最终交付报告；
# 机器检查与人工复核都通过时 passed 才为 True。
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


# 把交付报告渲染为 Markdown：概览信息、场景汇总表、机器缺口与人工复核状态说明。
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
        f"- 高风险操作：{report['highRiskPassed']}/{report['highRiskOperations']} 机器通过",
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
        lines.extend(f"- {item}" for item in report["humanReviewProblems"])
    lines.extend([
        "",
        "## 状态说明",
        "",
        "本地机器检查通过不等于正式交付完成。人工复核未完成时，本报告必须保持未通过。",
        "",
    ])
    return "\n".join(lines)


# 把用例结果转换为 JUnit XML 测试套件；失败用例附带实际响应与断言摘要，跳过用例标记 skipped。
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


# 以 UTF-8、两空格缩进写出 JSON 文件（自动创建父目录）。
def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
