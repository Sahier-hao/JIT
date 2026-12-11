"""数据质量检查项与阈值（dataset-quality-v1）。

报告只读取已保存事实，不重新运行 SZZ、不训练、不推断真实错标率。阈值集中在此模块，
并与 `docs/数据质量评价.md` 保持一致。
"""
from __future__ import annotations

import math
from collections import defaultdict

PASS = "pass"
ATTENTION = "attention"
PROBLEM = "problem"
NOT_RECORDED = "not_recorded"

MAX_EXAMPLES = 10
MANY_INTRODUCTIONS = 10
ENTANGLED_MIN_CHURN = 500
P99_MIN_RECORDS = 100

DIMENSIONS = (("completeness", "完整性"), ("consistency", "一致性"), ("accuracy", "准确性"))
STATUS_ORDER = {NOT_RECORDED: 0, PASS: 1, ATTENTION: 2, PROBLEM: 3}

SHEPPERD = {"title": "Shepperd et al. 2013", "url": "https://doi.org/10.1109/TSE.2013.11"}
HERBOLD_SZZ = {"title": "Herbold et al. 2022（SZZ 与特征）",
               "url": "https://doi.org/10.1007/s10664-021-10092-4"}
HERBOLD_TANGLING = {"title": "Herbold et al. 2022（纠缠提交）",
                    "url": "https://doi.org/10.1007/s10664-021-10083-5"}
KAMEI = {"title": "Kamei et al. 2013", "url": "https://doi.org/10.1109/TSE.2012.70"}
SZZ_2005 = {"title": "Śliwerski et al. 2005（SZZ）",
            "url": "https://doi.org/10.1145/1083142.1083147"}
HASSAN = {"title": "Hassan 2009", "url": "https://doi.org/10.1109/ICSE.2009.5070510"}
CATOLINO = {"title": "Catolino et al. 2019", "url": "https://doi.org/10.1016/j.jss.2019.03.002"}

RATIO_BOUNDS = {}


def _band(ratio, *, pass_at=0.0, attention_at=0.0):
    if ratio is None:
        return NOT_RECORDED
    if ratio <= pass_at:
        return PASS
    if ratio <= attention_at:
        return ATTENTION
    return PROBLEM


def _ratio(hits, total):
    if total is None or total <= 0:
        return None
    return hits / total


def _check(check_id, dimension, title, description, *, hits=None, total=None,
           status=None, pass_at=0.0, attention_at=0.0, examples=None, references=None,
           cleaning_rules=None, note=None):
    ratio = _ratio(hits, total) if hits is not None and total is not None else None
    if status is None:
        status = _band(ratio, pass_at=pass_at, attention_at=attention_at)
    return {
        "id": check_id,
        "dimension": dimension,
        "title": title,
        "description": description,
        "hits": hits,
        "total": total,
        "ratio": ratio,
        "status": status,
        "thresholds": {"passAt": pass_at, "attentionAt": attention_at},
        "examples": list(examples or [])[:MAX_EXAMPLES],
        "references": list(references or []),
        "cleaningRules": list(cleaning_rules) if cleaning_rules else None,
        "note": note,
    }


def _not_recorded(check_id, dimension, title, description, reason, *, references=None,
                  thresholds=None):
    item = _check(check_id, dimension, title, description, status=NOT_RECORDED,
                  references=references, note=reason)
    if thresholds:
        item["thresholds"] = thresholds
    return item


def _example(row, detail):
    value = row.get("id") or f"第 {row.get('line', '?')} 行"
    return {"commitId": value, "detail": detail}


def _metric(row, name):
    return (row.get("metrics") or {}).get(name)


def _included(ctx):
    ids = ctx.get("included_ids") or set()
    return [row for row in ctx.get("rows") or [] if row.get("id") in ids]


def _status_entries(ctx):
    return ctx.get("status_entries")


