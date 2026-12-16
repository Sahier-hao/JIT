"""只读检查验收交付物与文档门禁的公共实现。

支持两种文件来源：本地工作区（LocalTree）与 Git 提交（GitTree）。所有检查只读，
不写入目标目录，输出只含仓库相对路径、计数与问题代码，不包含本机绝对路径。
"""
import hashlib
import io
import json
import re
import subprocess
import zipfile
from pathlib import Path

PLACEHOLDER_RE = re.compile(
    r"(待补充|待完善|待填写|待组员|待人工|待签|占位符?|placeholder|lorem ipsum|\bTODO\b|\bTBD\b)",
    re.IGNORECASE,
)
PENDING_REVIEW_RE = re.compile(
    r"(待组员|待人工|待签|待审核|待复核|未签署|未填|pending|humanReviewComplete\"?\s*[:=]\s*false)",
    re.IGNORECASE,
)
AI_SOURCE_RE = re.compile(r"\[(AI生成|AI生成-人工修改|手写)\]")
HUMAN_SIGN_RE = re.compile(r"(审核人|撰写人|签署人|签字人|验收人)[：:]\s*[一-龥A-Za-z]")
DATE_RE = re.compile(r"20\d{2}[-/年.]\s?\d{1,2}")
METHODS = {"get", "post", "put", "patch", "delete"}
PARAM_RE = re.compile(r"\{[^}]+\}")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
IGNORED_PARTS = {"__pycache__", "node_modules", ".venv", ".git"}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def is_placeholder_text(text):
    stripped = (text or "").strip()
    if not stripped:
        return True
    if len(stripped) < 80 and PLACEHOLDER_RE.search(stripped):
        return True
    return False


