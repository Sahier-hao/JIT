"""Seven-language JIT input inventory, evaluation and method coverage matrix."""
from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import BACKEND
from .data import BaselineError, sha256
from .evaluation_matrix import load_dataset
from .metrics import evaluate as evaluate_metrics
from .ml.model import fit_model, predict_risks
from .multilang_languages import LANGUAGE_LABELS, SUPPORTED_LANGUAGES, language_for_path
from .research.line_candidates import _commit_metrics, _score_rows
from .splits import split_records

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


_Text = Annotated[str, Field(min_length=1)]
_Count = Annotated[int, Field(ge=0)]
_Ratio = Annotated[float, Field(ge=0, le=1)]
_Duration = Annotated[float, Field(ge=0)]
_Revision = Annotated[str, Field(pattern=r"^[a-f0-9]{40,64}$")]


class _Evidence(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class _Method(_Evidence):
    method: _Text
    label: _Text
    status: Literal["completed", "failed", "not-run"]
    available: bool
    averagePrecision: _Ratio | None
    rocAuc: _Ratio | None
    recall20Loc: _Ratio | None
    popt: _Ratio | None
    seconds: _Duration | None
    records: _Count | None
    positives: _Count | None
    reason: str | None


class _Quality(_Evidence):
    completeness: _Text
    consistency: _Text
    accuracy: _Text


class _PullRequest(_Evidence):
    number: Annotated[int, Field(ge=1)]
    baseSha: _Revision
    headSha: _Revision
    scoredCommits: _Count
    totalCommits: _Count
    scoredLines: _Count
    filesWithLines: _Count


class _Repository(_Evidence):
    id: _Text
    language: _Text
    repository: _Text
    revision: _Revision
    datasetVersion: _Text
    window: _Text
    records: _Count
    positives: _Count
    eligibleRecords: _Count
    eligiblePositives: _Count
    testMembers: _Count
    testPositives: _Count
    textRecords: _Count
    textTruncated: _Count
    quality: _Quality
    pr: _PullRequest
    branchAnalysis: str | None
    predictionEvaluation: str | None
    totalSeconds: _Duration | None
    methods: list[_Method] = Field(min_length=1)
    limitations: list[_Text]
    rigor: dict | None = None


class _EndToEnd(_Evidence):
    schema_id: Literal["multilanguage-jit-e2e-evidence-v1"] = Field(alias="schema")
    validatedAt: _Text
    protocol: _Text
    repositories: list[_Repository] = Field(min_length=1)
    boundaries: list[_Text]


def _validate_end_to_end(evidence):
    try:
        entry = _EndToEnd.model_validate(evidence)
    except ValidationError as exc:
        field = ".".join(map(str, exc.errors(include_input=False)[0]["loc"]))
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", f"端到端证据字段无效：{field}") from exc
    for repo in entry.repositories:
        if any(m.status == "completed" and not m.available for m in repo.methods):
            raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "已完成的方法必须标记为可用")
        _validate_rigor(repo.rigor)
        if repo.rigor is not None:
            declared = {method.method for method in repo.methods}
            unknown = set(repo.rigor.get("methods") or {}) - declared
            if unknown:
                raise BaselineError("MULTILANG_CAPABILITIES_INVALID",
                                    "rigor 包含未在方法列表声明的方法")


_RIGOR_VERDICTS = {"better", "worse", "no-significant-difference", "insufficient-evidence"}


