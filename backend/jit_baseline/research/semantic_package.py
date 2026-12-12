"""用户语义训练包的读取、校验与推理；只使用声明并校验的本地编码器。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..author_repro.catalog import material_entry, verify_material
from ..data import BaselineError
from ..ml import semantic
from ..schemas import get_schema

MANIFEST = "package.json"
WEIGHTS = "model.joblib"
BASELINE = "training-baseline.json"
FILES = (WEIGHTS, BASELINE)
EXPECTED_ENCODER_KEYS = ("model", "revision", "dim", "pooling", "maxLength", "weightsSha256")
TRUSTED_DIM = 768


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_text(subject, diff):
    """与训练侧一致的语义输入：提交标题 + 有界 diff。"""
    return f"{subject or ''}\n{diff or ''}"


def _check_manifest(manifest):
    if not isinstance(manifest, dict):
        raise BaselineError("ARTIFACT_INVALID", "语义包清单必须是 JSON 对象")
    if manifest.get("format") != "codebert-semantic-user-v1":
        raise BaselineError("ARTIFACT_INVALID", "语义包格式不受支持")
    if manifest.get("inputSchema") != "codebert-semantic-pr-v1":
        raise BaselineError("ARTIFACT_INVALID", "语义包的服务输入 schema 不受支持")
    if manifest.get("featureSchema") != "kamei14-semantic-codebert-v1":
        raise BaselineError("ARTIFACT_INVALID", "语义包的离线特征 schema 不受支持")
    encoder = manifest.get("encoder")
    if not isinstance(encoder, dict) or any(not encoder.get(key) for key in EXPECTED_ENCODER_KEYS):
        raise BaselineError("ARTIFACT_INVALID", "语义包缺少完整编码器身份")
    truncation = manifest.get("truncation")
    if not isinstance(truncation, dict) or truncation.get("rule") != "diff-bound-v1":
        raise BaselineError("ARTIFACT_INVALID", "语义包的截断规则声明无效")
    files = manifest.get("files")
    if not isinstance(files, dict) or any(not isinstance(files.get(name), str) for name in FILES):
        raise BaselineError("ARTIFACT_INVALID", "语义包缺少文件哈希声明")
    return manifest


def load(directory, manifest_hash=None):
    """读取并校验语义包；返回 (pipeline, baseline, manifest, manifestSha256)。"""
    directory = Path(directory)
    try:
        blob = (directory / MANIFEST).read_bytes()
    except OSError as exc:
        raise BaselineError("ARTIFACT_UNAVAILABLE", "语义包清单不可用") from exc
    actual = hashlib.sha256(blob).hexdigest()
    if manifest_hash is not None and actual != manifest_hash:
        raise BaselineError("INTEGRITY_ERROR", "语义包清单哈希不匹配")
    try:
        manifest = json.loads(blob.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise BaselineError("ARTIFACT_INVALID", "语义包清单不是有效 JSON") from exc
    _check_manifest(manifest)
    for name in FILES:
        path = directory / name
        if not path.is_file():
            raise BaselineError("ARTIFACT_UNAVAILABLE", f"语义包缺少 {name}")
        if digest(path) != manifest["files"][name]:
            raise BaselineError("INTEGRITY_ERROR", f"语义包文件校验不匹配：{name}")
    import joblib
    try:
        pipeline = joblib.load(directory / WEIGHTS)
    except Exception as exc:
        raise BaselineError("MODEL_INVALID", f"语义模型无法加载：{exc}") from exc
    try:
        baseline = json.loads((directory / BASELINE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BaselineError("ARTIFACT_INVALID", "语义训练基线不可用") from exc
    if (not isinstance(baseline, dict)
            or set(baseline.get("expert") or {}) != set(EXPECTED_EXPERTS)
            or not isinstance(baseline.get("semantic"), list)
            or len(baseline["semantic"]) != manifest["encoder"]["dim"]):
        raise BaselineError("ARTIFACT_INVALID", "语义训练基线与模型声明不一致")
    return pipeline, baseline, manifest, actual


EXPECTED_EXPERTS = tuple(get_schema("kamei14-git-v2").in_model_names())


def verify_local_encoder(manifest, encoder_dir, *, threads=4):
    """加载本机编码器并核对包声明的身份；不符即拒绝。"""
    encoder = semantic.load_local_encoder(encoder_dir, threads=threads)
    if not semantic.encoder_matches(encoder.identity, manifest["encoder"]):
        raise BaselineError("MODEL_INVALID", "本机编码器与语义包声明的编码器身份不一致")
    return encoder


def trusted_identity():
    """受信 CodeBERT 身份：固定模型、revision、维度、池化、长度与权重哈希。"""
    from .methods import SEMANTIC_ENCODER_ID, SEMANTIC_ENCODER_REVISION

    material = material_entry("codebert-base")
    weights = (material.get("fileHashes") or {}).get("pytorch_model.bin")
    if not isinstance(weights, str) or len(weights) != 64:
        raise BaselineError("MODEL_MATERIAL_INVALID", "CodeBERT 材料未声明可核对的权重哈希")
    return {
        "model": material.get("model") or SEMANTIC_ENCODER_ID,
        "revision": material.get("revision") or SEMANTIC_ENCODER_REVISION,
        "dim": TRUSTED_DIM,
        "pooling": semantic.DEFAULT_POOLING,
        "maxLength": semantic.DEFAULT_MAX_LENGTH,
        "weightsSha256": weights,
    }


def verify_registration(manifest):
    """登记前核对受信编码器身份与本机材料；不加载实时编码器，也不改写历史模型。"""
    expected = trusted_identity()
    encoder = manifest.get("encoder") or {}
    mismatched = [key for key in EXPECTED_ENCODER_KEYS
                  if encoder.get(key) != expected[key]]
    if mismatched:
        raise BaselineError(
            "MODEL_INVALID",
            "语义包编码器与本机受信 CodeBERT 不一致：" + "、".join(mismatched))
    truncation = manifest.get("truncation") or {}
    if (truncation.get("maxLength") != expected["maxLength"]
            or truncation.get("pooling") != expected["pooling"]):
        raise BaselineError("ARTIFACT_INVALID", "语义包的截断声明与受信编码器身份不一致")
    result = verify_material("codebert-base")
    if not result.get("available"):
        names = sorted({Path(value).name for value in result.get("missing") or []})
        raise BaselineError(
            "MODEL_MATERIAL_MISSING",
            "本机缺少已校验的 CodeBERT 权重：" + "、".join(names or ["未知文件"]))
    return expected


def embed_texts(texts, encoder, *, batch_size=8):
    """将固定文本拆回标题与 diff，复用训练侧的输入格式。"""
    if not texts:
        return []
    entries = []
    for text in texts:
        subject, _, diff = text.partition("\n")
        entries.append({"subject": subject, "diff": diff})
    embeddings, meta = semantic.encode_entries(
        entries, local_encoder=encoder, batch_size=batch_size)
    if meta["dim"] != encoder.identity["dim"]:
        raise BaselineError("MODEL_INVALID", "编码维度与语义包声明不一致")
    return [list(map(float, row)) for row in embeddings]


def predict_one(pipeline, experts, vector, names):
    import numpy as np
    matrix = np.asarray([[*[float(experts[name]) for name in names], *vector]],
                        dtype=np.float64)
    return float(pipeline.predict_proba(matrix)[0, 1])


def predict_many(pipeline, rows, names):
    """rows: [{'features': [...], 'semantic': [...]}]，按融合 schema 顺序推理。"""
    import numpy as np
    matrix = np.asarray([[*(float(value) for value in row["features"]), *row["semantic"]]
                         for row in rows], dtype=np.float64)
    return [float(value) for value in pipeline.predict_proba(matrix)[:, 1]]
