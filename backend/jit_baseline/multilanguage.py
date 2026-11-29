"""Seven-language JIT input inventory, evaluation and method coverage matrix."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .config import BACKEND
from .data import BaselineError, sha256
from .evaluation_matrix import load_dataset
from .metrics import evaluate as evaluate_metrics
from .ml.model import fit_model, predict_risks
from .multilang_languages import (LANGUAGE_LABELS, SUPPORTED_LANGUAGES,
                                  language_for_path)
from .research.line_candidates import _commit_metrics, _score_rows
from .splits import resolve_preset, split_records

REGISTRY = BACKEND / "jit_baseline" / "multilanguage_registry.json"
CAPABILITIES = BACKEND / "jit_baseline" / "multilanguage_capabilities.json"
SPLIT_PRESET = "temporal-70-15-15"
BASELINE_METHOD = "logistic-regression-l2-v1"
RANDOM_SEEDS = (42, 43, 44)


def load_registry(path: str | Path | None = None) -> dict:
    source = Path(path) if path is not None else REGISTRY
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError("MULTILANG_REGISTRY_INVALID", f"多语言 registry 不可读：{exc}") from exc
    if value.get("schema") != "multilanguage-jit-registry-v1":
        raise BaselineError("MULTILANG_REGISTRY_INVALID", "多语言 registry schema 不受支持")
    if set(value.get("languages") or {}) != set(SUPPORTED_LANGUAGES):
        raise BaselineError("MULTILANG_REGISTRY_INVALID", "registry 必须且只能声明七种已支持语言")
    return value


def load_capabilities(path: str | Path | None = None) -> dict:
    source = Path(path) if path is not None else CAPABILITIES
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID",
                            f"多语言能力摘要不可读：{exc}") from exc
    if value.get("schema") != "multilanguage-jit-capabilities-v1":
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID",
                            "多语言能力摘要 schema 不受支持")
    if not isinstance(value.get("languages"), list) or not isinstance(value.get("methods"), list):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID",
                            "多语言能力摘要缺少语言或方法列表")
    if value.get("selectableModels") != []:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID",
                            "多语言研究摘要不得声明可选模型")
    return value


def _resolve(path: str) -> Path:
    value = Path(path)
    return value if value.is_absolute() else BACKEND / value


def _manifest(entry: dict) -> Path:
    return _resolve(entry["manifest"])


def _candidate(entry: dict) -> Path:
    return _resolve(entry["candidatePath"])


def _candidate_summary(entry: dict, language: str) -> dict:
    path = _candidate(entry)
    sidecar = Path(str(path) + ".summary.json")
    if not path.is_file() or not sidecar.is_file():
        return {
            "status": "missing",
            "path": str(path),
            "reason": "完整候选 JSONL 或摘要不存在",
        }
    summary = json.loads(sidecar.read_text(encoding="utf-8"))
    language_candidates = 0
    language_positives = 0
    commits = set()
    positive_commits = set()
    valid_lines = 0
    derived_by_language = defaultdict(int)
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            row_language = language_for_path(
                str(row.get("path") or ""), hint=entry.get("languageHint"))
            derived_by_language[row_language] += 1
            if row_language != language:
                continue
            language_candidates += 1
            if row.get("side") == "new" and isinstance(row.get("line"), int) and row["line"] > 0:
                valid_lines += 1
            if row.get("labelStatus") == "positive":
                language_positives += 1
                positive_commits.add(row.get("commitId"))
            commits.add(row.get("commitId"))
    reported_by_language = summary.get("byLanguage") or {}
    summary.update({
        "status": "ready",
        "path": str(path),
        "sha256": sha256(path.read_bytes()),
        "reportedByLanguage": reported_by_language,
        "derivedByLanguage": dict(sorted(derived_by_language.items())),
        "languageClassification": {
            "rule": "path-extension-plus-registry-hint-v1",
            "headerHint": entry.get("languageHint"),
        },
        "reportedLanguageCandidates": reported_by_language.get(language, 0),
        "languageCandidates": language_candidates,
        "languagePositives": language_positives,
        "languageCommits": len(commits),
        "languageCommitsWithPositives": len(positive_commits),
        "mappedLineRatio": (valid_lines / language_candidates
                            if language_candidates else None),
    })
    return summary


def _dataset_entry(entry: dict, language: str) -> dict:
    manifest_path = _manifest(entry)
    result = {
        "language": language,
        "languageLabel": LANGUAGE_LABELS[language],
        "id": entry["id"],
        "url": entry.get("url"),
        "revision": entry.get("revision"),
        "manifest": str(manifest_path),
        "window": entry.get("window"),
        "license": entry.get("license"),
        "priorUse": entry.get("priorUse"),
        "languageHint": entry.get("languageHint"),
    }
    if not manifest_path.is_file():
        return {**result, "status": "missing", "reason": "数据集描述文件不存在"}
    try:
        loaded = load_dataset(manifest_path)
    except BaselineError as exc:
        return {**result, "status": "invalid", "reason": exc.code,
                "message": str(exc)}
    manifest = loaded["manifest"]
    collection = manifest.get("collection") or {}
    language_meta = collection.get("languages") or {}
    result.update({
        "status": "ready",
        "dataset": loaded["name"],
        "version": loaded["version"],
        "schema": loaded["schema"].name,
        "manifestSha256": loaded["manifestSha256"],
        "csvSha256": loaded["csvSha256"],
        "records": len(loaded["records"]),
        "positives": sum(record["label"] for record in loaded["records"]),
        "admission": loaded["admission"],
        "languageStatus": "recorded" if language_meta else "legacy-unrecorded",
        "recordedCommitLanguages": language_meta.get("commitLanguageCounts"),
        "recordedUnknownFiles": language_meta.get("unknownLanguageFiles"),
    })
    return result


def inventory(path: str | Path | None = None) -> dict:
    registry = load_registry(path)
    languages = {}
    for language in SUPPORTED_LANGUAGES:
        entries = []
        for entry in registry["languages"][language]["entries"]:
            dataset = _dataset_entry(entry, language)
            dataset["candidate"] = _candidate_summary(entry, language)
            entries.append(dataset)
        languages[language] = {
            "label": LANGUAGE_LABELS[language],
            "status": "ready" if any(item.get("status") == "ready" for item in entries)
                      else "unavailable",
            "entries": entries,
        }
    return {
        "schema": "multilanguage-inventory-v1",
        "frozenAt": registry.get("frozenAt"),
        "gates": registry["gates"],
        "languages": languages,
        "limitations": [
            "单仓库语言可以形成仓库内证据，但不能证明未见仓库泛化。",
            "历史已观察仓库不重新称为盲测。",
            "C/C++ 的 .h 文件使用显式 languageHint；未给 hint 时标为 other。",
            "未观测 SZZ 行不是已证实无缺陷行。",
        ],
    }


def _commit_baseline(entry: dict) -> dict:
    manifest_path = _manifest(entry)
    try:
        dataset = load_dataset(manifest_path)
    except BaselineError as exc:
        return {"status": "failed", "stage": "dataset", "code": exc.code, "message": str(exc)}
    try:
        split, boundaries, policy = split_records(dataset["records"], SPLIT_PRESET)
    except BaselineError as exc:
        return {"status": "failed", "stage": "split", "code": exc.code, "message": str(exc)}
    policy_view = {
        "id": policy["id"],
        "ratios": policy["ratios"],
        "memberSha256": policy.get("memberSha256"),
        "partitionCounts": policy.get("partitionCounts"),
        "boundaries": boundaries,
    }
    test_records = split["test"]
    if len({record["label"] for record in test_records}) < 2:
        return {"status": "failed", "stage": "evaluation",
                "code": "TEST_SINGLE_CLASS",
                "message": "测试分区只有单一标签，不能计算提交级排序指标",
                "split": policy_view}
    try:
        model = fit_model(split["train"], schema=dataset["schema"],
                          algorithm=BASELINE_METHOD)
        risks = predict_risks(model, test_records, dataset["schema"])
        metrics = evaluate_metrics([dict(record) for record in test_records],
                                   risks, "metric-set-v2")
    except Exception as exc:
        return {"status": "failed", "stage": "training",
                "code": getattr(exc, "code", type(exc).__name__),
                "message": str(exc), "split": policy_view}
    return {
        "status": "succeeded",
        "method": BASELINE_METHOD,
        "dataset": dataset["version"],
        "schema": dataset["schema"].name,
        "testMembers": len(test_records),
        "testPositives": sum(record["label"] for record in test_records),
        "split": policy_view,
        "metrics": metrics,
        "testPositivesGate": sum(record["label"] for record in test_records) >= 20,
    }


def _line_baselines(entry: dict, language: str, candidate: dict) -> dict:
    if candidate.get("status") != "ready":
        return {"status": "blocked", "reason": candidate.get("reason")}
    path = _candidate(entry)
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            row["language"] = language_for_path(
                str(row.get("path") or ""), hint=entry.get("languageHint"))
            if row["language"] == language:
                rows.append(row)
    if not rows:
        return {"status": "blocked", "reason": "没有该语言的候选行"}
    scorers = {}
    for scorer in ("structure-v1", "keyword-v1", "file-order-v1"):
        scorers[scorer] = _commit_metrics(rows, _score_rows(rows, scorer))
    for seed in RANDOM_SEEDS:
        scorers[f"random-{seed}"] = _commit_metrics(
            rows, _score_rows(rows, "random", seed=seed))
    return {
        "status": "succeeded",
        "candidates": len(rows),
        "positives": sum(row.get("labelStatus") == "positive" for row in rows),
        "commitsWithPositives": scorers["structure-v1"]["commitsWithPositive"],
        "scorers": scorers,
    }


def _author_evidence() -> dict:
    path = BACKEND.parent / "docs" / "evidence" / "add-author-method-reproduction" / "metrics-summary.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _line_shadow_evidence() -> dict:
    path = BACKEND / "artifacts" / "multilang" / "line-shadow-evaluation.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _comparison(evidence: dict, languages: dict, shadow: dict) -> dict:
    """只描述身份和差异，不把不同成员/候选拼成排名。"""
    kamei_sources = []
    for language, item in languages.items():
        for commit in item["commitBaseline"]:
            if commit.get("status") != "succeeded":
                continue
            kamei_sources.append({
                "language": language,
                "dataset": commit.get("dataset"),
                "testMembers": commit.get("testMembers"),
                "testPositives": commit.get("testPositives"),
                "memberSha256": (commit.get("split") or {}).get("memberSha256"),
            })

    def metric_group(name, source, samples, positives):
        return {
            "method": name,
            "source": source,
            "testMembers": samples,
            "testPositives": positives,
            "sameMembersAsKamei": False,
        }

    deepjit = evidence.get("deepjit") or {}
    jitline = (evidence.get("jitlineBaseline") or {}).get("commit") or {}
    jitfine = (evidence.get("jitfineSmoke") or {}).get("commit") or {}
    jitsmart = (evidence.get("jitsmartProjectSmoke") or {}).get("commit") or {}
    commit_methods = [
        {"method": "kamei", "source": "local seven-language temporal test split",
         "sameMembersAsKamei": True, "members": kamei_sources},
        metric_group("deepjit", "author OpenStack weights + author test snapshot",
                     deepjit.get("samples"), deepjit.get("positives")),
        metric_group("jitline", "JIT-Fine fixed JIT-Defect4J baseline variant",
                     jitline.get("samples"), jitline.get("positives")),
        metric_group("jitfine", "CPU smoke split", jitfine.get("samples"),
                     jitfine.get("positives")),
        metric_group("jitsmart", "CPU project/cross-project smoke split",
                     jitsmart.get("samples"), jitsmart.get("positives")),
    ]
    line_outputs = [
        {"method": "kamei", "lineOutput": False, "reason": "方法只提供提交预测"},
        {"method": "deepjit", "lineOutput": False, "reason": "方法只提供提交预测"},
    ]
    for name, key in (("jitline", "jitlineBaseline"), ("jitfine", "jitfineSmoke"),
                      ("jitsmart", "jitsmartProjectSmoke")):
        line = ((evidence.get(key) or {}).get("line")) or {}
        line_outputs.append({
            "method": name,
            "lineOutput": bool(line),
            "lineUnit": "author table index (Git line unavailable)",
            "samples": line.get("samples"),
            "positives": line.get("positives"),
            "candidateIdentity": "author-table",
        })
    if shadow:
        for entry in shadow.get("inputs") or []:
            line_outputs.append({
                "method": "frozen-line-research-model",
                "lineOutput": True,
                "repo": entry.get("repo"),
                "candidateSha256": entry.get("sha256"),
                "samples": entry.get("supportedRows"),
                "positives": (entry.get("scorers") or {}).get("model", {}).get("positives"),
                "candidateIdentity": "introduced-added-lines-v1",
                "thresholdEligible": entry.get("thresholdEligible"),
            })
    return {
        "commit": {
            "directlyComparable": False,
            "reason": "Kamei 使用本项目七语言时间测试成员；其他方法使用作者 OpenStack、"
                      "JIT-Defect4J 表或 CPU 小样本，成员、标签和候选总体均不同。",
            "methods": commit_methods,
            "differences": [
                "Kamei 七个语言分别使用本地固定 revision 与 temporal-70-15-15 测试成员。",
                "DeepJIT 使用作者 OpenStack 权重与作者测试快照，未重训 25 epoch。",
                "JITLine 使用 JIT-Fine 固定表变体；作者 train/test pickle 缺失。",
                "JIT-Fine/JIT-Smart 只有 CPU 真实小跑，未完成作者 50 epoch 协议。",
                "这些差异足以拒绝跨方法统一排名，不能把任意最高分写成最佳方法。",
            ],
        },
        "line": {
            "directlyComparable": False,
            "reason": "作者行表只有文件和表内索引；本项目候选使用真实 Git 新侧行号。"
                      "二者不是同一候选总体，且当前冻结行模型只支持 JavaScript/TypeScript。",
            "methods": line_outputs,
            "frozenModelGate": (shadow.get("summary") or {}),
            "differences": [
                "JITLine/JIT-Fine/JIT-Smart 行单位是作者表索引，不能冒充真实 Git 行号。",
                "当前冻结行模型覆盖 express/vue-core 的完整 diff 候选，未覆盖 Java/C/C++/Go/Python。",
                "未观测 SZZ 行不是已证实无缺陷行；没有共同可评分集合时不计算统一 Recall@K。",
            ],
        },
    }


def _method_cell(method: str, language: str, dataset: dict, commit: dict,
                 line: dict, evidence: dict) -> dict:
    is_java = language == "java"
    common = {
        "method": method,
        "language": language,
        "material": dataset.get("status") == "ready",
        "inputContract": False,
        "dependencies": False,
        "realSmoke": False,
        "authorProtocol": False,
        "formalEvaluation": False,
        "commitOutput": False,
        "lineOutput": False,
        "blocker": None,
        "lineBlocker": None,
    }
    if method == "kamei":
        common.update({
            "inputContract": dataset.get("status") == "ready",
            "dependencies": commit.get("status") == "succeeded",
            "realSmoke": commit.get("status") == "succeeded",
            "commitOutput": commit.get("status") == "succeeded",
            "formalEvaluation": bool(commit.get("status") == "succeeded"
                                     and commit.get("testPositivesGate")),
            "blocker": None if commit.get("status") == "succeeded"
                       else commit.get("message") or commit.get("reason"),
            "lineBlocker": "方法只提供提交预测",
        })
        return common
    if is_java:
        common["inputContract"] = True
        common["dependencies"] = True
        common["realSmoke"] = True
        common["authorProtocol"] = method == "deepjit"
        common["commitOutput"] = True
        common["lineOutput"] = method in ("jitline", "jitfine", "jitsmart")
        if method == "jitline":
            common["blocker"] = "作者 train/test pickle 缺失；使用 JIT-Fine 固定数据替代"
        elif method in ("jitfine", "jitsmart"):
            common["blocker"] = "CPU 无 GPU；仅真实小跑，50 epoch 未完成"
        elif method == "deepjit":
            common["blocker"] = "作者权重推理完成；25 epoch 训练未复跑"
        else:
            common["blocker"] = None
        if not common["lineOutput"]:
            common["lineBlocker"] = "方法只提供提交预测"
    else:
        common["blocker"] = f"没有 {LANGUAGE_LABELS[language]} 兼容的已迁移方法输入/编码器/权重"
        if method == "jitline":
            common["blocker"] = f"没有 {LANGUAGE_LABELS[language]} 兼容的词袋与行标签输入"
        elif method == "deepjit":
            common["blocker"] = f"没有 {LANGUAGE_LABELS[language]} 兼容的 DeepJIT 词典与权重"
        elif method in ("jitfine", "jitsmart"):
            common["blocker"] = f"没有 {LANGUAGE_LABELS[language]} 兼容的 CodeBERT 微调数据/产物"
        common["lineBlocker"] = common["blocker"]
    if not common["material"]:
        common["status"] = "material-blocked"
    elif not common["inputContract"]:
        common["status"] = "input-blocked"
    elif not common["dependencies"]:
        common["status"] = "dependency-blocked"
    elif common["formalEvaluation"]:
        common["status"] = "formal-evaluation"
    elif common["authorProtocol"]:
        common["status"] = "author-protocol-only"
    elif common["realSmoke"]:
        common["status"] = "smoke-run-only"
    else:
        common["status"] = "implemented-not-run"
    return common


def evaluate_registry(path: str | Path | None = None, output: str | Path | None = None) -> dict:
    registry = load_registry(path)
    inv = inventory(path)
    evidence = _author_evidence()
    shadow = _line_shadow_evidence()
    languages = {}
    cells = []
    for language in SUPPORTED_LANGUAGES:
        entries = inv["languages"][language]["entries"]
        commits = []
        lines = []
        for entry, dataset in zip(registry["languages"][language]["entries"], entries,
                                  strict=True):
            commits.append(_commit_baseline(entry))
            lines.append(_line_baselines(entry, language, dataset["candidate"]))
        languages[language] = {
            "label": LANGUAGE_LABELS[language],
            "datasets": entries,
            "commitBaseline": commits,
            "lineBaselines": lines,
            "singleRepository": len(entries) == 1,
            "formalRepositoryGate": len(entries) >= registry["gates"]["minimumRepositoriesForGeneralization"],
        }
        for method in ("kamei", "deepjit", "jitline", "jitfine", "jitsmart"):
            dataset = entries[0]
            cell = _method_cell(method, language, dataset, commits[0], lines[0], evidence)
            if method == "kamei" and commits[0].get("status") == "succeeded":
                cell["metrics"] = commits[0].get("metrics")
            if method in ("jitline", "jitfine", "jitsmart") and language == "java":
                cell["lineMetrics"] = lines[0] if lines else None
            cells.append(cell)
    report = {
        "schema": "multilanguage-jit-evaluation-v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "registry": str(Path(path).resolve()) if path else str(REGISTRY),
        "gates": registry["gates"],
        "inventory": inv,
        "languages": languages,
        "methodMatrix": cells,
        "methodMatrixShape": {"methods": 5, "languages": 7, "cells": len(cells)},
        "comparison": _comparison(evidence, languages, shadow),
        "summary": {
            "languagesWithData": sum(item["status"] == "ready" for item in inv["languages"].values()),
            "languagesWithCommitBaseline": sum(
                any(entry.get("status") == "succeeded" for entry in item["commitBaseline"])
                for item in languages.values()),
            "languagesWithLineBaseline": sum(
                any(entry.get("status") == "succeeded" for entry in item["lineBaselines"])
                for item in languages.values()),
            "cellsRun": sum(cell.get("realSmoke") for cell in cells),
            "cellsBlocked": sum(not cell.get("inputContract") for cell in cells),
        },
        "limitations": [
            "提交级和行级指标只在各语言仓库内部形成；不同语言不排名。",
            "所有语言当前都只有一个有效仓库，不能声明未见仓库泛化。",
            "Kamei 结果只是统一表格基线，不是 Kamei 作者原论文复现。",
            "深度/行级作者方法只在 Java 作者输入上有真实小跑；其他语言是明确阻塞。",
            "Go cobra 仅 11 个成熟正例，即使运行成功也只能视为探索性。",
            "C/C++ .h 文件按 registry languageHint 归属；旧描述未记录语言时明确显示。",
        ],
    }
    if output is not None:
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
    return report
