# 文件导读：compare_doc_gates.py —— DOC-001～004 文档门禁多版本只读对照
# 用途：对当前工作区与指定 Git 提交（默认 #158 abd22927、#161 c8d57841，若对象存在）
#       分别计算四项文档门禁：
#   DOC-001 README 迁移版本声明与代码一致、部署命令可执行（可叠加实跑结果）
#   DOC-002 OpenAPI 与真实路由一致（对分支用仓库跟踪的生成契约快照静态核对）
#   DOC-003 文档链接可解析（与 backend/scripts/check_docs_links.py 同一解析规则）
#   DOC-004 四类测试交付物齐备（复用 inventory_deliverables.py 的分类规则）
#       未合入当前 HEAD 的提交标记 unmerged=true、claimComplete=false，只读对照、不宣称完成。
# 对应验收项：AC-DOC-01～AC-DOC-04 的跨版本对照，由 run_acceptance.mjs 在门禁检查后调用。
# 依赖：Python 标准库 + 同目录 deliverable_checks.py / inventory_deliverables.py；需要只读 git 命令。
# 运行方式（仓库根目录）：
#   backend/.venv/Scripts/python.exe acceptance_test/scripts/compare_doc_gates.py \
#       --repo . --output acceptance_test/execution_records/docs/doc-gates-by-version.json \
#       --docs-commands acceptance_test/execution_records/docs/docs-commands.json \
#       --openapi-paths acceptance_test/execution_records/docs/openapi-paths.json \
#       --docs-links acceptance_test/execution_records/docs/docs-links.json
"""只读对照当前工作区与未合入分支的 DOC-001～004 文档门禁结果。

* 当前工作区：可结合本次实际执行输出（docs-commands / openapi-paths / docs-links /
  交付物盘点）；默认仍按同一规则直接检查当前树。
* 其他提交：用 GitTree 只读访问对象，不切换工作区、不修改任何分支；不启动服务，
  DOC-001 为静态版本与脚本核对，DOC-002 以仓库跟踪的生成契约快照核对人工契约与
  已知缺口清单，DOC-003 使用与 check_docs_links.py 相同的链接解析规则。
未合入的目标在输出中明确标记 unmerged 与 claimComplete=false，不宣称完成。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from deliverable_checks import (
    GitTree,
    LocalTree,
    check_markdown_links,
    check_openapi_snapshot,
    detect_version,
)
from inventory_deliverables import build_report
# 复用交付物盘点的 build_report 实现 DOC-004，保证两处分类规则一致。

# 默认对照的两个历史提交：PR #158 与 #161 对应的提交短哈希；对象不存在时记入 unavailable 而不是报错。
DEFAULT_TARGETS = (
    ("#158 abd22927", "abd22927"),
    ("#161 c8d57841", "c8d57841"),
)


def _git(repo, args):
# 执行只读 git 命令（不切换分支、不改工作区），返回 CompletedProcess 供调用方检查 returncode。
    return subprocess.run(["git", *args], check=False, cwd=str(repo), capture_output=True, timeout=120)


def resolve_commit(repo, ref):
# 把任意 ref 解析成完整提交哈希；解析失败返回 None。
    completed = _git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("ascii").strip()


def is_merged(repo, commit, head):
# 判断 commit 是否已是 head 的祖先（即已合入当前分支）。
    if not commit or not head:
        return False
    return _git(repo, ["merge-base", "--is-ancestor", commit, head]).returncode == 0


def branch_of(repo, commit):
# 列出包含指定提交的本地/远程分支名，去重并去掉 worktree 标记“+”。
    completed = _git(repo, ["branch", "-a", "--contains", commit])
    if completed.returncode != 0:
        return []
    names = []
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        name = line.replace("+", " ", 1).strip()
        if name and name not in names:
            names.append(name)
    return names


def document_001(tree, full_checks=None):
# DOC-001：静态核对 CLI 源码含 catalog-init/serve、dev.py 含前后端启动关键字、
# README 迁移版本一致；传入 full_checks（verify_docs_commands.py 的实跑结果）时再要求其 passed 为真。
    version = detect_version(tree)
    cli_rel = "backend/jit_baseline/cli.py"
    cli_text = tree.read_text(cli_rel) if tree.is_file(cli_rel) else ""
    dev_cmd = tree.is_file("scripts/dev.cmd")
    dev_py_text = tree.read_text("scripts/dev.py") if tree.is_file("scripts/dev.py") else ""
    # 三项静态子检查：CLI 源码关键字、dev.py 关键字、README 声明版本 = 代码版本。
    subchecks = {
        "cliHelpSourceHasCatalogInitAndServe": "catalog-init" in cli_text and "serve" in cli_text,
        "devScriptHasFrontendAndBackend": dev_cmd and dev_py_text
        and all(marker in dev_py_text for marker in ("jit_baseline.cli", "serve", "run dev")),
        "readmeMigrationVersionMatchesCode": version["passed"],
    }
    passed = all(subchecks.values())
    # 若调用方提供了 AC-DOC-01 实跑结果，还要叠加执行结果并列出各子项通过情况。
    if full_checks:
        by_id = {item.get("id"): item for item in full_checks.get("checks", [])}
        subchecks["executedCommandsPassed"] = bool(full_checks.get("passed"))
        subchecks["executedCommandCheckIds"] = {
            item_id: bool(by_id[item_id].get("passed"))
            for item_id in ("AC-DOC-01-a", "AC-DOC-01-b", "AC-DOC-01-c", "AC-DOC-01-d", "AC-DOC-01-e")
            if item_id in by_id
        }
        passed = passed and bool(full_checks.get("passed"))
    return {
        "id": "DOC-001",
        "name": "README 数据库迁移版本声明与代码一致，部署命令可执行",
        "passed": passed,
        "declared": version["declared"],
        "declaredVersion": version["declaredVersion"],
        "actualVersion": version["actualVersion"],
        "subchecks": subchecks,
        "method": "full-execution" if full_checks else "static-readonly",
    }


def document_002(tree, executed=None):
# DOC-002：用 check_openapi_snapshot 比较生成契约快照与人工契约/豁免清单；
# 传入实际执行结果时还要求 check_openapi_paths.py 退出码为 0。
    snapshot = check_openapi_snapshot(tree)
    # PyYAML 缺失时快照返回 None，直接判不通过并标记 pyyaml_missing。
    if snapshot is None:
        return {"id": "DOC-002", "name": "OpenAPI 与真实路由一致", "passed": False,
                "method": "snapshot", "problems": ["pyyaml_missing"]}
    result = {
        "id": "DOC-002",
        "name": "OpenAPI 与真实路由一致",
        "passed": snapshot["passed"],
        "method": "generated-contract-snapshot",
        "generatedOperations": snapshot["generatedOperations"],
        "curatedOperations": snapshot["curatedOperations"],
        "allowlistedOperations": snapshot["allowlistedOperations"],
        "missing": snapshot["missing"],
        "staleAllowlist": snapshot["staleAllowlist"],
    }
    if executed is not None:
        result["passed"] = result["passed"] and executed.get("exitCode") == 0
        result["executed"] = {
            "exitCode": executed.get("exitCode"),
            "passed": executed.get("exitCode") == 0,
            "stdout": (executed.get("stdout") or "").strip(),
        }
    return result


def document_003(tree, executed=None):
# DOC-003：按与 check_docs_links.py 相同的相对链接解析规则检查 Markdown；
# 传入实际执行结果时还要求退出码为 0。
    problems = check_markdown_links(tree)
    result = {
        "id": "DOC-003",
        "name": "文档链接可解析",
        "passed": not problems,
        "method": "same-algorithm-as-check-docs-links",
        "problemCount": len(problems),
        "problems": problems[:20],
    }
    if executed is not None:
        result["passed"] = result["passed"] and executed.get("exitCode") == 0
        result["executed"] = {
            "exitCode": executed.get("exitCode"),
            "passed": executed.get("exitCode") == 0,
            "stdout": (executed.get("stdout") or "").strip(),
        }
    return result


def document_004(tree, repo, head, include_branch_detection):
# DOC-004：调用 inventory_deliverables.build_report 盘点交付物，只保留门禁摘要、
# 六类状态计数、缺失项、人工事项与未合入分支信息。
    report = build_report(tree, repo=repo, head=head, include_branch_detection=include_branch_detection)
    return {
        "id": "DOC-004",
        "name": "四类测试交付物齐备（区分真实证据/待签/历史/未合入/占位）",
        "passed": report["gate"]["passed"],
        "deliverablesPresent": report["gate"]["deliverablesPresent"],
        "deliverablesTotal": report["gate"]["deliverablesTotal"],
        "statusCounts": report["statusCounts"],
        "summary": report["summary"],
        "manualSummary": report["manualSummary"],
        "notPresent": [
            {"item": row["item"], "status": row["status"], "problems": row["problems"]}
            for row in report["notPresent"]
        ],
        "manualItems": report["manualItems"],
        "unmergedBranches": report["unmergedBranches"],
        "gate": report["gate"],
    }


def load_json(path):
# 读取可选 JSON 文件（run_acceptance 传入的 docs-commands.json 等），不存在返回 None。
    if path and Path(path).is_file():
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return None


# 对单个版本计算四道门禁；claimComplete 仅当该提交已合入 HEAD 且四项全部通过时为真。
def evaluate_target(label, commit, repo, head, tree, *, full_checks=None,
                    openapi_executed=None, links_executed=None, include_branch_detection=False):
    merged = is_merged(repo, commit, head) if commit else None
    # 判断是否已合入当前 HEAD；未合入时结论只写“只读对照，不宣称完成”。
    docs = [
        document_001(tree, full_checks),
        document_002(tree, openapi_executed),
        document_003(tree, links_executed),
        document_004(tree, repo, commit or head, include_branch_detection),
    ]
    return {
        "label": label,
        "commit": commit,
        "branches": branch_of(repo, commit) if commit else [],
        "mergedIntoHead": merged,
        "unmerged": merged is False,
        "claimComplete": bool(merged) and all(item["passed"] for item in docs),
        "conclusion": (
            "当前工作区实测结果" if commit is None or merged else "未合入分支，只读对照，不宣称完成"
        ),
        "docGates": {item["id"]: item for item in docs},
        "summary": {item["id"]: ("通过" if item["passed"] else "不通过") for item in docs},
    }


def main():
# 命令行入口：确定 HEAD 与当前分支，按 --target 或默认列表逐一评估，写 JSON 并打印精简摘要。
    parser = argparse.ArgumentParser(description="只读对照 DOC-001～004 在多个版本上的结果")
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", action="append", default=[],
                        help="label=ref；默认 current 加 #158/#161（若对象存在）")
    parser.add_argument("--docs-commands", type=Path, default=None)
    parser.add_argument("--openapi-paths", type=Path, default=None)
    parser.add_argument("--docs-links", type=Path, default=None)
    args = parser.parse_args()
    # 解析目标列表：--target label=ref；未指定时使用 current（工作区）+ 默认两个历史提交。
    repo = args.repo.resolve()
    head_completed = _git(repo, ["rev-parse", "HEAD"])
    head = head_completed.stdout.decode("ascii").strip() if head_completed.returncode == 0 else None
    branch_completed = _git(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch_completed.stdout.decode("ascii").strip() if branch_completed.returncode == 0 else ""

    targets = []
    explicit_absent = []
    if args.target:
        specs = []
        for item in args.target:
            label, _, ref = item.partition("=")
            specs.append((label, ref or label))
    else:
        specs = [("current", "WORKTREE"), *DEFAULT_TARGETS]

    for label, ref in specs:
        # 当前工作区直接读本地文件（LocalTree），带上实际执行的文档检查结果与分支/脏工作区状态。
        if ref == "WORKTREE" or label == "current":
            tree = LocalTree(repo)
            result = evaluate_target(
                label, head, repo, head, tree,
                full_checks=load_json(args.docs_commands),
                openapi_executed=load_json(args.openapi_paths),
                links_executed=load_json(args.docs_links),
                include_branch_detection=True,
            )
            result["branch"] = branch
            result["dirtyWorkingTree"] = bool(
                _git(repo, ["status", "--porcelain"]).stdout.decode("utf-8", "replace").strip()
            )
            targets.append(result)
            continue
        # 其他版本：通过 GitTree 只读访问提交对象；解析不到就记入 unavailable。
        commit = resolve_commit(repo, ref)
        if not commit:
            explicit_absent.append({"label": label, "ref": ref, "reason": "commit_unavailable"})
            continue
        tree = GitTree(repo, commit)
        result = evaluate_target(label, commit, repo, head, tree)
        targets.append(result)

    # 汇总完整输出（notes 说明未合入分支只做静态/只读核对、不启动服务）。
    output = {
        "format": "acceptance-doc-gates-comparison-v1",
        "headCommit": head,
        "headBranch": branch,
        "targets": targets,
        "unavailable": explicit_absent,
        "notes": [
            "未合入分支仅作只读对照，未在其上启动服务或执行完整部署命令；DOC-001 为静态核对。",
            "DOC-002 对分支使用仓库跟踪的 docs/api/openapi.generated.yaml 快照核对人工契约与已知缺口清单。",
            "DOC-003 使用与 backend/scripts/check_docs_links.py 相同的相对链接解析规则只读检查。",
            "DOC-004 使用 acceptance_test/scripts/inventory_deliverables.py 的分类规则。",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # 终端只打印精简摘要，完整明细保存在 --output 指定的 JSON 文件。
    printable = {
        "format": output["format"],
        "headCommit": head,
        "targets": [
            {
                "label": target["label"],
                "commit": target["commit"],
                "branches": target["branches"],
                "mergedIntoHead": target["mergedIntoHead"],
                "unmerged": target["unmerged"],
                "claimComplete": target["claimComplete"],
                "summary": target["summary"],
                "doc004StatusCounts": target["docGates"]["DOC-004"]["statusCounts"],
                "doc004ManualSummary": target["docGates"]["DOC-004"]["manualSummary"],
            }
            for target in targets
        ],
        "unavailable": explicit_absent,
    }
    print(json.dumps(printable, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
