from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage


def test_multilanguage_capabilities_are_read_only_and_expose_no_models(tmp_path):
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    app = create_app(database=storage.path, artifact_root=tmp_path / "artifacts")
    with TestClient(app) as client:
        response = client.get("/api/v1/capabilities/multilanguage")

    assert response.status_code == 200
    body = response.json()
    assert body["schema"] == "multilanguage-jit-capabilities-v1"
    assert body["modelSelection"] == "not-available"
    assert body["selectableModels"] == []
    assert {item["id"] for item in body["languages"]} == {
        "java", "javascript", "typescript", "python", "c", "cpp", "go",
    }
    assert all(item["status"] != "release-qualified" for item in body["languages"])
    python = next(item for item in body["languages"] if item["id"] == "python")
    assert python["repositoryCount"] == 2
    assert python["formalCells"] == 1
    assert body["evidence"]["statusSha256"]