def _truncation_check(ctx):
    truncation = ctx.get("truncation") or {}
    if not truncation.get("recorded"):
        return _not_recorded(
            "completeness.label_evidence_truncated", "completeness", "标签证据截断",
            "SZZ 证据覆盖被预算或历史边界截断的比例。",
            truncation.get("reason") or "该版本未记录观察覆盖状态",
            references=[HERBOLD_SZZ], thresholds={"passAt": 0.0, "attentionAt": 0.01})
    total = truncation.get("records") or 0
    if total <= 0:
        total = 1
    hits = total if truncation.get("flag") else min(truncation.get("unresolved") or 0, total)
    reasons = truncation.get("reasons") or []
    return _check(
        "completeness.label_evidence_truncated", "completeness", "标签证据截断",
        "SZZ 证据覆盖被预算或历史边界截断的比例。",
        hits=hits, total=total, pass_at=0.0, attention_at=0.01,
        references=[HERBOLD_SZZ],
        note="；".join(reasons) if reasons else None,
    )


def _label_status_checks(ctx):
    entries = _status_entries(ctx)
    if entries is None:
        reason = ctx.get("status_reason") or "该版本未记录逐提交标签状态"
        return [
            _not_recorded("completeness.label_immature", "completeness", "未成熟标签",
                          "逐提交状态中未成熟的标签比例。", reason, references=[SHEPPERD],
                          thresholds={"passAt": 0.1, "attentionAt": 0.3}),
            _not_recorded("completeness.label_observation_unknown", "completeness", "观察状态未知",
                          "逐提交状态中观察状态未知或未记录的比例。", reason,
                          references=[SHEPPERD], thresholds={"passAt": 0.0, "attentionAt": 0.05}),
            _truncation_check(ctx),
        ]
    total = len(entries)
    immature = [entry for entry in entries
                if entry.get("maturityStatus") == "immature" or entry.get("reason") == "immature"]
    unknown = [entry for entry in entries
               if entry.get("maturityStatus") == "unknown" or entry.get("reason") == "unknown"]
    examples = [{"commitId": entry.get("id"), "detail": "标签未成熟"} for entry in immature[:MAX_EXAMPLES]]
    checks = [_check(
        "completeness.label_immature", "completeness", "未成熟标签",
        "逐提交状态中未成熟的标签比例。",
        hits=len(immature), total=total, pass_at=0.1, attention_at=0.3,
        examples=examples, references=[SHEPPERD],
    )]
    unknown_examples = [{"commitId": entry.get("id"), "detail": "观察状态未知"}
                        for entry in unknown[:MAX_EXAMPLES]]
    checks.append(_check(
        "completeness.label_observation_unknown", "completeness", "观察状态未知",
        "逐提交状态中观察状态未知或未记录的比例。",
        hits=len(unknown), total=total, pass_at=0.0, attention_at=0.05,
        examples=unknown_examples, references=[SHEPPERD],
    ))
    checks.append(_truncation_check(ctx))
    return checks


def _text_checks(ctx):
    text = ctx.get("text")
    if text is None:
        return []
    if not text.get("verified"):
        reason = text.get("reason") or "文本旁车不可读或校验不匹配"
        return [
            _not_recorded("completeness.text_missing", "completeness", "文本覆盖",
                          "纳入提交中缺少新增代码文本的比例。", reason,
                          references=[KAMEI], thresholds={"passAt": 0.05, "attentionAt": 0.2}),
            _not_recorded("completeness.text_truncated", "completeness", "文本截断",
                          "文本记录被截断的比例。", reason,
                          references=[KAMEI], thresholds={"passAt": 0.0, "attentionAt": 0.1}),
        ]
    included = ctx.get("included_ids") or set()
    ids = text.get("ids")
    if ids is not None:
        missing = sorted(included - ids)
        total = len(included)
        missing_hits = len(missing)
        truncated_ids = text.get("truncated_ids") or set()
        relevant = ids & included
        truncated_hits = len(truncated_ids & included)
        truncated_total = len(relevant)
        note = None
    else:
        meta = text.get("meta") or {}
        total = len(included)
        missing_hits = max(0, total - int(meta.get("records") or 0))
        truncated_hits = int(meta.get("truncated") or 0)
        truncated_total = int(meta.get("records") or 0)
        note = "按清单记录数统计，未读取旁车明细"
        missing = []
        truncated_ids = set()
    missing_examples = [{"commitId": ident, "detail": "缺新增代码文本"}
                        for ident in missing[:MAX_EXAMPLES]]
    truncated_examples = [{"commitId": ident, "detail": "文本被截断"}
                          for ident in sorted(truncated_ids & included)[:MAX_EXAMPLES]]
    coverage = (1 - missing_hits / total) if total else None
    coverage_note = f"覆盖率 {coverage * 100:.1f}%" if coverage is not None else None
    missing_note = "；".join(part for part in (coverage_note, note) if part) or None
    return [
        _check("completeness.text_missing", "completeness", "文本覆盖",
               "纳入提交中缺少新增代码文本的比例。",
               hits=missing_hits, total=total, pass_at=0.05, attention_at=0.2,
               examples=missing_examples, references=[KAMEI], note=missing_note),
        _check("completeness.text_truncated", "completeness", "文本截断",
               "文本记录被截断的比例。",
               hits=truncated_hits, total=truncated_total, pass_at=0.0, attention_at=0.1,
               examples=truncated_examples, references=[KAMEI], note=note),
    ]


