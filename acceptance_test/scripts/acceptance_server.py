"""隔离验收服务：从仓库内置模型包恢复模型、导入固定数据集，再启动独立 FastAPI。

只服务验收测试，不训练、不改写原产物：

* 运行时根目录必须位于 ``backend/.cache``，不写默认开发库；
* 模型从仓库跟踪的内置模型包（``backend/model-packages``）解包并登记到独立产物根；
* 数据集描述目录从 ``backend/data/datasets`` 复制，数据文件使用仓库跟踪的冻结 CSV；
* 目录库只初始化本脚本自己的 SQLite，结束由调用方清理；
* 数据集记录从冻结 CSV 重新解析后写入，不使用界面预置的假数据。

环境变量：
    JIT_ACCEPTANCE_ROOT       运行时根目录（默认 backend/.cache/acceptance-environment）
    JIT_CATALOG_DATABASE      隔离 SQLite 路径
    JIT_ARTIFACT_ROOT         隔离模型根目录
    JIT_DATASET_ROOT          隔离数据集描述目录
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from jit_baseline import datasets  # noqa: E402
from jit_baseline.catalog import ModelCatalog  # noqa: E402
from jit_baseline.catalog_storage import CatalogStorage  # noqa: E402
from jit_baseline.data import parse_source  # noqa: E402
from jit_baseline.model_packages import (  # noqa: E402
    BUNDLED_PACKAGE_PATH,
    CURRENT_SCHEMA_PACKAGE_PATH,
    import_bundled_model_package,
    import_current_schema_model_package,
)

V2_DATASET = "jit-current-v2-pooled-2022-01-01_2024-12-25"


def _root(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit(json.dumps({"error": "ENV_MISSING", "name": name}, ensure_ascii=False))
    return Path(value).resolve()


def restore_models(storage, artifact_root):
    catalog = ModelCatalog(storage, artifact_root)
    current = import_current_schema_model_package(catalog, CURRENT_SCHEMA_PACKAGE_PATH)
    if current.get("status") not in ("completed", "partial", "skipped"):
        raise SystemExit(json.dumps({"error": "MODEL_PACKAGE_FAILED", "package": "current-v2",
                                     "result": current}, ensure_ascii=False))
    bundled = import_bundled_model_package(catalog, BUNDLED_PACKAGE_PATH)
    if bundled.get("status") not in ("completed", "partial", "skipped") or bundled.get("failedCount"):
        raise SystemExit(json.dumps({"error": "MODEL_PACKAGE_FAILED", "package": "bundled",
                                     "result": bundled}, ensure_ascii=False))
    registered = []
    for model in catalog.registered_models():
        if model.get("state") != "ready":
            continue
        storage.set_model_share(model["modelId"], True, "acceptance-admin")
        registered.append({
            "modelId": model["modelId"],
            "runId": model.get("runId") or model.get("artifactRunId"),
            "name": model.get("name"),
            "method": model.get("method"),
            "schema": model.get("featureSchemaVersion"),
        })
    if not registered:
        raise SystemExit(json.dumps({"error": "NO_READY_MODEL"}, ensure_ascii=False))
    return registered, {
        "currentSchemaPackage": {key: current.get(key) for key in
                                 ("packageName", "status", "modelCount", "registeredCount", "failedCount")},
        "bundledPackage": {key: bundled.get(key) for key in
                           ("packageName", "status", "modelCount", "registeredCount", "failedCount")},
    }


def import_dataset(storage, registry, version):
    manifest = registry[version]
    declared = Path((manifest.get("file") or {}).get("path") or "")
    source = declared if declared.is_absolute() else BACKEND / declared
    if not source.is_file():
        raise SystemExit(json.dumps({"error": "DATASET_SOURCE_MISSING",
                                     "path": (manifest.get("file") or {}).get("path")}, ensure_ascii=False))
    records, quality = parse_source(source.read_bytes(), manifest["schemaName"], manifest["cohort"])
    result = storage.import_dataset(manifest, records)
    storage.set_dataset_share(version, True, "acceptance-admin")
    print(json.dumps({
        "kind": "dataset-imported",
        "version": version,
        "records": len(records),
        "positives": sum(record["label"] for record in records),
        "quality": quality,
        "created": result.get("created"),
    }, ensure_ascii=False), flush=True)


def main():
    database = _root("JIT_CATALOG_DATABASE")
    artifact_root = _root("JIT_ARTIFACT_ROOT")
    dataset_root = _root("JIT_DATASET_ROOT")
    for path in (database,):
        if path.exists():
            path.unlink()
    for directory in (artifact_root, dataset_root):
        shutil.rmtree(directory, ignore_errors=True)
    artifact_root.mkdir(parents=True)
    shutil.copytree(BACKEND / "data" / "datasets", dataset_root)

    storage = CatalogStorage(database)
    storage.initialize()
    registered, packages = restore_models(storage, artifact_root)

    registry = datasets.load_all(dataset_root)
    import_dataset(storage, registry, V2_DATASET)

    environment = {
        "kind": "acceptance-environment",
        "database": str(database),
        "artifactRoot": str(artifact_root),
        "datasetRoot": str(dataset_root),
        "models": registered,
        "packages": packages,
        "datasets": [V2_DATASET],
        "temporary": True,
    }
    (database.parent / "acceptance-environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(environment, ensure_ascii=False), flush=True)

    import uvicorn

    port = int(sys.argv[1])
    uvicorn.run("jit_baseline.api:app", host="127.0.0.1", port=port, workers=1,
                log_level="warning")


if __name__ == "__main__":
    main()
