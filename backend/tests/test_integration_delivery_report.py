"""交付报告 Markdown 输出回归。"""
from jit_baseline import integration_delivery as delivery


def _report(**overrides):
    report = {
        "gitHead": "a" * 40,
        "sourceSha256": "b" * 64,
        "operationCount": 199,
        "businessOperationCount": 195,
        "adminAuthOperationCount": 4,
        "caseCount": 1194,
        "scenarioSummary": {
            "normal": {"passed": 199, "failed": 0, "missing": 0, "skipped": 0},
        },
        "highRiskPassed": 162,
        "highRiskOperations": 162,
        "machineChecksPassed": True,
        "humanReviewComplete": False,
        "passed": False,
        "machineProblems": [],
        "humanReviewProblems": [],
        "reviewer": None,
        "reviewedAt": None,
    }
    report.update(overrides)
    return report


def test_report_markdown_lists_every_human_review_gap_and_stays_unpassed():
    problems = [f"复核缺少操作：operation{index:03d}" for index in range(54)]
    report = _report(humanReviewProblems=problems)
    markdown = delivery.report_markdown(report)
    section = markdown.split("## 人工复核\n", 1)[1].split("\n## ", 1)[0]
    listed = [line[2:] for line in section.splitlines() if line.startswith("- ")]
    assert listed == problems
    assert "- 人工复核：未完成" in markdown
    assert "- 最终状态：未通过" in markdown
    assert report["humanReviewComplete"] is False
    assert report["passed"] is False


def test_report_markdown_labels_high_risk_as_machine_passed_not_complete():
    markdown = delivery.report_markdown(
        _report(highRiskPassed=162, highRiskOperations=162))
    high_risk_line = next(
        line for line in markdown.splitlines() if line.startswith("- 高风险操作"))
    assert high_risk_line == "- 高风险操作：162/162 机器通过"
    assert "完成" not in high_risk_line
    assert "- 人工复核：未完成" in markdown
    assert "- 最终状态：未通过" in markdown
