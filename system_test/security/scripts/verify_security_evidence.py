#!/usr/bin/env python3
"""离线核验课程安全材料清单、报告完整性与整改台账。

只读取本地文件，不执行扫描、网络请求或漏洞探测。
"""

# ============================================================================
# 文件导读（面向零基础同学 / 答辩）
# ----------------------------------------------------------------------------
# 本脚本是「安全证据离线核验器」，负责核验课程安全材料是否完整、真实、自洽：
#   1. 检查 SonarQube（PDF）与 OWASP ZAP（HTML）安全扫描报告是否存在、是否为
#      真实报告（非空文件、非占位文本、包含约定的关键内容标记）。
#   2. 检查每份报告的 provenance.json（来源绑定文件）：报告路径、SHA-256
#      哈希、截图路径与哈希、扫描时间/来源等元数据，确认“报告确实是该工具
#      针对该目标扫描产生”，防止事后替换或伪造材料。
#   3. 检查整改台账 remediation-ledger.json：每条发现项的等级、状态、
#      整改措施 / 例外理由 / 验证记录是否齐全且符合规则。
#
# 重要边界：本脚本只读取本地文件，不联网、不调用 SonarQube/ZAP、不启动扫描、
# 不修改或创建任何文件。它证明的是「材料完整、真实且自洽」，并不等于
# “系统里已经没有安全问题”；空台账也不代表扫描零发现。
#
# 报告状态（state）的四种取值：
#   missing            : 报告、provenance、证据目录三者都不存在；
#   empty_placeholder  : 文件存在但为空、是占位文本或空壳（如没有页面的 PDF）；
#   unverified         : 有报告内容但校验未全部通过（缺绑定、哈希不符、格式错等）；
#   verified           : 报告内容有效，且 provenance、截图、必选章节确认全部通过。
#
# 整改台账（remediation-ledger.json）约定：
#   - severity 等级：阻断 / 严重 / 一般 / 提示；
#   - status   状态：open（待处理）/ fixed（已修复）/ accepted-exception（已接受例外）；
#   - 阻断 / 严重 / 一般 必须至少填写 remediation（整改措施）或
#     exception_reason（例外理由）之一；
#   - status=fixed 必须同时有 remediation 和 verification（验证/复测说明）；
#   - status=accepted-exception 必须有 exception_reason；
#   - 每条记录的 source（sonarqube / zap）必须指向一份 state 为 verified 的
#     报告，否则计入 unsupported_entries，整份材料不 ready。
#
# 退出码语义：
#   0 : ready 为 true，材料齐全、可核实且台账合规；
#   1 : 核验完成但 ready 为 false（缺材料、校验失败或台账有问题）；
#   2 : 参数/配置错误（材料清单无法解析、仓库根目录不存在、台账路径非法等）。
#
# 运行方式（在仓库根目录执行，相对路径）：
#   backend\.venv\Scripts\python.exe system_test\security\scripts\verify_security_evidence.py
#   backend\.venv\Scripts\python.exe system_test\security\scripts\verify_security_evidence.py --format json
#   可选参数：--root <仓库根目录>（默认按脚本位置自动推断）、
#             --materials <材料清单 JSON>、--ledger <相对仓库根的台账路径>。
# ============================================================================

from __future__ import annotations  # 延迟求值类型注解，兼容较老 Python 版本的写法

import argparse
import hashlib
import html as html_lib
import json
import re
import sys
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

# Windows 控制台默认编码可能不是 UTF-8，这里尽量把标准输出切换为 UTF-8，
# 避免中文报告和状态标签输出乱码。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# 根据脚本所在位置反推目录：scripts/ 的上一级是 security/，再往上两级是仓库根。
# 这样无论从哪个目录调用，默认都能定位材料清单与仓库内的台账文件。
SCRIPT_DIR = Path(__file__).resolve().parent
SECURITY_DIR = SCRIPT_DIR.parent
REPO_ROOT = SECURITY_DIR.parents[1]
DEFAULT_MATERIALS = SECURITY_DIR / "expected-materials.json"
DEFAULT_LEDGER_REL = "system_test/security/remediation-ledger.json"

