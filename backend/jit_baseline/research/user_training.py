"""普通账户在自建文本数据上训练研究方法的可复核入口。"""
from __future__ import annotations

import hashlib
import json
import math
import random
import time
from collections import Counter
from pathlib import Path

import joblib
import numpy as np
import torch
from scipy.sparse import save_npz
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import CountVectorizer

from ..author_repro import deepjit, jitline, jitline_package, pr_text_package
from ..author_repro.catalog import digest
from ..data import BaselineError
from ..metrics import evaluate
from ..splits import split_records
from .methods import DEEPJIT_METHOD, JITLINE_METHOD, RESEARCH_METHODS
from .text_dataset import dataset_rows

SEED = 42
JITLINE_TREES = 300
JITLINE_MAX_TOKENS = 1024
DEEPJIT_EPOCHS = 3
DEEPJIT_BATCH = 32


def is_research_method(method):
    return method in RESEARCH_METHODS


def require_text_dataset(manifest):
    if not isinstance(manifest, dict) or not manifest.get("text"):
        raise BaselineError(
            "INPUT_SCHEMA_MISMATCH",
            "该数据版本没有提交说明与代码文本旁车；请在构建数据时选择采集文本样本",
        )


def _member_hash(rows):
    return hashlib.sha256("\n".join(row["record"]["id"] for row in rows).encode()).hexdigest()


def _partition_metrics(rows, scores):
    if not rows:
        return None
    try:
        return evaluate([row["record"] for row in rows], scores, "metric-set-v2")
    except BaselineError as exc:
        return {"reason": str(exc), "code": exc.code}


def _split(rows, preset):
    split, boundaries, policy = split_records([row["record"] for row in rows], preset)
    by_id = {row["record"]["id"]: row for row in rows}
    return ({name: [by_id[entry["id"]] for entry in split[name]] for name in split},
            boundaries, policy)


def _source(manifest, language, train, test, text_meta, member_hash, dataset_sha):
    positives = sum(row["record"]["label"] for row in train if language in row["text"]["languages"])
    rows_with_language = [row for row in train if language in row["text"]["languages"]]
    test_rows = [row for row in test if language in row["text"]["languages"]]
    return {
        "repository": manifest.get("url"),
        "revision": ((manifest.get("collection") or {}).get("repository") or {}).get("head"),
        "datasetVersion": manifest.get("version"),
        "manifestSha256": dataset_sha,
        "csvSha256": (manifest.get("file") or {}).get("sha256"),
        "textSha256": text_meta["sha256"],
        "trainRows": len(rows_with_language), "trainPositives": positives,
        "testRows": len(test_rows),
        "trainMemberSha256": _member_hash(rows_with_language),
        "testMemberSha256": _member_hash(test_rows),
    }


def _train_jitline(rows, split, target, manifest, text_meta, dataset_sha):
    train = split["train"]
    if any(not row["text"]["languages"] for row in train):
        raise BaselineError("AUTHOR_SAMPLE_INSUFFICIENT", "训练分区存在没有语言代码的提交")
    train_rows = [{"code": " ".join(row["text"]["languages"].values()),
                   "features": row["record"]["metrics"],
                   "label": row["record"]["label"], "record": row["record"]}
                  for row in train]
    positives = sum(row["label"] for row in train_rows)
    if not 0 < positives < len(train_rows):
        raise BaselineError("AUTHOR_SAMPLE_INSUFFICIENT", "训练分区缺少一类的真实标签")
    vectorizer = CountVectorizer(min_df=1, max_features=JITLINE_MAX_TOKENS)
    vectorizer.fit([row["code"] for row in train_rows])
    matrix = jitline.input_matrix(vectorizer, train_rows)
    labels = np.asarray([row["label"] for row in train_rows])
    from imblearn.over_sampling import SMOTE

    neighbors = min(9, positives - 1)
    if neighbors >= 1:
        matrix, labels = SMOTE(k_neighbors=neighbors, random_state=SEED).fit_resample(matrix, labels)
    model = RandomForestClassifier(n_estimators=JITLINE_TREES, random_state=SEED, n_jobs=4)
    model.fit(matrix, labels)
    # LIME 需要固定 256 行背景；小训练集用有放回抽样补齐，不改变训练样本本身。
    if matrix.shape[0] >= jitline_package.EXPLANATION["backgroundRows"]:
        background = jitline.sample_background(matrix, SEED)
    else:
        generator = np.random.RandomState(SEED)
        indexes = generator.choice(matrix.shape[0], jitline_package.EXPLANATION["backgroundRows"],
                                   replace=True)
        background = matrix[indexes]
    evaluation, metrics_by_partition = {}, {}
    for name, rows_in_partition in split.items():
        usable = [row for row in rows_in_partition if row["text"]["languages"]]
        if not usable:
            evaluation[name] = None
            continue
        scored = [{"code": " ".join(row["text"]["languages"].values()),
                   "features": row["record"]["metrics"],
                   "label": row["record"]["label"], "record": row["record"]} for row in usable]
        scores = model.predict_proba(jitline.input_matrix(vectorizer, scored))[:, 1]
        metrics = _partition_metrics(usable, scores.tolist())
        evaluation[name] = metrics
        metrics_by_partition[name] = metrics
    names = [*vectorizer.get_feature_names_out(), *jitline.METRIC_FEATURES]
    weights = {"model": model, "vectorizer": vectorizer, "featureNames": names,
               "metrics": jitline.METRIC_FEATURES}
    languages = sorted({language for row in train for language in row["text"]["languages"]})
    sources = {}
    for language in languages:
        source = _source(manifest, language, train, split["test"], text_meta, _member_hash(train), dataset_sha)
        if source["trainPositives"] < 1:
            continue
        sources[language] = source
    languages = sorted(sources)
    if not languages:
        raise BaselineError("AUTHOR_SAMPLE_INSUFFICIENT", "训练分区没有任何语言的真实正例")
    package_manifest = {
        "format": jitline_package.USER_METHOD,
        "inputSchema": jitline_package.LOCAL_SCHEMA,
        "languages": languages,
        "features": jitline.METRIC_FEATURES,
        "dataset": {
            "variant": "user-text-dataset", "split": "temporal-70-15-15",
            "featureSchema": manifest.get("schemaName"),
            "codeInput": "normalized-distinct-added-lines",
            "sources": sources,
            "modelParameters": {"seed": SEED, "maxTokens": JITLINE_MAX_TOKENS,
                                "trees": JITLINE_TREES, "smoteNeighbors": min(9, positives - 1)},
        },
        "evaluation": evaluation,
        "dependencies": jitline_package._versions(),
        "explanation": jitline_package.EXPLANATION,
    }
    model_file = target / jitline_package.WEIGHTS
    background_file = target / jitline_package.BACKGROUND
    target.mkdir(parents=True, exist_ok=False)
    joblib.dump(weights, model_file)
    save_npz(background_file, background)
    manifest_path = target / jitline_package.MANIFEST
    package_manifest["files"] = {name: digest(target / name)
                                 for name in (jitline_package.WEIGHTS, jitline_package.BACKGROUND)}
    manifest_path.write_text(json.dumps(package_manifest, ensure_ascii=False, indent=2,
                                        sort_keys=True) + "\n", encoding="utf-8")
    return package_manifest, manifest_path, metrics_by_partition, len(sources)


