# 文件导读：package_evidence.py —— 验收证据脱敏打包与核验摘要生成
# 用途：把 acceptance_test/execution_records 里的结论性证据（截图、下载导出、用例 JSON、
#       指标复算、文档门禁结果、多版本 DOC 对照）复制到 docs/evidence/acceptance-test-<日期>/；
#       文本文件复制时脱敏（仓库路径、运行时缓存路径、用户目录、盘符绝对路径）；
#       再由实际执行结果推导 verification.json（每条 AC-F/D/U/DOC/M 用例是通过、未执行还是不通过）、
#       README.md 与 SHA-256 清单 MANIFEST.sha256。
#       不复制 Playwright trace、服务日志、临时 SQLite 与模型权重；未执行的用例不会写成通过。
# 对应验收项：AC-F-01～AC-F-10、AC-D-01～AC-D-04、AC-U-01～AC-U-05、AC-M-01、
#       AC-DOC-01～AC-DOC-04 的证据归档与核验汇总。
# 依赖：仅 Python 标准库。
# 运行方式（仓库根目录，先执行 run_acceptance.mjs 产生执行记录）：
#   backend/.venv/Scripts/python.exe acceptance_test/scripts/package_evidence.py
"""把验收执行记录脱敏复制到 docs/evidence，并生成 SHA-256 清单与核验摘要。

只复制可复核的结论性证据：截图、导出文件、用例 JSON、指标复算、文档门禁结果与
多版本对照。不复制 Playwright trace、后端日志、临时数据库或模型权重；复制时去掉
本机绝对路径。核验摘要从实际执行结果推导，不把未执行的用例写成通过。
"""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "acceptance_test/execution_records"
TARGET = ROOT / "docs/evidence/acceptance-test-20261217"
# 打包范围：INCLUDE 中的执行记录子目录会被复制；FILES 是额外的顶层汇总 JSON；
# BROWSER_CASES 列出 20 条浏览器/指标验收用例及各自期望存在的证据文件。
INCLUDE = (
    "screenshots",
    "downloads",
    "functional",
    "data",
    "ui",
    "metrics",
    "docs",
)
FILES = ("playwright-results.json", "run-summary.json")
BROWSER_CASES = (
    ("AC-F-01", "功能", "登录、注册与错误密码恢复", ["functional/login.json"]),
    ("AC-F-02", "功能", "数据导入与无效表头恢复", ["functional/import-dataset.json"]),
    ("AC-F-03", "功能", "选择真实兼容模型执行批量预测", ["functional/prediction-batch.json"]),
    ("AC-F-04", "功能", "单条与批量同分", ["functional/single-prediction.json"]),
    ("AC-F-05", "功能", "刷新与历史重开", ["functional/reopen.json"]),
    ("AC-F-06", "功能", "导出 CSV 对账", ["functional/export.json"]),
    ("AC-F-07", "功能", "无标签 CSV 与缺字段恢复", ["functional/unlabeled.json"]),
    ("AC-F-08", "功能", "非默认模型身份不被替换", ["functional/model-identity.json"]),
    ("AC-F-09", "功能", "项目登记与分支分析", ["functional/project-analysis.json"]),
    ("AC-F-10", "功能", "用户训练与模型登记", ["functional/training-registration.json"]),
    ("AC-D-01", "数据", "上传数据行数、标签与哈希对账", ["data/upload-reconciliation.json"]),
    ("AC-D-02", "数据", "界面、API 与导出逐条一致", ["data/consistency.json"]),
    ("AC-D-03", "数据", "冻结测试分区与评估计数", ["data/frozen-partition.json", "metrics/api-evaluation.json"]),
    ("AC-D-04", "数据", "账户数据隔离", ["data/cross-account.json"]),
    ("AC-U-01", "界面", "桌面页面完整性", ["ui/desktop-pages.json"]),
    ("AC-U-02", "界面", "窄屏可用性", ["ui/narrow-pages.json"]),
    ("AC-U-03", "界面", "空状态与失败恢复", ["ui/failure-recovery.json"]),
    ("AC-U-04", "界面", "键盘可达性", ["ui/keyboard.json"]),
    ("AC-U-05", "界面", "文档中心与上下文帮助", ["ui/docs.json"]),
    ("AC-M-01", "指标复算", "冻结测试分区独立复算", ["metrics/recomputation.json"]),
)


