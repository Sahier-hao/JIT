#!/usr/bin/env python
"""复验 MLJ-16 端到端身份清单。

本脚本只读隔离验收产物：数据版本、文本旁车、模型产物与可选的登记库副本。
它用仓库后端的真实加载与切分实现重算 JITLine 文本过滤、独立重切分、与全量
测试分区的交集，并逐项核对 ``identities.json`` 中的身份、哈希和正例数。

用法（在本文件所在目录或任意目录执行均可）::

    # 基本复验：只需要隔离产物根目录
    python verify_identities.py --root <隔离产物根>

    # 同时核对登记库中的 modelId、runId、模型哈希与训练清单
    python verify_identities.py --root <隔离产物根> \
        --catalog <隔离产物根>/catalog.sqlite3

    # 指定后端目录或身份清单路径
    python verify_identities.py --root <隔离产物根> \
        --backend <仓库根>/backend --identities ./identities.json

    # 机器可读结果
    python verify_identities.py --root <隔离产物根> --json

隔离产物根应包含 ``datasets/``、``artifacts/``，并可包含 ``results/pr-meta.json``
与 ``catalog.sqlite3``。脚本不会写入隔离根；仅在系统临时目录生成重定位后的
数据描述副本，用于在产物整体搬移后仍能按根目录内的文件复验。

依赖：仓库后端的运行依赖（numpy、scikit-learn、torch 等，与训练产物一致）。
默认后端路径为本文件相对仓库根目录的 ``backend``，可用 ``--backend`` 覆盖。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sqlite3
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = "multilanguage-jit-e2e-identities-v1"
PARTITIONS = ("train", "validation", "test")
FILE_KEYS = ("file", "text", "labelStatusFile", "defectTypesFile")
PRESET = "temporal-70-15-15"
BOUNDARY_RATIOS = (0.70, 0.85)
LOCAL_PATH_PATTERN = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|/Users/|/home/")


def digest(blob: bytes) -> str:
    """返回字节串的 SHA-256 小写十六进制摘要。"""
    return hashlib.sha256(blob).hexdigest()


def member_hash(records: list[dict[str, Any]]) -> str:
    """按切分结果的顺序计算成员标识摘要。"""
    return digest("\n".join(record["id"] for record in records).encode("utf-8"))


def iso_time(epoch: int) -> str:
    """按切分策略将时间戳转换为 UTC 时间。"""
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总固定成员集的样本数、正例数和成员摘要。"""
    return {
        "records": len(records),
        "positives": sum(record["label"] for record in records),
        "memberSha256": member_hash(records),
    }


def partition_summary(split: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    """汇总三个分区及各自的时间范围。"""
    result: dict[str, dict[str, Any]] = {}
    for name in PARTITIONS:
        part = split[name]
        result[name] = {
            **summary(part),
            "start": part[0]["time"],
            "end": part[-1]["time"],
        }
    return result


class Checker:
    """收集所有不一致项并统一报告。"""

    def __init__(self) -> None:
        self.checked = 0
        self.failures: list[str] = []

    def equal(self, label: str, actual: Any, expected: Any) -> None:
        self.checked += 1
        if actual != expected:
            self.failures.append(f"{label}: 实际 {actual!r} != 期望 {expected!r}")

    def truth(self, label: str, condition: bool, detail: str = "") -> None:
        self.checked += 1
        if not condition:
            self.failures.append(f"{label}: {detail or '条件不成立'}")


def artifact_path(root: Path, relative: str) -> Path:
    """拒绝绝对路径及越出根目录的相对路径。"""
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"身份清单中的路径必须是根目录内的相对路径：{relative}")
    resolved = (root / candidate).resolve()
    if resolved != root.resolve() and root.resolve() not in resolved.parents:
        raise ValueError(f"路径逃出隔离根目录：{relative}")
    return resolved


def resolve_dataset_file(root: Path, declared: str) -> Path:
    """优先使用隔离目录中的数据副本，缺失时读取清单声明的文件。"""
    name = Path(declared).name
    matches = sorted((root / "datasets").glob(f"*/{name}"))
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"隔离根内存在多个同名数据文件：{name}")
    declared_path = Path(declared)
    if declared_path.is_file():
        return declared_path
    raise FileNotFoundError(f"隔离根内找不到数据文件：{name}")


