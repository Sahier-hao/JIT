"""本地数据 adapter：在不冒充作者协议的前提下运行迁移方法。"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from imblearn.over_sampling import SMOTE
from scipy.sparse import csr_matrix, hstack
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import CountVectorizer

from .author_repro.deepjit import DeepJIT, prepare_deepjit_data, predict_prepared
from .author_repro.jitline import METRIC_FEATURES, preprocess_code_line
from .author_repro.common import seed_everything
from .config import BACKEND
from .data import BaselineError, sha256
from .evaluation_matrix import load_dataset
from .metrics import evaluate as evaluate_metrics
from .multilang_languages import LANGUAGE_LABELS, language_for_path
from .multilang_runs import complete_run, fail_run, start_run, log as run_log
from .splits import split_records

SPLIT_PRESET = "temporal-70-15-15"
LOCAL_VARIANT = "local-kamei14-git-v2"


def _resolve(path: str | Path) -> Path:
    value = Path(path)
    return value if value.is_absolute() else BACKEND / value


def _code_by_commit(entry: dict, language: str) -> dict[str, str]:
    path = _resolve(entry["candidatePath"])
    if not path.is_file():
        raise BaselineError("MULTILANG_CANDIDATE_MISSING",
                            f"候选文件不存在：{path}")
    grouped: dict[str, set[str]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if language_for_path(str(row.get("path") or ""),
                                 hint=entry.get("languageHint")) != language:
                continue
            if row.get("side") != "new" or not isinstance(row.get("line"), int):
                continue
            text = str(row.get("text") or "")
            value = preprocess_code_line(text)
            if value:
                grouped.setdefault(str(row.get("commitId")), set()).add(value)
    return {commit: " \n ".join(sorted(values)) for commit, values in grouped.items()}


def _rows(records, code_by_commit):
    rows = []
    for record in records:
        rows.append({
            "id": record["id"],
            "label": int(record["label"]),
            "epoch": int(record["epoch"]),
            "code": code_by_commit.get(record["id"], ""),
            "features": [float(record["metrics"].get(name, 0))
                         for name in METRIC_FEATURES],
        })
    return rows


def run_jitline_local(language: str, entry: dict, dataset: dict,
                      runs_root: Path, *, seed: int = 42,
                      resume: bool = True) -> dict | None:
    """在本地固定数据上训练 JITLine 迁移版提交分类器。

    这不是作者协议：代码文本来自本地完整 diff，标签和切分来自本地数据集；
    结果使用独立方法版本，作者 JITLine 运行不受影响。
    """
    manifest_path = _resolve(entry["manifest"])
    loaded = load_dataset(manifest_path)
    try:
        split, boundaries, policy = split_records(loaded["records"], SPLIT_PRESET)
    except BaselineError:
        return None
    code_by_commit = _code_by_commit(entry, language)
    train = _rows(split["train"], code_by_commit)
    test = _rows(split["test"], code_by_commit)
    train_pos = sum(row["label"] for row in train)
    test_pos = sum(row["label"] for row in test)
    material_hashes = {
        "manifest": sha256(manifest_path.read_bytes()),
        "csv": loaded["csvSha256"],
        "candidate": sha256(_resolve(entry["candidatePath"]).read_bytes()),
    }
    record = start_run(
        "jitline", language,
        dataset_variant=LOCAL_VARIANT,
        smoke_type="a", author_protocol=False,
        material_hashes=material_hashes,
        config={
            "methodVersion": "jitline-local-migration-v1",
            "migration": True,
            "authorProtocol": False,
            "codeSource": "local complete-diff candidates, new-side added/modified lines",
            "labelSource": "local dataset bugcount labels",
            "split": SPLIT_PRESET,
            "features": ["token-counts", *METRIC_FEATURES],
            "vectorizer": {"minDf": 3, "ngramRange": [1, 1]},
            "sampler": {"method": "SMOTE", "kNeighbors": 9, "randomState": seed},
            "classifier": {"method": "RandomForestClassifier", "nEstimators": 300,
                           "randomState": seed, "nJobs": -1},
            "threshold": 0.5,
            "limitations": [
                "本地迁移使用本数据集标签与时间切分，不是 JITLine 作者原划分。",
                "代码文本来自本地 diff，仅用于迁移实验，不改变作者协议结果。",
                "本迁移只输出提交级结果，不输出作者表行索引或真实 Git 行排序。",
            ],
        },
        split={"kind": SPLIT_PRESET,
               "memberSha256": policy.get("memberSha256"),
               "partitionCounts": policy.get("partitionCounts"),
               "boundaries": boundaries},
        seed=seed,
        command=["multilang-evaluate", "jitline-local", language],
        root=runs_root, resume=resume,
        extra={"blocker": (
            f"本地 {LANGUAGE_LABELS[language]} JITLine 迁移：代码文本来自本地 diff，"
            "标签与切分来自本地数据集；不是作者协议，也不输出作者表行索引。")},
    )
    try:
        vectorizer = CountVectorizer(min_df=3, ngram_range=(1, 1))
        vectorizer.fit([row["code"] for row in train])
        x_train = hstack([
            vectorizer.transform([row["code"] for row in train]),
            csr_matrix(np.asarray([row["features"] for row in train], dtype=float)),
        ]).tocsr()
        x_test = hstack([
            vectorizer.transform([row["code"] for row in test]),
            csr_matrix(np.asarray([row["features"] for row in test], dtype=float)),
        ]).tocsr()
        y_train = np.asarray([row["label"] for row in train], dtype=int)
        minority = int(min(np.bincount(y_train, minlength=2)))
        if minority <= 9:
            raise BaselineError(
                "AUTHOR_SAMPLE_INSUFFICIENT",
                f"本地 JITLine 迁移需要少数类至少 10 条，实际 {minority}")
        sampler = SMOTE(k_neighbors=9, random_state=seed)
        x_resampled, y_resampled = sampler.fit_resample(x_train, y_train)
        model = RandomForestClassifier(n_estimators=300, random_state=seed, n_jobs=-1)
        model.fit(x_resampled, y_resampled)
        scores = [float(value) for value in model.predict_proba(x_test)[:, 1]]
        metrics = evaluate_metrics([dict(record) for record in split["test"]],
                                   scores, "metric-set-v2")
        predictions = [
            {"commitId": row["id"], "label": row["label"], "score": score,
             "datasetVariant": LOCAL_VARIANT}
            for row, score in zip(test, scores, strict=True)
        ]
        complete_run(record, {
            "schema": "multilang-commit-metrics-v1",
            "commit": {
                "status": "succeeded",
                "method": "jitline-local-migration-v1",
                "testMembers": len(test),
                "testPositives": test_pos,
                "metrics": metrics,
                "split": record["split"],
                "migration": True,
                "authorProtocol": False,
            },
            "training": {
                "trainRows": len(train),
                "testRows": len(test),
                "trainPositives": train_pos,
                "afterSmote": int(len(y_resampled)),
                "features": len(vectorizer.get_feature_names_out()) + len(METRIC_FEATURES),
            },
            "limitations": record["config"]["limitations"],
        }, predictions=predictions, summary={
            "testMembers": len(test), "testPositives": test_pos,
            "migration": True,
        })
        return record
    except Exception as exc:
        fail_run(record, getattr(exc, "code", "JITLINE_LOCAL_FAILED"), str(exc))
        return record


def _vocabulary(texts, max_size=20000):
    from collections import Counter

    counts = Counter()
    for text in texts:
        counts.update(str(text).lower().split())
    vocab = {"<NULL>": 0}
    for word, _ in counts.most_common(max_size - 1):
        if word not in vocab:
            vocab[word] = len(vocab)
    return vocab


def _deepjit_inputs(rows):
    messages = []
    codes = []
    for row in rows:
        lines = [line for line in str(row["code"]).split("\n") if line.strip()]
        messages.append(" ".join(lines)[:4000])
        codes.append(lines[:10] or ["<NULL>"])
    return messages, codes


def run_deepjit_local(language: str, entry: dict, dataset: dict,
                      runs_root: Path, *, seed: int = 42,
                      epochs: int = 5, batch_size: int = 64,
                      resume: bool = True) -> dict | None:
    """在本地固定数据上训练 DeepJIT 迁移版提交分类器。

    本地数据集没有提交消息列，输入只使用完整 diff 的新侧代码文本；这是迁移
    版本，不是作者 OpenStack 协议，也不能复用作者权重。
    """
    manifest_path = _resolve(entry["manifest"])
    loaded = load_dataset(manifest_path)
    try:
        split, boundaries, policy = split_records(loaded["records"], SPLIT_PRESET)
    except BaselineError:
        return None
    code_by_commit = _code_by_commit(entry, language)
    train = _rows(split["train"], code_by_commit)
    test = _rows(split["test"], code_by_commit)
    train_messages, train_codes = _deepjit_inputs(train)
    test_messages, test_codes = _deepjit_inputs(test)
    vocab = _vocabulary(train_messages + [" ".join(lines) for lines in train_codes])
    material_hashes = {
        "manifest": sha256(manifest_path.read_bytes()),
        "csv": loaded["csvSha256"],
        "candidate": sha256(_resolve(entry["candidatePath"]).read_bytes()),
    }
    record = start_run(
        "deepjit", language,
        dataset_variant=LOCAL_VARIANT,
        smoke_type="a", author_protocol=False,
        material_hashes=material_hashes,
        config={
            "methodVersion": "deepjit-local-migration-v1",
            "migration": True,
            "authorProtocol": False,
            "architecture": "author DeepJIT CNN port",
            "inputContract": "local diff code only; dataset has no commit message column",
            "maxMessageLength": 256,
            "maxLines": 10,
            "maxTokensPerLine": 50,
            "embeddingDim": 64,
            "filterSizes": [1, 2, 3],
            "numFilters": 64,
            "hiddenUnits": 512,
            "dropout": 0.5,
            "batchSize": batch_size,
            "epochs": epochs,
            "learningRate": 1e-3,
            "seed": seed,
            "vocabSize": len(vocab),
            "limitations": [
                "本地数据集没有提交消息；迁移输入只使用完整 diff 的新侧代码。",
                "词表、训练和切分均来自本地数据，不是作者 OpenStack 协议。",
                "本迁移不加载作者权重，也不改变作者权重推理结果。",
            ],
        },
        split={"kind": SPLIT_PRESET,
               "memberSha256": policy.get("memberSha256"),
               "partitionCounts": policy.get("partitionCounts"),
               "boundaries": boundaries},
        seed=seed,
        command=["multilang-evaluate", "deepjit-local", language],
        root=runs_root, resume=resume,
        extra={"blocker": (
            f"本地 {LANGUAGE_LABELS[language]} DeepJIT 迁移：只使用本地 diff 代码，"
            "数据集无提交消息；不是作者 OpenStack 协议。")},
    )
    try:
        seed_everything(seed)
        train_prepared = prepare_deepjit_data(
            [row["id"] for row in train], [row["label"] for row in train],
            train_messages, train_codes, (vocab, vocab),
            max_lines=10, max_length=50, max_msg_length=256)
        test_prepared = prepare_deepjit_data(
            [row["id"] for row in test], [row["label"] for row in test],
            test_messages, test_codes, (vocab, vocab),
            max_lines=10, max_length=50, max_msg_length=256)
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = DeepJIT(vocab_msg=len(vocab), vocab_code=len(vocab)).to(device)
        optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
        loss_fn = nn.BCELoss()
        labels = torch.as_tensor(train_prepared["labels"], dtype=torch.float32)
        for epoch in range(epochs):
            model.train()
            order = np.random.RandomState(seed + epoch).permutation(len(train))
            total = 0.0
            for start in range(0, len(order), batch_size):
                indexes = order[start:start + batch_size]
                messages = torch.as_tensor(train_prepared["message"][indexes],
                                           dtype=torch.long, device=device)
                codes = torch.as_tensor(train_prepared["code"][indexes],
                                        dtype=torch.long, device=device)
                target = labels[indexes].to(device)
                optimizer.zero_grad()
                output = model(messages, codes)
                loss = loss_fn(output, target)
                loss.backward()
                optimizer.step()
                total += float(loss.item()) * len(indexes)
            run_log(record, f"epoch={epoch + 1} loss={total / max(len(train), 1):.6f}")
        scores = predict_prepared(test_prepared, model, device=str(device),
                                  batch_size=batch_size)
        metrics = evaluate_metrics([dict(record) for record in split["test"]],
                                   scores, "metric-set-v2")
        test_pos = sum(row["label"] for row in test)
        predictions = [
            {"commitId": row["id"], "label": row["label"], "score": score,
             "datasetVariant": LOCAL_VARIANT}
            for row, score in zip(test, scores, strict=True)
        ]
        complete_run(record, {
            "schema": "multilang-commit-metrics-v1",
            "commit": {
                "status": "succeeded",
                "method": "deepjit-local-migration-v1",
                "testMembers": len(test),
                "testPositives": test_pos,
                "metrics": metrics,
                "split": record["split"],
                "migration": True,
                "authorProtocol": False,
            },
            "training": {
                "trainRows": len(train),
                "testRows": len(test),
                "trainPositives": sum(row["label"] for row in train),
                "epochs": epochs,
                "vocabSize": len(vocab),
            },
            "limitations": record["config"]["limitations"],
        }, predictions=predictions, summary={
            "testMembers": len(test), "testPositives": test_pos,
            "migration": True,
        })
        return record
    except Exception as exc:
        fail_run(record, getattr(exc, "code", "DEEPJIT_LOCAL_FAILED"), str(exc))
        return record