def sanitize(text):
# 文本脱敏：先替换已知的仓库路径与用户目录，再用正则兜底替换运行时缓存目录和任意盘符绝对路径。
    root = str(ROOT)
    replacements = (
        (root, "<repo>"),
        (root.replace("\\", "/"), "<repo>"),
        (root.replace("\\", "\\\\"), "<repo>"),
        ("C:\\Users\\荀浩", "<home>"),
        ("C:/Users/荀浩", "<home>"),
        ("C:\\\\Users\\\\荀浩", "<home>"),
        ("D:\\code\\jit-defect-prediction", "<repo>"),
        ("D:/code/jit-defect-prediction", "<repo>"),
    )
    # 逐条替换已登记的绝对路径前缀为占位符。
    for source, target in replacements:
        text = text.replace(source, target)
    text = re.sub(r"<repo>(?:[\\/]{1,2})backend(?:[\\/]{1,2})\.cache(?:[\\/]{1,2})[^\"'\s]+",
                  "<runtime>", text)
    text = re.sub(r"(?:[A-Za-z]:[\\/]{1,2}|/)(?:Users|home)[\\/]{1,2}[^\"'\s]+", "<home>", text)
    text = re.sub(r"[A-Za-z]:[\\/]{1,2}[^\"'\s]+", "<abs-path>", text)
    return text


def evidence_date(target):
# 从目标目录名 acceptance-test-YYYYMMDD 推出日期（YYYY-MM-DD）；不符合格式返回 None。
    name = target.name
    if name.startswith("acceptance-test-") and len(name) >= len("acceptance-test-YYYYMMDD"):
        compact = name.removeprefix("acceptance-test-")
        if re.fullmatch(r"\d{8}", compact):
            return f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"
    return None


def digest(path):
    """按 LF 字节计算文本证据摘要，避免检出换行差异改变冻结清单。"""
    # 不含 NUL 字节视为文本，先把 CRLF 归一为 LF 再求 SHA-256，保证不同检出环境的摘要一致。
    data = path.read_bytes()
    if b"\x00" not in data[:4096]:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def playwright_case_statuses(path):
# 解析 Playwright 的 JSON 报告，按用例标题里的 AC-XXX-NN 编号汇总状态：
# 全部 test 状态为 expected 记“通过”，有 skipped 记“未执行”，其余记“不通过”。
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    statuses = {}
    # 深度遍历 suites/specs：spec 标题以 AC-大写-数字 开头才纳入统计。

    def walk(suites):
        for suite in suites or []:
            for spec in suite.get("specs") or []:
                title = spec.get("title") or ""
                match = re.match(r"(AC-[A-Z]+-\d+)", title)
                if not match:
                    continue
                statuses_list = [
                    test.get("status")
                    for test in spec.get("tests") or []
                ]
                # 一条 spec 可能对应多个 project 的 test，全部 status 为 expected 且 spec.ok 才算通过。
                ok = bool(spec.get("ok"))
                if ok and all(status == "expected" for status in statuses_list):
                    statuses[match.group(1)] = "通过"
                elif any(status == "skipped" for status in statuses_list):
                    statuses[match.group(1)] = "未执行"
                else:
                    statuses[match.group(1)] = "不通过"
            walk(suite.get("suites"))

    walk(payload.get("suites"))
    return statuses