def _completeness(ctx):
    rows = ctx.get("rows") or []
    fields = ctx.get("fields") or []
    checks = []
    total = len(rows)
    for field in fields:
        name = field["name"]
        hits = sum(1 for row in rows if name in (row.get("missing") or set()))
        examples = [_example(row, f"字段 {name} 为空或不可解析")
                    for row in rows if name in (row.get("missing") or set())][:MAX_EXAMPLES]
        checks.append(_check(
            f"completeness.field_missing.{name}", "completeness", f"字段 {name} 缺失",
            "入模字段在原始 CSV 中为空或不可解析的行。",
            hits=hits, total=total, pass_at=0.0, attention_at=0.05,
            examples=examples, references=[SHEPPERD],
            cleaning_rules=[{"id": "drop-missing", "fields": [name]}],
        ))
    timestamp_hits = sum(1 for row in rows if row.get("epoch") is None)
    timestamp_examples = [_example(row, "作者时间缺失或不可解析")
                          for row in rows if row.get("epoch") is None][:MAX_EXAMPLES]
    checks.append(_check(
        "completeness.timestamp_missing", "completeness", "时间戳缺失",
        "作者时间缺失或无法解析的原始行。",
        hits=timestamp_hits, total=total, pass_at=0.0, attention_at=0.01,
        examples=timestamp_examples, references=[SHEPPERD],
    ))
    checks.extend(_label_status_checks(ctx))
    checks.extend(_text_checks(ctx))
    return checks


def _duplicate_check(ctx):
    rows = ctx.get("rows") or []
    counts = defaultdict(list)
    for row in rows:
        if row.get("id"):
            counts[row["id"]].append(row)
    duplicates = {ident: items for ident, items in counts.items() if len(items) > 1}
    if not counts:
        return _not_recorded("consistency.duplicate_commit", "consistency", "重复提交",
                             "同一提交标识在原始 CSV 中出现的行。",
                             "CSV 没有可解析的提交标识", references=[SHEPPERD])
    hits = sum(len(items) - 1 for items in duplicates.values())
    examples = [{"commitId": ident, "detail": f"{len(items)} 行使用同一提交标识"}
                for ident, items in list(duplicates.items())[:MAX_EXAMPLES]]
    return _check(
        "consistency.duplicate_commit", "consistency", "重复提交",
        "同一提交标识在原始 CSV 中出现的行。",
        hits=hits, total=sum(len(items) for items in counts.values()),
        pass_at=0.0, attention_at=0.001, examples=examples, references=[SHEPPERD],
        cleaning_rules=[{"id": "drop-duplicates"}],
    )


