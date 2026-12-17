"""多语言能力真实响应与人工 OpenAPI 严格契约测试。"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage

yaml = pytest.importorskip("yaml")
jsonschema = pytest.importorskip("jsonschema")

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = ROOT / "docs/api/openapi.yaml"
CURRENT_EVIDENCE = ROOT / "docs/evidence/improve-multilanguage-rigor/end-to-end-evidence.json"
LEGACY_EVIDENCE = ROOT / "docs/evidence/add-multilanguage-end-to-end-evidence/end-to-end-evidence.json"
REQUIRED_METHODS = {
    "logistic-regression-l2-v1",
    "random-forest-v1",
    "mlp-v1",
    "jitline-user-train-v1",
    "codebert-semantic-lr-user-train-v1",
}


@lru_cache(maxsize=1)
def document() -> dict:
    return yaml.safe_load(DOCUMENT.read_text(encoding="utf-8"))


def component_validator(ref: str) -> jsonschema.Draft202012Validator:
    schema = {"$ref": ref, "components": document()["components"]}
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker())


def response_schema() -> dict:
    return document()["paths"]["/api/v1/capabilities/multilanguage"]["get"][
        "responses"]["200"]["content"]["application/json"]["schema"]


def test_rigor_component_schemas_are_strict_objects():
    schemas = document()["components"]["schemas"]
    names = [name for name in schemas if name.startswith("MultilanguageRigor")]
    assert set(names) == {
        "MultilanguageRigor",
        "MultilanguageRigorBootstrap",
        "MultilanguageRigorIntersection",
        "MultilanguageRigorMetrics",
        "MultilanguageRigorInterval",
        "MultilanguageRigorIntervals",
        "MultilanguageRigorComparison",
        "MultilanguageRigorComparisonSet",
        "MultilanguageRigorComparisons",
        "MultilanguageRigorBaseline",
        "MultilanguageRigorBaselines",
        "MultilanguageRigorMethod",
        "MultilanguageRigorRepository",
        "MultilanguageRigorMethodIdentity",
        "MultilanguageRigorLabels",
    }
    for name in names:
        schema = schemas[name]
        jsonschema.Draft202012Validator.check_schema(schema)
        assert schema["type"] == "object", name
        assert schema["additionalProperties"] is False, name
        assert schema["required"], name


def test_multilanguage_capabilities_response_matches_strict_openapi_contract(tmp_path):
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    app = create_app(database=storage.path, artifact_root=tmp_path / "artifacts")
    with TestClient(app) as client:
        response = client.get("/api/v1/capabilities/multilanguage")
    assert response.status_code == 200, response.text
    body = response.json()
    component_validator("#/components/schemas/MultilanguageCapabilities").validate(body)
    schema = response_schema()
    assert schema["$ref"] == "#/components/schemas/MultilanguageCapabilities"
    validator = jsonschema.Draft202012Validator(
        {**schema, "components": document()["components"]},
        format_checker=jsonschema.FormatChecker())
    validator.validate(body)

    evidence = body["endToEndEvidence"]
    assert len(evidence["repositories"]) == 3
    for repository in evidence["repositories"]:
        rigor = repository["rigor"]
        assert rigor is not None
        assert rigor["schema"] == "multilanguage-jit-rigor-v1"
        assert set(rigor["methods"]) == REQUIRED_METHODS
        assert set(rigor["baselines"]) == {"time", "random"}
        for method in rigor["methods"].values():
            assert set(method["metrics"]) == {
                "averagePrecision", "rocAuc", "recall20Loc", "popt"}
            assert set(method["intervals"]) == {
                "averagePrecision", "rocAuc", "recall20Loc", "popt"}
            assert set(method["comparisons"]) == {"time", "random"}
    assert evidence == json.loads(CURRENT_EVIDENCE.read_text(encoding="utf-8"))


def test_legacy_report_without_rigor_remains_contract_compatible():
    legacy = json.loads(LEGACY_EVIDENCE.read_text(encoding="utf-8"))
    assert all("rigor" not in repository for repository in legacy["repositories"])
    validator = component_validator("#/components/schemas/MultilanguageEndToEndEvidence")
    validator.validate(legacy)

    explicit_null = copy.deepcopy(legacy)
    for repository in explicit_null["repositories"]:
        repository["rigor"] = None
    validator.validate(explicit_null)

    current_without_rigor = json.loads(CURRENT_EVIDENCE.read_text(encoding="utf-8"))
    for repository in current_without_rigor["repositories"]:
        repository.pop("rigor")
    validator.validate(current_without_rigor)


def test_rigor_contract_rejects_unknown_and_incomplete_nested_fields():
    evidence = json.loads(CURRENT_EVIDENCE.read_text(encoding="utf-8"))
    validator = component_validator("#/components/schemas/MultilanguageEndToEndEvidence")
    validator.validate(evidence)
    method = next(iter(evidence["repositories"][0]["rigor"]["methods"]))

    def mutate(action):
        value = copy.deepcopy(evidence)
        action(value["repositories"][0]["rigor"])
        return value

    negative_cases = [
        ("unknown-root", lambda rigor: rigor.__setitem__("unexpected", True)),
        ("unknown-bootstrap", lambda rigor: rigor["bootstrap"].__setitem__("extra", 1)),
        ("unknown-intersection", lambda rigor: rigor["intersection"].__setitem__("extra", 1)),
        ("unknown-metrics", lambda rigor: rigor["methods"][method]["metrics"].__setitem__("extra", 0.5)),
        ("unknown-interval", lambda rigor: rigor["methods"][method]["intervals"][
            "averagePrecision"].__setitem__("extra", 1)),
        ("unknown-comparison", lambda rigor: rigor["methods"][method]["comparisons"]["time"][
            "averagePrecision"].__setitem__("extra", 1)),
        ("unknown-baseline", lambda rigor: rigor["baselines"]["time"].__setitem__("extra", True)),
        ("unknown-repository", lambda rigor: rigor["repository"].__setitem__("extra", "value")),
        ("unknown-identity", lambda rigor: rigor["methodsByIdentity"][method].__setitem__("extra", "value")),
        ("unknown-labels", lambda rigor: rigor["labels"].__setitem__("extra", "value")),
        ("missing-bootstrap", lambda rigor: rigor.pop("bootstrap")),
        ("missing-baselines", lambda rigor: rigor.pop("baselines")),
        ("missing-comparison-time", lambda rigor: rigor["methods"][method]["comparisons"].pop("time")),
        ("missing-comparison-verdict", lambda rigor: rigor["methods"][method]["comparisons"]["time"][
            "averagePrecision"].pop("verdict")),
        ("missing-interval-high", lambda rigor: rigor["methods"][method]["intervals"][
            "averagePrecision"].pop("high")),
        ("missing-limitations", lambda rigor: rigor.pop("limitations")),
        ("invalid-verdict", lambda rigor: rigor["methods"][method]["comparisons"]["time"][
            "averagePrecision"].__setitem__("verdict", "significant")),
        ("out-of-range-metric", lambda rigor: rigor["methods"][method]["metrics"].__setitem__(
            "averagePrecision", 1.2)),
        ("invalid-member-sha", lambda rigor: rigor["intersection"].__setitem__("memberSha256", "abc")),
        ("wrong-bootstrap-runs", lambda rigor: rigor["bootstrap"].__setitem__("runs", 999)),
        ("wrong-bootstrap-confidence", lambda rigor: rigor["bootstrap"].__setitem__("confidence", 0.9)),
        ("wrong-label-type", lambda rigor: rigor["labels"].__setitem__("averagePrecision", 1)),
    ]
    for label, action in negative_cases:
        assert not validator.is_valid(mutate(action)), label
