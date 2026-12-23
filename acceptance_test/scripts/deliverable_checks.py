# 文件导读：deliverable_checks.py —— 交付物与文档门禁只读检查公共库
# 用途：为 inventory_deliverables.py / compare_doc_gates.py / test_tooling.py 提供：
#   - LocalTree（读本地工作区）与 GitTree（只读 git 对象，不切换分支）两种文件树；
#   - 文档链接检查、OpenAPI 快照核对、README 迁移版本核对；
#   - 系统功能测试、功能补充测试、安全扫描材料、人工文档、验收用例表、验收执行记录
#     的分类评估；每个评估返回 {status, evidence, problems, details}。
# 状态语义（六类）：present 真实证据齐备；pending-signature 有材料但缺人工签署/来源列/报告等；
#   historical 绑定旧契约/旧提交；unmerged-branch 仅存在于未合入分支；
#   directory-only 只有目录/脚手架/占位文件；missing 缺失。
# 对应验收项：AC-DOC-01（版本核对）、AC-DOC-02（OpenAPI 契约核对）、AC-DOC-03（链接检查）、
#   AC-DOC-04（四类交付物盘点的底层评估函数）。
# 依赖：Python 标准库；xlsx 解析优先 openpyxl（缺失退化为 zip 读 XML）；OpenAPI 解析需要 PyYAML。
# 运行方式：作为库被导入，不单独运行。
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

# 占位文本关键词：短文本（<80 字符）命中这些词即视为占位/待办，而不是真实内容。
PLACEHOLDER_RE = re.compile(
    r"(待补充|待完善|待填写|待组员|待人工|待签|占位符?|placeholder|lorem ipsum|\bTODO\b|\bTBD\b)",
    re.IGNORECASE,
)
# 待人工复核/签署标记：文本或 JSON 中出现这些词，说明人工审核尚未完成。
PENDING_REVIEW_RE = re.compile(
    r"(待组员|待人工|待签|待审核|待复核|未签署|未填|pending|humanReviewComplete\"?\s*[:=]\s*false)",
    re.IGNORECASE,
)
# 用例来源标注：[AI生成]、[AI生成-人工修改] 或 [手写]。
AI_SOURCE_RE = re.compile(r"\[(AI生成|AI生成-人工修改|手写)\]")
# 人工签署行：“审核人/撰写人/签署人/签字人/验收人：姓名（中文或字母）”。
HUMAN_SIGN_RE = re.compile(r"(审核人|撰写人|签署人|签字人|验收人)[：:]\s*[一-龥A-Za-z]")
# 日期写法：“2026-12-17”“2026/12/17”“2026年12月”等。
DATE_RE = re.compile(r"20\d{2}[-/年.]\s?\d{1,2}")
# OpenAPI 中表示 HTTP 操作的方法名集合。
METHODS = {"get", "post", "put", "patch", "delete"}
# 路径参数 {id} 等统一替换为 {}，便于不同版本间比较接口集合。
PARAM_RE = re.compile(r"\{[^}]+\}")
# 认可的截图扩展名。
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
# 列目录时跳过的常见生成/依赖目录，避免把缓存计入交付物。
IGNORED_PARTS = {"__pycache__", "node_modules", ".venv", ".git"}


# 计算字节串的 SHA-256 十六进制摘要。
def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


# 判断文本是否为空，或“不足 80 字符且命中占位关键词”，是则视为占位内容。
def is_placeholder_text(text):
    stripped = (text or "").strip()
    if not stripped:
        return True
    if len(stripped) < 80 and PLACEHOLDER_RE.search(stripped):
        return True
    return False