def _conflict_check(ctx):
    rows = ctx.get("rows") or []
    groups = defaultdict(lambda: {"labels": set(), "ids": []})
    labelled = 0
    for row in rows:
        if row.get("id") is None or row.get("label") is None or row.get("epoch") is None:
            continue
        labelled += 1
        signature = tuple(_metric(row, field["name"]) for field in ctx.get("fields") or [])
        group = groups[signature]
        group["labels"].add(int(row["label"]))
        group["ids"].append(row["id"])
    conflicts = [group for group in groups.values() if len(group["labels"]) > 1]
    if labelled == 0:
        return _not_recorded("consistency.label_conflict", "consistency", "标签冲突",
                             "入模特征完全相同但标签同时包含 0 和 1 的行。",
                             "CSV 没有可解析的标签", references=[SHEPPERD])
    hits = sum(len(group["ids"]) for group in conflicts)
    examples = []
    for group in conflicts[:MAX_EXAMPLES]:
        for ident in group["ids"][:1]:
            examples.append({"commitId": ident,
                             "detail": f"同一特征组 {len(group['ids'])} 行，标签同时包含 0 和 1"})
    return _check(
        "consistency.label_conflict", "consistency", "标签冲突",
        "入模特征完全相同但标签同时包含 0 和 1 的行。",
        hits=hits, total=labelled, pass_at=0.0, attention_at=0.0,
        examples=examples, references=[SHEPPERD],
    )


def _timestamp_bounds_check(ctx, check_id, title, description, *, after):
    cutoff = ctx.get("cutoff_epoch") if after else ctx.get("first_commit_epoch")
    rows = _included(ctx)
    if cutoff is None:
        fact = "采集截止时间" if after else "仓库首提交时间"
        return _not_recorded(check_id, "consistency", title, description,
                             f"该版本未记录{fact}", references=[SHEPPERD],
                             thresholds={"passAt": 0.0, "attentionAt": 0.01})
    hits = [row for row in rows if row.get("epoch") is not None
            and (row["epoch"] >= cutoff if after else row["epoch"] < cutoff)]
    examples = [_example(row, f"作者时间 {row.get('time') or row.get('epoch')}")
                for row in hits[:MAX_EXAMPLES]]
    rules = None
    if after:
        day = _iso_day(cutoff - 1)
        rules = [{"id": "keep-date", "end": day}] if day else None
    else:
        day = _iso_day(cutoff)
        rules = [{"id": "keep-date", "start": day}] if day else None
    return _check(
        check_id, "consistency", title, description,
        hits=len(hits), total=len(rows), pass_at=0.0, attention_at=0.01,
        examples=examples, references=[SHEPPERD], cleaning_rules=rules,
    )


