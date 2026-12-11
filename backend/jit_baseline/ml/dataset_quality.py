"""数据质量报告 dataset-quality-v1：按需计算、只读、按清单 SHA-256 缓存。

报告只读取描述文件、原始 CSV 与受哈希保护的旁车。它不重新运行 SZZ、不训练、
不修改任何数据版本；准确性维度只给标签可信度风险信号，不推断真实错标率。
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from ..config import BACKEND
from ..data import sha256
from ..errors import BaselineError
from ..schemas import KAMEI_2013_SCHEMA
from . import datasets, quality_checks

REPORT_ID = "dataset-quality-v1"
CACHE_ENTRIES = 16
MAX_EPOCH = 253402300800
HEX40 = re.compile(r"[0-9a-f]{40}")
DIGITS = re.compile(r"\d+")


class _ReportCache:
    def __init__(self, size=CACHE_ENTRIES):
        self.size = size
        self._items = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def set(self, key, value):
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.size:
                self._items.popitem(last=False)

    def clear(self):
        with self._lock:
            self._items.clear()


_CACHE = _ReportCache()


def clear_cache():
    """测试与诊断使用；生产请求不调用。"""
    _CACHE.clear()


def _resolve_path(value):
    path = Path(value)
    return path if path.is_absolute() else BACKEND / path


def _manifest_sha(manifest):
    declared = manifest.get("manifestPath")
    if not isinstance(declared, str) or not declared:
        raise BaselineError("DATASET_UNAVAILABLE", "描述文件路径未记录")
    path = _resolve_path(declared)
    try:
        blob = path.read_bytes()
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", "描述文件不可读") from exc
    return sha256(blob)


def _verified_jsonl(entry):
    """读取并校验旁车；返回 (entries, error)。"""
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
        return None, "缺少旁车路径"
    path = _resolve_path(entry["path"])
    try:
        blob = path.read_bytes()
    except OSError:
        return None, "旁车文件不可读"
    if entry.get("sha256") and sha256(blob) != entry["sha256"]:
        return None, "旁车校验值与描述文件不一致"
    entries = []
    try:
        for line in blob.decode("utf-8").splitlines():
            if line.strip():
                entries.append(json.loads(line))
    except (UnicodeDecodeError, ValueError):
        return None, "旁车包含无法解析的行"
    if isinstance(entry.get("records"), int) and len(entries) != entry["records"]:
        return None, "旁车记录数与描述文件不一致"
    return entries, None


def _iso(epoch):
    try:
        return datetime.fromtimestamp(epoch, timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return None


def _header(manifest):
    kamei = manifest.get("schemaName") == KAMEI_2013_SCHEMA
    fields = [field for field in manifest.get("fields") or []
              if field.get("inModel") is not False and field.get("source")]
    return {
        "kamei": kamei,
        "fields": fields,
        "idColumn": "transactionid" if kamei else "commit_id",
        "dateColumn": "commitdate" if kamei else "author_date",
        "labelColumn": "bug" if kamei else "bugcount",
    }


def _parse_epoch(header, raw):
    text = (raw.get(header["dateColumn"]) or "").strip()
    if not text:
        return None
    if header["kamei"]:
        try:
            moment = datetime.strptime(text, "%Y/%m/%d %H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        try:
            return int(moment.timestamp())
        except (OverflowError, OSError, ValueError):
            return None
    if not DIGITS.fullmatch(text):
        return None
    epoch = int(text)
    return epoch if 0 <= epoch < MAX_EPOCH else None


def _parse_label(header, raw):
    text = (raw.get(header["labelColumn"]) or "").strip()
    if header["kamei"]:
        return int(text) if text in ("0", "1") else None
    if not text:
        return None
    if not DIGITS.fullmatch(text):
        return None
    return int(int(text) > 0)


def _read_rows(manifest):
    """容错读取原始 CSV；不因重复、负数或缺失中止整份报告。"""
    file = manifest.get("file") or {}
    if not isinstance(file.get("path"), str):
        raise BaselineError("DATASET_INVALID", "描述文件缺少 CSV 路径")
    path = _resolve_path(file["path"])
    try:
        blob = path.read_bytes()
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", "原始 CSV 不可读") from exc
    header = _header(manifest)
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BaselineError("DATASET_INVALID", "原始 CSV 编码无效") from exc
    reader = csv.DictReader(io.StringIO(text), strict=False)
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise BaselineError("DATASET_INVALID", "原始 CSV 表头无效")
    required = {header["idColumn"], header["dateColumn"], header["labelColumn"]}
    required |= {field["source"] for field in header["fields"]}
    missing_columns = sorted(required - set(reader.fieldnames))
    if missing_columns:
        raise BaselineError(
            "DATASET_INVALID", "原始 CSV 缺少字段：" + "、".join(missing_columns))
    blank_policy = {field["name"]: field.get("blank") or "exclude"
                    for field in header["fields"]}
    rows, parse_error = [], None
    try:
        for line, raw in enumerate(reader, start=2):
            row = {"line": line, "id": None, "epoch": None, "time": None, "label": None,
                   "metrics": {}, "missing": set()}
            identity = (raw.get(header["idColumn"]) or "").strip()
            if header["kamei"]:
                if DIGITS.fullmatch(identity):
                    row["id"] = sha256(f"kamei-2013:{identity}".encode())[:40]
            elif identity:
                row["id"] = identity
            row["epoch"] = _parse_epoch(header, raw)
            row["time"] = _iso(row["epoch"]) if row["epoch"] is not None else None
            row["label"] = _parse_label(header, raw)
            for field in header["fields"]:
                name, source = field["name"], field["source"]
                cell = (raw.get(source) or "").strip()
                if cell == "":
                    if blank_policy.get(name) == "zero":
                        row["metrics"][name] = 0.0
                    else:
                        row["missing"].add(name)
                        row["metrics"][name] = None
                    continue
                try:
                    value = float(cell)
                except ValueError:
                    row["missing"].add(name)
                    row["metrics"][name] = None
                    continue
                if not math.isfinite(value):
                    row["missing"].add(name)
                    row["metrics"][name] = None
                    continue
                row["metrics"][name] = value
            rows.append(row)
    except csv.Error as exc:
        parse_error = "原始 CSV 在中途无法继续解析"
        raise BaselineError("DATASET_INVALID", parse_error) from exc
    return rows, parse_error


def _status_entries(manifest):
    labeling = manifest.get("labeling")
    if not isinstance(labeling, dict):
        return None, None
    entry = manifest.get("labelStatusFile") or labeling.get("statusFile")
    if not isinstance(entry, dict):
        return None, "观察声明缺少逐提交状态文件"
    entries, error = _verified_jsonl(entry)
    if entries is None:
        return None, error
    return entries, None


def _included_ids(manifest, rows, status_entries):
    if status_entries is not None:
        return {entry.get("id") for entry in status_entries if entry.get("id")}
    header = _header(manifest)
    cohort = manifest.get("cohort") or {}
    start = cohort.get("startEpochInclusive", 0)
    end = cohort.get("endEpochExclusive", MAX_EPOCH)
    min_added = cohort.get("addedLinesGreaterThan")
    max_churn = cohort.get("maxChurnInclusive")
    max_files = cohort.get("maxFilesInclusive")
    names = [field["name"] for field in header["fields"]]
    included = set()
    for row in rows:
        if not row.get("id") or row.get("epoch") is None:
            continue
        if not (start <= row["epoch"] < end):
            continue
        metrics = row.get("metrics") or {}
        if row.get("missing"):
            continue
        if any(metrics.get(name) is None for name in names):
            continue
        la, ld, nf = metrics.get("la"), metrics.get("ld"), metrics.get("nf")
        if la is None or ld is None or nf is None:
            continue
        if min_added is not None and la <= min_added:
            continue
        if max_churn is not None and la + ld > max_churn:
            continue
        if max_files is not None and nf > max_files:
            continue
        included.add(row["id"])
    return included


def _truncation(manifest, status_entries):
    labeling = manifest.get("labeling") or {}
    collection = manifest.get("collection") or {}
    szz = collection.get("szz") if isinstance(collection, dict) else None
    if not labeling and not szz:
        return {"recorded": False, "reason": "该版本未记录观察覆盖状态"}
    coverage = labeling.get("coverage") or {}
    counts = labeling.get("counts") or {}
    flag = bool(coverage.get("truncated")) or bool((szz or {}).get("truncated"))
    flag = flag or bool((szz or {}).get("budgetHits"))
    flag = flag or labeling.get("historyStatus") in ("partial", "unknown", "shallow")
    flag = flag or coverage.get("complete") is False
    unresolved = coverage.get("unresolvedRanges")
    if unresolved is None:
        unresolved = (szz or {}).get("unresolvedRanges")
    if unresolved is None:
        unresolved = (szz or {}).get("unresolved", {}).get("outsideWindow") if isinstance(szz, dict) else None
    unresolved = int(unresolved or 0)
    records = counts.get("originalRecords")
    if not isinstance(records, int) or records < 0:
        records = len(status_entries or [])
    if records <= 0:
        records = int((manifest.get("quality") or {}).get("includedRows") or 0)
    reasons = []
    if coverage.get("truncated") is True:
        reasons.append("证据在预算内被截断")
    if (szz or {}).get("truncated") is True:
        reasons.append("SZZ 统计标记截断")
    if labeling.get("historyStatus") not in (None, "complete"):
        reasons.append(f"历史状态为 {labeling.get('historyStatus')}")
    if coverage.get("complete") is False and not reasons:
        reasons.append("观察覆盖不完整")
    if unresolved:
        reasons.append(f"{unresolved} 个未解析区间")
    return {"recorded": True, "flag": flag, "unresolved": unresolved,
            "records": records, "reasons": reasons}


def _source_manifest(manifest, registry):
    curation = manifest.get("curation") or {}
    version = curation.get("sourceVersion")
    if isinstance(version, str) and version in registry:
        return registry[version]
    return None


def _text_info(manifest, registry):
    meta = manifest.get("text")
    evidence_source = "manifest"
    if not isinstance(meta, dict):
        source = _source_manifest(manifest, registry)
        meta = (source or {}).get("text")
        evidence_source = "curation-source"
    if not isinstance(meta, dict):
        return None
    entry = {"path": meta.get("path"), "sha256": meta.get("sha256"),
             "records": meta.get("records")}
    entries, error = _verified_jsonl(entry)
    if entries is None:
        return {"meta": meta, "verified": False, "reason": error,
                "ids": None, "truncated_ids": None, "source": evidence_source}
    ids = {item.get("id") or item.get("commit_id") for item in entries
           if isinstance(item.get("id") or item.get("commit_id"), str)}
    truncated = {item.get("id") or item.get("commit_id") for item in entries
                 if (item.get("id") or item.get("commit_id")) and item.get("truncated") is True}
    return {"meta": meta, "verified": True, "reason": None,
            "ids": ids, "truncated_ids": truncated, "source": evidence_source}


def _evidence_info(manifest, registry, included_ids):
    collection = manifest.get("collection")
    evidence_source = "manifest"
    if not isinstance(collection, dict):
        source = _source_manifest(manifest, registry)
        collection = (source or {}).get("collection")
        evidence_source = "curation-source"
    if not isinstance(collection, dict):
        return None
    entry = manifest.get("labelEvidenceFile") or collection.get("labelEvidenceFile")
    pairs, error = (None, None)
    if isinstance(entry, dict):
        pairs, error = _verified_jsonl(entry)
    inline = collection.get("labelEvidence")
    note = None
    if pairs is None and isinstance(inline, list):
        pairs = inline
        if error:
            note = f"证据旁车不可用（{error}），使用清单内联证据"
    if pairs is None:
        pairs = []
    pairs = [pair for pair in pairs if isinstance(pair, dict)]
    if manifest.get("curation"):
        pairs = [pair for pair in pairs if pair.get("introducedCommit") in included_ids]
    szz = collection.get("szz") if isinstance(collection.get("szz"), dict) else {}
    signals = szz.get("fixSignals")
    if not isinstance(signals, dict):
        signals = None
    if evidence_source == "curation-source" or not signals:
        derived = {}
        seen = {}
        for pair in pairs:
            fix = pair.get("fixCommit")
            if fix and fix not in seen:
                seen[fix] = pair.get("fixSource") or "keyword"
        for source in seen.values():
            derived[source] = derived.get(source, 0) + 1
        signals = derived
    fix_commits = {pair.get("fixCommit") for pair in pairs if pair.get("fixCommit")}
    for signal in collection.get("fixSignals") or []:
        if isinstance(signal, dict) and signal.get("fixCommit"):
            fix_commits.add(signal["fixCommit"])
    expected_fix_count = szz.get("fixCommits")
    incomplete_fix_set = szz.get("truncated") is True or (
        type(expected_fix_count) is int and len(fix_commits) < expected_fix_count
    )
    return {"pairs": pairs, "fix_commits": fix_commits, "fix_signals": signals or {},
            "fix_set_reason": "SZZ 修复明细不完整，无法比较" if incomplete_fix_set else None,
            "source": evidence_source, "reason": None, "note": note}


def _defect_summary(manifest, registry):
    for candidate in (manifest.get("defectTypes"),
                      (manifest.get("collection") or {}).get("defectTypes"),
                      ((manifest.get("collection") or {}).get("szz") or {}).get("defectTypes")):
        if isinstance(candidate, dict):
            return candidate
    source = _source_manifest(manifest, registry)
    if source is not None:
        for candidate in (source.get("defectTypes"),
                          (source.get("collection") or {}).get("defectTypes"),
                          ((source.get("collection") or {}).get("szz") or {}).get("defectTypes")):
            if isinstance(candidate, dict):
                return candidate
    return None


def _defect_examples(manifest, registry):
    entry = manifest.get("defectTypesFile")
    if not isinstance(entry, dict):
        entry = (manifest.get("collection") or {}).get("defectTypesFile")
    if not isinstance(entry, dict):
        source = _source_manifest(manifest, registry)
        if source is not None:
            entry = source.get("defectTypesFile")
            if not isinstance(entry, dict):
                entry = (source.get("collection") or {}).get("defectTypesFile")
    if not isinstance(entry, dict):
        return []
    records, _error = _verified_jsonl(entry)
    if records is None:
        return []
    examples = []
    for record in records:
        if record.get("primary") != "unclassified":
            continue
        identity = record.get("fixCommit")
        if isinstance(identity, str):
            examples.append({"commitId": identity, "detail": "未分类"})
        if len(examples) >= quality_checks.MAX_EXAMPLES:
            break
    return examples


def _cutoff_epoch(manifest):
    labeling = manifest.get("labeling") or {}
    sample = labeling.get("sampleWindow") or {}
    collection = manifest.get("collection") or {}
    window = collection.get("window") or {}
    for value in (sample.get("endEpoch"), window.get("endEpoch")):
        if isinstance(value, int) and not isinstance(value, bool) and 0 < value < MAX_EPOCH:
            return value
    return None


def _first_commit_epoch(manifest, registry):
    candidates = [manifest]
    source = _source_manifest(manifest, registry)
    if source is not None:
        candidates.append(source)
    for item in candidates:
        repository = (item.get("collection") or {}).get("repository") or {}
        value = repository.get("firstCommitEpoch")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _source_kind(manifest):
    if manifest.get("curation"):
        return "curated"
    if manifest.get("benchmark") or manifest.get("schemaName") == KAMEI_2013_SCHEMA:
        return "publisher"
    if manifest.get("usage") == "import":
        return "import"
    collection = manifest.get("collection") or {}
    if collection.get("kind") == "git-repository":
        return "repository"
    return "registered"


def _limitations(checks, parse_error, evidence, text):
    result = []
    if parse_error:
        result.append(parse_error)
    for check in checks:
        if check["status"] == quality_checks.NOT_RECORDED and check.get("note"):
            result.append(f"{check['title']}：{check['note']}")
    if evidence and evidence.get("note"):
        result.append(evidence["note"])
    if text and not text.get("verified") and text.get("reason"):
        result.append(f"文本旁车：{text['reason']}")
    seen, unique = set(), []
    for item in result:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _build_report(manifest, manifest_sha, version, registry):
    rows, parse_error = _read_rows(manifest)
    status_entries, status_reason = _status_entries(manifest)
    included_ids = _included_ids(manifest, rows, status_entries)
    evidence = _evidence_info(manifest, registry, included_ids)
    text = _text_info(manifest, registry)
    defect = _defect_summary(manifest, registry)
    defect_examples = _defect_examples(manifest, registry)
    header = _header(manifest)
    if status_entries is None:
        if manifest.get("benchmark") or manifest.get("schemaName") == KAMEI_2013_SCHEMA:
            status_reason = status_reason or "发布者标签没有观察成熟状态"
        else:
            status_reason = status_reason or "该版本未记录逐提交标签状态"
    ctx = {
        "version": version,
        "manifest": manifest,
        "rows": rows,
        "fields": header["fields"],
        "included_ids": included_ids,
        "status_entries": status_entries,
        "status_reason": status_reason,
        "truncation": _truncation(manifest, status_entries),
        "text": text,
        "evidence": evidence,
        "defect_summary": defect,
        "defect_examples": defect_examples,
        "cutoff_epoch": _cutoff_epoch(manifest),
        "first_commit_epoch": _first_commit_epoch(manifest, registry),
    }
    checks = quality_checks.build_checks(ctx)
    dimensions = quality_checks.dimensions(checks)
    source = {
        "kind": _source_kind(manifest),
        "schemaName": manifest.get("schemaName"),
        "rawRows": len(rows),
        "includedRows": len(included_ids),
        "evaluatedRows": len(rows),
        "parseErrors": int(bool(parse_error)),
        "evidenceSource": (evidence or {}).get("source") if evidence else None,
        "curationSourceVersion": (manifest.get("curation") or {}).get("sourceVersion"),
    }
    return {
        "reportId": REPORT_ID,
        "datasetVersion": version,
        "manifestSha256": manifest_sha,
        "generatedAt": datetime.now(timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z"),
        "schemaName": manifest.get("schemaName"),
        "source": source,
        "dimensions": dimensions,
        "checks": checks,
        "limitations": _limitations(checks, parse_error, evidence, text),
    }


def report_for_version(version, root=None, compare_to=None):
    """生成或复用数据版本的质量报告；只在请求时读取文件。"""
    registry = datasets.load_all(root)
    manifest = registry.get(version)
    if manifest is None:
        raise BaselineError("NOT_FOUND", "数据集版本未登记")
    manifest_sha = _manifest_sha(manifest)
    compare_manifest, compare_sha = None, None
    if compare_to is not None:
        if compare_to == version:
            raise BaselineError("INPUT_INVALID", "不能把数据版本与自身对比")
        compare_manifest = registry.get(compare_to)
        if compare_manifest is None:
            raise BaselineError("NOT_FOUND", "对比的数据集版本未登记")
        compare_sha = _manifest_sha(compare_manifest)
    key = (manifest_sha, compare_sha or "")
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    report = _build_report(manifest, manifest_sha, version, registry)
    if compare_manifest is not None:
        source = _build_report(compare_manifest, compare_sha, compare_to, registry)
        report["comparison"] = quality_checks.compare_reports(report, source)
    _CACHE.set(key, report)
    return report
