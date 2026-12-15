"""校验多语言能力真实响应、人工 OpenAPI 严格契约与旧报告兼容性。"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import logging
import sys
import tempfile
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient
from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage

CURRENT_EVIDENCE = ROOT / "docs/evidence/improve-multilanguage-rigor/end-to-end-evidence.json"
LEGACY_EVIDENCE = ROOT / "docs/evidence/add-multilanguage-end-to-end-evidence/end-to-end-evidence.json"


def validator(document: dict, ref: str) -> jsonschema.Draft202012Validator:
    schema = {"$ref": ref, "components": document["components"]}
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker())


def validation_errors(validator_instance, value) -> list[str]:
    errors = sorted(validator_instance.iter_errors(value), key=lambda item: list(item.path))
    return [
        f"{'.'.join(map(str, item.path)) or '<root>'}: {item.message}"
        for item in errors[:10]
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--openapi", type=Path, default=ROOT / "docs/api/openapi.yaml")
    args = parser.parse_args()
    logging.getLogger("jit.catalog").setLevel(logging.WARNING)
    openapi_path = args.openapi.resolve()
    document = yaml.safe_load(openapi_path.read_text(encoding="utf-8"))
    capabilities_validator = validator(document, "#/components/schemas/MultilanguageCapabilities")
    evidence_validator = validator(document, "#/components/schemas/MultilanguageEndToEndEvidence")

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        storage = CatalogStorage(root / "catalog.sqlite3")
        storage.initialize()
        app = create_app(database=storage.path, artifact_root=root / "artifacts")
        with TestClient(app) as client:
            response = client.get("/api/v1/capabilities/multilanguage")
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else None
    errors = [] if response.status_code == 200 else [f"HTTP {response.status_code}"]
    if body is not None:
        errors.extend(validation_errors(capabilities_validator, body))
    current = json.loads(CURRENT_EVIDENCE.read_text(encoding="utf-8"))
    legacy = json.loads(LEGACY_EVIDENCE.read_text(encoding="utf-8"))
    errors.extend(f"current: {item}" for item in validation_errors(evidence_validator, current))
    errors.extend(f"legacy: {item}" for item in validation_errors(evidence_validator, legacy))

    negative_count = 0
    rejected = 0
    if body is not None and not errors:
        method = next(iter(current["repositories"][0]["rigor"]["methods"]))
        negatives = [
            lambda evidence: evidence["repositories"][0]["rigor"].__setitem__(
                "unexpected", True),
            lambda evidence: evidence["repositories"][0]["rigor"].pop("baselines"),
            lambda evidence: evidence["repositories"][0]["rigor"]["methods"][method][
                "comparisons"]["time"]["averagePrecision"].__setitem__(
                    "verdict", "significant"),
            lambda evidence: evidence["repositories"][0]["rigor"]["methods"][method][
                "metrics"].__setitem__("averagePrecision", 1.5),
        ]
        negative_count = len(negatives)
        for mutate in negatives:
            mutated = copy.deepcopy(current)
            mutate(mutated)
            if not evidence_validator.is_valid(mutated):
                rejected += 1
            else:
                errors.append("反例未被严格契约拒绝")

    repositories = (body or {}).get("endToEndEvidence", {}).get("repositories", [])
    rigor_methods = sum(len(repository["rigor"]["methods"]) for repository in repositories
                        if repository.get("rigor"))
    rigor_baselines = sum(len(repository["rigor"]["baselines"]) for repository in repositories
                          if repository.get("rigor"))
    sample = None
    if repositories and repositories[0].get("rigor"):
        rigor = repositories[0]["rigor"]
        method_id = next(iter(rigor["methods"]))
        method = rigor["methods"][method_id]
        sample = {
            "repository": repositories[0]["id"],
            "rigorKeys": list(rigor),
            "bootstrap": rigor["bootstrap"],
            "intersection": {
                "members": rigor["intersection"]["members"],
                "positives": rigor["intersection"]["positives"],
                "negatives": rigor["intersection"]["negatives"],
                "ordering": rigor["intersection"]["ordering"],
            },
            "method": {
                "id": method_id,
                "label": method["label"],
                "metrics": method["metrics"],
                "averagePrecisionInterval": method["intervals"]["averagePrecision"],
                "averagePrecisionComparisons": {
                    kind: method["comparisons"][kind]["averagePrecision"]
                    for kind in ("time", "random")
                },
                "comparisonSummary": method["comparisonSummary"],
            },
        }
    result = {
        "openapiSha256": hashlib.sha256(openapi_path.read_bytes()).hexdigest(),
        "httpStatus": response.status_code,
        "repositories": len(repositories),
        "rigorMethods": rigor_methods,
        "rigorBaselines": rigor_baselines,
        "currentEvidenceValid": not any(item.startswith("current:") for item in errors),
        "legacyEvidenceValid": not any(item.startswith("legacy:") for item in errors),
        "negativeCases": negative_count,
        "negativeCasesRejected": rejected,
        "responseSample": sample,
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