def _iso_day(epoch):
    try:
        from datetime import datetime, timezone
        return datetime.fromtimestamp(epoch, timezone.utc).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _numeric_checks(ctx):
    rows = _included(ctx)
    checks = []
    negative = []
    negative_fields = defaultdict(int)
    for row in rows:
        values = [(field["name"], _metric(row, field["name"]))
                  for field in ctx.get("fields") or []]
        bad = [(name, value) for name, value in values
               if value is not None and value < 0]
        if bad:
            negative.append((row, bad))
            for name, _value in bad:
                negative_fields[name] += 1
    negative_examples = [_example(row, "；".join(f"{name}={value:g}" for name, value in bad))
                         for row, bad in negative[:MAX_EXAMPLES]]
    negative_rules = [{"id": "min-value", "field": name, "value": 0}
                      for name in sorted(negative_fields)]
    checks.append(_check(
        "consistency.value_negative", "consistency", "负数值",
        "任一入模数值为负的纳入行。",
        hits=len(negative), total=len(rows), pass_at=0.0, attention_at=0.0,
        examples=negative_examples, references=[KAMEI],
        cleaning_rules=negative_rules or None,
        note="、".join(f"{name} {count} 行" for name, count in sorted(negative_fields.items())) or None,
    ))

    nf_zero_la = [row for row in rows
                  if _metric(row, "nf") == 0 and (_metric(row, "la") or 0) > 0]
    checks.append(_check(
        "consistency.nf_zero_la", "consistency", "文件数为零但有新增行",
        "nf=0 但 la>0 的纳入行。",
        hits=len(nf_zero_la), total=len(rows), pass_at=0.0, attention_at=0.0,
        examples=[_example(row, f"nf=0，la={_metric(row, 'la'):g}")
                  for row in nf_zero_la[:MAX_EXAMPLES]],
        references=[KAMEI],
    ))

    entropy_name = next((name for name in ("entropy", "ent") if _has_field(ctx, name)), None)
    entropy_bad = []
    if entropy_name is not None:
        for row in rows:
            value, nf = _metric(row, entropy_name), _metric(row, "nf")
            if value is None or nf is None:
                continue
            if nf <= 0:
                if abs(value) > 1e-9:
                    entropy_bad.append(row)
            elif value < -1e-9 or value > math.log2(nf) + 1e-9:
                entropy_bad.append(row)
    checks.append(_check(
        "consistency.entropy_bounds", "consistency", "熵越界",
        "熵不在 [0, log2(nf)] 内的纳入行。",
        hits=len(entropy_bad), total=len(rows), pass_at=0.0, attention_at=0.01,
        examples=[_example(row, f"{entropy_name}={_metric(row, entropy_name):g}，nf={_metric(row, 'nf'):g}")
                  for row in entropy_bad[:MAX_EXAMPLES]],
        references=[HASSAN],
    ) if entropy_name else _not_recorded(
        "consistency.entropy_bounds", "consistency", "熵越界",
        "熵不在 [0, log2(nf)] 内的纳入行。", "当前字段规范没有熵字段",
        references=[HASSAN], thresholds={"passAt": 0.0, "attentionAt": 0.01}))

    ratio_bad = []
    ratio_fields = []
    for field in ctx.get("fields") or []:
        name = field["name"]
        bounds = RATIO_BOUNDS.get(name)
        if field.get("binary"):
            bounds = (0, 1)
        if bounds is None:
            continue
        ratio_fields.append(name)
        low, high = bounds
        for row in rows:
            value = _metric(row, name)
            if value is not None and not (low - 1e-9 <= value <= high + 1e-9):
                ratio_bad.append((row, name, value))
    ratio_examples = [_example(row, f"{name}={value:g} 不在 [{low:g}, {high:g}]")
                      for row, name, value in ratio_bad[:MAX_EXAMPLES]
                      for low, high in [RATIO_BOUNDS.get(name) or (0, 1)]]
    ratio_rules = []
    for name in dict.fromkeys(name for _row, name, _value in ratio_bad):
        low, high = RATIO_BOUNDS.get(name) or (0, 1)
        ratio_rules.append({"id": "keep-range", "field": name, "min": low, "max": high})
    checks.append(_check(
        "consistency.ratio_bounds", "consistency", "二值或比例字段越界",
        "二值或比例字段超出声明范围的纳入行。",
        hits=len(ratio_bad), total=len(rows), pass_at=0.0, attention_at=0.0,
        examples=ratio_examples, references=[KAMEI],
        cleaning_rules=ratio_rules or None,
        note="字段：" + "、".join(ratio_fields) if ratio_fields else None,
    ))
    return checks


def _fix_mismatch_check(ctx):
    if not _has_field(ctx, "fix"):
        return _not_recorded("consistency.fix_field_mismatch", "consistency", "fix 与 SZZ 修复集合",
                             "fix 字段与 SZZ 修复集合不一致的纳入行。",
                             "当前字段规范没有 fix 字段", references=[HERBOLD_SZZ, SZZ_2005],
                             thresholds={"passAt": 0.15, "attentionAt": 0.35})
    evidence = ctx.get("evidence")
    if evidence is None or evidence.get("reason"):
        return _not_recorded("consistency.fix_field_mismatch", "consistency", "fix 与 SZZ 修复集合",
                             "fix 字段与 SZZ 修复集合不一致的纳入行。",
                             (evidence or {}).get("reason") or "该版本没有 SZZ 修复集合",
                             references=[HERBOLD_SZZ, SZZ_2005],
                             thresholds={"passAt": 0.15, "attentionAt": 0.35})
    fix_commits = evidence.get("fix_commits") or set()
    values = {row["id"]: _metric(row, "fix") for row in _included(ctx)
              if row.get("id") and _metric(row, "fix") is not None}
    fix_set_reason = evidence.get("fix_set_reason")
    if fix_set_reason or not fix_commits:
        return _not_recorded("consistency.fix_field_mismatch", "consistency", "fix 与 SZZ 修复集合",
                             "fix 字段与 SZZ 修复集合不一致的纳入行。",
                             fix_set_reason or "SZZ 修复集合为空，无法比较",
                             references=[HERBOLD_SZZ, SZZ_2005],
                             thresholds={"passAt": 0.15, "attentionAt": 0.35})
    false_positive = sorted(ident for ident, value in values.items()
                            if int(value) == 1 and ident not in fix_commits)
    false_negative = sorted(ident for ident, value in values.items()
                            if int(value) == 0 and ident in fix_commits)
    examples = [{"commitId": ident, "detail": "fix=1，SZZ 未识别为修复"}
                for ident in false_positive[:MAX_EXAMPLES]]
    examples.extend({"commitId": ident, "detail": "fix=0，SZZ 识别为修复"}
                    for ident in false_negative[:max(0, MAX_EXAMPLES - len(examples))])
    return _check(
        "consistency.fix_field_mismatch", "consistency", "fix 与 SZZ 修复集合",
        "fix 字段与 SZZ 修复集合不一致的纳入行。",
        hits=len(false_positive) + len(false_negative), total=len(values),
        pass_at=0.15, attention_at=0.35, examples=examples,
        references=[HERBOLD_SZZ, SZZ_2005],
        note=(f"fix=1 但 SZZ 未识别 {len(false_positive)} 行；"
              f"fix=0 但 SZZ 识别 {len(false_negative)} 行"),
    )


