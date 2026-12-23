# 文件导读：inventory_deliverables.py —— 四类测试交付物盘点与 DOC-004 门禁
# 用途：只读扫描仓库与 Git 对象，盘点 26 项课程交付物（单元测试 5 项、集成测试 4 项、
#       系统测试 11 项、验收测试 6 项），并输出 9 项人工事项状态。
# 六类状态：present 真实证据齐备；pending-signature 有材料待签署/补齐；
#   historical 绑定旧契约/旧提交；unmerged-branch 仅存在于未合入分支；
#   directory-only 只有目录/脚手架/占位；missing 缺失。
# DOC-004 门禁：26 项交付物全部 present 且 9 项人工事项全部 present 才算通过。
# 对应验收项：AC-DOC-04（四类测试交付物齐备）。
# 依赖：仅标准库 + 同目录 deliverable_checks.py；可选调用 git 只读读取分支对象。
# 运行方式（仓库根目录）：
#   backend/.venv/Scripts/python.exe acceptance_test/scripts/inventory_deliverables.py \
#       --output acceptance_test/execution_records/docs/deliverables-inventory.json
"""盘点课程四类测试交付物，并区分真实证据、待签、历史记录、未合入分支与占位目录。

只读取仓库文件与 Git 对象，不修改任何文件，不判断内容质量是否达到验收结论。
验收方案与验收总结必须由组员人工撰写；本脚本只列缺口与状态，不用占位文件冒充通过。
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from deliverable_checks import (  # noqa: E402
    GitTree,
    LocalTree,
    evaluate_acceptance_cases,
    evaluate_acceptance_execution,
    evaluate_functional,
    evaluate_manual_doc,
    evaluate_security,
    evaluate_supplement,
    is_placeholder_text,
    markdown_has_source_column,
    openapi_operations,
    result,
    sha256_bytes,
)

# 允许在“证据绑定提交 → 当前 HEAD”之间出现的改动路径前缀：验收工具、证据目录、
# 集成测试、OpenSpec/Agent 配置等；产品代码不在其中，一旦改动就说明证据绑定旧版本。
ALLOWED_TOOLING_PREFIXES = (
    "acceptance_test/",
    "backend/scripts/export_openapi.py",
    "docs/evidence/",
    "integration_test/",
    "openspec/",
    ".agents/",
    ".claude/",
    "frontend/e2e/acceptance/",
    "frontend/playwright.acceptance.config.ts",
)


# 运行只读 git 命令；check=True 时非零退出抛错，否则由调用方检查 returncode。
def _git(repo, args, check=False):
    completed = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, timeout=120)
    if check and completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace").strip())
    return completed


# 读取当前 HEAD 提交哈希；非 git 仓库或失败时返回 None。
def current_head(repo):
    completed = _git(repo, ["rev-parse", "HEAD"])
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("ascii").strip()


def product_binding_current(repo, commit, head):
    # 比较 commit 与当前 head 之间改动的文件：全部落在 ALLOWED_TOOLING_PREFIXES 内则产品代码未变，返回 True。
    """验收工具与证据提交不改变产品代码；只有这类差异仍属于当前候选基线。"""
    if not commit or not head:
        return True
    if commit == head:
        return True
    completed = _git(repo, ["diff", "--name-only", commit, head])
    if completed.returncode != 0:
        return False
    changed = [line.strip() for line in completed.stdout.decode("utf-8", "replace").splitlines()
               if line.strip()]
    return all(line.startswith(ALLOWED_TOOLING_PREFIXES) for line in changed)


# 统一处理证据绑定校验：带 bindingCommit 的结果写入 details；若绑定的是旧产品提交（当前产品代码已变化），
# 把状态降为 historical 并追加 bound_to_other_commit 问题码，否则标记 bindingCurrent=True。
def apply_binding(item_result, repo, head):
    commit = item_result.pop("bindingCommit", None)
    # 取出并移除内部字段 bindingCommit，搬到 details 中输出。
    if not commit:
        return item_result
    item_result["details"]["bindingCommit"] = commit
    if item_result["status"] in ("present", "pending-signature") and not product_binding_current(
            repo, commit, head):
        item_result["status"] = "historical"
        item_result["problems"] = list(item_result.get("problems") or []) + [
            f"bound_to_other_commit:{commit[:12]}",
        ]
        item_result["details"]["bindingCurrent"] = False
    else:
        item_result["details"]["bindingCurrent"] = True
    return item_result


# 文件存在且文本不是占位内容。
def _text_substantive(tree, rel):
    if not tree.is_file(rel):
        return False
    return not is_placeholder_text(tree.read_text(rel))


# 列出目录下文件，可按后缀列表过滤（用于统计测试代码/提示词/脚本数量）。
def _count_files(tree, rel, suffixes=None):
    files = tree.list_files(rel)
    if suffixes:
        return [p for p in files if p.lower().endswith(tuple(suffixes))]
    return files


# 粗略校验 PDF：文件存在、大于 1KB 且以 %PDF 开头。
def _pdf_valid(tree, rel):
    if not tree.is_file(rel):
        return False
    try:
        data = tree.read_bytes(rel)
    except Exception:  # noqa: BLE001
        return False
    return len(data) > 1024 and data.startswith(b"%PDF")


# 读取单元测试交付报告 report.json 的提交/生成时间/状态，并附带人工复核清单 manual-review.json 的信息；
# 返回 (gitCommit, info)。
def _unit_binding(tree):
    rel = "docs/test-delivery/sprint2-unit-test/generated/report.json"
    if not tree.is_file(rel):
        return None, {}
    try:
        payload = json.loads(tree.read_text(rel))
    except ValueError:
        return None, {}
    info = {
        "gitCommit": (payload.get("identity") or {}).get("gitCommit"),
        "generatedAt": payload.get("generatedAt"),
        "status": payload.get("status"),
    }
    review_rel = "docs/test-delivery/sprint2-unit-test/manual-review.json"
    if tree.is_file(review_rel):
        try:
            review = json.loads(tree.read_text(review_rel))
            info["manualReview"] = {
                "status": review.get("status"),
                "reviewer": review.get("reviewer"),
                "reviewedAt": review.get("reviewedAt"),
            }
        except ValueError:
            pass
    return info.get("gitCommit"), info


# 从性能测试 README 中抽取“代码基线：<提交>”与“测量日期：<日期>”。
def _performance_baseline(tree):
    rel = "system_test/performance/README.md"
    if not tree.is_file(rel):
        return None, None
    text = tree.read_text(rel)
    commit = re.search(r"代码基线[：:].*?/\s*`?([0-9a-f]{7,40})`?", text)
    measured = re.search(r"测量日期[：:]\s*([0-9-]+)", text)
    return (commit.group(1) if commit else None), (measured.group(1) if measured else None)


# 汇总集成测试证据 report.json 的关键字段（契约指纹、操作数、人工复核完成度、结论等）。
def _integration_report_info(tree):
    rel = "integration_test/evidence/report.json"
    if not tree.is_file(rel):
        return None
    try:
        payload = json.loads(tree.read_text(rel))
    except ValueError:
        return {"unreadable": True}
    return {
        "generatedAt": payload.get("generatedAt"),
        "gitHead": payload.get("gitHead"),
        "sourceSha256": payload.get("sourceSha256"),
        "operationCount": payload.get("operationCount"),
        "caseCount": payload.get("caseCount"),
        "machineChecksPassed": payload.get("machineChecksPassed"),
        "humanReviewComplete": payload.get("humanReviewComplete"),
        "humanReviewProblems": len(payload.get("humanReviewProblems") or []),
        "passed": payload.get("passed"),
        "reviewer": payload.get("reviewer"),
        "reviewedAt": payload.get("reviewedAt"),
    }


# 计算当前人工契约 docs/api/openapi.yaml 的 LF 归一化 SHA-256 与操作数，
# 用于判断集成测试报告是否绑定当前契约。
def _openapi_context(tree):
    rel = "docs/api/openapi.yaml"
    if tree.is_file(rel):
        data = tree.read_bytes(rel)
        if b"\x00" not in data[:4096]:
            data = data.replace(b"\r\n", b"\n")
        sha = sha256_bytes(data)
    else:
        sha = None
    ops = openapi_operations(tree)
    return sha, len(ops) if ops is not None else None


# 单元测试类 5 项：后端单元测试代码、前端单元测试代码、覆盖率报告（前后端 PDF）、
# 单元测试说明与来源统计（README）、单元测试提示词归档。
def _evaluate_unit(tree):
    items = {}
    # 后端/前端测试代码：有对应测试文件即 present，只有目录为 directory-only，无目录为 missing。
    backend_tests = _count_files(tree, "backend/tests", (".py",))
    items["后端单元测试代码"] = result(
        "present" if backend_tests else ("directory-only" if tree.exists("backend/tests") else "missing"),
        evidence=["backend/tests"], details={"testFiles": len(backend_tests)},
    )
    frontend_tests = [p for p in tree.list_files("frontend/src")
                      if re.search(r"\.test\.(ts|tsx)$", p)]
    items["前端单元测试代码"] = result(
        "present" if frontend_tests else ("directory-only" if tree.exists("frontend/src") else "missing"),
        evidence=["frontend/src"], details={"testFiles": len(frontend_tests)},
    )
    # 覆盖率报告、说明文档与提示词归档记录绑定提交，供后续判断是否绑定旧代码。
    commit, info = _unit_binding(tree)
    coverage_paths = [
        "docs/test-delivery/sprint2-unit-test/generated/backend-coverage.pdf",
        "docs/test-delivery/sprint2-unit-test/generated/frontend-coverage.pdf",
    ]
    present_cov = [rel for rel in coverage_paths if _pdf_valid(tree, rel)]
    problems = [] if len(present_cov) == len(coverage_paths) else ["coverage_report_missing_or_invalid"]
    items["覆盖率报告"] = result(
        "present" if len(present_cov) == len(coverage_paths) else (
            "directory-only" if any(tree.exists(rel) for rel in coverage_paths) else "missing"),
        evidence=present_cov, problems=problems,
        details={"files": coverage_paths, "binding": info}, binding_commit=commit,
    )
    readme = "docs/test-delivery/sprint2-unit-test/README.md"
    if tree.is_file(readme):
        status = "pending-signature" if is_placeholder_text(tree.read_text(readme)) else "present"
    else:
        status = "missing"
    items["单元测试说明与来源统计"] = result(
        status, evidence=[readme] if tree.is_file(readme) else [],
        problems=["placeholder_or_empty"] if status == "pending-signature" else [],
        details={"binding": info}, binding_commit=commit,
    )
    prompts = _count_files(tree, "docs/test-delivery/sprint2-unit-test/prompts", (".md",))
    items["单元测试提示词归档"] = result(
        "present" if prompts else ("directory-only" if tree.exists(
            "docs/test-delivery/sprint2-unit-test/prompts") else "missing"),
        evidence=prompts[:3], details={"promptFiles": len(prompts)},
    )
    return items


# 集成测试类 4 项：接口测试用例集/脚本（需绑定当前 OpenAPI 指纹与操作数）、
# 接口测试报告（需绑定当前契约且人工复核完成）、前后端联调截图/网络记录、集成测试提示词归档。
def _evaluate_integration(tree):
    items = {}
    openapi_sha, curated_ops = _openapi_context(tree)
    cases_rel = "integration_test/cases/api-cases.json"
    scripts = [p for p in ("backend/scripts/integration_delivery.py",
                           "backend/tests/test_integration_delivery.py") if tree.is_file(p)]
    problems = []
    # 核对 cases/api-cases.json 的 sourceSha256 与 operationCount 是否与当前 OpenAPI 一致：不一致记 historical。
    details = {"openapiSha256": openapi_sha, "currentCuratedOperations": curated_ops}
    status = "missing"
    evidence = []
    if tree.is_file(cases_rel):
        try:
            payload = json.loads(tree.read_text(cases_rel))
            case_sha = payload.get("sourceSha256")
            case_ops = payload.get("operationCount")
            case_count = payload.get("caseCount")
            details.update({
                "caseSourceSha256": case_sha,
                "operationCount": case_ops,
                "caseCount": case_count,
                "generatedAt": payload.get("generatedAt"),
            })
            evidence = [cases_rel, *scripts]
            if case_sha != openapi_sha or case_ops != curated_ops:
                status = "historical"
                problems.append("cases_not_bound_to_current_openapi")
            else:
                status = "present"
            if len(scripts) != 2:
                problems.append("script_missing")
                if status == "present":
                    status = "pending-signature"
        except ValueError:
            status = "pending-signature"
            problems.append("cases_unreadable")
    elif any(tree.exists(p) for p in scripts):
        status = "directory-only"
    items["接口测试用例集/脚本"] = result(status, evidence=evidence, problems=problems, details=details)

    # 接口测试报告：缺 md 记问题；sourceSha256/操作数不匹配记 historical；人工复核未完成记 pending-signature。
    report_rel = "integration_test/evidence/report.json"
    report_md = "integration_test/evidence/report.md"
    info = _integration_report_info(tree)
    if info is None:
        status = "missing"
        problems = []
        details = {"expected": [report_rel]}
    elif info.get("unreadable"):
        status = "pending-signature"
        problems = ["report_unreadable"]
        details = {"path": report_rel}
    else:
        details = dict(info)
        details.setdefault("openapiSha256", openapi_sha)
        details.setdefault("currentCuratedOperations", curated_ops)
        problems = []
        evidence = [report_rel] + ([report_md] if tree.is_file(report_md) else [])
        if not tree.is_file(report_md):
            problems.append("report_markdown_missing")
        if info.get("sourceSha256") != openapi_sha or info.get("operationCount") != curated_ops:
            status = "historical"
            problems.append("report_not_bound_to_current_openapi")
        elif not info.get("humanReviewComplete"):
            status = "pending-signature"
            problems.append("human_review_incomplete")
        else:
            status = "present"
        if problems and status == "present":
            status = "pending-signature"
    if status == "missing":
        details.update({"openapiSha256": openapi_sha, "currentCuratedOperations": curated_ops})
        evidence = []
    items["接口测试报告"] = result(status, evidence=evidence, problems=problems, details=details)

    # 前后端联调证据目录：存在文件即 present（缺 browser-results.json 仍记问题），
    # 并从 integration-report.md 抽取提交号作为绑定提交。
    joint_rel = "docs/evidence/deliver-ide-handoff-and-integration-tests"
    joint_files = tree.list_files(joint_rel)
    joint_commit = None
    if tree.is_file(f"{joint_rel}/integration-report.md"):
        match = re.search(r"提交[：:]\s*`?([0-9a-f]{7,40})`?", tree.read_text(f"{joint_rel}/integration-report.md"))
        joint_commit = match.group(1) if match else None
    if not joint_files:
        status = "directory-only" if tree.exists(joint_rel) else "missing"
        items["前后端联调截图/网络记录"] = result(
            status, details={"path": joint_rel, "commit": joint_commit}, binding_commit=joint_commit,
        )
    else:
        items["前后端联调截图/网络记录"] = result(
            "present", evidence=[f"{joint_rel}/integration-report.md"] if tree.is_file(
                f"{joint_rel}/integration-report.md") else joint_files[:3],
            problems=[] if tree.is_file(f"{joint_rel}/browser-results.json") else ["browser_results_missing"],
            details={"path": joint_rel, "files": len(joint_files), "commit": joint_commit},
            binding_commit=joint_commit,
        )
    # 集成测试提示词归档：目录里有 md 文件即 present。
    prompts = _count_files(tree, "integration_test/provenance/prompts", (".md",))
    items["集成测试提示词归档"] = result(
        "present" if prompts else ("directory-only" if tree.exists(
            "integration_test/provenance/prompts") else "missing"),
        evidence=prompts[:3], details={"promptFiles": len(prompts)},
    )
    return items, info


# 把 evaluate_functional 的一个总结果拆成“系统功能测试用例（含来源列）”与
# “系统功能执行记录”两项，便于分别指出用例文档与执行证据的缺口。
def _functional_items(tree, functional):
    case_status = functional["status"]
    case_problems = list(functional["problems"])
    case_summary = functional["details"].get("caseSummary")
    # 用例项：总状态 present 但缺用例文档或缺来源列时降为 pending-signature。
    if case_status == "present":
        if not case_summary:
            case_status = "pending-signature"
            case_problems.append("missing_case_document")
        elif "missing_source_column" in case_problems:
            case_status = "pending-signature"
    execution_problems = [
        problem for problem in functional["problems"]
        if problem in ("missing_results_json", "empty_results", "results_unreadable",
                       "missing_screenshots", "missing_report", "report_placeholder",
                       "failed_cases", "pending_review_marker")
    ]
    # 执行项：原状态为 missing/directory-only 则保持；存在结果/截图/报告/待审等问题则 pending-signature，否则 present。
    if functional["status"] in ("missing", "directory-only"):
        execution_status = functional["status"]
    elif execution_problems:
        execution_status = "pending-signature"
    else:
        execution_status = "present"
    evidence = functional.get("evidence") or []
    case_evidence = [case_summary["file"]] if case_summary else []
    items = {
        "系统功能测试用例（含来源列）": result(
            case_status, evidence=case_evidence or evidence[:1], problems=case_problems,
            details={**functional["details"], "caseSummary": case_summary},
        ),
        "系统功能执行记录": result(
            execution_status, evidence=evidence, problems=execution_problems,
            details=functional["details"],
        ),
    }
    return items


# 系统测试类 11 项：测试计划、功能测试用例、功能执行记录、功能补充测试、Bug 清单、
# 服务端性能报告、前端性能报告、SonarQube 报告、OWASP ZAP 报告、系统测试总结报告、系统测试提示词归档。
def _evaluate_system(tree):
    items = {}
    plan = "docs/测试计划.md"
    if not tree.is_file(plan):
        items["系统测试计划（人工撰写）"] = result("missing", details={"path": plan})
    elif is_placeholder_text(tree.read_text(plan)):
        items["系统测试计划（人工撰写）"] = result(
            "pending-signature", evidence=[plan], problems=["placeholder_or_empty"],
            details={"path": plan, "manual": True},
        )
    else:
        items["系统测试计划（人工撰写）"] = result(
            "present", evidence=[plan], details={"path": plan, "manual": True, "livingDocument": True},
        )
    functional = evaluate_functional(tree)
    # 功能测试：复用 evaluate_functional 并按“用例 / 执行记录”拆分。
    items.update(_functional_items(tree, functional))
    # 功能补充测试记录：整项复用 evaluate_supplement 的结果。
    supplement = evaluate_supplement(tree)
    items["系统功能补充测试记录（functional_supplement）"] = supplement

    # Bug 清单：依次查找 docs/缺陷记录.md 与 system_test/bug_list.md，需非占位且含来源列/来源标签。
    bug_rel = "docs/缺陷记录.md" if tree.is_file("docs/缺陷记录.md") else (
        "system_test/bug_list.md" if tree.is_file("system_test/bug_list.md") else None)
    if not bug_rel:
        items["Bug 清单（含来源列）"] = result("missing", details={"expected": ["docs/缺陷记录.md", "system_test/bug_list.md"]})
    else:
        text = tree.read_text(bug_rel)
        problems = []
        if is_placeholder_text(text):
            problems.append("placeholder_or_empty")
        has_source = markdown_has_source_column(text)
        if not has_source:
            problems.append("missing_source_column")
        status = "present" if not problems else "pending-signature"
        items["Bug 清单（含来源列）"] = result(
            status, evidence=[bug_rel], problems=problems,
            details={"path": bug_rel, "hasSourceMark": has_source},
        )

    # 服务端/前端性能报告：要求对应 PDF 有效（>1KB 且 %PDF）；仅有 HTML/XLSX 而无 PDF 记 directory-only；
    # 并记录测量的代码基线与日期。
    perf_commit, perf_date = _performance_baseline(tree)
    server_files = [
        "system_test/performance/reports/服务端性能测试报告.pdf",
        "system_test/performance/reports/服务端性能测试报告.html",
        "system_test/performance/reports/server-performance-metrics.xlsx",
    ]
    frontend_files = [
        "system_test/performance/reports/前端性能测试报告.pdf",
        "system_test/performance/reports/前端性能测试报告.html",
        "system_test/performance/reports/frontend-performance-metrics.xlsx",
    ]
    for label, pdf_rel, files in (
        ("服务端性能测试报告", server_files[0], server_files),
        ("前端性能测试报告", frontend_files[0], frontend_files),
    ):
        valid_pdf = _pdf_valid(tree, pdf_rel)
        existing = [rel for rel in files if tree.is_file(rel)]
        problems = [] if valid_pdf else ["performance_report_missing_or_invalid"]
        if not valid_pdf and not existing:
            status = "missing"
        elif not valid_pdf:
            status = "directory-only"
        else:
            status = "present"
        items[label] = result(
            status, evidence=[rel for rel in existing if rel.endswith((".pdf", ".html", ".xlsx"))],
            problems=problems,
            details={"reportPath": pdf_rel, "measuredDate": perf_date, "baselineCommit": perf_commit},
            binding_commit=perf_commit,
        )

    # 安全扫描两项：离线核验报告 + provenance + 截图哈希，状态语义见 deliverable_checks.evaluate_security。
    items["SonarQube 静态扫描报告"] = evaluate_security(tree, "sonarqube")
    items["OWASP ZAP 动态扫描报告"] = evaluate_security(tree, "zap")

    # 系统测试总结报告必须人工撰写（system_test/summary_report.md）；
    # FINAL_REPORT.md 只是任务级汇报，不能替代课程系统测试总结报告。
    summary_rel = "system_test/summary_report.md"
    if tree.is_file(summary_rel):
        summary = evaluate_manual_doc(tree, summary_rel)
    else:
        final_rel = "system_test/performance/FINAL_REPORT.md"
        summary = result(
            "missing", details={
                "path": summary_rel,
                "taskReportPresent": tree.is_file(final_rel),
                "taskReportPath": final_rel if tree.is_file(final_rel) else None,
                "note": "FINAL_REPORT.md 明确声明为任务级汇报，不是课程系统测试总结报告",
            },
        )
    items["系统测试总结报告（人工撰写）"] = summary

    # 系统测试提示词归档。
    prompts = _count_files(tree, "system_test/prompts", (".md",))
    items["系统测试提示词归档"] = result(
        "present" if prompts else ("directory-only" if tree.exists("system_test/prompts") else "missing"),
        evidence=prompts[:3], details={"promptFiles": len(prompts)},
    )
    return items, functional, supplement


# 验收测试类 6 项：验收方案（人工）、验收用例（含来源列）、验收执行记录、
# 缺陷遗留评估报告、验收总结报告（人工）、验收测试提示词归档。
def _evaluate_acceptance(tree):
    items = {}
    items["验收方案（人工撰写）"] = evaluate_manual_doc(tree, "acceptance_test/acceptance_plan.md")
    items["验收用例（含来源列）"] = evaluate_acceptance_cases(tree)
    items["验收执行记录"] = evaluate_acceptance_execution(tree)
    # 缺陷遗留评估报告：非占位即 present，占位记 pending-signature。
    residual = "acceptance_test/defect_residual.md"
    if tree.is_file(residual):
        text = tree.read_text(residual)
        status = "pending-signature" if is_placeholder_text(text) else "present"
        items["缺陷遗留评估报告"] = result(
            status, evidence=[residual],
            problems=["placeholder_or_empty"] if status == "pending-signature" else [],
            details={"path": residual},
        )
    else:
        items["缺陷遗留评估报告"] = result("missing", details={"path": residual})
    # 验收总结报告：必须由组员人工撰写并签署。
    items["验收总结报告（人工撰写）"] = evaluate_manual_doc(tree, "acceptance_test/acceptance_report.md")
    prompts = _count_files(tree, "acceptance_test/prompts", (".md",))
    items["验收测试提示词归档"] = result(
        "present" if prompts else ("directory-only" if tree.exists("acceptance_test/prompts") else "missing"),
        evidence=prompts[:3], details={"promptFiles": len(prompts)},
    )
    return items


# 扫描未合入分支时只看这些验收相关前置路径，避免遍历整棵 Git 树；查找结果按提交缓存。
BRANCH_SCAN_PREFIXES = (
    "system_test/functional",
    "system_test/functional_supplement",
    "system_test/security",
    "docs/evidence/security",
    "acceptance_test",
    "system_test/summary_report.md",
)
_GIT_TREE_CACHE = {}


# 取得并缓存某提交的 GitTree 对象；ref 可以是 {commit: ...} 字典或提交哈希。
def _branch_tree(repo, ref):
    key = (str(repo), ref["commit"] if isinstance(ref, dict) else str(ref))
    if key not in _GIT_TREE_CACHE:
        commit = ref["commit"] if isinstance(ref, dict) else str(ref)
        _GIT_TREE_CACHE[key] = GitTree(repo, commit)
    return _GIT_TREE_CACHE[key]


def _branch_entries(repo, ref, cache):
    # 一次 git ls-tree --name-only 列出该提交在 BRANCH_SCAN_PREFIXES 下直接存在的顶层名称，结果按提交缓存。
    """一次只读查询列出分支中少量验收相关目录/文件，避免逐项全树扫描。"""
    commit = ref["commit"]
    if commit not in cache:
        completed = _git(repo, ["ls-tree", "--name-only", commit, "--", *BRANCH_SCAN_PREFIXES])
        cache[commit] = {
            line.strip() for line in completed.stdout.decode("utf-8", "replace").splitlines()
            if line.strip()
        } if completed.returncode == 0 else set()
    return cache[commit]


# 只读发现未合入 HEAD 的本地与远程分支：排除 HEAD 自身、已合并提交（rev-list head）与重复提交。
def discovery_unmerged_refs(repo, head):
    if not repo or not head:
        return []
    merged_out = _git(repo, ["rev-list", head])
    if merged_out.returncode != 0:
        return []
    merged = set(merged_out.stdout.decode("ascii", "replace").split())
    completed = _git(repo, ["for-each-ref", "--format=%(refname)\t%(objectname)\t%(subject)",
                            "refs/heads", "refs/remotes/origin"])
    if completed.returncode != 0:
        return []
    refs = []
    seen_commits = set()
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        refname, commit, subject = parts
        if commit == head or commit in merged or commit in seen_commits:
            continue
        if not refname.startswith(("refs/heads/", "refs/remotes/origin/")):
            continue
        seen_commits.add(commit)
        short = refname.removeprefix("refs/remotes/origin/").removeprefix("refs/heads/")
        refs.append({"ref": short, "commit": commit, "subject": subject})
    return refs


# 安全地取得分支 GitTree；对象不可读时返回 None。
def _branch_tree_safe(repo, ref):
    try:
        return _branch_tree(repo, ref)
    except RuntimeError:
        return None


def _branch_only_lookup(tree, repo, refs, kind, path_cache):
    # 在未合入分支上复用本地评估函数查找交付物：kind 支持 functional / supplement / sonarqube / zap / manual-doc；
    # 命中 present 或 pending-signature 时返回该分支信息与评估结果。
    """在未合入分支中查找实际交付物；只读访问 Git 对象。"""
    if not repo or tree.__class__ is not LocalTree:
        return None
    functional_cache = {}
    for ref in refs:
        entries = _branch_entries(repo, ref, path_cache)
        if kind == "functional":
            if "system_test/functional" not in entries:
                continue
        elif kind == "supplement":
            if "system_test/functional_supplement" not in entries:
                continue
        elif kind in ("sonarqube", "zap"):
            if "system_test/security" not in entries and "docs/evidence/security" not in entries:
                continue
        else:
            if "acceptance_test" not in entries and "system_test/summary_report.md" not in entries:
                continue
        branch_tree = _branch_tree_safe(repo, ref)
        if branch_tree is None:
            continue
        if kind == "functional":
            if ref["commit"] not in functional_cache:
                functional_cache[ref["commit"]] = evaluate_functional(branch_tree)
            evaluated = functional_cache[ref["commit"]]
            if evaluated["status"] in ("present", "pending-signature"):
                return {**ref, "branchStatus": evaluated["status"],
                        "branchResult": evaluated}
        elif kind == "supplement":
            evaluated = evaluate_supplement(branch_tree)
            if evaluated["status"] in ("present", "pending-signature"):
                return {**ref, "branchStatus": evaluated["status"],
                        "branchResult": evaluated}
        elif kind in ("sonarqube", "zap"):
            report_rel = f"system_test/security/{'sonarqube-report.pdf' if kind == 'sonarqube' else 'zap-report.html'}"
            provenance = f"docs/evidence/security/{kind}/provenance.json"
            if not (branch_tree.is_file(report_rel) or branch_tree.is_file(provenance)):
                continue
            evaluated = evaluate_security(branch_tree, kind)
            if evaluated["status"] in ("present", "pending-signature"):
                return {**ref, "branchStatus": evaluated["status"],
                        "branchResult": evaluated}
        elif kind == "manual-doc":
            for rel in ("acceptance_test/acceptance_plan.md", "acceptance_test/acceptance_report.md",
                        "system_test/summary_report.md"):
                if branch_tree.is_file(rel):
                    evaluated = evaluate_manual_doc(branch_tree, rel)
                    if evaluated["status"] in ("present", "pending-signature"):
                        return {**ref, "path": rel, "branchStatus": evaluated["status"],
                                "branchResult": evaluated}
    return None


# 安全报告缺失时，查找未合入分支中 system_test/security 下的相关脚手架文件，作为提示信息。
def _related_scaffold_refs(repo, refs, path_prefixes, path_cache):
    if not repo or not refs:
        return []
    found = []
    wanted = [prefix for prefix in path_prefixes if prefix == "system_test/security"]
    for ref in refs:
        entries = _branch_entries(repo, ref, path_cache)
        if not any(prefix in entries for prefix in wanted):
            continue
        branch_tree = _branch_tree_safe(repo, ref)
        if branch_tree is None:
            continue
        matched = [p for prefix in path_prefixes for p in branch_tree.list_files(prefix)]
        if matched:
            found.append({**ref, "files": len(matched),
                          "sample": matched[:3]})
    return found


# 对本地状态为 missing/directory-only 的条目，如果未合入分支里确实存在对应交付物，
# 则改标为 unmerged-branch 并附带分支状态与证据；未合入不宣称完成。
def _apply_branch_only(items, repo, refs, tree, path_cache):
    if tree.__class__ is not LocalTree:
        return {}
    matched_refs = {}
    # matched_refs 汇总每个未合入分支命中了哪些盘点条目。

    def annotate_branch(item_name, lookup, branch_result_key=None):
        # 把单个条目标记为 unmerged-branch：保留本地原状态，补充分支名/提交/主题/分支内评估结果。
        if items[item_name]["status"] not in ("missing", "directory-only"):
            return
        found = lookup
        if not found:
            return
        branch_result = found.pop("branchResult", None)
        original = items[item_name]["status"]
        details = dict(items[item_name]["details"])
        details.update({
            "unmergedRef": found["ref"],
            "unmergedCommit": found["commit"],
            "unmergedSubject": found["subject"],
            "branchStatus": found.get("branchStatus"),
            "localStatus": original,
        })
        if branch_result:
            details["branchEvidence"] = branch_result.get("evidence", [])[:5]
            details["branchProblems"] = branch_result.get("problems", [])
        items[item_name] = result(
            "unmerged-branch",
            evidence=items[item_name].get("evidence") or [],
            problems=items[item_name].get("problems") or [],
            details=details,
        )
        matched_refs.setdefault(found["ref"], {
            "ref": found["ref"], "commit": found["commit"], "subject": found["subject"],
            "items": [],
        })["items"].append(item_name)

    functional_branch = _branch_only_lookup(tree, repo, refs, "functional", path_cache)
    for name in ("系统功能测试用例（含来源列）", "系统功能执行记录"):
        if functional_branch:
            annotate_branch(name, dict(functional_branch, branchResult=functional_branch["branchResult"]))
    supplement_branch = _branch_only_lookup(tree, repo, refs, "supplement", path_cache)
    if supplement_branch:
        annotate_branch("系统功能补充测试记录（functional_supplement）",
                        dict(supplement_branch, branchResult=supplement_branch["branchResult"]))
    for tool, name in (("sonarqube", "SonarQube 静态扫描报告"), ("zap", "OWASP ZAP 动态扫描报告")):
        branch = _branch_only_lookup(tree, repo, refs, tool, path_cache)
        if branch:
            annotate_branch(name, dict(branch, branchResult=branch["branchResult"]))
        elif items[name]["status"] in ("missing", "directory-only"):
            scaffold = _related_scaffold_refs(repo, refs, ["system_test/security"], path_cache)
            if scaffold:
                items[name]["details"]["relatedUnmergedScaffold"] = scaffold[:3]
    # 安全目录尚未合入时，记录相关台账分支但保持 missing/directory-only 判定。
    for name in ("验收方案（人工撰写）", "验收总结报告（人工撰写）", "系统测试总结报告（人工撰写）"):
        if items[name]["status"] not in ("missing", "directory-only"):
            continue
        branch = _branch_only_lookup(tree, repo, refs, "manual-doc", path_cache)
        if branch:
            details = dict(items[name]["details"])
            details.update({
                "unmergedRef": branch["ref"], "unmergedCommit": branch["commit"],
                "unmergedSubject": branch["subject"], "branchStatus": branch["branchStatus"],
                "unmergedPath": branch.get("path"),
            })
            items[name] = result("unmerged-branch", evidence=items[name].get("evidence") or [],
                                 problems=items[name].get("problems") or [], details=details)
            matched_refs.setdefault(branch["ref"], {
                "ref": branch["ref"], "commit": branch["commit"], "subject": branch["subject"],
                "items": [],
            })["items"].append(name)
    return matched_refs


# 9 项人工事项（AI 不代写、不代签，只能如实列出状态与原因）：
#   验收方案、验收总结报告、系统测试总结报告、验收用例核心断言人工复核、
#   系统功能测试来源标注与人工复核、集成测试人工复核签署、安全报告真实性与整改人工确认、
#   真实用户走查（A11-6）、验收准确率/召回率门槛确认（MET-01）。
def _manual_items(items, functional, supplement, integration_info, tree, refs):
    def status_of(name):
        # 读取指定交付物条目的当前状态。
        return items[name]["status"]

    # 第 1～3 项：必须人工撰写的验收方案、验收总结报告、系统测试总结报告。
    manual = []
    plan = status_of("验收方案（人工撰写）")
    manual.append({
        "id": "acceptance_plan", "item": "验收方案（人工撰写）", "status": plan,
        "detail": "acceptance_test/acceptance_plan.md 必须由组员人工撰写并签署，AI 不代写。",
    })
    report = status_of("验收总结报告（人工撰写）")
    manual.append({
        "id": "acceptance_report", "item": "验收总结报告（人工撰写）", "status": report,
        "detail": "acceptance_test/acceptance_report.md 必须由组员人工撰写并给出明确验收结论。",
    })
    summary = status_of("系统测试总结报告（人工撰写）")
    manual.append({
        "id": "system_test_summary", "item": "系统测试总结报告（人工撰写）", "status": summary,
        "detail": items["系统测试总结报告（人工撰写）"]["details"].get(
            "note", "system_test/summary_report.md 必须由组员人工撰写。"),
    })
    # 第 4～5 项：验收用例核心断言人工复核、系统功能测试来源标注与人工复核。
    cases = status_of("验收用例（含来源列）")
    manual.append({
        "id": "acceptance_core_assertions", "item": "验收用例核心断言人工复核", "status": cases,
        "detail": "验收用例为 [AI生成]，核心断言需按 AI-R4 由组员逐条复核签字。",
    })
    functional_status = status_of("系统功能测试用例（含来源列）")
    branch_note = ""
    if functional_status == "unmerged-branch":
        ref = items["系统功能测试用例（含来源列）"]["details"].get("unmergedRef")
        branch_note = f" 仅存在于未合入分支 {ref}，未合入不宣称完成。"
    manual.append({
        "id": "functional_source_review", "item": "系统功能测试来源标注与人工复核",
        "status": functional_status,
        "detail": "功能测试用例需含“来源”列并经人工审核。"
                  + (f" 检查问题：{items['系统功能测试用例（含来源列）']['problems']}。"
                     if items["系统功能测试用例（含来源列）"]["problems"] else "")
                  + branch_note,
    })
    # 第 6 项：集成测试人工复核——未完成记 pending-signature，报告绑定旧契约记 historical。
    if integration_info and not integration_info.get("unreadable"):
        if not integration_info.get("humanReviewComplete"):
            int_status = "pending-signature"
            detail = f"集成报告 humanReviewComplete=false，缺 {integration_info.get('humanReviewProblems')} 项人工复核签署。"
        elif items["接口测试报告"]["status"] == "historical":
            int_status = "historical"
            detail = ("现有集成报告绑定旧契约/旧操作数（"
                      f"{integration_info.get('operationCount')} 操作，当前 {items['接口测试报告']['details'].get('currentCuratedOperations')}），"
                      "历史签署记录不能代表当前版本。")
        else:
            int_status = "present"
            detail = "集成报告与当前契约一致且人工复核完成。"
    else:
        int_status = "missing"
        detail = "缺少集成测试报告，无法核对人工复核状态。"
    manual.append({
        "id": "integration_human_review", "item": "集成测试人工复核签署",
        "status": int_status, "detail": detail,
    })
    # 第 7 项：安全报告真实性与整改确认——即使离线核验通过，仍需人工确认真实扫描与整改判定，
    # 因此两项均为 present 时仍记 pending-signature。
    sonar = status_of("SonarQube 静态扫描报告")
    zap = status_of("OWASP ZAP 动态扫描报告")
    if sonar == "present" and zap == "present":
        sec_status = "pending-signature"
        sec_detail = "报告结构与来源绑定通过，仍需组员人工确认报告确由真实扫描生成并完成中高危整改/例外判定。"
    elif sonar == "unmerged-branch" or zap == "unmerged-branch":
        sec_status = "unmerged-branch"
        sec_detail = "安全报告仅存在于未合入分支，未合入不宣称完成。"
    elif "pending-signature" in (sonar, zap):
        sec_status = "pending-signature"
        sec_detail = "安全材料存在但未通过离线核验（unverified），需补齐报告、provenance、章节与截图或由人工确认。"
    elif sonar == "directory-only" or zap == "directory-only":
        sec_status = "directory-only"
        sec_detail = "仅有安全目录/台账脚手架或占位文件，真实扫描报告缺失。"
    else:
        sec_status = "missing"
        sec_detail = "SonarQube 与 OWASP ZAP 真实报告缺失；空整改台账不代表没有问题。"
    manual.append({
        "id": "security_authenticity_review", "item": "安全报告真实性与整改人工确认",
        "status": sec_status, "detail": sec_detail,
    })
    # 第 8 项：真实用户走查（A11-6）——在 docs/evidence 下查找含 walkthrough/走查/a11-6 的文件。
    walkthrough_files = [p for p in tree.list_files("docs/evidence")
                         if re.search(r"walkthrough|走查|a11-6", p, re.IGNORECASE)]
    walkthrough_status = "present" if walkthrough_files else "pending-signature"
    manual.append({
        "id": "real_user_walkthrough", "item": "真实用户走查（A11-6）", "status": walkthrough_status,
        "detail": ("已发现走查证据文件。" if walkthrough_files else
                   "需邀请未参与开发的同学按 AC-F-01～AC-F-07 实际走查并记录人数、耗时与卡点；AI 不能代替。"),
    })
    # 第 9 项：MET-01 准确率/召回率门槛确认——正式 PRD 未定义 accuracy 门槛，需组员人工确认；
    # 缺陷遗留报告中出现 MET-01 且仍标“待组员/待确认/未签字”时记 pending-signature。
    residual_text = tree.read_text("acceptance_test/defect_residual.md") \
        if tree.is_file("acceptance_test/defect_residual.md") else ""
    threshold_pending = "MET-01" in residual_text and bool(re.search(r"待组员|待确认|未签字", residual_text))
    manual.append({
        "id": "accuracy_threshold_decision", "item": "验收准确率/召回率门槛确认（MET-01）",
        "status": "pending-signature" if threshold_pending else "missing",
        "detail": "正式 PRD 未定义 accuracy 门槛，需组员确认判据并写入人工验收方案；AI 不能代定。",
    })
    return manual


# 汇总报告：依次评估单元测试、集成测试、系统测试、验收测试四类共 26 项交付物，
# 叠加未合入分支查找与证据绑定校验，按 meta 声明顺序输出并统计六类状态数量；
# 生成 9 项人工事项，并计算 DOC-004 门禁（26 项全 present 且 9 项人工事项全 present）。
def build_report(tree, repo=None, head=None, include_branch_detection=True):
    unit = _evaluate_unit(tree)
    integration, integration_info = _evaluate_integration(tree)
    system, functional, supplement = _evaluate_system(tree)
    acceptance = _evaluate_acceptance(tree)
    all_items = {}
    all_items.update(unit)
    all_items.update(integration)
    all_items.update(system)
    all_items.update(acceptance)
    # meta 是 26 项交付物的固定元数据：测试类别、角色（A/B/C/D）与期望路径，同时决定输出顺序。
    meta = {
        "后端单元测试代码": ("单元测试", "A/B/C", ["backend/tests"]),
        "前端单元测试代码": ("单元测试", "C", ["frontend/src"]),
        "覆盖率报告": ("单元测试", "C", [
            "docs/test-delivery/sprint2-unit-test/generated/backend-coverage.pdf",
            "docs/test-delivery/sprint2-unit-test/generated/frontend-coverage.pdf"]),
        "单元测试说明与来源统计": ("单元测试", "C", ["docs/test-delivery/sprint2-unit-test/README.md"]),
        "单元测试提示词归档": ("单元测试", "C", ["docs/test-delivery/sprint2-unit-test/prompts"]),
        "接口测试用例集/脚本": ("集成测试", "B/C", [
            "integration_test/cases/api-cases.json",
            "backend/tests/test_integration_delivery.py",
            "backend/scripts/integration_delivery.py"]),
        "接口测试报告": ("集成测试", "B/C", ["integration_test/evidence/report.json"]),
        "前后端联调截图/网络记录": ("集成测试", "C", [
            "docs/evidence/deliver-ide-handoff-and-integration-tests"]),
        "集成测试提示词归档": ("集成测试", "C", ["integration_test/provenance/prompts"]),
        "系统测试计划（人工撰写）": ("系统测试", "C", ["docs/测试计划.md"]),
        "系统功能测试用例（含来源列）": ("系统测试", "C", [
            "system_test/functional/功能测试用例.xlsx",
            "system_test/functional/功能测试报告.md",
            "system_test/functional/test_cases.md"]),
        "系统功能执行记录": ("系统测试", "C", [
            "system_test/functional/results/results.json",
            "system_test/functional/evidence/screenshots"]),
        "系统功能补充测试记录（functional_supplement）": ("系统测试", "C", [
            "system_test/functional_supplement"]),
        "Bug 清单（含来源列）": ("系统测试", "C", ["docs/缺陷记录.md", "system_test/bug_list.md"]),
        "服务端性能测试报告": ("系统测试", "C", [
            "system_test/performance/reports/服务端性能测试报告.pdf"]),
        "前端性能测试报告": ("系统测试", "C", [
            "system_test/performance/reports/前端性能测试报告.pdf"]),
        "SonarQube 静态扫描报告": ("系统测试", "B/C", [
            "system_test/security/sonarqube-report.pdf",
            "docs/evidence/security/sonarqube"]),
        "OWASP ZAP 动态扫描报告": ("系统测试", "B/C", [
            "system_test/security/zap-report.html",
            "docs/evidence/security/zap"]),
        "系统测试总结报告（人工撰写）": ("系统测试", "C", [
            "system_test/summary_report.md"]),
        "系统测试提示词归档": ("系统测试", "C", ["system_test/prompts"]),
        "验收方案（人工撰写）": ("验收测试", "C/D", ["acceptance_test/acceptance_plan.md"]),
        "验收用例（含来源列）": ("验收测试", "C", ["acceptance_test/acceptance_cases.md"]),
        "验收执行记录": ("验收测试", "C", [
            "docs/evidence/acceptance-test-*", "acceptance_test/execution_records"]),
        "缺陷遗留评估报告": ("验收测试", "C", ["acceptance_test/defect_residual.md"]),
        "验收总结报告（人工撰写）": ("验收测试", "C/D", ["acceptance_test/acceptance_report.md"]),
        "验收测试提示词归档": ("验收测试", "C", ["acceptance_test/prompts"]),
    }

    # 发现未合入分支并尝试把本地缺失条目归因到未合入分支（仅本地工作区、只读）。
    refs = discovery_unmerged_refs(repo, head) if include_branch_detection and repo and head else []
    branch_matches = _apply_branch_only(all_items, repo, refs, tree, {}) if refs else {}

    # 逐项应用证据绑定校验，生成输出行（present/status/evidence/problems/details）。
    rows = []
    for item_name, payload in all_items.items():
        item_type, role, expected = meta[item_name]
        apply_binding(payload, repo, head)
        rows.append({
            "type": item_type,
            "item": item_name,
            "role": role,
            "expected": expected,
            "present": payload.get("evidence") or [],
            "status": payload["status"],
            "evidence": payload.get("evidence") or [],
            "problems": payload.get("problems") or [],
            "details": payload.get("details") or {},
        })
    # 保持固定声明顺序并按原始元数据顺序输出，便于人工比对。
    order = list(meta)
    rows.sort(key=lambda row: order.index(row["item"]))
    # 按测试类别与状态汇总计数。
    summary = {}
    status_counts = {}
    for row in rows:
        bucket = summary.setdefault(row["type"], {
            "total": 0, "present": 0, "notPresent": 0, "byStatus": {},
        })
        bucket["total"] += 1
        bucket["byStatus"][row["status"]] = bucket["byStatus"].get(row["status"], 0) + 1
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
        if row["status"] == "present":
            bucket["present"] += 1
        else:
            bucket["notPresent"] += 1
    # 所有非 present 条目（待签/历史/未合入/占位/缺失）都保留在报告中，供人工查看缺口。
    not_present = [row for row in rows if row["status"] != "present"]
    # 生成 9 项人工事项及状态统计。
    manual_items = _manual_items(all_items, functional, supplement, integration_info, tree, refs)
    # 统一人工项状态字段（未合入分支的人工项也显式保留）。
    manual_summary = {}
    for entry in manual_items:
        manual_summary[entry["status"]] = manual_summary.get(entry["status"], 0) + 1
    # DOC-004 门禁：26 项交付物没有非 present 条目，且 9 项人工事项全部 present。
    gate_passed = not not_present and all(entry["status"] == "present" for entry in manual_items)
    report = {
        "format": "acceptance-deliverables-inventory-v2",
        "headCommit": head,
        "summary": summary,
        "statusCounts": status_counts,
        "gate": {
            "id": "DOC-004",
            "passed": gate_passed,
            "deliverablesPresent": sum(1 for row in rows if row["status"] == "present"),
            "deliverablesTotal": len(rows),
            "notPresent": len(not_present),
            "manualComplete": all(entry["status"] == "present" for entry in manual_items),
        },
        "manualItems": manual_items,
        "manualSummary": manual_summary,
        "unmergedBranches": list(branch_matches.values()),
        "unmergedRefCount": len(refs),
        "notPresent": not_present,
        "items": rows,
    }
    return report


# 命令行入口：以仓库根（或 --root）构造 LocalTree，若存在 .git 则只读检测未合入分支，
# 写出完整报告并打印摘要。
def main():
    parser = argparse.ArgumentParser(description="四类测试交付物盘点")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    root = args.root.resolve()
    tree = LocalTree(root)
    repo = root if (root / ".git").exists() else None
    head = current_head(repo) if repo else None
    # 只有仓库根目录含 .git 时才启用 Git 只读检测（绑定校验与未合入分支发现）。
    report = build_report(tree, repo=repo, head=head)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "format": report["format"],
        "headCommit": report["headCommit"],
        "statusCounts": report["statusCounts"],
        "gate": report["gate"],
        "manualSummary": report["manualSummary"],
        "summary": report["summary"],
        "notPresent": [
            {"item": row["item"], "status": row["status"], "problems": row["problems"]}
            for row in report["notPresent"]
        ],
        "unmergedBranches": report["unmergedBranches"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
