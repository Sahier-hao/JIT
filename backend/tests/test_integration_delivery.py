"""Hardened integration-test case catalog tests.

[AI生成]: 9 条
[AI生成-人工修改]: 0 条
[手写]: 0 条
来源提示词: integration_test/provenance/prompts/integration-delivery.md
"""
# ============================================================================
# 文件导读：集成测试用例目录与证据校验的契约单元测试
# ----------------------------------------------------------------------------
# 本文件属于「后端单元测试」中的契约测试，不启动服务、不访问数据库，只校验
# `integration_delivery` 模块生成的「用例目录（catalog）」「执行矩阵（matrix）」
# 「人工复核清单」与「来源清单（provenance）」是否符合约定。
#
# 被测对象：`jit_baseline.integration_delivery`（集成测试交付执行器的校验逻辑）。
# 依赖库：json、shutil、subprocess、copy.deepcopy、pathlib.Path。
# 运行方式（在 backend 目录下）：
#     python -m pytest tests/test_integration_delivery.py -q
# ============================================================================
import json
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path

from jit_baseline import integration_delivery as delivery

# 仓库根目录：由本测试文件向上两级（backend/tests -> 仓库根）。
ROOT = Path(__file__).resolve().parents[2]
# 启动时一次性加载 OpenAPI 文档，供所有用例复用（只读，不应被测试修改）。
DOCUMENT = delivery.load_openapi()


# [AI生成]
# 总览用例：验证根据 OpenAPI 自动生成的用例目录覆盖全部接口，且每个接口恰好 6 个场景。
def test_generated_catalog_covers_current_openapi_and_four_admin_auth_operations():
    # Act：根据 OpenAPI 文档生成骨架用例目录与接口清单。
    catalog = delivery.build_case_skeleton(DOCUMENT)
    operations = delivery.operation_inventory(DOCUMENT)

    # Assert（计数）：每个 OpenAPI 接口生成 6 个场景；其中 4 个管理员认证接口单独计数。
    assert catalog["operationCount"] == len(operations)
    assert catalog["businessOperationCount"] == len(operations) - 4
    assert catalog["adminAuthOperationCount"] == 4
    assert catalog["caseCount"] == len(operations) * 6
    assert {
        case["operationId"] for case in catalog["cases"] if case["adminAuth"]
    } == delivery.ADMIN_AUTH_OPERATION_IDS
    # 生成的目录本身必须通过目录校验。
    assert delivery.validate_case_catalog(catalog, DOCUMENT) == []
    operations = {item["operationId"]: item for item in operations}
    # Assert（逐条用例）：路径参数要覆盖 OpenAPI 声明的全部 path 参数，
    # 预期状态码必须是文档里真实记录过的响应码。
    for case in catalog["cases"]:
        operation = operations[case["operationId"]]
        path_names = {
            parameter["name"]
            for parameter in delivery._parameters(DOCUMENT, operation)
            if parameter.get("in") == "path"
        }
        assert path_names <= set(case["request"]["pathParams"])
        documented = {
            int(code) for code in operation["operation"].get("responses", {})
            if str(code).isdigit()
        }
        assert set(case["expected"]["statuses"]) <= documented
    # 证据接口的响应字段契约：必须有 evidenceId，且不应返回 generatedUtc。
    evidence = operations["getEvaluationEvidence"]["operation"]
    fields = delivery._response_fields(DOCUMENT, evidence, 200)
    assert "evidenceId" in fields
    assert "generatedUtc" not in fields
    by_key = {(case["operationId"], case["scenario"]): case for case in catalog["cases"]}
    # 校准模型接口的两个变体：normal 与 business_assertion 共用父模型夹具，
    # concurrency_failure 必须换一个独立父模型，保证并发冲突不是重试命中造成的。
    for operation_id in ("calibrateModel", "calibrateUserModel"):
        normal = by_key[(operation_id, "normal")]
        retry = by_key[(operation_id, "business_assertion")]
        concurrent = by_key[(operation_id, "concurrency_failure")]
        normal_parent = normal["request"]["pathParams"]["modelId"]
        retry_parent = retry["request"]["pathParams"]["modelId"]
        concurrent_parent = concurrent["request"]["pathParams"]["modelId"]
        # 成功、幂等重试与并发创建不得共享父模型，否则并发只观察到重试。
        assert normal_parent.startswith("{{fixture:calibration")
        assert retry_parent == normal_parent
        assert concurrent_parent != normal_parent
        normal_kinds = {item["kind"] for item in normal["assertions"]}
        assert {"field_equals", "field_in", "field_present", "number_range"} <= normal_kinds
        assert {"kind": "field_equals", "path": "created", "value": True} in normal["assertions"]
        assert {
            "kind": "field_equals", "path": "model.ownerUserId",
            "value": "{{fixture:calibrationParentOwner}}",
        } in normal["assertions"]
        assert {"kind": "field_equals", "path": "created", "value": False} in retry["assertions"]
        concurrent_kinds = {item["kind"] for item in concurrent["assertions"]}
        assert {"persistent_identity", "single_persisted_derived_model"} <= concurrent_kinds
        assert {"kind": "no_side_effect", "forReadOnly": True} not in concurrent["assertions"]
        assert by_key[(operation_id, "missing_required")]["expected"]["statuses"] == [401]
        assert by_key[(operation_id, "invalid_input")]["expected"]["statuses"] == [404]
    # 管理员边界：校准不可用时返回 422 + CALIBRATION_UNAVAILABLE；
    # 普通用户边界：访问他人模型返回 403 + MODEL_FORBIDDEN。
    admin_boundary = by_key[("calibrateModel", "boundary")]
    assert admin_boundary["expected"]["statuses"] == [422]
    assert {"kind": "error_code", "value": "CALIBRATION_UNAVAILABLE"} in admin_boundary["assertions"]
    user_boundary = by_key[("calibrateUserModel", "boundary")]
    assert user_boundary["request"]["pathParams"]["modelId"].startswith(
        "{{fixture:calibrationOutsider")
    assert user_boundary["expected"]["statuses"] == [403]
    assert {"kind": "error_code", "value": "MODEL_FORBIDDEN"} in user_boundary["assertions"]

    # 分别核对行级排序、审查建议、DeepSeek 密钥保存三组重点接口的目录结构与独立契约校验。
    _assert_line_ranking_catalog(by_key)
    _assert_line_ranking_contract_checks()
    _assert_review_suggestion_catalog(by_key)
    _assert_review_suggestion_contract_checks()
    _assert_deepseek_save_catalog(by_key)


