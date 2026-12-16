"""合成非真实样例验证安全材料离线核验器与整改台账。"""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "system_test/security/scripts/verify_security_evidence.py"
MATERIALS = REPO_ROOT / "system_test/security/expected-materials.json"

# 1x1 透明 PNG，仅作为合成截图签名样例。
SYNTHETIC_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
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
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, data: object) -> None:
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
    if provenance_mutator is not None:
        mutated = provenance_mutator(provenance)
        if isinstance(mutated, dict):
            provenance = mutated
    _write_json(root / evidence_rel / "provenance.json", provenance)


def _write_ledger(root: Path, entries: list[dict]) -> None:
    _write_json(
        root / "system_test/security/remediation-ledger.json",
        {"format": "security-remediation-ledger-v1", "entries": entries},
    )


def _run(root: Path, fmt: str = "json", extra: list[str] | None = None):
    command = [sys.executable, str(SCRIPT), "--root", str(root), "--format", fmt]
    if extra:
        command.extend(extra)
    return subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8")


def test_expected_paths_match_acceptance_inventory():
    materials = json.loads(MATERIALS.read_text(encoding="utf-8"))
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
    _write_ledger(tmp_path, [])
    proc = _run(tmp_path)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ready"] is False
    for tool in ("sonarqube", "zap"):
        info = report["tools"][tool]
        assert info["state"] == "missing"
        assert "report_missing" in info["issues"]
        assert "provenance_missing" in info["issues"]
    assert report["remediation_ledger"]["empty"] is True
    assert not (tmp_path / "system_test/security/sonarqube-report.pdf").exists()
    assert not (tmp_path / "system_test/security/zap-report.html").exists()
    assert not (tmp_path / "docs/evidence/security").exists()


def test_zero_byte_pdf_and_placeholder_html_are_empty_placeholder(tmp_path):
    pdf_path = tmp_path / "system_test/security/sonarqube-report.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"")
    html_path = tmp_path / "system_test/security/zap-report.html"
    html_path.write_text("<!doctype html><html><body>待补充</body></html>", encoding="utf-8")
    _write_ledger(tmp_path, [])
    proc = _run(tmp_path)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ready"] is False
    assert report["tools"]["sonarqube"]["state"] == "empty_placeholder"
    assert "report_empty_file" in report["tools"]["sonarqube"]["issues"]
    assert report["tools"]["zap"]["state"] == "empty_placeholder"
    assert "report_placeholder_text" in report["tools"]["zap"]["issues"]


def test_pdf_without_pages_is_empty_placeholder(tmp_path):
    pdf_path = tmp_path / "system_test/security/sonarqube-report.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"%PDF-1.4\n%%EOF\n")
    _write_ledger(tmp_path, [])
    report = json.loads(_run(tmp_path).stdout)
    assert report["tools"]["sonarqube"]["state"] == "empty_placeholder"
    assert "report_without_pages" in report["tools"]["sonarqube"]["issues"]


def test_valid_report_without_provenance_or_screenshot_is_unverified(tmp_path):
    _write_bundle(
        tmp_path,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        write_provenance=False,
        write_screenshot=False,
    )
    _write_ledger(tmp_path, [])
    proc = _run(tmp_path)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    info = report["tools"]["sonarqube"]
    assert info["state"] == "unverified"
    assert "evidence_dir_missing" in info["issues"]
    assert "provenance_missing" in info["issues"]
    assert report["tools"]["zap"]["state"] == "missing"


def test_invalid_report_format_is_unverified(tmp_path):
    _write_bundle(
        tmp_path,
        "sonarqube",
        report_bytes=b"not a real pdf",
        write_provenance=False,
        write_screenshot=False,
    )
    _write_ledger(tmp_path, [])
    info = json.loads(_run(tmp_path).stdout)["tools"]["sonarqube"]
    assert info["state"] == "unverified"
    assert "report_invalid_format" in info["issues"]


def test_html_without_zap_markers_is_unverified(tmp_path):
    html = (
        b"<!doctype html><html><body><h1>Report</h1>"
        b"<p>This synthetic document has enough visible content but no scan markers.</p>"
        b"</body></html>"
    )
    _write_bundle(tmp_path, "zap", report_bytes=html)
    _write_ledger(tmp_path, [])
    info = json.loads(_run(tmp_path).stdout)["tools"]["zap"]
    assert info["state"] == "unverified"
    assert "report_missing_marker:zap" in info["issues"]


