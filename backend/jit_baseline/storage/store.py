"""数据集登记、提交入库与只读查询的编排层。

规范来源：`change add-dataset-registry-and-commit-persistence` 的 DSR-01..07 与
CMP-01..06。这里只做编排：描述文件读写交给 `datasets.py`，事务与表结构交给
`catalog_storage.py`，纳入规则与质量统计复用 `data.parse_source`。
"""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import os
import uuid

from .. import datasets

from ..config import BACKEND
from ..data import BaselineError, parse_source, sha256
from ..schemas import resolve


def _now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def registry(root=None):
    """已登记的数据集描述文件；缺失或校验失败即为错误（DSR-06）。"""
    return datasets.load_all(root)


def register(csv_path, schema=None, dataset=None, version=None, root=None, cohort=None, provenance=None,
             extra=None):
    return datasets.register(csv_path, schema=schema, dataset=dataset, version=version, root=root,
                             cohort=cohort, provenance=provenance, extra=extra)


def _text_identity(manifest):
    text = manifest.get("text") or {}
    return (text.get("sha256"), text.get("rule")) if text.get("sha256") else None


def _matches_publication(manifest, *, digest, size, identity, text_identity):
    declared = manifest.get("file") or {}
    return (declared.get("sha256") == digest and declared.get("bytes") == size
            and (identity is None or (manifest.get("labeling") or {}).get("identity") == identity)
            and (text_identity is None or _text_identity(manifest) == text_identity))