# 校验行级排序接口（getPRLineRanking）6 个场景的请求参数、状态码与断言种类。
def _assert_line_ranking_catalog(by_key):
    """行级排序六场景绑定真实固定快照、运行与模型证据，而不是通用同步夹具。"""
    # 按场景名索引该接口的 6 条用例。
    line = {
        scenario: by_key[("getPRLineRanking", scenario)]
        for scenario in delivery.SCENARIOS
    }
    normal = line["normal"]
    assert normal["request"] == {
        "pathParams": {"snapshotId": "{{fixture:lineRankingSnapshotId}}"},
        "query": {"syncId": "{{fixture:lineRankingSyncId}}"},
        "json": None,
    }
    assert normal["expected"]["statuses"] == [200]
    normal_kinds = {item["kind"] for item in normal["assertions"]}
    assert {"field_equals", "field_present", "line_ranking_contract"} <= normal_kinds
    assert {"kind": "field_equals", "path": "snapshotId",
            "value": "{{fixture:lineRankingSnapshotId}}"} in normal["assertions"]
    assert {"kind": "field_equals", "path": "syncId",
            "value": "{{fixture:lineRankingSyncId}}"} in normal["assertions"]
    assert {"kind": "field_equals", "path": "baseSha",
            "value": "{{fixture:lineRankingBaseSha}}"} in normal["assertions"]
    assert {"kind": "field_equals", "path": "model.modelId",
            "value": "{{fixture:lineRankingModelId}}"} in normal["assertions"]
    assert {"kind": "field_equals", "path": "model.sha256",
            "value": "{{fixture:lineRankingModelSha256}}"} in normal["assertions"]
    assert {"kind": "field_equals", "path": "population",
            "value": "{{fixture:lineRankingPopulation}}"} in normal["assertions"]
    # 行级排序契约断言：计数、新增行与最少已评分文件数都绑定专属夹具。
    contract = next(item for item in normal["assertions"]
                    if item["kind"] == "line_ranking_contract")
    assert contract["counts"] == "{{fixture:lineRankingCounts}}"
    assert contract["addedLines"] == "{{fixture:lineRankingAddedLines}}"
    assert contract["minScoredFiles"] == 2

    # 缺少必填查询参数 syncId -> 422 INPUT_INVALID。
    missing = line["missing_required"]
    assert missing["request"]["query"] == {}
    assert missing["expected"]["statuses"] == [422]
    assert {"kind": "error_code", "value": "INPUT_INVALID"} in missing["assertions"]

    invalid = line["invalid_input"]
    assert invalid["request"]["query"] == {
        "syncId": "{{fixture:lineRankingUnknownSyncId}}"}
    assert invalid["expected"]["statuses"] == [404]
    assert {"kind": "error_code", "value": "NOT_FOUND"} in invalid["assertions"]

    # 边界场景：同步记录存在但行级排序证据不可用 -> 409 LINE_RANKING_UNAVAILABLE。
    boundary = line["boundary"]
    assert boundary["request"]["pathParams"] == {"snapshotId": "{{fixture:snapshotId}}"}
    assert boundary["request"]["query"] == {
        "syncId": "{{fixture:lineRankingUnavailableSyncId}}"}
    assert boundary["expected"]["statuses"] == [409]
    assert {"kind": "error_code", "value": "LINE_RANKING_UNAVAILABLE"} in boundary["assertions"]

    # 业务断言：边界提交（仅 1 个已评分文件）仍返回 200，并核对固定状态集合。
    business = line["business_assertion"]
    assert business["request"]["pathParams"] == {
        "snapshotId": "{{fixture:lineRankingBoundarySnapshotId}}"}
    assert business["request"]["query"] == {
        "syncId": "{{fixture:lineRankingBoundarySyncId}}"}
    assert business["expected"]["statuses"] == [200]
    contract = next(item for item in business["assertions"]
                    if item["kind"] == "line_ranking_contract")
    assert contract["counts"] == "{{fixture:lineRankingBoundaryCounts}}"
    assert contract["statuses"] == "{{fixture:lineRankingBoundaryStatuses}}"
    assert contract["minScoredFiles"] == 1

    # 并发场景：2 个并行请求 + 故障注入，必须同时核对并行观察与只读无副作用。
    concurrent = line["concurrency_failure"]
    kinds = {item["kind"] for item in concurrent["assertions"]}
    assert {"parallel_requests", "no_side_effect", "line_ranking_contract"} <= kinds
    assert concurrent["parallelCalls"] == 2
    assert concurrent["faultInjection"] is True


