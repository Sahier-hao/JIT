"""Hardened integration-test case catalog tests.

[AI生成]: 7 条
[AI生成-人工修改]: 0 条
[手写]: 0 条
来源提示词: integration_test/provenance/prompts/integration-delivery.md
"""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess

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


# [AI生成]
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
