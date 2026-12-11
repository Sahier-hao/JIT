"""用户仓库数据的文本契约：提交说明、按文件对齐的新增代码与语言归属。"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from ..author_repro import jitline_package
from ..config import BACKEND
from ..data import BaselineError
from ..multilang_languages import SUPPORTED_LANGUAGES, header_language_hint, language_for_path


def manifest_text(manifest):
    """Read and verify the text sidecar declared by a registered dataset manifest."""
    value = manifest.get("text")
    if (not isinstance(value, dict) or not isinstance(value.get("path"), str)
            or not value["path"]):
        raise BaselineError("INPUT_SCHEMA_MISMATCH", "该数据版本没有提交说明与代码文本旁车")
    path = Path(value["path"])
    path = path if path.is_absolute() else BACKEND / path
    try:
        blob = path.read_bytes()
    except OSError as exc:
        raise BaselineError("DATASET_UNAVAILABLE", "文本旁车不可用，请重新构建数据版本") from exc
    digest = hashlib.sha256(blob).hexdigest()
    if digest != value.get("sha256"):
        raise BaselineError("DATASET_INVALID", "文本旁车的 SHA-256 与数据描述不一致")
    declared_bytes = value.get("bytes")
    if type(declared_bytes) is not int or len(blob) != declared_bytes:
        raise BaselineError("DATASET_INVALID", "文本旁车的字节数与数据描述不一致")
    try:
        lines = blob.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise BaselineError("DATASET_INVALID", "文本旁车不是有效的 UTF-8") from exc
    entries = {}
    for number, raw in enumerate(lines, 1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except ValueError as exc:
            raise BaselineError("DATASET_INVALID", f"文本旁车第 {number} 行不是 JSON") from exc
        if not isinstance(row, dict):
            raise BaselineError("DATASET_INVALID", f"文本旁车第 {number} 行必须是 JSON 对象")
        identity = row.get("commit_id")
        if not isinstance(identity, str) or len(identity) != 40:
            raise BaselineError("DATASET_INVALID", f"文本旁车第 {number} 行提交标识无效")
        if identity in entries:
            raise BaselineError("DATASET_INVALID", "文本旁车包含重复提交")
        if not isinstance(row.get("subject"), str) or not isinstance(row.get("diff"), str):
            raise BaselineError("DATASET_INVALID", f"文本旁车第 {number} 行缺少说明或 diff")
        entries[identity] = row
    return entries, {"sha256": digest, "bytes": len(blob), "records": len(entries),
                     "rule": value.get("rule"), "truncated": value.get("truncated", 0),
                     "skippedFiles": value.get("skippedFiles", 0)}


def added_lines(diff):
    """Yield (path, text) for added lines in a zero-context unified diff."""
    path = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            marker = line.split(" b/", 1)
            path = marker[1] if len(marker) == 2 else None
        elif path and line.startswith("@@"):
            continue
        elif path and line.startswith("+") and not line.startswith("+++"):
            yield path, line[1:]


def commit_text(entry):
    """Return language-aware added lines and code for one bounded text entry."""
    rows = list(added_lines(entry.get("diff") or ""))
    paths = [path for path, _ in rows]
    hint, state = header_language_hint(paths)
    by_language = defaultdict(list)
    omitted = defaultdict(int)
    for path, text in rows:
        language = language_for_path(path, hint=hint)
        if language not in SUPPORTED_LANGUAGES:
            if Path(path).suffix.lower() == ".h":
                omitted["header-language-ambiguous" if state == "ambiguous-source-extensions"
                        else "header-language-unknown" if state == "no-source-hint"
                        else "unsupported-language"] += 1
            else:
                omitted["unsupported-language"] += 1
            continue
        by_language[language].append(text)
    languages = {}
    for language, lines in by_language.items():
        code = jitline_package.added_code(lines)
        if code:
            languages[language] = code
    return {"languages": languages, "hint": hint, "hintState": state,
            "omittedLines": dict(omitted),
            "truncated": bool(entry.get("truncated")),
            "skippedFiles": list(entry.get("skippedFiles") or [])}


def dataset_rows(manifest_path):
    """Load eligible CSV rows plus their verified text and language-specific code."""
    from ..reports.evaluation_matrix import load_dataset

    dataset = load_dataset(manifest_path)
    entries, text_meta = manifest_text(dataset["manifest"])
    rows, missing = [], []
    for record in dataset["records"]:
        entry = entries.get(record["id"])
        if entry is None:
            missing.append(record["id"])
            continue
        text = commit_text(entry)
        if not text["languages"]:
            missing.append(record["id"])
            continue
        rows.append({"record": record, "message": entry["subject"], "text": text})
    if not rows:
        raise BaselineError("INPUT_SCHEMA_MISMATCH", "数据版本没有同时包含标签与可用文本的提交")
    return dataset, rows, {"text": text_meta, "missingText": len(missing),
                            "languages": sorted({language for row in rows for language in row["text"]["languages"]})}