# 用一份内存中构造的行级排序响应，反向验证校验器能发现档位、总母数、文件计数、
# 固定新增行和文件状态五类篡改。
def _assert_line_ranking_contract_checks():
    """独立校验按 PR 总分母重算档位、并列组、跨文件计数与固定新增行。"""
    # Arrange：构造 4 行（分数从高到低）和 2 个文件的合法响应载荷。
    commit = "b" * 40
    lines = [
        {"path": "a.ts", "line": 1, "score": 0.9, "rank": 1, "tier": "top",
         "tieGroupSize": 1, "commitId": commit, "text": "alpha"},
        {"path": "a.ts", "line": 2, "score": 0.5, "rank": 2, "tier": "elevated",
         "tieGroupSize": 1, "commitId": commit, "text": "beta"},
        {"path": "b.ts", "line": 1, "score": 0.2, "rank": 3, "tier": "baseline",
         "tieGroupSize": 1, "commitId": commit, "text": "gamma"},
        {"path": "a.ts", "line": 3, "score": 0.1, "rank": 4, "tier": "baseline",
         "tieGroupSize": 1, "commitId": commit, "text": "delta"},
    ]
    payload = {
        "schema": "pr-line-ranking-v1",
        "snapshotId": "snap-1", "baseSha": "a" * 40, "headSha": commit,
        "syncId": "sync-1",
        "model": {
            "modelId": "line-model-v1", "method": "linear-logodds-line-v1",
            "name": "行级模型", "sha256": "c" * 64, "releaseState": "trial",
        },
        "explanation": {}, "inputSchema": "line-preview-model-v1",
        "rule": dict(delivery.LINE_RANKING_RULE),
        "population": {
            "scoredLines": 4, "top": 1, "elevated": 1, "baseline": 2,
            "allTied": False,
        },
        "lines": lines,
        "files": [
            {"path": "a.ts", "status": "scored", "reasonCodes": [],
             "scoredLines": 3, "unscoredLines": 0, "unmappedLines": 0,
             "patchComplete": True},
            {"path": "b.ts", "status": "scored", "reasonCodes": [],
             "scoredLines": 1, "unscoredLines": 0, "unmappedLines": 0,
             "patchComplete": True},
        ],
    }
    expected = {
        "snapshot_id": "snap-1", "sync_id": "sync-1",
        "model_id": "line-model-v1", "model_sha256": "c" * 64,
        "added_lines": {"a.ts": [1, 2, 3], "b.ts": [1]},
        "counts": {"a.ts": 3, "b.ts": 1},
        "statuses": {"a.ts": "scored", "b.ts": "scored"},
        "min_scored_files": 2,
    }
    # 合法载荷应无任何问题。
    assert delivery.line_ranking_problems(payload, **expected) == []

    # 篡改 1：交换前两行的档位（top/elevated）应被检测出档位不符。
    swapped = deepcopy(payload)
    swapped["lines"][0]["tier"] = "elevated"
    swapped["lines"][1]["tier"] = "top"
    assert any(
        "档位" in problem
        for problem in delivery.line_ranking_problems(swapped, **expected)
    )

    # 篡改 2：总母数与实际行数不符应被识别。
    denominator = deepcopy(payload)
    denominator["population"]["scoredLines"] = 3
    assert any(
        "总母数" in problem
        for problem in delivery.line_ranking_problems(denominator, **expected)
    )

    # 篡改 3：a.ts 的文件计数少报 1 行应被识别。
    counts = deepcopy(expected)
    counts["counts"] = {"a.ts": 2, "b.ts": 1}
    assert any(
        "a.ts 文件计数" in problem
        for problem in delivery.line_ranking_problems(payload, **counts)
    )

    # 篡改 4：声称的固定新增行与 patch 不一致应被识别。
    added = deepcopy(expected)
    added["added_lines"] = {"a.ts": [1, 2], "b.ts": [1]}
    assert any(
        "不在固定 patch" in problem
        for problem in delivery.line_ranking_problems(payload, **added)
    )

    # 篡改 5：文件状态从 scored 改成 deleted 应被识别。
    statuses = deepcopy(expected)
    statuses["statuses"] = {"a.ts": "scored", "b.ts": "deleted"}
    assert any(
        "b.ts 文件状态" in problem
        for problem in delivery.line_ranking_problems(payload, **statuses)
    )