def test_checksum_mismatch_and_missing_screenshot_are_unverified(tmp_path):
    root_a = tmp_path / "checksum"
    _write_bundle(
        root_a,
        "zap",
        report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"),
        provenance_mutator=lambda data: data["report"].update({"sha256": "0" * 64}),
    )
    _write_ledger(root_a, [])
    info_a = json.loads(_run(root_a).stdout)["tools"]["zap"]
    assert info_a["state"] == "unverified"
    assert "report_checksum_mismatch" in info_a["issues"]

    root_b = tmp_path / "screenshot"
    _write_bundle(
        root_b,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        write_screenshot=False,
    )
    _write_ledger(root_b, [])
    info_b = json.loads(_run(root_b).stdout)["tools"]["sonarqube"]
    assert info_b["state"] == "unverified"
    assert "provenance_screenshots_missing" in info_b["issues"]
    assert "screenshots_missing" in info_b["issues"]


def test_unconfirmed_or_missing_section_is_unverified(tmp_path):
    root_a = tmp_path / "false_section"
    _write_bundle(
        root_a,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        provenance_mutator=lambda data: data["required_sections"].update({"quality_gate": False}),
    )
    _write_ledger(root_a, [])
    info_a = json.loads(_run(root_a).stdout)["tools"]["sonarqube"]
    assert info_a["state"] == "unverified"
    assert "unconfirmed_section:quality_gate" in info_a["issues"]

    root_b = tmp_path / "missing_section"
    _write_bundle(
        root_b,
        "sonarqube",
        report_bytes=SYNTHETIC_PDF,
        provenance_mutator=lambda data: data["required_sections"].pop("coverage"),
    )
    _write_ledger(root_b, [])
    info_b = json.loads(_run(root_b).stdout)["tools"]["sonarqube"]
    assert info_b["state"] == "unverified"
    assert "missing_section:coverage" in info_b["issues"]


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
    _write_bundle(
        tmp_path,
        "zap",
        report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"),
        provenance_mutator=lambda data: data["screenshots"][0].update({"path": bad_path}),
    )
    _write_ledger(tmp_path, [])
    info = json.loads(_run(tmp_path).stdout)["tools"]["zap"]
    assert info["state"] == "unverified"
    assert any(issue.endswith(":path_invalid") for issue in info["issues"])


def test_screenshot_outside_evidence_dir_is_rejected(tmp_path):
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
    info = json.loads(_run(tmp_path).stdout)["tools"]["zap"]
    assert info["state"] == "unverified"
    assert "screenshot[0]:path_outside_evidence_dir" in info["issues"]


def test_complete_synthetic_materials_are_verified(tmp_path):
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
    proc = _run(tmp_path)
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
    _write_bundle(tmp_path, "sonarqube", report_bytes=SYNTHETIC_PDF)
    _write_bundle(tmp_path, "zap", report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"))
    _write_ledger(tmp_path, [])
    proc = _run(tmp_path, fmt="text")
    assert proc.returncode == 0
    assert "ready: true" in proc.stdout
    assert "空台账不代表无问题" in proc.stdout


def test_ledger_rules_reject_incomplete_entries(tmp_path):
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
    proc = _run(tmp_path)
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
    proc = _run(tmp_path)
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert report["ready"] is False
    unsupported = report["remediation_ledger"]["unsupported_entries"]
    assert unsupported == [
        {"id": "SYN-020", "source": "sonarqube", "tool_state": "missing"}
    ]


def test_checker_is_read_only_and_output_has_no_absolute_paths(tmp_path):
    _write_bundle(tmp_path, "sonarqube", report_bytes=SYNTHETIC_PDF)
    _write_bundle(tmp_path, "zap", report_bytes=SYNTHETIC_ZAP_HTML.encode("utf-8"))
    _write_ledger(tmp_path, [])

    def snapshot():
        return {
            path.relative_to(tmp_path).as_posix(): _sha256(path.read_bytes())
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        }

    before = snapshot()
    proc = _run(tmp_path)
    after = snapshot()
    assert proc.returncode == 0
    assert before == after
    assert str(tmp_path) not in proc.stdout
    assert tmp_path.resolve().as_posix() not in proc.stdout
    assert str(tmp_path) not in proc.stderr
    assert "C:" not in proc.stdout


def test_invalid_materials_manifest_returns_usage_error(tmp_path):
    bad_manifest = tmp_path / "materials.json"
    bad_manifest.write_text("{not json", encoding="utf-8")
    proc = _run(tmp_path, extra=["--materials", str(bad_manifest)])
    assert proc.returncode == 2
    assert "materials_error: materials_unreadable" in proc.stderr
    assert str(tmp_path) not in proc.stderr