def relocated_manifest(root: Path, manifest_path: Path, directory: Path) -> Path:
    """在临时目录重写清单副本中的旁车路径。"""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in FILE_KEYS:
        entry = manifest.get(key)
        if isinstance(entry, dict) and entry.get("path"):
            entry["path"] = str(resolve_dataset_file(root, entry["path"]))
    target = directory / manifest_path.name
    target.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return target


def load_backend(backend: Path) -> tuple[Callable[..., Any], Callable[..., Any], type[Exception]]:
    """加载仓库的文本处理、分区及错误类型。"""
    if not (backend / "jit_baseline").is_dir():
        raise SystemExit(f"找不到后端目录：{backend}；请用 --backend 指向仓库的 backend")
    sys.path.insert(0, str(backend))
    try:
        from jit_baseline.data import BaselineError
        from jit_baseline.research.text_dataset import dataset_rows
        from jit_baseline.splits import split_records
    except ImportError as exc:
        raise SystemExit(
            "后端依赖不可用，请使用安装过项目依赖的 Python 运行本脚本："
            f"{exc}"
        ) from exc
    return dataset_rows, split_records, BaselineError


def check_boundaries(
    checker: Checker,
    label: str,
    records: list[dict[str, Any]],
    boundaries: list[int],
    expected: dict[str, Any],
) -> None:
    """按去重时间戳复算切分边界。"""
    times = sorted({record["epoch"] for record in records})
    checker.equal(f"{label}.distinctTimestampGroups", len(times), expected["distinctTimestampGroups"])
    checker.equal(f"{label}.boundaryCount", len(boundaries), 2)
    for index, (fraction, boundary) in enumerate(zip(BOUNDARY_RATIOS, boundaries)):
        expected_index = math.floor(fraction * len(times))
        item = expected["boundaries"][index]
        checker.equal(f"{label}.boundaries[{index}].index", expected_index, item["index"])
        checker.equal(f"{label}.boundaries[{index}].epoch", boundary, item["epoch"])
        checker.equal(f"{label}.boundaries[{index}].iso", iso_time(boundary), item["iso"])
        checker.truth(
            f"{label}.boundaries[{index}].lookup",
            times[expected_index] == boundary,
            f"第 {expected_index} 个时间组是 {times[expected_index]}，不是 {boundary}",
        )


def check_partitions(
    checker: Checker,
    label: str,
    split: dict[str, list[dict[str, Any]]],
    expected: dict[str, Any],
) -> None:
    """核对各分区的样本、正例、摘要和时间范围。"""
    actual = partition_summary(split)
    for name in PARTITIONS:
        for key in ("records", "positives", "memberSha256", "start", "end"):
            checker.equal(f"{label}.{name}.{key}", actual[name][key], expected[name][key])


def check_manual_assignment(
    checker: Checker,
    label: str,
    records: list[dict[str, Any]],
    boundaries: list[int],
    expected: dict[str, Any],
) -> None:
    """根据时间边界重建分区并核对成员摘要。"""
    manual: dict[str, list[dict[str, Any]]] = {name: [] for name in PARTITIONS}
    for record in sorted(records, key=lambda item: (item["epoch"], item["id"])):
        if record["epoch"] < boundaries[0]:
            manual["train"].append(record)
        elif record["epoch"] < boundaries[1]:
            manual["validation"].append(record)
        else:
            manual["test"].append(record)
    for name in PARTITIONS:
        checker.equal(f"{label}.manual.{name}.records", len(manual[name]), expected[name]["records"])
        checker.equal(f"{label}.manual.{name}.memberSha256", member_hash(manual[name]), expected[name]["memberSha256"])


