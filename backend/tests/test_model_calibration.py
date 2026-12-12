"""Probability calibration: validation-only fitting, test-only reporting, derived identity."""
import copy
import json
import shutil
from pathlib import Path

import pytest
from admin_support import AdminTestClient
from test_artifacts import real_run  # noqa: F401

BACKEND = Path(__file__).resolve().parents[1]
DATASET_MANIFEST = (BACKEND / "data/datasets/openstack-six-v1/"
                    "openstack-six-v1-2011-11-29_2014-02-28.json")
CURRENT_V2_RUN = BACKEND / "artifacts/jit-current-v2-pooled-logistic-regression-l2-v1"
CURRENT_V2_MANIFEST = (BACKEND / "data/datasets/jit-current-v2-pooled/"
                       "jit-current-v2-pooled-2022-01-01_2024-12-25.json")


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


@pytest.fixture
def current_v2_env(tmp_path):
    from jit_baseline.catalog_storage import CatalogStorage
    from jit_baseline.data import parse_source
    from jit_baseline.datasets import load_manifest
    from jit_baseline.ml.catalog import ModelCatalog
    from jit_baseline.schemas import resolve
    from jit_baseline.services.model_calibration import ModelCalibrationService

    if not (CURRENT_V2_RUN / "manifest.json").is_file() or not CURRENT_V2_MANIFEST.is_file():
        pytest.skip("本机没有 current-v2 冻结产物")
    manifest = load_manifest(CURRENT_V2_MANIFEST)
    csv_path = BACKEND / manifest["file"]["path"]
    if not csv_path.is_file():
        pytest.skip("本机没有 current-v2 训练输入")
    root = tmp_path / "artifacts"
    shutil.copytree(CURRENT_V2_RUN, root / "baseline")
    records, quality = parse_source(csv_path.read_bytes(),
                                    resolve(manifest["schemaName"]), manifest["cohort"])
    assert quality == manifest["quality"]
    store = CatalogStorage(tmp_path / "catalog.sqlite3")
    store.initialize()
    store.import_dataset(manifest, records)
    catalog = ModelCatalog(store, root)
    parent = catalog.register_key("baseline")["model"]
    return {
        "root": root,
        "store": store,
        "catalog": catalog,
        "service": ModelCalibrationService(catalog),
        "parent": parent,
    }


def _fake_calibration_entry():
    from jit_baseline.ml.calibration import calibrator_sha256
    calibrator = {"method": "platt", "parameters": {"a": 1.0, "b": 0.0}}
    return {
        "format": "probability-calibration-v1",
        "parentModelId": "parent-00000000",
        "parentName": "父模型",
        "parentRunId": "run-00000000",
        "parentModelSha256": "0" * 64,
        "method": "platt",
        "methodLabel": "Platt / sigmoid",
        "calibrator": calibrator,
        "calibratorSha256": calibrator_sha256(calibrator),
        "selectionRule": "验证集 Brier，其次 log loss，最后 Platt",
        "selectionCompared": "brier",
    }


def _seal_calibration_claim(target, entry):
    """让普通产物自带一份结构完整、身份自洽的校准声明。"""
    from jit_baseline.artifacts import identity
    from jit_baseline.data import sha256
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    manifest["config"]["calibration"] = entry
    manifest["runId"] = identity(manifest["config"])
    summary = json.loads((target / "summary.json").read_text(encoding="utf-8"))
    summary["runId"] = manifest["runId"]
    summary["calibration"] = entry
    (target / "summary.json").write_text(json.dumps(summary, ensure_ascii=False),
                                         encoding="utf-8")
    manifest["files"]["summary.json"] = sha256((target / "summary.json").read_bytes())
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False),
                                          encoding="utf-8")


def _validation_members(env, labels=(1, 0)):
    """Pick one member per requested label from the frozen validation partition."""
    identity = env["catalog"].identity(env["parent"]["modelId"])
    version = identity["artifactDatasetVersion"]
    split = json.loads((env["root"] / "baseline/split.json").read_text(encoding="utf-8"))
    ids = split["partitions"]["validation"]["ids"]
    commits = {commit["commitId"]: commit for commit in env["store"].commits(version)}
    picked = []
    for label in labels:
        picked.append(next(commit_id for commit_id in ids
                           if commits[commit_id]["label"] == label))
    return version, picked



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