# 校验审查建议接口（getRepositoryReviewSuggestions）6 个场景的目录结构。
def _assert_review_suggestion_catalog(by_key):
    """审查建议六场景读取真实已保存解释、固定提交与受控 SZZ 文件证据。"""
    # 按场景名索引该接口的 6 条用例。
    cases = {
        scenario: by_key[("getRepositoryReviewSuggestions", scenario)]
        for scenario in delivery.SCENARIOS
    }
    # 正常场景：仓库 + 提交 + viewSyncId，200，契约断言绑定已保存解释与建议夹具。
    normal = cases["normal"]
    assert normal["request"] == {
        "pathParams": {
            "repositoryId": "{{fixture:repositoryId}}",
            "commitId": "{{fixture:commitId}}",
        },
        "query": {"viewSyncId": "{{fixture:viewSyncId}}"},
        "json": None,
    }
    assert normal["expected"]["statuses"] == [200]
    contract = next(
        item for item in normal["assertions"]
        if item["kind"] == "review_suggestion_contract"
    )
    assert contract["explanationStatus"] == "supported"
    assert contract["explanationMethod"] == "{{fixture:reviewCoreMethod}}"
    assert contract["explanationUnit"] == "{{fixture:reviewCoreUnit}}"
    assert contract["suggestion"] == "{{fixture:reviewCoreSuggestion}}"
    assert contract["defectTypes"] == "{{fixture:reviewCoreDefectTypes}}"

    # 缺少必填 viewSyncId -> 422 INPUT_INVALID。
    missing = cases["missing_required"]
    assert missing["request"]["query"] == {}
    assert missing["expected"]["statuses"] == [422]
    assert {"kind": "error_code", "value": "INPUT_INVALID"} in missing["assertions"]

    invalid = cases["invalid_input"]
    assert invalid["request"]["query"] == {
        "viewSyncId": "{{fixture:viewSyncId}}",
        "method": "not-a-registered-method",
    }
    assert invalid["expected"]["statuses"] == [422]
    assert {
        "kind": "error_code", "value": "EXPLANATION_METHOD_UNKNOWN",
    } in invalid["assertions"]

    # 边界场景：提交存在但尚未生成解释，200 且返回 not-generated 降级契约。
    boundary = cases["boundary"]
    assert boundary["request"]["pathParams"] == {
        "repositoryId": "{{fixture:repositoryId}}",
        "commitId": "{{fixture:reviewBoundaryCommitId}}",
    }
    assert boundary["request"]["query"] == {"viewSyncId": "{{fixture:viewSyncId}}"}
    assert boundary["expected"]["statuses"] == [200]
    contract = next(
        item for item in boundary["assertions"]
        if item["kind"] == "review_suggestion_contract"
    )
    assert contract["explanationStatus"] == "not-generated"
    assert contract["explanationMethod"] is None
    assert contract["explanationUnit"] is None
    assert contract["explanationReasonCode"] == "EXPLANATION_NOT_GENERATED"
    assert contract["suggestion"] is None

    # 业务断言：显式指定 method 与 path，核对模板建议与缺陷类型夹具。
    business = cases["business_assertion"]
    assert business["request"] == {
        "pathParams": {
            "repositoryId": "{{fixture:reviewSuggestionRepositoryId}}",
            "commitId": "{{fixture:reviewSuggestionCommitId}}",
        },
        "query": {
            "viewSyncId": "{{fixture:reviewSuggestionSyncId}}",
            "method": "{{fixture:reviewSuggestionMethod}}",
            "path": "{{fixture:reviewSuggestionPath}}",
        },
        "json": None,
    }
    assert business["expected"]["statuses"] == [200]
    contract = next(
        item for item in business["assertions"]
        if item["kind"] == "review_suggestion_contract"
    )
    assert contract["path"] == "{{fixture:reviewSuggestionPath}}"
    assert contract["explanationMethod"] == "{{fixture:reviewSuggestionMethod}}"
    assert contract["explanationUnit"] == "logit"
    assert contract["suggestion"] == "{{fixture:reviewSuggestionExpected}}"
    assert contract["defectTypes"] == "{{fixture:reviewSuggestionDefectTypes}}"

    # 并发场景：2 个并行只读请求，验证副作用表集合固定且前后行数一致。
    concurrent = cases["concurrency_failure"]
    assert concurrent["parallelCalls"] == 2
    assert concurrent["faultInjection"] is True
    kinds = {item["kind"] for item in concurrent["assertions"]}
    assert {"parallel_requests", "no_side_effect", "review_suggestion_contract"} <= kinds
    no_effect = next(
        item for item in concurrent["assertions"]
        if item["kind"] == "no_side_effect"
    )
    assert no_effect["tables"] == sorted(delivery.SIDE_EFFECT_TABLES)
    # 只读操作按操作类型分配固定的副作用核对表集合：
    # 审查建议三表、AI 审查两表、行级排序为空集合。
    counts = dict.fromkeys(delivery.SIDE_EFFECT_TABLES, 3)
    assert delivery.expected_side_effect_tables(
        delivery.REVIEW_SUGGESTION_OPERATION_ID) == delivery.SIDE_EFFECT_TABLES
    assert delivery.expected_side_effect_tables(
        delivery.DEEPSEEK_SETTINGS_OPERATION_ID) == delivery.AI_REVIEW_TABLES
    assert delivery.expected_side_effect_tables(
        delivery.AI_REVIEW_LIST_OPERATION_ID) == delivery.AI_REVIEW_TABLES
    assert delivery.expected_side_effect_tables("getPRLineRanking") == frozenset()
    assert delivery.same_review_reads(["a", "a"], counts, counts)
    assert not delivery.same_review_reads(["a", "b"], counts, counts)
    assert not delivery.same_review_reads(["a", "a"], {}, {})
    assert not delivery.same_review_reads(
        ["a", "a"], counts, {**counts, "repository_explanation": 4})
    # 任意相等子集、额外表或缺失预期表都不能当作完整核对。
    subset = {"repository_sync": 3}
    assert not delivery.same_review_reads(["a", "a"], subset, subset)
    oversized = {**counts, "unexpected_table": 3}
    assert not delivery.same_review_reads(["a", "a"], oversized, oversized)
    assert not delivery.same_review_reads(
        ["a", "a"], counts, counts, {"repository_sync"})
    # AI 只读操作按操作固定集合核对，不能沿用审查建议的三表集合。
    ai_counts = dict.fromkeys(delivery.AI_REVIEW_TABLES, 2)
    assert delivery.same_review_reads(
        ["a", "a"], ai_counts, ai_counts, delivery.AI_REVIEW_TABLES)
    assert not delivery.same_review_reads(["a", "a"], ai_counts, ai_counts)
    assert not delivery.same_review_reads(
        ["a", "a"], ai_counts, ai_counts, delivery.SIDE_EFFECT_TABLES)


