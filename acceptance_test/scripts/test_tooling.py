# 文件导读：test_tooling.py —— 验收盘点与分类工具的隔离单元测试
# 用途：不依赖真实仓库数据、不写仓库文件，在临时目录构造合成夹具验证：
#   1. DOC-002/DOC-003 静态检查通过、但实际命令执行失败时必须判不通过；
#   2. 系统功能测试、功能补充测试、安全扫描材料、人工文档、验收用例表的分类规则
#      （present / pending-signature / directory-only 等状态及问题代码）。
# 对应验收项：为 AC-DOC-02、AC-DOC-03、AC-DOC-04 的盘点分类逻辑提供回归保护。
# 依赖：pytest 或 Python 标准库 unittest；构造 xlsx 夹具需要 openpyxl。
# 运行方式（仓库根目录）：
#   backend/.venv/Scripts/python.exe -m pytest acceptance_test/scripts/test_tooling.py -q -p no:cacheprovider
#   backend/.venv/Scripts/python.exe acceptance_test/scripts/test_tooling.py
# Windows 下若系统临时目录不可写，可为 pytest 追加可写的临时基目录参数（--basetemp）。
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

# 合成图片/PDF 夹具：满足“超过 1KB 且文件头为 PNG/PDF”的有效性判定。
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 2048
PDF = b"%PDF-1.4\n" + b"0" * 2048


# 用 openpyxl 在内存构造含“功能测试用例”工作表的 xlsx 并写到指定路径，模拟真实交付物格式。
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


# 测试组 1：文档门禁——实际命令执行失败时，不能被静态检查的“通过”掩盖。
class DocumentExecutionTest(unittest.TestCase):
    def test_execution_failure_blocks_static_pass(self):
        # Arrange：构造静态快照通过（OpenAPI 与链接都无问题）的假结果，并替换模块里的检查函数。
        snapshot = {"passed": True, "generatedOperations": 1, "curatedOperations": 1,
                        "allowlistedOperations": 0, "missing": [], "staleAllowlist": []}
        # Act & Assert：不传执行结果时按静态结果通过；exitCode=0 通过；
        # exitCode 非 0 或缺少 exitCode 都不通过。
        with patch.object(gates, "check_openapi_snapshot", return_value=snapshot), \
                patch.object(gates, "check_markdown_links", return_value=[]):
            for check in (gates.document_002, gates.document_003):
                with self.subTest(check=check.__name__):
                    self.assertTrue(check(None)["passed"])
                    self.assertTrue(check(None, {"exitCode": 0})["passed"])
                    self.assertFalse(check(None, {"exitCode": 1})["passed"])
                    self.assertFalse(check(None, {})["passed"])