# 通过文件头魔数识别 PNG/JPEG/GIF/WEBP，不依赖文件扩展名。
def looks_like_image(data):
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or data.startswith((b"GIF87a", b"GIF89a"))
        or (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


# 构造统一评估结果：status + evidence（证据路径列表）+ problems（问题代码列表）+ details（细项）；
# 可选附带 bindingCommit（该证据绑定的代码提交，供盘点做绑定校验）。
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


# 本地工作区文件树：所有路径相对 root，读文件只读不写。
class LocalTree:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _path(self, rel):
        # 把仓库相对路径（去掉首尾斜杠、统一为正斜杠）拼接到根目录。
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
        # 递归列出某目录下所有文件（相对 root、使用 / 分隔），跳过 IGNORED_PARTS 中的目录；
        # 若 rel 本身是文件则只返回它自己。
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
    # 构造时用 git ls-tree 一次性列出该提交的全部文件路径到 self.files，后续查询都在内存中判断。

    def __init__(self, repo, ref):
        self.repo = str(repo)
        self.ref = ref
        output = self._git(["ls-tree", "-r", "--name-only", "-z", ref])
        names = output.decode("utf-8", errors="replace").split("\0")
        self.files = {line.strip() for line in names if line.strip()}
        self._cache = {}

    def _git(self, args):
        # 执行只读 git 命令；失败时抛 RuntimeError（携带 git 的 stderr）。
        completed = subprocess.run(
            ["git", *args], cwd=self.repo, capture_output=True, timeout=120,
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr.decode("utf-8", errors="replace").strip())
        return completed.stdout

    def exists(self, rel):
        # 路径本身或以其为前缀的文件在提交中存在，即认为该路径存在。
        rel = rel.strip("/")
        return rel in self.files or any(item.startswith(rel + "/") for item in self.files)

    def is_dir(self, rel):
        # 只要存在以“路径/”开头的文件，就说明该路径是目录。
        prefix = rel.strip("/") + "/"
        return any(item.startswith(prefix) for item in self.files)

    def is_file(self, rel):
        # 精确命中 self.files 才算文件。
        return rel.strip("/") in self.files

    def read_bytes(self, rel):
        # 用 git show <commit>:<path> 读取内容并按路径缓存，同一个文件只调用一次 git。
        rel = rel.strip("/")
        if rel not in self._cache:
            self._cache[rel] = self._git(["show", f"{self.ref}:{rel}"])
        return self._cache[rel]

    def read_text(self, rel):
        return self.read_bytes(rel).decode("utf-8", errors="replace")

    def size(self, rel):
        # 优先取已缓存内容的字节长度；否则用 git cat-file -s 查询对象大小。
        rel = rel.strip("/")
        if rel in self._cache:
            return len(self._cache[rel])
        output = self._git(["cat-file", "-s", f"{self.ref}:{rel}"])
        return int(output.decode("ascii").strip())

    def list_files(self, rel):
        # 从已列出的文件集合中筛出该目录（或文件）下的路径，并跳过生成/依赖目录。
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
    # 匹配 Markdown 图片/链接语法 [文字](目标)。
    skip_prefixes = ("http://", "https://", "mailto:", "tel:", "data:", "#")
    # 跳过外部 URL、mailto/tel/data 与页内锚点；只检查仓库内相对链接。
    # 收集待检查文档：README.md、AGENTS.md 加上 docs/ 下常规 .md（默认排除 evidence/汇报/课程资料与历史审计/计划目录）。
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
    # 逐文档逐行解析链接：去掉 #锚点与 ?查询串，跳过以 / 或盘符开头的绝对路径，
    # 再按文档所在目录规范化 . 与 ..。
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
                # 规范化后若越出仓库根目录，或目标在文件树中不存在，都记为问题。
                if parts and parts[0] == "..":
                    problems.append(f"{document}:{number}: 链接越出仓库：{target}")
                elif not tree.exists(resolved):
                    problems.append(f"{document}:{number}: 目标不存在：{target}")
    return problems


# 解析 OpenAPI YAML，返回 (METHOD, 规范化路径) 集合；PyYAML 缺失返回 None，文件不存在返回空集合。
def openapi_operations(tree, rel="docs/api/openapi.yaml"):
    try:
        import yaml
    except ImportError:
        return None
    if not tree.is_file(rel):
        return set()
    document = yaml.safe_load(tree.read_text(rel)) or {}
    # 遍历 paths 下每个路径的 GET/POST/PUT/PATCH/DELETE 方法，路径参数统一替换成 {}。
    operations = set()
    for path, item in (document.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method in item:
            if method.lower() in METHODS:
                operations.add((method.upper(), PARAM_RE.sub("{}", path)))
    return operations


# 解析已知缺口豁免清单：每行“METHOD /path”，忽略空行与 # 注释行，路径参数同样规范化。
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
    # generated（生成快照）与 curated（人工契约）比较：生成有而人工契约与豁免清单都没有的记 missing；
    # 豁免了但人工契约其实已写明的记 stale（过时豁免）；两者都为空才 passed=True。
    # 生成快照来自 docs/api/openapi.generated.yaml；人工契约来自 docs/api/openapi.yaml。
    generated = openapi_operations(tree, "docs/api/openapi.generated.yaml")
    if generated is None:
        return None
    curated = openapi_operations(tree, "docs/api/openapi.yaml") or set()
    allowlisted = allowlisted_operations(tree)
    # 两项差集：缺失操作（漏写契约也未豁免）与过时豁免（人工契约已覆盖）。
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
    # 在 README 中找同时包含“数据库迁移”与“第”的第一行作为声明行，并抽取“第 N 版”。
    readme = tree.read_text("README.md") if tree.is_file("README.md") else ""
    declared = None
    for line in readme.splitlines():
        if "数据库迁移" in line and "第" in line:
            declared = line.strip()
            break
    version = None
    # 从后端目录存储源码读取所有 (数字, Path...) 形式的迁移版本号，取最大值作为代码实际版本。
    rel = "backend/jit_baseline/storage/catalog_storage.py"
    if tree.is_file(rel):
        text = tree.read_text(rel)
        numbers = [int(value) for value in re.findall(r"\((\d+),\s*Path", text)]
        if numbers:
            version = max(numbers)
    declared_number = None
    # 声明版本号与代码实际版本号一致才算通过。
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


# 解析用例 xlsx：统计名称含“用例”或 case 的工作表里符合“字母前缀-数字”格式的用例行数，
# 并检查是否有“来源/来源标注”列或来源标签。
def _find_xlsx_summary(tree, rel):
    try:
        from openpyxl import load_workbook
    except ImportError:
        # 没有 openpyxl 时退化为把 xlsx 当 zip 读取内部 XML 文本，只做字符串层面的“来源”列与来源标签检测。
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
    # 读取成功：只处理工作表名含“用例”或 case 的表；每个表先找含“用例编号/编号/用例ID”的表头行。
    case_rows = 0
    has_source_column = False
    has_ai_markers = False
    # 表头之后，编号列符合“字母前缀-数字”格式（如 FT-01）的行计为一条用例；任意行出现来源标签即标记。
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
    # 任意以 | 开头的表格行切开后，有单元格正好是“来源/来源标注”即算有来源列；否则看全文是否有 [AI生成]/[手写] 标签。
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if any(cell in ("来源", "来源标注") for cell in cells):
            return True
    return bool(AI_SOURCE_RE.search(text))


# 检查单个用例文档（xlsx 或 md）：返回用例行数、是否有来源列/来源标签以及问题代码。
def check_case_document(tree, rel):
    if rel.endswith(".xlsx"):
        # xlsx 分支：问题码包括读不了（xlsx_unreadable）、无用例行（no_case_rows）、
        # 既无来源列也无来源标签（missing_source_column）。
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
    # Markdown 分支：统计包含 | 且带用例编号（FT/AC/SYS/S/T 开头）的行。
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


# 在指定目录下按文件名关键字（“用例”“test_cases”等）筛选用例文档（xlsx 或 md）。
def _case_documents(tree, prefix, patterns):
    candidates = []
    for path in tree.list_files(prefix):
        name = path.rsplit("/", 1)[-1]
        if path.endswith(".xlsx") and any(key in name for key in patterns):
            candidates.append(path)
        elif path.endswith(".md") and any(key in name for key in patterns):
            candidates.append(path)
    return candidates


# 评估系统功能测试目录：需要用例文档（含来源列/来源标签）、results/results.json
# （total>0 且 failed=0）、非占位报告 md 与至少一张有效截图。
def evaluate_functional(tree, base="system_test/functional"):
    """识别 #161 实际结构：用例 xlsx、报告 md、results/results.json、evidence/screenshots。"""
    if not tree.exists(base):
        return result("missing", details={"path": base})
    files = tree.list_files(base)
    # 情况 1：目录不存在 → missing；存在但没有任何文件 → directory-only（empty-directory）。
    if not files:
        return result("directory-only", details={"path": base, "reason": "empty-directory"})
    # 定位各类文件：用例文档、results.json、报告 md、脚本与 evidence/ 下的图片。
    case_docs = _case_documents(tree, base, ("用例", "test_cases"))
    results_rel = next((p for p in files if p == f"{base}/results/results.json"), None)
    report_candidates = [
        p for p in files if p.startswith(f"{base}/") and p.endswith(".md")
    ]
    report_rel = next(
        (p for p in report_candidates if "报告" in p.rsplit("/", 1)[-1]),
        None,
    )
    scripts = [p for p in files if p.startswith(f"{base}/scripts/")]
    # 截图有效性：扩展名符合图片格式，且文件大于 1KB、文件头符合 PNG/JPEG/GIF/WEBP 魔数。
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
    # 用例文档：有问题直接并入 problems；没有用例文档记 missing_case_document。
    case_summary = check_case_document(tree, case_docs[0]) if case_docs else None
    if case_summary:
        details["caseSummary"] = {key: case_summary[key]
                                  for key in ("file", "rows", "sourceColumn", "aiMarkers")}
        problems.extend(case_summary["problems"])
    else:
        problems.append("missing_case_document")
    results_summary = None
    # 执行结果：total<=0 记 empty_results，failed>0 记 failed_cases，
    # 读不了记 results_unreadable，缺失记 missing_results_json。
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
    # 报告：占位或不足 200 字记 report_placeholder，出现待人工/待签等字样记 pending_review_marker，缺失记 missing_report。
    if report_rel:
        report_text = tree.read_text(report_rel)
        if is_placeholder_text(report_text) or len(report_text.strip()) < 200:
            problems.append("report_placeholder")
        if PENDING_REVIEW_RE.search(report_text):
            problems.append("pending_review_marker")
    else:
        problems.append("missing_report")
    # 有效截图：至少一张通过魔数与大小校验的截图。
    if not valid_shots:
        problems.append("missing_screenshots")
    evidence = [p for p in [*case_docs, results_rel, report_rel] if p]
    evidence.extend(valid_shots[:3])
    # 有真实执行 = 结果文件里有执行记录且存在有效截图；否则判 directory-only 并保留全部问题。
    real_execution = bool(results_summary and results_summary["total"] > 0 and valid_shots)
    if not real_execution:
        return result("directory-only", evidence=evidence, problems=problems, details=details)
    # 有执行记录并不代表报告、用例及来源齐备。任何未解决项都要保留在盘点结果中。
    # 因此：problems 为空 → present，否则 pending-signature。
    status = "pending-signature" if problems else "present"
    return result(status, evidence=evidence, problems=problems, details=details)


# 评估功能补充测试目录：不要求固定目录结构，扫描 JSON 结果、有效截图、用例文档与 Markdown 报告；
# 目录存在但只有文档/脚手架不算真实证据。
def evaluate_supplement(tree, base="system_test/functional_supplement"):
    """扫描补充目录：目录存在但无执行结果/截图不算真实证据。"""
    if not tree.exists(base):
        return result("missing", details={"path": base})
    files = tree.list_files(base)
    meaningful = [p for p in files if p.rsplit("/", 1)[-1] not in (".gitkeep", ".keep", ".DS_Store")]
    # 去掉占位保留文件后为空 → directory-only（empty-directory）。
    if not meaningful:
        return result("directory-only", details={"path": base, "reason": "empty-directory"})
    results = []
    # 扫描 JSON 结果文件：支持 {counts:{total,passed,failed}} 与 {results/cases/executions:[...]} 两种结构。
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
    # 有效截图：扩展名符合且文件大于 1KB、文件头符合图片魔数。
    screenshots = [p for p in meaningful if p.lower().endswith(IMAGE_EXT)]
    valid_shots = []
    for shot in screenshots:
        try:
            data = tree.read_bytes(shot)
            if len(data) > 1024 and looks_like_image(data):
                valid_shots.append(shot)
        except Exception:  # noqa: BLE001
            continue
    # 用例文档、非占位 Markdown 报告与各类问题汇总。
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
    # 扫描全部 Markdown 与结果 JSON 文本，出现“待人工/待签/待审核”等字样即记 pending_review_marker。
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
    # 存在结果 JSON 或有效截图之一才算真实执行；否则判 directory-only（scaffold-or-docs-only）。
    real_execution = bool((results or valid_shots) and (reports or result_files or valid_shots))
    if not real_execution:
        return result("directory-only", evidence=meaningful[:5], problems=problems,
                      details={**details, "reason": "scaffold-or-docs-only"})
    evidence = [*case_docs, *result_files, *reports[:2], *valid_shots[:3]]
    # 存在待人工标记，或缺来源列/缺用例文档/有失败用例 → pending-signature；否则 present。
    pending = pending_text or any(problem in (
        "missing_source_column", "missing_case_document", "failed_cases",
    ) for problem in problems)
    status = "pending-signature" if pending else "present"
    return result(status, evidence=evidence, problems=problems, details=details)


# 两种安全扫描工具的默认期望材料：报告路径与格式、证据目录、provenance 清单路径、
# 必需章节、内容关键字与最少截图数。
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


# 读取 system_test/security/expected-materials.json 覆盖默认期望；文件缺失或损坏时回退默认值。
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


# 离线核验安全材料三态：present（报告有效 + provenance 格式/工具/路径/SHA-256/必需章节/截图哈希全部匹配）、
# pending-signature（有材料但未通过核验，带问题码）、directory-only（只有脚手架或空占位），以及 missing。
# 即使核验通过，报告真实性仍需人工确认（见 inventory_deliverables.py 的人工事项）。
def evaluate_security(tree, tool):
    materials = _security_materials(tree).get(tool)
    if not materials:
        return result("missing", problems=["unknown_tool"])
    report_rel = materials["report_path"]
    evidence_dir = materials["evidence_dir"]
    provenance_rel = materials["provenance_path"]
    # 基础信息：报告与 provenance 是否存在、证据目录文件数、整个安全目录的文件列表。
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
    # 报告、证据、provenance 都不存在时：安全目录里还有其它文件就记 directory-only（security-scaffold-only），否则 missing。
    if not report_exists and not evidence_files and not prov_exists:
        if security_files or tree.is_dir("system_test/security"):
            return result("directory-only", details={
                **details, "reason": "security-scaffold-only",
                "scaffoldFiles": security_files[:8],
            })
        return result("missing", details=details)
    problems = []
    # 缺失项问题码：缺报告、缺证据目录、缺 provenance。
    if not report_exists:
        problems.append("report_missing")
    if not evidence_files:
        problems.append("evidence_dir_missing")
    if not prov_exists:
        problems.append("provenance_missing")
    report_valid = False
    # 报告有效性：至少 1KB；PDF 校验 %PDF 文件头；HTML 先剥离 script/style 与标签，
    # 检查可见文本长度、占位词以及内容关键字（如 zap/alert/risk）。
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
    # 解析 provenance 并逐项核对：格式标识、工具名、报告路径、报告 SHA-256、
    # 必需章节标记均为 true、截图位于证据目录内且哈希匹配、截图数量达到下限。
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
    # 核验通过 → present；报告存在但无效 → directory-only（empty_placeholder）；
    # 有证据但无报告 → directory-only（evidence-without-report）；其余 pending-signature（unverified）。
    if verified:
        return result("present", evidence=[report_rel, provenance_rel], details=details)
    return result("pending-signature", evidence=[p for p in [report_rel, provenance_rel] if p],
                  problems=sorted(set(problems)), details={**details, "securityState": "unverified"})


# 评估人工撰写的文档（验收方案/总结等）：需非占位且不少于 80 字、
# 含“撰写人/审核人/签署人/签字人/验收人：姓名”签署行与日期；否则 pending-signature。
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


# 评估验收用例台账：至少 15 条唯一 AC-XXX-NN 编号、含来源标签；
# 出现“待组员/待人工/待签”等字样即视为待人工复核（pending-signature）。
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


# 评估验收执行记录：优先取 docs/evidence/ 下日期最新的 acceptance-test-* 持久证据目录，
# 要求 MANIFEST.sha256 与 verification.json 存在可读、至少一张截图和若干 JSON；
# 没有持久证据时退而检查运行目录 acceptance_test/execution_records 是否有本次真实记录。
def evaluate_acceptance_execution(tree):
    persistent = []
    for path in tree.list_files("docs/evidence"):
        parts = path.split("/")
        if len(parts) >= 3 and parts[2].startswith("acceptance-test-"):
            name = "/".join(parts[:3])
            if name not in persistent:
                persistent.append(name)
    persistent.sort(reverse=True)
    # 取目录名日期最新的一个持久证据目录。
    ev_dir = persistent[0] if persistent else None
    # 持久证据必须已冻结（有 MANIFEST.sha256 与 verification.json），且至少有 1 张截图 + 1 个 JSON；
    # 候选提交作为 bindingCommit 交给盘点做绑定校验。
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
    # 没有持久证据目录时检查运行期执行记录：有截图、JSON 且有 playwright-results.json
    # 即认为本次运行已产生真实记录（尚未冻结，后续由 package_evidence.py 显式冻结）。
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
    # 有验收目录但无执行证据 → directory-only；连验收目录都没有 → missing。
    if tree.exists("acceptance_test") or tree.exists(runtime):
        return result("directory-only", details={"path": runtime, "reason": "no-execution-evidence"})
    return result("missing", details={"path": runtime})
