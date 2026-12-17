#!/usr/bin/env python3
"""离线核验课程安全材料清单、报告完整性与整改台账。

只读取本地文件，不执行扫描、网络请求或漏洞探测。
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
import sys
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
SECURITY_DIR = SCRIPT_DIR.parent
REPO_ROOT = SECURITY_DIR.parents[1]
DEFAULT_MATERIALS = SECURITY_DIR / "expected-materials.json"
DEFAULT_LEDGER_REL = "system_test/security/remediation-ledger.json"

MATERIALS_FORMAT = "security-evidence-inventory-v1"
PROVENANCE_FORMAT = "security-evidence-provenance-v1"
LEDGER_FORMAT = "security-remediation-ledger-v1"
REPORT_FORMAT = "security-evidence-check-v1"

STATE_MISSING = "missing"
STATE_PLACEHOLDER = "empty_placeholder"
STATE_UNVERIFIED = "unverified"
STATE_VERIFIED = "verified"

STATE_LABELS = {
    STATE_MISSING: "缺失",
    STATE_PLACEHOLDER: "空占位",
    STATE_UNVERIFIED: "未核实",
    STATE_VERIFIED: "已核实真实报告",
}

SEVERITIES = ("阻断", "严重", "一般", "提示")
EXPLANATION_REQUIRED = frozenset({"阻断", "严重", "一般"})
LEDGER_STATUSES = ("open", "fixed", "accepted-exception")

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_STRONG_PLACEHOLDER_RE = re.compile(r"(待补充|待完善|待填写|占位符?|placeholder|lorem ipsum)", re.IGNORECASE)
_WEAK_PLACEHOLDER_RE = re.compile(r"\b(?:todo|tbd)\b", re.IGNORECASE)
_FIELD_PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd)[\s:：._-]*$", re.IGNORECASE)


class MaterialsError(ValueError):
    """材料清单配置无效。"""


def _resolve_repo_path(root: Path, rel: object) -> tuple[str | None, Path | None]:
    """把仓库相对 POSIX 路径解析到真实文件，拒绝绝对路径与越界路径。"""
    if not isinstance(rel, str) or not rel or rel != rel.strip():
        return None, None
    if "\\" in rel or ":" in rel:
        return None, None
    pure = PurePosixPath(rel)
    if pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts):
        return None, None
    try:
        root_resolved = root.resolve()
        candidate = (root_resolved / Path(*pure.parts)).resolve()
        candidate.relative_to(root_resolved)
    except (OSError, ValueError):
        return None, None
    return pure.as_posix(), candidate


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _has_placeholder_marker(text: str) -> bool:
    return bool(_STRONG_PLACEHOLDER_RE.search(text) or _WEAK_PLACEHOLDER_RE.search(text))


def _is_placeholder_field(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    return bool(_STRONG_PLACEHOLDER_RE.search(stripped) or _FIELD_PLACEHOLDER_RE.match(stripped))


def _valid_timestamp(value: str) -> bool:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def _html_visible_text(text: str) -> str:
    without_blocks = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", text)
    without_tags = re.sub(r"(?s)<[^>]+>", " ", without_blocks)
    return " ".join(html_lib.unescape(without_tags).split())


def _is_valid_image(head: bytes) -> bool:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if head.startswith(b"\xff\xd8\xff"):
        return True
    if head.startswith((b"GIF87a", b"GIF89a")):
        return True
    return bool(len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP")


def _classify_pdf(data: bytes, markers: list[str]) -> tuple[str, list[str]]:
    head = data[:1024]
    has_header = head.lstrip().startswith(b"%PDF-")
    has_eof = b"%%EOF" in data[-2048:]
    has_page = re.search(rb"/Type\s*/Page\b", data) is not None
    if has_header and has_eof and not has_page:
        return "placeholder", ["report_without_pages"]
    if not (has_header and has_eof and has_page):
        if len(data) < 2048 and _has_placeholder_marker(data.decode("latin-1", errors="ignore")):
            return "placeholder", ["report_placeholder_text"]
        return "invalid", ["report_invalid_format"]
    lowered = data.lower()
    missing = [marker for marker in markers if marker.lower().encode("utf-8") not in lowered]
    if missing:
        return "invalid", [f"report_missing_marker:{marker}" for marker in missing]
    return "valid", []


def _classify_html(data: bytes, markers: list[str]) -> tuple[str, list[str]]:
    text = data.decode("utf-8", errors="replace")
    visible = _html_visible_text(text)
    if not visible:
        return "placeholder", ["report_empty_html"]
    if len(visible) < 400 and _has_placeholder_marker(visible):
        return "placeholder", ["report_placeholder_text"]
    if len(visible) < 20:
        return "placeholder", ["report_stub_content"]
    if not re.search(r"(?is)<html[\s>]", text):
        return "invalid", ["report_invalid_format"]
    lowered = text.lower()
    missing = [marker for marker in markers if marker.lower() not in lowered]
    if missing:
        return "invalid", [f"report_missing_marker:{marker}" for marker in missing]
    return "valid", []


def _classify_report(
    root: Path, rel: str, expected_format: str, markers: list[str]
) -> tuple[str, list[str], str | None]:
    """返回 (报告状态, 问题代码, SHA-256)，状态为 missing/placeholder/invalid/valid。"""
    _, path = _resolve_repo_path(root, rel)
    if path is None or not path.exists():
        return "missing", ["report_missing"], None
    if not path.is_file():
        return "invalid", ["report_not_a_file"], None
    try:
        data = path.read_bytes()
    except OSError:
        return "invalid", ["report_unreadable"], None
    digest = _sha256_bytes(data)
    if not data.strip():
        return "placeholder", ["report_empty_file"], digest
    if expected_format == "pdf":
        state, issues = _classify_pdf(data, markers)
    elif expected_format == "html":
        state, issues = _classify_html(data, markers)
    else:
        return "invalid", [f"report_unsupported_format:{expected_format}"], digest
    return state, issues, digest


def _find_image_files(root: Path, evidence_rel: str) -> list[Path]:
    _, evidence_dir = _resolve_repo_path(root, evidence_rel)
    if evidence_dir is None or not evidence_dir.is_dir():
        return []
    images: list[Path] = []
    for path in sorted(evidence_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                head = handle.read(16)
        except OSError:
            continue
        if _is_valid_image(head):
            images.append(path)
    return images


def _validate_provenance(
    root: Path,
    key: str,
    spec: dict[str, Any],
    report_sha: str | None,
    report_exists: bool,
    issues: list[str],
) -> None:
    prov_rel = spec["provenance_path"]
    _, prov_path = _resolve_repo_path(root, prov_rel)
    if prov_path is None or not prov_path.is_file():
        issues.append("provenance_missing")
        return
    try:
        raw = prov_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        issues.append("provenance_unreadable")
        return
    if not raw.strip():
        issues.append("provenance_empty")
        return
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        issues.append("provenance_invalid_json")
        return
    if not isinstance(data, dict):
        issues.append("provenance_invalid_json")
        return
    if data.get("format") != PROVENANCE_FORMAT:
        issues.append("provenance_format_mismatch")
    if data.get("tool") != key:
        issues.append("provenance_tool_mismatch")
    for field in ("scanned_target", "source"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            issues.append(f"metadata_missing:{field}")
        elif _is_placeholder_field(value):
            issues.append(f"metadata_placeholder:{field}")
    scanned_at = data.get("scanned_at")
    if not isinstance(scanned_at, str) or not scanned_at.strip():
        issues.append("metadata_missing:scanned_at")
    elif _is_placeholder_field(scanned_at) or not _valid_timestamp(scanned_at):
        issues.append("metadata_invalid:scanned_at")

    report_decl = data.get("report")
    if not isinstance(report_decl, dict):
        issues.append("provenance_report_invalid")
    else:
        if report_decl.get("path") != spec["report_path"]:
            issues.append("provenance_report_path_mismatch")
        sha_value = report_decl.get("sha256")
        if not isinstance(sha_value, str) or not _SHA256_RE.fullmatch(sha_value):
            issues.append("provenance_report_checksum_invalid")
        elif report_exists and sha_value != report_sha:
            issues.append("report_checksum_mismatch")

    screenshots = data.get("screenshots")
    if not isinstance(screenshots, list) or not screenshots:
        issues.append("provenance_screenshots_missing")
        screenshots = []
    if not _find_image_files(root, spec["evidence_dir"]):
        issues.append("screenshots_missing")
    evidence_prefix = PurePosixPath(spec["evidence_dir"])
    seen: set[str] = set()
    bound_valid = 0
    for index, shot in enumerate(screenshots):
        label = f"screenshot[{index}]"
        if not isinstance(shot, dict):
            issues.append(f"{label}:invalid_entry")
            continue
        normalized, shot_path = _resolve_repo_path(root, shot.get("path"))
        if normalized is None or shot_path is None:
            issues.append(f"{label}:path_invalid")
            continue
        if evidence_prefix not in PurePosixPath(normalized).parents:
            issues.append(f"{label}:path_outside_evidence_dir")
            continue
        if normalized in seen:
            issues.append(f"{label}:duplicate_path")
            continue
        seen.add(normalized)
        if not shot_path.is_file():
            issues.append(f"{label}:file_missing")
            continue
        try:
            image_bytes = shot_path.read_bytes()
        except OSError:
            issues.append(f"{label}:file_unreadable")
            continue
        if not _is_valid_image(image_bytes[:16]):
            issues.append(f"{label}:invalid_image")
            continue
        sha_value = shot.get("sha256")
        if not isinstance(sha_value, str) or not _SHA256_RE.fullmatch(sha_value):
            issues.append(f"{label}:checksum_invalid")
            continue
        if _sha256_bytes(image_bytes) != sha_value:
            issues.append(f"{label}:checksum_mismatch")
            continue
        bound_valid += 1
    if bound_valid < int(spec.get("min_screenshots", 1)):
        issues.append("screenshots_insufficient")

    sections = data.get("required_sections")
    if not isinstance(sections, dict):
        issues.append("provenance_sections_invalid")
    else:
        for name in spec["required_sections"]:
            if name not in sections:
                issues.append(f"missing_section:{name}")
            elif sections[name] is not True:
                issues.append(f"unconfirmed_section:{name}")


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def evaluate_tool(root: Path, key: str, spec: dict[str, Any]) -> dict[str, Any]:
    report_rel = spec["report_path"]
    evidence_rel = spec["evidence_dir"]
    prov_rel = spec["provenance_path"]
    issues: list[str] = []
    report_state, report_issues, report_sha = _classify_report(
        root, report_rel, spec["report_format"], list(spec.get("content_markers", []))
    )
    issues.extend(report_issues)

    _, evidence_dir = _resolve_repo_path(root, evidence_rel)
    evidence_files: list[Path] = []
    if evidence_dir is None or not evidence_dir.is_dir():
        issues.append("evidence_dir_missing")
    else:
        evidence_files = [path for path in evidence_dir.rglob("*") if path.is_file()]
        if not evidence_files:
            issues.append("evidence_dir_empty")

    result: dict[str, Any] = {
        "label": spec["label"],
        "report_path": report_rel,
        "evidence_dir": evidence_rel,
        "provenance_path": prov_rel,
        "state": STATE_MISSING,
        "issues": [],
    }
    if report_state == "placeholder":
        result["state"] = STATE_PLACEHOLDER
        result["issues"] = _dedupe(issues)
        return result

    _, prov_path = _resolve_repo_path(root, prov_rel)
    provenance_exists = prov_path is not None and prov_path.exists()
    _validate_provenance(
        root,
        key,
        spec,
        report_sha,
        report_state in ("valid", "invalid"),
        issues,
    )
    if report_state == "missing" and not provenance_exists and not evidence_files:
        state = STATE_MISSING
    elif report_state == "valid" and not issues:
        state = STATE_VERIFIED
    else:
        state = STATE_UNVERIFIED
    result["state"] = state
    result["issues"] = _dedupe(issues)
    return result


def _optional_text(entry: dict[str, Any], field: str, label: str, issues: list[str]) -> str:
    value = entry.get(field, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        issues.append(f"{label}:invalid_{field}")
        return ""
    stripped = value.strip()
    if stripped and _is_placeholder_field(stripped):
        issues.append(f"{label}:placeholder_{field}")
    return stripped


def evaluate_ledger(
    root: Path, ledger_rel: str, tools: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    _, ledger_path = _resolve_repo_path(root, ledger_rel)
    issues: list[str] = []
    entries_data: list[Any] = []
    if ledger_path is None or not ledger_path.is_file():
        issues.append("ledger_missing")
    else:
        try:
            raw = ledger_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            issues.append("ledger_unreadable")
            raw = ""
        if not raw.strip():
            if "ledger_unreadable" not in issues:
                issues.append("ledger_empty")
        else:
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                issues.append("ledger_invalid_json")
                parsed = None
            if isinstance(parsed, dict):
                if parsed.get("format") != LEDGER_FORMAT:
                    issues.append("ledger_format_mismatch")
                entries_value = parsed.get("entries")
                if not isinstance(entries_value, list):
                    issues.append("ledger_entries_invalid")
                else:
                    entries_data = entries_value
            elif parsed is not None:
                issues.append("ledger_invalid_json")

    counts_severity = {severity: 0 for severity in SEVERITIES}
    counts_status = {status: 0 for status in LEDGER_STATUSES}
    seen_ids: set[str] = set()
    supported = 0
    unsupported: list[dict[str, str]] = []

    for index, entry in enumerate(entries_data):
        if not isinstance(entry, dict):
            issues.append(f"entry[{index}]:invalid_entry")
            continue
        entry_id = entry.get("id")
        if not isinstance(entry_id, str) or not entry_id.strip():
            issues.append(f"entry[{index}]:missing_id")
            entry_id_text = f"entry[{index}]"
            label = entry_id_text
        else:
            entry_id_text = entry_id.strip()
            label = f"entry[{entry_id_text}]"
            if _is_placeholder_field(entry_id_text):
                issues.append(f"{label}:placeholder_id")
            if entry_id_text in seen_ids:
                issues.append(f"{label}:duplicate_id")
            seen_ids.add(entry_id_text)

        source = entry.get("source")
        if source not in tools:
            issues.append(f"{label}:invalid_source")
        severity = entry.get("severity")
        if severity not in SEVERITIES:
            issues.append(f"{label}:invalid_severity")
        else:
            counts_severity[severity] += 1
        status = entry.get("status")
        if status not in LEDGER_STATUSES:
            issues.append(f"{label}:invalid_status")
        else:
            counts_status[status] += 1
        title = entry.get("title")
        if not isinstance(title, str) or not title.strip():
            issues.append(f"{label}:missing_title")
        elif _is_placeholder_field(title):
            issues.append(f"{label}:placeholder_title")

        remediation = _optional_text(entry, "remediation", label, issues)
        exception_reason = _optional_text(entry, "exception_reason", label, issues)
        verification = _optional_text(entry, "verification", label, issues)
        if severity in EXPLANATION_REQUIRED and not remediation and not exception_reason:
            issues.append(f"{label}:missing_remediation_or_exception")
        if status == "fixed":
            if not remediation:
                issues.append(f"{label}:fixed_missing_remediation")
            if not verification:
                issues.append(f"{label}:fixed_missing_verification")
        if status == "accepted-exception" and not exception_reason:
            issues.append(f"{label}:exception_missing_reason")

        if source in tools:
            tool_state = tools[source]["state"]
            if tool_state == STATE_VERIFIED:
                supported += 1
            else:
                unsupported.append(
                    {
                        "id": entry_id_text,
                        "source": str(source),
                        "tool_state": str(tool_state),
                    }
                )

    return {
        "path": ledger_rel,
        "entries": len(entries_data),
        "empty": len(entries_data) == 0,
        "supported_entries": supported,
        "unsupported_entries": unsupported,
        "open_entries": counts_status["open"],
        "summary": {
            "by_severity": counts_severity,
            "by_status": counts_status,
        },
        "issues": _dedupe(issues),
    }


def verify(root: Path, materials: dict[str, Any], ledger_rel: str) -> dict[str, Any]:
    tools = {
        key: evaluate_tool(root, key, spec)
        for key, spec in materials["tools"].items()
    }
    ledger = evaluate_ledger(root, ledger_rel, tools)
    ready = (
        all(info["state"] == STATE_VERIFIED for info in tools.values())
        and not ledger["issues"]
        and not ledger["unsupported_entries"]
    )
    return {
        "format": REPORT_FORMAT,
        "mode": "offline-file-verification",
        "ready": ready,
        "tools": tools,
        "remediation_ledger": ledger,
    }


def render_text(report: dict[str, Any]) -> str:
    lines = ["安全材料离线核验（仅读取现有文件，不执行扫描）"]
    for key, info in report["tools"].items():
        state = str(info["state"])
        lines.append(f"[{key}] {STATE_LABELS.get(state, state)} ({state})")
        lines.append(f"  报告: {info['report_path']}")
        lines.append(f"  证据目录: {info['evidence_dir']}")
        lines.append(f"  来源绑定: {info['provenance_path']}")
        if info["issues"]:
            lines.append(f"  问题: {', '.join(info['issues'])}")
        else:
            lines.append("  问题: 无")
    ledger = report["remediation_ledger"]
    lines.append(
        f"[整改台账] {ledger['path']}: {ledger['entries']} 条, "
        f"open={ledger['open_entries']}, 支持={ledger['supported_entries']}, "
        f"问题={len(ledger['issues'])}"
    )
    if ledger["empty"]:
        lines.append("  空台账不代表无问题；需从已核实报告导入发现项。")
    if ledger["issues"]:
        lines.append(f"  问题: {', '.join(ledger['issues'])}")
    if ledger["unsupported_entries"]:
        detail = ", ".join(
            f"{item['id']}({item['source']}={item['tool_state']})"
            for item in ledger["unsupported_entries"]
        )
        lines.append(f"  来源未核实条目: {detail}")
    lines.append(f"ready: {str(report['ready']).lower()}")
    return "\n".join(lines)


def load_materials(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MaterialsError("materials_unreadable") from exc
    if not isinstance(data, dict) or data.get("format") != MATERIALS_FORMAT:
        raise MaterialsError("materials_format_invalid")
    tools = data.get("tools")
    if not isinstance(tools, dict) or not tools:
        raise MaterialsError("materials_tools_invalid")
    for key, spec in tools.items():
        if not isinstance(spec, dict):
            raise MaterialsError(f"materials_tool_invalid:{key}")
        for field in ("label", "report_path", "report_format", "evidence_dir", "provenance_path"):
            if not isinstance(spec.get(field), str) or not spec[field].strip():
                raise MaterialsError(f"materials_field_missing:{key}:{field}")
        if spec["report_format"] not in ("pdf", "html"):
            raise MaterialsError(f"materials_format_unsupported:{key}")
        sections = spec.get("required_sections")
        if not isinstance(sections, list) or not all(isinstance(item, str) and item for item in sections):
            raise MaterialsError(f"materials_sections_invalid:{key}")
        markers = spec.get("content_markers", [])
        if not isinstance(markers, list) or not all(isinstance(item, str) and item for item in markers):
            raise MaterialsError(f"materials_markers_invalid:{key}")
        min_shots = spec.get("min_screenshots", 1)
        if not isinstance(min_shots, int) or isinstance(min_shots, bool) or min_shots < 1:
            raise MaterialsError(f"materials_screenshots_invalid:{key}")
        for field in ("report_path", "evidence_dir", "provenance_path"):
            normalized, _ = _resolve_repo_path(Path.cwd(), spec[field])
            if normalized is None:
                raise MaterialsError(f"materials_path_invalid:{key}:{field}")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="离线核验课程安全材料与整改台账（不执行扫描）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录")
    parser.add_argument("--materials", type=Path, default=DEFAULT_MATERIALS, help="材料清单 JSON")
    parser.add_argument("--ledger", default=DEFAULT_LEDGER_REL, help="相对仓库根的整改台账路径")
    parser.add_argument("--format", choices=("json", "text"), default="text", help="输出格式")
    args = parser.parse_args(argv)
    try:
        materials = load_materials(args.materials)
    except MaterialsError as exc:
        print(f"materials_error: {exc}", file=sys.stderr)
        return 2
    root = args.root.resolve()
    if not root.is_dir():
        print("root_invalid: 仓库根目录不存在", file=sys.stderr)
        return 2
    if _resolve_repo_path(root, args.ledger)[1] is None:
        print("ledger_path_invalid: 整改台账路径必须为仓库相对路径", file=sys.stderr)
        return 2
    report = verify(root, materials, args.ledger)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
