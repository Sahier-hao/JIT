"""Hardened integration-test case catalog tests.

[AI生成]: 9 条
[AI生成-人工修改]: 0 条
[手写]: 0 条
来源提示词: integration_test/provenance/prompts/integration-delivery.md
"""
import json
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path

from jit_baseline import integration_delivery as delivery

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = delivery.load_openapi()


# [AI生成]
def test_generated_catalog_covers_current_openapi_and_four_admin_auth_operations():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    operations = delivery.operation_inventory(DOCUMENT)

    assert catalog["operationCount"] == len(operations)
    assert catalog["businessOperationCount"] == len(operations) - 4
    assert catalog["adminAuthOperationCount"] == 4
    assert catalog["caseCount"] == len(operations) * 6
    assert {
        case["operationId"] for case in catalog["cases"] if case["adminAuth"]
    } == delivery.ADMIN_AUTH_OPERATION_IDS
    assert delivery.validate_case_catalog(catalog, DOCUMENT) == []
    operations = {item["operationId"]: item for item in operations}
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
    evidence = operations["getEvaluationEvidence"]["operation"]
    fields = delivery._response_fields(DOCUMENT, evidence, 200)
    assert "evidenceId" in fields
    assert "generatedUtc" not in fields
    by_key = {(case["operationId"], case["scenario"]): case for case in catalog["cases"]}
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
    admin_boundary = by_key[("calibrateModel", "boundary")]
    assert admin_boundary["expected"]["statuses"] == [422]
    assert {"kind": "error_code", "value": "CALIBRATION_UNAVAILABLE"} in admin_boundary["assertions"]
    user_boundary = by_key[("calibrateUserModel", "boundary")]
    assert user_boundary["request"]["pathParams"]["modelId"].startswith(
        "{{fixture:calibrationOutsider")
    assert user_boundary["expected"]["statuses"] == [403]
    assert {"kind": "error_code", "value": "MODEL_FORBIDDEN"} in user_boundary["assertions"]

    _assert_line_ranking_catalog(by_key)
    _assert_line_ranking_contract_checks()
    _assert_review_suggestion_catalog(by_key)
    _assert_review_suggestion_contract_checks()
    _assert_deepseek_save_catalog(by_key)


def _assert_line_ranking_catalog(by_key):
    """行级排序六场景绑定真实固定快照、运行与模型证据，而不是通用同步夹具。"""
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
    contract = next(item for item in normal["assertions"]
                    if item["kind"] == "line_ranking_contract")
    assert contract["counts"] == "{{fixture:lineRankingCounts}}"
    assert contract["addedLines"] == "{{fixture:lineRankingAddedLines}}"
    assert contract["minScoredFiles"] == 2

    missing = line["missing_required"]
    assert missing["request"]["query"] == {}
    assert missing["expected"]["statuses"] == [422]
    assert {"kind": "error_code", "value": "INPUT_INVALID"} in missing["assertions"]

    invalid = line["invalid_input"]
    assert invalid["request"]["query"] == {
        "syncId": "{{fixture:lineRankingUnknownSyncId}}"}
    assert invalid["expected"]["statuses"] == [404]
    assert {"kind": "error_code", "value": "NOT_FOUND"} in invalid["assertions"]

    boundary = line["boundary"]
    assert boundary["request"]["pathParams"] == {"snapshotId": "{{fixture:snapshotId}}"}
    assert boundary["request"]["query"] == {
        "syncId": "{{fixture:lineRankingUnavailableSyncId}}"}
    assert boundary["expected"]["statuses"] == [409]
    assert {"kind": "error_code", "value": "LINE_RANKING_UNAVAILABLE"} in boundary["assertions"]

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

    concurrent = line["concurrency_failure"]
    kinds = {item["kind"] for item in concurrent["assertions"]}
    assert {"parallel_requests", "no_side_effect", "line_ranking_contract"} <= kinds
    assert concurrent["parallelCalls"] == 2
    assert concurrent["faultInjection"] is True