def publish_unique(room, dataset, version, blob, *, after=None, identity=None, **kwargs):
    """把 CSV 以不可覆盖方式发布到数据集目录，再登记描述文件。

    已有版本需要匹配 CSV、观察准入身份和本次请求的文本旁车。若文本有差异，
    使用独立版本保存本次快照，保留旧版本及其已有引用。
    """
    digest = hashlib.sha256(blob).hexdigest()
    names = [version]
    if identity:
        names.append(f"{version}-{identity[:8]}")
    if f"{version}-{digest[:8]}" not in names:
        names.append(f"{version}-{digest[:8]}")
    text_identity = _text_identity(kwargs.get("extra") or {})
    if text_identity is not None:
        variant_key = sha256(repr((digest, identity, text_identity)).encode("utf-8"))[:8]
        if f"{version}-{variant_key}" not in names:
            names.append(f"{version}-{variant_key}")
    expected = dict(digest=digest, size=len(blob), identity=identity, text_identity=text_identity)
    last = None
    for name in names:
        path = Path(room) / f"{name}.csv"
        manifest_path = Path(room) / f"{name}.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if manifest_path.exists():
                existing = datasets.load_manifest(manifest_path)
                if not _matches_publication(existing, **expected):
                    last = f"同名描述文件的采集身份不同：{name}"
                    continue
            if not path.exists():
                temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
                try:
                    temporary.write_bytes(blob)
                    try:
                        os.link(temporary, path)
                    except FileExistsError:
                        pass
                finally:
                    temporary.unlink(missing_ok=True)
            if path.read_bytes() != blob:
                last = f"已有 CSV 内容不同：{name}"
                continue
            try:
                registered = register(path, dataset=dataset, version=name, **kwargs)
            except BaselineError as exc:
                if exc.code != "DATASET_EXISTS" or not manifest_path.exists():
                    raise
                existing = datasets.load_manifest(manifest_path)
                if not _matches_publication(existing, **expected):
                    last = f"同名描述文件的采集身份不同：{name}"
                    continue
                # CSV、观察与文本均一致，可幂等复用。
                entry = {"dataset": dataset, "version": name,
                         "path": datasets.manifest_relative(manifest_path),
                         "csvPath": datasets.manifest_relative(path),
                         "sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                         "created": False}
                if after is not None:
                    try:
                        after(entry, path)
                    except BaselineError as import_exc:
                        if import_exc.code != "DATASET_EXISTS":
                            raise
                return entry
            registered["csvPath"] = datasets.manifest_relative(path)
            if after is not None:
                after(registered, path)
            return registered
        except BaselineError as exc:
            if exc.code != "DATASET_EXISTS":
                raise
            last = exc
        except OSError as exc:
            raise BaselineError("DATASET_UNAVAILABLE", "采集结果写入失败，请检查存储权限") from exc
    if isinstance(last, BaselineError):
        raise last
    raise BaselineError("DATASET_EXISTS", last or "采集版本已存在")


def dataset_references(storage, version):
    """被分析、模型或导入过程引用的数据集版本不可清理。"""
    references = []
    with storage.connection() as db:
        if db.execute('SELECT 1 FROM repository_sync WHERE dataset_version=? LIMIT 1', (version,)).fetchone():
            references.append('analysis')
        if db.execute('SELECT 1 FROM dataset_build_task WHERE dataset_version=? LIMIT 1',
                      (version,)).fetchone():
            references.append('dataset-build')
        if db.execute("SELECT 1 FROM model_version WHERE json_extract(payload_json, '$.datasetVersion')=? "
                      'LIMIT 1', (version,)).fetchone():
            references.append('model')
        if db.execute("SELECT 1 FROM model_version WHERE json_extract(payload_json, "
                      "'$.artifactDatasetVersion')=? LIMIT 1", (version,)).fetchone():
            if 'model' not in references:
                references.append('model')
    return references


def prunable_datasets(storage, registered, keep=10):
    """列出超出保留数量且无引用的 PR 数据集版本；分支数据集不参与。"""
    keep = max(0, int(keep))
    with storage.connection() as db:
        rows = db.execute('SELECT dataset_version,dataset_name,usage,created_at FROM dataset_record '
                          'ORDER BY created_at DESC, dataset_version DESC').fetchall()
    grouped = {}
    for row in rows:
        if row['usage'] != 'pr':
            continue
        grouped.setdefault(row['dataset_name'], []).append(row)
    result = []
    for name, items in grouped.items():
        for index, row in enumerate(items):
            if index < keep:
                continue
            references = dataset_references(storage, row['dataset_version'])
            if references:
                continue
            manifest = registered.get(row['dataset_version'])
            if manifest is None:
                continue
            result.append({'dataset': name, 'version': row['dataset_version'],
                           'createdAt': row['created_at'], 'references': references,
                           'manifest': manifest})
    return result


def delete_dataset_version(storage, manifest):
    """两阶段删除数据集：先移除登记与提交记录，再删除描述、CSV 与旁注文件。"""
    version = manifest['version']
    files = []
    declared = manifest.get('manifestPath')
    if declared:
        path = Path(declared)
        files.append(path if path.is_absolute() else BACKEND / path)
    for entry in (manifest.get('file'), manifest.get('text'), manifest.get('labelEvidenceFile'),
                  manifest.get('labelStatusFile'), manifest.get('defectTypesFile')):
        if isinstance(entry, dict) and entry.get('path'):
            path = Path(entry['path'])
            files.append(path if path.is_absolute() else BACKEND / path)
    tables = ('commit_label_evidence', 'feature_record', 'modified_entity',
              'commit_record', 'import_run', 'dataset_record')
    with storage.connection(write=True) as db:
        for table in tables:
            db.execute(f'DELETE FROM {table} WHERE dataset_version=?', (version,))
    errors = []
    for path in files:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            errors.append({'path': path.name, 'message': str(exc)})
    return {'version': version, 'deleted': not errors, 'fileErrors': errors}


def dataset_list(registered):
    """按数据集名分组，返回名称、版本与来源摘要（DSR-07）。"""
    grouped = {}
    for manifest in registered.values():
        grouped.setdefault(manifest["dataset"], []).append({
            "version": manifest["version"], "schema": manifest["schemaName"],
            "timeRange": manifest["timeRange"], "quality": manifest["quality"],
            "file": manifest["file"], "manifestPath": manifest.get("manifestPath"),
            "source": _source(manifest), "labelRule": _label_rule(manifest),
            "labelMaturity": _label_maturity(manifest),
            "label": manifest.get("label") or (manifest.get("collection") or {}).get("label") or {}, "szz": (manifest.get("collection") or {}).get("szz") or {},
            "labelObservations": _observations(manifest),
            "usage": manifest.get("usage", "branch"), "sourceSyncId": manifest.get("sourceSyncId"),
            "limitations": _limitations(manifest)})
    return [{"dataset": name, "versions": sorted(versions, key=lambda item: item["version"])}
            for name, versions in sorted(grouped.items())]


def version_view(registered, name):
    """某个数据集的版本列表；未知数据集返回 None（不空成功）。"""
    matches = [manifest for manifest in registered.values() if manifest["dataset"] == name]
    if not matches:
        return None
    return {"dataset": name,
            "versions": [{"version": manifest["version"], "schema": manifest["schemaName"],
                          "timeRange": manifest["timeRange"], "quality": manifest["quality"],
                          "file": manifest["file"], "manifestPath": manifest.get("manifestPath"),
                          "source": _source(manifest), "labelRule": _label_rule(manifest),
                          "labelMaturity": _label_maturity(manifest),
                          "label": manifest.get("label") or (manifest.get("collection") or {}).get("label") or {}, "szz": (manifest.get("collection") or {}).get("szz") or {},
                          "labelObservations": _observations(manifest),
                          "usage": manifest.get("usage", "branch"), "sourceSyncId": manifest.get("sourceSyncId"),
                          "limitations": _limitations(manifest)}
                         for manifest in sorted(matches, key=lambda item: item["version"])]}


def _observations(manifest):
    """标签观察窗口与成熟准入事实；旧版本缺少观察声明时明确标为未知。"""
    collection = manifest.get("collection") or {}
    label = collection.get("label") or {}
    szz = collection.get("szz") or {}
    labeling = manifest.get("labeling") or {}
    observed = labeling.get("observedThrough") or label.get("observedThrough") or szz.get("observedThrough")
    facts = {
        "rule": labeling.get("labelRule") or label.get("rule") or szz.get("rule"),
        "version": label.get("version") or szz.get("version"),
        "protocol": labeling.get("protocol") or "legacy-unobserved-v1",
        "observedThrough": observed,
        "observedThroughIso": (labeling.get("observedThroughIso")
                               or (datetime.fromtimestamp(observed, timezone.utc)
                                   .isoformat(timespec="seconds") if isinstance(observed, (int, float))
                                   else None)),
        "maturityDays": labeling.get("maturityDays") or label.get("maturityDays") or szz.get("maturityDays"),
        "binarizationRule": label.get("binarizationRule") or szz.get("binarizationRule"),
        "truncated": bool(szz.get("truncated") or label.get("truncated")
                          or not (labeling.get("coverage") or {}).get("complete", True)),
        "sampleWindow": labeling.get("sampleWindow") or collection.get("window"),
        "observationWindow": labeling.get("observationWindow"),
        "revision": labeling.get("revision") or manifest.get("revision"),
        "historyStatus": labeling.get("historyStatus"),
        "counts": labeling.get("counts"),
        "identity": labeling.get("identity"),
        "statusRule": (labeling.get("statusFile") or {}).get("rule"),
    }
    return facts if any(value not in (None, False) for value in facts.values()) else None


def _source(manifest):
    collection = manifest.get("collection") or {}
    repository = collection.get("repository") or {}
    return {
        "publisher": manifest.get("publisher"),
        "url": manifest.get("url"),
        "revision": manifest.get("revision"),
        "citation": manifest.get("citation"),
        "branch": repository.get("resolvedBranch") or repository.get("branch"),
        "head": repository.get("head"),
        "window": collection.get("window"),
    }


def _label_rule(manifest):
    declared = manifest.get("label") or {}
    if declared.get("rule"):
        return declared["rule"]
    collection = manifest.get("collection") or {}
    return (collection.get("szz") or {}).get("rule") or manifest.get("labelRule")


def _label_maturity(manifest):
    declared = manifest.get("label") or {}
    collection = manifest.get("collection") or {}
    label = collection.get("label") or {}
    counts = declared.get("statusCounts") or label.get("statusCounts")
    if not isinstance(counts, dict):
        return {
            "available": False,
            "reason": "成熟状态未记录",
            "statusCounts": None,
            "observedThroughEpoch": None,
            "maturityDays": None,
            "rule": _label_rule(manifest),
        }
    return {
        "available": True,
        "reason": None,
        "statusCounts": counts,
        "observedThroughEpoch": declared.get("observedThrough") or label.get("observedThrough"),
        "maturityDays": declared.get("maturityDays") or label.get("maturityDays"),
        "rule": declared.get("version") or label.get("version") or _label_rule(manifest),
    }


def _limitations(manifest):
    declared = manifest.get("label") or {}
    collection = manifest.get("collection") or {}
    return list(declared.get("limitations") or collection.get("limitations") or [])


def import_dataset(csv_path, manifest_path, storage, *, progress=None):
    """读描述文件与原始 CSV，单事务导入提交级数据（CMP-01..CMP-06）。

    `csv_path` 省略时按描述文件的 `file.path` 定位（绝对路径直接使用，相对路径相对 `backend/`）。
    """
    manifest = datasets.load_manifest(manifest_path)
    if csv_path is None:
        declared = Path(manifest["file"]["path"])
        csv_path = declared if declared.is_absolute() else BACKEND / declared
    csv_path = Path(csv_path)
    started = _now()
    try:
        try:
            blob = csv_path.read_bytes()
        except OSError as exc:
            raise BaselineError("DATASET_UNAVAILABLE", f"原始 CSV 不可用：{csv_path.name}") from exc
        if sha256(blob) != manifest["file"]["sha256"]:
            raise BaselineError("DATASET_INVALID", f"原始 CSV 校验值与描述文件不一致：{csv_path.name}")
        schema = resolve(manifest["schemaName"])
        records, quality = parse_source(blob, schema, manifest["cohort"])
        if quality != manifest["quality"]:
            raise BaselineError("DATASET_INVALID", "按描述文件规则重算的质量统计与描述不一致")
        in_model = set(schema.in_model_names())
        for record in records:
            if set(record["metrics"]) != in_model:
                raise BaselineError("DATASET_INVALID",
                                    f"提交 {record['id']} 的特征字段与 schema 声明不一致")
        if progress:
            return storage.import_dataset(manifest, records, progress=progress)
        return storage.import_dataset(manifest, records)
    except BaselineError as exc:
        storage.record_import_failure(manifest["version"], exc.code, started)
        raise


def feature_means(storage, version, fields):
    """特征归因基线（PEX-02）：按数据集版本取字段均值，缺失字段不补零。"""
    return storage.feature_means(version, fields)


def commit_view(storage, version, commit_id):
    """按数据集版本与提交标识查询；版本或提交未知返回 None（CMP-05）。"""
    record = storage.commit(version, commit_id)
    if record is None:
        return None
    return record
