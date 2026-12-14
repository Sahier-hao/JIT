"""多语言统一交集评价的身份清单、可信根目录与文件摘要工具。"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..errors import BaselineError
from ..research.methods import SEMANTIC_LR_METHOD

IDENTITY_SCHEMA = "multilanguage-jit-q3-identities-v1"
SPLIT_PRESET = "temporal-70-15-15"
METRIC_SET = "metric-set-v2"
CLASSIC_METHODS = ("logistic-regression-l2-v1", "random-forest-v1", "mlp-v1")
JITLINE_METHOD = "jitline-user-train-v1"
SEMANTIC_METHOD = SEMANTIC_LR_METHOD
REQUIRED_METHODS = (*CLASSIC_METHODS, JITLINE_METHOD, SEMANTIC_METHOD)
HEX64 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class MethodIdentity:
    method: str
    model_id: str
    run_id: str
    artifact_key: str
    model_sha256: str


@dataclass(frozen=True)
class Identity:
    repository_id: str
    language: str | None
    repository: str
    revision: str
    dataset_version: str
    manifest_sha256: str
    methods: tuple[MethodIdentity, ...]

    def by_method(self) -> dict[str, MethodIdentity]:
        return {item.method: item for item in self.methods}


@dataclass(frozen=True)
class VerifiedModel:
    identity: MethodIdentity
    directory: Path
    model_path: Path
    embedding_table: dict | None = None


def _fail(code: str, message: str):
    raise BaselineError(code, message)


def _require(condition: bool, message: str, code: str = "RIGOR_ARTIFACT_INVALID"):
    if not condition:
        _fail(code, message)


def _is_hex64(value) -> bool:
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def _member_hash(ids) -> str:
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()


def member_hash(ids) -> str:
    """与训练侧一致的提交成员哈希：按分区顺序用换行连接。"""
    return _member_hash(ids)


def _safe_parts(relative: str, label: str) -> tuple[str, ...]:
    if not isinstance(relative, str) or not relative or relative.strip() != relative:
        _fail("RIGOR_ARTIFACT_INVALID", f"{label}路径无效")
    if "\\" in relative or ":" in relative:
        _fail("RIGOR_ARTIFACT_INVALID", f"{label}路径必须使用相对 POSIX 形式")
    path = PurePosixPath(relative)
    parts = path.parts
    if path.is_absolute() or not parts or any(part in ("", ".", "..") for part in parts):
        _fail("RIGOR_ARTIFACT_INVALID", f"{label}路径越出可信根目录")
    return tuple(parts)


def _root_directory(root: Path, label: str) -> Path:
    root = Path(root)
    if not root.is_dir():
        _fail("RIGOR_ARTIFACT_UNAVAILABLE", f"{label}根目录不存在或不是目录")
    return root


def _resolve_directory(root: Path, relative: str, label: str) -> Path:
    root = _root_directory(root, label)
    resolved_root = root.resolve(strict=True)
    current = root
    for part in _safe_parts(relative, label):
        current = current / part
        if current.is_symlink():
            _fail("RIGOR_ARTIFACT_INVALID", f"{label}路径不能包含符号链接")
    if not current.is_dir():
        _fail("RIGOR_ARTIFACT_UNAVAILABLE", f"{label}目录不存在：{relative}")
    resolved = current.resolve(strict=True)
    if not resolved.is_relative_to(resolved_root):
        _fail("RIGOR_ARTIFACT_INVALID", f"{label}路径越出可信根目录")
    return resolved


def _regular_file(directory: Path, name: str, label: str) -> Path:
    if (not isinstance(name, str) or not name or "/" in name or "\\" in name
            or ":" in name or name in (".", "..")):
        _fail("RIGOR_ARTIFACT_INVALID", f"{label}文件名无效")
    path = directory / name
    if path.is_symlink():
        _fail("RIGOR_ARTIFACT_INVALID", f"{label}文件不能是符号链接：{name}")
    if not path.is_file():
        _fail("RIGOR_ARTIFACT_UNAVAILABLE", f"{label}缺少文件：{name}")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(directory):
        _fail("RIGOR_ARTIFACT_INVALID", f"{label}文件越出产物目录：{name}")
    return resolved


def _read_bytes(path: Path, label: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise BaselineError("RIGOR_ARTIFACT_UNAVAILABLE", f"{label}不可读") from exc


def digest_file(path: Path, label: str) -> str:
    return hashlib.sha256(_read_bytes(path, label)).hexdigest()


def _parse_json(blob: bytes, label: str):
    try:
        return json.loads(blob.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise BaselineError("RIGOR_ARTIFACT_INVALID", f"{label}不是有效 JSON") from exc


def _read_json_file(directory: Path, name: str, label: str):
    path = _regular_file(directory, name, label)
    return _parse_json(_read_bytes(path, f"{label}的 {name}"), f"{label}的 {name}")


def _verify_declared_files(directory: Path, declared, label: str, required=()) -> dict[str, Path]:
    _require(isinstance(declared, dict) and bool(declared), f"{label}缺少文件摘要声明")
    verified = {}
    for name, expected in declared.items():
        _require(_is_hex64(expected), f"{label}文件摘要格式无效：{name}")
        path = _regular_file(directory, name, label)
        _require(digest_file(path, label) == expected, f"{label}文件校验不匹配：{name}")
        verified[name] = path
    for name in required:
        _require(name in verified, f"{label}缺少必需文件声明：{name}")
    return verified


def load_identity(path: Path, repository_id: str | None = None) -> Identity:
    path = Path(path)
    if not path.is_file():
        _fail("RIGOR_IDENTITY_UNAVAILABLE", "身份清单不存在或不是文件")
    raw = _read_bytes(path, "身份清单")
    document = _parse_json(raw, "身份清单")
    _require(isinstance(document, dict) and document.get("schema") == IDENTITY_SCHEMA,
             "身份清单 schema 不受支持", "RIGOR_IDENTITY_INVALID")
    repositories = document.get("repositories")
    _require(isinstance(repositories, list) and bool(repositories),
             "身份清单缺少 repositories", "RIGOR_IDENTITY_INVALID")
    if repository_id is None:
        _require(len(repositories) == 1, "身份清单包含多个仓库，请通过 --repository 选择",
                 "RIGOR_IDENTITY_INVALID")
        entry = repositories[0]
    else:
        matches = [item for item in repositories
                   if isinstance(item, dict) and item.get("id") == repository_id]
        _require(len(matches) == 1, f"身份清单中找不到唯一仓库：{repository_id}",
                 "RIGOR_IDENTITY_INVALID")
        entry = matches[0]
    _require(isinstance(entry, dict), "身份清单仓库条目无效", "RIGOR_IDENTITY_INVALID")
    repository_id = entry.get("id")
    repository = entry.get("repository")
    revision = entry.get("revision")
    dataset_version = entry.get("datasetVersion")
    manifest_sha256 = entry.get("manifestSha256")
    language = entry.get("language")
    for name, value in (("id", repository_id), ("repository", repository),
                        ("revision", revision), ("datasetVersion", dataset_version)):
        _require(isinstance(value, str) and bool(value), f"身份清单缺少字段：{name}",
                 "RIGOR_IDENTITY_INVALID")
    _require(_is_hex64(manifest_sha256), "身份清单 manifestSha256 无效", "RIGOR_IDENTITY_INVALID")
    _require(language is None or isinstance(language, str), "身份清单 language 无效",
             "RIGOR_IDENTITY_INVALID")
    raw_methods = entry.get("methods")
    _require(isinstance(raw_methods, list) and bool(raw_methods), "身份清单缺少模型列表",
             "RIGOR_IDENTITY_INVALID")
    methods = []
    seen_methods, seen_artifacts = set(), set()
    for item in raw_methods:
        _require(isinstance(item, dict), "身份清单模型条目无效", "RIGOR_IDENTITY_INVALID")
        method = item.get("method")
        _require(method in REQUIRED_METHODS, f"身份清单包含未知方法：{method}",
                 "RIGOR_IDENTITY_INVALID")
        _require(method not in seen_methods, f"身份清单方法重复：{method}", "RIGOR_IDENTITY_INVALID")
        model_id, run_id = item.get("modelId"), item.get("runId")
        artifact_key, model_sha = item.get("artifactKey"), item.get("modelSha256")
        for name, value in (("modelId", model_id), ("runId", run_id),
                            ("artifactKey", artifact_key)):
            _require(isinstance(value, str) and bool(value), f"方法 {method} 缺少身份字段：{name}",
                     "RIGOR_IDENTITY_INVALID")
        _safe_parts(artifact_key, f"方法 {method} 的产物")
        _require(_is_hex64(model_sha), f"方法 {method} 的 modelSha256 无效",
                 "RIGOR_IDENTITY_INVALID")
        _require(artifact_key not in seen_artifacts, f"模型产物目录重复：{artifact_key}",
                 "RIGOR_IDENTITY_INVALID")
        seen_methods.add(method)
        seen_artifacts.add(artifact_key)
        methods.append(MethodIdentity(method=method, model_id=model_id, run_id=run_id,
                                      artifact_key=artifact_key, model_sha256=model_sha))
    missing = [method for method in REQUIRED_METHODS if method not in seen_methods]
    _require(not missing, f"身份清单缺少方法：{'、'.join(missing)}", "RIGOR_IDENTITY_INVALID")
    return Identity(repository_id=repository_id, language=language, repository=repository,
                    revision=revision, dataset_version=dataset_version,
                    manifest_sha256=manifest_sha256, methods=tuple(methods))