# 校验 DeepSeek 密钥保存接口：业务断言场景故意省略 model，验证默认模型
# deepseek-chat 会写进响应和持久化行；正常场景则显式携带 model。
def _assert_deepseek_save_catalog(by_key):
    """保存密钥的业务断言省略 model，验证默认模型落到响应与持久化行。"""
    business = by_key[("saveUserDeepSeekKey", "business_assertion")]
    assert business["request"]["json"] == {"apiKey": "{{fixture:aiTestKey}}"}
    contract = next(
        item for item in business["assertions"]
        if item["kind"] == "deepseek_settings_contract"
    )
    assert contract["model"] == "deepseek-chat"
    assert {
        "kind": "deepseek_key_persisted", "key": "{{fixture:aiTestKey}}",
    } in business["assertions"]
    normal = by_key[("saveUserDeepSeekKey", "normal")]
    assert normal["request"]["json"] == {
        "apiKey": "{{fixture:aiTestKey}}", "model": "deepseek-chat",
    }


# 用内存中构造的审查建议响应，逐项篡改并验证校验器能发现方向、来源边界、
# 解释方法、理由数值、缺陷范围、降级状态、仓库身份和 baseline 等问题。
def _assert_review_suggestion_contract_checks():
    """独立校验建议身份、贡献方向、来源边界、模板字段与缺陷类型范围。"""
    # Arrange：一份内部一致的合法响应与期望摘要。
    payload = {
        "repositoryId": "repo-1",
        "viewSyncId": "sync-1",
        "commitId": "c" * 40,
        "path": None,
        "explanation": {
            "status": "supported", "method": "occlusion-mean-v1",
            "unit": "probability", "generatedAt": "2026-12-13T00:00:00Z",
            "reasonCode": None, "reason": None,
        },
        "templateVersion": "commit-template-v1",
        "suggestionSources": deepcopy(delivery.REVIEW_SUGGESTION_SOURCES),
        "suggestions": [{
            "source": "template",
            "templateVersion": "commit-template-v1",
            "suggestionId": "commit-template-la-v1",
            "title": "拆分提交或分文件审查",
            "rationale": (
                "新增行数（la）本次值 120，基线 20，贡献 +0.310（推高分数）。"
                "新增行数较多时，建议拆分提交或分文件审查。"
            ),
            "feature": "la",
            "featureLabel": "新增行数",
            "value": 120,
            "baseline": 20,
            "delta": 0.31,
            "direction": "increases",
            "explanationMethod": "occlusion-mean-v1",
        }],
        "defectTypes": {
            "status": "no-evidence", "scope": "commit", "path": None,
            "types": [], "evidenceCount": 0,
        },
        "limitations": [
            "模板建议来自已保存模型解释中贡献最大的 Kamei 字段。",
            "缺陷类型来自 SZZ 修复证据，是规则派生的弱标签。",
        ],
    }
    expected = {
        "repository_id": "repo-1",
        "view_sync_id": "sync-1",
        "commit_id": "c" * 40,
        "path": None,
        "explanation_status": "supported",
        "explanation_method": "occlusion-mean-v1",
        "explanation_unit": "probability",
        "explanation_reason_code": None,
        "suggestion": {
            "feature": "la", "delta": 0.31, "direction": "increases",
            "value": 120, "baseline": 20,
        },
        "defect_types": {
            "status": "no-evidence", "scope": "commit", "path": None,
            "types": [], "evidenceCount": 0,
        },
    }
    assert delivery.review_suggestion_problems(payload, **expected) == []

    # 篡改：把正向贡献改成 decreases，应被方向与符号检查发现。
    swapped = deepcopy(payload)
    swapped["suggestions"][0]["direction"] = "decreases"
    assert any(
        "方向与符号" in problem
        for problem in delivery.review_suggestion_problems(swapped, **expected)
    )

    # 篡改：建议来源版本与固定模板版本不一致。
    source = deepcopy(payload)
    source["suggestionSources"]["template"]["version"] = "commit-template-v2"
    assert any(
        "建议来源边界" in problem
        for problem in delivery.review_suggestion_problems(source, **expected)
    )

    # 篡改：建议引用的解释方法与已保存解释不一致。
    method = deepcopy(payload)
    method["suggestions"][0]["explanationMethod"] = "linear-logodds-v1"
    assert any(
        "解释方法" in problem
        for problem in delivery.review_suggestion_problems(method, **expected)
    )

    # 篡改：理由文本缺少贡献数值，与模板要求的固定证据不符。
    rationale = deepcopy(payload)
    rationale["suggestions"][0]["rationale"] = "新增行数（la）本次值 120。"
    assert any(
        "贡献数值" in problem
        for problem in delivery.review_suggestion_problems(rationale, **expected)
    )

    # 篡改：缺陷类型的 scope 为 file 但 path 为空，范围与 path 不自洽。
    scope = deepcopy(payload)
    scope["defectTypes"]["scope"] = "file"
    assert any(
        "范围与 path" in problem
        for problem in delivery.review_suggestion_problems(scope, **expected)
    )

    # 篡改：缺陷类型标记为 available 却没有列出任何类型。
    available = deepcopy(payload)
    available["defectTypes"]["status"] = "available"
    assert any(
        "可用但没有类型" in problem
        for problem in delivery.review_suggestion_problems(available, **expected)
    )

    # 篡改：解释标记为未生成，但响应里仍带有建议内容。
    degraded = deepcopy(payload)
    degraded["explanation"].update(
        status="not-generated", unit=None, generatedAt=None,
        reasonCode="EXPLANATION_NOT_GENERATED", reason="当前方法尚未生成已保存解释。",
    )
    assert any(
        "解释不可用却存在建议" in problem
        for problem in delivery.review_suggestion_problems(degraded, **expected)
    )

    # 篡改：期望摘要中的仓库身份与响应不一致（应提示仓库身份不符）。
    identity = dict(expected, repository_id="repo-2")
    assert any(
        "仓库身份" in problem
        for problem in delivery.review_suggestion_problems(payload, **identity)
    )

    # 篡改：期望的 baseline 与固定证据值不同。
    baseline = dict(expected, suggestion={"baseline": 21})
    assert any(
        "baseline 与固定证据" in problem
        for problem in delivery.review_suggestion_problems(payload, **baseline)
    )


