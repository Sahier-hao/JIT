"""普通账户的「CodeBERT 语义 + 专家特征」训练：本地编码、三方案并列、可登记包。"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from ..author_repro.catalog import verify_material
from ..author_repro.data import material_path
from ..config import BACKEND
from ..data import BaselineError
from ..metrics import evaluate
from ..ml import semantic, semantic_cache
from ..ml.label_maturity import resolve_policy
from ..ml.model import ExpertStandardScaler, Log1pColumns
from ..ml.split_preview import dataset_split_preview
from ..reports.evaluation_matrix import load_dataset
from ..schemas import get_schema, resolve
from ..splits import split_records
from . import semantic_package as package
from .methods import (
    SEMANTIC_METHODS,
    SEMANTIC_OFFLINE_SCHEMA,
    SEMANTIC_PR_SCHEMA,
    SEMANTIC_TRUNCATION_RULE,
    semantic_classifier,
)
from .text_dataset import commit_text, manifest_text

SEED = 2026
ENCODER_BATCH = semantic_cache.ENCODER_BATCH
EXPERT_SCHEMA = "kamei14-git-v2"
SEMANTIC_ONLY_SCHEMA = "code-semantic-codebert-v1"
PARTITIONS = ("train", "validation", "test")


def _text_path(manifest):
    value = manifest.get("text")
    if (not isinstance(value, dict) or not isinstance(value.get("path"), str)
            or not value["path"]):
        raise BaselineError("INPUT_SCHEMA_MISMATCH", "该数据版本没有提交说明与代码文本旁车")
    path = Path(value["path"])
    return path if path.is_absolute() else BACKEND / path


def encoder_directory():
    """只接受已登记且哈希通过的本地 CodeBERT 材料。"""
    result = verify_material("codebert-base")
    if not result["available"]:
        names = sorted({Path(value).name for value in result.get("missing") or []})
        raise BaselineError("MODEL_MATERIAL_MISSING",
                            "本机缺少已校验的 CodeBERT 权重：" + "、".join(names or ["未知文件"]))
    return material_path("codebert-base")


def _training_inputs(manifest, maturity_policy=None):
    if not isinstance(manifest, dict):
        raise BaselineError("INPUT_SCHEMA_MISMATCH", "需要选择一个已登记的 kamei14-git-v2 数据版本")
    if manifest.get("schemaName") != EXPERT_SCHEMA:
        raise BaselineError("INPUT_SCHEMA_MISMATCH", f"该研究方法只支持 {EXPERT_SCHEMA} 数据")
    if resolve_policy(maturity_policy) != "mature-only":
        raise BaselineError("INPUT_SCHEMA_MISMATCH", "语义方法只使用成熟标签，请将策略设为 mature-only")
    entries, text_meta = manifest_text(manifest)
    if text_meta.get("rule") != SEMANTIC_TRUNCATION_RULE:
        raise BaselineError(
            "INPUT_SCHEMA_MISMATCH",
            f"文本旁车的截断规则是 {text_meta.get('rule') or '未声明'}，"
            f"语义训练只接受 {SEMANTIC_TRUNCATION_RULE}")
    encoder_dir = encoder_directory()
    from importlib.util import find_spec
    missing = [name for name in ("sklearn", "torch", "transformers", "scipy")
               if find_spec(name) is None]
    if missing:
        raise BaselineError("MODEL_MATERIAL_MISSING", "缺少依赖：" + "、".join(missing))
    return entries, text_meta, encoder_dir


def _check_member_text(records, entries):
    absent, empty = [], []
    for record in records:
        entry = entries.get(record["id"])
        if entry is None:
            absent.append(record["id"])
        elif not entry["diff"].strip():
            empty.append(record["id"])
    if absent or empty:
        parts = []
        if absent:
            parts.append(f"{len(absent)} 条可训练提交在文本旁车中没有记录")
        if empty:
            parts.append(f"{len(empty)} 条可训练提交没有有界 diff")
        raise BaselineError(
            "INPUT_SCHEMA_MISMATCH",
            "；".join(parts) + "，语义训练需要完整文本。"
            f"首个缺失：{(absent or empty)[0][:12]}")


def availability(manifest, *, dataset_root=None, dataset_version=None,
                 split_preset=None, maturity_policy=None):
    """语义方法的具体不可用原因，返回 None 表示可训练。"""
    try:
        entries, _, _ = _training_inputs(manifest, maturity_policy)
        if dataset_version is not None:
            preview = dataset_split_preview(
                dataset_root, dataset_version, split_preset, "mature-only", manifest=manifest,
                check_members=lambda records: _check_member_text(records, entries))
            if not preview["available"]:
                return preview["reason"]["message"]
    except BaselineError as exc:
        return str(exc)
    return None


def _estimator(kind):
    if kind == "logistic-regression":
        return LogisticRegression(C=1.0, l1_ratio=0.0, solver="lbfgs", max_iter=1000,
                                  tol=1e-4, class_weight=None, random_state=SEED)
    if kind == "mlp":
        return MLPClassifier(hidden_layer_sizes=(64, 32), activation="relu", solver="adam",
                             alpha=1e-4, batch_size=256, learning_rate_init=1e-3,
                             max_iter=200, shuffle=True, random_state=SEED)
    raise BaselineError("ALGORITHM_UNKNOWN", "未注册的语义分类器")


def _pipeline(schema, kind):
    steps = []
    if not schema.semantic_only:
        steps.append(("counts", FunctionTransformer(Log1pColumns(schema.log1p_indices()))))
    if schema.semantic:
        steps.append(("scale", ExpertStandardScaler(
            0 if schema.semantic_only else len(schema.in_model_names()))))
    else:
        steps.append(("scale", StandardScaler()))
    steps.append(("model", _estimator(kind)))
    return Pipeline(steps)


def _matrix(records, schema):
    from ..ml.model import feature_matrix
    return feature_matrix(records, schema)


def _metrics(records, risks):
    return evaluate([dict(record) for record in records], risks, "metric-set-v2")


def _mean_experts(train, names):
    return {name: float(np.mean([record["features"][index] for record in train]))
            for index, name in enumerate(names)}


def _repository_source(manifest):
    """只保留可共享的来源地址；本地文件 URI 不写入模型声明。"""
    url = manifest.get("url")
    if not isinstance(url, str) or "://" not in url:
        return None
    scheme = url.split("://", 1)[0].lower()
    return url if scheme in ("http", "https", "upload") else None


def _source_rows(manifest, train, test, text_meta, dataset_sha, vectors):
    languages = sorted({language for record in train for language in
                        commit_text(_entry_for(record, vectors))["languages"]})
    sources = {}
    for language in languages:
        def count(rows):
            return [record for record in rows
                    if language in commit_text(_entry_for(record, vectors))["languages"]]
        train_rows, test_rows = count(train), count(test)
        if not train_rows:
            continue
        sources[language] = {
            "repository": _repository_source(manifest),
            "revision": ((manifest.get("collection") or {}).get("repository") or {}).get("head"),
            "datasetVersion": manifest.get("version"),
            "manifestSha256": dataset_sha,
            "csvSha256": (manifest.get("file") or {}).get("sha256"),
            "textSha256": text_meta["sha256"],
            "trainRows": len(train_rows),
            "trainPositives": sum(record["label"] for record in train_rows),
            "testRows": len(test_rows),
            "trainMemberSha256": _member_hash(train_rows),
            "testMemberSha256": _member_hash(test_rows),
        }
    return sources


def _entry_for(record, vectors):
    return vectors[record["id"]]


def _member_hash(rows):
    return hashlib.sha256("\n".join(row["id"] for row in rows).encode()).hexdigest()


def _scheme_result(records, kind, label):
    started = time.perf_counter()
    schema = resolve(label["schema"])
    pipeline = _pipeline(schema, kind)
    train = records["train"]
    pipeline.fit(_matrix(train, schema), np.asarray([row["label"] for row in train]))
    metrics_by_partition = {}
    for name in PARTITIONS:
        risks = [float(value) for value in
                 pipeline.predict_proba(_matrix(records[name], schema))[:, 1]]
        metrics_by_partition[name] = _metrics(records[name], risks)
    elapsed = round(time.perf_counter() - started, 3)
    result = {
        "schema": schema.name,
        "label": label["name"],
        "trainingSeconds": elapsed,
        "metrics": metrics_by_partition["test"],
        "metricsByPartition": metrics_by_partition,
        "testMemberSha256": _member_hash(records["test"]),
    }
    return result, pipeline


def run(dataset_manifest, method, *, artifact_root, output_key,
        split_preset="temporal-70-15-15", progress_callback=None, history_callback=None):
    """训练语义融合模型；三方案并列后只保存融合方案为可登记模型。"""
    if method not in SEMANTIC_METHODS:
        raise BaselineError("ALGORITHM_UNKNOWN", "未注册的用户语义训练方法")
    kind = semantic_classifier(method)
    started = time.perf_counter()
    manifest_path = Path(dataset_manifest)
    dataset = load_dataset(manifest_path)
    manifest = dataset["manifest"]
    entries, text_meta, encoder_dir = _training_inputs(manifest)
    text_path = _text_path(manifest)
    records = dataset["records"]
    _check_member_text(records, entries)
    ids = [record["id"] for record in records]
    encoder = semantic.load_local_encoder(encoder_dir, threads=4)
    identity = encoder.identity
    dataset_identity = {
        "datasetVersion": dataset["version"],
        "manifestSha256": dataset["manifestSha256"],
        "csvSha256": dataset["csvSha256"],
        "textSha256": text_meta["sha256"],
    }
    if progress_callback is not None:
        progress_callback({"phase": "encoding", "done": 0, "total": len(ids),
                           "elapsedSeconds": 0.0, "etaSeconds": None})
    cache_started = time.perf_counter()
    directory, embedding_meta, cache_hit = semantic_cache.load_or_build(
        text_path,
        [{"commit_id": record["id"], "subject": entries[record["id"]]["subject"],
          "diff": entries[record["id"]]["diff"]} for record in records],
        ids,
        artifact_root=artifact_root, encoder_dir=encoder_dir,
        dataset_identity=dataset_identity, rule=SEMANTIC_TRUNCATION_RULE,
        encoder_identity=identity, threads=4,
        progress=(None if progress_callback is None else
                  lambda done, total, elapsed, eta: progress_callback(
                      {"phase": "encoding", "done": done, "total": total,
                       "elapsedSeconds": elapsed, "etaSeconds": eta})),
    )
    encoding_seconds = round(time.perf_counter() - cache_started, 3)
    table, checked_meta = semantic.load_embeddings(directory)
    if set(table) != set(ids):
        raise BaselineError("ARTIFACT_INVALID", "嵌入表成员与可训练提交不一致")
    if not semantic.encoder_matches(checked_meta, identity):
        raise BaselineError("MODEL_INVALID", "嵌入表编码器身份与本地编码器不一致")
    if progress_callback is not None:
        progress_callback({"phase": "training", "scheme": "preparing",
                           "elapsedSeconds": encoding_seconds})

    expert_schema = get_schema(EXPERT_SCHEMA)
    names = expert_schema.in_model_names()
    for record in records:
        record["features"] = [record["metrics"][name] for name in names]
        record["semantic"] = [float(value) for value in table[record["id"]]]
    split, boundaries, policy = split_records(records, split_preset)
    schemes = {}
    fused_pipeline = None
    for key, schema_name, label in (
            ("expert-only", EXPERT_SCHEMA, {"name": "仅专家"}),
            ("semantic-only", SEMANTIC_ONLY_SCHEMA, {"name": "仅语义"}),
            ("fused", SEMANTIC_OFFLINE_SCHEMA, {"name": "语义 + 专家"})):
        label = dict(label, schema=schema_name)
        if progress_callback is not None:
            progress_callback({"phase": "training", "scheme": key,
                               "elapsedSeconds": round(time.perf_counter() - started, 3)})
        try:
            result, pipeline = _scheme_result(split, kind, label)
        except BaselineError as exc:
            schemes[key] = {"schema": schema_name, "label": label["name"], "failed": True,
                            "error": {"code": exc.code, "message": str(exc)}}
            if key == "fused":
                raise
            continue
        except Exception as exc:
            schemes[key] = {"schema": schema_name, "label": label["name"], "failed": True,
                            "error": {"code": "TRAINING_FAILED",
                                      "message": str(exc) or type(exc).__name__}}
            if key == "fused":
                raise
            continue
        schemes[key] = result
        if key == "fused":
            fused_pipeline = pipeline
    if fused_pipeline is None:
        raise BaselineError("MODEL_INVALID", "融合方案没有生成模型")
    test_members = {scheme["testMemberSha256"] for scheme in schemes.values()
                    if not scheme.get("failed")}
    if len(test_members) != 1:
        raise BaselineError("SPLIT_INVALID", "三方案的测试成员不一致")

    train = split["train"]
    baseline = {"expert": _mean_experts(train, names),
                "semantic": [float(value) for value in
                             np.mean([record["semantic"] for record in train], axis=0)],
                "schema": SEMANTIC_OFFLINE_SCHEMA,
                "testMemberSha256": schemes["fused"]["testMemberSha256"]}
    output = Path(artifact_root) / output_key
    if output.exists():
        raise BaselineError("OUTPUT_EXISTS", "训练产物目录已存在，请为新任务使用新标识")
    output.mkdir(parents=True, exist_ok=False)
    model_file, baseline_file = output / package.WEIGHTS, output / package.BASELINE
    joblib.dump(fused_pipeline, model_file)
    baseline_file.write_text(json.dumps(baseline, ensure_ascii=False, sort_keys=True) + "\n",
                             encoding="utf-8")
    sources = _source_rows(manifest, train, split["test"], text_meta,
                           dataset["manifestSha256"], entries)
    languages = sorted(sources)
    manifest_json = {
        "format": "codebert-semantic-user-v1",
        "inputSchema": SEMANTIC_PR_SCHEMA,
        "featureSchema": SEMANTIC_OFFLINE_SCHEMA,
        "expertSchema": EXPERT_SCHEMA,
        "classifier": kind,
        "languages": languages,
        "encoder": identity,
        "truncation": {"rule": SEMANTIC_TRUNCATION_RULE, "maxLinesPerFile": 80,
                       "maxBytesPerCommit": 8192, "maxLength": identity["maxLength"],
                       "pooling": identity["pooling"]},
        "dataset": {
            "variant": "user-text-dataset",
            "split": split_preset,
            "featureSchema": EXPERT_SCHEMA,
            "datasetVersion": dataset["version"],
            "manifestSha256": dataset["manifestSha256"],
            "text": text_meta,
            "embedding": {"cacheKey": checked_meta.get("cacheKey"),
                          "cacheStatus": "hit" if cache_hit else "built",
                          "embeddingsSha256": checked_meta.get("embeddingsSha256"),
                          "textSha256": checked_meta.get("textSha256"),
                          "dim": checked_meta.get("dim")},
            "sources": sources,
            "dataScale": {"records": len(records), "trainRows": len(train),
                          "validationRows": len(split["validation"]),
                          "testRows": len(split["test"]), "languages": languages,
                          "encodingSeconds": encoding_seconds,
                          "cacheStatus": "hit" if cache_hit else "built"},
            "modelParameters": {"seed": SEED, "classifier": kind,
                                "encoderBatch": ENCODER_BATCH},
        },
        "evaluation": schemes["fused"]["metricsByPartition"],
        "testMetrics": schemes["fused"]["metrics"],
        "schemes": schemes,
        "timing": {"encodingSeconds": encoding_seconds,
                   "totalSeconds": round(time.perf_counter() - started, 3),
                   "cacheStatus": "hit" if cache_hit else "built"},
        "explanation": {"kind": "expert-occlusion-semantic-block",
                        "semanticBlock": "mean-replacement-v1",
                        "expert": "occlusion-mean-v1", "tokenLevel": False,
                        "semanticDim": identity["dim"]},
        "files": {package.WEIGHTS: package.digest(model_file),
                  package.BASELINE: package.digest(baseline_file)},
    }
    package_path = output / package.MANIFEST
    package_path.write_text(json.dumps(manifest_json, ensure_ascii=False, indent=2,
                                       sort_keys=True) + "\n", encoding="utf-8")
    package_sha = package.digest(package_path)
    return {
        "artifactKey": output_key,
        "artifactRunId": package_sha,
        "runId": None,
        "modelId": None,
        "registered": False,
        "datasetVersion": dataset["version"],
        "datasetManifest": str(manifest_path),
        "manifestSha256": dataset["manifestSha256"],
        "featureSchemaVersion": SEMANTIC_PR_SCHEMA,
        "metricSet": "metric-set-v2",
        "metrics": schemes["fused"]["metrics"],
        "metricsByPartition": schemes["fused"]["metricsByPartition"],
        "schemes": schemes,
        "encoder": identity,
        "split": {"boundaries": boundaries, "partitions": policy["partitionCounts"]},
        "splitPolicy": policy,
        "splitRule": "user-semantic-temporal",
        "dataScale": {"records": len(records), "languages": languages,
                      "missingText": 0, "train": len(split["train"]),
                      "validation": len(split["validation"]), "test": len(split["test"]),
                      "encodingSeconds": encoding_seconds,
                      "cacheStatus": "hit" if cache_hit else "built"},
        "trainingPerformance": {"seconds": round(time.perf_counter() - started, 3),
                                "encodingSeconds": encoding_seconds,
                                "schemes": {key: value.get("trainingSeconds")
                                            for key, value in schemes.items()}},
        "trainingSeconds": round(time.perf_counter() - started, 3),
        "parameters": manifest_json["dataset"]["modelParameters"],
        "trainingHistory": None,
        "maturity": {"policy": "mature-only", "admission": dataset["admission"]},
        "packageManifest": str(package_path),
        "packageManifestSha256": package_sha,
    }
