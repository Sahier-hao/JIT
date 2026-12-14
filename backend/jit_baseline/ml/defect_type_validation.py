"""缺陷类型开发验证集划分与 v1/v2 规则对照。

原 Commons CLI 36 条在最初分析时称为留出集，但剔除通用词 `bug` 候选时观察过它的命中并
据此决定了最终 v2，已参与规则选择，因此改为开发验证集，不能当作独立留出集或泛化收益
证据。划分只读取 v1 类型记录与固定种子：按「是否未分类」分层，层内按
`sha256('<seed>:<sha>')` 排序抽取。对比报告给的是覆盖率、类型分布与规则间一致性；
没有人工标注时不计算、也不声称准确率。独立盲测由 `defect_type_blind` 承担。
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

SPLIT_FORMAT = "defect-type-dev-validation-v1"
LEGACY_SPLIT_FORMAT = "defect-type-holdout-v1"
COMPARISON_FORMAT = "defect-type-dev-validation-comparison-v1"
DEFAULT_SEED = 20261214
DEFAULT_VALIDATION_FRACTION = 0.4
SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
STRATEGY = ("按 v1 主类型是否未分类分层；层内按 sha256('<seed>:<sha>') 升序抽取；"
            "该集合仅用于开发验证，不是独立留出集，不参与泛化收益宣称")
ROLE = "development-validation"


def _sha(record):
    value = str((record or {}).get("fixCommit") or "").strip()
    if not value:
        raise BaselineError("DATA_INVALID", "缺陷类型记录缺少修复提交 SHA")
    return value


def build_split(records, *, seed=DEFAULT_SEED,
                validation_fraction=DEFAULT_VALIDATION_FRACTION):
    """确定性划分；返回 dev/validation 的 SHA 与 v1 主类型。"""
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise BaselineError("INPUT_INVALID", "随机种子必须是整数")
    if (not isinstance(validation_fraction, (int, float))
            or isinstance(validation_fraction, bool)
            or not 0 < float(validation_fraction) < 1):
        raise BaselineError("INPUT_INVALID", "开发验证集比例必须在 0 与 1 之间")
    fraction = float(validation_fraction)
    entries = {}
    for record in records or []:
        sha = _sha(record)
        primary = (record or {}).get("primary")
        if primary not in defect_types.KEYS:
            raise BaselineError("DATA_INVALID", f"缺陷类型未登记：{primary}")
        if sha in entries:
            raise BaselineError("DATA_INVALID", f"修复提交重复：{sha}")
        entries[sha] = primary
    if len(entries) < 2:
        raise BaselineError("DATA_INVALID", "可用于划分的修复提交少于 2 个")

    strata = {"classified": [], "unclassified": []}
    for sha, primary in entries.items():
        strata["unclassified" if primary == defect_types.UNCLASSIFIED else "classified"].append(sha)
    dev, validation = [], []
    for shas in strata.values():
        ranked = sorted(shas, key=lambda sha: (
            hashlib.sha256(f"{seed}:{sha}".encode("utf-8")).hexdigest(), sha))
        count = int(len(ranked) * fraction + 0.5)
        if len(ranked) >= 2:
            count = min(max(count, 1), len(ranked) - 1)
        validation.extend(ranked[:count])
        dev.extend(ranked[count:])
    if not dev or not validation:
        raise BaselineError("DATA_INVALID", "样本过少，无法同时保留开发集与开发验证集")
    return {
        "format": SPLIT_FORMAT,
        "role": ROLE,
        "seed": seed,
        "validationFraction": fraction,
        "strategy": STRATEGY,
        "population": len(entries),
        "dev": {"count": len(dev), "items": _items(dev, entries)},
        "validation": {"count": len(validation), "items": _items(validation, entries)},
    }


def _items(shas, entries):
    return [{"sha": sha, "v1Primary": entries[sha]} for sha in sorted(shas)]


def split_document(manifest, records, *, seed=DEFAULT_SEED,
                   validation_fraction=DEFAULT_VALIDATION_FRACTION):
    """生成可冻结的划分文件；拒绝用 v2 或混合版本记录倒推 v1 开发验证集。"""
    if not records:
        raise BaselineError("DATA_INVALID", "没有可用于划分的类型记录")
    for record in records:
        if not isinstance(record, dict) or record.get("rule") != defect_types.RULE_V1:
            raise BaselineError(
                "DATA_INVALID", "开发验证集必须基于逐条声明 defect-type-rules-v1 的记录生成")
    revision = (manifest or {}).get("revision")
    if not isinstance(revision, str) or not SHA_PATTERN.fullmatch(revision):
        raise BaselineError("DATA_INVALID", "数据集描述缺少 40 位十六进制固定 revision")
    document = build_split(records, seed=seed, validation_fraction=validation_fraction)
    url = str((manifest or {}).get("url") or "")
    window = (manifest or {}).get("timeRange") or {}
    document["source"] = {
        "repository": url if url.startswith(("https://", "http://")) else None,
        "revision": revision,
        "schema": (manifest or {}).get("schemaName"),
        "sampleWindow": {"start": window.get("start"), "end": window.get("end")},
    }
    document["rule"] = defect_types.RULE_V1
    return document


def _validation_block(document):
    block = document.get("validation")
    if block is None and document.get("format") == LEGACY_SPLIT_FORMAT:
        block = document.get("holdout")
    return block


def verify_split(document):
    """校验冻结文件的结构、类型、计数、互斥与并集；兼容历史留出集文件读取。"""
    if (not isinstance(document, dict)
            or document.get("format") not in (SPLIT_FORMAT, LEGACY_SPLIT_FORMAT)):
        raise BaselineError("DATA_INVALID", "不是缺陷类型开发验证集文件")
    if document.get("rule") != defect_types.RULE_V1:
        raise BaselineError("DATA_INVALID", "开发验证集不是基于 defect-type-rules-v1 冻结")
    seed = document.get("seed")
    fraction = document.get("validationFraction", document.get("holdoutFraction"))
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise BaselineError("DATA_INVALID", "开发验证集种子无效")
    if (not isinstance(fraction, (int, float)) or isinstance(fraction, bool)
            or not 0 < float(fraction) < 1):
        raise BaselineError("DATA_INVALID", "开发验证集比例无效")
    source = document.get("source")
    revision = source.get("revision") if isinstance(source, dict) else None
    if not isinstance(revision, str) or not SHA_PATTERN.fullmatch(revision):
        raise BaselineError("DATA_INVALID", "开发验证集缺少 40 位十六进制固定 revision")
    population = document.get("population")
    if not isinstance(population, int) or isinstance(population, bool) or population < 2:
        raise BaselineError("DATA_INVALID", "开发验证集总体数量无效")
    seen = set()
    blocks = {"dev": document.get("dev"), "validation": _validation_block(document)}
    for name, block in blocks.items():
        if not isinstance(block, dict) or not isinstance(block.get("items"), list):
            raise BaselineError("DATA_INVALID", f"开发验证集缺少 {name} 列表")
        if not block["items"]:
            raise BaselineError("DATA_INVALID", f"{name} 不能为空")
        if block.get("count") != len(block["items"]):
            raise BaselineError("DATA_INVALID", f"{name} 计数与列表不一致")
        for item in block["items"]:
            if not isinstance(item, dict) or not isinstance(item.get("sha"), str):
                raise BaselineError("DATA_INVALID", f"{name} 含无效条目")
            if not SHA_PATTERN.fullmatch(item["sha"]):
                raise BaselineError("DATA_INVALID", f"{name} 含非 40 位提交 SHA")
            if item.get("v1Primary") not in defect_types.KEYS:
                raise BaselineError("DATA_INVALID", f"{name} 含未登记的 v1 类型")
            if item["sha"] in seen:
                raise BaselineError("DATA_INVALID", "dev 与开发验证集存在重复提交")
            seen.add(item["sha"])
    if len(seen) != population:
        raise BaselineError("DATA_INVALID", "dev 与开发验证集的并集与总体数量不一致")
    return document


def load_split(path):
    target = Path(path)
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError("INPUT_INVALID", f"开发验证集文件不可读：{target.name}") from exc
    return verify_split(document)


def split_shas(document):
    """返回开发集与开发验证集的全部提交 SHA；用于从新盲测样本中排除历史成员。"""
    verify_split(document)
    return ([item["sha"] for item in document["dev"]["items"]]
            + [item["sha"] for item in _validation_block(document)["items"]])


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


def compare_messages(split, messages, *, annotations=None, strict=True):
    """在开发验证集上重放 v1/v2；messages 为 {sha: {subject, body}}。

    重放只使用修复提交说明。若重放 v1 与冻结记录不一致（例如冻结记录含 issue
    信号），默认拒绝对比，避免把输入缺失误归因为 v2；`strict=False` 仅用于审计。
    """
    verify_split(split)
    items = _validation_block(split)["items"]
    replayed_v1, v2 = {}, {}
    transitions = {source: {target: 0 for target in defect_types.KEYS}
                   for source in defect_types.KEYS}
    changes, mismatches = [], []
    for item in items:
        sha = item["sha"]
        message = messages.get(sha)
        if message is None:
            raise BaselineError("INPUT_INVALID", f"开发验证提交缺少提交说明：{sha}")
        v1_result = defect_types.classify_text(
            subject=message.get("subject") or "", body=message.get("body") or "",
            issue_metadata="unavailable", rule=defect_types.RULE_V1)
        v2_result = defect_types.classify_text(
            subject=message.get("subject") or "", body=message.get("body") or "",
            issue_metadata="unavailable", rule=defect_types.RULE_V2)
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
            changes.append({
                "sha": sha,
                "subject": message.get("subject") or "",
                "from": base,
                "frozenV1": stored,
                "to": v2_result["primary"],
                "addedWords": sorted(v2_words - v1_words),
                "v2Words": sorted(v2_words),
            })
    if mismatches and strict:
        raise BaselineError(
            "DATASET_INVALID",
            f"v1 重放与冻结记录不一致（{len(mismatches)} 条）；"
            "开发验证对比只使用修复提交说明，不能把差异归因于 v2")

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
        ratio_change = (v2_counts["unclassifiedRatio"]
                        - replayed_counts["unclassifiedRatio"])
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
            "这是规则覆盖率、类型分布与 v1→v2 规则一致性，不是准确率。",
            "该集合是开发验证集：原 36 条在剔除 bug 候选时已被观察并参与规则选择，"
            "不是独立留出集，不能作为泛化收益证据。",
            "重放只使用修复提交说明；冻结记录若含 issue 信号且无法重建，v1 重放会不一致并拒绝对比。",
            "v2 先按 v1 判定，v1 已分类文本的主类型与置信档保持不变。",
            "人工标注可用时只统计已标注行，并单独报告样本数与未分类占比。",
        ],
    }
    if annotations is not None:
        report["annotations"] = _annotation_comparison(split, annotations, replayed_v1, v2)
    return report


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


def _annotation_comparison(split, rows, v1_by_sha, v2_by_sha):
    validation_shas = {item["sha"] for item in _validation_block(split)["items"]}
    selected = [row for row in rows
                if row.get("manualType") is not None and row["sha"] in validation_shas]
    v1_pairs = [{"manualType": row["manualType"], "ruleType": v1_by_sha[row["sha"]]}
                for row in selected]
    v2_pairs = [{"manualType": row["manualType"], "ruleType": v2_by_sha[row["sha"]]}
                for row in selected]
    return {
        "annotatedValidation": len(selected),
        "v1": evaluation.evaluate_pairs(
            v1_pairs, rule=defect_types.RULE_V1,
            provenance=_replay_provenance(defect_types.RULE_V1)),
        "v2": evaluation.evaluate_pairs(
            v2_pairs, rule=defect_types.RULE_V2,
            provenance=_replay_provenance(defect_types.RULE_V2)),
    }


def _run_git(repo, args):
    command = ["git", "-c", "core.quotePath=false", *args]
    try:
        return subprocess.run(command, cwd=str(repo), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git(repo, args):
    completed = _run_git(repo, args)
    return completed.stdout if completed is not None and completed.returncode == 0 else None


def _git_ok(repo, args):
    completed = _run_git(repo, args)
    return completed is not None and completed.returncode == 0


def compare_repository(split_path, repo_path, *, annotations_path=None):
    """从固定 revision 的本地仓库读取开发验证提交说明并对比 v1/v2。"""
    split = load_split(split_path)
    expected = (split.get("source") or {}).get("revision")
    if not isinstance(expected, str) or not expected:
        raise BaselineError("DATA_INVALID", "开发验证集没有固定 revision")
    repository = Path(repo_path)
    if not repository.is_dir():
        raise BaselineError("REPOSITORY_UNAVAILABLE", "仓库路径不可用")
    resolved = _git(repository, ["rev-parse", "--verify", f"{expected}^{{commit}}"])
    if resolved is None:
        raise BaselineError("REPOSITORY_UNAVAILABLE", f"仓库中找不到固定 revision：{expected}")
    if resolved.strip() != expected:
        raise BaselineError("REPOSITORY_UNAVAILABLE", "仓库 revision 与开发验证集声明不一致")
    shas = [item["sha"] for item in _validation_block(split)["items"]]
    for sha in shas:
        if not _git_ok(repository, ["merge-base", "--is-ancestor", sha, expected]):
            raise BaselineError(
                "REPOSITORY_UNAVAILABLE", f"开发验证提交不在固定 revision 历史内：{sha}")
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
            f"无法读取 {len(missing)} 个开发验证提交（提交缺失或 git 执行失败）")
    annotations = None
    if annotations_path is not None:
        annotations = evaluation.read_annotations(annotations_path)
    report = compare_messages(split, messages, annotations=annotations)
    report["source"] = {
        "repository": (split.get("source") or {}).get("repository"),
        "revision": expected,
        "validationFile": Path(split_path).name,
        "role": ROLE,
    }
    return report