def _ratio_or_none(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


_RIGOR_METRICS = ("averagePrecision", "rocAuc", "recall20Loc", "popt")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(value)


def _rigor_interval(interval, where):
    if not isinstance(interval, dict):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", f"{where} 必须是对象")
    low, high = interval.get("low"), interval.get("high")
    if low is not None and not _ratio_or_none(low):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", f"{where}.low 必须在 0..1")
    if high is not None and not _ratio_or_none(high):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", f"{where}.high 必须在 0..1")
    if low is not None and high is not None and low > high:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", f"{where} 下界大于上界")
    if not _is_int(interval.get("validRuns")) or interval["validRuns"] < 0:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", f"{where}.validRuns 无效")


def _validate_rigor(rigor):
    if rigor is None:
        return
    if not isinstance(rigor, dict):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 必须是对象")
    if rigor.get("schema") != "multilanguage-jit-rigor-v1":
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor schema 不受支持")
    bootstrap = rigor.get("bootstrap")
    if not isinstance(bootstrap, dict):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 缺少 bootstrap 设置")
    if not _is_int(bootstrap.get("runs")) or bootstrap["runs"] != 1000:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor runs 必须为 1000")
    if not _is_int(bootstrap.get("seed")) or bootstrap["seed"] < 0:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor seed 无效")
    if bootstrap.get("confidence") != 0.95:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor confidence 必须为 0.95")
    intersection = rigor.get("intersection")
    if not isinstance(intersection, dict):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 缺少统一交集")
    members, positives = intersection.get("members"), intersection.get("positives")
    if not _is_int(members) or members < 1 or not _is_int(positives) \
            or not 1 <= positives < members:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 交集计数无效")
    member_sha = intersection.get("memberSha256")
    if not isinstance(member_sha, str) or not re.fullmatch(r"[a-f0-9]{64}", member_sha):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 成员哈希无效")
    limitations = rigor.get("limitations")
    if not isinstance(limitations, list) or not limitations \
            or any(not isinstance(item, str) or not item.strip() for item in limitations):
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 限制说明无效")
    methods = rigor.get("methods")
    if not isinstance(methods, dict) or not methods:
        raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 缺少方法结果")
    for method, value in methods.items():
        if not isinstance(method, str) or not method or not isinstance(value, dict):
            raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 方法结果无效")
        metrics = value.get("metrics")
        intervals = value.get("intervals")
        comparisons = value.get("comparisons")
        if not isinstance(metrics, dict) or set(metrics) != set(_RIGOR_METRICS):
            raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 指标集不完整")
        for name in _RIGOR_METRICS:
            if metrics[name] is not None and not _ratio_or_none(metrics[name]):
                raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 指标越界")
        if not isinstance(intervals, dict) or set(intervals) != set(_RIGOR_METRICS):
            raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 区间集不完整")
        for name in _RIGOR_METRICS:
            _rigor_interval(intervals[name], f"rigor.{method}.{name}")
        if not isinstance(comparisons, dict) or set(comparisons) != {"time", "random"}:
            raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 基线集不完整")
        for baseline, entries in comparisons.items():
            if not isinstance(entries, dict) or set(entries) != set(_RIGOR_METRICS):
                raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 配对指标不完整")
            for name, entry in entries.items():
                if not isinstance(entry, dict) \
                        or set(entry) != {"delta", "low", "high", "validRuns", "verdict"}:
                    raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 配对字段不完整")
                if entry["delta"] is not None and not _is_finite(entry["delta"]):
                    raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 配对差值无效")
                if entry["low"] is not None and not _is_finite(entry["low"]):
                    raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 配对下界无效")
                if entry["high"] is not None and not _is_finite(entry["high"]):
                    raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 配对上界无效")
                if entry["low"] is not None and entry["high"] is not None \
                        and entry["low"] > entry["high"]:
                    raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 配对下界大于上界")
                if not _is_int(entry["validRuns"]) or entry["validRuns"] < 0:
                    raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 配对次数无效")
                if entry["verdict"] not in _RIGOR_VERDICTS:
                    raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 结论无效")
        summary = value.get("comparisonSummary")
        if not isinstance(summary, str) or not summary.strip():
            raise BaselineError("MULTILANG_CAPABILITIES_INVALID", "rigor 缺少配对结论摘要")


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
    if "endToEndEvidence" in value:
        _validate_end_to_end(value["endToEndEvidence"])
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


def _commit_baseline(entry: dict) -> tuple[dict, list[dict]]:
    manifest_path = _manifest(entry)
    try:
        dataset = load_dataset(manifest_path)
    except BaselineError as exc:
        return {"status": "failed", "stage": "dataset", "code": exc.code,
                "message": str(exc)}, []
    try:
        split, boundaries, policy = split_records(dataset["records"], SPLIT_PRESET)
    except BaselineError as exc:
        return {"status": "failed", "stage": "split", "code": exc.code,
                "message": str(exc)}, []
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
                "split": policy_view}, []
    try:
        model = fit_model(split["train"], schema=dataset["schema"],
                          algorithm=BASELINE_METHOD)
        risks = predict_risks(model, test_records, dataset["schema"])
        metrics = evaluate_metrics([dict(record) for record in test_records],
                                   risks, "metric-set-v2")
    except Exception as exc:
        return {"status": "failed", "stage": "training",
                "code": getattr(exc, "code", type(exc).__name__),
                "message": str(exc), "split": policy_view}, []
    predictions = [
        {"commitId": record.get("id"), "label": int(record["label"]),
         "score": float(score)}
        for record, score in zip(test_records, risks, strict=True)
    ]
    return {
        "status": "succeeded",
        "method": BASELINE_METHOD,
        "dataset": dataset["version"],
        "schema": dataset["schema"].name,
        "manifestSha256": dataset["manifestSha256"],
        "csvSha256": dataset["csvSha256"],
        "testMembers": len(test_records),
        "testPositives": sum(record["label"] for record in test_records),
        "split": policy_view,
        "metrics": metrics,
        "testPositivesGate": sum(record["label"] for record in test_records) >= 20,
    }, predictions


