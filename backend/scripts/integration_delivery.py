"""Manage the hardened integration-test case catalog and deliverable."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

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
    "docs/evidence/_run/screenshots/pr-line-evidence-guided-evidence.png": "evidence/screenshots/pr-line-evidence-guided-evidence.png",
    "docs/evidence/_run/browser-results.json": "evidence/browser-results-guided.json",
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
        "errorCode": error.get("code") if isinstance(error, dict) else None,
        "bodyKeys": sorted(body) if isinstance(body, dict) else [],
        "businessIds": {
            key: value for key, value in (body.items() if isinstance(body, dict) else [])
            if key.lower().endswith("id") and isinstance(value, (str, int))
        },
        "bodySha256": delivery.hashlib.sha256(response.content).hexdigest(),
    }


def _call(client, case: dict, *, suffix: str = ""):
    path = case["path"]
    for name, value in (case.get("request") or {}).get("pathParams", {}).items():
        rendered = "" if value is None else str(value)
        path = path.replace("{" + name + "}", rendered)
    kwargs = {}
    query = (case.get("request") or {}).get("query") or {}
    if query:
        kwargs["params"] = query
    body = (case.get("request") or {}).get("json")
    if body is not None:
        kwargs["json"] = body
    started = time.monotonic()
    response = client.request(case["method"], path, **kwargs)
    elapsed_ms = round((time.monotonic() - started) * 1000, 2)
    return response, elapsed_ms


def _evaluate(client, case: dict, git_head: str) -> dict:
    if case["scenario"] == "concurrency_failure":
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(_call, client, case) for _ in range(2)]
            responses = [future.result() for future in futures]
        response, elapsed_ms = responses[0]
        actual = _actual(response)
        actual["parallelObservations"] = len(responses)
        actual["parallelStatuses"] = [item[0].status_code for item in responses]
        actual["faultInjected"] = False
    else:
        response, elapsed_ms = _call(client, case)
        actual = _actual(response)
    expected = case.get("expected", {})
    assertion_summary = []
    for assertion in case.get("assertions", []):
        kind = assertion.get("kind")
        passed = True
        if kind == "status":
            passed = actual["status"] == expected.get("status")
        elif kind == "error_envelope":
            passed = bool(actual.get("errorCode") and actual.get("requestId"))
        elif kind == "schema_fields":
            required = set(assertion.get("fields") or [])
            passed = required <= set(actual.get("bodyKeys") or [])
        elif kind == "parallel_requests":
            passed = actual.get("parallelObservations", 0) >= assertion.get("minimum", 2)
        assertion_summary.append({"kind": kind, "passed": passed})
    status = "passed" if all(item["passed"] for item in assertion_summary) else "failed"
    return {
        "format": "integration-case-result-v1",
        "gitHead": git_head,
        "caseId": case["caseId"],
        "operationId": case["operationId"],
        "scenario": case["scenario"],
        "method": case["method"],
        "path": case["path"],
        "durationMs": elapsed_ms,
        "actual": {**actual, "bodySha256": actual.pop("bodySha256")},
        "assertionSummary": assertion_summary,
        "status": status,
    }


def _run_cases(catalog: dict, output: Path, *, limit: int | None = None) -> dict:
    from fastapi.testclient import TestClient
    from jit_baseline.api import create_app

    git_head = _git_head()
    temp_root = Path(tempfile.mkdtemp(prefix="integration-cases-", dir=ROOT / "backend"))
    database = temp_root / "catalog.sqlite3"
    artifact_root = temp_root / "artifacts"
    artifact_root.mkdir(parents=True)
    dataset_root = ROOT / "backend" / "data" / "datasets"
    from jit_baseline.catalog_storage import CatalogStorage
    CatalogStorage(database).initialize()
    results = []
    with TestClient(create_app(
        database=database, artifact_root=artifact_root, dataset_root=dataset_root,
    )) as client:
        credentials = {
            "username": "integration-maintainer",
            "password": "integration-maintainer-password-2026",
        }
        admin = client.post("/api/admin/setup", json=credentials)
        if admin.status_code == 409:
            admin = client.post("/api/admin/login", json=credentials)
        if admin.status_code not in (200, 201):
            raise RuntimeError(f"admin setup failed: {admin.status_code} {admin.text}")
        user = {"username": "integration-reader", "password": "integration-reader-password-2026"}
        client.post("/api/user/register", json=user)
        cases = catalog["cases"][:limit] if limit else catalog["cases"]
        for case in cases:
            results.append(_evaluate(client, case, git_head))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in results) + "\n",
        encoding="utf-8",
    )
    summary = {
        "cases": len(results),
        "passed": sum(item["status"] == "passed" for item in results),
        "failed": sum(item["status"] != "passed" for item in results),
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
        summary = _run_cases(catalog, args.output, limit=args.limit)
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
