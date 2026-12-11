"""用户语义融合方法：准入、三方案并列、缓存与可登记包。"""
import hashlib
import json
import types
from pathlib import Path

import numpy as np
import pytest

from jit_baseline import collect, datasets
from jit_baseline.data import BaselineError
from jit_baseline.ml import semantic, semantic_cache
from jit_baseline.research import semantic_training
from jit_baseline.schemas import resolve

NAMES = resolve("kamei14-git-v2").in_model_names()
IDENTITY = {"model": "microsoft/codebert-base",
            "revision": "3b0952feddeffad0063f274080e3c23d75e7eb39",
            "dim": 768, "pooling": "mean", "maxLength": 256,
            "weightsSha256": "28b61fd8fa069f6bc966f4cb9572a4026ab2a784fca8fb224020d91b744e32d6"}


def _records(count=120):
    base = dict(ns=1, nd=2, nf=3, entropy=0.5, la=10, ld=1, lt=100, fix=0,
                ndev=2, age=3, nuc=2, exp=4, rexp=1, sexp=2)
    return [{"id": f"{index + 1:040x}", "epoch": 1_704_067_200 + index * 86_400,
             "time": f"2024-01-{index % 28 + 1:02d}T00:00:00Z",
             "label": 1 if index % 10 == 0 else 0,
             "metrics": dict(base, la=10 + index)} for index in range(count)]


def _labeled_dataset(tmp_path, *, with_text=True):
    from label_fixtures import register_labeled

    root = tmp_path / "datasets"
    records = _records()
    source = tmp_path / "demo.csv"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(collect._csv_bytes(records, NAMES))
    registered = register_labeled(source, records, schema="kamei14-git-v2",
                                  dataset="demo", root=root,
                                  cohort=collect.cohort("2020-01-01", "2030-01-01"))
    manifest_path = root / "demo" / f"{registered['version']}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if with_text:
        lines = [json.dumps({"commit_id": record["id"],
                             "subject": f"change {index}",
                             "diff": "diff --git a/A.java b/A.java\n+class A {}"},
                            ensure_ascii=False) for index, record in enumerate(records)]
        blob = ("\n".join(lines) + "\n").encode("utf-8")
        text_path = root / "demo" / "demo.text.jsonl"
        text_path.write_bytes(blob)
        manifest["text"] = {"path": datasets.manifest_relative(text_path),
                            "sha256": hashlib.sha256(blob).hexdigest(),
                            "bytes": len(blob), "records": len(records),
                            "rule": "diff-bound-v1", "truncated": 0, "skippedFiles": 0}
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
    return manifest_path


@pytest.fixture()
def fake_encoder(monkeypatch):
    encoder = types.SimpleNamespace(identity=dict(IDENTITY), tokenizer=None, encoder=None,
                                    dim=768)
    monkeypatch.setattr(semantic, "load_local_encoder", lambda *a, **k: encoder)
    monkeypatch.setattr(semantic_training, "encoder_directory", lambda: Path("fake"))

    def fake_build(text_path, entries, ids, *, artifact_root, encoder_dir, dataset_identity,
                   rule, encoder_identity=None, progress=None, threads=4):
        target = Path(artifact_root) / "embeddings" / "codebert" / "test"
        target.mkdir(parents=True, exist_ok=True)
        values = np.asarray([[float(int(identity[:6], 16) % 97) / 97.0] * 768
                             for identity in ids], dtype="float32")
        meta = semantic.write_embeddings(
            text_path, values,
            {**IDENTITY, "ids": ids, "count": len(ids), "cacheKey": "test",
             "textSha256": hashlib.sha256(Path(text_path).read_bytes()).hexdigest()},
            target)
        return target, dict(meta, cacheStatus="built"), False

    monkeypatch.setattr(semantic_cache, "load_or_build", fake_build)
    return encoder


def test_availability_reports_specific_reasons(tmp_path, monkeypatch):
    manifest = {"schemaName": "kamei14-git-v2"}
    assert "文本" in semantic_training.availability(manifest)
    assert "只支持" in semantic_training.availability({"schemaName": "kamei14-git-v1"})
    monkeypatch.setattr(semantic_training, "encoder_directory",
                        lambda: (_ for _ in ()).throw(
                            BaselineError("MODEL_MATERIAL_MISSING", "本机缺少已校验的 CodeBERT 权重")))
    reason = semantic_training.availability({"schemaName": "kamei14-git-v2", "text": {"path": "x"}})
    assert "CodeBERT" in reason


