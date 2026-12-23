"""合成非真实样例验证安全材料离线核验器与整改台账。"""

# ============================================================================
# 文件导读（面向零基础同学 / 答辩）
# ----------------------------------------------------------------------------
# 本文件是 verify_security_evidence.py（安全证据离线核验器）的单元测试，
# 属于四类测试中的「系统测试 / 安全证据核验单元测试」。
# 不依赖数据库、后端服务或真实扫描器：所有 PDF/HTML 报告、截图、provenance
# （来源绑定文件）和整改台账，都在 pytest 的 tmp_path 临时目录里用合成样例
# 现场生成，因此可以在任意机器上离线、可重复地运行。
#
# 测试方式：通过 subprocess 以真实命令行方式运行核验脚本，用 --root 指向临时
# 目录，然后检查：
#   - 进程退出码（0=ready，1=核验未通过，2=参数/清单错误）；
#   - 标准输出 JSON（或文本）中的工具状态 state 与问题代码 issues；
#   - 脚本只读（不创建/修改文件）且输出不泄漏本机绝对路径。
#
# 依赖：pytest（只使用内置 tmp_path 夹具）+ Python 标准库。
#
# 运行命令（在仓库根目录执行，相对路径）：
#   backend\.venv\Scripts\python.exe -m pytest system_test\security\tests -q -p no:cacheprovider
#   若 Windows 下 pytest 临时目录出现权限问题，可追加 --basetemp=<本机可写临时目录>。
#
# 覆盖场景速览：
#   - 材料清单路径与验收清单一致；
#   - 材料缺失 / 空文件 / 占位文本 / 无页面 PDF 的识别；
#   - 报告格式非法、HTML 缺少 ZAP 内容标记；
#   - provenance 哈希不符、缺截图、章节未确认/缺失、越界或越目录的截图路径；
#   - 完整合成材料通过核验（verified + ready）；
#   - 空台账不代表“没有安全问题”；
#   - 台账非法等级/状态、越级漏填整改或例外说明、重复 id、占位文本；
#   - 台账引用的来源报告未核实时整份材料不 ready；
#   - 核验器只读且输出不含本机绝对路径；
#   - 材料清单损坏时返回退出码 2。
# ============================================================================

from __future__ import annotations  # 延迟求值类型注解，兼容较老 Python 版本的写法

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

# 根据测试文件位置反推仓库根目录：tests/ → security/ → system_test/ → 仓库根。
REPO_ROOT = Path(__file__).resolve().parents[3]
# 被测脚本与真实材料清单的路径（测试中用 --root 把它们指向临时仓库目录）。
SCRIPT = REPO_ROOT / "system_test/security/scripts/verify_security_evidence.py"
MATERIALS = REPO_ROOT / "system_test/security/expected-materials.json"