# [AI生成]
# [AI生成]
# 扩展接口用例：这 50 余个业务接口必须绑定真实夹具（而不是通用 {{fixture:uuid}}），
# 且 business_assertion 场景不能只做状态码/字段结构这类弱断言。
def test_extended_operations_bind_real_fixtures_scenarios_and_business_assertions():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    by_key = {(case["operationId"], case["scenario"]): case for case in catalog["cases"]}
    # 需要逐个核对的重点业务操作清单。
    extended = {
        "userLogin", "userLogout", "registerUser", "changeUserPassword",
        "getUserSession", "getUserProfile", "updateUserProfile",
        "linkUserGithub", "listUserModels", "getHealth",
        "deleteRepository", "updateRepository", "listRepositorySyncHistory",
        "deleteRepositorySync", "getPRCandidates", "analyzePRCandidates",
        "getResearchLineModel", "scoreResearchLineModel",
        "previewCurationVersion", "deriveCurationVersion",
        "compareCurationVersions", "exportCurationVersion",
        "updateDatasetSharing", "previewUserDatasetCuration",
        "deriveUserDatasetCuration", "exportUserDataset", "deleteUserDataset",
        "previewUserDatasetSplit", "importUserDatasetCsv",
        "importUserDatasetZip", "startUserDatasetImport",
        "listUserDatasetImports", "getUserDatasetImport",
        "listUserDatasetBuilds", "createUserDatasetBuild",
        "getUserDatasetBuild", "cancelUserDatasetBuild", "retryUserDatasetBuild",
        "listUserTrainingExperiments", "createUserTrainingExperiment",
        "getUserTrainingExperiment", "getUserTrainingExperimentComparison",
        "registerUserTrainingExperiment", "cancelUserTrainingTask",
        "retryUserTrainingTask", "createTrainingExperiment",
        "getTrainingExperiment", "getTrainingExperimentComparison",
        "getUserDataset", "getUserDatasetRows", "listUserDatasets",
        "getProjectAnalysisDataset", "exportProjectAnalysisDataset",
        "getProjectAnalysisDatasetSzzFlow",
    }
    assert extended <= {case["operationId"] for case in catalog["cases"]}
    # 6 个场景都不得出现通用占位夹具；业务断言必须含专用断言种类。
    for operation_id in extended:
        for scenario in delivery.SCENARIOS:
            case = by_key[(operation_id, scenario)]
            serialized = json.dumps(case["request"], ensure_ascii=False)
            assert '"fixture"' not in serialized, case["caseId"]
            assert "{{fixture:uuid}}" not in serialized, case["caseId"]
            assert case["expected"]["statuses"], case["caseId"]
        business = by_key[(operation_id, "business_assertion")]
        kinds = {item["kind"] for item in business["assertions"]}
        assert kinds - {"status", "schema_fields", "error_envelope", "error_code",
                        "state_transition"}, operation_id

    # 几个代表性接口的逐项契约核对：
    # updateUserProfile 缺字段时返回 200 且 displayName 为 null；
    assert by_key[("updateUserProfile", "missing_required")]["request"]["json"] == {}
    assert by_key[("updateUserProfile", "missing_required")]["expected"]["statuses"] == [200]
    assert by_key[("updateUserProfile", "missing_required")]["assertions"][2] == {
        "kind": "field_equals", "path": "displayName", "value": None,
    }
    # linkUserGithub 边界场景要求先连接 GitHub（409 GITHUB_CONNECTION_REQUIRED）；
    assert by_key[("linkUserGithub", "boundary")]["expected"]["statuses"] == [409]
    assert {"kind": "error_code", "value": "GITHUB_CONNECTION_REQUIRED"} in by_key[
        ("linkUserGithub", "boundary")]["assertions"]
    # previewCurationVersion 非法输入返回 422 INPUT_INVALID；
    issue = by_key[("previewCurationVersion", "invalid_input")]
    assert issue["request"]["json"]["datasetVersion"] == {"invalid": True}
    assert {"kind": "error_code", "value": "INPUT_INVALID"} in issue["assertions"]
    # exportUserDataset 导出 ZIP 必须含 SHA256SUMS，且不得混入源版本文件；
    export = by_key[("exportUserDataset", "business_assertion")]
    contract = next(item for item in export["assertions"]
                    if item["kind"] == "binary_zip_contract")
    assert "SHA256SUMS" in contract["members"]
    assert "{{fixture:curationSourceVersion}}.curation.jsonl" in contract[
        "forbiddenMembers"]
    # startUserDatasetImport 正常场景以 CSV 字节夹具上传；
    start_import = by_key[("startUserDatasetImport", "normal")]
    assert start_import["request"]["bodyFixture"] == "userImportTaskNormalCsvBytes"
    assert start_import["request"]["contentType"] == "text/csv"
    # registerUser 并发注册只能落库一个账号（201 + 另一路 409 USERNAME_TAKEN）；
    register = by_key[("registerUser", "concurrency_failure")]
    assert {"kind": "single_user_account",
            "username": "{{fixture:registerConcurrentUsername}}",
            "createdStatus": 201, "conflictCode": "USERNAME_TAKEN"} in register["assertions"]
    # getProjectAnalysisDatasetSzzFlow 非法输入返回 INPUT_INVALID。
    szz = by_key[("getProjectAnalysisDatasetSzzFlow", "invalid_input")]
    assert {"kind": "error_code", "value": "INPUT_INVALID"} in szz["assertions"]


