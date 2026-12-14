"""多语言统一交集评价的产物身份、版本与切分成员校验。"""
from __future__ import annotations

from pathlib import Path

from ..author_repro import jitline_package
from ..errors import BaselineError
from ..ml import semantic
from ..research.methods import (
    SEMANTIC_OFFLINE_SCHEMA,
    SEMANTIC_PACKAGE,
    SEMANTIC_PR_SCHEMA,
    semantic_classifier,
)
from ..schemas import resolve
from .rigor_identity import (
    CLASSIC_METHODS,
    JITLINE_METHOD,
    METRIC_SET,
    SEMANTIC_METHOD,
    SPLIT_PRESET,
    Identity,
    MethodIdentity,
    VerifiedModel,
    _is_hex64,
    _member_hash,
    _parse_json,
    _read_bytes,
    _read_json_file,
    _regular_file,
    _require,
    _resolve_directory,
    _verify_declared_files,
    digest_file,
)


def _verify_classic(root: Path, identity: MethodIdentity, manifest: dict, manifest_sha: str,
                    split: dict, policy: dict, preset: str) -> VerifiedModel:
    method = identity.method
    label = f"{method} 产物"
    directory = _resolve_directory(root, identity.artifact_key, label)
    artifact_manifest = _read_json_file(directory, "manifest.json", label)
    config = artifact_manifest.get("config") if isinstance(artifact_manifest, dict) else None
    _require(isinstance(config, dict), f"{label}缺少 manifest 配置")
    _require(config.get("algorithmVersion") == method, f"{label}方法身份不一致")
    _require(config.get("datasetVersion") == manifest["version"], f"{label}数据版本不一致")
    _require(config.get("schema") == manifest["schemaName"], f"{label}特征 schema 不一致")
    _require(config.get("splitPreset") == preset, f"{label}切分预设不一致")
    _require(config.get("metricSet") == METRIC_SET, f"{label}指标口径不一致")
    dataset_manifest = config.get("datasetManifest")
    _require(isinstance(dataset_manifest, dict)
             and dataset_manifest.get("sha256") == manifest_sha,
             f"{label}数据 manifest 哈希不一致")
    _require(config.get("modelSha256") == identity.model_sha256, f"{label}模型哈希与身份清单不一致")
    if config.get("splitPolicy") is not None:
        _require(config.get("splitPolicy") == policy, f"{label}切分策略与真实切分不一致")
    files = _verify_declared_files(directory, artifact_manifest.get("files"), label,
                                   required=("model.joblib",))
    core = config.get("coreFiles")
    if core is not None:
        _require(isinstance(core, dict), f"{label} coreFiles 无效")
        for name, expected in core.items():
            _require(files.get(name) is not None and artifact_manifest["files"].get(name) == expected,
                     f"{label} coreFiles 与文件摘要不一致：{name}")
    _require(artifact_manifest["files"]["model.joblib"] == identity.model_sha256,
             f"{label} model.joblib 哈希与身份清单不一致")

    release = _read_json_file(directory, "release-report.json", label)
    artifact = release.get("artifact") if isinstance(release, dict) else None
    _require(isinstance(artifact, dict), f"{label}缺少 release artifact")
    _require(artifact.get("method") == method, f"{label}发布报告方法身份不一致")
    _require(artifact.get("datasetVersion") == manifest["version"], f"{label}发布报告数据版本不一致")
    _require(artifact.get("schema") == manifest["schemaName"], f"{label}发布报告 schema 不一致")
    _require(artifact.get("metricSet") == METRIC_SET, f"{label}发布报告指标口径不一致")
    _require(artifact.get("modelSha256") == identity.model_sha256,
             f"{label}发布报告模型哈希不一致")
    _require(artifact.get("datasetSha256") == manifest["file"]["sha256"],
             f"{label}发布报告数据集哈希不一致")
    if artifact.get("artifactKey") is not None:
        _require(artifact.get("artifactKey") == identity.artifact_key,
                 f"{label}发布报告产物键不一致")
    if artifact.get("runId") is not None and artifact_manifest.get("runId") is not None:
        _require(artifact.get("runId") == artifact_manifest.get("runId"),
                 f"{label}发布报告运行标识不一致")

    split_path = _regular_file(directory, "split.json", label)
    _require(artifact.get("splitSha256") == digest_file(split_path, label),
             f"{label}切分文件摘要不一致")
    stored_split = _parse_json(_read_bytes(split_path, label), f"{label}的 split.json")
    _require(isinstance(stored_split, dict), f"{label}切分文件无效")
    _require(stored_split.get("policy") == policy, f"{label}切分策略与真实切分不一致")
    _require(stored_split.get("boundaries") == [item["epoch"] for item in policy["boundaries"]],
             f"{label}切分边界与真实切分不一致")
    partitions = stored_split.get("partitions")
    _require(isinstance(partitions, dict), f"{label}切分分区无效")
    for name in ("train", "validation", "test"):
        partition = partitions.get(name)
        _require(isinstance(partition, dict), f"{label}缺少分区：{name}")
        expected_ids = [record["id"] for record in split[name]]
        expected_positives = sum(record["label"] for record in split[name])
        _require(partition.get("ids") == expected_ids,
                 f"{label} {name} 成员与真实切分不一致")
        _require(partition.get("count") == len(expected_ids),
                 f"{label} {name} 数量与真实切分不一致")
        _require(partition.get("positiveCount") == expected_positives,
                 f"{label} {name} 正例数与真实切分不一致")

    source = _read_json_file(directory, "source.json", label)
    _require(isinstance(source, dict), f"{label} source.json 无效")
    _require(source.get("revision") == manifest["revision"], f"{label}数据 revision 不一致")
    _require(source.get("url") == manifest["url"], f"{label}数据来源地址不一致")
    _require(source.get("sha256") == manifest["file"]["sha256"], f"{label}原始 CSV 哈希不一致")

    summary = _read_json_file(directory, "summary.json", label)
    _require(isinstance(summary, dict), f"{label} summary.json 无效")
    _require(summary.get("datasetVersion") == manifest["version"], f"{label}摘要数据版本不一致")
    _require(summary.get("algorithmVersion") == method, f"{label}摘要方法身份不一致")
    _require(summary.get("modelSha256") == identity.model_sha256, f"{label}摘要模型哈希不一致")
    feature_schema = summary.get("featureSchema")
    _require(isinstance(feature_schema, dict)
             and feature_schema.get("name") == manifest["schemaName"],
             f"{label}摘要特征 schema 不一致")
    data_scale = summary.get("dataScale")
    _require(isinstance(data_scale, dict), f"{label}摘要 dataScale 无效")
    summary_partitions = data_scale.get("partitions")
    _require(isinstance(summary_partitions, dict), f"{label}摘要分区计数无效")
    for name in ("train", "validation", "test"):
        counts = summary_partitions.get(name)
        expected_positives = sum(record["label"] for record in split[name])
        _require(isinstance(counts, dict)
                 and counts.get("records") == len(split[name])
                 and counts.get("positives") == expected_positives
                 and counts.get("negatives") == len(split[name]) - expected_positives,
                 f"{label}摘要 {name} 计数与真实切分不一致")
    model_path = files["model.joblib"]
    return VerifiedModel(identity=identity, directory=directory, model_path=model_path)