def _line_baselines(entry: dict, language: str,
                    candidate: dict) -> tuple[dict, list[dict]]:
    if candidate.get("status") != "ready":
        return {"status": "blocked", "reason": candidate.get("reason")}, []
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
        return {"status": "blocked", "reason": "没有该语言的候选行"}, []
    scorers = {}
    structure_scores = _score_rows(rows, "structure-v1")
    scorers["structure-v1"] = _commit_metrics(rows, structure_scores)
    for scorer in ("keyword-v1", "file-order-v1"):
        scorers[scorer] = _commit_metrics(rows, _score_rows(rows, scorer))
    for seed in RANDOM_SEEDS:
        scorers[f"random-{seed}"] = _commit_metrics(
            rows, _score_rows(rows, "random", seed=seed))
    predictions = [
        {
            "commitId": row.get("commitId"),
            "path": row.get("path"),
            "side": row.get("side"),
            "line": row.get("line"),
            "score": float(structure_scores[row["id"]]),
            "labelStatus": row.get("labelStatus"),
        }
        for row in rows
    ]
    return {
        "status": "succeeded",
        "candidates": len(rows),
        "positives": sum(row.get("labelStatus") == "positive" for row in rows),
        "commitsWithPositives": scorers["structure-v1"]["commitsWithPositive"],
        "lineMetricsSource": "candidate-heuristic-baselines",
        "methodOutput": False,
        "scorers": scorers,
    }, predictions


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


def _comparison(evidence: dict, languages: dict, shadow: dict,
                cells: list[dict] | None = None) -> dict:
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

    if cells is not None:
        commit_methods = [{"method": "kamei",
                           "source": "local seven-language temporal test split",
                           "sameMembersAsKamei": True, "members": kamei_sources}]
        for cell in cells:
            if cell.get("method") == "kamei" or not cell.get("runId"):
                continue
            commit_methods.append({
                "method": cell.get("method"),
                "language": cell.get("language"),
                "source": cell.get("datasetVariant") or cell.get("runScope"),
                "runId": cell.get("runId"),
                "testMembers": cell.get("testMembers"),
                "testPositives": cell.get("testPositives"),
                "messageOnly": bool(cell.get("messageOnly")),
                "sameMembersAsKamei": False,
            })
        line_outputs = [
            {"method": "kamei", "lineOutput": False, "reason": "方法只提供提交预测"},
            {"method": "deepjit", "lineOutput": False, "reason": "方法只提供提交预测"},
        ]
        for cell in cells:
            line = cell.get("authorLineMetrics")
            if not line:
                continue
            line_outputs.append({
                "method": cell.get("method"),
                "language": cell.get("language"),
                "lineOutput": True,
                "lineMetricsSource": "method-output",
                "methodOutput": True,
                "lineUnit": "author-table-index",
                "gitLine": None,
                "samples": line.get("samples"),
                "positives": line.get("positives"),
                "candidateIdentity": "author-table",
                "runId": cell.get("runId"),
            })
        for language, item in languages.items():
            for baseline in item.get("lineBaselines") or []:
                line_outputs.append({
                    "method": "candidate-heuristic",
                    "language": language,
                    "lineOutput": True,
                    "lineMetricsSource": "candidate-heuristic-baselines",
                    "methodOutput": False,
                    "samples": baseline.get("candidates"),
                    "positives": baseline.get("positives"),
                    "candidateIdentity": "introduced-added-lines-v1",
                    "runId": baseline.get("runId"),
                })
    else:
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
                      "JIT-Defect4J 表、released 表或本地迁移切分，成员、标签和候选总体均不同。",
            "methods": commit_methods,
            "differences": [
                "Kamei 七个语言分别使用本地固定 revision 与 temporal-70-15-15 测试成员。",
                "DeepJIT 使用作者 OpenStack 权重与作者测试快照；代码列是占位串，只消费消息。",
                "JITLine 使用 JIT-Fine 固定表、released OpenStack/Qt 表或本地 adapter，原 pickle 缺失。",
                "JIT-Fine/JIT-Smart 只有 CPU 真实小跑，未完成作者 50 epoch 协议。",
                "本地 adapter 使用本项目数据训练，结果是迁移版本，不是作者协议复现。",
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
                "候选结构/关键词/文件顺序/随机分数是启发式基线，不是任何方法输出。",
                "当前冻结行模型覆盖 express/vue-core 的完整 diff 候选，未覆盖 Java/C/C++/Go/Python。",
                "未观测 SZZ 行不是已证实无缺陷行；没有共同可评分集合时不计算统一 Recall@K。",
            ],
        },
    }


def evaluate_registry(path: str | Path | None = None,
                      output: str | Path | None = None,
                      runs_root: str | Path | None = None,
                      *, resume: bool = True) -> dict:
    """从真实运行目录派生矩阵；运行目录契约见 `multilang_matrix`。"""
    from .multilang_matrix import evaluate_with_runs
    return evaluate_with_runs(path, output,
                              runs_root=Path(runs_root) if runs_root else None,
                              resume=resume)