# 测试组 2：系统功能测试目录（system_test/functional）的分类规则。
class FunctionalClassificationTest(unittest.TestCase):
    def setUp(self):
        # Arrange（公共夹具）：在临时目录搭出完整结构——results.json（2 条通过）、
        # 一张有效 PNG 截图、非占位报告 md 与运行脚本。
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

    # 清理 setUp 创建的临时目录。
    def tearDown(self):
        self.temp.cleanup()

    def test_real_evidence_with_source_column_is_present(self):
        # Arrange：夹具齐全的场景——补上含“来源”列与 [AI生成]/[手写] 标注的用例表。
        write_xlsx(self.root / "system_test/functional/功能测试用例.xlsx", [
            ["序号", "用例编号", "用例名称", "来源"],
            [1, "FT-01", "注册", "[AI生成]"],
            [2, "FT-02", "登录", "[手写]"],
        ])
        # Act：运行系统功能测试评估。
        outcome = evaluate_functional(self.tree)
        # Assert：材料真实齐全时判定 present，并读出 2 条执行结果与 1 张有效截图。
        self.assertEqual(outcome["status"], "present", outcome)
        details = outcome["details"]
        self.assertEqual(details["results"]["total"], 2)
        self.assertEqual(details["screenshots"], 1)

    def test_execution_without_report_is_incomplete(self):
        # Arrange：删除报告 md，只留下 README，其余执行记录仍在。
        base = self.root / "system_test/functional"
        write_xlsx(base / "功能测试用例.xlsx", [
            ["序号", "用例编号", "用例名称", "来源"],
            [1, "FT-01", "注册", "[AI生成]"],
            [2, "FT-02", "登录", "[手写]"],
        ])
        (base / "功能测试报告.md").unlink()
        (base / "README.md").write_text("测试说明和使用方法。" * 40, encoding="utf-8")
        # Act & Assert：有执行记录但缺报告 → pending-signature，附带 missing_report 问题码。
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "pending-signature", outcome)
        self.assertIn("missing_report", outcome["problems"])

    def test_execution_without_cases_is_incomplete(self):
        # Arrange：不做额外修改，沿用 setUp 中“没有用例文档”的初始结构。
        # Act & Assert：已有执行结果和截图但没有用例文档 → pending-signature + missing_case_document。
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "pending-signature", outcome)
        self.assertIn("missing_case_document", outcome["problems"])

    def test_missing_source_column_is_pending_signature(self):
        # Arrange：用例表只有“执行结果”列，没有“来源/来源标注”列，也没有来源标签。
        write_xlsx(self.root / "system_test/functional/功能测试用例.xlsx", [
            ["序号", "用例编号", "用例名称", "执行结果"],
            [1, "FT-01", "注册", "Pass"],
        ])
        # Act & Assert：缺来源列 → pending-signature + missing_source_column。
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "pending-signature", outcome)
        self.assertIn("missing_source_column", outcome["problems"])

    def test_empty_directory_is_directory_only(self):
        # Arrange：只创建空目录 system_test/functional。
        empty_root = Path(self.temp.name) / "empty"
        (empty_root / "system_test/functional").mkdir(parents=True)
        # Act & Assert：空目录（无任何文件）→ directory-only。
        outcome = evaluate_functional(LocalTree(empty_root))
        self.assertEqual(outcome["status"], "directory-only")

    def test_docs_only_without_results_is_directory_only(self):
        # Arrange：删除执行结果 JSON 与截图，只保留用例表（文档）。
        base = self.root / "system_test/functional"
        (base / "results/results.json").unlink()
        (base / "evidence/screenshots/a-1440.png").unlink()
        write_xlsx(base / "功能测试用例.xlsx", [["序号", "用例编号", "来源"], [1, "FT-01", "[AI生成]"]])
        # Act & Assert：只有文档没有真实执行记录 → directory-only。
        outcome = evaluate_functional(self.tree)
        self.assertEqual(outcome["status"], "directory-only", outcome)


# 测试组 3：功能补充测试目录（system_test/functional_supplement）的分类规则。
class SupplementClassificationTest(unittest.TestCase):
    def test_readme_only_is_directory_only(self):
        # Arrange：目录里只有一份 README 说明。
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "system_test/functional_supplement"
            base.mkdir(parents=True)
            (base / "README.md").write_text("# 补充测试\n待补用例与截图。\n" * 10, encoding="utf-8")
            # Act & Assert：只有说明文字、没有结果或截图 → directory-only。
            outcome = evaluate_supplement(LocalTree(directory))
            self.assertEqual(outcome["status"], "directory-only", outcome)

    def test_results_and_screenshots_with_case_doc_are_present(self):
        # Arrange：补齐计数结果 JSON、有效 PNG 截图、带来源列的用例 md 与真实报告。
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
            # Act & Assert：结果、截图、用例与报告齐备 → present。
            outcome = evaluate_supplement(LocalTree(root))
            self.assertEqual(outcome["status"], "present", outcome)