def _consistency(ctx):
    return [
        _duplicate_check(ctx),
        _conflict_check(ctx),
        _timestamp_bounds_check(ctx, "consistency.timestamp_after_cutoff", "晚于采集截止",
                                "作者时间不早于采集截止的纳入行。", after=True),
        _timestamp_bounds_check(ctx, "consistency.timestamp_before_first_commit", "早于仓库首提交",
                                "作者时间早于仓库首提交的纳入行。", after=False),
        *_numeric_checks(ctx),
        _fix_mismatch_check(ctx),
    ]


def _fix_source_check(ctx):
    evidence = ctx.get("evidence")
    if evidence is None or evidence.get("reason"):
        return _not_recorded("accuracy.fix_source_keyword", "accuracy", "修复识别来源",
                             "仅关键词识别的修复信号占全部修复信号的比例。",
                             (evidence or {}).get("reason") or "该版本没有 SZZ 修复信号",
                             references=[HERBOLD_SZZ],
                             thresholds={"passAt": 0.3, "attentionAt": 0.6})
    counts = evidence.get("fix_signals") or {}
    issue = int(counts.get("issue") or 0) + int(counts.get("issueRef") or 0)
    keyword = int(counts.get("keyword") or 0)
    total = issue + keyword
    if total <= 0:
        return _not_recorded("accuracy.fix_source_keyword", "accuracy", "修复识别来源",
                             "仅关键词识别的修复信号占全部修复信号的比例。",
                             "该版本没有修复信号计数", references=[HERBOLD_SZZ],
                             thresholds={"passAt": 0.3, "attentionAt": 0.6})
    keyword_fixes = sorted({pair.get("fixCommit") for pair in evidence.get("pairs") or []
                            if pair.get("fixSource") == "keyword" and pair.get("fixCommit")})
    examples = [{"commitId": ident, "detail": "仅关键词识别"}
                for ident in keyword_fixes[:MAX_EXAMPLES]]
    return _check(
        "accuracy.fix_source_keyword", "accuracy", "修复识别来源",
        "仅关键词识别的修复信号占全部修复信号的比例。",
        hits=keyword, total=total, pass_at=0.3, attention_at=0.6,
        examples=examples, references=[HERBOLD_SZZ],
        note=f"issue 关联 {issue}；仅关键词 {keyword}",
    )