# 反向用例：篡改目录中的 caseId / operationId / scenario，校验器应拒绝。
def test_catalog_rejects_duplicate_unknown_and_shared_case_identities():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    # 篡改 1：两条用例共用同一个 caseId，应报「重复 caseId」。
    duplicate = deepcopy(catalog)
    duplicate["cases"][1]["caseId"] = duplicate["cases"][0]["caseId"]
    assert any("重复 caseId" in problem for problem in delivery.validate_case_catalog(duplicate, DOCUMENT))

    # 篡改 2：operationId 不在 OpenAPI 中，应报「未知 operationId」。
    unknown = deepcopy(catalog)
    unknown["cases"][0]["operationId"] = "unknownOperation"
    assert any("未知 operationId" in problem for problem in delivery.validate_case_catalog(unknown, DOCUMENT))

    # 篡改 3：scenario 不是 6 个既定场景之一，应报「未知场景」。
    scenario = deepcopy(catalog)
    scenario["cases"][0]["scenario"] = "not-applicable"
    assert any("未知场景" in problem for problem in delivery.validate_case_catalog(scenario, DOCUMENT))


# [AI生成]
# 反向用例：缺少场景、断言过弱、以及未完成用例在 require_ready 下都必须被拒绝。
def test_catalog_rejects_missing_scenario_not_applicable_and_weak_assertions():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    # 篡改 1：删掉 adminSetup 的 boundary 场景，应报「缺少场景」。
    missing = deepcopy(catalog)
    missing["cases"] = [
        case for case in missing["cases"]
        if not (case["operationId"] == "adminSetup" and case["scenario"] == "boundary")
    ]
    missing["caseCount"] = len(missing["cases"])
    assert any("缺少场景" in problem for problem in delivery.validate_case_catalog(missing, DOCUMENT))

    # 篡改 2：把断言换成非白名单的 response-not-empty，应报「无效断言」。
    weak = deepcopy(catalog)
    weak["cases"][0]["assertions"] = [{"kind": "response-not-empty"}]
    assert any("无效断言" in problem for problem in delivery.validate_case_catalog(weak, DOCUMENT))

    # 篡改 3：把用例状态改为 pending，require_ready=True 时应报「尚未实现」。
    pending = deepcopy(catalog)
    pending["cases"][0]["implementationStatus"] = "pending"
    assert any("尚未实现" in problem for problem in delivery.validate_case_catalog(
        pending, DOCUMENT, require_ready=True,
    ))


# [AI生成]
# 反向用例：只读操作的 no_side_effect 断言必须带完整的固定表集合，
# 不能是子集、不能缺 tables，也不能套用别的操作的表格集合。
def test_catalog_rejects_partial_missing_or_foreign_side_effect_tables():
    catalog = delivery.build_case_skeleton(DOCUMENT)

    # 小工具：取出审查建议接口并发场景用例中的 no_side_effect 断言对象。
    def no_effect_case(target):
        case = next(
            item for item in target["cases"]
            if item["operationId"] == delivery.REVIEW_SUGGESTION_OPERATION_ID
            and item["scenario"] == "concurrency_failure"
        )
        return next(
            item for item in case["assertions"]
            if item["kind"] == "no_side_effect"
        )

    # 篡改 1：只保留一张表（子集），应报恒定集合不一致。
    partial = deepcopy(catalog)
    no_effect_case(partial)["tables"] = ["repository_sync"]
    problems = delivery.validate_case_catalog(partial, DOCUMENT)
    assert any("副作用核对表与操作固定集合不一致" in item for item in problems)

    # 篡改 2：删掉 tables 字段，应报「只读操作缺少固定表集合」。
    absent = deepcopy(catalog)
    no_effect_case(absent).pop("tables")
    problems = delivery.validate_case_catalog(absent, DOCUMENT)
    assert any("只读操作缺少固定表集合" in item for item in problems)

    # 篡改 3：给 AI 设置接口套用审查建议的表集合，应报集合不一致。
    foreign = deepcopy(catalog)
    ai_case = next(
        item for item in foreign["cases"]
        if item["operationId"] == delivery.DEEPSEEK_SETTINGS_OPERATION_ID
        and item["scenario"] == "concurrency_failure"
    )
    ai_no_effect = next(
        item for item in ai_case["assertions"]
        if item["kind"] == "no_side_effect"
    )
    ai_no_effect["tables"] = sorted(delivery.SIDE_EFFECT_TABLES)
    problems = delivery.validate_case_catalog(foreign, DOCUMENT)
    assert any("副作用核对表与操作固定集合不一致" in item for item in problems)


