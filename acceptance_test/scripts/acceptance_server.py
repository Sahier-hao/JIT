# 文件导读：acceptance_server.py —— 隔离验收环境后端启动脚本
# 用途：在一键验收时从仓库内置模型包恢复真实模型、导入冻结数据集，然后用独立的
#       SQLite、模型目录与数据集目录启动一个只服务验收的 FastAPI 进程；
#       不训练模型、不写默认开发库、不改写仓库里的原始模型产物。
# 对应验收项：为 AC-F-01～AC-F-10、AC-D-01～AC-D-04、AC-U-01～AC-U-05、
#       AC-M-01 提供隔离后端（由 run_acceptance.mjs 启动，本脚本不直接做断言）。
# 依赖：后端已有依赖（fastapi/uvicorn 等），需通过 backend/.venv 的 Python 运行。
# 运行方式（仓库根目录，环境变量由 run_acceptance.mjs 注入）：
#   backend/.venv/Scripts/python.exe acceptance_test/scripts/acceptance_server.py <端口>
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
# 仓库根目录：从脚本位置向上两级得到，下面所有路径都基于它拼接。
BACKEND = ROOT / "backend"
# 后端源码目录；把它加入模块搜索路径后可以直接导入 jit_baseline（不需要安装成包）。
sys.path.insert(0, str(BACKEND))
# 以下导入依赖上一行修改的 sys.path，所以带 noqa: E402（跳过“导入不在文件顶部”告警）。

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
# 验收固定使用的冻结数据集版本（v2 池化数据集）；与前端用例、指标复算引用同一版本号。


def _root(name):
# 读取必需的环境变量并解析成绝对路径；变量缺失时以 JSON 错误退出，
# 避免路径为空时误写到默认开发目录。
    value = os.environ.get(name)
    # 环境变量缺失直接退出，错误码 ENV_MISSING；存在则解析为绝对路径。
    if not value:
        raise SystemExit(json.dumps({"error": "ENV_MISSING", "name": name}, ensure_ascii=False))
    return Path(value).resolve()


def restore_models(storage, artifact_root):
# 从仓库跟踪的两个内置模型包恢复模型到隔离的 artifact_root：
#   current-v2 —— 当前特征契约版本包；bundled —— 历史内置模型包。
# 导入成功后把所有 state=ready 的模型设为共享，供验收账户在预测页选择。
# 返回 (已登记模型摘要列表, 两个模型包的导入摘要)。
    catalog = ModelCatalog(storage, artifact_root)
    # 模型目录对象负责把模型解包登记到独立的产物根目录，并通过 storage 写入独立 SQLite。
    current = import_current_schema_model_package(catalog, CURRENT_SCHEMA_PACKAGE_PATH)
    # 当前契约包：status 为 completed/partial/skipped 可接受，其余直接失败。
    if current.get("status") not in ("completed", "partial", "skipped"):
        raise SystemExit(json.dumps({"error": "MODEL_PACKAGE_FAILED", "package": "current-v2",
                                     "result": current}, ensure_ascii=False))
    bundled = import_bundled_model_package(catalog, BUNDLED_PACKAGE_PATH)
    # 旧内置包：除状态可接受外还要求 failedCount 为 0（不能有导入失败的模型）。
    if bundled.get("status") not in ("completed", "partial", "skipped") or bundled.get("failedCount"):
        raise SystemExit(json.dumps({"error": "MODEL_PACKAGE_FAILED", "package": "bundled",
                                     "result": bundled}, ensure_ascii=False))
    registered = []
    # 收集所有 ready 模型，并设为共享（共享后才能被验收账户的预览模型列表看到）。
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
    # 一个可用模型都没有时，判定隔离环境构建失败。
    if not registered:
        raise SystemExit(json.dumps({"error": "NO_READY_MODEL"}, ensure_ascii=False))
    # 返回已登记模型摘要，以及两个模型包的状态/数量摘要（写入 acceptance-environment.json）。
    return registered, {
        "currentSchemaPackage": {key: current.get(key) for key in
                                 ("packageName", "status", "modelCount", "registeredCount", "failedCount")},
        "bundledPackage": {key: bundled.get(key) for key in
                           ("packageName", "status", "modelCount", "registeredCount", "failedCount")},
    }