def _quantile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _entangled_check(ctx):
    evidence = ctx.get("evidence")
    if evidence is None or evidence.get("reason"):
        return _not_recorded("accuracy.entangled_fix", "accuracy", "超大引入提交",
                             "引入提交中 la+ld 超过 P99 或固定阈值的比例。",
                             (evidence or {}).get("reason") or "该版本没有 SZZ 引入证据",
                             references=[HERBOLD_TANGLING],
                             thresholds={"passAt": 0.05, "attentionAt": 0.15})
    introduced = {pair.get("introducedCommit") for pair in evidence.get("pairs") or []
                  if pair.get("introducedCommit")}
    rows = _included(ctx)
    by_id = {row["id"]: row for row in rows if row.get("id")}
    churn = [(_metric(row, "la") + _metric(row, "ld"))
             for row in rows if _metric(row, "la") is not None and _metric(row, "ld") is not None]
    p99 = _quantile(churn, 0.99) if len(churn) >= P99_MIN_RECORDS else None
    threshold = max(p99 or 0, ENTANGLED_MIN_CHURN)
    candidates = [(ident, by_id[ident]) for ident in sorted(introduced)
                  if ident in by_id and _metric(by_id[ident], "la") is not None
                  and _metric(by_id[ident], "ld") is not None]
    hits = [(ident, row) for ident, row in candidates
            if _metric(row, "la") + _metric(row, "ld") > threshold]
    if not candidates:
        return _not_recorded("accuracy.entangled_fix", "accuracy", "超大引入提交",
                             "引入提交中 la+ld 超过 P99 或固定阈值的比例。",
                             "纳入记录中没有可计算改动量的引入提交",
                             references=[HERBOLD_TANGLING],
                             thresholds={"passAt": 0.05, "attentionAt": 0.15})
    note = (f"阈值 {threshold:.0f}（P99 {p99:.0f}）" if p99 is not None
            else f"纳入记录少于 {P99_MIN_RECORDS}，使用固定阈值 {ENTANGLED_MIN_CHURN}")
    return _check(
        "accuracy.entangled_fix", "accuracy", "超大引入提交",
        "引入提交中 la+ld 超过 P99 或固定阈值的比例。",
        hits=len(hits), total=len(candidates), pass_at=0.05, attention_at=0.15,
        examples=[_example(row, f"la+ld={_metric(row, 'la') + _metric(row, 'ld'):g}")
                  for _ident, row in hits[:MAX_EXAMPLES]],
        references=[HERBOLD_TANGLING], note=note,
    )


def _many_introductions_check(ctx):
    evidence = ctx.get("evidence")
    if evidence is None or evidence.get("reason"):
        return _not_recorded("accuracy.fix_many_introductions", "accuracy", "单修复多引入提交",
                             "回溯出超过 10 个唯一引入提交的修复比例。",
                             (evidence or {}).get("reason") or "该版本没有 SZZ 引入证据",
                             references=[HERBOLD_SZZ],
                             thresholds={"passAt": 0.0, "attentionAt": 0.05})
    by_fix = defaultdict(set)
    for pair in evidence.get("pairs") or []:
        fix = pair.get("fixCommit")
        introduced = pair.get("introducedCommit")
        if fix and introduced:
            by_fix[fix].add(introduced)
    if not by_fix:
        return _not_recorded("accuracy.fix_many_introductions", "accuracy", "单修复多引入提交",
                             "回溯出超过 10 个唯一引入提交的修复比例。",
                             "该版本没有修复到引入提交的证据对", references=[HERBOLD_SZZ],
                             thresholds={"passAt": 0.0, "attentionAt": 0.05})
    hits = sorted(((fix, len(values)) for fix, values in by_fix.items()
                   if len(values) > MANY_INTRODUCTIONS), key=lambda item: (-item[1], item[0]))
    return _check(
        "accuracy.fix_many_introductions", "accuracy", "单修复多引入提交",
        "回溯出超过 10 个唯一引入提交的修复比例。",
        hits=len(hits), total=len(by_fix), pass_at=0.0, attention_at=0.05,
        examples=[{"commitId": fix, "detail": f"{count} 个引入提交"}
                  for fix, count in hits[:MAX_EXAMPLES]],
        references=[HERBOLD_SZZ], note=f"阈值：超过 {MANY_INTRODUCTIONS} 个引入提交",
    )


