"""为 rigor 复算 CLI 构造小型公开数据集与五方法可信本地产物的测试夹具。"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.linear_model import LogisticRegression

from jit_baseline import admission
from jit_baseline.author_repro import jitline
from jit_baseline.ml import semantic
from jit_baseline.ml.datasets import describe_source
from jit_baseline.ml.model import feature_matrix
from jit_baseline.reports.evaluation_matrix import load_dataset
from jit_baseline.reports.rigor_identity import (
    CLASSIC_METHODS,
    IDENTITY_SCHEMA,
    JITLINE_METHOD,
    SEMANTIC_METHOD,
    SPLIT_PRESET,
)
from jit_baseline.research.methods import SEMANTIC_OFFLINE_SCHEMA
from jit_baseline.research.text_dataset import dataset_rows
from jit_baseline.schemas import resolve
from jit_baseline.splits import rule_text, split_records

FIXTURE_ID = "fixture-repo"
REVISION = "a" * 40
BASE_EPOCH = 1_577_836_800  # 2020-01-01T00:00:00Z
MATURITY_DAYS = 90
ENCODER = {
    "model": "microsoft/codebert-base",
    "revision": "3b0952feddeffad0063f274080e3c23d75e7eb39",
    "dim": 768,
    "pooling": "mean",
    "maxLength": 256,
    "weightsSha256": "c" * 64,
}


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def file_digest(path: Path) -> str:
    return digest(Path(path).read_bytes())


def member_hash(ids) -> str:
    return digest("\n".join(ids).encode("utf-8"))


def write_json(path: Path, value) -> str:
    blob = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    return digest(blob)


def _records():
    words = [f"token{chr(97 + index // 26)}{chr(97 + index % 26)}" for index in range(40)]
    rows = []
    for index, word in enumerate(words):
        commit_id = hashlib.sha1(f"fixture-commit-{index}".encode()).hexdigest()
        label = index % 2
        epoch = BASE_EPOCH + index * 86400
        metrics = {
            "ns": 1 + index % 5, "nd": 1 + index % 3, "nf": 1 + index % 4,
            "entropy": 0.5 + (index % 7) / 10, "la": 1 if label else 4,
            "ld": 1 if label else 2, "lt": 3 + index % 6, "fix": label,
            "ndev": 1 + index % 4, "age": 10 + index, "nuc": 1 + index % 3,
            "exp": 2 + index % 5, "rexp": 1 + index % 6, "sexp": 4 + index % 9,
        }
        rows.append({
            "id": commit_id, "epoch": epoch, "label": label, "metrics": metrics,
            "word": word,
        })
    return rows


def _dataset(root: Path) -> tuple[Path, dict, list[dict], dict, dict]:
    rows = _records()
    cohort = {
        "startEpochInclusive": BASE_EPOCH,
        "endEpochExclusive": BASE_EPOCH + 100 * 86400,
        "addedLinesGreaterThan": 0, "maxChurnInclusive": 10000, "maxFilesInclusive": 100,
    }
    fields = ["commit_id", "author_date", "bugcount", "ns", "nd", "nf", "entropy", "la",
              "ld", "lt", "fix", "ndev", "age", "nuc", "exp", "rexp", "sexp"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({
            "commit_id": row["id"], "author_date": row["epoch"], "bugcount": row["label"],
            **row["metrics"],
        })
    csv_path = root / "datasets" / "fixture.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_bytes(buffer.getvalue().encode("utf-8"))
    manifest, raw_records = describe_source(
        csv_path.read_bytes(), csv_path, schema="kamei14-git-v2", dataset="rigor-fixture",
        cohort=cohort,
        provenance={"url": "https://example.invalid/rigor-fixture", "revision": REVISION,
                    "publisher": "fixture", "citation": "fixture"},
    )
    observed_through = max(record["epoch"] for record in raw_records) + MATURITY_DAYS * 86400 + 1000
    entries = admission.build_status(raw_records, observed_through, MATURITY_DAYS)
    status_blob = admission.status_bytes(entries)
    status_path = root / "datasets" / "fixture-label-status.jsonl"
    status_path.write_bytes(status_blob)
    status_file = {"path": str(status_path), "records": len(entries),
                   "sha256": digest(status_blob), "rule": admission.STATUS_RULE}
    manifest["labeling"] = admission.declaration(
        label_rule="szz-full-v1",
        sample_window={"since": "2020-01-01T00:00:00+00:00", "until": "2021-01-01T00:00:00+00:00",
                       "startEpoch": BASE_EPOCH, "endEpoch": BASE_EPOCH + 366 * 86400},
        observation_window={"fromEpoch": BASE_EPOCH, "throughEpoch": observed_through,
                            "through": "2020-05-01T00:00:00Z"},
        observed_through=observed_through, maturity_days=MATURITY_DAYS, revision=REVISION,
        revision_epoch=max(record["epoch"] for record in raw_records),
        history_status="complete",
        coverage={"complete": True, "historyBounded": True, "truncated": False,
                  "unresolvedRanges": 0, "reason": None},
        entries=entries, status_file=status_file,
    )
    manifest["labelStatusFile"] = status_file
    text_lines = []
    for row in rows:
        diff = ("diff --git a/module.py b/module.py\n--- a/module.py\n+++ b/module.py\n"
                f"@@ -0,0 +1,1 @@\n+handler = {row['word']}\n")
        text_lines.append(json.dumps({"commit_id": row["id"], "subject": f"fixture {row['id'][:8]}",
                                      "diff": diff}, ensure_ascii=False))
    text_blob = ("\n".join(text_lines) + "\n").encode("utf-8")
    text_path = root / "datasets" / "fixture-text.jsonl"
    text_path.write_bytes(text_blob)
    manifest["text"] = {"path": str(text_path), "sha256": digest(text_blob),
                        "bytes": len(text_blob), "records": len(rows),
                        "rule": "diff-bound-v1", "truncated": 0, "skippedFiles": 0}
    manifest_path = root / "datasets" / f"{manifest['version']}.json"
    manifest_sha = write_json(manifest_path, manifest)
    dataset = load_dataset(manifest_path)
    return manifest_path, manifest, dataset["records"], dataset, {
        "manifestSha256": manifest_sha,
    }


def _split(records):
    split, _, policy = split_records(records, SPLIT_PRESET)
    return split, policy


def _sources(manifest, manifest_sha, split, rows_by_id, *, jitline_mode: bool):
    base = {"repository": manifest["url"], "revision": manifest["revision"],
            "datasetVersion": manifest["version"], "manifestSha256": manifest_sha,
            "csvSha256": manifest["file"]["sha256"], "textSha256": manifest["text"]["sha256"]}
    train_part = split["train"] if jitline_mode else split["train"]
    test_part = split["test"]
    languages = sorted({language for record in train_part
                        if record["id"] in rows_by_id
                        for language in rows_by_id[record["id"]]["text"]["languages"]})
    sources = {}
    for language in languages:
        train_rows = [rows_by_id[record["id"]] for record in train_part
                      if record["id"] in rows_by_id
                      and language in rows_by_id[record["id"]]["text"]["languages"]]
        test_rows = [rows_by_id[record["id"]] for record in test_part
                     if record["id"] in rows_by_id
                     and language in rows_by_id[record["id"]]["text"]["languages"]]
        if jitline_mode and sum(row["record"]["label"] for row in train_rows) < 1:
            continue
        sources[language] = {
            **base,
            "trainRows": len(train_rows),
            "trainPositives": sum(row["record"]["label"] for row in train_rows),
            "testRows": len(test_rows),
            "trainMemberSha256": member_hash(row["record"]["id"] for row in train_rows),
            "testMemberSha256": member_hash(row["record"]["id"] for row in test_rows),
        }
    return sources


def _partition_counts(split, rows_by_id=None):
    counts = {}
    for name in ("train", "validation", "test"):
        records = split[name]
        if rows_by_id is not None:
            records = [rows_by_id[record["id"]] for record in records
                       if record["id"] in rows_by_id]
            labels = [row["record"]["label"] for row in records]
        else:
            labels = [record["label"] for record in records]
        positives = sum(labels)
        counts[name] = {"records": len(labels), "positive": positives,
                        "negative": len(labels) - positives}
    return counts


def _classic_artifacts(root, identity_root, manifest, manifest_sha, records, split):
    schema = resolve(manifest["schemaName"])
    _, policy = _split(records)
    methods = []
    for index, method in enumerate(CLASSIC_METHODS):
        key = f"artifact-{method}"
        directory = root / "artifacts" / key
        directory.mkdir(parents=True, exist_ok=True)
        train = split["train"]
        model = LogisticRegression(C=1.0 - index * 0.2, max_iter=1000)
        model.fit(feature_matrix(train, schema), np.asarray([record["label"] for record in train]))
        model_path = directory / "model.joblib"
        joblib.dump(model, model_path)
        model_sha = file_digest(model_path)
        split_blob = {
            "policy": policy,
            "boundaries": [item["epoch"] for item in policy["boundaries"]],
            "partitions": {
                name: {
                    "ids": [record["id"] for record in split[name]],
                    "count": len(split[name]),
                    "positiveCount": sum(record["label"] for record in split[name]),
                }
                for name in ("train", "validation", "test")
            },
            "rule": rule_text(SPLIT_PRESET),
        }
        split_sha = write_json(directory / "split.json", split_blob)
        source_sha = write_json(directory / "source.json", {
            "revision": manifest["revision"], "url": manifest["url"],
            "sha256": manifest["file"]["sha256"], "files": {},
        })
        summary_sha = write_json(directory / "summary.json", {
            "datasetVersion": manifest["version"], "algorithmVersion": method,
            "modelSha256": model_sha,
            "featureSchema": {"name": manifest["schemaName"], "inModel": list(schema.in_model_names())},
            "dataScale": {
                "records": len(records),
                "partitions": {
                    name: {
                        "records": len(split[name]),
                        "positives": sum(record["label"] for record in split[name]),
                        "negatives": len(split[name]) - sum(record["label"] for record in split[name]),
                    }
                    for name in ("train", "validation", "test")
                },
            },
        })
        run_hash = hashlib.sha256(f"run-{key}".encode()).hexdigest()
        write_json(directory / "release-report.json", {
            "artifact": {
                "artifactKey": key, "method": method, "datasetVersion": manifest["version"],
                "schema": manifest["schemaName"], "metricSet": "metric-set-v2",
                "modelSha256": model_sha, "datasetSha256": manifest["file"]["sha256"],
                "splitSha256": split_sha, "runId": run_hash,
            },
        })
        files = {"model.joblib": model_sha, "split.json": split_sha,
                 "source.json": source_sha, "summary.json": summary_sha}
        write_json(directory / "manifest.json", {
            "runId": run_hash, "files": files,
            "config": {
                "algorithmVersion": method, "datasetVersion": manifest["version"],
                "datasetManifest": {"sha256": manifest_sha, "path": "fixture"},
                "schema": manifest["schemaName"], "splitPreset": SPLIT_PRESET,
                "splitPolicy": policy, "metricSet": "metric-set-v2",
                "modelSha256": model_sha, "coreFiles": {
                    name: files[name] for name in ("model.joblib", "split.json", "source.json")
                },
            },
        })
        methods.append((method, key, model_sha))
    return methods


def _jitline_artifact(root, manifest, manifest_sha, split, rows_by_id):
    key = f"artifact-{JITLINE_METHOD}"
    directory = root / "artifacts" / key
    directory.mkdir(parents=True, exist_ok=True)
    train_rows = [rows_by_id[record["id"]] for record in split["train"]]
    scored = [{"code": " ".join(row["text"]["languages"].values()),
               "features": row["record"]["metrics"], "label": row["record"]["label"],
               "record": row["record"]} for row in train_rows]
    vectorizer = CountVectorizer(min_df=1).fit([row["code"] for row in scored])
    matrix = jitline.input_matrix(vectorizer, scored)
    model = LogisticRegression(max_iter=1000)
    model.fit(matrix, np.asarray([row["label"] for row in scored]))
    names = [*vectorizer.get_feature_names_out(), *jitline.METRIC_FEATURES]
    weights = {"model": model, "vectorizer": vectorizer, "featureNames": names,
               "metrics": jitline.METRIC_FEATURES}
    model_path = directory / "model.joblib"
    joblib.dump(weights, model_path)
    model_sha = file_digest(model_path)
    background_path = directory / "lime-background.npz"
    background_path.write_bytes(b"fixture-background")
    sources = _sources(manifest, manifest_sha, split, rows_by_id, jitline_mode=True)
    evaluation = {name: {"counts": counts}
                  for name, counts in _partition_counts(split, rows_by_id).items()}
    package = {
        "format": "jitline-user-v1", "inputSchema": "jitline-git-multilanguage-v1",
        "languages": sorted(sources), "features": jitline.METRIC_FEATURES,
        "dataset": {
            "variant": "user-text-dataset", "split": SPLIT_PRESET,
            "featureSchema": manifest["schemaName"],
            "codeInput": "normalized-distinct-added-lines",
            "sources": sources, "modelParameters": {"seed": 42},
        },
        "evaluation": evaluation,
        "files": {"model.joblib": model_sha, "lime-background.npz": file_digest(background_path)},
    }
    write_json(directory / "jitline-package.json", package)
    return [(JITLINE_METHOD, key, model_sha)]


def _semantic_artifact(root, manifest, manifest_sha, records, split, rows_by_id):
    key = f"artifact-{SEMANTIC_METHOD}"
    directory = root / "artifacts" / key
    directory.mkdir(parents=True, exist_ok=True)
    cache_key = digest(b"fixture-embedding-cache")
    embedding_dir = root / "artifacts" / "embeddings" / "codebert" / cache_key
    embedding_dir.mkdir(parents=True, exist_ok=True)
    generator = np.random.default_rng(2026)
    ids = [record["id"] for record in records]
    matrix = generator.normal(size=(len(ids), ENCODER["dim"])).astype(np.float32)
    np.save(embedding_dir / "embeddings.npy", matrix)
    (embedding_dir / "ids.json").write_text(
        json.dumps(ids, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    embeddings_sha = file_digest(embedding_dir / "embeddings.npy")
    meta = {
        "cacheKey": cache_key, "cacheVersion": "codebert-embedding-cache-v1",
        "count": len(ids),
        "dataset": {
            "datasetVersion": manifest["version"], "manifestSha256": manifest_sha,
            "csvSha256": manifest["file"]["sha256"],
            "textSha256": manifest["text"]["sha256"],
        },
        "dim": ENCODER["dim"], "embeddingsSha256": embeddings_sha,
        "maxLength": ENCODER["maxLength"], "model": ENCODER["model"],
        "pooling": ENCODER["pooling"], "revision": ENCODER["revision"],
        "rule": manifest["text"]["rule"], "textSha256": manifest["text"]["sha256"],
        "weightsSha256": ENCODER["weightsSha256"],
    }
    write_json(embedding_dir / "meta.json", meta)
    table = {identity: vector for identity, vector in zip(ids, matrix)}
    schema = resolve(SEMANTIC_OFFLINE_SCHEMA)
    prepared = []
    for record in split["train"]:
        item = dict(record)
        item["semantic"] = [float(value) for value in table[record["id"]]]
        prepared.append(item)
    model = LogisticRegression(max_iter=1000)
    model.fit(feature_matrix(prepared, schema), np.asarray([item["label"] for item in prepared]))
    model_path = directory / "model.joblib"
    joblib.dump(model, model_path)
    model_sha = file_digest(model_path)
    baseline_sha = write_json(directory / "training-baseline.json", {"schema": schema.name})
    text_meta = {name: value for name, value in manifest["text"].items() if name != "path"}
    package = {
        "format": "codebert-semantic-user-v1", "classifier": "logistic-regression",
        "inputSchema": "codebert-semantic-pr-v1", "featureSchema": schema.name,
        "expertSchema": manifest["schemaName"], "languages": ["python"],
        "encoder": ENCODER,
        "truncation": {"rule": "diff-bound-v1", "maxLinesPerFile": 80,
                       "maxBytesPerCommit": 8192, "maxLength": 256, "pooling": "mean"},
        "dataset": {
            "variant": "user-text-dataset", "split": SPLIT_PRESET,
            "featureSchema": manifest["schemaName"],
            "datasetVersion": manifest["version"], "manifestSha256": manifest_sha,
            "text": text_meta,
            "embedding": {"cacheKey": cache_key, "cacheStatus": "built",
                          "dim": ENCODER["dim"], "embeddingsSha256": embeddings_sha,
                          "textSha256": manifest["text"]["sha256"]},
            "sources": _sources(manifest, manifest_sha, split, rows_by_id,
                                jitline_mode=False),
            "dataScale": {
                "records": len(records),
                "trainRows": len(split["train"]), "validationRows": len(split["validation"]),
                "testRows": len(split["test"]), "languages": ["python"],
            },
            "modelParameters": {"seed": 2026},
        },
        "files": {"model.joblib": model_sha, "training-baseline.json": baseline_sha},
    }
    evaluation = {name: {"counts": counts}
                  for name, counts in _partition_counts(split).items()}
    test_hash = member_hash(record["id"] for record in split["test"])
    package["evaluation"] = evaluation
    package["schemes"] = {
        "fused": {"schema": schema.name, "label": "语义 + 专家",
                  "testMemberSha256": test_hash, "metricsByPartition": evaluation},
    }
    write_json(directory / "package.json", package)
    return [(SEMANTIC_METHOD, key, model_sha)]


def build_fixture(root: Path) -> dict:
    root = Path(root)
    manifest_path, manifest, records, dataset, meta = _dataset(root)
    manifest_sha = meta["manifestSha256"]
    split, _ = _split(records)
    _, rows, _ = dataset_rows(manifest_path)
    rows_by_id = {row["record"]["id"]: row for row in rows}
    models = []
    models.extend(_classic_artifacts(root, root, manifest, manifest_sha, records, split))
    models.extend(_jitline_artifact(root, manifest, manifest_sha, split, rows_by_id))
    models.extend(_semantic_artifact(root, manifest, manifest_sha, records, split, rows_by_id))
    identity = {
        "schema": IDENTITY_SCHEMA,
        "repositories": [{
            "id": FIXTURE_ID, "language": "Python",
            "repository": manifest["url"], "revision": manifest["revision"],
            "datasetVersion": manifest["version"], "manifestSha256": manifest_sha,
            "methods": [
                {"method": method, "modelId": f"model-{method}",
                 "runId": f"run-{method}", "artifactKey": key, "modelSha256": model_sha}
                for method, key, model_sha in models
            ],
        }],
    }
    identity_path = root / "identity.json"
    write_json(identity_path, identity)
    return {
        "root": root,
        "manifest": manifest_path,
        "manifest_sha256": manifest_sha,
        "artifacts": root / "artifacts",
        "identity": identity_path,
        "version": manifest["version"],
        "records": records,
        "split": split,
        "rows_by_id": rows_by_id,
        "models": {method: {"key": key, "sha": sha} for method, key, sha in models},
        "semantic": semantic,
    }