# 1x1 透明 PNG，仅作为合成截图签名样例。
SYNTHETIC_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
# 合成的最小合法 PDF：具备 %PDF- 头、页对象(/Type /Page) 与 %%EOF 尾，
# 仅用来通过 PDF 结构校验，并不是真实扫描报告。
SYNTHETIC_PDF = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>
endobj
trailer
<< /Root 1 0 R >>
%%EOF
"""
# 合成的 ZAP 风格 HTML 报告：可见文本足够长且包含 "zap" 标记，
# 能通过 HTML 报告的内容检查，但不是真实扫描结果。
SYNTHETIC_ZAP_HTML = """<!doctype html>
<html>
<head><title>ZAP Scanning Report</title></head>
<body>
<h1>ZAP Scanning Report</h1>
<p>SYNTHETIC TEST FIXTURE - NOT A REAL SCAN</p>
<table id="alerts">
<tr><th>Alert</th><th>Risk</th><th>Confidence</th></tr>
<tr><td>Fixture alert</td><td>Low</td><td>Low</td></tr>
</table>
</body>
</html>
"""

# 测试用工具规格（对应 expected-materials.json 中每个工具的路径与必选章节），
# 用于 _write_bundle 合成材料时知道报告放哪、证据目录在哪、需要确认哪些章节。
TOOL_SPECS = {
    "sonarqube": {
        "report_path": "system_test/security/sonarqube-report.pdf",
        "evidence_dir": "docs/evidence/security/sonarqube",
        "required_sections": [
            "scan_overview",
            "quality_gate",
            "issues_by_severity",
            "coverage",
            "duplication",
        ],
    },
    "zap": {
        "report_path": "system_test/security/zap-report.html",
        "evidence_dir": "docs/evidence/security/zap",
        "required_sections": [
            "scan_target",
            "alerts_by_risk_and_confidence",
            "request_response_evidence",
            "remediation_advice",
        ],
    },
}


def _sha256(data: bytes) -> str:
    # 计算 SHA-256 摘要，用于在合成 provenance 中填写与文件内容一致的哈希。
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, data: object) -> None:
    # 把对象写成 UTF-8 JSON（不转义中文、2 空格缩进、末尾换行），自动创建父目录。
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_bundle(
    root: Path,
    tool: str,
    *,
    report_bytes: bytes | None,
    screenshot_bytes: bytes | None = SYNTHETIC_PNG,
    write_provenance: bool = True,
    write_screenshot: bool = True,
    provenance_mutator=None,
) -> None:
    # 在临时仓库目录 root 下为某个工具生成一套合成材料：
    #   - report_bytes       : 报告文件内容（None 表示不创建报告文件）；
    #   - screenshot_bytes   : 截图内容（默认 1x1 PNG），为 None 时不创建截图；
    #   - write_provenance   : 是否写入 provenance.json；
    #   - write_screenshot   : 是否写入截图文件；
    #   - provenance_mutator : 可选回调，接收生成的 provenance 字典并可就地修改
    #                          或返回新字典，用来构造哈希不符、章节未确认、
    #                          路径越界等异常场景。
    # 默认生成的是“完整且正确”的材料包，测试再通过参数把它改坏。
    spec = TOOL_SPECS[tool]
    report_rel = spec["report_path"]
    evidence_rel = spec["evidence_dir"]
    if report_bytes is not None:
        report_path = root / report_rel
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_bytes(report_bytes)
    shot_rel = f"{evidence_rel}/screenshot-1.png"
    if write_screenshot and screenshot_bytes is not None:
        shot_path = root / shot_rel
        shot_path.parent.mkdir(parents=True, exist_ok=True)
        shot_path.write_bytes(screenshot_bytes)
    if not write_provenance:
        return
    # 生成与报告/截图内容匹配的默认 provenance（来源绑定文件）：
    # 格式、工具名、扫描时间、报告哈希、截图哈希与必选章节全部齐全。
    provenance = {
        "format": "security-evidence-provenance-v1",
        "tool": tool,
        "scanned_target": "synthetic-fixture-target",
        "scanned_at": "2026-12-16",
        "source": "synthetic test fixture export",
        "report": {
            "path": report_rel,
            "sha256": _sha256(report_bytes or b""),
        },
        "screenshots": (
            [{"path": shot_rel, "sha256": _sha256(screenshot_bytes)}]
            if write_screenshot and screenshot_bytes is not None
            else []
        ),
        "required_sections": {name: True for name in spec["required_sections"]},
    }
    # 交给回调改坏（或不改），回调返回 dict 时采用返回值。
    if provenance_mutator is not None:
        mutated = provenance_mutator(provenance)
        if isinstance(mutated, dict):
            provenance = mutated
    _write_json(root / evidence_rel / "provenance.json", provenance)


def _write_ledger(root: Path, entries: list[dict]) -> None:
    # 在临时仓库中写入整改台账：固定 format 为 v1 格式，entries 由测试用例给定。
    _write_json(
        root / "system_test/security/remediation-ledger.json",
        {"format": "security-remediation-ledger-v1", "entries": entries},
    )


def _run(root: Path, fmt: str = "json", extra: list[str] | None = None):
    # 以子进程方式运行核验脚本：
    #   - 用当前 Python 解释器 sys.executable 启动，保证与被测环境一致；
    #   - --root 指向临时仓库目录，--format 指定输出 json 或 text；
    #   - extra 可追加 --materials 等参数；
    #   - check=False 表示不因非零退出码抛异常，由测试自己断言退出码；
    #   - 统一按 UTF-8 解码输出，避免中文问题代码乱码。
    command = [sys.executable, str(SCRIPT), "--root", str(root), "--format", fmt]
    if extra:
        command.extend(extra)
    return subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8")


def test_expected_paths_match_acceptance_inventory():
    # 场景（正常）：材料清单 expected-materials.json 中声明的报告路径与证据目录，
    # 必须与验收清单 acceptance_paths 完全一致，防止“清单写 A 路径、验收看 B 路径”。
    # Arrange：读取仓库里真实的材料清单 JSON。
    materials = json.loads(MATERIALS.read_text(encoding="utf-8"))
    # Act + Assert：验收清单中两个工具的路径与材料清单 tools 中的路径逐一对应。
    assert materials["acceptance_paths"]["sonarqube"] == [
        "system_test/security/sonarqube-report.pdf",
        "docs/evidence/security/sonarqube",
    ]
    assert materials["acceptance_paths"]["zap"] == [
        "system_test/security/zap-report.html",
        "docs/evidence/security/zap",
    ]
    for tool in ("sonarqube", "zap"):
        assert materials["tools"][tool]["report_path"] == materials["acceptance_paths"][tool][0]
        assert materials["tools"][tool]["evidence_dir"] == materials["acceptance_paths"][tool][1]


def test_missing_materials_are_reported_without_creating_files(tmp_path):
    # 场景（缺失）：临时仓库里什么材料都没有，只有一份空台账。
    # 期望退出码 1、ready=false，两个工具都判为 missing 并报出
    # report_missing / provenance_missing；空台账标记 empty；
    # 同时核验器不能顺手创建任何缺失的报告或目录（只读）。
    # Arrange：只写空台账，不创建任何报告、provenance 或证据目录。
    _write_ledger(tmp_path, [])
    # Act：运行核验器（默认 JSON 输出）。
    proc = _run(tmp_path)
    # Assert：退出码为 1（核验未通过），报告不可 ready。
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ready"] is False
    for tool in ("sonarqube", "zap"):
        info = report["tools"][tool]
        assert info["state"] == "missing"
        assert "report_missing" in info["issues"]
        assert "provenance_missing" in info["issues"]
    assert report["remediation_ledger"]["empty"] is True
    # 断言核验过程没有产生任何新文件/目录。
    assert not (tmp_path / "system_test/security/sonarqube-report.pdf").exists()
    assert not (tmp_path / "system_test/security/zap-report.html").exists()
    assert not (tmp_path / "docs/evidence/security").exists()


def test_zero_byte_pdf_and_placeholder_html_are_empty_placeholder(tmp_path):
    # 场景（空占位）：PDF 是 0 字节空文件，HTML 只有“待补充”占位文字。
    # 期望两者都判为 empty_placeholder（既不是普通 missing，也不是 verified），
    # 并分别给出 report_empty_file / report_placeholder_text。
    # Arrange：写入 0 字节 PDF 与含占位词的 HTML，再写空台账。
    pdf_path = tmp_path / "system_test/security/sonarqube-report.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"")
    html_path = tmp_path / "system_test/security/zap-report.html"
    html_path.write_text("<!doctype html><html><body>待补充</body></html>", encoding="utf-8")
    _write_ledger(tmp_path, [])
    # Act
    proc = _run(tmp_path)
    # Assert
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ready"] is False
    assert report["tools"]["sonarqube"]["state"] == "empty_placeholder"
    assert "report_empty_file" in report["tools"]["sonarqube"]["issues"]
    assert report["tools"]["zap"]["state"] == "empty_placeholder"
    assert "report_placeholder_text" in report["tools"]["zap"]["issues"]


def test_pdf_without_pages_is_empty_placeholder(tmp_path):
    # 场景（伪造壳 PDF）：文件有 %PDF- 头和 %%EOF 尾，但没有任何页对象，
    # 属于“看起来像 PDF 的空壳”，应判为 empty_placeholder 并报 report_without_pages。
    # Arrange：只写 PDF 头尾、不含 /Type /Page 的文件与空台账。
    pdf_path = tmp_path / "system_test/security/sonarqube-report.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"%PDF-1.4\n%%EOF\n")
    _write_ledger(tmp_path, [])
    # Act
    report = json.loads(_run(tmp_path).stdout)
    # Assert
    assert report["tools"]["sonarqube"]["state"] == "empty_placeholder"
    assert "report_without_pages" in report["tools"]["sonarqube"]["issues"]


def test_valid_report_without_provenance_or_screenshot_is_unverified(tmp_path):
    # 场景（缺绑定与截图）：SonarQube 报告内容合法，但没写 provenance、
    # 没有截图/证据目录。期望判为 unverified（不能因为报告有效就判 verified），
    # 报出 evidence_dir_missing 与 provenance_missing；zap 材料仍为 missing。
    # Arrange：只写合法 PDF 报告，不写 provenance 与截图。
    _write_bundle(
        tmp_path,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        write_provenance=False,
        write_screenshot=False,
    )
    _write_ledger(tmp_path, [])
    # Act
    proc = _run(tmp_path)
    # Assert
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    info = report["tools"]["sonarqube"]
    assert info["state"] == "unverified"
    assert "evidence_dir_missing" in info["issues"]
    assert "provenance_missing" in info["issues"]
    assert report["tools"]["zap"]["state"] == "missing"


def test_invalid_report_format_is_unverified(tmp_path):
    # 场景（格式非法）：把普通文本内容当成 PDF 报告写入。
    # 期望判为 unverified 并报 report_invalid_format。
    # Arrange：报告内容是普通字符串，不是 PDF 结构。
    _write_bundle(
        tmp_path,
        "sonarqube",
        report_bytes=b"not a real pdf",
        write_provenance=False,
        write_screenshot=False,
    )
    _write_ledger(tmp_path, [])
    # Act
    info = json.loads(_run(tmp_path).stdout)["tools"]["sonarqube"]
    # Assert
    assert info["state"] == "unverified"
    assert "report_invalid_format" in info["issues"]


def test_html_without_zap_markers_is_unverified(tmp_path):
    # 场景（缺少内容标记）：HTML 结构合法、可见文本也足够长，但正文不含清单
    # 要求的 ZAP 标记（如 "zap"）。期望 unverified 并报 report_missing_marker:zap。
    # Arrange：构造一份“像报告但没有 zap 标记”的合成 HTML。
    html = (
        b"<!doctype html><html><body><h1>Report</h1>"
        b"<p>This synthetic document has enough visible content but no scan markers.</p>"
        b"</body></html>"
    )
    _write_bundle(tmp_path, "zap", report_bytes=html)
    _write_ledger(tmp_path, [])
    # Act
    info = json.loads(_run(tmp_path).stdout)["tools"]["zap"]
    # Assert
    assert info["state"] == "unverified"
    assert "report_missing_marker:zap" in info["issues"]


def test_checksum_mismatch_and_missing_screenshot_are_unverified(tmp_path):
    # 场景（篡改与缺截图），分两段独立验证：
    #   A. zap 报告的 provenance 中 sha256 被改成全 0（模拟报告被替换/篡改），
    #      期望 unverified 并报 report_checksum_mismatch；
    #   B. sonarqube 不写截图文件，期望报 provenance_screenshots_missing
    #      与 screenshots_missing。
    # Arrange A：完整 zap 材料，但用回调把声明哈希改错。
    root_a = tmp_path / "checksum"
    _write_bundle(
        root_a,
        "zap",
        report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"),
        provenance_mutator=lambda data: data["report"].update({"sha256": "0" * 64}),
    )
    _write_ledger(root_a, [])
    # Act + Assert A
    info_a = json.loads(_run(root_a).stdout)["tools"]["zap"]
    assert info_a["state"] == "unverified"
    assert "report_checksum_mismatch" in info_a["issues"]

    # Arrange B：完整 sonarqube 材料，但关闭截图写入（provenance 中截图列表为空）。
    root_b = tmp_path / "screenshot"
    _write_bundle(
        root_b,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        write_screenshot=False,
    )
    _write_ledger(root_b, [])
    # Act + Assert B
    info_b = json.loads(_run(root_b).stdout)["tools"]["sonarqube"]
    assert info_b["state"] == "unverified"
    assert "provenance_screenshots_missing" in info_b["issues"]
    assert "screenshots_missing" in info_b["issues"]


def test_unconfirmed_or_missing_section_is_unverified(tmp_path):
    # 场景（必选章节未确认 / 缺失），分两段独立验证：
    #   A. provenance 的 required_sections 中 quality_gate 被标为 False，
    #      期望 unconfirmed_section:quality_gate；
    #   B. required_sections 中直接删掉 coverage 键，
    #      期望 missing_section:coverage。
    # 两者都应判为 unverified。
    # Arrange A：完整 sonarqube 材料，回调把 quality_gate 改为 False。
    root_a = tmp_path / "false_section"
    _write_bundle(
        root_a,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        provenance_mutator=lambda data: data["required_sections"].update({"quality_gate": False}),
    )
    _write_ledger(root_a, [])
    # Act + Assert A
    info_a = json.loads(_run(root_a).stdout)["tools"]["sonarqube"]
    assert info_a["state"] == "unverified"
    assert "unconfirmed_section:quality_gate" in info_a["issues"]

    # Arrange B：完整 sonarqube 材料，回调删除 coverage 章节键。
    root_b = tmp_path / "missing_section"
    _write_bundle(
        root_b,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        provenance_mutator=lambda data: data["required_sections"].pop("coverage"),
    )
    _write_ledger(root_b, [])
    # Act + Assert B
    info_b = json.loads(_run(root_b).stdout)["tools"]["sonarqube"]
    assert info_b["state"] == "unverified"
    assert "missing_section:coverage" in info_b["issues"]


# 场景（危险截图路径）：provenance 中的截图路径分别写成
#   相对越界（../outside.png）、经多级目录跳出证据目录（../..）、
#   Unix 绝对路径（以 / 开头）、Windows 盘符绝对路径（盘符加冒号开头）、
#   反斜杠路径（docs\...）。
# 期望全部被路径安全检查拒绝：unverified，且问题代码以 :path_invalid 结尾。
@pytest.mark.parametrize(
    "bad_path",
    [
        "../outside.png",
        "docs/evidence/security/zap/../../outside.png",
        "/abs/outside.png",
        "C:/abs/outside.png",
        "docs\\evidence\\security\\zap\\screenshot-1.png",
    ],
)
def test_unsafe_screenshot_paths_are_rejected(tmp_path, bad_path):
    # Arrange：完整 zap 材料，回调把截图路径改成非法的 bad_path。
    _write_bundle(
        tmp_path,
        "zap",
        report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"),
        provenance_mutator=lambda data: data["screenshots"][0].update({"path": bad_path}),
    )
    _write_ledger(tmp_path, [])
    # Act
    info = json.loads(_run(tmp_path).stdout)["tools"]["zap"]
    # Assert
    assert info["state"] == "unverified"
    assert any(issue.endswith(":path_invalid") for issue in info["issues"])


def test_screenshot_outside_evidence_dir_is_rejected(tmp_path):
    # 场景（截图位于证据目录之外）：截图文件真实存在且是合法 PNG，
    # 但放在 docs/evidence/security/other.png，不在 zap 自己的证据目录内。
    # 期望被拒绝：screenshot[0]:path_outside_evidence_dir，
    # 不允许拿其他目录的图片来充当本工具的截图。
    # Arrange：在 zap 证据目录之外放一张合法 PNG。
    outside = tmp_path / "docs/evidence/security/other.png"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_bytes(SYNTHETIC_PNG)
    _write_bundle(
        tmp_path,
        "zap",
        report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"),
        provenance_mutator=lambda data: data["screenshots"][0].update(
            {"path": "docs/evidence/security/other.png"}
        ),
    )
    _write_ledger(tmp_path, [])
    # Act
    info = json.loads(_run(tmp_path).stdout)["tools"]["zap"]
    # Assert
    assert info["state"] == "unverified"
    assert "screenshot[0]:path_outside_evidence_dir" in info["issues"]


def test_complete_synthetic_materials_are_verified(tmp_path):
    # 场景（完整正常）：两个工具的报告、provenance、截图都齐全且哈希一致；
    # 台账含一条“严重 + fixed（有整改与复测）”和一条“一般 + accepted-exception
    # （有例外理由）”，都是合规写法。
    # 期望退出码 0、ready=true、两个工具都是 verified 且无 issue，
    # 台账 2 条都算“来源已核实”（supported_entries=2）且没有问题。
    # Arrange：生成两套完整材料 + 两条合规台账记录。
    _write_bundle(tmp_path, "sonarqube", report_bytes=SYNTHETIC_PDF)
    _write_bundle(tmp_path, "zap", report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"))
    _write_ledger(
        tmp_path,
        [
            {
                "id": "SYN-001",
                "source": "sonarqube",
                "severity": "严重",
                "title": "Synthetic rule finding",
                "status": "fixed",
                "remediation": "Synthetic fix applied",
                "verification": "Synthetic recheck passed",
            },
            {
                "id": "SYN-002",
                "source": "zap",
                "severity": "一般",
                "title": "Synthetic alert",
                "status": "accepted-exception",
                "exception_reason": "Synthetic accepted risk rationale",
            },
        ],
    )
    # Act
    proc = _run(tmp_path)
    # Assert
    assert proc.returncode == 0
    report = json.loads(proc.stdout)
    assert report["ready"] is True
    assert report["tools"]["sonarqube"]["state"] == "verified"
    assert report["tools"]["zap"]["state"] == "verified"
    assert report["tools"]["sonarqube"]["issues"] == []
    assert report["tools"]["zap"]["issues"] == []
    assert report["remediation_ledger"]["supported_entries"] == 2
    assert report["remediation_ledger"]["issues"] == []


def test_empty_ledger_with_verified_materials_does_not_infer_zero_findings(tmp_path):
    # 场景（空台账）：两份报告材料都已核实，但整改台账 entries 为空。
    # 期望仍为 ready（退出码 0），但文本输出必须明确提示“空台账不代表无问题”，
    # 防止答辩/评审把空台账误解为“扫描零发现”。
    # Arrange：完整材料 + 空 entries 台账。
    _write_bundle(tmp_path, "sonarqube", report_bytes=SYNTHETIC_PDF)
    _write_bundle(tmp_path, "zap", report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"))
    _write_ledger(tmp_path, [])
    # Act：使用 text 输出格式，检查人类可读提示语。
    proc = _run(tmp_path, fmt="text")
    # Assert
    assert proc.returncode == 0
    assert "ready: true" in proc.stdout
    assert "空台账不代表无问题" in proc.stdout


def test_ledger_rules_reject_incomplete_entries(tmp_path):
    # 场景（台账越级漏填与非法字段）：构造 6 条各自违规的记录：
    #   SYN-010 严重 + open，但既无 remediation 也无 exception_reason；
    #   SYN-011 fixed，有 remediation 但缺 verification；
    #   SYN-012 accepted-exception，但缺 exception_reason；
    #   SYN-013 severity 写成枚举之外的“未知”；
    #   SYN-010（重复）id 重复出现；
    #   SYN-014 title 是“待补充”、remediation 是“占位”这类占位文本。
    # 期望退出码 1、ready=false，并逐条报出对应的问题代码。
    # Arrange：报告材料完整（verified），只把台账写坏。
    _write_bundle(tmp_path, "sonarqube", report_bytes=SYNTHETIC_PDF)
    _write_bundle(tmp_path, "zap", report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"))
    _write_ledger(
        tmp_path,
        [
            {
                "id": "SYN-010",
                "source": "sonarqube",
                "severity": "严重",
                "title": "Missing handling",
                "status": "open",
            },
            {
                "id": "SYN-011",
                "source": "zap",
                "severity": "一般",
                "title": "Fixed without verification",
                "status": "fixed",
                "remediation": "Synthetic fix",
            },
            {
                "id": "SYN-012",
                "source": "zap",
                "severity": "提示",
                "title": "Exception without reason",
                "status": "accepted-exception",
            },
            {
                "id": "SYN-013",
                "source": "zap",
                "severity": "未知",
                "title": "Bad severity",
                "status": "open",
                "remediation": "Synthetic plan",
            },
            {
                "id": "SYN-010",
                "source": "zap",
                "severity": "提示",
                "title": "Duplicate id",
                "status": "open",
                "remediation": "Synthetic plan",
            },
            {
                "id": "SYN-014",
                "source": "zap",
                "severity": "阻断",
                "title": "待补充",
                "status": "open",
                "remediation": "占位",
            },
        ],
    )
    # Act
    proc = _run(tmp_path)
    # Assert
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ready"] is False
    issues = report["remediation_ledger"]["issues"]
    assert "entry[SYN-010]:missing_remediation_or_exception" in issues
    assert "entry[SYN-011]:fixed_missing_verification" in issues
    assert "entry[SYN-012]:exception_missing_reason" in issues
    assert "entry[SYN-013]:invalid_severity" in issues
    assert "entry[SYN-010]:duplicate_id" in issues
    assert "entry[SYN-014]:placeholder_title" in issues
    assert "entry[SYN-014]:placeholder_remediation" in issues


def test_ledger_entries_require_verified_source_reports(tmp_path):
    # 场景（来源报告未核实）：台账里有一条 sonarqube 发现项，但仓库中没有
    # 任何报告/provenance（sonarqube 状态为 missing）。
    # 期望退出码 1、ready=false，且该条进入 unsupported_entries，
    # 标记来源工具状态为 missing（台账不能凭空引用未核实的报告）。
    # Arrange：只写台账，不生成任何报告材料。
    _write_ledger(
        tmp_path,
        [
            {
                "id": "SYN-020",
                "source": "sonarqube",
                "severity": "严重",
                "title": "Entry without report",
                "status": "open",
                "remediation": "Synthetic plan",
            }
        ],
    )
    # Act
    proc = _run(tmp_path)
    # Assert
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ready"] is False
    unsupported = report["remediation_ledger"]["unsupported_entries"]
    assert unsupported == [
        {"id": "SYN-020", "source": "sonarqube", "tool_state": "missing"}
    ]


def test_checker_is_read_only_and_output_has_no_absolute_paths(tmp_path):
    # 场景（只读与脱敏）：材料完整时运行核验器，前后对临时目录下所有文件做
    # “相对路径 → SHA-256”快照比对，要求完全一致（脚本不创建/修改/删除文件）；
    # 同时 stdout/stderr 不得出现临时目录绝对路径，stdout 不得出现盘符前缀，
    # 避免输出泄漏本机路径。
    # Arrange：完整材料 + 空台账。
    _write_bundle(tmp_path, "sonarqube", report_bytes=SYNTHETIC_PDF)
    _write_bundle(tmp_path, "zap", report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"))
    _write_ledger(tmp_path, [])

    def snapshot():
        # 递归列出临时目录下所有普通文件，返回 {相对路径: SHA-256} 快照，
        # 用于运行前后比对，判断核验器是否发生了任何写入。
        return {
            path.relative_to(tmp_path).as_posix(): _sha256(path.read_bytes())
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        }

    # Act：先拍快照，运行核验器，再拍一次快照。
    before = snapshot()
    proc = _run(tmp_path)
    after = snapshot()
    # Assert
    assert proc.returncode == 0
    assert before == after
    assert str(tmp_path) not in proc.stdout
    assert tmp_path.resolve().as_posix() not in proc.stdout
    assert str(tmp_path) not in proc.stderr
    assert "C:" not in proc.stdout


def test_invalid_materials_manifest_returns_usage_error(tmp_path):
    # 场景（清单损坏）：传入一个内容不是合法 JSON 的材料清单文件。
    # 期望退出码 2（参数/配置错误），stderr 含 materials_error: materials_unreadable，
    # 并且错误消息不回显临时目录的绝对路径。
    # Arrange：写一份损坏的 JSON 清单文件。
    bad_manifest = tmp_path / "materials.json"
    bad_manifest.write_text("{not json", encoding="utf-8")
    # Act：通过 --materials 指向损坏清单。
    proc = _run(tmp_path, extra=["--materials", str(bad_manifest)])
    # Assert
    assert proc.returncode == 2
    assert "materials_error: materials_unreadable" in proc.stderr
    assert str(tmp_path) not in proc.stderr