def import_dataset(storage, registry, version):
# 把指定版本的数据集从冻结 CSV 解析后写入隔离目录库：
# 清洗/排除规则与界面导入完全一致，并把该版本设为共享。
    manifest = registry[version]
    declared = Path((manifest.get("file") or {}).get("path") or "")
    # 数据集清单中的路径可能是绝对路径，也可能是相对 backend 的路径。
    source = declared if declared.is_absolute() else BACKEND / declared
    if not source.is_file():
        raise SystemExit(json.dumps({"error": "DATASET_SOURCE_MISSING",
                                     "path": (manifest.get("file") or {}).get("path")}, ensure_ascii=False))
    records, quality = parse_source(source.read_bytes(), manifest["schemaName"], manifest["cohort"])
    # parse_source 返回记录列表与质量统计（原始行数、纳入行数、正例数、各类排除原因计数）。
    result = storage.import_dataset(manifest, records)
    # 写入独立 SQLite 的目录库并设为共享，供验收账户使用。
    storage.set_dataset_share(version, True, "acceptance-admin")
    # 向父进程（run_acceptance.mjs）打印一行 JSON 摘要；flush=True 保证日志实时输出。
    print(json.dumps({
        "kind": "dataset-imported",
        "version": version,
        "records": len(records),
        "positives": sum(record["label"] for record in records),
        "quality": quality,
        "created": result.get("created"),
    }, ensure_ascii=False), flush=True)


def main():
# 主流程：清空旧隔离目录 → 初始化目录库 → 恢复模型 → 导入数据集 →
# 写环境清单 → 启动只监听本机回环地址的 FastAPI（单 worker）。
    database = _root("JIT_CATALOG_DATABASE")
    artifact_root = _root("JIT_ARTIFACT_ROOT")
    dataset_root = _root("JIT_DATASET_ROOT")
    # 三个隔离目录都由 run_acceptance.mjs 通过环境变量注入，位于 backend/.cache 之下。
    # 删除上次运行留下的 SQLite，保证每次验收都从干净的目录库开始。
    for path in (database,):
        if path.exists():
            path.unlink()
    # 重建模型产物目录与数据集描述目录，不跨次复用旧文件。
    for directory in (artifact_root, dataset_root):
        shutil.rmtree(directory, ignore_errors=True)
    artifact_root.mkdir(parents=True)
    shutil.copytree(BACKEND / "data" / "datasets", dataset_root)
    # 复制数据集描述清单；实际数据文件仍来自仓库跟踪的冻结 CSV。

    storage = CatalogStorage(database)
    storage.initialize()
    # 初始化/迁移隔离 SQLite 的表结构（与生产代码共用同一套迁移逻辑）。
    registered, packages = restore_models(storage, artifact_root)
    # 步骤 1：从内置模型包恢复真实模型到隔离 artifact_root。

    # 步骤 2：加载数据集清单，并从冻结 CSV 导入 v2 数据集。
    registry = datasets.load_all(dataset_root)
    import_dataset(storage, registry, V2_DATASET)

    # 写出 acceptance-environment.json 清单，记录隔离数据库、模型、数据集与临时标记。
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
    # 同时打印到标准输出，run_acceptance.mjs 会把它收集进 backend.log。

    import uvicorn
    # 延迟导入 uvicorn：只有真正启动服务时才加载 Web 服务器依赖。

    port = int(sys.argv[1])
    # 端口来自命令行第一个参数（run_acceptance.mjs 默认 4284，可用 JIT_ACCEPTANCE_SERVICE_PORT 覆盖）。
    uvicorn.run("jit_baseline.api:app", host="127.0.0.1", port=port, workers=1,
                log_level="warning")
# 只监听 127.0.0.1 单 worker、warning 日志级别，避免与本机其他会话的服务互相干扰。


if __name__ == "__main__":
    main()
