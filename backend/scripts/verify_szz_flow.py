"""Replay a small Git repository through collection, SZZ labels and flow projection.

Usage:
    python backend/scripts/verify_szz_flow.py

The script creates a disposable repository under a temporary directory, runs the
real collector with `szz=line`, projects the saved collection through
`services.szz_flow`, prints a compact JSON summary and exits non-zero if the
projection does not contain the expected evidence.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def git(repo, *args, env=None):
    subprocess.run(["git", *args], cwd=repo, check=True,
                   capture_output=True, text=True, env=env)


def main() -> int:
    from jit_baseline.ml.collect import collect
    from jit_baseline.services import szz_flow

    with tempfile.TemporaryDirectory(prefix="jit-szz-flow-") as temporary:
        repo = Path(temporary) / "repository"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.email", "szz@example.com")
        git(repo, "config", "user.name", "SZZ Replay")
        (repo / "app.py").write_text("one\ntwo\nthree\nfour\nfive\n", encoding="utf-8")
        git(repo, "add", ".")
        environment = {**os.environ, "GIT_AUTHOR_DATE": "2024-01-01T00:00:00+0000",
                       "GIT_COMMITTER_DATE": "2024-01-01T00:00:00+0000"}
        git(repo, "commit", "-q", "-m", "initial", env=environment)
        introduced = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True,
                                    capture_output=True, text=True).stdout.strip()
        (repo / "app.py").write_text("one\nbuggy\nthree\nfour\nfive\n", encoding="utf-8")
        git(repo, "add", ".")
        environment = {**os.environ, "GIT_AUTHOR_DATE": "2024-01-03T00:00:00+0000",
                       "GIT_COMMITTER_DATE": "2024-01-03T00:00:00+0000"}
        git(repo, "commit", "-q", "-m", "fix: repair second line", env=environment)
        fix = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True,
                             capture_output=True, text=True).stdout.strip()

        collected = collect(str(repo), since="2024-01-01", until="2024-01-10",
                            szz="line", maturity_days=0)
        manifest = {
            "dataset": "szz-replay",
            "collection": collected["collection"],
            "label": collected["collection"]["label"],
            "labeling": collected["observation"],
            "labelRule": collected["collection"]["label"]["rule"],
        }
        flow = szz_flow.build_szz_flow(manifest, "szz-replay-v1")
        evidence = flow["evidence"]["items"]
        summary = {
            "mode": flow["mode"],
            "rule": flow["rule"],
            "labels": flow["labelCounts"],
            "stats": {
                key: flow["stats"].get(key) for key in (
                    "fixCommits", "labeledCommits", "evidencePairs",
                    "unresolvedRanges", "outsideWindow", "truncated",
                )
            },
            "steps": [{"id": step["id"], "state": step["state"], "value": step["value"]}
                      for step in flow["flow"]["steps"]],
            "evidence": evidence,
            "expected": {"introduced": introduced, "fix": fix},
            "gaps": flow["gaps"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if not evidence:
            print("未产生引入提交证据", file=sys.stderr)
            return 1
        pair = evidence[0]
        if pair["introducedCommit"] != introduced or pair["fixCommit"] != fix:
            print("证据提交与重放仓库不一致", file=sys.stderr)
            return 1
        if not pair["lineRanges"]:
            print("行级 SZZ 没有返回行区间", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
