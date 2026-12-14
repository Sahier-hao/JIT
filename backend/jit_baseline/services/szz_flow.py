"""Read-only projection of SZZ label runs for an accessible dataset version.

The endpoint never re-runs SZZ. It reads the frozen collection metadata and the
verified evidence sidecar, then presents the recorded steps, gaps and evidence.
Missing metadata is reported as a gap instead of being inferred.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..config import BACKEND
from ..data import sha256
from ..errors import BaselineError
from ..ml import defect_types as defect_type_rules

SZZ_FULL = "szz-full-v1"
SZZ_LINE = "szz-line-v1"
SZZ_SIMPLE = "szz-simple-v1"
SZZ_RULES = {SZZ_FULL: "full", SZZ_LINE: "line", SZZ_SIMPLE: "simple"}
MAX_EVIDENCE_LIMIT = 50
DEFAULT_EVIDENCE_LIMIT = 10
MAX_SIGNALS = 12
MAX_DEFECT_TYPE_LIMIT = 50
DEFAULT_DEFECT_TYPE_LIMIT = 20

METHODS = [
    {
        "mode": "full",
        "rule": SZZ_FULL,
        "title": "完整 SZZ",
        "summary": "issue/PR 关联优先、关键词兜底，按删除/修改行回溯引入提交，并过滤文档、测试、空白与元数据噪声。",
        "steps": [
            "固定 revision 和观察窗",
            "沿第一父链枚举提交",
            "issue/PR 关联优先，关键词兜底",
            "删除/修改行 git blame 回溯",
            "过滤文档、测试、空白、元数据与回滚",
            "聚合并写入逐行证据",
            "记录观察窗、成熟度与覆盖",
        ],
        "differences": [
            "唯一使用 issue/PR 元数据快照的方法。",
            "保留行级区间，同时过滤纯空白与元数据行。",
            "预算或范围截断会标记为不完整证据。",
        ],
    },
    {
        "mode": "line",
        "rule": SZZ_LINE,
        "title": "行级 SZZ",
        "summary": "只用修复关键词识别修复提交，按删除/修改行回溯引入提交；不查询 issue/PR，也不过滤空白与元数据。",
        "steps": [
            "固定 revision 和观察窗",
            "沿第一父链枚举提交",
            "修复关键词识别",
            "删除/修改行 git blame 回溯",
            "过滤文档与测试路径",
            "聚合并写入逐行证据",
            "记录观察窗与覆盖",
        ],
        "differences": [
            "不查询 issue/PR，缺少元数据确认。",
            "不把纯空白或元数据行单独排除。",
            "仍保留行级区间，可与完整 SZZ 对照。",
        ],
    },
    {
        "mode": "simple",
        "rule": SZZ_SIMPLE,
        "title": "简化 SZZ",
        "summary": "兼容的文件级规则：关键词识别修复提交，把文件最后一次修改的提交标为正例，不解析行号。",
        "steps": [
            "固定 revision 和观察窗",
            "沿第一父链枚举提交",
            "修复关键词识别",
            "文件最后修改回溯",
            "窗口内引入提交标为正例",
            "写入标签状态（无行级证据）",
        ],
        "differences": [
            "没有行号与行区间，不能定位到具体代码行。",
            "不查询 issue/PR，也不读取补丁内容。",
            "只适合兼容旧数据，不能与行级方法逐行对照。",
        ],
    },
]


def _mode(rule: str | None) -> str | None:
    return SZZ_RULES.get(rule or "")


def _int(value, default=0):
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _list(value):
    return value if isinstance(value, list) else []


def _dict(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value if isinstance(value, str) and value else None


def _read_evidence(manifest):
    """Return (evidence, source, gaps) without exposing local paths.

    A declared sidecar is verified before use. Inline evidence is only a
    fallback for older manifests that do not declare a file.
    """
    gaps = []
    collection = _dict(manifest.get("collection"))
    entry = manifest.get("labelEvidenceFile") or collection.get("labelEvidenceFile")
    if isinstance(entry, dict) and entry.get("path"):
        path = Path(entry["path"])
        path = path if path.is_absolute() else BACKEND / path
        try:
            blob = path.read_bytes()
        except OSError:
            gaps.append({
                "code": "evidence-file-missing",
                "label": "标签证据文件不可读",
                "count": None,
                "message": "数据版本声明了标签证据文件，但当前文件不可读；没有用推断补齐。",
            })
            return [], None, gaps
        expected = entry.get("sha256")
        if isinstance(expected, str) and sha256(blob) != expected:
            gaps.append({
                "code": "evidence-integrity",
                "label": "标签证据校验不匹配",
                "count": None,
                "message": "标签证据文件的校验值与清单不一致，未展示其中的证据。",
            })
            return [], None, gaps
        evidence = []
        try:
            text = blob.decode("utf-8-sig")
            if text.lstrip().startswith("["):
                parsed = json.loads(text)
                evidence = [item for item in parsed if isinstance(item, dict)]
            else:
                for line in text.splitlines():
                    if line.strip():
                        parsed = json.loads(line)
                        if isinstance(parsed, dict):
                            evidence.append(parsed)
        except (UnicodeDecodeError, json.JSONDecodeError):
            gaps.append({
                "code": "evidence-invalid",
                "label": "标签证据格式不可读",
                "count": None,
                "message": "标签证据文件不是可解析的 JSONL；没有展示部分证据。",
            })
            return [], None, gaps
        return evidence, "file", gaps
    inline = collection.get("labelEvidence")
    if isinstance(inline, list):
        return [item for item in inline if isinstance(item, dict)], "manifest", gaps
    return [], None, gaps


def _read_defect_types(manifest):
    """Read the hash-protected defect-type sidecar; return records, source, gaps."""
    gaps = []
    collection = _dict(manifest.get("collection"))
    entry = manifest.get("defectTypesFile") or collection.get("defectTypesFile")
    if isinstance(entry, dict) and entry.get("path"):
        path = Path(entry["path"])
        path = path if path.is_absolute() else BACKEND / path
        try:
            blob = path.read_bytes()
        except OSError:
            gaps.append({
                "code": "defect-types-file-missing",
                "label": "缺陷类型旁车不可读",
                "count": None,
                "message": "数据版本声明了缺陷类型旁车，但当前文件不可读；没有用推断补齐。",
            })
            return [], None, gaps
        expected = entry.get("sha256")
        if isinstance(expected, str) and sha256(blob) != expected:
            gaps.append({
                "code": "defect-types-integrity",
                "label": "缺陷类型旁车校验不匹配",
                "count": None,
                "message": "缺陷类型旁车的校验值与清单不一致，未展示其中的类型。",
            })
            return [], None, gaps
        records = []
        try:
            text = blob.decode("utf-8-sig")
            if text.lstrip().startswith("["):
                parsed = json.loads(text)
                records = [item for item in parsed if isinstance(item, dict)]
            else:
                for line in text.splitlines():
                    if line.strip():
                        parsed = json.loads(line)
                        if isinstance(parsed, dict):
                            records.append(parsed)
        except (UnicodeDecodeError, json.JSONDecodeError):
            gaps.append({
                "code": "defect-types-invalid",
                "label": "缺陷类型旁车格式不可读",
                "count": None,
                "message": "缺陷类型旁车不是可解析的 JSONL；没有展示部分类型。",
            })
            return [], None, gaps
        return records, "file", gaps
    inline = collection.get("defectTypes")
    if isinstance(inline, dict) and isinstance(inline.get("items"), list):
        return [item for item in inline["items"] if isinstance(item, dict)], "manifest", gaps
    return [], None, gaps


def _defect_type_summary(manifest, records):
    collection = _dict(manifest.get("collection"))
    declared = _dict(manifest.get("defectTypes")) or _dict(collection.get("defectTypes"))
    declared_rule = (declared.get("rule") if declared.get("rule") in defect_type_rules.RULES
                     else None)
    if records:
        summary = defect_type_rules.summary(records, rule=declared_rule)
    elif (declared.get("available") is True
          or declared.get("rule") in defect_type_rules.RULES):
        summary = {
            "rule": (declared.get("rule") if declared.get("rule") in defect_type_rules.RULES
                     else defect_type_rules.RULE),
            "counts": dict(declared.get("counts") or {}),
            "classified": _int(declared.get("classified")),
            "unclassified": _int(declared.get("unclassified")),
            "total": _int(declared.get("total")),
            "confidence": dict(declared.get("confidence") or {}),
            "sources": dict(declared.get("sources") or {}),
            "issueMetadata": dict(declared.get("issueMetadata") or {}),
        }
    else:
        return None
    summary["counts"] = {key: _int(summary["counts"].get(key))
                         for key in defect_type_rules.KEYS}
    summary["confidence"] = {key: _int(summary["confidence"].get(key))
                             for key in defect_type_rules.CONFIDENCES}
    summary["sources"] = {key: _int(summary["sources"].get(key))
                          for key in defect_type_rules.SIGNAL_CONFIDENCE}
    return summary


def _defect_item(record, rule=None):
    signals = []
    for item in _list(record.get("signals")):
        if not isinstance(item, dict):
            continue
        signals.append({
            "type": _text(item.get("type")),
            "source": _text(item.get("source")),
            "word": _text(item.get("word")),
            "match": _text(item.get("match")),
            "issue": item.get("issue") if isinstance(item.get("issue"), int) else None,
            "issueKind": _text(item.get("issueKind")),
        })
    types = [item for item in _list(record.get("types")) if isinstance(item, str)]
    return {
        "fixCommit": _text(record.get("fixCommit")),
        "subject": _text(record.get("subject")),
        "primary": _text(record.get("primary")) or defect_type_rules.UNCLASSIFIED,
        "types": types,
        "confidence": _text(record.get("confidence")) or defect_type_rules.CONFIDENCE_NONE,
        "signals": signals,
        "issueRefs": [value for value in _list(record.get("issueRefs")) if isinstance(value, int)],
        "issueMetadata": _text(record.get("issueMetadata")),
        "fixTime": _text(record.get("fixTime")),
        "rule": _text(record.get("rule")) or rule or defect_type_rules.RULE,
    }


def _windows(manifest):
    labeling = _dict(manifest.get("labeling"))
    collection = _dict(manifest.get("collection"))
    observation = _dict(collection.get("observation"))
    sample = _dict(labeling.get("sampleWindow") or collection.get("window"))
    window = _dict(labeling.get("observationWindow") or observation.get("observationWindow"))
    return {
        "sampleWindow": sample or None,
        "observationWindow": window or None,
        "observedThrough": labeling.get("observedThrough") or observation.get("observedThrough"),
        "observedThroughIso": labeling.get("observedThroughIso") or observation.get("observedThroughIso"),
        "maturityDays": labeling.get("maturityDays") or observation.get("maturityDays"),
        "revision": labeling.get("revision") or _dict(collection.get("repository")).get("head"),
        "historyStatus": labeling.get("historyStatus") or observation.get("historyStatus"),
        "coverage": _dict(labeling.get("coverage") or observation.get("coverage")),
    }


def _label_counts(manifest):
    labeling = _dict(manifest.get("labeling"))
    collection = _dict(manifest.get("collection"))
    declared = _dict(_dict(collection.get("label")).get("statusCounts"))
    if declared:
        return declared
    counts = _dict(labeling.get("counts"))
    if "positive" in counts:
        return counts
    if counts:
        return {
            "positive": counts.get("positivesOriginal", counts.get("positivesEligible", 0)),
            "unobserved": counts.get("excludedUnknown", 0),
            "immature": counts.get("excludedImmature", 0),
            "eligible": counts.get("eligibleRecords", 0),
            "original": counts.get("originalRecords", 0),
        }
    return {}


def _evidence_item(item):
    line_ranges = item.get("lineRanges")
    parent_ranges = item.get("parentRanges")
    return {
        "introducedCommit": _text(item.get("introducedCommit")),
        "fixCommit": _text(item.get("fixCommit")),
        "path": _text(item.get("path")),
        "oldPath": _text(item.get("oldPath")),
        "lineRanges": line_ranges if isinstance(line_ranges, list) else None,
        "parentRanges": parent_ranges if isinstance(parent_ranges, list) else None,
        "fixTime": _text(item.get("fixTime")),
        "fixSource": _text(item.get("fixSource")),
        "issueRefs": [value for value in _list(item.get("issueRefs")) if isinstance(value, int)],
        "defectTypes": [value for value in _list(item.get("defectTypes")) if isinstance(value, str)],
        "defectTypePrimary": _text(item.get("defectTypePrimary")),
        "defectTypeConfidence": _text(item.get("defectTypeConfidence")),
    }


def _signal_item(item):
    issues = _list(item.get("issues"))
    return {
        "fixCommit": _text(item.get("fixCommit")),
        "source": _text(item.get("source")),
        "issueRefs": [value for value in _list(item.get("issueRefs")) if isinstance(value, int)],
        "issues": [{
            "number": issue.get("number"),
            "title": _text(issue.get("title")),
            "state": _text(issue.get("state")),
            "labels": [label for label in _list(issue.get("labels")) if isinstance(label, str)],
            "kind": _text(issue.get("kind")),
            "url": _text(issue.get("url")),
        } for issue in issues if isinstance(issue, dict)],
        "fixTime": _text(item.get("fixTime")),
        "metadataStatus": "snapshot" if issues else "missing",
        "defectTypes": [value for value in _list(item.get("defectTypes")) if isinstance(value, str)],
        "defectTypePrimary": _text(item.get("defectTypePrimary")),
        "defectTypeConfidence": _text(item.get("defectTypeConfidence")),
    }


def _gaps(manifest, stats, evidence, label_counts, windows, extra):
    gaps = list(extra)
    truncated = stats.get("truncated") is True
    unresolved = _int(stats.get("unresolvedRanges"))
    outside = _int(stats.get("outsideWindow"))
    signals = _dict(stats.get("fixSignals"))
    issue_lookup = _dict(stats.get("issueLookup"))
    if not evidence:
        gaps.append({
            "code": "no-evidence",
            "label": "没有引入提交证据",
            "count": 0,
            "message": "这次运行没有产生可展示的引入提交证据；不等于已证明样本无缺陷。",
        })
    if unresolved:
        gaps.append({
            "code": "unresolved-ranges",
            "label": "未解析行区间",
            "count": unresolved,
            "message": "部分删除/修改行未能回溯到引入提交，相关样本保持未命中。",
        })
    if truncated:
        hits = _dict(stats.get("budgetHits"))
        detail = "、".join(f"{key} {value}" for key, value in hits.items()) or "运行预算"
        gaps.append({
            "code": "budget-truncated",
            "label": "预算截断",
            "count": sum(value for value in hits.values() if isinstance(value, int)),
            "message": f"运行在 {detail} 处截断；证据不完整，不能当作完整回溯。",
        })
    if outside:
        gaps.append({
            "code": "outside-window",
            "label": "窗口外证据",
            "count": outside,
            "message": "回溯命中的引入提交不在固定样本窗内，因此没有用于当前标签。",
        })
    missing_metadata = _int(issue_lookup.get("unavailable")) + _int(issue_lookup.get("failed"))
    keyword_only = _int(signals.get("keyword"))
    if missing_metadata or keyword_only:
        gaps.append({
            "code": "metadata-missing",
            "label": "issue/PR 元数据不完整",
            "count": missing_metadata or keyword_only,
            "message": "部分修复提交只按关键词识别，或 issue 查询不可用；这些证据没有 issue 类型确认。",
        })
    if _int(label_counts.get("immature")):
        gaps.append({
            "code": "immature-labels",
            "label": "观察期未满",
            "count": _int(label_counts.get("immature")),
            "message": "这些提交尚未达到成熟期，未观测到修复不等于已证实无缺陷。",
        })
    coverage = _dict(windows.get("coverage"))
    if coverage.get("historyBounded"):
        gaps.append({
            "code": "history-bounded",
            "label": "历史被 revision 截断",
            "count": None,
            "message": "请求的观察终点晚于固定 revision，只声明 revision 实际覆盖的历史。",
        })
    return gaps


def _current_steps(mode, stats, label_counts, windows, evidence_total, signals_total):
    truncated = stats.get("truncated") is True
    outside = _int(stats.get("outsideWindow"))
    fix_commits = _int(stats.get("fixCommits"))
    evidence_pairs = _int(stats.get("evidencePairs"))
    positive = _int(label_counts.get("positive"))
    skipped = sum(_int(stats.get(key)) for key in (
        "skippedFiles", "skippedExcluded", "skippedWhitespace", "skippedNoiseLines", "skippedDocsOnly",
    ))
    observed = "observed" if (windows.get("revision") or windows.get("observedThrough")) else "missing"
    common = [
        {"id": "revision", "title": "固定 revision 与观察窗", "value": windows.get("revision"),
         "unit": None, "state": observed,
         "detail": "记录固定 SHA、样本窗和实际观察终点；晚于 revision 的观察不扩大样本。"},
        {"id": "fix", "title": "识别修复提交", "value": fix_commits, "unit": "个", "state": "observed" if fix_commits else "empty",
         "detail": "关键词识别修复提交" if mode != "full" else "issue/PR 关联优先，关键词兜底；回滚和排除主题不进入。"},
    ]
    if mode == "simple":
        return common + [
            {"id": "blame", "title": "文件最后修改回溯", "value": evidence_pairs, "unit": "条", "state": "observed" if evidence_pairs else "empty",
             "detail": "用文件最后一次修改的提交回溯，不解析行号。"},
            {"id": "label", "title": "聚合标签状态", "value": positive, "unit": "个正例", "state": "observed" if positive else "empty",
             "detail": "只把观察窗内文件修改提交标为正例；没有行级证据。"},
        ]
    return common + [
        {"id": "blame", "title": "变更行回溯", "value": evidence_pairs, "unit": "条证据",
         "state": "truncated" if truncated else "observed" if evidence_pairs else "empty",
         "detail": "按删除/修改行区间 git blame 回溯引入提交。"},
        {"id": "filter", "title": "噪声与预算过滤", "value": skipped, "unit": "个跳过",
         "state": "truncated" if truncated else "observed",
         "detail": "文档、测试、空白、元数据与回滚不进入标签；截断会记录原因。"},
        {"id": "window", "title": "观察窗核对", "value": outside, "unit": "条窗口外", "state": "observed",
         "detail": "只把固定样本窗内的引入提交标为正例。"},
        {"id": "label", "title": "聚合标签状态", "value": positive, "unit": "个正例", "state": "observed" if positive else "empty",
         "detail": "输出 positive、unobserved 与 immature；未命中不等于无缺陷。"},
        {"id": "metadata", "title": "写入证据与元数据", "value": evidence_total, "unit": "条证据",
         "state": "observed" if evidence_total else "empty",
         "detail": ("保存引入/修复提交、路径、行区间、修复来源、issue 快照与观察覆盖。"
                    if mode == "full" else
                    "保存引入/修复提交、路径、行区间、修复来源与观察覆盖。")},
    ]


def _reason(manifest, mode, extra_gaps):
    collection = _dict(manifest.get("collection"))
    if not collection:
        return {
            "code": "no-collection",
            "message": "这个版本来自 CSV 导入或旧数据，没有 Git 采集与 SZZ 流程记录。",
        }
    if mode is None:
        return {
            "code": "no-szz-rule",
            "message": "采集记录没有声明可识别的 SZZ 标签规则，不能还原流程。",
        }
    if any(gap["code"] in ("evidence-file-missing", "evidence-integrity", "evidence-invalid") for gap in extra_gaps):
        return {
            "code": "evidence-unavailable",
            "message": "标签运行存在，但证据文件不可读或校验不匹配；只展示运行汇总，不展示证据明细。",
        }
    return None


def _defect_type_block(manifest, records, source, gaps, type_filter, offset, limit):
    if type_filter is not None and type_filter not in defect_type_rules.KEYS:
        raise BaselineError("INPUT_INVALID", f"未登记的缺陷类型：{type_filter}")
    offset = max(0, _int(offset))
    limit = min(MAX_DEFECT_TYPE_LIMIT, max(1, _int(limit, DEFAULT_DEFECT_TYPE_LIMIT)))
    collection = _dict(manifest.get("collection"))
    declared = _dict(manifest.get("defectTypes")) or _dict(collection.get("defectTypes"))
    summary = _defect_type_summary(manifest, records)
    failed = [gap for gap in gaps if gap.get("code", "").startswith("defect-types-")]
    available = summary is not None and not failed
    reason = None
    if failed:
        reason = {"code": failed[0]["code"], "message": failed[0]["message"]}
    elif summary is None:
        reason = {
            "code": "defect-types-not-recorded",
            "message": "这个版本没有缺陷类型记录；旧数据、CSV 导入或 Kamei 2013 ZIP 不补造类型。",
        }
    elif not records and declared.get("source") == "csv":
        reason = {
            "code": "csv-defect-types",
            "message": "类型来自导入 CSV 的 defect_type 列，没有修复提交下钻。",
        }
    filtered = records
    if type_filter is not None:
        filtered = [record for record in records
                    if record.get("primary") == type_filter
                    or type_filter in (record.get("types") or [])]
    type_total = len(filtered)
    block_rule = (summary or {}).get("rule")
    page = [_defect_item(record, block_rule) for record in filtered[offset:offset + limit]]
    source_name = (declared.get("source") if summary is not None else None) or (
        "szz" if source == "file" else source)
    return {
        "rule": (summary or {}).get("rule") or defect_type_rules.RULE,
        "available": available,
        "reason": reason,
        "source": source_name,
        "taxonomy": [dict(item) for item in defect_type_rules.TAXONOMY],
        "counts": (summary or {}).get("counts") or {key: 0 for key in defect_type_rules.KEYS},
        "classified": (summary or {}).get("classified", 0),
        "unclassified": (summary or {}).get("unclassified", 0),
        "total": (summary or {}).get("total", 0),
        "confidence": (summary or {}).get("confidence")
        or {key: 0 for key in defect_type_rules.CONFIDENCES},
        "sources": (summary or {}).get("sources")
        or {key: 0 for key in defect_type_rules.SIGNAL_CONFIDENCE},
        "issueMetadata": (summary or {}).get("issueMetadata") or {},
        "items": {
            "total": type_total,
            "offset": offset,
            "limit": limit,
            "type": type_filter,
            "items": page,
        },
    }


def build_szz_flow(manifest, version, *, offset=0, limit=DEFAULT_EVIDENCE_LIMIT, comparisons=None,
                   defect_type=None, defect_offset=0, defect_limit=DEFAULT_DEFECT_TYPE_LIMIT):
    """Project one manifest without re-running SZZ or exposing local paths."""
    collection = _dict(manifest.get("collection"))
    declared = _dict(manifest.get("label"))
    rule = _text(declared.get("rule")) or _text(_dict(collection.get("label")).get("rule")) \
        or _text(_dict(collection.get("szz")).get("rule")) or _text(manifest.get("labelRule"))
    mode = _mode(rule)
    stats = _dict(collection.get("szz"))
    label_counts = _label_counts(manifest)
    windows = _windows(manifest)
    evidence, evidence_source, gaps = _read_evidence(manifest)
    defect_records, defect_source, defect_gaps = _read_defect_types(manifest)
    gaps = list(gaps) + list(defect_gaps)
    reason = _reason(manifest, mode, gaps)
    total = len(evidence)
    offset = max(0, _int(offset))
    limit = min(MAX_EVIDENCE_LIMIT, max(1, _int(limit, DEFAULT_EVIDENCE_LIMIT)))
    page = [_evidence_item(item) for item in evidence[offset:offset + limit]]
    signals = [_signal_item(item) for item in _list(collection.get("fixSignals")) if isinstance(item, dict)]
    gaps = _gaps(manifest, stats, evidence, label_counts, windows, gaps)
    methods = [dict(item) for item in METHODS]
    current = next((item for item in methods if item["mode"] == mode), None)
    return {
        "schema": "dataset-szz-flow-v1",
        "version": version,
        "dataset": manifest.get("dataset"),
        "available": reason is None,
        "reason": reason,
        "rule": rule,
        "mode": mode,
        "source": {
            "publisher": manifest.get("publisher"),
            "url": manifest.get("url") if str(manifest.get("url") or "").startswith(("http://", "https://")) else None,
            "revision": windows.get("revision"),
            "branch": _dict(collection.get("repository")).get("resolvedBranch")
                or _dict(collection.get("repository")).get("branch"),
        },
        "windows": windows,
        "labelCounts": label_counts,
        "stats": stats,
        "defectTypes": _defect_type_block(
            manifest, defect_records, defect_source, defect_gaps, defect_type,
            defect_offset, defect_limit),
        "flow": {
            "current": current,
            "methods": methods,
            "steps": _current_steps(mode, stats, label_counts, windows, total, len(signals))
            if mode and reason is None else [],
        },
        "evidence": {
            "total": total,
            "offset": offset,
            "limit": limit,
            "source": evidence_source,
            "items": page,
        },
        "signals": {
            "total": len(signals),
            "items": signals[:MAX_SIGNALS],
        },
        "gaps": gaps,
        "comparisons": comparisons or [],
    }


def _sample_window(manifest):
    windows = _windows(manifest)
    sample = _dict(windows.get("sampleWindow"))
    start = sample.get("startEpoch")
    end = sample.get("endEpoch")
    return start, end


def comparison_runs(manifest, version, registry, allowed_versions):
    """Only compare real runs with the same dataset, revision and sample window."""
    current_rule = (_text(_dict(manifest.get("label")).get("rule"))
                    or _text(_dict(_dict(manifest.get("collection")).get("szz")).get("rule")))
    current_mode = _mode(current_rule)
    current_windows = _windows(manifest)
    revision = current_windows.get("revision")
    start, end = _sample_window(manifest)
    if not revision or current_mode is None or start is None or end is None:
        return []
    rows = []
    for other_version, other in registry.items():
        if other_version == version or other_version not in allowed_versions:
            continue
        if not isinstance(other, dict) or other.get("dataset") != manifest.get("dataset"):
            continue
        other_rule = (_text(_dict(other.get("label")).get("rule"))
                      or _text(_dict(_dict(other.get("collection")).get("szz")).get("rule")))
        other_mode = _mode(other_rule)
        if other_mode is None:
            continue
        other_windows = _windows(other)
        other_start, other_end = _sample_window(other)
        if other_windows.get("revision") != revision or (other_start, other_end) != (start, end):
            continue
        stats = _dict(_dict(other.get("collection")).get("szz"))
        rows.append({
            "version": other_version,
            "rule": other_rule,
            "mode": other_mode,
            "revision": other_windows.get("revision"),
            "sampleWindow": other_windows.get("sampleWindow"),
            "observationWindow": other_windows.get("observationWindow"),
            "stats": {
                "fixCommits": _int(stats.get("fixCommits")),
                "labeledCommits": _int(stats.get("labeledCommits")),
                "evidencePairs": _int(stats.get("evidencePairs")),
                "unresolvedRanges": _int(stats.get("unresolvedRanges")),
                "truncated": stats.get("truncated") is True,
            },
            "labelCounts": _label_counts(other),
        })
    order = {"full": 0, "line": 1, "simple": 2}
    rows.sort(key=lambda item: (order.get(item["mode"], 9), item["version"]))
    return rows