def _verify_jitline(root: Path, identity: MethodIdentity, manifest: dict, manifest_sha: str,
                    jit_split: dict, rows_by_id: dict, preset: str) -> VerifiedModel:
    label = f"{identity.method} 产物"
    directory = _resolve_directory(root, identity.artifact_key, label)
    package = _read_json_file(directory, jitline_package.MANIFEST, label)
    _require(isinstance(package, dict), f"{label}清单无效")
    _require(package.get("format") == jitline_package.USER_METHOD, f"{label}包格式不受支持")
    _require(package.get("inputSchema") == jitline_package.LOCAL_SCHEMA, f"{label}输入 schema 不一致")
    dataset = package.get("dataset")
    _require(isinstance(dataset, dict), f"{label}缺少 dataset 声明")
    _require(dataset.get("split") == preset, f"{label}切分预设不一致")
    _require(dataset.get("featureSchema") == manifest["schemaName"], f"{label}特征 schema 不一致")
    files = _verify_declared_files(directory, package.get("files"), label,
                                   required=(jitline_package.WEIGHTS,))
    _require(package["files"][jitline_package.WEIGHTS] == identity.model_sha256,
             f"{label} model.joblib 哈希与身份清单不一致")

    sources = dataset.get("sources")
    _require(isinstance(sources, dict) and bool(sources), f"{label}缺少来源声明")
    expected_languages = {}
    for language in sorted({language for record in jit_split["train"]
                            if record["id"] in rows_by_id
                            for language in rows_by_id[record["id"]]["text"]["languages"]}):
        train_rows = [rows_by_id[record["id"]] for record in jit_split["train"]
                      if record["id"] in rows_by_id
                      and language in rows_by_id[record["id"]]["text"]["languages"]]
        test_rows = [rows_by_id[record["id"]] for record in jit_split["test"]
                     if record["id"] in rows_by_id
                     and language in rows_by_id[record["id"]]["text"]["languages"]]
        if sum(row["record"]["label"] for row in train_rows) < 1:
            continue
        expected_languages[language] = {
            "repository": manifest["url"],
            "revision": manifest["revision"],
            "datasetVersion": manifest["version"],
            "manifestSha256": manifest_sha,
            "csvSha256": manifest["file"]["sha256"],
            "textSha256": manifest["text"]["sha256"],
            "trainRows": len(train_rows),
            "trainPositives": sum(row["record"]["label"] for row in train_rows),
            "testRows": len(test_rows),
            "trainMemberSha256": _member_hash(row["record"]["id"] for row in train_rows),
            "testMemberSha256": _member_hash(row["record"]["id"] for row in test_rows),
        }
    _require(set(sources) == set(expected_languages),
             f"{label}来源语言与真实文本切分不一致")
    for language, expected in expected_languages.items():
        declared = sources.get(language)
        _require(isinstance(declared, dict), f"{label}来源 {language} 无效")
        for key, value in expected.items():
            _require(declared.get(key) == value,
                     f"{label}来源 {language} 的 {key} 与真实数据不一致")
    _require(package.get("languages") == sorted(expected_languages),
             f"{label}语言列表与来源声明不一致")

    evaluation = package.get("evaluation")
    _require(isinstance(evaluation, dict), f"{label}缺少分区评估")
    for name in ("train", "validation", "test"):
        item = evaluation.get(name)
        _require(isinstance(item, dict) and isinstance(item.get("counts"), dict),
                 f"{label}缺少 {name} 评估计数")
        counts = item["counts"]
        positives = sum(record["label"] for record in jit_split[name])
        _require(counts.get("records") == len(jit_split[name])
                 and counts.get("positive") == positives
                 and counts.get("negative") == len(jit_split[name]) - positives,
                 f"{label} {name} 评估计数与真实切分不一致")
    return VerifiedModel(identity=identity, directory=directory,
                         model_path=files[jitline_package.WEIGHTS])