def check_repository(
    checker: Checker,
    root: Path,
    repo: dict[str, Any],
    dataset_rows: Callable[..., Any],
    split_records: Callable[..., Any],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    """复验单个仓库的身份和 JITLine 切分。"""
    repo_id = repo["id"]
    manifest_path = artifact_path(root, repo["manifestPath"])
    manifest_bytes = manifest_path.read_bytes()
    checker.equal(f"{repo_id}.manifestSha256", digest(manifest_bytes), repo["manifestSha256"])
    manifest = json.loads(manifest_bytes.decode("utf-8"))

    checker.equal(f"{repo_id}.url", manifest.get("url"), repo["url"])
    repository = (manifest.get("collection") or {}).get("repository") or {}
    branch = repository.get("branch") or repository.get("resolvedBranch")
    checker.equal(f"{repo_id}.branch", branch, repo["branch"])
    checker.equal(f"{repo_id}.revision", manifest.get("revision"), repo["revision"])
    checker.equal(f"{repo_id}.datasetVersion", manifest.get("version"), repo["datasetVersion"])

    data_file = resolve_dataset_file(root, manifest["file"]["path"])
    data_blob = data_file.read_bytes()
    checker.equal(f"{repo_id}.dataFileSha256", digest(data_blob), repo["dataFileSha256"])
    checker.equal(f"{repo_id}.manifest.file.sha256", digest(data_blob), manifest["file"]["sha256"])

    text_file = resolve_dataset_file(root, manifest["text"]["path"])
    checker.equal(f"{repo_id}.textSidecar.path", text_file.relative_to(root).as_posix(), repo["textSidecar"]["path"])
    text_blob = text_file.read_bytes()
    checker.equal(f"{repo_id}.textSidecar.sha256", digest(text_blob), repo["textSidecar"]["sha256"])
    text_lines = [line for line in text_blob.decode("utf-8").splitlines() if line.strip()]
    checker.equal(f"{repo_id}.textSidecar.records", len(text_lines), repo["textSidecar"]["records"])
    checker.equal(f"{repo_id}.textSidecar.truncated", manifest["text"].get("truncated", 0), repo["textSidecar"]["truncated"])
    checker.equal(f"{repo_id}.textSidecar.skippedFiles", manifest["text"].get("skippedFiles", 0), repo["textSidecar"]["skippedFiles"])

    batch_path = root / "results" / f"predict-{repo_id}.json"
    if batch_path.is_file():
        batch = json.loads(batch_path.read_text(encoding="utf-8"))["batch"]
        checker.equal(f"{repo_id}.prediction.datasetVersion", batch["datasetVersion"], repo["datasetVersion"])
        checker.equal(f"{repo_id}.prediction.memberSha256", batch["memberSha256"], repo["predictionMemberSha256"])

    pr_meta_path = root / "results" / "pr-meta.json"
    if pr_meta_path.is_file():
        pr_meta = json.loads(pr_meta_path.read_text(encoding="utf-8")).get(repo_id) or {}
        for key in ("number", "baseBranch", "baseSha", "headSha"):
            checker.equal(f"{repo_id}.pullRequest.{key}", pr_meta.get(key), repo["pullRequest"][key])

    with tempfile.TemporaryDirectory(prefix="jit-identities-") as directory:
        portable_manifest = relocated_manifest(root, manifest_path, Path(directory))
        dataset, rows, meta = dataset_rows(portable_manifest)

    full_records = dataset["records"]
    jit_records = [row["record"] for row in rows]
    full_split, full_boundaries, _ = split_records(full_records, PRESET)
    jit_split, jit_boundaries, _ = split_records(jit_records, PRESET)

    partition = repo["partition"]
    checker.equal(f"{repo_id}.full.eligibleRecords", len(full_records), partition["full"]["eligibleRecords"])
    checker.equal(f"{repo_id}.jitline.filteredRecords", len(jit_records), partition["jitline"]["filteredRecords"])
    checker.equal(f"{repo_id}.jitline.missingTextRecords", meta["missingText"], partition["jitline"]["missingTextRecords"])

    check_boundaries(checker, f"{repo_id}.full", full_records, full_boundaries, partition["full"])
    check_boundaries(checker, f"{repo_id}.jitline", jit_records, jit_boundaries, partition["jitline"])
    check_partitions(checker, f"{repo_id}.full", full_split, partition["full"]["partitions"])
    check_partitions(checker, f"{repo_id}.jitline", jit_split, partition["jitline"]["partitions"])
    check_manual_assignment(checker, f"{repo_id}.full", full_records, full_boundaries, partition["full"]["partitions"])
    check_manual_assignment(checker, f"{repo_id}.jitline", jit_records, jit_boundaries, partition["jitline"]["partitions"])

    full_test_ids = {record["id"] for record in full_split["test"]}
    jit_test = jit_split["test"]
    intersection = [record for record in jit_test if record["id"] in full_test_ids]
    expected_intersection = partition["intersection"]
    checker.equal(f"{repo_id}.intersection.records", len(intersection), expected_intersection["records"])
    checker.equal(f"{repo_id}.intersection.positives", sum(record["label"] for record in intersection), expected_intersection["positives"])
    checker.equal(f"{repo_id}.intersection.memberSha256", member_hash(intersection), expected_intersection["memberSha256"])
    checker.equal(
        f"{repo_id}.intersection.jitlineTestOnly",
        len({record["id"] for record in jit_test} - full_test_ids),
        expected_intersection["jitlineTestOnly"],
    )
    checker.equal(
        f"{repo_id}.intersection.fullTestOnly",
        len(full_test_ids - {record["id"] for record in jit_test}),
        expected_intersection["fullTestOnly"],
    )

    text_by_id = {row["record"]["id"]: row for row in rows}
    language_members: dict[str, list[dict[str, Any]]] = {}
    for record in full_split["test"]:
        row = text_by_id.get(record["id"])
        if row is None:
            continue
        for language in row["text"]["languages"]:
            language_members.setdefault(language, []).append(record)

    expected_methods = {method["method"]: method for method in repo["methods"]}
    checker.equal(f"{repo_id}.methodCount", len(repo["methods"]), 5)
    checker.equal(f"{repo_id}.methodIdsUnique", len(expected_methods), len(repo["methods"]))
    for method_id, method in expected_methods.items():
        model_path = artifact_path(root, method["modelFile"])
        checker.equal(f"{repo_id}.{method_id}.modelFile.exists", model_path.is_file(), True)
        checker.equal(f"{repo_id}.{method_id}.modelSha256", digest(model_path.read_bytes()), method["modelSha256"])
        checker.equal(f"{repo_id}.{method_id}.artifactKey", model_path.parent.name, method["artifactKey"])

        members = method["testMembers"]
        actual = summary(jit_split["test"] if members["partition"] == "jitline" else full_split["test"])
        for key in ("records", "positives", "memberSha256"):
            checker.equal(f"{repo_id}.{method_id}.testMembers.{key}", actual[key], members[key])

        if "fullTestOverlap" in method:
            for key in ("records", "positives", "memberSha256"):
                checker.equal(
                    f"{repo_id}.{method_id}.fullTestOverlap.{key}",
                    summary(intersection)[key],
                    method["fullTestOverlap"][key],
                )
        if "textTestMembers" in method:
            for key in ("records", "positives", "memberSha256"):
                checker.equal(
                    f"{repo_id}.{method_id}.textTestMembers.union.{key}",
                    summary(intersection)[key],
                    method["textTestMembers"]["union"][key],
                )
            expected_languages = {item["language"]: item for item in method["textTestMembers"]["languages"]}
            checker.equal(
                f"{repo_id}.{method_id}.textTestMembers.languages",
                set(expected_languages),
                set(language_members),
            )
            for language, expected in expected_languages.items():
                actual_language = summary(language_members.get(language, []))
                for key in ("records", "positives", "memberSha256"):
                    checker.equal(
                        f"{repo_id}.{method_id}.textTestMembers.{language}.{key}",
                        actual_language[key],
                        expected[key],
                    )

    return full_split, jit_split


def check_registry(
    checker: Checker,
    catalog: Path,
    repo: dict[str, Any],
) -> None:
    """用登记库副本核对模型、运行、哈希和指标。"""
    repo_id = repo["id"]
    checker.truth(f"{repo_id}.registry.catalogExists", catalog.is_file(), f"找不到登记库副本：{catalog}")
    if not catalog.is_file():
        return
    connection = sqlite3.connect(f"file:{catalog.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        for method in repo["methods"]:
            method_id = method["method"]
            row = connection.execute(
                "select t.artifact_key, t.manifest_sha256, t.run_id, t.model_id, "
                "t.metrics_json, m.payload_json from training_task t "
                "join model_version m on m.id = t.model_id "
                "where t.dataset_version = ? and t.algorithm = ?",
                (repo["datasetVersion"], method_id),
            ).fetchone()
            checker.truth(f"{repo_id}.{method_id}.registryRow", row is not None, "登记库没有对应训练任务")
            if row is None:
                continue
            payload = json.loads(row["payload_json"])
            checker.equal(f"{repo_id}.{method_id}.registry.modelId", row["model_id"], method["modelId"])
            checker.equal(f"{repo_id}.{method_id}.registry.runId", row["run_id"], method["runId"])
            checker.equal(f"{repo_id}.{method_id}.registry.artifactKey", row["artifact_key"], method["artifactKey"])
            checker.equal(f"{repo_id}.{method_id}.registry.manifestSha256", row["manifest_sha256"], repo["manifestSha256"])
            checker.equal(f"{repo_id}.{method_id}.registry.payloadModelId", payload.get("modelId"), method["modelId"])
            checker.equal(f"{repo_id}.{method_id}.registry.payloadRunId", payload.get("runId"), method["runId"])
            checker.equal(f"{repo_id}.{method_id}.registry.artifactModelId", payload.get("artifactModelId"), method["artifactModelId"])
            checker.equal(f"{repo_id}.{method_id}.registry.modelSha256", payload.get("sha256"), method["modelSha256"])
            counts = (json.loads(row["metrics_json"]) or {}).get("counts") or {}
            expected = method["testMembers"]
            checker.equal(f"{repo_id}.{method_id}.registry.records", counts.get("records"), expected["records"])
            checker.equal(f"{repo_id}.{method_id}.registry.positives", counts.get("positive"), expected["positives"])
    finally:
        connection.close()


def parse_args() -> argparse.Namespace:
    """解析参数，避免绑定本机目录。"""
    parser = argparse.ArgumentParser(description="复验 MLJ-16 端到端身份清单")
    parser.add_argument("--root", required=True, help="隔离验收产物根目录（含 datasets/ 与 artifacts/）")
    parser.add_argument("--identities", default=None, help="身份清单路径，默认与本脚本同目录")
    parser.add_argument("--backend", default=None, help="仓库 backend 目录，默认脚本上三级的 backend")
    parser.add_argument("--catalog", default=None, help="可选的隔离 catalog.sqlite3 副本")
    parser.add_argument("--json", action="store_true", help="输出机器可读结果")
    return parser.parse_args()


def main() -> int:
    """执行核对并返回退出码。"""
    args = parse_args()
    root = Path(args.root).resolve()
    identities_path = (
        Path(args.identities).resolve()
        if args.identities
        else Path(__file__).with_name("identities.json")
    )
    backend = (
        Path(args.backend).resolve()
        if args.backend
        else Path(__file__).resolve().parents[3] / "backend"
    )
    identities_text = identities_path.read_text(encoding="utf-8")
    identities = json.loads(identities_text)

    checker = Checker()
    checker.equal("schema", identities.get("schema"), SCHEMA)
    local_path = LOCAL_PATH_PATTERN.search(identities_text)
    checker.truth(
        "identities.localPath",
        local_path is None,
        f"身份清单包含本机路径片段 {local_path.group(0)!r}" if local_path else "",
    )

    dataset_rows, split_records, baseline_error = load_backend(backend)
    repositories = identities.get("repositories") or []
    checker.equal("repositoryCount", len(repositories), 3)
    reports: list[dict[str, Any]] = []
    for repo in repositories:
        repo_id = repo.get("id", "<unknown>")
        try:
            full_split, jit_split = check_repository(checker, root, repo, dataset_rows, split_records)
        except (OSError, ValueError, KeyError, TypeError, baseline_error) as exc:
            # 复验器记录单个仓库的数据/路径失败后继续核对其他仓库。
            checker.failures.append(f"{repo_id}: 复验中断：{type(exc).__name__}: {exc}")
            continue
        if args.catalog:
            check_registry(checker, Path(args.catalog).resolve(), repo)
        reports.append({
            "id": repo_id,
            "fullTest": summary(full_split["test"]),
            "jitlineTest": summary(jit_split["test"]),
            "intersection": repo["partition"]["intersection"],
        })

    result = {
        "schema": SCHEMA,
        "checked": checker.checked,
        "passed": not checker.failures,
        "failures": checker.failures,
        "repositories": reports,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for item in reports:
            print(
                f"{item['id']}: 全量测试 {item['fullTest']['records']}/"
                f"{item['fullTest']['positives']}，JITLine 测试 "
                f"{item['jitlineTest']['records']}/{item['jitlineTest']['positives']}，"
                f"交集 {item['intersection']['records']}/{item['intersection']['positives']}"
            )
        print(f"共核对 {checker.checked} 项。")
        if checker.failures:
            print("结果：失败")
            for failure in checker.failures:
                print(f"- {failure}")
        else:
            print("结果：通过")
    return 1 if checker.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