def test_concurrent_calibration_reuses_the_published_artifact(calibration_env, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from itertools import count
    from threading import Barrier

    from jit_baseline.ml import calibration

    env = calibration_env
    dump = calibration.joblib.dump
    serialization = count()
    both_serialized = Barrier(2)

    def dump_with_distinct_bytes(model, filename):
        result = dump(model, filename, compress=next(serialization) % 2)
        both_serialized.wait(timeout=60)
        return result

    monkeypatch.setattr(calibration.joblib, "dump", dump_with_distinct_bytes)

    def calibrate():
        return env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(calibrate)
        second = executor.submit(calibrate)
        results = [first.result(), second.result()]

    assert sorted(result["created"] for result in results) == [False, True]
    assert len({result["model"]["modelId"] for result in results}) == 1
    assert len({result["model"]["artifactRunId"] for result in results}) == 1
    assert len(list((env["root"] / "calibrated").iterdir())) == 1


def test_calibration_api_preserves_parent_integrity_error(calibration_env):
    from jit_baseline.api import create_app

    root = calibration_env["root"]
    model_id = calibration_env["parent"]["modelId"]
    app = create_app(directory=root / "baseline", database=calibration_env["store"].path,
                     artifact_root=root)
    with AdminTestClient(app) as client:
        artifact = root / "baseline/model.joblib"
        artifact.write_bytes(artifact.read_bytes() + b"tampered")
        response = client.post(f"/api/v1/models/{model_id}/calibrations")

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "INTEGRITY_ERROR"
    assert "父模型产物校验失败" in error["message"]
    assert str(root) not in error["message"]


def test_calibration_rejects_tampered_parent(calibration_env):
    from jit_baseline.errors import BaselineError
    env = calibration_env
    model_file = env["root"] / "baseline/model.joblib"
    model_file.write_bytes(model_file.read_bytes() + b"tampered")
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert error.value.code == "INTEGRITY_ERROR"
    assert str(env["root"]) not in str(error.value)


def test_calibration_preserves_unavailable_parent_class(calibration_env):
    from jit_baseline.errors import BaselineError
    env = calibration_env
    (env["root"] / "baseline/model.joblib").unlink()
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert error.value.code == "ARTIFACT_UNAVAILABLE"
    assert str(env["root"]) not in str(error.value)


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
        assert first.json()["model"]["ownerUserId"] == "alice"
        second = admin.post(path)
        assert second.status_code == 200
        assert second.json()["model"]["modelId"] == first.json()["model"]["modelId"]
        assert second.json()["model"]["isDefault"] is False


def test_calibration_eligibility_handles_missing_parent_summary(calibration_env):
    env = calibration_env
    (env["root"] / "baseline/summary.json").unlink()
    result = env["service"].eligibility(env["parent"]["modelId"])
    assert result["available"] is False
    assert result["code"] == "ARTIFACT_UNAVAILABLE"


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


def test_platt_keeps_distinct_probabilities_close_to_endpoints():
    from jit_baseline.ml.calibration import apply_calibrator

    probabilities = [0, 1e-7, 5e-7, 1e-6, 0.5, 1 - 1e-6, 1 - 5e-7, 1]
    result = apply_calibrator({"method": "platt", "parameters": {"a": 1.0, "b": 0.0}}, probabilities)
    assert all(left < right for left, right in zip(result, result[1:]))


def test_selection_rejects_platt_when_validation_scores_round_to_ties(monkeypatch):
    from jit_baseline.ml import calibration

    monkeypatch.setattr(calibration, "fit_platt", lambda *args: {
        "valid": True, "reason": None, "parameters": {"a": 1000.0, "b": 0.0},
    })
    records = [{"label": index % 2} for index in range(200)]
    probabilities = [0.8 + (index % 3) * 0.01 for index in range(200)]
    result = calibration.select_calibrator(records, probabilities)
    platt = result["candidates"][0]
    assert result["method"] == "isotonic"
    assert not platt["valid"] and "精度产生并列" in platt["reason"]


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


def test_selection_reports_log_loss_when_brier_ties():
    from jit_baseline.ml.calibration import choose_candidate

    def candidate(method, label, brier, log_loss):
        return {"method": method, "label": label,
                "validation": {"brier": brier, "logLoss": log_loss}}

    # Brier 相同、isotonic 的 log loss 更低。
    chosen, compared = choose_candidate([
        candidate("platt", "Platt / sigmoid", 0.25, 0.7000000000002),
        candidate("isotonic", "isotonic 保序回归", 0.25, 0.7000000000001)])
    assert chosen["method"] == "isotonic"
    assert compared == "logLoss"
    # 排序后 Platt 在前，但 Brier 相同，选择依据仍是 log loss 而非 Brier。
    chosen, compared = choose_candidate([
        candidate("isotonic", "isotonic 保序回归", 0.25, 0.8),
        candidate("platt", "Platt / sigmoid", 0.25, 0.7)])
    assert chosen["method"] == "platt"
    assert compared == "logLoss"


def test_selection_uses_platt_only_on_complete_tie():
    from jit_baseline.ml.calibration import choose_candidate

    def candidate(method, brier, log_loss):
        return {"method": method, "label": method,
                "validation": {"brier": brier, "logLoss": log_loss}}

    chosen, compared = choose_candidate([
        candidate("isotonic", 0.25, 0.7), candidate("platt", 0.25, 0.7)])
    assert chosen["method"] == "platt"
    assert compared == "platt-tie-break"
    chosen, compared = choose_candidate([
        candidate("platt", 0.2, 0.9), candidate("isotonic", 0.3, 0.1)])
    assert chosen["method"] == "platt"
    assert compared == "brier"


def test_calibration_declaration_requires_spec_consistent_calibrator():
    from jit_baseline.ml.calibration import calibration_problem, calibrator_sha256

    entry = _fake_calibration_entry()
    assert calibration_problem(entry) is None
    reversed_platt = copy.deepcopy(entry)
    reversed_platt["calibrator"]["parameters"]["a"] = -1.0
    reversed_platt["calibratorSha256"] = calibrator_sha256(reversed_platt["calibrator"])
    assert "斜率" in calibration_problem(reversed_platt)
    calibrator = {"method": "isotonic", "parameters": {"x": [0.2, 0.1], "y": [0.1, 0.2]}}
    unordered_isotonic = dict(entry, method="isotonic", methodLabel="isotonic 保序回归",
                              calibrator=calibrator,
                              calibratorSha256=calibrator_sha256(calibrator))
    assert "严格递增" in calibration_problem(unordered_isotonic)


def test_calibration_identity_ignores_unvalidated_declarations():
    from jit_baseline.services.model_calibration import calibration_identity

    assert calibration_identity({}) is None
    assert calibration_identity({"calibration": {}}) is None
    entry = _fake_calibration_entry()
    projected = calibration_identity({"calibration": entry})
    assert projected["method"] == "platt"
    assert projected["parentModelId"] == entry["parentModelId"]
    broken = dict(entry, calibratorSha256="f" * 64)
    assert calibration_identity({"calibration": broken}) is None


@pytest.mark.parametrize("entry", [{}, _fake_calibration_entry()])
def test_plain_model_with_forged_calibration_cannot_register(calibration_env, entry):
    from jit_baseline.errors import BaselineError

    env = calibration_env
    target = env["root"] / "forged"
    shutil.copytree(env["root"] / "baseline", target)
    _seal_calibration_claim(target, entry)
    with pytest.raises(BaselineError) as error:
        env["catalog"].register_key("forged")
    assert error.value.code == "ARTIFACT_INVALID"
    assert str(env["root"]) not in str(error.value)


def test_calibrated_prediction_rejects_mismatched_registered_identity(calibration_env):
    from jit_baseline.api_errors import RequestError

    env = calibration_env
    result = env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    model_id = result["model"]["modelId"]
    env["catalog"].load_model(model_id)  # 先填充快照缓存，确认缓存路径也重新核对。
    with env["store"].connection(write=True) as db:
        row = db.execute("SELECT payload_json FROM model_version WHERE id=?",
                         (model_id,)).fetchone()
        payload = json.loads(row["payload_json"])
        payload["calibration"]["calibratorSha256"] = "0" * 64
        db.execute("UPDATE model_version SET payload_json=? WHERE id=?",
                   (json.dumps(payload, ensure_ascii=False), model_id))
    with pytest.raises(RequestError) as error:
        env["catalog"].load_model(model_id)
    assert error.value.code == "ARTIFACT_INVALID"


def test_frozen_partitions_reject_swapped_validation_labels(calibration_env):
    from jit_baseline.errors import BaselineError

    env = calibration_env
    version, (positive, negative) = _validation_members(env)
    with env["store"].connection(write=True) as db:
        db.execute("UPDATE commit_record SET label=1-label "
                   "WHERE dataset_version=? AND commit_id IN (?,?)",
                   (version, positive, negative))
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert error.value.code == "ARTIFACT_INVALID"
    assert "验证分区成员" in str(error.value)
    assert str(env["root"]) not in str(error.value)


def test_frozen_partitions_reject_modified_features(calibration_env):
    from jit_baseline.errors import BaselineError

    env = calibration_env
    version, (member, _) = _validation_members(env)
    with env["store"].connection() as db:
        row = db.execute("SELECT value_json FROM feature_record WHERE dataset_version=? "
                         "AND commit_id=? AND field='ns'", (version, member)).fetchone()
    with env["store"].connection(write=True) as db:
        db.execute("UPDATE feature_record SET value_json=? WHERE dataset_version=? "
                   "AND commit_id=? AND field='ns'",
                   (json.dumps(json.loads(row["value_json"]) + 1), version, member))
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert error.value.code == "ARTIFACT_INVALID"
    assert "特征不一致" in str(error.value)


def test_frozen_partitions_reject_same_name_different_source(calibration_env):
    from jit_baseline.errors import BaselineError

    env = calibration_env
    identity = env["catalog"].identity(env["parent"]["modelId"])
    with env["store"].connection(write=True) as db:
        db.execute("UPDATE dataset_record SET source_sha256=? WHERE dataset_version=?",
                   ("0" * 64, identity["artifactDatasetVersion"]))
    eligibility = env["service"].eligibility(env["parent"]["modelId"])
    assert eligibility["available"] is False
    assert eligibility["code"] == "ARTIFACT_INVALID"
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert error.value.code == "ARTIFACT_INVALID"
    assert "来源" in str(error.value)


def test_frozen_partitions_reject_tampered_test_labels(calibration_env):
    from jit_baseline.errors import BaselineError

    env = calibration_env
    path = env["root"] / "baseline/test-labels.json"
    labels = json.loads(path.read_text(encoding="utf-8"))
    labels[0]["label"] = 1 - int(labels[0]["label"])
    path.write_text(json.dumps(labels, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(BaselineError) as error:
        env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert error.value.code == "INTEGRITY_ERROR"


def test_frozen_partitions_reject_overlap_and_count_mismatch(calibration_env):
    from jit_baseline.errors import BaselineError
    from jit_baseline.ml.calibration import frozen_partitions

    env = calibration_env
    snapshot, payload = env["catalog"].load_model(env["parent"]["modelId"])
    split = json.loads((env["root"] / "baseline/split.json").read_text(encoding="utf-8"))
    commits = env["store"].commits(payload["artifactDatasetVersion"])
    overlap = copy.deepcopy(split)
    overlap["partitions"]["validation"]["ids"][1] = overlap["partitions"]["test"]["ids"][0]
    with pytest.raises(BaselineError) as error:
        frozen_partitions(snapshot, overlap, directory=env["root"] / "baseline",
                          commits=commits)
    assert error.value.code == "ARTIFACT_INVALID"
    assert "重叠" in str(error.value)
    wrong_count = copy.deepcopy(split)
    wrong_count["partitions"]["validation"]["positiveCount"] += 1
    with pytest.raises(BaselineError) as error:
        frozen_partitions(snapshot, wrong_count, directory=env["root"] / "baseline",
                          commits=commits)
    assert error.value.code == "ARTIFACT_INVALID"
    assert "正例数" in str(error.value)


def test_admin_calibration_then_user_reuses_same_private_model(calibration_env):
    from fastapi.testclient import TestClient

    from jit_baseline.api import create_app

    env = calibration_env
    app = create_app(database=env["store"].path, artifact_root=env["root"])
    parent_id = env["parent"]["modelId"]
    with AdminTestClient(app) as admin:
        first = admin.post(f"/api/v1/models/{parent_id}/calibrations")
        assert first.status_code == 201, first.text
        derived_id = first.json()["model"]["modelId"]
        assert first.json()["model"]["ownerUserId"] == "alice"
    with TestClient(app) as alice:
        alice.post("/api/user/register", json={
            "username": "alice", "password": "alice-password-123"})
        again = alice.post(f"/api/v1/user/models/{parent_id}/calibrations")
        assert again.status_code == 200, again.text
        assert again.json()["created"] is False
        assert again.json()["model"]["modelId"] == derived_id
        models = alice.get("/api/v1/user/models").json()["models"]
        derived = next(item for item in models if item["modelId"] == derived_id)
        assert derived["mine"] is True
        assert derived["calibration"]["parentModelId"] == parent_id


def test_legacy_openstack_baseline_without_dataset_manifest_still_calibrates(calibration_env):
    from jit_baseline.artifacts import identity
    from jit_baseline.config import SOURCES
    from jit_baseline.data import sha256

    env = calibration_env
    run = env["root"] / "baseline"
    target = env["root"] / "legacy"
    shutil.copytree(run, target)
    version = "openstack-legacy-baseline-v1"
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    manifest["config"].pop("datasetManifest")
    manifest["config"]["datasetVersion"] = version
    manifest["runId"] = identity(manifest["config"])
    summary = json.loads((target / "summary.json").read_text(encoding="utf-8"))
    summary["runId"] = manifest["runId"]
    summary["datasetVersion"] = version
    (target / "summary.json").write_text(json.dumps(summary, ensure_ascii=False),
                                         encoding="utf-8")
    manifest["files"]["summary.json"] = sha256((target / "summary.json").read_bytes())
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False),
                                          encoding="utf-8")
    original = env["catalog"].identity(env["parent"]["modelId"])["artifactDatasetVersion"]
    with env["store"].connection(write=True) as db:
        db.execute(
            "INSERT INTO dataset_record (dataset_version,dataset_name,manifest_json,"
            "manifest_sha256,source_sha256,row_count,created_at) VALUES (?,?,?,?,?,?,?)",
            (version, "openstack-six-v1", "{}", "0" * 64,
             SOURCES["openstack.csv"]["sha256"], 0, "2026-12-12T00:00:00Z"))
        db.execute(
            "INSERT INTO commit_record (dataset_version,commit_id,author_time,label,label_rule) "
            "SELECT ?,commit_id,author_time,label,label_rule FROM commit_record "
            "WHERE dataset_version=?", (version, original))
        db.execute(
            "INSERT INTO feature_record (dataset_version,commit_id,field,value_json) "
            "SELECT ?,commit_id,field,value_json FROM feature_record "
            "WHERE dataset_version=?", (version, original))
    registered = env["catalog"].register_key("legacy")
    result = env["service"].calibrate(registered["model"]["modelId"], channel="http-admin")
    assert result["created"] is True
    assert result["calibration"]["parentModelId"] == registered["model"]["modelId"]
    assert result["calibration"]["test"]["after"]["status"] == "computed"


def test_calibration_uses_real_current_v2_frozen_artifact(current_v2_env):
    env = current_v2_env
    summary = json.loads((env["root"] / "baseline/summary.json").read_text(encoding="utf-8"))
    result = env["service"].calibrate(env["parent"]["modelId"], channel="http-admin")
    assert result["created"] is True
    calibration = result["calibration"]
    assert calibration["parentModelId"] == env["parent"]["modelId"]
    assert calibration["format"] == "probability-calibration-v1"
    assert calibration["method"] in {"platt", "isotonic"}
    assert calibration["selectionCompared"] in {"brier", "logLoss", "platt-tie-break"}
    assert calibration["validation"]["records"] == summary["split"]["validation"]["count"]
    assert calibration["validation"]["positives"] == summary["split"]["validation"]["positiveCount"]
    assert calibration["validation"]["logLoss"] is not None
    assert calibration["test"]["records"] == summary["split"]["test"]["count"]
    assert calibration["test"]["positives"] == summary["split"]["test"]["positiveCount"]
    assert calibration["test"]["after"]["status"] == "computed"
    derived = env["catalog"].load_model(result["model"]["modelId"])
    snapshot, payload = derived
    assert payload["calibration"]["parentModelId"] == env["parent"]["modelId"]
    assert snapshot.summary["calibration"]["calibratorSha256"] == calibration["calibratorSha256"]