# 四个 JSON 文件的格式标识（format 字段），用于识别文件类型和版本；
# 字段对不上就判为格式不匹配，防止把结构不对的 JSON 误当作有效清单。
MATERIALS_FORMAT = "security-evidence-inventory-v1"
PROVENANCE_FORMAT = "security-evidence-provenance-v1"
LEDGER_FORMAT = "security-remediation-ledger-v1"
REPORT_FORMAT = "security-evidence-check-v1"

# 单个安全工具材料（sonarqube / zap）的四种核验状态，详见文件顶部导读：
#   STATE_MISSING      报告、provenance、证据目录都不存在
#   STATE_PLACEHOLDER  文件是空文件、空占位文本或没有内容的壳
#   STATE_UNVERIFIED   有内容，但任一项校验未通过
#   STATE_VERIFIED     报告有效，且来源绑定、截图、必选章节全部通过
STATE_MISSING = "missing"
STATE_PLACEHOLDER = "empty_placeholder"
STATE_UNVERIFIED = "unverified"
STATE_VERIFIED = "verified"

# 文本输出时为每个状态码配的中文说明。
STATE_LABELS = {
    STATE_MISSING: "缺失",
    STATE_PLACEHOLDER: "空占位",
    STATE_UNVERIFIED: "未核实",
    STATE_VERIFIED: "已核实真实报告",
}

# 整改台账中允许的四个发现等级（顺序即统计输出中的顺序）。
SEVERITIES = ("阻断", "严重", "一般", "提示")
# 这三个等级属于实质风险，必须写清“怎么改”（整改措施）或“为什么不改”（例外理由）；
# “提示”级别不强制填写。
EXPLANATION_REQUIRED = frozenset({"阻断", "严重", "一般"})
# 台账条目允许的状态：待处理 / 已修复 / 已接受例外。
LEDGER_STATUSES = ("open", "fixed", "accepted-exception")

# SHA-256 十六进制摘要（小写 64 位）的严格格式。
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
# 强占位词：正文里明显说明材料还没写好（“待补充”“占位符”等）。
_STRONG_PLACEHOLDER_RE = re.compile(r"(待补充|待完善|待填写|占位符?|placeholder|lorem ipsum)", re.IGNORECASE)
# 弱占位词：独立成词的 todo / tbd（前后为单词边界），避免误伤普通单词。
_WEAK_PLACEHOLDER_RE = re.compile(r"\b(?:todo|tbd)\b", re.IGNORECASE)
# 整个字段值就是 todo/tbd（允许带冒号、点、横线等分隔符），用于判断单个字段是占位。
_FIELD_PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd)[\s:：._-]*$", re.IGNORECASE)


class MaterialsError(ValueError):
    """材料清单配置无效。"""
    # 材料清单 expected-materials.json 读取失败或结构不合法时抛出，
    # 主流程捕获后打印 materials_error 并返回退出码 2。


def _resolve_repo_path(root: Path, rel: object) -> tuple[str | None, Path | None]:
    """把仓库相对 POSIX 路径解析到真实文件，拒绝绝对路径与越界路径。"""
    # 安全解析“仓库相对路径”：
    #   - 只接受非空字符串、且不能有首尾空白；
    #   - 拒绝反斜杠和冒号（防 Windows 绝对路径与盘符路径）；
    #   - 拒绝以 / 开头的绝对路径，也拒绝包含空段、"." 或 ".." 的路径（防目录穿越）；
    #   - 最终用 resolve() 后再 relative_to(root) 二次确认解析结果仍在仓库根目录内
    #     （防止符号链接等把目标带到根目录之外）。
    # 返回 (规范化后的 POSIX 相对路径, 绝对路径)；任一项非法则返回 (None, None)。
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
    # 计算字节内容的 SHA-256 十六进制摘要，用于把报告/截图与 provenance 中记录的值比对。
    return hashlib.sha256(data).hexdigest()


def _has_placeholder_marker(text: str) -> bool:
    # 文本中是否含有占位提示词（强占位词，或独立成词的 todo / tbd）。
    return bool(_STRONG_PLACEHOLDER_RE.search(text) or _WEAK_PLACEHOLDER_RE.search(text))