def _assert_line_ranking_contract_checks():
    """独立校验按 PR 总分母重算档位、并列组、跨文件计数与固定新增行。"""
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
    assert delivery.line_ranking_problems(payload, **expected) == []

    swapped = deepcopy(payload)
    swapped["lines"][0]["tier"] = "elevated"
    swapped["lines"][1]["tier"] = "top"
    assert any(
        "档位" in problem
        for problem in delivery.line_ranking_problems(swapped, **expected)
    )

    denominator = deepcopy(payload)
    denominator["population"]["scoredLines"] = 3
    assert any(
        "总母数" in problem
        for problem in delivery.line_ranking_problems(denominator, **expected)
    )

    counts = deepcopy(expected)
    counts["counts"] = {"a.ts": 2, "b.ts": 1}
    assert any(
        "a.ts 文件计数" in problem
        for problem in delivery.line_ranking_problems(payload, **counts)
    )

    added = deepcopy(expected)
    added["added_lines"] = {"a.ts": [1, 2], "b.ts": [1]}
    assert any(
        "不在固定 patch" in problem
        for problem in delivery.line_ranking_problems(payload, **added)
    )

    statuses = deepcopy(expected)
    statuses["statuses"] = {"a.ts": "scored", "b.ts": "deleted"}
    assert any(
        "b.ts 文件状态" in problem
        for problem in delivery.line_ranking_problems(payload, **statuses)
    )


def _assert_review_suggestion_catalog(by_key):
    """审查建议六场景读取真实已保存解释、固定提交与受控 SZZ 文件证据。"""
    cases = {
        scenario: by_key[("getRepositoryReviewSuggestions", scenario)]
        for scenario in delivery.SCENARIOS
    }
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


def _assert_review_suggestion_contract_checks():
    """独立校验建议身份、贡献方向、来源边界、模板字段与缺陷类型范围。"""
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

    swapped = deepcopy(payload)
    swapped["suggestions"][0]["direction"] = "decreases"
    assert any(
        "方向与符号" in problem
        for problem in delivery.review_suggestion_problems(swapped, **expected)
    )

    source = deepcopy(payload)
    source["suggestionSources"]["template"]["version"] = "commit-template-v2"
    assert any(
        "建议来源边界" in problem
        for problem in delivery.review_suggestion_problems(source, **expected)
    )

    method = deepcopy(payload)
    method["suggestions"][0]["explanationMethod"] = "linear-logodds-v1"
    assert any(
        "解释方法" in problem
        for problem in delivery.review_suggestion_problems(method, **expected)
    )

    rationale = deepcopy(payload)
    rationale["suggestions"][0]["rationale"] = "新增行数（la）本次值 120。"
    assert any(
        "贡献数值" in problem
        for problem in delivery.review_suggestion_problems(rationale, **expected)
    )

    scope = deepcopy(payload)
    scope["defectTypes"]["scope"] = "file"
    assert any(
        "范围与 path" in problem
        for problem in delivery.review_suggestion_problems(scope, **expected)
    )

    available = deepcopy(payload)
    available["defectTypes"]["status"] = "available"
    assert any(
        "可用但没有类型" in problem
        for problem in delivery.review_suggestion_problems(available, **expected)
    )

    degraded = deepcopy(payload)
    degraded["explanation"].update(
        status="not-generated", unit=None, generatedAt=None,
        reasonCode="EXPLANATION_NOT_GENERATED", reason="当前方法尚未生成已保存解释。",
    )
    assert any(
        "解释不可用却存在建议" in problem
        for problem in delivery.review_suggestion_problems(degraded, **expected)
    )

    identity = dict(expected, repository_id="repo-2")
    assert any(
        "仓库身份" in problem
        for problem in delivery.review_suggestion_problems(payload, **identity)
    )

    baseline = dict(expected, suggestion={"baseline": 21})
    assert any(
        "baseline 与固定证据" in problem
        for problem in delivery.review_suggestion_problems(payload, **baseline)
    )


