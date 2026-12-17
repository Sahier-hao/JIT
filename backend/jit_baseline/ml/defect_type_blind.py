"""缺陷类型规则盲测样本：固定 revision 与成员，在未见样本上一次性对比 v1/v2。

盲测样本在规则冻结后生成并提交：成员取自固定 revision 下 v1 旁车的全部修复提交，
排除历史已用 SHA、历史数据集出现过的提交说明（规范化大小写、空白与句末句点）以及
重复 SHA/重复说明，不按类型抽样。对照只重放修复提交说明，先核对 v1 重放与冻结记录
一致；报告覆盖率、类型分布、迁移与新增命中，不把覆盖率当准确率，也不伪造人工标注。
运行后不得据结果回头调整规则。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

from ..errors import BaselineError
from . import defect_type_evaluation as evaluation
from . import defect_types
from .szz import commit_bodies

SAMPLE_FORMAT = "defect-type-blind-sample-v1"
COMPARISON_FORMAT = "defect-type-blind-comparison-v1"
ROLE = "blind-sample"
STRATEGY = ("取固定 revision 下 v1 类型记录的修复提交；排除指定历史提交 SHA、"
            "历史数据集出现过的提交说明与重复 SHA/说明；不按类型抽样，不参与规则调整")
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")


def _sha(record):
    value = str((record or {}).get("fixCommit") or "").strip()
    if not value:
        raise BaselineError("DATA_INVALID", "缺陷类型记录缺少修复提交 SHA")
    if not SHA_PATTERN.fullmatch(value):
        raise BaselineError("DATA_INVALID", f"修复提交不是 40 位 SHA：{value}")
    return value


def normalize_subject(text):
    """规范化提交说明用于重复检测：大小写、连续空白与句末句点不敏感。"""
    value = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return value.rstrip(".").strip()


def build_sample(manifest, records, *, excluded_shas=(), excluded_subjects=(),
                 excluded_source=None, excluded_subject_source=None):
    """从 v1 类型记录生成全量盲测样本；排除历史 SHA、历史说明与重复项。"""
    if not records:
        raise BaselineError("DATA_INVALID", "没有可用于盲测的类型记录")
    for record in records:
        if not isinstance(record, dict) or record.get("rule") != defect_types.RULE_V1:
            raise BaselineError(
                "DATA_INVALID", "盲测样本必须基于逐条声明 defect-type-rules-v1 的记录生成")
    revision = (manifest or {}).get("revision")
    if not isinstance(revision, str) or not SHA_PATTERN.fullmatch(revision):
        raise BaselineError("DATA_INVALID", "数据集描述缺少 40 位十六进制固定 revision")
    url = str((manifest or {}).get("url") or "")
    if not url.startswith(("https://", "http://")):
        raise BaselineError("DATA_INVALID", "盲测样本需要公开仓库地址")
    excluded = set()
    for sha in excluded_shas or ():
        text = str(sha or "").strip()
        if not SHA_PATTERN.fullmatch(text):
            raise BaselineError("DATA_INVALID", f"排除列表含非 40 位提交 SHA：{text}")
        excluded.add(text)
    excluded_messages = {normalize_subject(subject) for subject in excluded_subjects or ()}
    excluded_messages.discard("")
    unique, duplicates = {}, 0
    for record in records:
        sha = _sha(record)
        primary = record.get("primary")
        if primary not in defect_types.KEYS:
            raise BaselineError("DATA_INVALID", f"缺陷类型未登记：{primary}")
        if sha in unique:
            duplicates += 1
            continue
        unique[sha] = record
    seen_subjects = set()
    matched = matched_subjects = duplicate_subjects = 0
    items = []
    for sha in sorted(unique):
        record = unique[sha]
        if sha in excluded:
            matched += 1
            continue
        subject = normalize_subject(record.get("subject"))
        if subject and subject in excluded_messages:
            matched_subjects += 1
            continue
        if subject and subject in seen_subjects:
            duplicate_subjects += 1
            continue
        if subject:
            seen_subjects.add(subject)
        items.append({"sha": sha, "v1Primary": record["primary"]})
    if not items:
        raise BaselineError("DATA_INVALID", "盲测样本排除后没有可用修复提交")
    window = (manifest or {}).get("timeRange") or {}
    return {
        "format": SAMPLE_FORMAT,
        "role": ROLE,
        "rule": defect_types.RULE_V1,
        "strategy": STRATEGY,
        "population": len(items),
        "items": items,
        "exclusions": {
            "excludedShaList": len(excluded),
            "excludedSource": excluded_source,
            "matchedHistorical": matched,
            "duplicates": duplicates,
            "excludedSubjectList": len(excluded_messages),
            "excludedSubjectSource": excluded_subject_source,
            "matchedHistoricalSubjects": matched_subjects,
            "duplicateSubjects": duplicate_subjects,
        },
        "source": {
            "repository": url,
            "revision": revision,
            "schema": (manifest or {}).get("schemaName"),
            "sampleWindow": {"start": window.get("start"), "end": window.get("end")},
        },
    }


def verify_sample(document):
    """校验盲测样本格式、revision、成员与计数；返回原对象。"""
    if not isinstance(document, dict) or document.get("format") != SAMPLE_FORMAT:
        raise BaselineError("DATA_INVALID", "不是缺陷类型盲测样本文件")
    if document.get("role") != ROLE:
        raise BaselineError("DATA_INVALID", "盲测样本 role 无效")
    if document.get("rule") != defect_types.RULE_V1:
        raise BaselineError("DATA_INVALID", "盲测样本不是基于 defect-type-rules-v1 冻结")
    source = document.get("source")
    revision = source.get("revision") if isinstance(source, dict) else None
    if not isinstance(revision, str) or not SHA_PATTERN.fullmatch(revision):
        raise BaselineError("DATA_INVALID", "盲测样本缺少 40 位十六进制固定 revision")
    items = document.get("items")
    if not isinstance(items, list) or not items:
        raise BaselineError("DATA_INVALID", "盲测样本缺少成员列表")
    population = document.get("population")
    if not isinstance(population, int) or isinstance(population, bool) or population != len(items):
        raise BaselineError("DATA_INVALID", "盲测样本计数与成员列表不一致")
    seen = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("sha"), str):
            raise BaselineError("DATA_INVALID", "盲测样本含无效条目")
        if not SHA_PATTERN.fullmatch(item["sha"]):
            raise BaselineError("DATA_INVALID", "盲测样本含非 40 位提交 SHA")
        if item.get("v1Primary") not in defect_types.KEYS:
            raise BaselineError("DATA_INVALID", "盲测样本含未登记的 v1 类型")
        if item["sha"] in seen:
            raise BaselineError("DATA_INVALID", "盲测样本含重复提交")
        seen.add(item["sha"])
    return document


def load_sample(path):
    target = Path(path)
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError("INPUT_INVALID", f"盲测样本文件不可读：{target.name}") from exc
    return verify_sample(document)


def _counts(primaries):
    counts = {key: 0 for key in defect_types.KEYS}
    for primary in primaries:
        counts[primary if primary in counts else defect_types.UNCLASSIFIED] += 1
    classified = sum(counts[key] for key in defect_types.CLASSIFIABLE_KEYS)
    return {
        "counts": counts,
        "classified": classified,
        "unclassified": counts[defect_types.UNCLASSIFIED],
        "total": len(primaries),
        "unclassifiedRatio": (counts[defect_types.UNCLASSIFIED] / len(primaries)
                              if primaries else None),
    }


def _transition_list(matrix):
    return [
        {"from": source, "to": target, "count": matrix[source][target]}
        for source in defect_types.KEYS for target in defect_types.KEYS
        if matrix[source][target]
    ]


def _replay_provenance(rule):
    return {
        "status": "verified",
        "verified": True,
        "verifiedRule": rule,
        "declaredRule": None,
        "csvRule": None,
        "source": "rule-replay",
        "note": "预测类型由本次规则重放直接产生，规则版本与重放一致。",
    }


def compare_sample(sample, messages, *, annotations=None, strict=True):
    """在盲测样本上重放 v1/v2；messages 为 {sha: {subject, body}}。"""
    verify_sample(sample)
    items = sample["items"]
    replayed_v1, v2 = {}, {}
    transitions = {source: {target: 0 for target in defect_types.KEYS}
                   for source in defect_types.KEYS}
    changes, mismatches = [], []
    for item in items:
        sha = item["sha"]
        message = messages.get(sha)
        if message is None:
            raise BaselineError("INPUT_INVALID", f"盲测提交缺少提交说明：{sha}")
        subject = message.get("subject") or ""
        body = message.get("body") or ""
        v1_result = defect_types.classify_text(
            subject=subject, body=body, issue_metadata="unavailable",
            rule=defect_types.RULE_V1)
        v2_result = defect_types.classify_text(
            subject=subject, body=body, issue_metadata="unavailable",
            rule=defect_types.RULE_V2)
        stored = item["v1Primary"]
        base = v1_result["primary"]
        replayed_v1[sha] = base
        v2[sha] = v2_result["primary"]
        transitions[base][v2_result["primary"]] += 1
        if base != stored:
            mismatches.append({"sha": sha, "stored": stored, "replayed": base})
        if base != v2_result["primary"]:
            v1_words = {signal.get("word") for signal in v1_result["signals"]}
            v2_words = {signal.get("word") for signal in v2_result["signals"]}
            v1_pairs = {(signal.get("type"), signal.get("word"), signal.get("match"))
                        for signal in v1_result["signals"]}
            added_signals = [
                {"type": signal.get("type"), "word": signal.get("word"),
                 "match": signal.get("match")}
                for signal in v2_result["signals"]
                if (signal.get("type"), signal.get("word"), signal.get("match"))
                not in v1_pairs
            ]
            changes.append({
                "sha": sha,
                "subject": subject,
                "from": base,
                "frozenV1": stored,
                "to": v2_result["primary"],
                "addedWords": sorted(v2_words - v1_words),
                "v2Words": sorted(v2_words),
                "addedSignals": added_signals,
            })
    if mismatches and strict:
        raise BaselineError(
            "DATASET_INVALID",
            f"v1 重放与冻结记录不一致（{len(mismatches)} 条）；"
            "盲测对比只使用修复提交说明，不能把差异归因于 v2")

    frozen_counts = _counts([item["v1Primary"] for item in items])
    replayed_counts = _counts([replayed_v1[item["sha"]] for item in items])
    v2_counts = _counts([v2[item["sha"]] for item in items])
    newly_classified = [item["sha"] for item in items
                        if replayed_v1[item["sha"]] == defect_types.UNCLASSIFIED
                        and v2[item["sha"]] != defect_types.UNCLASSIFIED]
    newly_unclassified = [item["sha"] for item in items
                          if replayed_v1[item["sha"]] != defect_types.UNCLASSIFIED
                          and v2[item["sha"]] == defect_types.UNCLASSIFIED]
    ratio_change = None
    if (v2_counts["unclassifiedRatio"] is not None
            and replayed_counts["unclassifiedRatio"] is not None):
        ratio_change = v2_counts["unclassifiedRatio"] - replayed_counts["unclassifiedRatio"]
    report = {
        "format": COMPARISON_FORMAT,
        "datasetRole": ROLE,
        "ruleVersions": {"v1": defect_types.RULE_V1, "v2": defect_types.RULE_V2},
        "population": len(items),
        "v1": frozen_counts,
        "v1Replayed": replayed_counts,
        "v2": v2_counts,
        "delta": {
            "classified": v2_counts["classified"] - replayed_counts["classified"],
            "unclassified": v2_counts["unclassified"] - replayed_counts["unclassified"],
            "unclassifiedRatioChange": ratio_change,
            "newlyClassified": len(newly_classified),
            "newlyUnclassified": len(newly_unclassified),
            "typeChanged": sum(1 for item in items
                               if replayed_v1[item["sha"]] != defect_types.UNCLASSIFIED
                               and v2[item["sha"]] != defect_types.UNCLASSIFIED
                               and replayed_v1[item["sha"]] != v2[item["sha"]]),
            "unchanged": sum(1 for item in items
                             if replayed_v1[item["sha"]] == v2[item["sha"]]),
        },
        "transitions": _transition_list(transitions),
        "changes": changes,
        "v1Reproduced": {
            "matched": len(items) - len(mismatches),
            "mismatched": len(mismatches),
            "mismatches": mismatches,
        },
        "annotations": None,
        "notes": [
            "这是盲测样本上的规则覆盖率、类型分布与 v1→v2 规则一致性，不是准确率。",
            "样本在规则冻结后固定 revision 与固定成员一次性生成并提交；对照只运行一次，"
            "未据此调整规则。",
            "重放只使用修复提交说明；冻结记录若含 issue 信号且无法重建，v1 重放会不一致并拒绝对比。",
            "v2 先按 v1 判定，v1 已分类文本的主类型与置信档保持不变。",
            "未提供人工标注时不计算准确率，也不伪造人工类型。",
        ],
    }
    if annotations is not None:
        report["annotations"] = _annotation_comparison(sample, annotations, replayed_v1, v2)
    return report


def _annotation_comparison(sample, rows, v1_by_sha, v2_by_sha):
    member_shas = {item["sha"] for item in sample["items"]}
    selected = [row for row in rows
                if row.get("manualType") is not None and row["sha"] in member_shas]
    v1_pairs = [{"manualType": row["manualType"], "ruleType": v1_by_sha[row["sha"]]}
                for row in selected]
    v2_pairs = [{"manualType": row["manualType"], "ruleType": v2_by_sha[row["sha"]]}
                for row in selected]
    return {
        "annotatedBlind": len(selected),
        "v1": evaluation.evaluate_pairs(
            v1_pairs, rule=defect_types.RULE_V1,
            provenance=_replay_provenance(defect_types.RULE_V1)),
        "v2": evaluation.evaluate_pairs(
            v2_pairs, rule=defect_types.RULE_V2,
            provenance=_replay_provenance(defect_types.RULE_V2)),
    }


def _git(repo, args):
    command = ["git", "-c", "core.quotePath=false", *args]
    try:
        completed = subprocess.run(command, cwd=str(repo), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return completed.stdout if completed.returncode == 0 else None


def _git_ok(repo, args):
    command = ["git", "-c", "core.quotePath=false", *args]
    try:
        completed = subprocess.run(command, cwd=str(repo), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def compare_repository(sample_path, repo_path, *, annotations_path=None):
    """从固定 revision 的本地仓库读取盲测提交说明并对比 v1/v2。"""
    raw = Path(sample_path).read_bytes()
    sample = load_sample(sample_path)
    expected = (sample.get("source") or {}).get("revision")
    repository = Path(repo_path)
    if not repository.is_dir():
        raise BaselineError("REPOSITORY_UNAVAILABLE", "仓库路径不可用")
    resolved = _git(repository, ["rev-parse", "--verify", f"{expected}^{{commit}}"])
    if resolved is None:
        raise BaselineError("REPOSITORY_UNAVAILABLE", f"仓库中找不到固定 revision：{expected}")
    if resolved.strip() != expected:
        raise BaselineError("REPOSITORY_UNAVAILABLE", "仓库 revision 与盲测样本声明不一致")
    shas = [item["sha"] for item in sample["items"]]
    for sha in shas:
        if not _git_ok(repository, ["merge-base", "--is-ancestor", sha, expected]):
            raise BaselineError(
                "REPOSITORY_UNAVAILABLE", f"盲测提交不在固定 revision 历史内：{sha}")
    bodies = commit_bodies(repository, shas)
    messages, missing = {}, []
    for sha in shas:
        subject = _git(repository, ["show", "-s", "--format=%s", sha])
        body = bodies.get(sha) or ""
        if subject is None and not body:
            missing.append(sha)
            continue
        messages[sha] = {"subject": (subject or "").strip(), "body": body}
    if missing:
        raise BaselineError(
            "REPOSITORY_UNAVAILABLE",
            f"无法读取 {len(missing)} 个盲测提交（提交缺失或 git 执行失败）")
    annotations = None
    if annotations_path is not None:
        annotations = evaluation.read_annotations(annotations_path)
    report = compare_sample(sample, messages, annotations=annotations)
    report["source"] = {
        "repository": (sample.get("source") or {}).get("repository"),
        "revision": expected,
        "sampleFile": Path(sample_path).name,
        "sampleSha256": hashlib.sha256(raw).hexdigest(),
        "role": ROLE,
        "exclusions": sample.get("exclusions"),
    }
    return report
