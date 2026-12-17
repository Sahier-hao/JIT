"""在统一测试交集上复算指标、bootstrap 区间与配对基线。

只读公开数据集 manifest 与已通过身份校验的本地训练产物；不访问账户、
目录库或服务，不写入既有实验与数据集目录。
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

import joblib
import numpy as np

from ..author_repro import jitline
from ..errors import BaselineError
from ..ml.model import predict_risks
from ..multilang_rigor import evaluate_intersection
from ..research.text_dataset import dataset_rows
from ..schemas import resolve
from ..splits import split_records
from .evaluation_matrix import load_dataset
from .rigor_artifacts import verify_artifacts
from .rigor_identity import (
    CLASSIC_METHODS,
    JITLINE_METHOD,
    REQUIRED_METHODS,
    SEMANTIC_METHOD,
    SPLIT_PRESET,
    Identity,
    VerifiedModel,
    load_identity,
)

PARTITIONS = ("train", "validation", "test")


def _partition_summary(split: dict) -> dict:
    return {
        "counts": {name: len(split[name]) for name in PARTITIONS},
        "positives": {name: sum(record["label"] for record in split[name])
                      for name in PARTITIONS},
    }


def verify_split_partitions(split: dict, records: list[dict], label: str) -> dict[str, list[str]]:
    """核对真实切分：三档非空、成员完整、两两无交集且时间顺序不交叉。"""
    if not isinstance(split, dict) or any(not isinstance(split.get(name), list)
                                          for name in PARTITIONS):
        raise BaselineError("RIGOR_SPLIT_INVALID", f"{label}缺少训练、验证或测试分区")
    ids = {name: [record["id"] for record in split[name]] for name in PARTITIONS}
    record_ids = [record["id"] for record in records]
    if len(record_ids) != len(set(record_ids)):
        raise BaselineError("RIGOR_SPLIT_INVALID", f"{label}原始记录包含重复提交")
    for name in PARTITIONS:
        if not ids[name]:
            raise BaselineError("RIGOR_SPLIT_INVALID", f"{label}的 {name} 分区为空")
        if len(ids[name]) != len(set(ids[name])):
            raise BaselineError("RIGOR_SPLIT_INVALID", f"{label}的 {name} 分区包含重复提交")
    sets = {name: set(ids[name]) for name in PARTITIONS}
    for left, right in (("train", "validation"), ("train", "test"), ("validation", "test")):
        if sets[left] & sets[right]:
            raise BaselineError("RIGOR_SPLIT_INVALID",
                                f"{label}的 {left} 与 {right} 分区存在交集")
    union = sets["train"] | sets["validation"] | sets["test"]
    if union != set(record_ids) or sum(len(ids[name]) for name in PARTITIONS) != len(records):
        raise BaselineError("RIGOR_SPLIT_INVALID", f"{label}分区成员与原始记录不一致")
    by_id = {record["id"]: record for record in records}
    for left, right in (("train", "validation"), ("validation", "test")):
        left_max = max(by_id[identity]["epoch"] for identity in ids[left])
        right_min = min(by_id[identity]["epoch"] for identity in ids[right])
        if left_max >= right_min:
            raise BaselineError("RIGOR_SPLIT_INVALID",
                                f"{label}的 {left} 与 {right} 时间边界交叉")
    return ids


def _split_and_verify(records: list[dict], rows: list[dict], preset: str) -> dict:
    full_split, _, full_policy = split_records(records, preset)
    full_ids = verify_split_partitions(full_split, records, "全量切分")
    jit_records = [row["record"] for row in rows]
    jit_split, _, jit_policy = split_records(jit_records, preset)
    jit_ids = verify_split_partitions(jit_split, jit_records, "JITLine 切分")
    return {
        "full_split": full_split, "full_ids": full_ids, "full_policy": full_policy,
        "jit_split": jit_split, "jit_ids": jit_ids, "jit_policy": jit_policy,
    }


def _load_joblib(path: Path, method: str):
    try:
        return joblib.load(path)
    except Exception as exc:  # noqa: BLE001 - 产物加载失败统一转为领域错误
        raise BaselineError("RIGOR_ARTIFACT_INVALID",
                            f"{method} 模型无法加载：{type(exc).__name__}") from exc


def _probability_map(values, ids: list[str], method: str) -> dict[str, float]:
    if len(values) != len(ids):
        raise BaselineError("RIGOR_EVALUATION_INVALID", f"{method} 推理数量与交集成员不一致")
    result = {}
    for identity, value in zip(ids, values, strict=True):
        if isinstance(value, bool):
            raise BaselineError("RIGOR_EVALUATION_INVALID", f"{method} 输出不是数值概率")
        number = float(value)
        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            raise BaselineError("RIGOR_EVALUATION_INVALID",
                                f"{method} 输出非有限概率：{identity}")
        result[identity] = number
    return result


def _score_classic(verified: VerifiedModel, records: list[dict], schema) -> dict[str, float]:
    method = verified.identity.method
    pipeline = _load_joblib(verified.model_path, method)
    risks = predict_risks(pipeline, records, schema)
    return _probability_map(risks, [record["id"] for record in records], method)


def _validate_jitline_bundle(weights, method: str) -> None:
    if not isinstance(weights, dict):
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{method} 权重不是预期对象")
    for key in ("model", "vectorizer", "featureNames", "metrics"):
        if key not in weights:
            raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{method} 权重缺少 {key}")
    if weights["metrics"] != jitline.METRIC_FEATURES:
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{method} 特征顺序与协议不一致")
    try:
        names = [*weights["vectorizer"].get_feature_names_out(), *jitline.METRIC_FEATURES]
    except Exception as exc:  # noqa: BLE001 - 第三方对象校验失败转为领域错误
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{method} 词表不可用") from exc
    model = weights["model"]
    if weights["featureNames"] != names or getattr(model, "n_features_in_", None) != len(names):
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{method} 词表或特征数与模型不一致")
    if list(getattr(model, "classes_", [])) != [0, 1]:
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{method} 分类类别与协议不一致")


def _score_jitline(verified: VerifiedModel, rows_by_id: dict, axis_ids: list[str]) -> dict[str, float]:
    method = verified.identity.method
    weights = _load_joblib(verified.model_path, method)
    _validate_jitline_bundle(weights, method)
    scored = []
    for identity in axis_ids:
        row = rows_by_id.get(identity)
        if row is None:
            raise BaselineError("RIGOR_EVALUATION_INVALID", f"{method} 缺少测试提交：{identity}")
        scored.append({
            "code": " ".join(row["text"]["languages"].values()),
            "features": row["record"]["metrics"],
            "label": row["record"]["label"],
            "record": row["record"],
        })
    try:
        matrix = jitline.input_matrix(weights["vectorizer"], scored)
        risks = weights["model"].predict_proba(matrix)[:, 1]
    except Exception as exc:  # noqa: BLE001 - 推理失败转为领域错误
        raise BaselineError("RIGOR_EVALUATION_INVALID",
                            f"{method} 推理失败：{type(exc).__name__}") from exc
    return _probability_map(np.asarray(risks).tolist(), axis_ids, method)


def _score_semantic(verified: VerifiedModel, records: list[dict]) -> dict[str, float]:
    method = verified.identity.method
    table = verified.embedding_table
    if not isinstance(table, dict):
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{method} 缺少已校验的嵌入表")
    schema = resolve("kamei14-semantic-codebert-v1")
    prepared = []
    for record in records:
        vector = table.get(record["id"])
        if vector is None:
            raise BaselineError("RIGOR_EVALUATION_INVALID",
                                f"{method} 语义嵌入缺少提交 {record['id']}")
        item = dict(record)
        item["semantic"] = [float(value) for value in vector]
        prepared.append(item)
    pipeline = _load_joblib(verified.model_path, method)
    risks = predict_risks(pipeline, prepared, schema)
    return _probability_map(risks, [record["id"] for record in records], method)


def _identity_checks(identity: Identity, manifest: dict, manifest_sha: str) -> None:
    if identity.dataset_version != manifest.get("version"):
        raise BaselineError("RIGOR_DATASET_MISMATCH", "身份清单的数据版本与 manifest 不一致")
    if identity.manifest_sha256 != manifest_sha:
        raise BaselineError("RIGOR_DATASET_MISMATCH", "身份清单的 manifest 哈希与文件不一致")
    if identity.revision != manifest.get("revision"):
        raise BaselineError("RIGOR_DATASET_MISMATCH", "身份清单的 revision 与 manifest 不一致")
    if identity.repository != manifest.get("url"):
        raise BaselineError("RIGOR_DATASET_MISMATCH", "身份清单的仓库地址与 manifest 不一致")


def run_reproduction(*, manifest_path: Path, artifacts_root: Path, identity_path: Path,
                     repository_id: str | None = None, seed: int = 2026,
                     runs: int = 1000, split_preset: str = SPLIT_PRESET) -> dict:
    """校验数据、身份、切分与产物后复算评价；返回 rigor 与 verification 两部分。"""
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 2:
        raise BaselineError("RIGOR_EVALUATION_INVALID", "bootstrap 次数至少为 2")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise BaselineError("RIGOR_EVALUATION_INVALID", "bootstrap 种子必须是整数")
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        raise BaselineError("RIGOR_DATASET_UNAVAILABLE", "数据集 manifest 不存在")
    manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    dataset = load_dataset(manifest_path)
    manifest = dataset["manifest"]
    records = dataset["records"]
    _, rows, meta = dataset_rows(manifest_path)
    identity = load_identity(Path(identity_path), repository_id)
    _identity_checks(identity, manifest, manifest_sha)
    rows_by_id = {row["record"]["id"]: row for row in rows}
    if len(rows_by_id) != len(rows):
        raise BaselineError("RIGOR_DATASET_MISMATCH", "文本过滤后的记录包含重复提交")

    split_info = _split_and_verify(records, rows, split_preset)
    full_split = split_info["full_split"]
    jit_split = split_info["jit_split"]
    full_ids, jit_ids = split_info["full_ids"], split_info["jit_ids"]
    full_test_ids = set(full_ids["test"])
    jit_test_ids = set(jit_ids["test"])
    axis = full_test_ids & jit_test_ids
    if not axis:
        raise BaselineError("RIGOR_EVALUATION_INVALID", "五方法没有共同可评分的测试成员")
    forbidden = (set(full_ids["train"]) | set(full_ids["validation"])
                 | set(jit_ids["train"]) | set(jit_ids["validation"]))
    if axis & forbidden:
        raise BaselineError("RIGOR_SPLIT_INVALID",
                            "统一测试交集与训练或验证分区存在交集")
    axis_records = [record for record in records if record["id"] in axis]
    axis_ids = [record["id"] for record in axis_records]
    if not axis_ids:
        raise BaselineError("RIGOR_EVALUATION_INVALID", "统一交集为空")

    verified = verify_artifacts(Path(artifacts_root), identity, manifest, manifest_sha,
                                records, full_split, jit_split, rows_by_id, split_preset)
    schema = dataset["schema"]
    scores: dict[str, dict[str, float]] = {}
    for method in CLASSIC_METHODS:
        scores[method] = _score_classic(verified[method], axis_records, schema)
    scores[JITLINE_METHOD] = _score_jitline(verified[JITLINE_METHOD], rows_by_id, axis_ids)
    scores[SEMANTIC_METHOD] = _score_semantic(verified[SEMANTIC_METHOD], axis_records)
    for method in REQUIRED_METHODS:
        if set(scores[method]) != axis:
            raise BaselineError("RIGOR_EVALUATION_INVALID",
                                f"{method} 在统一交集上的评分覆盖不完整")
    rigor = evaluate_intersection(scores, axis_records, seed=seed, runs=runs)
    time_range = manifest["timeRange"]
    rigor["repository"] = {
        "id": identity.repository_id,
        "language": identity.language,
        "repository": identity.repository,
        "revision": manifest["revision"],
        "datasetVersion": manifest["version"],
        "window": f"{time_range['start'][:10]}–{time_range['end'][:10]}",
        "manifestSha256": manifest_sha,
        "fullTestMembers": len(full_test_ids),
        "jitlineTestMembers": len(jit_test_ids),
        "jitlineMeta": {
            "filteredRecords": len(rows),
            "missingText": meta.get("missingText"),
            "splitTest": len(jit_split["test"]),
        },
        "axisTestOnly": len(full_test_ids - axis),
        "jitlineTestOnly": len(jit_test_ids - axis),
    }
    rigor["methodsByIdentity"] = {
        method: {
            "modelId": identity.by_method()[method].model_id,
            "runId": identity.by_method()[method].run_id,
            "artifactKey": identity.by_method()[method].artifact_key,
        }
        for method in REQUIRED_METHODS
    }
    identity_bytes = Path(identity_path).read_bytes()
    verification = {
        "schema": "multilanguage-jit-rigor-verification-v1",
        "repositoryId": identity.repository_id,
        "datasetVersion": manifest["version"],
        "revision": manifest["revision"],
        "manifestSha256": manifest_sha,
        "identitySha256": hashlib.sha256(identity_bytes).hexdigest(),
        "splitPreset": split_preset,
        "fullSplit": {
            **_partition_summary(full_split),
            "memberSha256": split_info["full_policy"]["memberSha256"],
            "disjoint": True,
        },
        "jitlineSplit": {
            **_partition_summary(jit_split),
            "memberSha256": split_info["jit_policy"]["memberSha256"],
            "disjoint": True,
        },
        "intersection": {
            "members": rigor["intersection"]["members"],
            "positives": rigor["intersection"]["positives"],
            "memberSha256": rigor["intersection"]["memberSha256"],
        },
        "models": [
            {
                "method": method,
                "modelId": identity.by_method()[method].model_id,
                "runId": identity.by_method()[method].run_id,
                "artifactKey": identity.by_method()[method].artifact_key,
                "modelSha256": identity.by_method()[method].model_sha256,
            }
            for method in REQUIRED_METHODS
        ],
        "scoresCovered": {method: len(scores[method]) for method in REQUIRED_METHODS},
    }
    return {"rigor": rigor, "verification": verification}


def summary_view(rigor: dict) -> dict:
    """终端输出摘要：保留指标、区间与配对结论，避免输出本机路径。"""
    return {
        "repository": rigor.get("repository"),
        "intersection": rigor.get("intersection"),
        "methods": {
            method: {
                "metrics": value["metrics"],
                "intervals": value["intervals"],
                "timeVerdicts": {
                    name: item["verdict"]
                    for name, item in value["comparisons"]["time"].items()
                },
                "randomVerdicts": {
                    name: item["verdict"]
                    for name, item in value["comparisons"]["random"].items()
                },
            }
            for method, value in rigor.get("methods", {}).items()
        },
        "baselines": rigor.get("baselines"),
    }