def _is_placeholder_field(text: str) -> bool:
    # 判断单个字段的值是否为占位：空串不算占位（由调用方按“缺失”处理）；
    # 含强占位词，或整个字段就是 todo/tbd 时视为占位。
    stripped = text.strip()
    if not stripped:
        return False
    return bool(_STRONG_PLACEHOLDER_RE.search(stripped) or _FIELD_PLACEHOLDER_RE.match(stripped))


def _valid_timestamp(value: str) -> bool:
    # 校验 ISO 8601 时间字符串：把结尾的 Z 换成 +00:00 以兼容 fromisoformat，
    # 其余格式不合法时返回 False。
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def _html_visible_text(text: str) -> str:
    # 把 HTML 粗略还原为“用户可见文本”：先去掉 <script>/<style> 整块，
    # 再剥离所有标签、反转义 HTML 实体并合并连续空白。
    # 用于判断报告是只有代码/标签的空壳，还是真的有文字内容。
    without_blocks = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", text)
    without_tags = re.sub(r"(?s)<[^>]+>", " ", without_blocks)
    return " ".join(html_lib.unescape(without_tags).split())


def _is_valid_image(head: bytes) -> bool:
    # 通过文件头魔数识别常见图片格式（PNG、JPEG、GIF、WebP），
    # 防止把随便一个文件改个扩展名就当作截图。
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if head.startswith(b"\xff\xd8\xff"):
        return True
    if head.startswith((b"GIF87a", b"GIF89a")):
        return True
    return bool(len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP")


def _classify_pdf(data: bytes, markers: list[str]) -> tuple[str, list[str]]:
    # 判定 PDF 报告属于 placeholder / invalid / valid，并返回问题代码列表：
    #   - 前 1024 字节内有 %PDF- 头、末尾 2048 字节内有 %%EOF、且包含页对象
    #     (/Type /Page)，才认为结构完整；
    #   - 有头有尾却没有页对象 → placeholder（report_without_pages，空壳 PDF）；
    #   - 结构不完整且文件很小（< 2048 字节）并写有占位词 → placeholder；
    #     否则 → invalid（report_invalid_format）；
    #   - 结构完整后，还要求全文（忽略大小写）包含清单规定的全部内容标记
    #     （content_markers），缺少哪个就报 report_missing_marker:<标记>。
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
    # 判定 HTML 报告（如 ZAP 报告）的状态：
    #   - 没有任何可见文本 → placeholder（report_empty_html）；
    #   - 可见文本不足 400 字且含占位词 → placeholder（report_placeholder_text）；
    #   - 可见文本不足 20 字 → placeholder（report_stub_content，内容过短/空壳）；
    #   - 没有 <html 标签 → invalid（report_invalid_format）；
    #   - 源码中缺少任一清单规定的内容标记 → invalid（report_missing_marker:<标记>）。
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
    # 对一份报告文件做完整分类，返回三元组 (状态, 问题代码列表, SHA-256 或 None)。
    # 注意：即使报告内容判定为 invalid，只要文件读到了字节，仍会返回其哈希，
    # 供后续与 provenance 中声明的哈希比对。
    _, path = _resolve_repo_path(root, rel)
    if path is None or not path.exists():
        # 路径本身非法或文件不存在，都按缺失处理。
        return "missing", ["report_missing"], None
    if not path.is_file():
        return "invalid", ["report_not_a_file"], None
    try:
        data = path.read_bytes()
    except OSError:
        return "invalid", ["report_unreadable"], None
    digest = _sha256_bytes(data)
    if not data.strip():
        # 文件存在但全是空白（含 0 字节），属于空占位。
        return "placeholder", ["report_empty_file"], digest
    if expected_format == "pdf":
        state, issues = _classify_pdf(data, markers)
    elif expected_format == "html":
        state, issues = _classify_html(data, markers)
    else:
        # 清单只允许 pdf / html，其他格式直接判为不支持。
        return "invalid", [f"report_unsupported_format:{expected_format}"], digest
    return state, issues, digest


def _find_image_files(root: Path, evidence_rel: str) -> list[Path]:
    # 在指定证据目录下递归查找所有“文件头是合法图片”的文件；
    # 目录不存在或不是目录时返回空列表。用于确认证据目录里确实存有截图。
    _, evidence_dir = _resolve_repo_path(root, evidence_rel)
    if evidence_dir is None or not evidence_dir.is_dir():
        return []
    images: list[Path] = []
    for path in sorted(evidence_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                head = handle.read(16)  # 只读前 16 字节就足够判断图片魔数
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
    # 校验某工具的 provenance.json（来源绑定文件）是否把
    # “工具 — 报告 — 截图 — 必选章节”完整且一致地绑定在一起；
    # 所有发现的问题都追加到传入的 issues 列表中，由调用方统一去重汇总。
    # 检查顺序：
    #   1. 文件是否存在、可读、非空、是合法的 JSON 对象；
    #   2. format / tool 字段是否与当前工具匹配；
    #   3. scanned_target / source / scanned_at 元数据是否齐全、非占位、时间合法；
    #   4. report.path 是否等于清单声明路径，sha256 格式是否合法，
    #      且报告文件存在时实际哈希必须与声明一致；
    #   5. screenshots 列表与证据目录：至少声明一张截图、目录里至少一张真图；
    #      每张截图路径安全、位于本工具证据目录内、不重复、文件存在、是合法图片、
    #      sha256 与实际文件一致；有效绑定数量不少于清单的 min_screenshots；
    #   6. required_sections：清单列出的每个必选章节都必须显式标为 True。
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
    # 第 2 步：格式标识与实际工具名必须与清单一致。
    if data.get("format") != PROVENANCE_FORMAT:
        issues.append("provenance_format_mismatch")
    if data.get("tool") != key:
        issues.append("provenance_tool_mismatch")
    # 第 3 步：扫描目标与来源说明必须是非空、非占位的字符串。
    for field in ("scanned_target", "source"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            issues.append(f"metadata_missing:{field}")
        elif _is_placeholder_field(value):
            issues.append(f"metadata_placeholder:{field}")
    # 扫描时间必须非空、非占位，且能按 ISO 8601 解析。
    scanned_at = data.get("scanned_at")
    if not isinstance(scanned_at, str) or not scanned_at.strip():
        issues.append("metadata_missing:scanned_at")
    elif _is_placeholder_field(scanned_at) or not _valid_timestamp(scanned_at):
        issues.append("metadata_invalid:scanned_at")

    # 第 4 步：报告声明（路径 + SHA-256）必须与清单及真实文件一致。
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
            # 报告文件存在（有实际字节）时，声明哈希必须等于真实哈希；
            # 若报告缺失，则只检查哈希格式，缺失本身已由 report_missing 报告。
            issues.append("report_checksum_mismatch")

    # 第 5 步：截图声明与证据目录。
    screenshots = data.get("screenshots")
    if not isinstance(screenshots, list) or not screenshots:
        issues.append("provenance_screenshots_missing")
        screenshots = []
    if not _find_image_files(root, spec["evidence_dir"]):
        # 即使 provenance 里声明了截图，证据目录里也必须有真实图片文件。
        issues.append("screenshots_missing")
    evidence_prefix = PurePosixPath(spec["evidence_dir"])
    seen: set[str] = set()  # 记录已出现过的截图路径，用于发现重复声明
    bound_valid = 0  # 完整通过全部校验（路径、文件、图片格式、哈希）的截图数量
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
            # 截图必须位于本工具自己的证据目录（或其子目录）下，
            # 不能拿其他工具/其他目录的图片来充当截图。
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
            # 截图内容与声明哈希不符，说明截图被替换或篡改过。
            issues.append(f"{label}:checksum_mismatch")
            continue
        bound_valid += 1
    if bound_valid < int(spec.get("min_screenshots", 1)):
        # 完整通过校验的截图数量达不到清单要求的最低张数。
        issues.append("screenshots_insufficient")

    # 第 6 步：必选章节必须逐个显式确认为 True（False、缺失或其他值都算未通过）。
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
    # 保序去重：同一个问题代码只保留第一次出现，避免输出重复条目。
    return list(dict.fromkeys(items))


def evaluate_tool(root: Path, key: str, spec: dict[str, Any]) -> dict[str, Any]:
    # 评估单个工具（sonarqube 或 zap）的全部材料：
    #   1. 分类报告文件（missing / placeholder / invalid / valid）；
    #   2. 检查证据目录是否存在且里面有文件；
    #   3. 若报告是 placeholder（空/占位），直接返回 empty_placeholder，
    #      不再继续做 provenance 校验；
    #   4. 否则校验 provenance（来源绑定文件）；
    #   5. 汇总状态：
    #      - 报告缺失 + 无 provenance + 无证据文件 → missing；
    #      - 报告 valid 且无任何问题 → verified；
    #      - 其余情况 → unverified（有材料但没通过全部核验）。
    # 返回包含 label / 各路径 / state / issues 的字典。
    report_rel = spec["report_path"]
    evidence_rel = spec["evidence_dir"]
    prov_rel = spec["provenance_path"]
    issues: list[str] = []
    report_state, report_issues, report_sha = _classify_report(
        root, report_rel, spec["report_format"], list(spec.get("content_markers", []))
    )
    issues.extend(report_issues)

    # 检查证据目录是否存在、是否为空（目录为空也算缺少截图证据）。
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
        # 报告只是空文件或占位文本：材料实质上还没准备好，直接定为空占位。
        result["state"] = STATE_PLACEHOLDER
        result["issues"] = _dedupe(issues)
        return result

    # 报告存在且能读到字节（valid 或 invalid）时传入哈希，让 provenance 可以
    # 同时发现“声明哈希与实际文件不一致”；报告缺失时传 False 跳过实际哈希比对。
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
        # 报告、provenance、证据目录都找不到，才算“完全缺失”。
        state = STATE_MISSING
    elif report_state == "valid" and not issues:
        # 报告内容有效，而且其它所有检查都没报问题，才算“已核实”。
        state = STATE_VERIFIED
    else:
        # 只要有一项材料存在或有问题，就是“未核实”，需要补齐或修正。
        state = STATE_UNVERIFIED
    result["state"] = state
    result["issues"] = _dedupe(issues)
    return result


def _optional_text(entry: dict[str, Any], field: str, label: str, issues: list[str]) -> str:
    # 读取台账条目的可选文本字段（remediation / exception_reason / verification）：
    #   - 字段缺失或为 None 时视为空串；
    #   - 不是字符串时记录 invalid_<field>，按空串处理；
    #   - 去掉首尾空白后若非空且是占位词，记录 placeholder_<field>；
    #   - 返回清理后的文本供后续必填规则判断。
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
    # 解析并校验整改台账 remediation-ledger.json：
    #   1. 读取文件并检查 format 字段、entries 是否为列表；
    #   2. 逐条校验每条记录：
    #      - id 必须非空、非占位、不重复；
    #      - source 必须是材料清单中已定义的工具（sonarqube / zap）；
    #      - severity 必须在等级枚举内，status 必须在状态枚举内；
    #      - title 必须非空且非占位；
    #      - remediation / exception_reason / verification 若有值则不能是占位；
    #      - 按等级与状态检查必填项（阻断/严重/一般需整改或例外；fixed 需整改+验证；
    #        accepted-exception 需例外理由）；
    #   3. 统计各等级 / 各状态条目数，并核对每条记录的来源报告是否已 verified：
    #      - 来源报告 verified 的计入 supported_entries；
    #      - 否则进入 unsupported_entries，verify() 会据此判 ready=false。
    # 返回台账统计与问题列表。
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
            # 读取失败时已经记录了 ledger_unreadable，不再重复报 ledger_empty。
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
                # JSON 合法但顶层不是对象（例如数组或字符串），同样视为格式非法。
                issues.append("ledger_invalid_json")

    # 按等级、按状态的计数器，用于输出汇总统计。
    counts_severity = {severity: 0 for severity in SEVERITIES}
    counts_status = {status: 0 for status in LEDGER_STATUSES}
    seen_ids: set[str] = set()  # 已出现过的条目 id，用于检测重复
    supported = 0  # 来源报告已 verified 的条目数
    unsupported: list[dict[str, str]] = []  # 来源报告未核实的条目明细

    for index, entry in enumerate(entries_data):
        if not isinstance(entry, dict):
            issues.append(f"entry[{index}]:invalid_entry")
            continue
        # 校验条目 id：缺失时用下标作为标签，存在时检查占位与重复。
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

        # 来源必须是材料清单里定义的工具，并且随后会检查该工具报告是否已核实。
        source = entry.get("source")
        if source not in tools:
            issues.append(f"{label}:invalid_source")
        # 等级必须在四个枚举值内，否则后续必填规则无法适用。
        severity = entry.get("severity")
        if severity not in SEVERITIES:
            issues.append(f"{label}:invalid_severity")
        else:
            counts_severity[severity] += 1
        # 状态必须是 open / fixed / accepted-exception 之一。
        status = entry.get("status")
        if status not in LEDGER_STATUSES:
            issues.append(f"{label}:invalid_status")
        else:
            counts_status[status] += 1
        # 标题必填且不能是占位词。
        title = entry.get("title")
        if not isinstance(title, str) or not title.strip():
            issues.append(f"{label}:missing_title")
        elif _is_placeholder_field(title):
            issues.append(f"{label}:placeholder_title")

        # 三个可选文本字段：允许为空，但一旦填写就不能是占位内容。
        remediation = _optional_text(entry, "remediation", label, issues)
        exception_reason = _optional_text(entry, "exception_reason", label, issues)
        verification = _optional_text(entry, "verification", label, issues)
        # 规则 1：阻断/严重/一般 必须写清整改措施或例外理由（二者至少其一）。
        if severity in EXPLANATION_REQUIRED and not remediation and not exception_reason:
            issues.append(f"{label}:missing_remediation_or_exception")
        # 规则 2：标记为已修复(fixed)的条目，必须同时有整改措施与复测验证说明。
        if status == "fixed":
            if not remediation:
                issues.append(f"{label}:fixed_missing_remediation")
            if not verification:
                issues.append(f"{label}:fixed_missing_verification")
        # 规则 3：标记为已接受例外(accepted-exception)的条目，必须写例外理由。
        if status == "accepted-exception" and not exception_reason:
            issues.append(f"{label}:exception_missing_reason")

        # 核对来源工具的报告状态：只有报告已 verified 的条目才算“来源可核实”。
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
    # 总入口：对材料清单中的每个工具执行 evaluate_tool，再评估整改台账。
    # ready 为 true 需同时满足三个条件：
    #   1. 所有工具材料都是 verified；
    #   2. 整改台账本身没有格式/字段问题；
    #   3. 台账中没有来源报告未经核实的条目。
    # 注意：空台账（0 条）不会被当成“没有安全问题”，只是没有可统计的发现项。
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
        "mode": "offline-file-verification",  # 固定标识：本次核验完全离线只读文件
        "ready": ready,
        "tools": tools,
        "remediation_ledger": ledger,
    }


def render_text(report: dict[str, Any]) -> str:
    # 把核验报告渲染成便于人阅读的中文文本（--format text 时使用）。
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
        # 特别提醒：空台账不能解读为“扫描没有发现任何问题”。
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
    # 读取并校验材料清单 expected-materials.json：
    #   1. 能读取、能解析为 JSON 对象，且 format 字段匹配；
    #   2. tools 是非空对象，每个工具的配置项必填
    #      label / report_path / report_format / evidence_dir / provenance_path；
    #   3. report_format 只能是 pdf 或 html；
    #   4. required_sections 与 content_markers 必须是字符串列表；
    #   5. min_screenshots 必须是正整数（显式排除 bool，因为 True 也是 int）；
    #   6. 三个路径都必须能通过 _resolve_repo_path 的安全检查。
    # 任何一步失败都抛出 MaterialsError（错误码携带 key/字段名便于定位）。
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
    # 命令行入口：
    #   - 解析参数并加载材料清单（失败时打印 materials_error 并返回退出码 2）；
    #   - 校验仓库根目录存在、台账路径为合法的仓库相对路径（失败退出码 2）；
    #   - 执行离线核验，按 --format 输出 text 或 json；
    #   - 退出码：ready 为 true 返回 0，否则返回 1（便于 CI / 脚本判断）。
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
