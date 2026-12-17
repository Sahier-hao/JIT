"""验收盘点/分类工具的隔离自测（不依赖仓库数据，不修改仓库文件）。

覆盖：仅有目录、真实证据、待签、占位、未合入检测依赖的分类规则，以及安全材料
verified / unverified / empty_placeholder 三态。用临时目录构造合成夹具。
"""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compare_doc_gates as gates
from deliverable_checks import (
    LocalTree,
    evaluate_acceptance_cases,
    evaluate_functional,
    evaluate_manual_doc,
    evaluate_security,
    evaluate_supplement,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 2048
PDF = b"%PDF-1.4\n" + b"0" * 2048


def write_xlsx(path, rows):
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "功能测试用例"
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    path.write_bytes(buffer.getvalue())


class DocumentExecutionTest(unittest.TestCase):
    def test_execution_failure_blocks_static_pass(self):
        snapshot = {"passed": True, "generatedOperations": 1, "curatedOperations": 1,
                        "allowlistedOperations": 0, "missing": [], "staleAllowlist": []}
        with patch.object(gates, "check_openapi_snapshot", return_value=snapshot), \
                patch.object(gates, "check_markdown_links", return_value=[]):
            for check in (gates.document_002, gates.document_003):
                with self.subTest(check=check.__name__):
                    self.assertTrue(check(None)["passed"])
                    self.assertTrue(check(None, {"exitCode": 0})["passed"])
                    self.assertFalse(check(None, {"exitCode": 1})["passed"])
                    self.assertFalse(check(None, {})["passed"])


class FunctionalClassificationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.tree = LocalTree(self.root)
        base = self.root / "system_test/functional"
        (base / "results").mkdir(parents=True)
        (base / "evidence/screenshots").mkdir(parents=True)
        (base / "scripts").mkdir(parents=True)
        (base / "results/results.json").write_text(json.dumps({
            "counts": {"total": 2, "passed": 2, "failed": 0},
            "results": [{"id": "FT-01", "status": "Passed"}, {"id": "FT-02", "status": "Passed"}],
        }, ensure_ascii=False), encoding="utf-8")
        (base / "evidence/screenshots/a-1440.png").write_bytes(PNG)
        (base / "功能测试报告.md").write_text("# 功能测试报告\n" + "真实执行结果汇总。" * 60, encoding="utf-8")
        (base / "scripts/run_functional.mjs").write_text("// runner\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_real_evidence_with_source_column_is_present(self):
        write_xlsx(self.root / "system_test/functional/功能测试用例.xlsx", [
            ["序号", "用例编号", "用例名称", "来源"],
            [1, "FT-01", "注册", "[AI生成]"],
            [2, "FT-02", "登录", "[手写]"],
        ])
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "present", outcome)
        details = outcome["details"]
        self.assertEqual(details["results"]["total"], 2)
        self.assertEqual(details["screenshots"], 1)

    def test_execution_without_report_is_incomplete(self):
        base = self.root / "system_test/functional"
        write_xlsx(base / "功能测试用例.xlsx", [
            ["序号", "用例编号", "用例名称", "来源"],
            [1, "FT-01", "注册", "[AI生成]"],
            [2, "FT-02", "登录", "[手写]"],
        ])
        (base / "功能测试报告.md").unlink()
        (base / "README.md").write_text("测试说明和使用方法。" * 40, encoding="utf-8")
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "pending-signature", outcome)
        self.assertIn("missing_report", outcome["problems"])

    def test_execution_without_cases_is_incomplete(self):
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "pending-signature", outcome)
        self.assertIn("missing_case_document", outcome["problems"])

    def test_missing_source_column_is_pending_signature(self):
        write_xlsx(self.root / "system_test/functional/功能测试用例.xlsx", [
            ["序号", "用例编号", "用例名称", "执行结果"],
            [1, "FT-01", "注册", "Pass"],
        ])
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "pending-signature", outcome)
        self.assertIn("missing_source_column", outcome["problems"])

    def test_empty_directory_is_directory_only(self):
        empty_root = Path(self.temp.name) / "empty"
        (empty_root / "system_test/functional").mkdir(parents=True)
        outcome = evaluate_functional(LocalTree(empty_root))
        self.assertEqual(outcome["status"], "directory-only")

    def test_docs_only_without_results_is_directory_only(self):
        base = self.root / "system_test/functional"
        (base / "results/results.json").unlink()
        (base / "evidence/screenshots/a-1440.png").unlink()
        write_xlsx(base / "功能测试用例.xlsx", [["序号", "用例编号", "来源"], [1, "FT-01", "[AI生成]"]])
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "directory-only", outcome)


