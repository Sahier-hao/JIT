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

    blob = (json.dumps({"commit_id": "a" * 40, "subject": "s", "diff": "d"}) + "\n").encode()
    text_path = tmp_path / "sidecar.jsonl"
    text_path.write_bytes(blob)
    text = {"path": str(text_path), "sha256": hashlib.sha256(blob).hexdigest(),
            "bytes": len(blob), "records": 1, "rule": "diff-bound-v1"}
    valid = {"schemaName": "kamei14-git-v2", "text": text}

    monkeypatch.setattr(semantic_training, "encoder_directory",
                        lambda: (_ for _ in ()).throw(
                            BaselineError("MODEL_MATERIAL_MISSING", "本机缺少已校验的 CodeBERT 权重")))
    assert "CodeBERT" in semantic_training.availability(valid)

    absent = {"schemaName": "kamei14-git-v2",
              "text": dict(text, path=str(tmp_path / "absent.jsonl"))}
    assert "旁车不可用" in semantic_training.availability(absent)
    bad_hash = {"schemaName": "kamei14-git-v2", "text": dict(text, sha256="0" * 64)}
    assert "SHA-256" in semantic_training.availability(bad_hash)
    bad_bytes = {"schemaName": "kamei14-git-v2", "text": dict(text, bytes=len(blob) + 1)}
    assert "字节" in semantic_training.availability(bad_bytes)
    bad_rule = {"schemaName": "kamei14-git-v2", "text": dict(text, rule="diff-v0")}
    assert "diff-bound-v1" in semantic_training.availability(bad_rule)
    assert "成熟" in semantic_training.availability(valid, maturity_policy="include-immature")


def test_availability_checks_requested_time_split(tmp_path, monkeypatch):
    manifest_path = _labeled_dataset(tmp_path)
    root = manifest_path.parent.parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    monkeypatch.setattr(semantic_training, "encoder_directory", lambda: Path("fake"))
    assert semantic_training.availability(
        manifest, dataset_root=root, dataset_version=manifest["version"],
        split_preset="temporal-70-15-15") is None
    reason = semantic_training.availability(
        manifest, dataset_root=root, dataset_version=manifest["version"],
        split_preset="temporal-custom-98-1-1")
    assert "只有一类标签" in reason


def test_availability_requires_diff_for_all_mature_members(tmp_path, fake_encoder):
    manifest_path = _labeled_dataset(tmp_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    text_path = Path(manifest["text"]["path"])
    if not text_path.is_absolute():
        text_path = semantic_training.BACKEND / text_path
    rows = [json.loads(line) for line in text_path.read_text(encoding="utf-8").splitlines()]
    rows.pop(0)
    rows[0]["diff"] = "  "
    blob = ("\n".join(json.dumps(row) for row in rows) + "\n").encode("utf-8")
    text_path.write_bytes(blob)
    manifest["text"].update(bytes=len(blob), sha256=hashlib.sha256(blob).hexdigest(),
                            records=len(rows))
    reason = semantic_training.availability(manifest, dataset_version=manifest["version"])
    assert "1 条可训练提交在文本旁车中没有记录" in reason
    assert "1 条可训练提交没有有界 diff" in reason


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
    assert package["dataset"]["modelParameters"]["encoderBatch"] == 16
    assert set(package["files"]) == {"model.joblib", "training-baseline.json"}
    assert package["dataset"]["sources"]["java"]["repository"] is None
    package_text = json.dumps(package, ensure_ascii=False)
    assert "file://" not in package_text
    assert str(tmp_path).replace("\\", "/") not in package_text.replace("\\", "/")
    baseline = json.loads((tmp_path / "artifacts" / "run-1" / "training-baseline.json")
                          .read_text(encoding="utf-8"))
    assert set(baseline["expert"]) == set(NAMES)
    assert len(baseline["semantic"]) == 768


def test_failed_scheme_is_recorded_and_does_not_hide_fused_success(tmp_path, fake_encoder,
                                                                   monkeypatch):
    original = semantic_training._scheme_result

    def fail_expert(records, kind, label):
        if label["schema"] == semantic_training.EXPERT_SCHEMA:
            raise BaselineError("MODEL_INVALID", "注入专家方案失败")
        return original(records, kind, label)

    monkeypatch.setattr(semantic_training, "_scheme_result", fail_expert)
    manifest_path = _labeled_dataset(tmp_path)
    result = semantic_training.run(manifest_path, "codebert-semantic-lr-user-train-v1",
                                   artifact_root=tmp_path / "artifacts",
                                   output_key="run-1")
    failed = result["schemes"]["expert-only"]
    assert failed["failed"] is True
    assert failed["error"]["code"] == "MODEL_INVALID"
    assert "metrics" not in failed
    assert "failed" not in result["schemes"]["fused"]
    package = json.loads((tmp_path / "artifacts" / "run-1" / "package.json")
                         .read_text(encoding="utf-8"))
    assert package["schemes"]["expert-only"]["failed"] is True
    assert result["trainingPerformance"]["schemes"]["expert-only"] is None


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
    batches = []

    def encode(entries, *, local_encoder=None, progress=None, batch_size=None, **kwargs):
        calls.append(entries)
        batches.append(batch_size)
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
    assert batches == [semantic_cache.ENCODER_BATCH]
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


def test_registration_requires_trusted_encoder_and_local_material(monkeypatch):
    from jit_baseline.research import semantic_package

    expected = dict(IDENTITY)
    monkeypatch.setattr(semantic_package, "trusted_identity", lambda: dict(expected))
    manifest = {"encoder": dict(IDENTITY),
                "truncation": {"rule": "diff-bound-v1", "maxLength": 256,
                               "pooling": "mean"}}
    monkeypatch.setattr(semantic_package, "verify_material",
                        lambda *a, **k: {"available": True, "missing": []})
    assert semantic_package.verify_registration(manifest) == expected

    wrong = {"encoder": dict(IDENTITY, revision="0" * 40),
             "truncation": dict(manifest["truncation"])}
    with pytest.raises(BaselineError) as error:
        semantic_package.verify_registration(wrong)
    assert error.value.code == "MODEL_INVALID"
    assert "revision" in str(error.value)

    monkeypatch.setattr(semantic_package, "verify_material", lambda *a, **k: {
        "available": False, "missing": ["C:/private/pytorch_model.bin"]})
    with pytest.raises(BaselineError) as missing:
        semantic_package.verify_registration(manifest)
    assert missing.value.code == "MODEL_MATERIAL_MISSING"
    assert "pytorch_model.bin" in str(missing.value)
    assert "C:" not in str(missing.value)


def test_training_request_passes_requested_split_and_maturity(tmp_path, monkeypatch):
    from jit_baseline.catalog_storage import CatalogStorage
    from jit_baseline.training_tasks import TrainingTaskService

    manifest_path = _labeled_dataset(tmp_path)
    root = manifest_path.parent.parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    storage = CatalogStorage(tmp_path / "catalog.sqlite3")
    storage.initialize()
    service = TrainingTaskService(storage, artifact_root=tmp_path / "artifacts",
                                  dataset_root=root, runner=lambda *a, **k: {})
    seen = []
    monkeypatch.setattr(semantic_training, "availability",
                        lambda value, **kwargs: seen.append(kwargs) or None)
    try:
        service._research_admission(manifest["version"],
                                    "codebert-semantic-lr-user-train-v1",
                                    "temporal-80-10-10", "include-immature")
    finally:
        service.close()
    assert seen == [{"dataset_root": root, "dataset_version": manifest["version"],
                     "split_preset": "temporal-80-10-10",
                     "maturity_policy": "include-immature"}]