# 测试组 4：安全扫描材料（SonarQube/ZAP）的离线核验：报告 + provenance 清单 + 截图哈希。
class SecurityClassificationTest(unittest.TestCase):
    def _make_valid(self, root, tool="sonarqube"):
        # Arrange 辅助：构造一套互相绑定的有效材料——PDF 报告、PNG 截图，以及记录两者
        # SHA-256、工具名和必需章节的 provenance.json。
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
        # provenance 声明报告与截图的相对路径、哈希，以及报告必须包含的五个章节标记。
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
        # Arrange：只有 README 与空整改台账，没有报告、证据或 provenance。
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "system_test/security"
            base.mkdir(parents=True)
            (base / "README.md").write_text("# 安全材料\n仅有说明与台账。\n", encoding="utf-8")
            (base / "remediation-ledger.json").write_text('{"format":"x","entries":[]}', encoding="utf-8")
            # Act & Assert：仅有安全目录脚手架 → directory-only（reason=security-scaffold-only）。
            outcome = evaluate_security(LocalTree(directory), "sonarqube")
            self.assertEqual(outcome["status"], "directory-only", outcome)
            self.assertEqual(outcome["details"].get("reason"), "security-scaffold-only")

    def test_report_without_provenance_is_pending(self):
        # Arrange：先构造有效材料，再删除 provenance.json，使报告无法证明来源。
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _report, _, provenance = self._make_valid(root)
            provenance.unlink()
            # Act & Assert：缺来源清单 → pending-signature + provenance_missing。
            outcome = evaluate_security(LocalTree(root), "sonarqube")
            self.assertEqual(outcome["status"], "pending-signature", outcome)
            self.assertIn("provenance_missing", outcome["problems"])

    def test_verified_materials_are_present(self):
        # Arrange：使用 _make_valid 生成报告、截图与 provenance 全部匹配的材料。
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._make_valid(root)
            # Act & Assert：离线核验全部通过 → present，且统计到 1 张有效截图。
            outcome = evaluate_security(LocalTree(root), "sonarqube")
            self.assertEqual(outcome["status"], "present", outcome)
            self.assertEqual(outcome["details"].get("screenshots"), 1)


# 测试组 5：人工撰写文档与验收用例表的状态判定。
class ManualAndCasesTest(unittest.TestCase):
    def test_manual_doc_needs_signature(self):
        # Arrange：先写一份只有占位声明（待组员撰写并签字）的验收方案。
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "acceptance_test/acceptance_plan.md"
            path.parent.mkdir(parents=True)
            path.write_text("# 验收方案\n待组员撰写并签字。\n", encoding="utf-8")
            # Act & Assert：缺人工签署与实质内容 → pending-signature。
            outcome = evaluate_manual_doc(LocalTree(root), "acceptance_test/acceptance_plan.md")
            self.assertEqual(outcome["status"], "pending-signature", outcome)
            # Arrange（续）：补上撰写人、日期和足够的正文内容。
            path.write_text(
                "# 验收方案\n\n范围、判据与进度。\n\n撰写人：张三\n日期：2026-12-17\n" + "内容。" * 40,
                encoding="utf-8",
            )
            # Act & Assert：材料齐备后 → present。
            outcome = evaluate_manual_doc(LocalTree(root), "acceptance_test/acceptance_plan.md")
            self.assertEqual(outcome["status"], "present", outcome)

    def test_acceptance_cases_pending_review(self):
        # Arrange：构造 15 条 AC-F 用例行、带来源标签，但正文仍写“待组员逐条审核”。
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
            # Act & Assert：仍有待人工审核标记 → pending-signature + pending_human_review。
            outcome = evaluate_acceptance_cases(LocalTree(root))
            self.assertEqual(outcome["status"], "pending-signature", outcome)
            self.assertIn("pending_human_review", outcome["problems"])


# 支持直接运行本文件（python test_tooling.py）执行全部 unittest 用例。
if __name__ == "__main__":
    unittest.main()
