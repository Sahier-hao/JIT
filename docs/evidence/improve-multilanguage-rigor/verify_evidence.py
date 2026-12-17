"""校验多语言证据加强 JSON 的结构、区间与脱敏边界。"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

METRICS = ("averagePrecision", "rocAuc", "recall20Loc", "popt")
VERDICTS = {"better", "worse", "no-significant-difference", "insufficient-evidence"}
ABSOLUTE_PATH = re.compile(r"(?i)((?<![a-z0-9])[a-z]:[\\/]|/tmp/|/home/|/Users/|\\\\[a-z0-9])")
SECRET = re.compile(r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,})")


def check_ratio(value, where):
    if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                              or not 0 <= value <= 1):
        raise SystemExit(f"{where} 必须是 0..1 或 null")
    return value


def check_interval(value, where):
    if not isinstance(value, dict):
        raise SystemExit(f"{where} 必须是对象")
    low = check_ratio(value.get("low"), where + ".low")
    high = check_ratio(value.get("high"), where + ".high")
    if low is not None and high is not None and low > high:
        raise SystemExit(f"{where} 下界大于上界")
    if not isinstance(value.get("validRuns"), int) or value["validRuns"] < 0:
        raise SystemExit(f"{where}.validRuns 无效")


def check_delta_interval(value, where):
    if not isinstance(value, dict):
        raise SystemExit(f"{where} 必须是对象")
    low, high = value.get("low"), value.get("high")
    for name, item in (("low", low), ("high", high)):
        if item is not None and (isinstance(item, bool) or not isinstance(item, (int, float))):
            raise SystemExit(f"{where}.{name} 必须是有限数值或 null")
    if low is not None and high is not None and low > high:
        raise SystemExit(f"{where} 下界大于上界")
    if not isinstance(value.get("validRuns"), int) or value["validRuns"] < 0:
        raise SystemExit(f"{where}.validRuns 无效")


def check_rigor(repo, where):
    rigor = repo.get("rigor")
    if not isinstance(rigor, dict):
        raise SystemExit(f"{where} 缺少 rigor")
    if rigor.get("schema") != "multilanguage-jit-rigor-v1":
        raise SystemExit(f"{where}.rigor schema 无效")
    bootstrap = rigor.get("bootstrap") or {}
    if bootstrap.get("runs") != 1000 or not isinstance(bootstrap.get("seed"), int) \
            or bootstrap.get("confidence") != 0.95:
        raise SystemExit(f"{where}.rigor bootstrap 设置无效")
    intersection = rigor.get("intersection") or {}
    members, positives = intersection.get("members"), intersection.get("positives")
    if not isinstance(members, int) or not isinstance(positives, int) \
            or not 1 <= positives < members:
        raise SystemExit(f"{where}.rigor 交集计数无效")
    methods = rigor.get("methods")
    if not isinstance(methods, dict) or len(methods) != 5:
        raise SystemExit(f"{where}.rigor 需要五种方法")
    for method, value in methods.items():
        metrics = value.get("metrics") or {}
        intervals = value.get("intervals") or {}
        comparisons = value.get("comparisons") or {}
        for metric in METRICS:
            check_ratio(metrics.get(metric), f"{where}.{method}.{metric}")
            check_interval(intervals.get(metric), f"{where}.{method}.{metric}.interval")
            for baseline in ("time", "random"):
                entry = (comparisons.get(baseline) or {}).get(metric)
                if not isinstance(entry, dict) or entry.get("verdict") not in VERDICTS:
                    raise SystemExit(f"{where}.{method}.{metric}.{baseline} 结论无效")
                check_delta_interval({k: entry.get(k) for k in ("low", "high", "validRuns")},
                                     f"{where}.{method}.{metric}.{baseline}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--capabilities")
    args = parser.parse_args()
    path = Path(args.evidence)
    text = path.read_text(encoding="utf-8")
    if ABSOLUTE_PATH.search(text):
        raise SystemExit("证据包含本机绝对路径")
    if SECRET.search(text):
        raise SystemExit("证据包含疑似密钥")
    evidence = json.loads(text)
    if evidence.get("schema") != "multilanguage-jit-e2e-evidence-v1":
        raise SystemExit("证据 schema 无效")
    repositories = evidence.get("repositories") or []
    if len(repositories) != 3:
        raise SystemExit("证据必须包含三个仓库")
    checked = {"repositories": len(repositories), "methods": 0, "intervals": 0,
               "prComplete": 0}
    for repo in repositories:
        where = repo.get("id") or "repository"
        if not repo.get("revision") or not repo.get("datasetVersion"):
            raise SystemExit(f"{where} 缺少 revision 或数据版本")
        methods = repo.get("methods") or []
        if len(methods) != 5:
            raise SystemExit(f"{where} 必须包含五种方法")
        if any(method.get("records") != (repo.get("rigor") or {}).get("intersection", {}).get("members")
               for method in methods):
            raise SystemExit(f"{where} 方法样本数与统一交集不一致")
        check_rigor(repo, where)
        pr = repo.get("pr") or {}
        if pr.get("scoredCommits") != pr.get("totalCommits"):
            raise SystemExit(f"{where} 的 PR 提交覆盖不完整")
        checked["prComplete"] += 1
        checked["methods"] += len(methods)
        checked["intervals"] += len(methods) * len(METRICS)
    if args.capabilities:
        capabilities = json.loads(Path(args.capabilities).read_text(encoding="utf-8"))
        if capabilities.get("endToEndEvidence") != evidence:
            raise SystemExit("能力摘要中的端到端证据与证据文件不一致")
        if capabilities.get("selectableModels") != []:
            raise SystemExit("能力摘要不得声明可选模型")
        checked["capabilitiesMatch"] = True
    print(json.dumps(checked, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
