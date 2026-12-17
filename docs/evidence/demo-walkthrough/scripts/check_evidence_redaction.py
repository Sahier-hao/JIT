"""Check that committed demo-walkthrough evidence contains no secrets or local absolute paths.

Scans text evidence under ``docs/evidence/demo-walkthrough/data`` and ``README.md`` for
local absolute paths and credential-like markers, and cross-checks the isolation and
walkthrough results. Screenshots are reviewed manually (see README); this script covers
machine-checkable text data produced by the walkthrough.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # docs/evidence/demo-walkthrough
DATA = ROOT / "data"

ABSOLUTE_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/](?!/)|file:///|/Users/|C:/Users/", re.IGNORECASE)
SECRET_MARKERS = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}|Set-Cookie|Authorization:\s*\S+|"
    r"password_hash|DEEPSEEK_API_KEY\s*=|JIT_GITHUB_TOKEN\s*=|sessionid=)",
    re.IGNORECASE,
)


def main() -> int:
    problems: list[str] = []
    scanned = 0
    for folder in (DATA, ROOT / "README.md"):
        files = [folder] if folder.is_file() else sorted(p for p in folder.rglob("*") if p.is_file())
        for path in files:
            if path.suffix.lower() not in (".json", ".txt", ".md"):
                continue
            if path.name == "redaction-check.json":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            scanned += 1
            for match in ABSOLUTE_PATH.finditer(text):
                context = text[max(0, match.start() - 30):match.end() + 30].replace("\n", " ")
                problems.append(f"absolute path in {path.relative_to(ROOT)}: {context[:120]}")
            for match in SECRET_MARKERS.finditer(text):
                problems.append(f"secret-like marker in {path.relative_to(ROOT)}: {match.group(0)[:40]}")

    isolation_path = DATA / "isolation.json"
    isolation = json.loads(isolation_path.read_text(encoding="utf-8"))
    sanitized = isolation.get("sanitized", {})
    if sanitized.get("integrity") != "ok":
        problems.append("isolation integrity is not ok")
    if any(value != 0 for value in sanitized.get("remainingAccountRows", {}).values()):
        problems.append("account/session/key rows remain in isolated copy")
    if sorted(sanitized.get("aliases", [])) != ["demo-admin", "demo-user"]:
        problems.append("unexpected alias list")
    if isolation.get("manifestContentRewritten") is not False:
        problems.append("manifest content was rewritten")

    summaries = {}
    for mode in ("online", "offline"):
        path = DATA / f"walkthrough-{mode}.json"
        if not path.is_file():
            problems.append(f"missing walkthrough-{mode}.json")
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        summary = payload["summary"]
        summaries[mode] = {
            "steps": summary["steps"], "passed": summary["passed"], "failed": summary["failed"],
            "failedChecks": summary["failedChecks"], "consoleErrors": summary["consoleErrors"],
            "pageErrors": summary["pageErrors"], "apiErrors": summary["apiErrors"],
            "slowSteps": summary["slowSteps"],
        }
        if summary["failed"] or summary["failedChecks"]:
            problems.append(f"{mode} walkthrough has failures")
        if summary["consoleErrors"] or summary["pageErrors"] or summary["apiErrors"]:
            problems.append(f"{mode} walkthrough recorded browser/API errors")
    offline = json.loads((DATA / "walkthrough-offline.json").read_text(encoding="utf-8"))
    overview = next(step for step in offline["steps"] if step["id"] == "07-dashboard-trends-overview")
    if "stale=true" not in overview.get("bodySnippet", ""):
        problems.append("offline overview did not exercise stale cache fallback")
    refresh = next(step for step in offline["steps"] if step["id"] == "14-offline-pr-refresh")
    if not all(check["ok"] for check in refresh.get("checks", [])):
        problems.append("offline PR refresh fallback checks failed")

    report = {
        "kind": "demo-walkthrough-redaction-check",
        "scannedTextFiles": scanned,
        "problems": problems,
        "summaries": summaries,
        "screenshotsCount": {
            mode: len(list((ROOT / "screenshots" / mode).glob("*.png"))) for mode in ("online", "offline")
        },
    }
    (DATA / "redaction-check.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"scanned": scanned, "problems": problems}, ensure_ascii=False))
    return 1 if problems else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
