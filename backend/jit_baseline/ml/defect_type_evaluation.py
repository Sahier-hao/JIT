"""缺陷类型人工标注评估：只统计已标注行，不把覆盖率当成准确率。

输入是 `defect-type-sample` 导出的抽样 CSV（`sha`、`title`、`ruleResult`、
`manualType`，新版另带 `rule`）。`manualType` 为空表示尚未标注，不计入准确率、
每类指标和混淆矩阵；`ruleResult` 只用于取得规则主类型，未分类按一个类别参与评估。
脚本不填写人工列，也不根据标题推断人工类型。

规则来源区分「已核验」与「仅声明」：只有抽样 CSV 的 `rule` 列在全部行声明同一规则
（且与可选 `--rule` 一致）时才记为已核验；旧 CSV 没有 `rule` 列时兼容读取，但
`--rule` 只作为命令行声明，不改写未核验预测的规则标签；声明与已记录规则冲突时拒绝。
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from ..errors import BaselineError
from . import defect_types

REPORT_FORMAT = "defect-type-evaluation-v1"
CONFUSION_AXIS = {"rows": "manual", "columns": "rule"}
_LABEL_PREFIX = re.compile(r"\s*[（(]")

METRIC_NOTES = (
    "准确率 = 人工类型与规则主类型完全一致的行数 / 已标注行数。",
    "未分类按一个类别参与准确率、每类指标和混淆矩阵，不并入任何具体类型。",
    "人工类型为空的行不进入准确率、每类指标和混淆矩阵；样本总数与已标注数同时报告。",
    "未分类占比同时报告全部行与已标注行；覆盖率不是准确率。",
    "rule 只在抽样 CSV 的 rule 列全部一致时才记为已核验；--rule 单独只算声明。",
)
PROVENANCE_NOTES = {
    "verified": "规则版本来自标注 CSV 的 rule 列，所有行一致且与命令行声明（如有）一致。",
    "declared": "标注 CSV 没有 rule 列；--rule 只是命令行声明，未核验规则预测来源，"
                "旧 CSV 兼容读取时不把声明当作已核验标签。",
    "unspecified": "未提供 --rule 且标注 CSV 没有 rule 列，规则来源未声明。",
}


def parse_rule_result(value):
    """从 `程序异常（低）；全部命中：…` 取规则主类型；非法文本直接报错。"""
    text = str(value or "").strip()
    if not text:
        raise BaselineError("DATA_INVALID", "ruleResult 为空，无法确定规则主类型")
    label = _LABEL_PREFIX.split(text, 1)[0].strip()
    try:
        key = defect_types.normalize_type(label)
    except BaselineError as exc:
        raise BaselineError("DATA_INVALID", f"ruleResult 无法识别主类型：{text}") from exc
    if key is None:
        raise BaselineError("DATA_INVALID", f"ruleResult 无法识别主类型：{text}")
    return key


def _manual_type(value, line):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return defect_types.normalize_type(text)
    except BaselineError as exc:
        raise BaselineError(
            "DATA_INVALID", f"第 {line} 行 manualType 不受支持：{text}") from exc


def _row_rule(raw, fields, line):
    column = next((name for name in ("rule", "ruleVersion") if name in fields), None)
    if column is None:
        return None
    value = raw.get(column)
    text = str(value or "").strip()
    if not text:
        return None
    if text not in defect_types.RULES:
        raise BaselineError(
            "DATA_INVALID", f"第 {line} 行 {column} 不受支持：{text}")
    return text


def _rule_type(raw, fields, line):
    value = raw.get("ruleType") if "ruleType" in fields else None
    if value is not None and str(value).strip():
        try:
            key = defect_types.normalize_type(value)
        except BaselineError as exc:
            raise BaselineError(
                "DATA_INVALID", f"第 {line} 行 ruleType 不受支持：{value}") from exc
        if key is None:
            raise BaselineError("DATA_INVALID", f"第 {line} 行 ruleType 为空")
        return key
    try:
        return parse_rule_result(raw.get("ruleResult"))
    except BaselineError as exc:
        raise BaselineError(
            "DATA_INVALID", f"第 {line} 行无法取得规则主类型：{exc}") from exc


def read_annotations(path):
    """读取标注 CSV；允许人工列全空，重复 SHA 或非法类型整批报错。"""
    target = Path(path)
    try:
        handle = target.open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise BaselineError("INPUT_INVALID", f"标注文件不可读：{target.name}") from exc
    with handle:
        reader = csv.DictReader(handle)
        fields = [str(name).strip() for name in (reader.fieldnames or [])]
        missing = [name for name in ("sha", "manualType") if name not in fields]
        if "ruleType" not in fields and "ruleResult" not in fields:
            missing.append("ruleResult 或 ruleType")
        if missing:
            raise BaselineError(
                "DATA_INVALID", f"标注 CSV 缺少列：{'、'.join(missing)}")
        reader.fieldnames = fields
        rows, seen = [], set()
        for raw in reader:
            line = reader.line_num
            values = [value for key, value in raw.items()
                      if isinstance(key, str) and isinstance(value, str)]
            if not any(value.strip() for value in values):
                continue
            sha = str(raw.get("sha") or "").strip()
            if not sha:
                raise BaselineError("DATA_INVALID", f"第 {line} 行缺少 sha")
            if sha in seen:
                raise BaselineError("DATA_INVALID", f"第 {line} 行 sha 重复：{sha}")
            seen.add(sha)
            rows.append({
                "sha": sha,
                "title": str(raw.get("title") or "").strip(),
                "ruleType": _rule_type(raw, fields, line),
                "manualType": _manual_type(raw.get("manualType"), line),
                "rule": _row_rule(raw, fields, line),
            })
    if not rows:
        raise BaselineError("DATA_INVALID", "标注 CSV 没有数据行")
    declared = [row["rule"] for row in rows if row.get("rule") is not None]
    if declared and len(declared) != len(rows):
        raise BaselineError(
            "DATA_INVALID", "标注 CSV 的 rule 列只有部分行声明，无法核验规则来源")
    distinct = sorted(set(declared))
    if len(distinct) > 1:
        raise BaselineError(
            "DATA_INVALID", f"标注 CSV 的 rule 列包含多个规则版本：{'、'.join(distinct)}")
    return rows


def _share(count, total):
    return {"count": count, "total": total,
            "ratio": (count / total) if total else None}


def _mean(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def _provenance(*, rule=None, verified_rule=None, status=None, source=None,
                csv_rule=None, note=None):
    if status is None:
        status = "verified" if verified_rule else "declared" if rule else "unspecified"
    return {
        "status": status,
        "verified": status == "verified",
        "verifiedRule": verified_rule,
        "declaredRule": rule,
        "csvRule": csv_rule,
        "source": source,
        "note": note or PROVENANCE_NOTES[status],
    }


def evaluate_pairs(rows, *, rule=None, provenance=None):
    """对 `{ruleType, manualType}` 行计算评估指标；只使用已标注行。"""
    labels = defect_types.KEYS
    valid = []
    for item in rows or []:
        rule_type = item.get("ruleType")
        manual = item.get("manualType")
        if rule_type not in labels:
            raise BaselineError("DATA_INVALID", f"规则类型未登记：{rule_type}")
        if manual is not None and manual not in labels:
            raise BaselineError("DATA_INVALID", f"人工类型未登记：{manual}")
        valid.append({"ruleType": rule_type, "manualType": manual})
    total = len(valid)
    annotated = [item for item in valid if item["manualType"] is not None]
    matrix = {manual: {predicted: 0 for predicted in labels} for manual in labels}
    for item in annotated:
        matrix[item["manualType"]][item["ruleType"]] += 1

    per_class = {}
    for key in labels:
        support = sum(matrix[key].values())
        predicted = sum(matrix[manual][key] for manual in labels)
        tp = matrix[key][key]
        fp = predicted - tp
        fn = support - tp
        precision = (tp / predicted) if predicted else None
        recall = (tp / support) if support else None
        f1 = None
        if precision is not None and recall is not None:
            f1 = (2 * precision * recall / (precision + recall)
                  if precision + recall else 0.0)
        per_class[key] = {
            "label": defect_types.TYPE_LABELS[key],
            "support": support,
            "predicted": predicted,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }

    correct = sum(matrix[key][key] for key in labels)
    unclassified_all = sum(1 for item in valid
                           if item["ruleType"] == defect_types.UNCLASSIFIED)
    unclassified_annotated = sum(1 for item in annotated
                                 if item["ruleType"] == defect_types.UNCLASSIFIED)
    nonzero = [
        {"manual": manual, "rule": rule_key, "count": matrix[manual][rule_key]}
        for manual in labels for rule_key in labels if matrix[manual][rule_key]
    ]
    return {
        "format": REPORT_FORMAT,
        "rule": rule,
        "ruleProvenance": provenance or _provenance(rule=rule),
        "sample": {
            "total": total,
            "annotated": len(annotated),
            "unannotated": total - len(annotated),
        },
        "available": bool(annotated),
        "reason": None if annotated else "no-manual-annotations",
        "accuracy": (correct / len(annotated)) if annotated else None,
        "correct": correct if annotated else None,
        "unclassifiedShare": {
            "all": _share(unclassified_all, total),
            "annotated": _share(unclassified_annotated, len(annotated)),
        },
        "perClass": per_class,
        "macro": {
            "precision": _mean([item["precision"] for item in per_class.values()
                                if item["precision"] is not None]),
            "recall": _mean([item["recall"] for item in per_class.values()
                             if item["recall"] is not None]),
            "f1": _mean([item["f1"] for item in per_class.values()
                         if item["f1"] is not None]),
            "note": ("precision 在规则实际预测过的类上平均；recall 在人工样本出现的类上平均；"
                     "f1 在两者都可计算的类上平均"),
        },
        "confusion": {
            "axis": dict(CONFUSION_AXIS),
            "labels": list(labels),
            "matrix": [[matrix[manual][predicted] for predicted in labels]
                       for manual in labels],
        },
        "pairs": nonzero,
        "notes": list(METRIC_NOTES),
    }


def evaluate_annotations(path, *, rule=None):
    """读取 CSV 并返回评估报告；文件只记录名称，不写入本机绝对路径。

    `rule` 是命令行声明；只有 CSV 全部行带一致的 `rule` 列时才成为已核验来源。
    已知冲突（CSV 记录的规则与 --rule 不一致，或 CSV 内混用版本）直接拒绝。
    """
    if rule is not None and rule not in defect_types.RULES:
        raise BaselineError("INPUT_INVALID", f"未登记的缺陷类型规则：{rule}")
    rows = read_annotations(path)
    csv_rule = rows[0].get("rule")
    if csv_rule and rule is not None and csv_rule != rule:
        raise BaselineError(
            "DATA_INVALID",
            f"标注 CSV 声明的规则 {csv_rule} 与 --rule 声明 {rule} 冲突")
    if csv_rule:
        provenance = _provenance(
            rule=rule, verified_rule=csv_rule, status="verified",
            source="csv-rule-column", csv_rule=csv_rule,
            note=(PROVENANCE_NOTES["verified"]
                  if rule is None else
                  "规则版本来自标注 CSV 的 rule 列，所有行一致且与 --rule 声明一致。"))
    elif rule is not None:
        provenance = _provenance(
            rule=rule, verified_rule=None, status="declared",
            source="cli-declaration")
    else:
        provenance = _provenance(status="unspecified")
    report = evaluate_pairs(rows, rule=csv_rule, provenance=provenance)
    report["source"] = Path(path).name
    return report