# [AI生成]
# 执行矩阵测试：构造与当前提交一致、全部 passed 的结果列表，校验结果合法，
# 并生成的矩阵应为 passed，且并发场景确实观察到 2 路并行。
def test_matrix_requires_current_execution_results_and_concurrency_observations():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    # Arrange：为目录中每条用例伪造一条 passed 结果，并发场景带 2 次并行观察。
    results = []
    for case in catalog["cases"]:
        results.append({
            "gitHead": "a" * 40,
            "caseId": case["caseId"],
            "operationId": case["operationId"],
            "scenario": case["scenario"],
            "status": "passed",
            "actual": {
                "status": 200,
                "parallelObservations": 2 if case["scenario"] == "concurrency_failure" else 1,
            },
            "assertionSummary": [{"kind": "status", "passed": True}],
        })
    # Assert：结果校验通过，矩阵整体 passed 且计数与接口数一致。
    assert delivery.validate_execution_results(
        results, DOCUMENT, expected_git_head="a" * 40,
    ) == []
    matrix = delivery.build_matrix_from_results(
        results, DOCUMENT, git_head="a" * 40, source_sha256="b" * 64,
    )
    assert matrix["passed"] is True
    expected_operations = len(delivery.operation_inventory(DOCUMENT))
    assert matrix["operationCount"] == expected_operations
    assert matrix["caseCount"] == expected_operations * 6


# [AI生成]
# 反向用例：结果列表缺一条且绑定旧提交、状态 failed，应同时报告缺失与旧提交问题。
def test_matrix_rejects_missing_failed_and_stale_results():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    # Arrange：全部用例标为 failed、gitHead 为 old，并故意删掉最后一条结果。
    results = [{
        "gitHead": "old",
        "caseId": case["caseId"],
        "operationId": case["operationId"],
        "scenario": case["scenario"],
        "status": "failed",
        "actual": {},
        "assertionSummary": [],
    } for case in catalog["cases"]]
    results.pop()
    problems = delivery.validate_execution_results(
        results, DOCUMENT, expected_git_head="new",
    )
    assert any("缺少执行结果" in problem for problem in problems)
    assert any("绑定旧提交" in problem for problem in problems)


# [AI生成]
# 来源清单测试：仓库内真实 manifest.json 应通过校验；提示词路径失效时能报错；
# 同时调用 node 运行脱敏脚本，验证空 HAR 会被拒绝。
def test_provenance_manifest_validates_tags_prompt_and_output_summary(tmp_path):
    manifest = ROOT / "integration_test" / "provenance" / "manifest.json"
    # 真实清单校验应无问题。
    assert delivery.validate_provenance(manifest) == []

    # 篡改：把提示词路径指向不存在的文件，并在 tmp_path 写出临时清单。
    broken = json.loads(manifest.read_text(encoding="utf-8"))
    broken["prompt"] = "provenance/prompts/missing-prompt.md"
    broken_manifest = (
        tmp_path / "integration_test" / "provenance" / "manifest.json"
    )
    broken_manifest.parent.mkdir(parents=True)
    broken_manifest.write_text(
        json.dumps(broken, ensure_ascii=False),
        encoding="utf-8",
    )
    assert any(
        "提示词文件缺失" in problem
        for problem in delivery.validate_provenance(broken_manifest)
    )

    # 调用 Node 脱敏脚本：构造只含空 entries 的 HAR，脚本应以非零码退出并提示 HAR is empty。
    node = shutil.which("node")
    assert node is not None
    har_input = tmp_path / "network"
    har_input.mkdir()
    (har_input / "empty.har").write_text(
        json.dumps({"log": {"entries": []}}),
        encoding="utf-8",
    )
    sanitized = subprocess.run(
        [
            node,
            str(ROOT / "frontend" / "scripts" / "sanitize-network-evidence.mjs"),
            str(har_input),
            str(tmp_path / "sanitized"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert sanitized.returncode != 0
    assert "HAR is empty" in sanitized.stderr


# [AI生成]
# 人工复核清单测试：只要还有任一接口的场景未签署 accepted，复核就保持未完成；
# 全部签署后校验才通过。
def test_human_review_stays_pending_until_every_operation_is_signed():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    review = delivery.build_review_checklist(DOCUMENT, catalog)
    # 初始状态：应提示人工复核未完成。
    assert any("人工复核未完成" in problem for problem in delivery.validate_human_review(review, DOCUMENT))
    # Act：填写复核人、日期、状态，并逐个把场景结论设为 accepted。
    review["reviewer"] = "human-reviewer"
    review["reviewedAt"] = "2026-12-02"
    review["status"] = "completed"
    review["finalConclusion"] = "accepted"
    review["coreAssertionsReviewed"] = True
    for operation in review["operations"]:
        for item in operation["scenarios"].values():
            item["conclusion"] = "accepted"
            item["coreAssertionsReviewed"] = True
    assert delivery.validate_human_review(review, DOCUMENT) == []
