"""独立临时数据上的用户预测错误契约可见输出（不写入正式库或本机产物）。"""
import json
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.artifacts import environment, identity
from jit_baseline.catalog import ModelCatalog
from jit_baseline.catalog_storage import CatalogStorage
from jit_baseline.config import BACKEND
from jit_baseline.data import parse_source, sha256
from jit_baseline.datasets import load_manifest

DATASET_VERSION = "openstack-six-v1-2011-11-29_2014-02-28"
ACCOUNT = "evidence-check"


def build(tmp_path: Path):
    source = BACKEND / "artifacts" / "baseline"
    root = tmp_path / "artifacts"
    shutil.copytree(source, root / "baseline")
    manifest_path = root / "baseline" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    config = manifest["config"]
    config["trainingEnvironment"] = environment(())
    config.pop("environment", None)
    manifest["runId"] = identity(config)
    summary_path = root / "baseline" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["runId"] = manifest["runId"]
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    manifest["files"]["summary.json"] = sha256(summary_path.read_bytes())
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    dataset_source = (
        BACKEND / "data" / "datasets" / "openstack-six-v1"
        / f"{DATASET_VERSION}.json"
    )
    dataset_manifest = load_manifest(dataset_source)
    source_csv = BACKEND / dataset_manifest["file"]["path"]
    registry = tmp_path / "datasets"
    room = registry / dataset_manifest["dataset"]
    room.mkdir(parents=True)
    copied_csv = room / source_csv.name
    shutil.copyfile(source_csv, copied_csv)
    dataset_manifest["file"]["path"] = str(copied_csv)
    (room / f"{DATASET_VERSION}.json").write_text(
        json.dumps(dataset_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    records, _ = parse_source(
        copied_csv.read_bytes(),
        dataset_manifest["schemaName"],
        dataset_manifest["cohort"],
    )
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    with storage.connection(write=True) as db:
        db.execute(
            "INSERT INTO user_account(username,salt,password_hash,created_at,display_name) "
            "VALUES (?,?,?,?,?)",
            (ACCOUNT, "00" * 16, "test-only-password-hash", 0, None),
        )
    storage.import_dataset(dataset_manifest, records)
    catalog = ModelCatalog(storage, root)
    model = catalog.register_key("baseline")["model"]
    storage.set_model_share(model["modelId"], True, "admin")
    return storage, catalog, model, dataset_manifest, registry, root


def main():
    with tempfile.TemporaryDirectory(prefix="jit-evidence-") as temp:
        tmp_path = Path(temp)
        storage, _catalog, _model, _manifest, registry, root = build(tmp_path)
        app = create_app(
            root / "baseline",
            database=storage.path,
            artifact_root=root,
            dataset_root=registry,
        )
        with TestClient(app) as client:
            registered = client.post(
                "/api/user/register",
                json={"username": "evidence-reader", "password": "evidence-only-pass"},
            )
            assert registered.status_code == 201
            models = client.get("/api/v1/user/prediction-models").json()["models"]
            model = next(
                item for item in models
                if item["featureSchemaVersion"] == "openstack-six-v1"
            )
            features = {name: 1 for name in model["featureNames"]}

            def total():
                return client.get(
                    "/api/v1/user/prediction-batches?limit=30",
                ).json()["total"]

            before = total()

            invalid = client.post(
                "/api/v1/user/prediction-batches/single",
                json={
                    "modelId": model["modelId"], "threshold": 0.5,
                    "source": {
                        "kind": "manual", "features": {"ns": 1},
                        "recordId": "missing-row",
                    },
                },
            )
            print("[非法输入] POST /api/v1/user/prediction-batches/single")
            print(f"  HTTP {invalid.status_code}")
            print(
                "  error="
                + json.dumps(invalid.json()["error"], ensure_ascii=False)
            )
            print(f"  批次总数 before={before} after={total()}")

            valid = client.post(
                "/api/v1/user/prediction-batches/single",
                json={
                    "modelId": model["modelId"], "threshold": 0.5,
                    "source": {
                        "kind": "manual", "features": features,
                        "recordId": "valid-row",
                    },
                },
            )
            assert valid.status_code == 201
            valid_body = valid.json()
            saved = total()
            print("[合法输入] POST /api/v1/user/prediction-batches/single")
            print(f"  HTTP {valid.status_code}")
            print(
                f"  format={valid_body['format']} mode={valid_body['mode']} "
                f"sourceKind={valid_body['sourceKind']} "
                f"records={valid_body['counts']['records']} "
                f"featureSchemaVersion={valid_body['model']['featureSchemaVersion']}"
            )
            print(f"  批次总数 before={before} after={saved}")

            catalog = app.state.catalog
            original_load_model = catalog.load_model

            class BrokenPipeline:
                classes_ = np.asarray([0, 1])
                n_features_in_ = len(features)

                def predict_proba(self, _matrix):
                    raise ValueError("fixture inference failure")

            def failing_load_model(model_id):
                snapshot, descriptor = original_load_model(model_id)
                return replace(snapshot, model=BrokenPipeline()), descriptor

            catalog.load_model = failing_load_model
            failed_batch = client.post(
                "/api/v1/user/prediction-batches",
                json={
                    "datasetVersion": DATASET_VERSION,
                    "modelId": model["modelId"],
                    "threshold": 0.5,
                },
            )
            print("[推理失败·批量] POST /api/v1/user/prediction-batches")
            print(f"  HTTP {failed_batch.status_code}")
            print(
                "  error="
                + json.dumps(failed_batch.json()["error"], ensure_ascii=False)
            )
            print(f"  响应含内部异常细节: {'fixture' in failed_batch.text}")

            failed_single = client.post(
                "/api/v1/user/prediction-batches/single",
                json={
                    "modelId": model["modelId"], "threshold": 0.5,
                    "source": {
                        "kind": "manual", "features": features,
                        "recordId": "inference-failure",
                    },
                },
            )
            print("[推理失败·单条] POST /api/v1/user/prediction-batches/single")
            print(f"  HTTP {failed_single.status_code}")
            print(
                "  error="
                + json.dumps(failed_single.json()["error"], ensure_ascii=False)
            )
            print(
                f"  批次总数 before_failure={saved} "
                f"after_failure={total()}"
            )

        with storage.connection() as db:
            batches = db.execute(
                "SELECT COUNT(*) FROM user_prediction_batch WHERE owner_user_id=?",
                ("evidence-reader",),
            ).fetchone()[0]
            records = db.execute(
                "SELECT COUNT(*) FROM user_prediction_record WHERE batch_id=?",
                (valid_body["batchId"],),
            ).fetchone()[0]
        print(
            f"[持久化核对] 该账户批次数={batches}，"
            f"合法批次记录数={records}"
        )


if __name__ == "__main__":
    main()