def _defect_type_check(ctx):
    summary = ctx.get("defect_summary")
    if not summary:
        return _not_recorded("accuracy.unclassified_defect", "accuracy", "未分类缺陷",
                             "缺陷类型记录中未分类的比例。",
                             "该版本未记录缺陷类型", references=[CATOLINO],
                             thresholds={"passAt": 0.2, "attentionAt": 0.4})
    counts = summary.get("counts") or {}
    total = summary.get("total")
    if not isinstance(total, int):
        total = sum(value for value in counts.values() if isinstance(value, int))
    unclassified = summary.get("unclassified")
    if not isinstance(unclassified, int):
        unclassified = counts.get("unclassified") or 0
    if total <= 0:
        return _not_recorded("accuracy.unclassified_defect", "accuracy", "未分类缺陷",
                             "缺陷类型记录中未分类的比例。",
                             "该版本没有缺陷类型记录", references=[CATOLINO],
                             thresholds={"passAt": 0.2, "attentionAt": 0.4})
    note = "；".join(part for part in (
        f"规则 {summary.get('rule')}" if summary.get("rule") else None,
        f"来源 {summary.get('source')}" if summary.get("source") else None,
    ) if part) or None
    return _check(
        "accuracy.unclassified_defect", "accuracy", "未分类缺陷",
        "缺陷类型记录中未分类的比例。",
        hits=unclassified, total=total, pass_at=0.2, attention_at=0.4,
        examples=ctx.get("defect_examples") or [],
        references=[CATOLINO], note=note,
    )


def _accuracy(ctx):
    return [
        _fix_source_check(ctx),
        _entangled_check(ctx),
        _many_introductions_check(ctx),
        _defect_type_check(ctx),
    ]


def _has_field(ctx, name):
    return any(field["name"] == name for field in ctx.get("fields") or [])


def build_checks(ctx):
    """按完整性、一致性、准确性顺序返回全部检查项。"""
    checks = []
    checks.extend(_completeness(ctx))
    checks.extend(_consistency(ctx))
    checks.extend(_accuracy(ctx))
    return checks


def dimensions(checks):
    """把检查项分组为三个维度，并给出维度状态与状态计数。"""
    result = []
    for dimension_id, title in DIMENSIONS:
        items = [check for check in checks if check["dimension"] == dimension_id]
        summary = {PASS: 0, ATTENTION: 0, PROBLEM: 0, NOT_RECORDED: 0}
        for check in items:
            summary[check["status"]] = summary.get(check["status"], 0) + 1
        statuses = [check["status"] for check in items]
        recorded = [status for status in statuses if status != NOT_RECORDED]
        if not recorded:
            status = NOT_RECORDED
        else:
            status = max(recorded, key=lambda value: STATUS_ORDER[value])
        result.append({"id": dimension_id, "title": title, "status": status,
                       "summary": summary, "checks": items})
    return result


def compare_reports(current, source):
    """逐项比较两份报告；只返回两边都存在的检查。"""
    if current.get("schemaName") != source.get("schemaName"):
        return {
            "available": False,
            "sourceVersion": source.get("datasetVersion"),
            "sourceManifestSha256": source.get("manifestSha256"),
            "reason": "两个版本的字段规范不同，不能逐项比较",
            "checks": [],
            "dimensions": [],
        }
    source_checks = {check["id"]: check for check in source.get("checks") or []}
    items = []
    for check in current.get("checks") or []:
        other = source_checks.get(check["id"])
        if other is None:
            continue
        hits, source_hits = check.get("hits"), other.get("hits")
        ratio, source_ratio = check.get("ratio"), other.get("ratio")
        items.append({
            "id": check["id"],
            "dimension": check["dimension"],
            "sourceStatus": other.get("status"),
            "status": check.get("status"),
            "sourceHits": source_hits,
            "hits": hits,
            "deltaHits": (hits - source_hits) if isinstance(hits, int) and isinstance(source_hits, int) else None,
            "sourceRatio": source_ratio,
            "ratio": ratio,
            "deltaRatio": ((ratio - source_ratio)
                           if isinstance(ratio, (int, float)) and isinstance(source_ratio, (int, float))
                           else None),
        })
    dimensions = []
    for current_dimension in current.get("dimensions") or []:
        other = next((item for item in source.get("dimensions") or []
                      if item["id"] == current_dimension["id"]), None)
        dimensions.append({
            "id": current_dimension["id"],
            "title": current_dimension["title"],
            "sourceStatus": other.get("status") if other else None,
            "status": current_dimension["status"],
            "sourceSummary": other.get("summary") if other else None,
            "summary": current_dimension["summary"],
        })
    return {
        "available": True,
        "sourceVersion": source.get("datasetVersion"),
        "sourceManifestSha256": source.get("manifestSha256"),
        "reason": None,
        "checks": items,
        "dimensions": dimensions,
    }