def _public_repository(manifest: dict):
    url = manifest.get("url")
    if not isinstance(url, str) or "://" not in url:
        return None
    scheme = url.split("://", 1)[0].lower()
    return url if scheme in ("http", "https", "upload") else None


def _verify_semantic(root: Path, identity: MethodIdentity, manifest: dict, manifest_sha: str,
                     records: list[dict], full_split: dict, rows_by_id: dict,
                     preset: str) -> VerifiedModel:
    label = f"{identity.method} 产物"
    directory = _resolve_directory(root, identity.artifact_key, label)
    package = _read_json_file(directory, "package.json", label)
    _require(isinstance(package, dict), f"{label}清单无效")
    _require(package.get("format") == SEMANTIC_PACKAGE, f"{label}包格式不受支持")
    _require(package.get("classifier") == semantic_classifier(identity.method),
             f"{label}分类器身份不一致")
    _require(package.get("inputSchema") == SEMANTIC_PR_SCHEMA, f"{label}输入 schema 不一致")
    _require(package.get("featureSchema") == SEMANTIC_OFFLINE_SCHEMA,
             f"{label}离线特征 schema 不一致")
    _require(package.get("expertSchema") == manifest["schemaName"], f"{label}专家 schema 不一致")
    truncation = package.get("truncation")
    _require(isinstance(truncation, dict) and truncation.get("rule") == "diff-bound-v1",
             f"{label}文本截断规则不一致")
    encoder = package.get("encoder")
    _require(isinstance(encoder, dict), f"{label}缺少编码器身份")
    for key, value in resolve(SEMANTIC_OFFLINE_SCHEMA).semantic.items():
        _require(encoder.get(key) == value, f"{label}编码器 {key} 与 schema 声明不一致")
    _require(_is_hex64(encoder.get("weightsSha256")), f"{label}编码器权重哈希无效")
    files = _verify_declared_files(directory, package.get("files"), label,
                                   required=("model.joblib", "training-baseline.json"))
    _require(package["files"]["model.joblib"] == identity.model_sha256,
             f"{label} model.joblib 哈希与身份清单不一致")

    dataset = package.get("dataset")
    _require(isinstance(dataset, dict), f"{label}缺少 dataset 声明")
    _require(dataset.get("variant") == "user-text-dataset", f"{label}数据变体不一致")
    _require(dataset.get("split") == preset, f"{label}切分预设不一致")
    _require(dataset.get("datasetVersion") == manifest["version"], f"{label}数据版本不一致")
    _require(dataset.get("manifestSha256") == manifest_sha, f"{label}数据 manifest 哈希不一致")
    _require(dataset.get("featureSchema") == manifest["schemaName"], f"{label}特征 schema 不一致")
    package_text = dataset.get("text")
    _require(isinstance(package_text, dict), f"{label}缺少文本旁车声明")
    for key, value in manifest["text"].items():
        if key != "path":
            _require(package_text.get(key) == value, f"{label}文本声明 {key} 与数据 manifest 不一致")

    sources = dataset.get("sources")
    _require(isinstance(sources, dict) and bool(sources), f"{label}缺少来源声明")
    expected_languages = sorted({language for record in full_split["train"]
                                 if record["id"] in rows_by_id
                                 for language in rows_by_id[record["id"]]["text"]["languages"]})
    expected_sources = {}
    for language in expected_languages:
        train_rows = [rows_by_id[record["id"]] for record in full_split["train"]
                      if record["id"] in rows_by_id
                      and language in rows_by_id[record["id"]]["text"]["languages"]]
        test_rows = [rows_by_id[record["id"]] for record in full_split["test"]
                     if record["id"] in rows_by_id
                     and language in rows_by_id[record["id"]]["text"]["languages"]]
        expected_sources[language] = {
            "repository": _public_repository(manifest),
            "revision": manifest["revision"],
            "datasetVersion": manifest["version"],
            "manifestSha256": manifest_sha,
            "csvSha256": manifest["file"]["sha256"],
            "textSha256": manifest["text"]["sha256"],
            "trainRows": len(train_rows),
            "trainPositives": sum(row["record"]["label"] for row in train_rows),
            "testRows": len(test_rows),
            "trainMemberSha256": _member_hash(row["record"]["id"] for row in train_rows),
            "testMemberSha256": _member_hash(row["record"]["id"] for row in test_rows),
        }
    _require(set(sources) == set(expected_sources), f"{label}来源语言与真实文本切分不一致")
    for language, expected in expected_sources.items():
        declared = sources.get(language)
        _require(isinstance(declared, dict), f"{label}来源 {language} 无效")
        for key, value in expected.items():
            _require(declared.get(key) == value,
                     f"{label}来源 {language} 的 {key} 与真实数据不一致")
    _require(package.get("languages") == sorted(expected_sources),
             f"{label}语言列表与来源声明不一致")

    data_scale = dataset.get("dataScale")
    _require(isinstance(data_scale, dict), f"{label}缺少 dataScale")
    _require(data_scale.get("records") == len(records), f"{label}记录数与真实数据不一致")
    for partition in ("train", "validation", "test"):
        _require(data_scale.get(f"{partition}Rows") == len(full_split[partition]),
                 f"{label} {partition} 记录数与真实切分不一致")

    schemes = package.get("schemes")
    _require(isinstance(schemes, dict) and isinstance(schemes.get("fused"), dict),
             f"{label}缺少融合方案")
    expected_test_hash = _member_hash(record["id"] for record in full_split["test"])
    for name, scheme in schemes.items():
        if isinstance(scheme, dict) and scheme.get("testMemberSha256") is not None:
            _require(scheme.get("testMemberSha256") == expected_test_hash,
                     f"{label}方案 {name} 测试成员与真实切分不一致")
    _require(schemes["fused"].get("testMemberSha256") == expected_test_hash,
             f"{label}测试成员与真实切分不一致")
    evaluation = package.get("evaluation")
    _require(isinstance(evaluation, dict), f"{label}缺少分区评估")
    _require(evaluation == schemes["fused"].get("metricsByPartition"),
             f"{label}评估与融合方案不一致")
    for partition in ("train", "validation", "test"):
        item = evaluation.get(partition)
        _require(isinstance(item, dict) and isinstance(item.get("counts"), dict),
                 f"{label}缺少 {partition} 评估计数")
        counts = item["counts"]
        positives = sum(record["label"] for record in full_split[partition])
        _require(counts.get("records") == len(full_split[partition])
                 and counts.get("positive") == positives
                 and counts.get("negative") == len(full_split[partition]) - positives,
                 f"{label} {partition} 评估计数与真实切分不一致")

    embedding = dataset.get("embedding")
    _require(isinstance(embedding, dict), f"{label}缺少嵌入声明")
    cache_key = embedding.get("cacheKey")
    _require(_is_hex64(cache_key), f"{label}嵌入缓存键无效")
    _require(embedding.get("textSha256") == manifest["text"]["sha256"],
             f"{label}嵌入文本哈希不一致")
    _require(embedding.get("dim") == encoder["dim"], f"{label}嵌入维度与编码器不一致")
    _require(_is_hex64(embedding.get("embeddingsSha256")), f"{label}嵌入文件哈希无效")
    embedding_dir = _resolve_directory(root, f"embeddings/codebert/{cache_key}",
                                       f"{label}嵌入缓存")
    meta = _parse_json(_read_bytes(_regular_file(embedding_dir, "meta.json", label),
                                   f"{label}嵌入元数据"), f"{label}嵌入元数据")
    ids = _parse_json(_read_bytes(_regular_file(embedding_dir, "ids.json", label),
                                  f"{label}嵌入 ids"), f"{label}嵌入 ids")
    _require(isinstance(meta, dict), f"{label}嵌入元数据无效")
    _require(meta.get("cacheKey") == cache_key, f"{label}嵌入缓存键与元数据不一致")
    for key in ("model", "revision", "dim", "pooling", "maxLength", "weightsSha256"):
        _require(meta.get(key) == encoder.get(key), f"{label}嵌入元数据 {key} 与编码器不一致")
    _require(meta.get("textSha256") == manifest["text"]["sha256"],
             f"{label}嵌入元数据文本哈希不一致")
    _require(meta.get("rule") == manifest["text"].get("rule"),
             f"{label}嵌入元数据截断规则不一致")
    meta_dataset = meta.get("dataset")
    _require(isinstance(meta_dataset, dict), f"{label}嵌入元数据缺少数据集身份")
    for key, value in (
            ("datasetVersion", manifest["version"]),
            ("manifestSha256", manifest_sha),
            ("csvSha256", manifest["file"]["sha256"]),
            ("textSha256", manifest["text"]["sha256"])):
        _require(meta_dataset.get(key) == value,
                 f"{label}嵌入元数据数据集 {key} 不一致")
    _require(meta.get("embeddingsSha256") == embedding.get("embeddingsSha256"),
             f"{label}嵌入哈希与包声明不一致")
    embedding_path = _regular_file(embedding_dir, "embeddings.npy", label)
    _require(digest_file(embedding_path, label) == meta.get("embeddingsSha256"),
             f"{label}嵌入文件校验不匹配")
    _require(isinstance(ids, list) and len(ids) == len(set(ids))
             and meta.get("count") == len(ids),
             f"{label}嵌入 ids 与元数据不一致")
    _require(set(ids) == {record["id"] for record in records},
             f"{label}嵌入成员与可训练记录不一致")
    try:
        table, checked = semantic.load_embeddings(embedding_dir)
    except BaselineError as exc:
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{label}嵌入表无法加载：{exc}") from exc
    _require(set(table) == set(ids) and checked.get("dim") == encoder["dim"],
             f"{label}嵌入表与元数据不一致")
    return VerifiedModel(identity=identity, directory=directory,
                         model_path=files["model.joblib"], embedding_table=table)


def verify_artifacts(root: Path, identity: Identity, manifest: dict, manifest_sha: str,
                     records: list[dict], full_split: dict, jit_split: dict,
                     rows_by_id: dict, preset: str = SPLIT_PRESET) -> dict[str, VerifiedModel]:
    """在调用任何模型加载之前，校验全部五个方法的身份、版本、切分与文件摘要。"""
    from ..splits import split_records

    by_method = identity.by_method()
    verified: dict[str, VerifiedModel] = {}
    policy = split_records(records, preset)[2]
    for method in CLASSIC_METHODS:
        verified[method] = _verify_classic(root, by_method[method], manifest, manifest_sha,
                                           full_split, policy, preset)
    verified[JITLINE_METHOD] = _verify_jitline(root, by_method[JITLINE_METHOD], manifest,
                                               manifest_sha, jit_split, rows_by_id, preset)
    verified[SEMANTIC_METHOD] = _verify_semantic(root, by_method[SEMANTIC_METHOD], manifest,
                                                 manifest_sha, records, full_split,
                                                 rows_by_id, preset)
    return verified
