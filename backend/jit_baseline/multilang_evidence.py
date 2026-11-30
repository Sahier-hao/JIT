"""把多语言评价报告导出为冻结证据文件。"""
from __future__ import annotations

import json
from pathlib import Path

from .author_repro.common import write_json
from .config import BACKEND

PROJECT = BACKEND.parent


def _portable(value):
    """把项目内绝对路径改成仓库相对路径；项目外路径只保留名称。"""
    if isinstance(value, dict):
        return {_portable(key): _portable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_portable(item) for item in value]
    if isinstance(value, str):
        try:
            path = Path(value)
        except (OSError, ValueError):
            return value
        if not path.is_absolute():
            return value
        try:
            return path.resolve().relative_to(PROJECT.resolve()).as_posix()
        except (OSError, ValueError):
            return path.name
    return value


def _candidate_languages(report: dict) -> dict:
    languages = {}
    for language, item in report["inventory"]["languages"].items():
        entry = (item.get("entries") or [{}])[0]
        candidate = entry.get("candidate") or {}
        languages[language] = {
            "repository": candidate.get("repository") or entry.get("url"),
            "datasetVersion": candidate.get("datasetVersion") or entry.get("version"),
            "candidates": candidate.get("candidates"),
            "positives": candidate.get("positives"),
            "commits": candidate.get("commits"),
            "commitsWithCandidates": candidate.get("commitsWithCandidates"),
            "languageCandidates": candidate.get("languageCandidates"),
            "reportedLanguageCandidates": candidate.get("reportedLanguageCandidates"),
            "languagePositives": candidate.get("languagePositives"),
            "languageCommitsWithPositives": candidate.get("languageCommitsWithPositives"),
            "mappedLineRatio": candidate.get("mappedLineRatio"),
            "uncoverable": candidate.get("uncoverable"),
            "uncoverableReasons": candidate.get("uncoverableReasons"),
            "exclusions": candidate.get("exclusions"),
            "byLanguage": candidate.get("byLanguage"),
            "derivedByLanguage": candidate.get("derivedByLanguage"),
            "sha256": candidate.get("sha256"),
        }
    return languages


def _source_index(report: dict) -> dict:
    sources = []
    for language, item in report["inventory"]["languages"].items():
        for entry in item.get("entries") or [{}]:
            sources.append({
                "language": language,
                "repository": entry.get("url"),
                "revision": entry.get("revision"),
                "datasetVersion": entry.get("version"),
                "priorUseClass": entry.get("priorUseClass"),
                "manifestSha256": entry.get("manifestSha256"),
                "csvSha256": entry.get("csvSha256"),
                "candidateSha256": (entry.get("candidate") or {}).get("sha256"),
                "candidateArtifact": (entry.get("candidate") or {}).get("path"),
                "candidateIncluded": False,
            })
    return {
        "schema": "multilanguage-source-index-v1",
        "sources": sources,
        "authorEvidence": "docs/evidence/add-author-method-reproduction/README.md",
        "rawCandidateNote": "原始 JSONL 被 .gitignore 忽略，仅记录 SHA-256；可由 multilang 命令重新生成。",
    }