def looks_like_image(data):
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or data.startswith((b"GIF87a", b"GIF89a"))
        or (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


def result(status, *, evidence=None, problems=None, details=None, binding_commit=None):
    payload = {
        "status": status,
        "evidence": evidence or [],
        "problems": problems or [],
        "details": details or {},
    }
    if binding_commit:
        payload["bindingCommit"] = binding_commit
    return payload


class LocalTree:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _path(self, rel):
        return self.root / rel.strip("/").replace("\\", "/")

    def exists(self, rel):
        return self._path(rel).exists()

    def is_dir(self, rel):
        return self._path(rel).is_dir()

    def is_file(self, rel):
        return self._path(rel).is_file()

    def read_bytes(self, rel):
        return self._path(rel).read_bytes()

    def read_text(self, rel):
        return self.read_bytes(rel).decode("utf-8", errors="replace")

    def size(self, rel):
        return self._path(rel).stat().st_size

    def list_files(self, rel):
        target = self._path(rel)
        if target.is_file():
            return [rel.strip("/")]
        if not target.is_dir():
            return []
        files = []
        for child in sorted(target.rglob("*")):
            if not child.is_file():
                continue
            parts = child.relative_to(self.root).parts
            if any(part in IGNORED_PARTS for part in parts):
                continue
            files.append(child.relative_to(self.root).as_posix())
        return files


class GitTree:
    """只读访问某个提交的文件树，不切换/修改工作区。"""

    def __init__(self, repo, ref):
        self.repo = str(repo)
        self.ref = ref
        output = self._git(["ls-tree", "-r", "--name-only", "-z", ref])
        names = output.decode("utf-8", errors="replace").split("\0")
        self.files = {line.strip() for line in names if line.strip()}
        self._cache = {}

    def _git(self, args):
        completed = subprocess.run(
            ["git", *args], cwd=self.repo, capture_output=True, timeout=120,
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr.decode("utf-8", errors="replace").strip())
        return completed.stdout

    def exists(self, rel):
        rel = rel.strip("/")
        return rel in self.files or any(item.startswith(rel + "/") for item in self.files)

    def is_dir(self, rel):
        prefix = rel.strip("/") + "/"
        return any(item.startswith(prefix) for item in self.files)

    def is_file(self, rel):
        return rel.strip("/") in self.files

    def read_bytes(self, rel):
        rel = rel.strip("/")
        if rel not in self._cache:
            self._cache[rel] = self._git(["show", f"{self.ref}:{rel}"])
        return self._cache[rel]

    def read_text(self, rel):
        return self.read_bytes(rel).decode("utf-8", errors="replace")

    def size(self, rel):
        rel = rel.strip("/")
        if rel in self._cache:
            return len(self._cache[rel])
        output = self._git(["cat-file", "-s", f"{self.ref}:{rel}"])
        return int(output.decode("ascii").strip())

    def list_files(self, rel):
        rel = rel.strip("/")
        prefix = rel + "/"
        matches = [
            item for item in self.files
            if (item == rel or item.startswith(prefix))
            and not any(part in IGNORED_PARTS for part in item.split("/"))
        ]
        return sorted(matches)


# ---------------------------------------------------------------------------
# 通用文档与交付物检查
# ---------------------------------------------------------------------------

def check_markdown_links(tree, include_evidence=False):
    """按 check_docs_links.py 的范围检查相对链接；返回问题列表。"""
    from urllib.parse import unquote

    link_re = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
    skip_prefixes = ("http://", "https://", "mailto:", "tel:", "data:", "#")
    documents = [name for name in ("README.md", "AGENTS.md") if tree.is_file(name)]
    for path in tree.list_files("docs"):
        if not path.endswith(".md"):
            continue
        parts = path.split("/")[1:]
        if not include_evidence and set(parts) & {"evidence", "汇报", "课程资料"}:
            continue
        if not include_evidence and len(parts) > 1 and parts[0] in {"审计", "计划"}:
            if not path.split("/")[-1].startswith("2026-11-19"):
                continue
        documents.append(path)
    problems = []
    for document in sorted(set(documents)):
        text = tree.read_text(document)
        for number, line in enumerate(text.splitlines(), start=1):
            for match in link_re.finditer(line):
                value = match.group(1).strip()
                if value.startswith("<") and value.endswith(">"):
                    value = value[1:-1].strip()
                if not value or value.startswith(skip_prefixes):
                    continue
                value = value.split("#", 1)[0].split("?", 1)[0]
                if not value or value.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", value):
                    continue
                target = unquote(value)
                parent = "/".join(document.split("/")[:-1])
                parts = []
                for piece in (parent.split("/") if parent else []) + target.replace("\\", "/").split("/"):
                    if piece in ("", "."):
                        continue
                    if piece == "..":
                        if not parts:
                            parts.append("..")
                        else:
                            parts.pop()
                    else:
                        parts.append(piece)
                resolved = "/".join(parts)
                if parts and parts[0] == "..":
                    problems.append(f"{document}:{number}: 链接越出仓库：{target}")
                elif not tree.exists(resolved):
                    problems.append(f"{document}:{number}: 目标不存在：{target}")
    return problems


def openapi_operations(tree, rel="docs/api/openapi.yaml"):
    try:
        import yaml
    except ImportError:
        return None
    if not tree.is_file(rel):
        return set()
    document = yaml.safe_load(tree.read_text(rel)) or {}
    operations = set()
    for path, item in (document.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method in item:
            if method.lower() in METHODS:
                operations.add((method.upper(), PARAM_RE.sub("{}", path)))
    return operations


def allowlisted_operations(tree, rel="docs/api/openapi-undocumented.txt"):
    found = set()
    if not tree.is_file(rel):
        return found
    for line in tree.read_text(rel).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        method, _, path = line.partition(" ")
        if method and path:
            found.add((method.upper(), PARAM_RE.sub("{}", path)))
    return found


def check_openapi_snapshot(tree):
    """用仓库跟踪的生成契约快照核对人工契约/已知缺口清单（只读，不导入应用代码）。"""
    generated = openapi_operations(tree, "docs/api/openapi.generated.yaml")
    if generated is None:
        return None
    curated = openapi_operations(tree, "docs/api/openapi.yaml") or set()
    allowlisted = allowlisted_operations(tree)
    missing = sorted(generated - curated - allowlisted)
    stale = sorted(allowlisted & curated)
    return {
        "generatedOperations": len(generated),
        "curatedOperations": len(curated),
        "allowlistedOperations": len(allowlisted),
        "missing": [f"{method} {path}" for method, path in missing],
        "staleAllowlist": [f"{method} {path}" for method, path in stale],
        "passed": not missing and not stale,
    }


def detect_version(tree):
    """从 README 抽取数据库迁移声明并读取代码 VERSION。"""
    readme = tree.read_text("README.md") if tree.is_file("README.md") else ""
    declared = None
    for line in readme.splitlines():
        if "数据库迁移" in line and "第" in line:
            declared = line.strip()
            break
    version = None
    rel = "backend/jit_baseline/storage/catalog_storage.py"
    if tree.is_file(rel):
        text = tree.read_text(rel)
        numbers = [int(value) for value in re.findall(r"\((\d+),\s*Path", text)]
        if numbers:
            version = max(numbers)
    declared_number = None
    if declared:
        match = re.search(r"第\s*(\d+)\s*版", declared)
        if match:
            declared_number = int(match.group(1))
    return {
        "declared": declared,
        "declaredVersion": declared_number,
        "actualVersion": version,
        "passed": declared_number is not None and declared_number == version,
    }


def _find_xlsx_summary(tree, rel):
    try:
        from openpyxl import load_workbook
    except ImportError:
        data = tree.read_bytes(rel)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            text = "".join(
                archive.read(name).decode("utf-8", errors="ignore")
                for name in archive.namelist() if name.endswith(".xml")
            )
        return {"sheets": [], "caseRows": 0, "hasSourceColumn": "来源" in text,
                "hasAiMarkers": bool(AI_SOURCE_RE.search(text)), "parseError": "openpyxl-missing"}
    try:
        workbook = load_workbook(io.BytesIO(tree.read_bytes(rel)), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - 坏文件需要转成可报告的问题
        return {"sheets": [], "caseRows": 0, "hasSourceColumn": False,
                "hasAiMarkers": False, "parseError": f"{type(exc).__name__}"}
    sheets = list(workbook.sheetnames)
    case_rows = 0
    has_source_column = False
    has_ai_markers = False
    for sheet in workbook.worksheets:
        if "用例" not in sheet.title and "case" not in sheet.title.lower():
            continue
        header = None
        case_column = None
        for row in sheet.iter_rows(values_only=True):
            values = [str(cell).strip() if cell is not None else "" for cell in row]
            if header is None:
                if any("用例编号" in value or value in ("编号", "用例ID", "用例编号") for value in values):
                    header = values
                    for index, value in enumerate(values):
                        if "用例编号" in value or value in ("编号", "用例ID"):
                            case_column = index
                            break
                    if any(value in ("来源", "来源标注") for value in header):
                        has_source_column = True
                    continue
            if case_column is not None and case_column < len(values):
                if re.match(r"^[A-Za-z]{1,8}-\d+$", values[case_column]):
                    case_rows += 1
            joined = " ".join(values)
            if AI_SOURCE_RE.search(joined):
                has_ai_markers = True
    return {
        "sheets": sheets,
        "caseRows": case_rows,
        "hasSourceColumn": has_source_column,
        "hasAiMarkers": has_ai_markers,
        "parseError": None,
    }


def markdown_has_source_column(text):
    """检查 Markdown 表格表头是否有“来源/来源标注”列，或正文有显式来源标签。"""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if any(cell in ("来源", "来源标注") for cell in cells):
            return True
    return bool(AI_SOURCE_RE.search(text))


def check_case_document(tree, rel):
    if rel.endswith(".xlsx"):
        summary = _find_xlsx_summary(tree, rel)
        problems = []
        if summary["parseError"]:
            problems.append(f"xlsx_unreadable:{summary['parseError']}")
        if summary["caseRows"] <= 0:
            problems.append("no_case_rows")
        if not summary["hasSourceColumn"] and not summary["hasAiMarkers"]:
            problems.append("missing_source_column")
        return {
            "file": rel,
            "rows": summary["caseRows"],
            "sourceColumn": summary["hasSourceColumn"],
            "aiMarkers": summary["hasAiMarkers"],
            "problems": problems,
        }
    text = tree.read_text(rel)
    rows = [line for line in text.splitlines() if "|" in line and re.search(r"\|\s*(FT|AC|SYS|S|T)-?\d+", line)]
    has_source = markdown_has_source_column(text)
    has_markers = bool(AI_SOURCE_RE.search(text))
    problems = []
    if not rows:
        problems.append("no_case_rows")
    if not has_source and not has_markers:
        problems.append("missing_source_column")
    return {
        "file": rel, "rows": len(rows), "sourceColumn": has_source,
        "aiMarkers": has_markers, "problems": problems,
    }


def _case_documents(tree, prefix, patterns):
    candidates = []
    for path in tree.list_files(prefix):
        name = path.rsplit("/", 1)[-1]
        if path.endswith(".xlsx") and any(key in name for key in patterns):
            candidates.append(path)
        elif path.endswith(".md") and any(key in name for key in patterns):
            candidates.append(path)
    return candidates


def evaluate_functional(tree, base="system_test/functional"):
    """识别 #161 实际结构：用例 xlsx、报告 md、results/results.json、evidence/screenshots。"""
    if not tree.exists(base):
        return result("missing", details={"path": base})
    files = tree.list_files(base)
    if not files:
        return result("directory-only", details={"path": base, "reason": "empty-directory"})
    case_docs = _case_documents(tree, base, ("用例", "test_cases"))
    results_rel = next((p for p in files if p == f"{base}/results/results.json"), None)
    report_candidates = [
        p for p in files if p.startswith(f"{base}/") and p.endswith(".md")
    ]
    report_rel = next(
        (p for p in report_candidates if "报告" in p.rsplit("/", 1)[-1]),
        next((p for p in report_candidates if p == f"{base}/README.md"), None),
    )
    scripts = [p for p in files if p.startswith(f"{base}/scripts/")]
    screenshots = [
        p for p in files if p.lower().endswith(IMAGE_EXT) and p.startswith(f"{base}/evidence/")
    ]
    valid_shots = []
    for shot in screenshots:
        try:
            data = tree.read_bytes(shot)
            if len(data) > 1024 and looks_like_image(data):
                valid_shots.append(shot)
        except Exception:  # noqa: BLE001
            continue
    details = {
        "path": base,
        "caseFiles": case_docs,
        "resultFiles": [results_rel] if results_rel else [],
        "reportFile": report_rel,
        "scripts": scripts,
        "screenshots": len(valid_shots),
    }
    problems = []
    case_summary = check_case_document(tree, case_docs[0]) if case_docs else None
    if case_summary:
        details["caseSummary"] = {key: case_summary[key]
                                  for key in ("file", "rows", "sourceColumn", "aiMarkers")}
        problems.extend(case_summary["problems"])
    else:
        problems.append("missing_case_document")
    results_summary = None
    if results_rel:
        try:
            payload = json.loads(tree.read_text(results_rel))
            counts = payload.get("counts") or {}
            total = int(counts.get("total") or 0)
            passed = int(counts.get("passed") or 0)
            failed = int(counts.get("failed") or 0)
            results_summary = {"total": total, "passed": passed, "failed": failed}
            details["results"] = results_summary
            if total <= 0:
                problems.append("empty_results")
            if failed > 0:
                problems.append("failed_cases")
        except (ValueError, TypeError):
            problems.append("results_unreadable")
    else:
        problems.append("missing_results_json")
    if report_rel:
        report_text = tree.read_text(report_rel)
        if is_placeholder_text(report_text) or len(report_text.strip()) < 200:
            problems.append("report_placeholder")
        if PENDING_REVIEW_RE.search(report_text):
            problems.append("pending_review_marker")
    else:
        problems.append("missing_report")
    if not valid_shots:
        problems.append("missing_screenshots")
    evidence = [p for p in [*case_docs, results_rel, report_rel] if p]
    evidence.extend(valid_shots[:3])
    real_execution = bool(results_summary and results_summary["total"] > 0 and valid_shots)
    if not real_execution:
        return result("directory-only", evidence=evidence, problems=problems, details=details)
    pending = any(problem in (
        "missing_source_column", "pending_review_marker", "failed_cases", "report_placeholder",
    ) for problem in problems)
    status = "pending-signature" if pending else "present"
    return result(status, evidence=evidence, problems=problems, details=details)


def evaluate_supplement(tree, base="system_test/functional_supplement"):
    """扫描补充目录：目录存在但无执行结果/截图不算真实证据。"""
    if not tree.exists(base):
        return result("missing", details={"path": base})
    files = tree.list_files(base)
    meaningful = [p for p in files if p.rsplit("/", 1)[-1] not in (".gitkeep", ".keep", ".DS_Store")]
    if not meaningful:
        return result("directory-only", details={"path": base, "reason": "empty-directory"})
    results = []
    result_files = []
    for path in meaningful:
        if not path.endswith(".json"):
            continue
        try:
            payload = json.loads(tree.read_text(path))
        except ValueError:
            continue
        if isinstance(payload, dict):
            counts = payload.get("counts") if isinstance(payload.get("counts"), dict) else payload
            total = counts.get("total") if isinstance(counts, dict) else None
            entries = payload.get("results") or payload.get("cases") or payload.get("executions")
            if isinstance(total, int) and total > 0:
                results.append({"file": path, "total": total,
                                "passed": int(counts.get("passed") or 0),
                                "failed": int(counts.get("failed") or 0)})
                result_files.append(path)
            elif isinstance(entries, list) and entries:
                results.append({"file": path, "total": len(entries), "passed": None, "failed": None})
                result_files.append(path)
    screenshots = [p for p in meaningful if p.lower().endswith(IMAGE_EXT)]
    valid_shots = []
    for shot in screenshots:
        try:
            data = tree.read_bytes(shot)
            if len(data) > 1024 and looks_like_image(data):
                valid_shots.append(shot)
        except Exception:  # noqa: BLE001
            continue
    case_docs = _case_documents(tree, base, ("用例", "case", "test"))
    case_summaries = [check_case_document(tree, path) for path in case_docs]
    markdown_files = [p for p in meaningful if p.endswith(".md")]
    reports = [p for p in markdown_files if not is_placeholder_text(tree.read_text(p))]
    details = {
        "path": base,
        "files": len(meaningful),
        "caseFiles": case_docs,
        "caseSummaries": [
            {key: summary[key] for key in ("file", "rows", "sourceColumn", "aiMarkers")}
            for summary in case_summaries
        ],
        "resultFiles": result_files,
        "results": results,
        "screenshots": len(valid_shots),
        "reports": reports,
    }
    problems = []
    for summary in case_summaries:
        problems.extend(summary["problems"])
    if not case_docs:
        problems.append("missing_case_document")
    for item in results:
        if item["failed"]:
            problems.append("failed_cases")
    pending_text = False
    for path in markdown_files + result_files:
        if path.endswith(".json"):
            text = tree.read_text(path)
        else:
            text = tree.read_text(path)
        if PENDING_REVIEW_RE.search(text):
            pending_text = True
    if pending_text:
        problems.append("pending_review_marker")
    real_execution = bool((results or valid_shots) and (reports or result_files or valid_shots))
    if not real_execution:
        return result("directory-only", evidence=meaningful[:5], problems=problems,
                      details={**details, "reason": "scaffold-or-docs-only"})
    evidence = [*case_docs, *result_files, *reports[:2], *valid_shots[:3]]
    pending = pending_text or any(problem in (
        "missing_source_column", "missing_case_document", "failed_cases",
    ) for problem in problems)
    status = "pending-signature" if pending else "present"
    return result(status, evidence=evidence, problems=problems, details=details)


def _security_defaults():
    return {
        "sonarqube": {
            "label": "SonarQube 静态扫描",
            "report_path": "system_test/security/sonarqube-report.pdf",
            "report_format": "pdf",
            "evidence_dir": "docs/evidence/security/sonarqube",
            "provenance_path": "docs/evidence/security/sonarqube/provenance.json",
            "required_sections": [
                "scan_overview", "quality_gate", "issues_by_severity", "coverage", "duplication",
            ],
            "content_markers": [],
            "min_screenshots": 1,
        },
        "zap": {
            "label": "OWASP ZAP 动态扫描",
            "report_path": "system_test/security/zap-report.html",
            "report_format": "html",
            "evidence_dir": "docs/evidence/security/zap",
            "provenance_path": "docs/evidence/security/zap/provenance.json",
            "required_sections": [
                "scan_target", "alerts_by_risk_and_confidence",
                "request_response_evidence", "remediation_advice",
            ],
            "content_markers": ["zap", "alert", "risk"],
            "min_screenshots": 1,
        },
    }


def _security_materials(tree):
    defaults = _security_defaults()
    rel = "system_test/security/expected-materials.json"
    if not tree.is_file(rel):
        return defaults
    try:
        document = json.loads(tree.read_text(rel))
    except ValueError:
        return defaults
    tools = document.get("tools") or {}
    merged = {}
    for name, default in defaults.items():
        item = dict(default)
        if isinstance(tools.get(name), dict):
            item.update({key: value for key, value in tools[name].items() if value is not None})
        merged[name] = item
    return merged


def evaluate_security(tree, tool):
    materials = _security_materials(tree).get(tool)
    if not materials:
        return result("missing", problems=["unknown_tool"])
    report_rel = materials["report_path"]
    evidence_dir = materials["evidence_dir"]
    provenance_rel = materials["provenance_path"]
    report_exists = tree.is_file(report_rel)
    prov_exists = tree.is_file(provenance_rel)
    evidence_files = [
        p for p in tree.list_files(evidence_dir) if p.rsplit("/", 1)[-1] != ".gitkeep"
    ]
    security_files = tree.list_files("system_test/security")
    details = {
        "tool": tool,
        "reportPath": report_rel,
        "evidenceDir": evidence_dir,
        "provenancePath": provenance_rel,
        "reportExists": report_exists,
        "evidenceFiles": len(evidence_files),
        "provenanceExists": prov_exists,
    }
    if not report_exists and not evidence_files and not prov_exists:
        if security_files or tree.is_dir("system_test/security"):
            return result("directory-only", details={
                **details, "reason": "security-scaffold-only",
                "scaffoldFiles": security_files[:8],
            })
        return result("missing", details=details)
    problems = []
    if not report_exists:
        problems.append("report_missing")
    if not evidence_files:
        problems.append("evidence_dir_missing")
    if not prov_exists:
        problems.append("provenance_missing")
    report_valid = False
    if report_exists:
        try:
            data = tree.read_bytes(report_rel)
        except Exception:  # noqa: BLE001
            data = b""
        details["reportBytes"] = len(data)
        if len(data) < 1024:
            problems.append("report_empty_or_too_small")
        elif materials.get("report_format") == "pdf":
            if not data.startswith(b"%PDF"):
                problems.append("report_not_pdf")
            else:
                report_valid = True
        elif materials.get("report_format") == "html":
            text = data.decode("utf-8", errors="ignore")
            visible = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", text)
            visible = re.sub(r"(?s)<[^>]+>", " ", visible).strip()
            markers = materials.get("content_markers") or []
            if len(visible) < 40 or is_placeholder_text(visible):
                problems.append("report_placeholder")
            elif markers and not all(marker.lower() in text.lower() for marker in markers):
                problems.append("report_missing_content_markers")
            else:
                report_valid = True
        else:
            report_valid = len(data) >= 1024
    provenance = None
    if prov_exists:
        try:
            provenance = json.loads(tree.read_text(provenance_rel))
        except ValueError:
            problems.append("provenance_invalid_json")
    verified = report_valid and provenance is not None
    if provenance is not None:
        if provenance.get("format") != "security-evidence-provenance-v1":
            problems.append("provenance_format_invalid")
            verified = False
        if str(provenance.get("tool", "")).lower() != tool:
            problems.append("provenance_tool_mismatch")
            verified = False
        report_meta = provenance.get("report") or {}
        if report_meta.get("path") != report_rel:
            problems.append("provenance_report_path_mismatch")
            verified = False
        if report_exists and provenance.get("format") == "security-evidence-provenance-v1":
            digest = sha256_bytes(tree.read_bytes(report_rel))
            if report_meta.get("sha256") != digest:
                problems.append("provenance_report_sha256_mismatch")
                verified = False
        required = materials.get("required_sections") or []
        sections = provenance.get("required_sections") or {}
        if not required or any(sections.get(section) is not True for section in required):
            problems.append("provenance_required_sections_incomplete")
            verified = False
        screenshots = provenance.get("screenshots") or []
        valid_shots = 0
        if not isinstance(screenshots, list):
            screenshots = []
        for item in screenshots:
            shot_rel = item.get("path") if isinstance(item, dict) else None
            if not isinstance(shot_rel, str) or not shot_rel.startswith(evidence_dir + "/"):
                continue
            if not tree.is_file(shot_rel):
                continue
            data = tree.read_bytes(shot_rel)
            if looks_like_image(data) and sha256_bytes(data) == item.get("sha256"):
                valid_shots += 1
        details["screenshots"] = valid_shots
        if valid_shots < int(materials.get("min_screenshots") or 1):
            problems.append("provenance_screenshots_missing_or_mismatch")
            verified = False
    if report_exists and not report_valid:
        return result("directory-only", problems=problems, details={
            **details, "reason": "empty_placeholder",
        })
    if not report_exists and not prov_exists and evidence_files:
        return result("directory-only", problems=problems, details={
            **details, "reason": "evidence-without-report",
        })
    if verified:
        return result("present", evidence=[report_rel, provenance_rel], details=details)
    return result("pending-signature", evidence=[p for p in [report_rel, provenance_rel] if p],
                  problems=sorted(set(problems)), details={**details, "securityState": "unverified"})


def evaluate_manual_doc(tree, rel):
    if not tree.is_file(rel):
        return result("missing", details={"path": rel})
    text = tree.read_text(rel)
    problems = []
    if is_placeholder_text(text) or len(text.strip()) < 80:
        problems.append("placeholder_or_empty")
    if not HUMAN_SIGN_RE.search(text):
        problems.append("missing_human_signature")
    if not DATE_RE.search(text):
        problems.append("missing_date")
    status = "present" if not problems else "pending-signature"
    return result(status, evidence=[rel], problems=problems, details={"path": rel})


def evaluate_acceptance_cases(tree, rel="acceptance_test/acceptance_cases.md"):
    if not tree.is_file(rel):
        return result("missing", details={"path": rel})
    text = tree.read_text(rel)
    rows = re.findall(r"^\|\s*(AC-[A-Z]+-\d+)\s*\|", text, re.MULTILINE)
    markers = AI_SOURCE_RE.findall(text)
    problems = []
    if len(set(rows)) < 15:
        problems.append("fewer_than_15_cases")
    if not markers:
        problems.append("missing_source_labels")
    pending = bool(re.search(r"待组员|待人工|待签|待审核|待复核|待确认", text))
    if pending:
        problems.append("pending_human_review")
    details = {
        "path": rel,
        "cases": len(set(rows)),
        "sourceMarkers": len(markers),
        "pendingHumanReview": pending,
    }
    status = "pending-signature" if pending or problems else "present"
    return result(status, evidence=[rel], problems=problems, details=details)


def evaluate_acceptance_execution(tree):
    persistent = []
    for path in tree.list_files("docs/evidence"):
        parts = path.split("/")
        if len(parts) >= 3 and parts[2].startswith("acceptance-test-"):
            name = "/".join(parts[:3])
            if name not in persistent:
                persistent.append(name)
    persistent.sort(reverse=True)
    ev_dir = persistent[0] if persistent else None
    if ev_dir:
        manifest = f"{ev_dir}/MANIFEST.sha256"
        verification = f"{ev_dir}/verification.json"
        shots = [p for p in tree.list_files(ev_dir) if p.lower().endswith(IMAGE_EXT)]
        json_files = [p for p in tree.list_files(ev_dir) if p.endswith(".json")]
        if not tree.is_file(verification) or not tree.is_file(manifest):
            return result("pending-signature", evidence=[ev_dir],
                          problems=["evidence_not_frozen"],
                          details={"path": ev_dir, "screenshots": len(shots)})
        try:
            payload = json.loads(tree.read_text(verification))
        except ValueError:
            return result("pending-signature", evidence=[ev_dir], problems=["verification_unreadable"],
                          details={"path": ev_dir})
        candidate = payload.get("candidateCommit") or payload.get("productBaselineCommit")
        details = {
            "path": ev_dir,
            "candidateCommit": candidate,
            "candidateBranch": payload.get("candidateBranch"),
            "screenshots": len(shots),
            "jsonFiles": len(json_files),
            "summary": payload.get("summary"),
        }
        if not shots or not json_files:
            return result("pending-signature", evidence=[ev_dir],
                          problems=["evidence_incomplete"], details=details)
        return result("present", evidence=[verification, manifest],
                      details=details, binding_commit=candidate)
    runtime = "acceptance_test/execution_records"
    files = tree.list_files(runtime)
    shots = [p for p in files if p.lower().endswith(IMAGE_EXT)]
    json_files = [p for p in files if p.endswith(".json")]
    if shots and json_files and tree.is_file(f"{runtime}/playwright-results.json"):
        return result("present", evidence=[f"{runtime}/playwright-results.json"], details={
            "path": runtime,
            "frozen": False,
            "note": "运行工作区已生成真实执行记录；持久脱敏证据由 package_evidence.py 显式冻结",
            "screenshots": len(shots),
            "jsonFiles": len(json_files),
        })
    if tree.exists("acceptance_test") or tree.exists(runtime):
        return result("directory-only", details={"path": runtime, "reason": "no-execution-evidence"})
    return result("missing", details={"path": runtime})
