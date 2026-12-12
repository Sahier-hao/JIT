"""按内容键缓存 CodeBERT 嵌入表：原子发布、复用前校验、不静默替换编码器。"""
from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path

from ..errors import BaselineError
from . import semantic

CACHE_VERSION = "codebert-embedding-cache-v1"
CACHE_DIR = Path("embeddings") / "codebert"
# 编码分批大小：嵌入元数据与训练证据按此值记录，避免声明与实际编码不一致。
ENCODER_BATCH = 16


def _digest(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cache_key(encoder_identity, dataset_identity, text_sha256, rule):
    """文本哈希 + 编码器身份 + 截断规则 + 数据身份组成内容键。"""
    if not isinstance(text_sha256, str) or len(text_sha256) != 64:
        raise BaselineError("DATASET_INVALID", "文本 sidecar 缺少有效 SHA-256")
    return _digest({"cacheVersion": CACHE_VERSION, "encoder": encoder_identity,
                    "dataset": dataset_identity, "textSha256": text_sha256, "rule": rule})


def _matches(meta, key, ids, encoder_identity, text_sha256):
    expected = dict(encoder_identity)
    if any(meta.get(name) != value for name, value in expected.items()):
        return False
    return (meta.get("cacheKey") == key and meta.get("textSha256") == text_sha256
            and meta.get("idsSha256") == _digest(ids) and meta.get("count") == len(ids))


def load_or_build(text_path, entries, ids, *, artifact_root, encoder_dir, dataset_identity,
                  rule, encoder_identity=None, progress=None, threads=4,
                  batch_size=ENCODER_BATCH):
    """返回 (目录, 元数据, 是否命中缓存)；损坏时按同一身份重建。"""
    text_path = Path(text_path)
    text_sha256 = hashlib.sha256(text_path.read_bytes()).hexdigest()
    encoder = semantic.load_local_encoder(encoder_dir, threads=threads)
    identity = encoder_identity or encoder.identity
    if not semantic.encoder_matches(encoder.identity, identity):
        raise BaselineError("MODEL_INVALID", "本地编码器与登记的编码器身份不一致")
    key = cache_key(identity, dataset_identity, text_sha256, rule)
    root = Path(artifact_root) / CACHE_DIR
    root.mkdir(parents=True, exist_ok=True)
    target = root / key
    meta = {"cacheKey": key, "cacheVersion": CACHE_VERSION, "rule": rule,
            "dataset": dataset_identity, "textSha256": text_sha256,
            "idsSha256": _digest(ids), **identity}
    if target.is_dir():
        try:
            table, recorded = semantic.load_embeddings(target)
            if (set(table) == set(ids) and _matches(recorded, key, ids, identity, text_sha256)):
                return target, dict(recorded, cacheStatus="hit"), True
        except BaselineError:
            pass
        shutil.rmtree(target)
    staging = root / f".tmp-{uuid.uuid4().hex}"
    staging.mkdir(parents=True)
    try:
        embeddings, encoded = semantic.encode_entries(
            entries, local_encoder=encoder, progress=progress, batch_size=batch_size)
        if encoded["dim"] != identity["dim"]:
            raise BaselineError("MODEL_INVALID", "编码维度与登记的编码器维度不一致")
        written = semantic.write_embeddings(
            text_path, embeddings, dict(meta, ids=ids, **encoded), staging)
        table, checked = semantic.load_embeddings(staging)
        if (set(table) != set(ids) or not _matches(checked, key, ids, identity, text_sha256)):
            raise BaselineError("INTEGRITY_ERROR", "新建嵌入表校验失败")
        try:
            staging.replace(target)
        except OSError:
            # 并发构建同一键：复用先到者，仍要求身份与内容一致。
            if not target.is_dir():
                raise
            table, recorded = semantic.load_embeddings(target)
            if (set(table) != set(ids)
                    or not _matches(recorded, key, ids, identity, text_sha256)):
                raise BaselineError("INTEGRITY_ERROR", "并发发布的嵌入表身份不一致") from None
            shutil.rmtree(staging, ignore_errors=True)
            return target, dict(recorded, cacheStatus="hit"), True
        return target, dict(written, cacheStatus="built"), False
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
