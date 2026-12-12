"""Probability calibration: validation-only fitting, test-only reporting, derived identity."""
import shutil
from pathlib import Path

import pytest
from admin_support import AdminTestClient
from test_artifacts import real_run  # noqa: F401

BACKEND = Path(__file__).resolve().parents[1]
DATASET_MANIFEST = (BACKEND / "data/datasets/openstack-six-v1/"
                    "openstack-six-v1-2011-11-29_2014-02-28.json")


def _tree_hash(directory):
    from jit_baseline.data import sha256
    return {str(path.relative_to(directory)): sha256(path.read_bytes())
            for path in sorted(Path(directory).rglob("*")) if path.is_file()}


@pytest.fixture
def calibration_env(tmp_path, real_run):  # noqa: F811 - fixture argument
    from jit_baseline.catalog_storage import CatalogStorage
    from jit_baseline.data import parse_source
    from jit_baseline.datasets import load_manifest
    from jit_baseline.ml.catalog import ModelCatalog
    from jit_baseline.schemas import resolve
    from jit_baseline.services.model_calibration import ModelCalibrationService

    root = tmp_path / "artifacts"
    shutil.copytree(real_run, root / "baseline")
    store = CatalogStorage(tmp_path / "catalog.sqlite3")
    store.initialize()
    manifest = load_manifest(DATASET_MANIFEST)
    blob = (BACKEND / manifest["file"]["path"]).read_bytes()
    records, quality = parse_source(blob, resolve(manifest["schemaName"]), manifest["cohort"])
    assert quality == manifest["quality"]
    store.import_dataset(manifest, records)
    catalog = ModelCatalog(store, root)
    parent = catalog.register_key("baseline", owner_user_id="alice")["model"]
    return {
        "root": root,
        "store": store,
        "catalog": catalog,
        "service": ModelCalibrationService(catalog),
        "parent": parent,
    }


def test_calibration_reports_validation_and_test_and_keeps_parent_bytes(calibration_env):
    env = calibration_env
    parent_dir = env["root"] / "baseline"
    before = _tree_hash(parent_dir)
    result = env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert result["created"] is True
    assert _tree_hash(parent_dir) == before

    calibration = result["calibration"]
    assert calibration["method"] in {"platt", "isotonic"}
    assert calibration["parentModelId"] == env["parent"]["modelId"]
    from jit_baseline.ml.calibration import calibrator_sha256
    assert calibration["calibratorSha256"] == calibrator_sha256(calibration["calibrator"])
    assert [bucket["range"] for bucket in calibration["test"]["after"]["buckets"]] == [
        [index / 10, (index + 1) / 10] for index in range(10)]
    assert calibration["test"]["after"]["status"] == "computed"
    assert calibration["test"]["after"]["records"] == calibration["test"]["before"]["records"]
    assert calibration["test"]["after"]["positives"] == calibration["test"]["before"]["positives"]
    assert calibration["ranking"]["members"] == calibration["test"]["before"]["records"]
    assert calibration["ranking"]["tieRule"] == "risk-desc,time-desc,id-asc"
    assert "ties" in calibration["ranking"]
    assert calibration["validation"]["brier"] is not None

    derived = env["catalog"].load_model(result["model"]["modelId"])
    snapshot, payload = derived
    assert payload["calibration"]["parentModelId"] == env["parent"]["modelId"]
    from jit_baseline.ml.model import predict_risks
    risks = predict_risks(snapshot.model, snapshot.records, snapshot.schema)
    assert all(0 <= risk <= 1 for risk in risks)
    parent_snapshot, _ = env["catalog"].load_model(env["parent"]["modelId"])
    parent_risks = predict_risks(parent_snapshot.model, parent_snapshot.records,
                                 parent_snapshot.schema)
    assert risks != parent_risks


def test_calibration_projects_into_card_and_analysis_scope(calibration_env):
    from types import SimpleNamespace

    from jit_baseline.services import analysis_scope
    from jit_baseline.services.model_cards import ModelCardService

    env = calibration_env
    result = env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    derived_id = result["model"]["modelId"]
    identity = env["catalog"].identity(derived_id)
    model = analysis_scope._model(SimpleNamespace(catalog=env["catalog"]), {
        "modelId": derived_id, "modelStrategy": "generic-model",
        "algorithm": "logistic-regression-l2-v1", "algorithmName": "逻辑回归",
        "featureSchemaVersion": identity["featureSchemaVersion"],
    })
    assert model["probabilityLabel"] == "校准后概率"
    assert model["calibration"]["parentModelId"] == env["parent"]["modelId"]
    card = ModelCardService(env["catalog"]).get(derived_id)
    assert card["calibrated"] is True
    assert card["calibration"]["test"]["after"]["records"] > 0
    assert len(card["calibration"]["test"]["after"]["buckets"]) == 10
    assert card["name"].endswith("校准）")


def test_calibration_is_idempotent_and_does_not_become_default(calibration_env):
    env = calibration_env
    first = env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    second = env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert first["created"] is True
    assert second["created"] is False
    assert second["model"]["modelId"] == first["model"]["modelId"]
    default_id = env["catalog"].default_model_id()
    assert default_id != first["model"]["modelId"]
    assert env["catalog"].identity(first["model"]["modelId"])["isDefault"] is False


