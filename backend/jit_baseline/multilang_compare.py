"""同批提交比较：只在成员、标签和测试规模一致时并列方法结果。"""
from __future__ import annotations

from pathlib import Path

from .config import BACKEND
from .multilang_runs import load_runs, read_metrics, select_run

LOCAL_VARIANT = "local-kamei14-git-v2"
DEFAULT_LANGUAGES = ("javascript", "typescript", "python", "c")
LOCAL_METHODS = ("kamei", "deepjit", "jitline")


def _artifact(path) -> str | None:
    if not path:
        return None
    try:
        return Path(path).resolve().relative_to(BACKEND.parent.resolve()).as_posix()
    except ValueError:
        return Path(path).name


def _metric(metrics: dict, name: str):
    value = metrics.get(name)
    if isinstance(value, dict):
        return value.get("value")
    return value


def _method_row(run: dict, metrics: dict) -> dict:
    commit = metrics.get("commit") or {}
    values = commit.get("metrics") or commit
    return {
        "method": run.get("method"),
        "runId": run.get("runId"),
        "runArtifact": _artifact(run.get("directory")),
        "datasetVariant": run.get("datasetVariant"),
        "methodVersion": (run.get("config") or {}).get("methodVersion"),
        "migration": bool((run.get("config") or {}).get("migration")),
        "authorProtocol": bool(run.get("authorProtocol")),
        "testMembers": commit.get("testMembers"),
        "testPositives": commit.get("testPositives"),
        "metrics": {
            "averagePrecision": _metric(values, "averagePrecision"),
            "rocAuc": _metric(values, "rocAuc"),
            "precision": _metric(values, "precision"),
            "recall": _metric(values, "recall"),
            "f1": _metric(values, "f1"),
            "recall20Loc": _metric(values, "recall20Loc"),
            "popt": _metric(values, "popt"),
            "ifa": _metric(values, "ifa"),
            "confusion": values.get("confusion"),
            "effort": values.get("effort"),
            "apNoInformation": (values.get("reference") or {}).get("apNoInformation"),
            "threshold": values.get("threshold"),
        },
    }


def _fingerprint(run: dict) -> dict:
    split = run.get("split") or {}
    counts = (split.get("partitionCounts") or {}).get("test") or {}
    return {
        "memberSha256": split.get("memberSha256"),
        "testRecords": counts.get("records"),
        "testPositives": counts.get("positives"),
    }


def compare_commits(runs_root: str | Path | None = None,
                    languages=DEFAULT_LANGUAGES) -> dict:
    runs = load_runs(runs_root)
    result = {}
    for language in languages:
        selected = {}
        missing = []
        for method in LOCAL_METHODS:
            run = select_run(runs, method, language, LOCAL_VARIANT)
            if run is None:
                missing.append(method)
            else:
                selected[method] = run
        if missing:
            result[language] = {
                "sameMembers": False,
                "available": False,
                "missingMethods": missing,
                "reason": ("缺少同数据版本的本地运行；作者权重/作者表结果不能替代"
                           if missing else None),
            }
            continue
        fingerprints = {method: _fingerprint(run)
                        for method, run in selected.items()}
        unique = {tuple(sorted(value.items())) for value in fingerprints.values()}
        same_members = len(unique) == 1
        methods = []
        for method in LOCAL_METHODS:
            methods.append(_method_row(selected[method],
                                       read_metrics(selected[method])))
        result[language] = {
            "available": True,
            "sameMembers": same_members,
            "fingerprints": fingerprints,
            "differences": ([] if same_members else [
                "方法运行的 memberSha256、测试记录数或正例数不一致"
            ]),
            "methods": methods,
        }
    return {
        "schema": "multilanguage-commit-comparison-v1",
        "sameBatchRule": ("只有相同 datasetVariant、memberSha256、测试记录数和"
                          "测试正例数的方法才并列；不排序、不计算综合分。"),
        "languages": result,
        "limitations": [
            "本地迁移使用本项目数据训练，不是作者协议复现。",
            "作者权重、作者表变体和 released 表成员不同，不进入本比较。",
            "单仓库结果不能声明跨项目泛化。",
            "Popt/Recall@20%LOC 未定义时保留原因为空，不填零。",
        ],
    }