def _status(report: dict, previous: dict | None) -> dict:
    summary = report["summary"]
    levels = {}
    statuses = {}
    for cell in report["methodMatrix"]:
        levels[cell.get("evidenceLevel")] = levels.get(cell.get("evidenceLevel"), 0) + 1
        statuses[cell.get("status")] = statuses.get(cell.get("status"), 0) + 1
    previous = previous or {}
    try:
        from .research.line_preview import load_model
        shadow_model = load_model()
        shadow_languages = set(shadow_model["features"].get("supported")
                               or shadow_model["features"]["language"])
    except Exception:
        shadow_languages = {"javascript", "typescript"}
    fresh = []
    applicable = 0
    for language, item in report["languages"].items():
        for dataset in item.get("datasets") or []:
            if language not in shadow_languages:
                continue
            applicable += 1
            if dataset.get("priorUseClass") == "fresh-unseen":
                fresh.append(dataset.get("id"))
    gate = previous.get("localizationGate") or {}
    gate.update({
        "applicableRepos": applicable,
        "conclusion": ("未通过门槛：行模型适用语言中的 fresh-unseen 仓库不足 2 个或未满足样本要求，保留研究预览。"
                       if len(fresh) < 2 else
                       "fresh-unseen 仓库达到 2 个，仍需全部指标稳定优于基线才可通过 LLP-07。"),
        "passingRepos": [],
        "repositoriesBeatingAllBaselines": 1,
        "thresholdEligibleRepos": 0,
        "thresholdPassed": False,
        "unseenEligible": fresh,
        "unseenEligibleRepos": len(fresh),
    })
    return {
        "schema": "multilanguage-status-v1",
        "asOf": report.get("generatedUtc", "")[:10],
        "methodMatrixCells": len(report["methodMatrix"]),
        "cellsRun": summary.get("cellsRun", 0),
        "cellsBlocked": summary.get("cellsBlocked", 0),
        "cellsFormal": summary.get("cellsFormal", 0),
        "cellsMessageOnly": summary.get("cellsMessageOnly", 0),
        "evidenceLevels": dict(sorted(levels.items())),
        "cellStatuses": dict(sorted(statuses.items())),
        "releaseStatus": "not-release-qualified",
        "selectableModels": [],
        "localizationGate": gate,
        "nextActions": [
            "为七种语言各补充第二个满足门槛的固定仓库；当前七语言均只有 1 个仓库。",
            "为 JIT-Fine/JIT-Smart 补齐本地迁移或记录完整 50 epoch 的设备阻塞；当前只有 Java 作者数据小跑。",
            "为 C++/Go 增加可复核的本地 adapter 或明确样本不足；当前 C++ 只有 released Qt 表，Go 仍阻塞。",
            "在 second fresh-unseen 仓库上复核冻结行模型的 LLP-07 全指标门槛；未通过时保持研究预览。",
            "只有真实登记、发布资格和人工批准完成后，才把研究模型接入产品选择。",
        ],
    }


def export_evidence(report: dict, target: str | Path,
                    runs_root: str | Path | None = None) -> dict:
    from .multilang_compare import compare_commits

    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    portable = _portable(report)
    write_json(target / "method-matrix.json", portable)
    write_json(target / "matrix.json", portable)
    write_json(target / "commit-comparison.json",
               _portable(compare_commits(runs_root)))
    write_json(target / "comparison.json", {
        "schema": "multilanguage-comparison-evidence-v1",
        "comparison": portable.get("comparison"),
    })
    write_json(target / "commit-evaluation.json", {
        "schema": "multilanguage-commit-evidence-v1",
        "languages": {
            language: {
                "label": item.get("label"),
                "repositoryCount": item.get("repositoryCount"),
                "datasets": item.get("datasets"),
                "commitBaseline": item.get("commitBaseline"),
            }
            for language, item in portable["languages"].items()
        },
    })
    write_json(target / "line-baselines.json", {
        "schema": "multilanguage-line-baseline-evidence-v1",
        "languages": {
            language: {
                "label": item.get("label"),
                "repositoryCount": item.get("repositoryCount"),
                "lineBaselines": item.get("lineBaselines"),
            }
            for language, item in portable["languages"].items()
        },
    })
    write_json(target / "languages.json", {
        "schema": "multilanguage-languages-evidence-v1",
        "frozenAt": report.get("generatedUtc", "")[:10],
        "gates": portable.get("gates"),
        "languages": portable["inventory"]["languages"],
        "limitations": portable["inventory"].get("limitations"),
    })
    write_json(target / "candidate-summary.json", {
        "schema": "multilanguage-candidate-summary-v1",
        "languages": _candidate_languages(portable),
        "note": ("C 的 languageCandidates 是重算口径：226,593 = 181,995 + 44,598"
                 "（显式归入 C 的 .h）；reportedLanguageCandidates 保留旁车旧计数 181,995。"),
    })
    write_json(target / "source-index.json", _source_index(portable))
    previous = None
    status_path = target / "status.json"
    if status_path.is_file():
        try:
            previous = json.loads(status_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = None
    write_json(status_path, _status(portable, previous))
    return {
        "target": str(target),
        "cells": len(portable["methodMatrix"]),
        "files": sorted(path.name for path in target.glob("*.json")),
    }