def test_three_schemes_share_members_and_package(tmp_path, fake_encoder):
    manifest_path = _labeled_dataset(tmp_path)
    result = semantic_training.run(manifest_path, "codebert-semantic-lr-user-train-v1",
                                   artifact_root=tmp_path / "artifacts",
                                   output_key="run-1")
    assert set(result["schemes"]) == {"expert-only", "semantic-only", "fused"}
    members = {scheme["testMemberSha256"] for scheme in result["schemes"].values()}
    assert len(members) == 1
    for scheme in result["schemes"].values():
        for key in ("averagePrecision", "rocAuc", "popt", "recall20Loc"):
            assert isinstance(scheme["metrics"][key], dict)
            assert "value" in scheme["metrics"][key]
    assert result["runId"] is None and result["modelId"] is None
    package = json.loads((tmp_path / "artifacts" / "run-1" / "package.json")
                         .read_text(encoding="utf-8"))
    assert package["format"] == "codebert-semantic-user-v1"
    assert package["inputSchema"] == "codebert-semantic-pr-v1"
    assert package["encoder"]["weightsSha256"] == IDENTITY["weightsSha256"]
    assert package["truncation"]["rule"] == "diff-bound-v1"
    assert set(package["files"]) == {"model.joblib", "training-baseline.json"}
    baseline = json.loads((tmp_path / "artifacts" / "run-1" / "training-baseline.json")
                          .read_text(encoding="utf-8"))
    assert set(baseline["expert"]) == set(NAMES)
    assert len(baseline["semantic"]) == 768


def test_missing_text_fails_without_zero_vectors(tmp_path):
    manifest_path = _labeled_dataset(tmp_path, with_text=False)
    with pytest.raises(BaselineError) as error:
        semantic_training.run(manifest_path, "codebert-semantic-lr-user-train-v1",
                              artifact_root=tmp_path / "artifacts", output_key="run-1")
    assert error.value.code == "INPUT_SCHEMA_MISMATCH"
    assert not (tmp_path / "artifacts" / "run-1").exists()


def test_embedding_cache_is_reused_and_rebuilt(tmp_path, monkeypatch):
    text = tmp_path / "text.jsonl"
    text.write_text('{"commit_id":"a","subject":"s","diff":"d"}\n', encoding="utf-8")
    calls = []

    def encode(entries, *, local_encoder=None, progress=None, **kwargs):
        calls.append(entries)
        values = np.ones((len(entries), 768), dtype="float32")
        if progress:
            progress(len(entries), len(entries), 0.1, 0.0)
        return values, {"model": IDENTITY["model"], "revision": IDENTITY["revision"],
                        "dim": 768, "pooling": "mean", "maxLength": 256,
                        "count": len(entries)}

    monkeypatch.setattr(semantic, "encode_entries", encode)
    monkeypatch.setattr(semantic, "load_local_encoder",
                        lambda *a, **k: types.SimpleNamespace(identity=dict(IDENTITY), dim=768))
    entries = [{"commit_id": "a", "subject": "s", "diff": "d"}]
    directory, meta, hit = semantic_cache.load_or_build(
        text, entries, ["a"], artifact_root=tmp_path / "artifacts",
        encoder_dir=tmp_path, dataset_identity={"datasetVersion": "v"},
        rule="diff-bound-v1", encoder_identity=IDENTITY)
    assert not hit and len(calls) == 1
    directory2, meta2, hit2 = semantic_cache.load_or_build(
        text, entries, ["a"], artifact_root=tmp_path / "artifacts",
        encoder_dir=tmp_path, dataset_identity={"datasetVersion": "v"},
        rule="diff-bound-v1", encoder_identity=IDENTITY)
    assert hit2 and directory2 == directory and len(calls) == 1
    (directory / semantic.EMBEDDING_FILE).write_bytes(b"broken")
    _, _, hit3 = semantic_cache.load_or_build(
        text, entries, ["a"], artifact_root=tmp_path / "artifacts",
        encoder_dir=tmp_path, dataset_identity={"datasetVersion": "v"},
        rule="diff-bound-v1", encoder_identity=IDENTITY)
    assert not hit3 and len(calls) == 2


def test_cache_rejects_encoder_identity_mismatch(tmp_path, monkeypatch):
    text = tmp_path / "text.jsonl"
    text.write_text('{"commit_id":"a","subject":"s","diff":"d"}\n', encoding="utf-8")
    monkeypatch.setattr(semantic, "load_local_encoder",
                        lambda *a, **k: types.SimpleNamespace(identity=dict(IDENTITY), dim=768))
    other = dict(IDENTITY, revision="0" * 40)
    with pytest.raises(BaselineError):
        semantic_cache.load_or_build(text, [{"commit_id": "a"}], ["a"],
                                     artifact_root=tmp_path, encoder_dir=tmp_path,
                                     dataset_identity={}, rule="diff-bound-v1",
                                     encoder_identity=other)