def test_calibration_rejects_tampered_parent(calibration_env):
    from jit_baseline.errors import BaselineError
    env = calibration_env
    model_file = env["root"] / "baseline/model.joblib"
    model_file.write_bytes(model_file.read_bytes() + b"tampered")
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert error.value.code in {"CALIBRATION_UNAVAILABLE", "INTEGRITY_ERROR"}


def test_calibration_cannot_chain(calibration_env):
    from jit_baseline.errors import BaselineError
    env = calibration_env
    first = env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    eligibility = env["service"].eligibility(first["model"]["modelId"])
    assert eligibility["available"] is False
    assert eligibility["calibrated"] is True
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(first["model"]["modelId"], channel="http-admin")
    assert error.value.code == "CALIBRATION_UNAVAILABLE"


def test_calibration_api_permissions_and_idempotency(calibration_env):
    from fastapi.testclient import TestClient

    from jit_baseline.api import create_app

    env = calibration_env
    app = create_app(database=env["store"].path, artifact_root=env["root"])
    parent_id = env["parent"]["modelId"]
    with TestClient(app) as alice:
        alice.post("/api/user/register", json={
            "username": "alice", "password": "alice-password-123"})
        alice_ok = alice.post(f"/api/v1/user/models/{parent_id}/calibrations")
        assert alice_ok.status_code == 201, alice_ok.text
        first = alice_ok.json()
        assert first["created"] is True
        again = alice.post(f"/api/v1/user/models/{parent_id}/calibrations")
        assert again.status_code == 200
        assert again.json()["model"]["modelId"] == first["model"]["modelId"]
        models = alice.get("/api/v1/user/models").json()["models"]
        derived = next(item for item in models if item["modelId"] == first["model"]["modelId"])
        assert derived["calibration"]["parentModelId"] == parent_id
        assert derived["mine"] is True
    with TestClient(app) as bob:
        bob.post("/api/user/register", json={
            "username": "bob", "password": "bob-password-123"})
        denied = bob.post(f"/api/v1/user/models/{parent_id}/calibrations")
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "MODEL_FORBIDDEN"
    with AdminTestClient(app) as admin:
        body = admin.get("/api/v1/models?view=registered").json()
        assert any(item["modelId"] == first["model"]["modelId"] for item in body["models"])
    with TestClient(app) as anonymous:
        assert anonymous.post(f"/api/v1/models/{parent_id}/calibrations").status_code == 401


def test_admin_calibration_endpoint_uses_admin_boundary(calibration_env):
    from fastapi.testclient import TestClient

    from jit_baseline.api import create_app

    env = calibration_env
    app = create_app(database=env["store"].path, artifact_root=env["root"])
    path = f"/api/v1/models/{env['parent']['modelId']}/calibrations"
    with TestClient(app) as anonymous:
        assert anonymous.post(path).status_code == 401
    with AdminTestClient(app) as admin:
        first = admin.post(path)
        assert first.status_code == 201, first.text
        assert first.json()["created"] is True
        second = admin.post(path)
        assert second.status_code == 200
        assert second.json()["model"]["modelId"] == first.json()["model"]["modelId"]
        assert second.json()["model"]["isDefault"] is False


def test_probability_report_uses_ten_equal_width_buckets_and_ece():
    from jit_baseline.ml.calibration import probability_report
    records = [{"label": 0}] * 50 + [{"label": 1}] * 50
    probabilities = [0.1] * 50 + [0.9] * 50
    report = probability_report(records, probabilities)
    assert report["status"] == "computed"
    assert len(report["buckets"]) == 10
    assert report["brier"] == pytest.approx(0.01)
    assert report["ece"] == pytest.approx(0.1)
    assert report["buckets"][1]["records"] == 50
    assert report["buckets"][9]["records"] == 50


def test_probability_report_explains_low_samples():
    from jit_baseline.ml.calibration import probability_report
    report = probability_report([{"label": index % 2} for index in range(10)],
                                [0.5] * 10)
    assert report["status"] == "unavailable"
    assert report["brier"] is None
    assert "少于所需" in report["reason"]


def test_selection_rejects_non_positive_platt_slope():
    from jit_baseline.ml.calibration import select_calibrator
    records = [{"label": 0 if index < 100 else 1} for index in range(200)]
    probabilities = [0.9 if index < 100 else 0.1 for index in range(200)]
    selection = select_calibrator(records, probabilities)
    platt = next(candidate for candidate in selection["candidates"]
                 if candidate["method"] == "platt")
    assert platt["valid"] is False
    assert "非正斜率" in platt["reason"]


def test_isotonic_selection_reports_ties_and_ranking():
    from jit_baseline.ml.calibration import select_calibrator
    records = [{"label": index % 7 == 0} for index in range(1000)]
    probabilities = [(index % 13) / 13 for index in range(1000)]
    selection = select_calibrator(records, probabilities)
    assert selection["status"] == "selected"
    ties = selection["candidates"]
    assert all("labels" not in candidate for candidate in ties)
    assert selection["rule"]


def test_selection_explains_low_validation_samples():
    from jit_baseline.ml.calibration import select_calibrator
    records = [{"label": index % 2} for index in range(50)]
    selection = select_calibrator(records, [0.5] * 50)
    assert selection["status"] == "unavailable"
    assert "少于所需" in selection["reason"]