class SupplementClassificationTest(unittest.TestCase):
    def test_readme_only_is_directory_only(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "system_test/functional_supplement"
            base.mkdir(parents=True)
            (base / "README.md").write_text("# 补充测试\n待补用例与截图。\n" * 10, encoding="utf-8")
            outcome = evaluate_supplement(LocalTree(directory))
            self.assertEqual(outcome["status"], "directory-only", outcome)

    def test_results_and_screenshots_with_case_doc_are_present(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = root / "system_test/functional_supplement"
            (base / "evidence").mkdir(parents=True)
            (base / "results.json").write_text(json.dumps({
                "counts": {"total": 1, "passed": 1, "failed": 0},
            }), encoding="utf-8")
            (base / "evidence/shot.png").write_bytes(PNG)
            (base / "用例.md").write_text(
                "| 用例编号 | 名称 | 来源 |\n|---|---|---|\n| SUP-01 | 补充 | [AI生成] |\n",
                encoding="utf-8",
            )
            (base / "补充测试报告.md").write_text("# 补充报告\n真实结果记录。" * 40, encoding="utf-8")
            outcome = evaluate_supplement(LocalTree(root))
            self.assertEqual(outcome["status"], "present", outcome)


class SecurityClassificationTest(unittest.TestCase):
    def _make_valid(self, root, tool="sonarqube"):
        import hashlib
        report_rel = "system_test/security/sonarqube-report.pdf"
        evidence_rel = "docs/evidence/security/sonarqube/shot.png"
        provenance_rel = "docs/evidence/security/sonarqube/provenance.json"
        report = root / report_rel
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_bytes(PDF)
        shot = root / evidence_rel
        shot.parent.mkdir(parents=True, exist_ok=True)
        shot.write_bytes(PNG)
        provenance = {
            "format": "security-evidence-provenance-v1",
            "tool": "sonarqube",
            "report": {"path": report_rel, "sha256": hashlib.sha256(PDF).hexdigest()},
            "screenshots": [{"path": evidence_rel, "sha256": hashlib.sha256(PNG).hexdigest()}],
            "required_sections": {
                "scan_overview": True, "quality_gate": True, "issues_by_severity": True,
                "coverage": True, "duplication": True,
            },
        }
        path = root / provenance_rel
        path.write_text(json.dumps(provenance), encoding="utf-8")
        return report, shot, path

    def test_scaffold_only_is_directory_only(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "system_test/security"
            base.mkdir(parents=True)
            (base / "README.md").write_text("# 安全材料\n仅有说明与台账。\n", encoding="utf-8")
            (base / "remediation-ledger.json").write_text('{"format":"x","entries":[]}', encoding="utf-8")
            outcome = evaluate_security(LocalTree(directory), "sonarqube")
            self.assertEqual(outcome["status"], "directory-only", outcome)
            self.assertEqual(outcome["details"].get("reason"), "security-scaffold-only")

    def test_report_without_provenance_is_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _report, _, provenance = self._make_valid(root)
            provenance.unlink()
            outcome = evaluate_security(LocalTree(root), "sonarqube")
            self.assertEqual(outcome["status"], "pending-signature", outcome)
            self.assertIn("provenance_missing", outcome["problems"])

    def test_verified_materials_are_present(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._make_valid(root)
            outcome = evaluate_security(LocalTree(root), "sonarqube")
            self.assertEqual(outcome["status"], "present", outcome)
            self.assertEqual(outcome["details"].get("screenshots"), 1)


class ManualAndCasesTest(unittest.TestCase):
    def test_manual_doc_needs_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "acceptance_test/acceptance_plan.md"
            path.parent.mkdir(parents=True)
            path.write_text("# 验收方案\n待组员撰写并签字。\n", encoding="utf-8")
            outcome = evaluate_manual_doc(LocalTree(root), "acceptance_test/acceptance_plan.md")
            self.assertEqual(outcome["status"], "pending-signature", outcome)
            path.write_text(
                "# 验收方案\n\n范围、判据与进度。\n\n撰写人：张三\n日期：2026-12-17\n" + "内容。" * 40,
                encoding="utf-8",
            )
            outcome = evaluate_manual_doc(LocalTree(root), "acceptance_test/acceptance_plan.md")
            self.assertEqual(outcome["status"], "present", outcome)

    def test_acceptance_cases_pending_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "acceptance_test/acceptance_cases.md"
            path.parent.mkdir(parents=True)
            rows = "\n".join(
                f"| AC-F-{index:02d} | 功能 | 描述 | 通过 | [AI生成] |"
                for index in range(1, 16)
            )
            path.write_text(
                "# 验收用例\n待组员逐条审核。\n" + rows + "\n核心断言人工复核清单（待组员签字）\n",
                encoding="utf-8",
            )
            outcome = evaluate_acceptance_cases(LocalTree(root))
            self.assertEqual(outcome["status"], "pending-signature", outcome)
            self.assertIn("pending_human_review", outcome["problems"])


if __name__ == "__main__":
    unittest.main()