def metrics_case_result(target):
# AC-M-01 判定：复算分数与参考预测最大差、6 项指标最大差都不超过 1e-12，
# 且 API 评估与复算的混淆矩阵/正负样本计数一致、accuracy 一致。
    path = target / "metrics/recomputation.json"
    if not path.is_file():
        return "未执行", {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return "不通过", {"error": "recomputation_unreadable"}
    comparison = payload.get("comparison") or {}
    api_evaluation = payload.get("apiEvaluation") or {}
    reference_diff = comparison.get("referencePredictionMaxAbsDiff")
    metric_diff = comparison.get("metricMaxAbsDiff")
    detail = {
        "referencePredictionMaxAbsDiff": reference_diff,
        "metricMaxAbsDiff": metric_diff,
        "apiMatchesRecomputation": api_evaluation.get("matchesRecomputation"),
        "apiAccuracyMatches": api_evaluation.get("accuracyMatches"),
    }
    # 任何一项超差、字段缺失或类型不对都判不通过；recomputation.json 不存在则判未执行。
    passed = (
        isinstance(reference_diff, (int, float)) and abs(reference_diff) <= 1e-12
        and isinstance(metric_diff, (int, float)) and abs(metric_diff) <= 1e-12
        and api_evaluation.get("matchesRecomputation") is True
        and api_evaluation.get("accuracyMatches") is True
    )
    return "通过" if passed else "不通过", detail


def write_verification(target, copied):
# 生成 verification.json：
# 1. 把 20 条归档用例（10 条 AC-F、4 条 AC-D、5 条 AC-U、1 条 AC-M）的 Playwright/复算状态
#    与证据文件是否齐全合并为 通过 / 未执行 / 不通过；
# 2. 汇总 4 条文档门禁 AC-DOC-01～AC-DOC-04 的结果；
# 3. 统计总数，附上 DOC 门禁多版本对照摘要与“待人工复核”声明。
    docs_commands = json.loads((target / "docs/docs-commands.json").read_text(encoding="utf-8"))
    openapi = json.loads((target / "docs/openapi-paths.json").read_text(encoding="utf-8"))
    links = json.loads((target / "docs/docs-links.json").read_text(encoding="utf-8"))
    inventory = json.loads((target / "docs/deliverables-inventory.json").read_text(encoding="utf-8"))
    run_summary = json.loads((target / "run-summary.json").read_text(encoding="utf-8"))
    comparison_path = target / "docs/doc-gates-by-version.json"
    comparison = (json.loads(comparison_path.read_text(encoding="utf-8"))
                  if comparison_path.is_file() else None)
    playwright = playwright_case_statuses(target / "playwright-results.json")
    checks = []
    # 逐条判断：证据文件缺失记入 missingEvidence；AC-M-01 看指标复算结果，其余看 Playwright 状态。
    for case_id, category, name, evidence in BROWSER_CASES:
        missing = [item for item in evidence if not (target / item).is_file()]
        if case_id == "AC-M-01":
            metrics_status, metrics_detail = metrics_case_result(target)
            passed = metrics_status == "通过" and not missing
            checks.append({
                "id": case_id,
                "category": category,
                "name": name,
                "result": "通过" if passed else ("未执行" if metrics_status == "未执行" else "不通过"),
                "metricsStatus": metrics_status,
                "metricsCheck": metrics_detail,
                "evidence": evidence,
                "missingEvidence": missing,
            })
            continue
        status = playwright.get(case_id, "未执行")
        passed = status == "通过" and not missing
        checks.append({
            "id": case_id,
            "category": category,
            "name": name,
            "result": "通过" if passed else ("未执行" if status == "未执行" else "不通过"),
            "playwrightStatus": status,
            "evidence": evidence,
            "missingEvidence": missing,
        })
    # 文档门禁四项直接取各检查结果 JSON 的通过标记，并保留失败子项、退出码与输出摘要。
    doc_checks = [
        {
            "id": "AC-DOC-01", "category": "文档", "name": "部署说明可执行",
            "result": "通过" if docs_commands.get("passed") else "不通过",
            "evidence": ["docs/docs-commands.json"],
            "failedChecks": [item["id"] for item in docs_commands.get("checks", [])
                             if not item.get("passed")],
            "subchecks": {item["id"]: bool(item.get("passed")) for item in docs_commands.get("checks", [])},
            "actualVersion": next((item.get("actual") for item in docs_commands.get("checks", [])
                                   if item["id"] == "AC-DOC-01-e"), None),
            "declared": next((item.get("declared") for item in docs_commands.get("checks", [])
                              if item["id"] == "AC-DOC-01-e"), None),
        },
        {
            "id": "AC-DOC-02", "category": "文档", "name": "OpenAPI 与真实路由一致",
            "result": "通过" if openapi.get("exitCode") == 0 else "不通过",
            "evidence": ["docs/openapi-paths.json"],
            "exitCode": openapi.get("exitCode"),
            "output": (openapi.get("stdout") or "").strip()[:500],
        },
        {
            "id": "AC-DOC-03", "category": "文档", "name": "文档链接可解析",
            "result": "通过" if links.get("exitCode") == 0 else "不通过",
            "evidence": ["docs/docs-links.json"],
            "exitCode": links.get("exitCode"),
            "output": (links.get("stdout") or "").strip()[:500],
        },
        {
            "id": "AC-DOC-04", "category": "文档", "name": "四类测试交付物齐备",
            "result": "通过" if inventory.get("gate", {}).get("passed") else "不通过",
            "evidence": ["docs/deliverables-inventory.json"],
            "gate": inventory.get("gate"),
            "statusCounts": inventory.get("statusCounts"),
            "manualSummary": inventory.get("manualSummary"),
            "notPresent": [
                {"item": row["item"], "status": row["status"], "problems": row["problems"]}
                for row in inventory.get("notPresent", [])
            ],
            "unmergedBranches": inventory.get("unmergedBranches", []),
        },
    ]
    checks.extend(doc_checks)
    # 汇总统计全部 24 条（20 条浏览器/指标用例 + 4 条文档门禁）的结果数量。
    summary = {
        "total": len(checks),
        "passed": sum(1 for item in checks if item["result"] == "通过"),
        "failed": sum(1 for item in checks if item["result"] == "不通过"),
        "notExecuted": sum(1 for item in checks if item["result"] == "未执行"),
    }
    # 如有 DOC 门禁多版本对照，提取每个版本的合并状态与四项结论摘要。
    version_summary = None
    if comparison:
        version_summary = [
            {
                "label": item["label"],
                "commit": item["commit"],
                "unmerged": item["unmerged"],
                "mergedIntoHead": item["mergedIntoHead"],
                "claimComplete": item["claimComplete"],
                "summary": item["summary"],
            }
            for item in comparison.get("targets", [])
        ]
    # 写出机器可读的核验摘要；humanReview 固定声明人工审核尚未完成，由组员逐条签字。
    (target / "verification.json").write_text(json.dumps({
        "kind": "acceptance-verification",
        "candidateCommit": run_summary.get("candidateCommit"),
        "candidateBranch": run_summary.get("candidateBranch"),
        "generatedAt": evidence_date(target) or (run_summary.get("generatedAt") or "")[:10],
        "summary": summary,
        "checks": checks,
        "docGateVersionComparison": version_summary,
        "humanReview": "待组员逐条审核；核心断言需按 AI-R4 复核；验收方案与结论必须人工撰写，AI 不代写、不代签",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    copied.append("verification.json")
    return run_summary, inventory, comparison


def main():
# 主流程：重建目标证据目录 → 复制并脱敏文本证据 → 生成 verification.json →
# 写说明 README 与 SHA-256 清单 → 打印打包统计。
    parser = argparse.ArgumentParser(description="打包脱敏验收证据")
    parser.add_argument("--target", type=Path, default=TARGET)
    args = parser.parse_args()
    target = args.target.resolve()
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    # 目标目录每次整体重建，避免残留上次打包的旧文件。
    copied = []
    # 复制执行记录子目录：json/log/md/csv/txt 先脱敏再写，其余（截图、下载文件等）原样复制。
    for directory in INCLUDE:
        source = SOURCE / directory
        if not source.is_dir():
            continue
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(SOURCE)
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix.lower() in (".json", ".log", ".md", ".csv", ".txt"):
                text = sanitize(path.read_text(encoding="utf-8", errors="replace"))
                destination.write_text(text, encoding="utf-8")
            else:
                shutil.copy2(path, destination)
            copied.append(relative.as_posix())
    # 复制顶层汇总文件 playwright-results.json 与 run-summary.json（同样脱敏）。
    for name in FILES:
        source = SOURCE / name
        if source.is_file():
            destination = target / name
            destination.write_text(sanitize(source.read_text(encoding="utf-8", errors="replace")),
                                   encoding="utf-8")
            copied.append(name)

    # 生成 verification.json，并把文件名追加到已复制清单。
    run_summary, inventory, comparison = write_verification(target, copied)

    # 读取 run-summary 生成 README 文案与打包摘要。
    commit = run_summary.get("candidateCommit") or ""
    branch = run_summary.get("candidateBranch") or ""
    generated = evidence_date(target) or (run_summary.get("generatedAt") or "")[:10]
    version_lines = []
    if comparison:
        for item in comparison.get("targets", []):
            version_lines.append(
                f"- `{item['label']}`：`{item['commit']}`"
                f"{'（未合入，只读对照，不宣称完成）' if item['unmerged'] else ''}；"
                + "、".join(f"{key} {value}" for key, value in item["summary"].items())
            )
    # 打包摘要：文件数、总字节数、已脱敏项与明确不复制的内容。
    summary = {
        "format": "acceptance-evidence-package-v1",
        "candidateCommit": commit,
        "candidateBranch": branch,
        "files": len(copied),
        "bytes": sum((target / name).stat().st_size for name in copied),
        "desensitized": ["absolute repository path", "runtime cache path", "user home path"],
        "notCopied": ["Playwright traces", "backend/frontend logs", "runtime SQLite", "model weights"],
        "docGateStatusCounts": inventory.get("statusCounts"),
        "docGateManualSummary": inventory.get("manualSummary"),
    }
    # 生成供人工阅读的证据包说明 README（候选版本、复现入口、说明与门禁对照）。
    readme_lines = [
        f"# 验收测试证据包（{generated}）",
        "",
        f"候选版本：`{branch}` @ `{commit}`。",
        "",
        "本目录由 `acceptance_test/scripts/package_evidence.py` 从 "
        "`acceptance_test/execution_records/` 脱敏复制生成。截图与导出文件为本次隔离环境真实运行产物；"
        "JSON 为界面实际请求/响应、独立复算结果或只读文档门禁结果。未复制 Playwright trace、"
        "服务日志、临时 SQLite 和模型权重；本机绝对路径已替换。",
        "",
        "复现入口：",
        "",
        "```bash",
        "node acceptance_test/scripts/run_acceptance.mjs",
        "```",
        "",
        "说明：",
        "",
        "- 浏览器验收从生产构建 `vite preview` 与隔离 FastAPI 读取真实数据；",
        "- 模型来自仓库跟踪的内置模型包，不写入默认开发库或模型产物；",
        "- 交付物盘点区分真实证据、待签、历史记录、未合入分支、占位目录与缺失项；",
        "- 验收方案、验收总结与核心断言签字必须由组员人工完成，本证据包不代写、不代签。",
        "",
        "## 文档门禁版本对照（DOC-004 等）",
        "",
        *version_lines,
        "",
        "用例台账见 `acceptance_test/acceptance_cases.md`，需求追踪见 "
        "`acceptance_test/requirements_traceability.md`，遗留缺陷见 "
        "`acceptance_test/defect_residual.md`。",
        "",
        "SHA-256 清单见 `MANIFEST.sha256`，机器核验摘要见 `verification.json`。",
        "",
    ]
    (target / "README.md").write_text("\n".join(readme_lines), encoding="utf-8")
    copied.append("README.md")
    # 把 README 追加到清单后，统一计算全部已复制文件的 SHA-256，写成两空格分隔的 MANIFEST.sha256 冻结清单。
    manifest = {relative: digest(target / relative) for relative in sorted(copied)}
    (target / "MANIFEST.sha256").write_text(
        "".join(f"{value}  {name}\n" for name, value in manifest.items()), encoding="ascii")
    # 打印打包摘要（target 使用相对仓库的路径，不输出本机绝对路径）。
    print(json.dumps({"target": str(target.relative_to(ROOT)), **summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
