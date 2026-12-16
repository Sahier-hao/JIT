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

DEFAULT_TARGETS = (
    ("#158 abd22927", "abd22927"),
    ("#161 c8d57841", "c8d57841"),
)


def _git(repo, args):
    return subprocess.run(["git", *args], check=False, cwd=str(repo), capture_output=True, timeout=120)


def resolve_commit(repo, ref):
    completed = _git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("ascii").strip()


def is_merged(repo, commit, head):
    if not commit or not head:
        return False
    return _git(repo, ["merge-base", "--is-ancestor", commit, head]).returncode == 0


def branch_of(repo, commit):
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
    version = detect_version(tree)
    cli_rel = "backend/jit_baseline/cli.py"
    cli_text = tree.read_text(cli_rel) if tree.is_file(cli_rel) else ""
    dev_cmd = tree.is_file("scripts/dev.cmd")
    dev_py_text = tree.read_text("scripts/dev.py") if tree.is_file("scripts/dev.py") else ""
    subchecks = {
        "cliHelpSourceHasCatalogInitAndServe": "catalog-init" in cli_text and "serve" in cli_text,
        "devScriptHasFrontendAndBackend": dev_cmd and dev_py_text
        and all(marker in dev_py_text for marker in ("jit_baseline.cli", "serve", "run dev")),
        "readmeMigrationVersionMatchesCode": version["passed"],
    }
    passed = all(subchecks.values())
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
    snapshot = check_openapi_snapshot(tree)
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
    if path and Path(path).is_file():
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return None


def evaluate_target(label, commit, repo, head, tree, *, full_checks=None,
                    openapi_executed=None, links_executed=None, include_branch_detection=False):
    merged = is_merged(repo, commit, head) if commit else None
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
    parser = argparse.ArgumentParser(description="只读对照 DOC-001～004 在多个版本上的结果")
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", action="append", default=[],
                        help="label=ref；默认 current 加 #158/#161（若对象存在）")
    parser.add_argument("--docs-commands", type=Path, default=None)
    parser.add_argument("--openapi-paths", type=Path, default=None)
    parser.add_argument("--docs-links", type=Path, default=None)
    args = parser.parse_args()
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
        commit = resolve_commit(repo, ref)
        if not commit:
            explicit_absent.append({"label": label, "ref": ref, "reason": "commit_unavailable"})
            continue
        tree = GitTree(repo, commit)
        result = evaluate_target(label, commit, repo, head, tree)
        targets.append(result)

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