# [AI生成]
# [AI生成]
def test_extended_operations_bind_real_fixtures_scenarios_and_business_assertions():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    by_key = {(case["operationId"], case["scenario"]): case for case in catalog["cases"]}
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

    assert by_key[("updateUserProfile", "missing_required")]["request"]["json"] == {}
    assert by_key[("updateUserProfile", "missing_required")]["expected"]["statuses"] == [200]
    assert by_key[("updateUserProfile", "missing_required")]["assertions"][2] == {
        "kind": "field_equals", "path": "displayName", "value": None,
    }
    assert by_key[("linkUserGithub", "boundary")]["expected"]["statuses"] == [409]
    assert {"kind": "error_code", "value": "GITHUB_CONNECTION_REQUIRED"} in by_key[
        ("linkUserGithub", "boundary")]["assertions"]
    issue = by_key[("previewCurationVersion", "invalid_input")]
    assert issue["request"]["json"]["datasetVersion"] == {"invalid": True}
    assert {"kind": "error_code", "value": "INPUT_INVALID"} in issue["assertions"]
    export = by_key[("exportUserDataset", "business_assertion")]
    contract = next(item for item in export["assertions"]
                    if item["kind"] == "binary_zip_contract")
    assert "SHA256SUMS" in contract["members"]
    assert "{{fixture:curationSourceVersion}}.curation.jsonl" in contract[
        "forbiddenMembers"]
    start_import = by_key[("startUserDatasetImport", "normal")]
    assert start_import["request"]["bodyFixture"] == "userImportTaskNormalCsvBytes"
    assert start_import["request"]["contentType"] == "text/csv"
    register = by_key[("registerUser", "concurrency_failure")]
    assert {"kind": "single_user_account",
            "username": "{{fixture:registerConcurrentUsername}}",
            "createdStatus": 201, "conflictCode": "USERNAME_TAKEN"} in register["assertions"]
    szz = by_key[("getProjectAnalysisDatasetSzzFlow", "invalid_input")]
    assert {"kind": "error_code", "value": "INPUT_INVALID"} in szz["assertions"]


def test_catalog_rejects_duplicate_unknown_and_shared_case_identities():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    duplicate = deepcopy(catalog)
    duplicate["cases"][1]["caseId"] = duplicate["cases"][0]["caseId"]
    assert any("重复 caseId" in problem for problem in delivery.validate_case_catalog(duplicate, DOCUMENT))

    unknown = deepcopy(catalog)
    unknown["cases"][0]["operationId"] = "unknownOperation"
    assert any("未知 operationId" in problem for problem in delivery.validate_case_catalog(unknown, DOCUMENT))

    scenario = deepcopy(catalog)
    scenario["cases"][0]["scenario"] = "not-applicable"
    assert any("未知场景" in problem for problem in delivery.validate_case_catalog(scenario, DOCUMENT))


# [AI生成]
def test_catalog_rejects_missing_scenario_not_applicable_and_weak_assertions():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    missing = deepcopy(catalog)
    missing["cases"] = [
        case for case in missing["cases"]
        if not (case["operationId"] == "adminSetup" and case["scenario"] == "boundary")
    ]
    missing["caseCount"] = len(missing["cases"])
    assert any("缺少场景" in problem for problem in delivery.validate_case_catalog(missing, DOCUMENT))

    weak = deepcopy(catalog)
    weak["cases"][0]["assertions"] = [{"kind": "response-not-empty"}]
    assert any("无效断言" in problem for problem in delivery.validate_case_catalog(weak, DOCUMENT))

    pending = deepcopy(catalog)
    pending["cases"][0]["implementationStatus"] = "pending"
    assert any("尚未实现" in problem for problem in delivery.validate_case_catalog(
        pending, DOCUMENT, require_ready=True,
    ))


# [AI生成]
def test_catalog_rejects_partial_missing_or_foreign_side_effect_tables():
    catalog = delivery.build_case_skeleton(DOCUMENT)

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

    partial = deepcopy(catalog)
    no_effect_case(partial)["tables"] = ["repository_sync"]
    problems = delivery.validate_case_catalog(partial, DOCUMENT)
    assert any("副作用核对表与操作固定集合不一致" in item for item in problems)

    absent = deepcopy(catalog)
    no_effect_case(absent).pop("tables")
    problems = delivery.validate_case_catalog(absent, DOCUMENT)
    assert any("只读操作缺少固定表集合" in item for item in problems)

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
def test_matrix_requires_current_execution_results_and_concurrency_observations():
    catalog = delivery.build_case_skeleton(DOCUMENT)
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
def test_matrix_rejects_missing_failed_and_stale_results():
    catalog = delivery.build_case_skeleton(DOCUMENT)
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
def test_provenance_manifest_validates_tags_prompt_and_output_summary(tmp_path):
    manifest = ROOT / "integration_test" / "provenance" / "manifest.json"
    assert delivery.validate_provenance(manifest) == []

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
def test_human_review_stays_pending_until_every_operation_is_signed():
    catalog = delivery.build_case_skeleton(DOCUMENT)
    review = delivery.build_review_checklist(DOCUMENT, catalog)
    assert any("人工复核未完成" in problem for problem in delivery.validate_human_review(review, DOCUMENT))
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
