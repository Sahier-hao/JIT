"""从真实运行目录派生 35 格方法矩阵，并执行冻结门槛。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .config import BACKEND
from .data import BaselineError
from .multilang_languages import LANGUAGE_LABELS, SUPPORTED_LANGUAGES
from .multilang_runs import (complete_run, fail_run, load_runs, register_author_run,
                             select_run, start_run, read_metrics)

METHODS = ("kamei", "deepjit", "jitline", "jitfine", "jitsmart")
AUTHOR_VARIANTS = {
    ("deepjit", "python"): "openstack-author",
    ("jitline", "java"): "jitfine-baseline",
    ("jitline", "python"): "released-openstack",
    ("jitline", "cpp"): "released-qt",
    ("jitfine", "java"): "jit-defect4j-author-input",
    ("jitsmart", "java"): "jit-defect4j-author-input",
}
LINE_METHODS = ("jitline", "jitfine", "jitsmart")


def _artifact(path: str | Path) -> str:
    try:
        return Path(path).resolve().relative_to(BACKEND.parent.resolve()).as_posix()
    except ValueError:
        return Path(path).name


def _gate(kind: str, payload: dict, gates: dict) -> dict:
    checks = []
    if kind == "commit":
        actual = int(payload.get("testPositives", payload.get("positives") or 0) or 0)
        samples = int(payload.get("testMembers", payload.get("samples") or 0) or 0)
        threshold = int(gates["minimumTestPositives"])
        checks.append({
            "name": "minimumTestPositives",
            "actual": actual,
            "threshold": threshold,
            "samples": samples,
            "passed": actual >= threshold,
        })
    else:
        positive_commits = int(
            payload.get("commitsWithPositives")
            or payload.get("commitsWithPositive")
            or (payload.get("coverage") or {}).get("explainedCommits")
            or (payload.get("coverage") or {}).get("testPositiveCommits")
            or 0
        )
        candidates = int(
            payload.get("candidates")
            or (payload.get("coverage") or {}).get("explainedLines")
            or payload.get("samples")
            or 0
        )
        checks.extend([
            {
                "name": "minimumCommitsWithPositives",
                "actual": positive_commits,
                "threshold": int(gates["minimumCommitsWithPositives"]),
                "passed": positive_commits >= int(gates["minimumCommitsWithPositives"]),
            },
            {
                "name": "minimumCandidateLines",
                "actual": candidates,
                "threshold": int(gates["minimumCandidateLines"]),
                "passed": candidates >= int(gates["minimumCandidateLines"]),
            },
        ])
    return {"kind": kind, "checks": checks, "passed": all(item["passed"] for item in checks)}


def _repository_gate(repositories: int, gates: dict) -> dict:
    threshold = int(gates["minimumRepositoriesForGeneralization"])
    return {
        "name": "minimumRepositoriesForGeneralization",
        "actual": repositories,
        "threshold": threshold,
        "passed": repositories >= threshold,
    }


def _variant_runs(runs, method, language, selected):
    """Completed runs of the selected method variant, one per split member."""
    if not selected:
        return []
    variant = selected.get("datasetVariant")
    found = {}
    for run in runs:
        if (run.get("method") == method and run.get("language") == language
                and run.get("datasetVariant") == variant
                and run.get("status") == "completed"):
            key = (run.get("split") or {}).get("memberSha256") or run.get("runId")
            found.setdefault(key, run)
    return list(found.values())


def _run_repository_count(runs, method, language, selected) -> int:
    """Count distinct split members among runs of the selected method variant.

    A registered dataset is not evidence for a method cell.  Only runs that
    actually belong to the selected variant count toward the repository gate.
    """
    members = {
        (run.get("split") or {}).get("memberSha256")
        for run in _variant_runs(runs, method, language, selected)
        if (run.get("split") or {}).get("memberSha256")
    }
    return len(members)


def _line_payload(metrics: dict, method: str) -> dict:
    line = metrics.get("line") or {}
    return {
        **line,
        "lineMetricsSource": "method-output",
        "methodOutput": True,
        "lineUnit": "author-table-index",
        "gitLine": None,
        "gitLineReason": "author-table-has-line-index-but-no-git-line-number",
        "candidateIdentity": "author-table",
    }


def _commit_payload(metrics: dict, method: str) -> dict:
    if method == "deepjit":
        if "commit" in metrics:
            return metrics.get("commit") or {}
        inner = metrics.get("metrics") or metrics
        return {
            "testMembers": inner.get("samples"),
            "testPositives": inner.get("positives"),
            "metrics": inner,
        }
    if "commit" in metrics:
        return metrics.get("commit") or {}
    return metrics


def _cell_from_run(method: str, language: str, run: dict, dataset: dict,
                   gates: dict, repositories: int, repository_runs=None) -> dict:
    metrics = read_metrics(run)
    commit = _commit_payload(metrics, method)
    commit_gate = _gate("commit", commit, gates)
    repo_gate = _repository_gate(repositories, gates)
    repository_runs = repository_runs or [run]
    repository_results = []
    all_repository_commits_pass = True
    for item in repository_runs:
        item_metrics = metrics if item is run else read_metrics(item)
        item_commit = _commit_payload(item_metrics, method)
        item_gate = _gate("commit", item_commit, gates)
        all_repository_commits_pass = all_repository_commits_pass and item_gate["passed"]
        repository_results.append({
            "runId": item.get("runId"),
            "datasetId": (item.get("config") or {}).get("datasetId")
                         or item.get("datasetId"),
            "testMembers": item_commit.get("testMembers", item_commit.get("samples")),
            "testPositives": item_commit.get("testPositives", item_commit.get("positives")),
            "commitGate": item_gate,
        })
    line_gate = None
    author_line = None
    if method in LINE_METHODS:
        line = metrics.get("line") or {}
        line_gate = _gate("line", line, gates)
        if line:
            author_line = _line_payload(metrics, method)
    formal = bool(
        run.get("status") == "completed"
        and commit_gate["passed"]
        and all_repository_commits_pass
        and repo_gate["passed"]
        and (line_gate is None or line_gate["passed"])
    )
    if formal:
        status = "formal-evaluation"
    elif run.get("authorProtocol"):
        status = "author-protocol-run"
    elif run.get("smokeType") == "b":
        status = "author-input-run"
    else:
        status = "exploratory-run"
    line_output = bool(author_line)
    cell = {
        "method": method,
        "language": language,
        "datasetId": dataset.get("id"),
        "datasetVariant": run.get("datasetVariant"),
        "material": dataset.get("status") == "ready",
        "inputContract": True,
        "dependencies": True,
        "realSmoke": run.get("status") == "completed",
        "authorProtocol": bool(run.get("authorProtocol")),
        "messageOnly": bool(run.get("messageOnly")),
        "codeLevelAuthorProtocol": bool(run.get("codeLevelAuthorProtocol")),
        "migration": bool((run.get("config") or {}).get("migration")),
        "methodVersion": (run.get("config") or {}).get("methodVersion")
                          or run.get("methodVersion"),
        "formalEvaluation": formal,
        "evidenceLevel": "formal" if formal else "exploratory",
        "smokeType": run.get("smokeType"),
        "commitOutput": bool(commit),
        "lineOutput": line_output,
        "testMembers": commit.get("testMembers", commit.get("samples")),
        "testPositives": commit.get("testPositives", commit.get("positives")),
        "metrics": (commit.get("metrics")
                    if isinstance(commit.get("metrics"), dict) else commit) or None,
        "authorLineMetrics": author_line,
        "lineMetricsSource": "method-output" if line_output else None,
        "methodOutput": line_output,
        "lineBlocker": None if line_output else (
            "方法只提供提交预测" if method not in LINE_METHODS
            else "没有可用的作者行级运行"
        ),
        "blocker": run.get("blocker"),
        "runId": run.get("runId"),
        "runArtifact": _artifact(run["directory"]),
        "runScope": run.get("runScope"),
        "materialHashes": run.get("materialHashes") or {},
        "repositoryResults": repository_results,
        "formalGate": {
            "commit": commit_gate,
            "line": line_gate,
            "repositories": repo_gate,
            "allRepositoryCommitsPassed": all_repository_commits_pass,
            "passed": formal,
        },
        "status": status,
    }
    return cell


def _blocked_cell(method: str, language: str, dataset: dict, blocker: str,
                  *, line_output: bool = False, smoke_type: str = "c",
                  gates: dict, repositories: int) -> dict:
    return {
        "method": method,
        "language": language,
        "datasetId": dataset.get("id"),
        "datasetVariant": None,
        "material": dataset.get("status") == "ready",
        "inputContract": False,
        "dependencies": False,
        "realSmoke": False,
        "authorProtocol": False,
        "messageOnly": False,
        "codeLevelAuthorProtocol": False,
        "migration": False,
        "methodVersion": None,
        "formalEvaluation": False,
        "evidenceLevel": "blocked",
        "smokeType": smoke_type,
        "commitOutput": False,
        "lineOutput": False,
        "testMembers": None,
        "testPositives": None,
        "metrics": None,
        "authorLineMetrics": None,
        "lineMetricsSource": None,
        "methodOutput": False,
        "lineBlocker": blocker,
        "blocker": blocker,
        "runId": None,
        "runArtifact": None,
        "runScope": None,
        "materialHashes": {},
        "formalGate": {
            "commit": None,
            "line": None,
            "repositories": _repository_gate(repositories, gates),
            "passed": False,
        },
        "status": "blocked",
    }


def _blocker(method: str, language: str) -> str:
    label = LANGUAGE_LABELS[language]
    if method == "deepjit":
        if language == "java":
            return "DeepJIT 作者数据是 Python OpenStack；没有 Java 作者数据或本地迁移运行"
        return f"没有 {label} 的 DeepJIT 迁移运行；作者权重只覆盖 OpenStack 消息"
    if method == "jitline":
        if language == "java":
            return "JITLine 作者 train/test/dict pickle 缺失；JIT-Defect4J 变体运行未登记"
        if language == "python":
            return "JITLine released OpenStack 表运行未登记"
        if language == "cpp":
            return "JITLine released Qt 表运行未登记"
        return f"没有 {label} 的 JITLine 数据版本或本地 adapter 运行"
    if method in ("jitfine", "jitsmart"):
        if language == "java":
            return "作者数据 CPU 小跑运行未登记；50 epoch 作者协议未完成"
        return f"没有 {label} 的 CodeBERT 微调数据或本地 adapter 运行"
    return f"没有 {label} 的 {method} 运行"


def ensure_baseline_runs(registry: dict, inv: dict, runs_root: Path,
                         *, resume: bool = True) -> None:
    """为每语言提交基线与候选启发式基线生成或复用真实运行目录。"""
    from .multilanguage import (BASELINE_METHOD, RANDOM_SEEDS, SPLIT_PRESET,
                                _commit_baseline, _line_baselines)

    existing = load_runs(runs_root)
    for language in SUPPORTED_LANGUAGES:
        entries = inv["languages"][language]["entries"]
        registry_entries = registry["languages"][language]["entries"]
        for dataset, registry_entry in zip(entries, registry_entries, strict=True):
            run = None
            if resume:
                matching = [
                    item for item in existing
                    if item.get("method") == "kamei"
                    and item.get("language") == language
                    and item.get("datasetVariant") == "local-kamei14-git-v2"
                    and (item.get("config") or {}).get("datasetId") == dataset.get("id")
                ]
                run = select_run(matching, "kamei", language, "local-kamei14-git-v2")
            if run is None:
                result, predictions = _commit_baseline(registry_entry)
                material_hashes = {
                    "manifest": dataset.get("manifestSha256"),
                    "csv": dataset.get("csvSha256"),
                }
                record = start_run(
                    "kamei", language,
                    dataset_variant="local-kamei14-git-v2",
                    smoke_type="a", author_protocol=False,
                    material_hashes=material_hashes,
                    config={
                        "schema": dataset.get("schema"),
                        "algorithm": BASELINE_METHOD,
                        "splitPreset": SPLIT_PRESET,
                        "datasetId": dataset.get("id"),
                        "usage": "local unified Kamei14 table baseline, not author R script",
                    },
                    split=result.get("split") or {"kind": SPLIT_PRESET},
                    seed=42,
                    command=["multilang-evaluate", "baseline", language],
                    root=runs_root, resume=resume,
                )
                if result.get("status") == "succeeded":
                    complete_run(record, {
                        "schema": "multilang-commit-metrics-v1",
                        "commit": result,
                        "split": result.get("split"),
                    }, predictions=predictions, summary={
                        "testMembers": result.get("testMembers"),
                        "testPositives": result.get("testPositives"),
                    })
                else:
                    fail_run(record, result.get("code") or "BASELINE_FAILED",
                             result.get("message") or "提交基线失败")
            line_run = None
            if resume:
                matching = [
                    item for item in existing
                    if item.get("method") == "candidate-heuristic"
                    and item.get("language") == language
                    and item.get("datasetVariant") == "local-candidates-v1"
                    and ((item.get("config") or {}).get("datasetId") == dataset.get("id")
                         or (item.get("split") or {}).get("candidateSha256")
                         == dataset["candidate"].get("sha256"))
                ]
                line_run = select_run(matching, "candidate-heuristic", language,
                                      "local-candidates-v1")
            if line_run is None:
                line_result, line_predictions = _line_baselines(
                    registry_entry, language, dataset["candidate"])
                record = start_run(
                    "candidate-heuristic", language,
                    dataset_variant="local-candidates-v1",
                    smoke_type="a", author_protocol=False,
                    material_hashes={"candidate": dataset["candidate"].get("sha256")},
                    config={
                        "scorers": ["structure-v1", "keyword-v1", "file-order-v1",
                                    *[f"random-{seed}" for seed in RANDOM_SEEDS]],
                        "datasetId": dataset.get("id"),
                        "candidatePath": registry_entry.get("candidatePath"),
                        "usage": "candidate heuristic baselines, not method output",
                    },
                    split={"kind": "full-candidate",
                           "candidateSha256": dataset["candidate"].get("sha256")},
                    seed=42,
                    command=["multilang-evaluate", "line-baseline", language],
                    root=runs_root, resume=resume,
                )
                if line_result.get("status") == "succeeded":
                    complete_run(record, {
                        "schema": "multilang-line-metrics-v1",
                        **line_result,
                    }, line_predictions=line_predictions, summary={
                        "candidates": line_result.get("candidates"),
                        "positives": line_result.get("positives"),
                    })
                else:
                    fail_run(record, "LINE_BASELINE_FAILED",
                             line_result.get("reason") or "候选基线失败")


def ensure_local_adapters(registry: dict, inv: dict, runs_root: Path,
                          *, resume: bool = True) -> None:
    """按 JavaScript → TypeScript → Python → C 顺序运行可用的本地迁移方法。

    当前只实现 JITLine 提交级迁移；C++/Go 保留为探索性或阻塞，不把迁移
    结果写成作者协议。
    """
    from .multilang_adapters import run_deepjit_local, run_jitline_local

    runs = load_runs(runs_root)
    for language in ("javascript", "typescript", "python", "c"):
        dataset = inv["languages"][language]["entries"][0]
        registry_entry = registry["languages"][language]["entries"][0]
        existing = (select_run(runs, "jitline", language, "local-kamei14-git-v2")
                    if resume else None)
        if existing is None:
            run_jitline_local(language, registry_entry, dataset, runs_root, resume=resume)
        if language != "python":
            deepjit = (select_run(runs, "deepjit", language, "local-kamei14-git-v2")
                       if resume else None)
            if deepjit is None:
                run_deepjit_local(language, registry_entry, dataset, runs_root,
                                  resume=resume)


def register_author_runs(runs_root: Path) -> None:
    """把已有作者运行登记到多语言运行目录；只登记完成的真实运行。"""
    sources = [BACKEND.parent / ".cache" / "author-repro" / "runs",
               BACKEND / ".cache" / "author-repro" / "runs",
               BACKEND / "artifacts" / "author-repro"]
    for source_root in sources:
        if not source_root.is_dir():
            continue
        for run_path in sorted(source_root.rglob("run.json")):
            try:
                record = json.loads(run_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if record.get("status") != "completed" or record.get("schema") != "author-repro-run-v1":
                continue
            method = record.get("method")
            if method not in METHODS:
                continue
            variant = (record.get("config") or {}).get("variant")
            if method == "deepjit":
                language, dataset_variant = "python", "openstack-author"
            elif method == "jitline":
                mapping = {"jitfine-baseline": ("java", "jitfine-baseline"),
                           "released-openstack": ("python", "released-openstack"),
                           "released-qt": ("cpp", "released-qt")}
                if variant not in mapping:
                    continue
                language, dataset_variant = mapping[variant]
            elif method in ("jitfine", "jitsmart"):
                language, dataset_variant = "java", "jit-defect4j-author-input"
            else:
                continue
            summary = record.get("summary") or {}
            commit = summary.get("commitMetrics") or summary.get("metrics") or {}
            line = summary.get("lineMetrics") or {}
            score = int(commit.get("samples") or 0) + int(line.get("samples") or 0)
            scope = ((record.get("config") or {}).get("testProject")
                     or summary.get("mode"))
            register_author_run(
                run_path.parent, method=method, language=language,
                dataset_variant=dataset_variant, smoke_type="b",
                author_protocol=method == "deepjit",
                material_hashes=record.get("materialHashes") or {},
                config=record.get("config") or {},
                split=record.get("split") or {},
                seed=int(record.get("seed") or 42),
                message_only=method == "deepjit",
                code_level_author_protocol=False,
                blocker=("OpenStack code 列全部是占位串 `added _ code removed _ code`；"
                         "作者权重只消费提交消息"
                         if method == "deepjit" else None),
                evidence_score=score,
                run_scope=str(scope) if scope else None,
                root=runs_root,
            )


def evaluate_with_runs(path=None, output=None, runs_root: Path | None = None,
                       *, resume: bool = True) -> dict:
    from .multilanguage import (BASELINE_METHOD, _author_evidence, _comparison,
                                _line_shadow_evidence, inventory, load_registry)

    registry = load_registry(path)
    inv = inventory(path)
    root = Path(runs_root) if runs_root is not None else (
        BACKEND / "artifacts" / "multilang" / "runs")
    ensure_baseline_runs(registry, inv, root, resume=resume)
    ensure_local_adapters(registry, inv, root, resume=resume)
    register_author_runs(root)
    runs = load_runs(root)
    gates = registry["gates"]

    languages = {}
    cells = []
    for language in SUPPORTED_LANGUAGES:
        entries = inv["languages"][language]["entries"]
        repositories = len(entries)
        commit_runs = [run for run in runs
                       if run.get("method") == "kamei"
                       and run.get("language") == language]
        line_runs = [run for run in runs
                     if run.get("method") == "candidate-heuristic"
                     and run.get("language") == language]
        commit_baselines = []
        line_baselines = []
        for run in commit_runs:
            metrics = read_metrics(run)
            commit_baselines.append(metrics.get("commit") or {})
        for run in line_runs:
            metrics = read_metrics(run)
            line_gate = _gate("line", metrics, gates)
            repo_gate = _repository_gate(repositories, gates)
            formal = bool(line_gate["passed"] and repo_gate["passed"])
            line_baselines.append({
                "status": metrics.get("status", "succeeded"),
                "candidates": metrics.get("candidates"),
                "positives": metrics.get("positives"),
                "commitsWithPositives": metrics.get("commitsWithPositives"),
                "lineMetricsSource": "candidate-heuristic-baselines",
                "methodOutput": False,
                "evidenceLevel": "formal" if formal else "exploratory",
                "formalGate": {
                    "line": line_gate,
                    "repositories": repo_gate,
                    "passed": formal,
                },
                "scorers": metrics.get("scorers"),
                "runId": run.get("runId"),
                "runArtifact": _artifact(run["directory"]),
            })
        languages[language] = {
            "label": LANGUAGE_LABELS[language],
            "datasets": entries,
            "commitBaseline": commit_baselines,
            "lineBaselines": line_baselines,
            "singleRepository": repositories == 1,
            "formalRepositoryGate": repositories >= gates["minimumRepositoriesForGeneralization"],
            "repositoryCount": repositories,
        }
        for method in METHODS:
            variant = AUTHOR_VARIANTS.get((method, language))
            run = select_run(runs, method, language, variant)
            if run is None and method == "kamei":
                run = select_run(runs, "kamei", language, "local-kamei14-git-v2")
            if run is None:
                cell = _blocked_cell(
                    method, language, entries[0], _blocker(method, language),
                    line_output=method in LINE_METHODS,
                    gates=gates, repositories=0,
                )
            else:
                variant_runs = _variant_runs(runs, method, language, run)
                cell = _cell_from_run(method, language, run, entries[0],
                                      gates, _run_repository_count(runs, method, language, run),
                                      variant_runs)
            cells.append(cell)
    report = {
        "schema": "multilanguage-jit-evaluation-v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "registry": str(Path(path).resolve()) if path else str(
            BACKEND / "jit_baseline" / "multilanguage_registry.json"),
        "runsRoot": _artifact(root),
        "gates": gates,
        "inventory": inv,
        "languages": languages,
        "methodMatrix": cells,
        "methodMatrixShape": {"methods": 5, "languages": 7, "cells": len(cells)},
        "comparison": _comparison(_author_evidence(), languages,
                                  _line_shadow_evidence(), cells),
        "summary": {
            "languagesWithData": sum(item["status"] == "ready"
                                     for item in inv["languages"].values()),
            "languagesWithCommitBaseline": sum(
                bool(item["commitBaseline"]) for item in languages.values()),
            "languagesWithLineBaseline": sum(
                bool(item["lineBaselines"]) for item in languages.values()),
            "cellsRun": sum(bool(cell.get("runId")) for cell in cells),
            "cellsBlocked": sum(cell.get("smokeType") == "c" for cell in cells),
            "cellsFormal": sum(cell.get("formalEvaluation") for cell in cells),
            "cellsMessageOnly": sum(bool(cell.get("messageOnly")) for cell in cells),
        },
        "limitations": [
            "提交级和行级指标只在各语言仓库内部形成；不同语言不排名。",
            "所有语言当前都只有一个有效仓库，不能声明未见仓库泛化。",
            "Kamei 结果只是统一表格基线，不是 Kamei 作者原论文复现。",
            "DeepJIT 作者权重只消费 OpenStack 提交消息，代码列是占位串。",
            "JITLine 作者表行单位是文件与表内索引，不是真实 Git 行号。",
            "候选启发式基线不是 JITLine/JIT-Fine/JIT-Smart 的方法输出。",
            "Go cobra 含正例提交不足，行级结果只能视为探索性。",
            "C/C++ .h 文件按 registry languageHint 归属；旧描述未记录语言时明确显示。",
        ],
    }
    if output is not None:
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(
            report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