def _deepjit_dictionary(rows):
    counts = Counter()
    for row in rows:
        counts.update((row["message"] or "").lower().split())
    dictionary = {"<NULL>": 0}
    for token, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:20000]:
        if token not in dictionary:
            dictionary[token] = len(dictionary)
    code_tokens = ["added", "_", "code", "removed"]
    code_dictionary = {"<NULL>": 0}
    for token in code_tokens:
        code_dictionary.setdefault(token, len(code_dictionary))
    return [dictionary, code_dictionary]


def _deepjit_prepared(rows, dictionary):
    placeholders = ["added _ code removed _ code" for _ in rows]
    return deepjit.prepare_deepjit_data(
        [row["record"]["id"] for row in rows],
        [row["record"]["label"] for row in rows],
        [row["message"] for row in rows],
        [[placeholder] for placeholder in placeholders],
        dictionary,
    )


def _train_deepjit(rows, split, target, manifest, text_meta, dataset_sha):
    train, validation, test = split["train"], split["validation"], split["test"]
    if min(sum(row["record"]["label"] for row in train),
           len(train) - sum(row["record"]["label"] for row in train)) < 2:
        raise BaselineError("AUTHOR_SAMPLE_INSUFFICIENT", "训练分区正负样本不足，无法训练消息模型")
    dictionary = _deepjit_dictionary(train)
    prepared = _deepjit_prepared(train, dictionary)
    deepjit.seed_everything(SEED)
    device = torch.device("cpu")
    model = deepjit.DeepJIT(vocab_msg=len(dictionary[0]),
                            vocab_code=len(dictionary[1])).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    criterion = torch.nn.BCELoss()
    positives = np.where(prepared["labels"] == 1)[0].tolist()
    negatives = np.where(prepared["labels"] == 0)[0].tolist()
    history = []
    for epoch in range(DEEPJIT_EPOCHS):
        model.train()
        batches = max(1, math.floor(len(prepared["ids"]) / DEEPJIT_BATCH) + 1)
        total = 0.0
        for _ in range(batches):
            take = min(DEEPJIT_BATCH // 2, len(positives), len(negatives))
            chosen = random.sample(positives, take) + random.sample(negatives, take)
            chosen.sort()
            messages = torch.as_tensor(prepared["message"][chosen], dtype=torch.long, device=device)
            codes = torch.as_tensor(prepared["code"][chosen], dtype=torch.long, device=device)
            labels = torch.as_tensor(prepared["labels"][chosen], dtype=torch.float32, device=device)
            optimizer.zero_grad()
            loss = criterion(model(messages, codes), labels)
            loss.backward()
            optimizer.step()
            total += float(loss.item())
        history.append({"epoch": epoch + 1, "loss": total / batches})
    metrics_by_partition, evaluation = {}, {}
    for name, part in (("train", train), ("validation", validation), ("test", test)):
        if not part:
            metrics_by_partition[name] = None
            continue
        prepared_part = _deepjit_prepared(part, dictionary)
        scores = deepjit.predict_prepared(prepared_part, model, device="cpu")
        result = _partition_metrics(part, scores)
        metrics_by_partition[name] = result
        evaluation[name] = result
    languages = sorted({language for row in rows for language in row["text"]["languages"]})
    sources = {}
    for language in languages:
        source = _source(manifest, language, train, test, text_meta, _member_hash(train), dataset_sha)
        if source["trainPositives"] >= 1:
            sources[language] = source
    languages = sorted(sources)
    if not languages:
        raise BaselineError("AUTHOR_SAMPLE_INSUFFICIENT", "训练分区没有任何语言的真实正例")
    checkpoint = target / pr_text_package.CHECKPOINT
    target.mkdir(parents=True, exist_ok=False)
    torch.save(model.state_dict(), checkpoint)
    dictionary_file = target / "dictionary.json"
    dictionary_file.write_text(json.dumps(dictionary, ensure_ascii=False), encoding="utf-8")
    package_manifest = {
        "format": pr_text_package.USER_DEEPJIT,
        "inputSchema": pr_text_package.INPUT_SCHEMAS[pr_text_package.USER_DEEPJIT],
        "languages": languages,
        "dataset": {
            "variant": "user-text-dataset", "split": "temporal-70-15-15",
            "featureSchema": manifest.get("schemaName"),
            "codeInput": "constant-author-placeholder",
            "sources": sources,
            "modelParameters": {"seed": SEED, "epochs": DEEPJIT_EPOCHS,
                                "batchSize": DEEPJIT_BATCH, "learningRate": 1e-3},
        },
        "evaluation": evaluation,
        "dependencies": pr_text_package._versions("deepjit"),
        "explanation": pr_text_package.EXPLANATIONS["deepjit"],
        "files": {name: digest(target / name)
                  for name in (pr_text_package.CHECKPOINT, "dictionary.json")},
    }
    manifest_path = target / pr_text_package.MANIFEST
    manifest_path.write_text(json.dumps(package_manifest, ensure_ascii=False, indent=2,
                                        sort_keys=True) + "\n", encoding="utf-8")
    return package_manifest, manifest_path, metrics_by_partition, len(languages), history


def run(dataset_manifest, method, *, artifact_root, output_key, split_preset="temporal-70-15-15",
        history_callback=None):
    if not is_research_method(method):
        raise BaselineError("ALGORITHM_UNKNOWN", "未注册的用户研究方法")
    started = time.monotonic()
    dataset, rows, text_meta = dataset_rows(dataset_manifest)
    dataset_sha = hashlib.sha256(Path(dataset_manifest).read_bytes()).hexdigest()
    split, boundaries, policy = _split(rows, split_preset)
    output = Path(artifact_root) / output_key
    if output.exists():
        raise BaselineError("OUTPUT_EXISTS", "训练产物目录已存在，请为新任务使用新标识")
    if method == JITLINE_METHOD:
        package_manifest, manifest_path, metrics, languages = _train_jitline(
            rows, split, output, dataset["manifest"], text_meta["text"], dataset_sha)
        history = None
    else:
        package_manifest, manifest_path, metrics, languages, history = _train_deepjit(
            rows, split, output, dataset["manifest"], text_meta["text"], dataset_sha)
        if history_callback is not None:
            history_callback({"epochs": DEEPJIT_EPOCHS, "entries": history})
    manifest_sha = digest(manifest_path)
    dataset_manifest_path = Path(dataset_manifest)
    return {
        "artifactKey": output_key,
        "artifactRunId": manifest_sha,
        "runId": None,
        "modelId": None,
        "registered": False,
        "datasetVersion": dataset["version"],
        "datasetManifest": str(dataset_manifest_path),
        "manifestSha256": dataset_sha,
        "featureSchemaVersion": package_manifest["inputSchema"],
        "metricSet": "metric-set-v2",
        "metrics": metrics.get("test") or metrics.get("validation"),
        "metricsByPartition": metrics,
        "split": {"boundaries": boundaries, "partitionCounts": policy["partitionCounts"]},
        "splitPolicy": policy,
        "splitRule": "user-text-dataset-temporal",
        "dataScale": {
            "records": len(rows), "languages": languages,
            "missingText": text_meta["missingText"],
            "train": len(split["train"]), "validation": len(split["validation"]),
            "test": len(split["test"]),
        },
        "trainingPerformance": {"seconds": round(time.monotonic() - started, 2),
                                "epochs": DEEPJIT_EPOCHS if method == DEEPJIT_METHOD else None},
        "trainingSeconds": round(time.monotonic() - started, 2),
        "parameters": package_manifest["dataset"].get("modelParameters"),
        "trainingHistory": history,
        "maturity": {"policy": "mature-only", "admission": dataset["admission"]},
        "packageManifest": str(manifest_path),
        "packageManifestSha256": manifest_sha,
    }
