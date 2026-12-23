# ============================================================================
# 【中文导读】把性能测试结果脱敏后导出为 docs/evidence 证据包
# ----------------------------------------------------------------------------
# 用途：
#   把 system_test/performance/ 下的说明文档、测试脚本、原始结果子集、报告与图表，
#   复制到 docs/evidence/<change>/performance/，供 PR 与验收审阅：
#     1) 文本类产物中的本机绝对路径（仓库路径/临时环境根/用户主目录）统一替换为
#        占位符 <REPO> / <PERF_ROOT> / <USER_HOME>（映射表见 PATH_REPLACEMENTS）；
#     2) 会话 Cookie、账号口令、临时 context.json 永远不会被复制（不在拷贝模式内）；
#     3) 生成 MANIFEST.json（每个文件 SHA-256）、verification.json（用例编号到
#        证据文件的对应关系）、冻结清单.json（完整文件清单与整体 sourceRunId 哈希）。
#   注意：目标目录已存在时会被先整个删除再重建。
#
# 所属环节：
#   性能测试证据归档/提交前脱敏步骤（通常在 build_reports.py 之后执行）。
#
# 依赖库：
#   Python 标准库（shutil / hashlib / json）。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/export_evidence.py \
#     --change <change-name>
#
# 输出物：
#   docs/evidence/<change>/（含 README.md、performance/**、MANIFEST.json、
#   verification.json、冻结清单.json）。
# ============================================================================
"""Copy a sanitized, reviewable subset of results into docs/evidence/.

Absolute temporary/repository paths are replaced with placeholders. Session
cookies, credentials and the temporary context file are never copied. A
SHA-256 manifest and a case-to-file verification map are written alongside.

Usage:
    python export_evidence.py --change sprint3-performance-20261208
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERF = HERE.parent
REPO = PERF.parents[1]
RESULTS = PERF / "results"
REPORTS = PERF / "reports"
EVIDENCE_ROOT = REPO / "docs" / "evidence"

# 脱敏替换映射：把作者本机上的仓库、临时性能环境、用户主目录等绝对路径
# （正反斜杠两种写法）替换为占位符，避免证据中出现本机绝对路径。
PATH_REPLACEMENTS = {
    "D:\\code\\jit-defect-prediction": "<REPO>",
    "D:/code/jit-defect-prediction": "<REPO>",
    "D:\\tmp\\jit-perf-env": "<PERF_ROOT>",
    "D:/tmp/jit-perf-env": "<PERF_ROOT>",
    "C:\\Users\\荀浩": "<USER_HOME>",
    "C:/Users/荀浩": "<USER_HOME>",
}


# 对单个文本文件做路径脱敏：按 UTF-8 读取（二进制文件解码失败则跳过），
# 替换所有已知绝对路径；只有内容确实变化时才回写文件。
def sanitize_text(path: Path) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return
    original = text
    for source, target in PATH_REPLACEMENTS.items():
        text = text.replace(source, target)
    if text != original:
        path.write_text(text, encoding="utf-8")


# 递归复制目录中匹配 glob patterns 的文件（复制元数据），
# 对常见文本类扩展名（json/jsonl/csv/html/md/yaml/yml/txt/log/py/mjs/js）执行路径脱敏；
# 返回所有已复制目标文件路径列表。
def copy_tree(source: Path, target: Path, patterns: tuple[str, ...]) -> list[Path]:
    copied: list[Path] = []
    if not source.is_dir():
        return copied
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        if patterns and not any(path.match(pattern) for pattern in patterns):
            continue
        relative = path.relative_to(source)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        if destination.suffix.lower() in {
            ".json", ".jsonl", ".csv", ".html", ".md", ".yaml", ".yml", ".txt", ".log",
            ".py", ".mjs", ".js",
        }:
            sanitize_text(destination)
        copied.append(destination)
    return copied


# 按 1 MiB 分块计算文件 SHA-256，作为证据完整性摘要。
def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    # 参数：--change 证据目录名（docs/evidence/<change>/）；已存在时会先删除重建。
    parser = argparse.ArgumentParser()
    parser.add_argument("--change", required=True)
    options = parser.parse_args()
    target = EVIDENCE_ROOT / options.change
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)

    copied: list[Path] = []
    # 顶层总说明改名为证据包 README.md。
    top_readme = PERF / "evidence-README.md"
    if top_readme.is_file():
        shutil.copy2(top_readme, target / "README.md")
        copied.append(target / "README.md")
    # 复制性能测试目录下的说明文档、CSV 夹具与全部测试脚本。
    copied += copy_tree(PERF, target / "performance", (
        "README.md", "FINAL_REPORT.md", "test_cases.md", "gaps.md", "defects.md",
        "data/*.csv",
        "scripts/*.py", "scripts/*.mjs",
    ))
    # 复制负载阶段原始结果：metrics、Locust CSV/HTML、资源采样与逐请求 JSONL。
    for label in ("warmup-10", "load-10"):
        copied += copy_tree(RESULTS / label, target / "performance" / "results" / label, (
            "metrics.json", "locust*.csv", "locust-report.html", "resources.csv",
            "resources.summary.json", "requests.jsonl",
        ))
    # 复制压力测试汇总与各档位（stress-*/）原始结果。
    copied += copy_tree(RESULTS / "stress", target / "performance" / "results" / "stress", (
        "summary.json", "stress-*/metrics.json", "stress-*/resources.csv",
        "stress-*/locust*.csv", "stress-*/locust-report.html", "stress-*/requests.jsonl",
    ))
    # 复制瞬时并发与异步导入的报告。
    for name in ("burst", "import-load"):
        copied += copy_tree(RESULTS / name, target / "performance" / "results" / name, (
            "report.json",
        ))
    # 复制 NFR-01 三类结果（模型/历史列表/解释耗时）。
    copied += copy_tree(RESULTS / "nfr01", target / "performance" / "results" / "nfr01", (
        "models.json", "models.csv", "history.json", "explanation.json",
    ))
    # 复制前端 Lighthouse 报告、摘要、截图与交互结果。
    copied += copy_tree(RESULTS / "frontend", target / "performance" / "results" / "frontend", (
        "summary.json", "interactions.json", "lighthouse-*.html", "lighthouse-*.json",
        "summary-*.json", "screenshot-*.png", "interaction-*.png",
    ))
    # 复制构建好的报告与图表（html 内也可能含绝对路径，下面统一再脱敏一次）。
    copied += copy_tree(REPORTS, target / "performance" / "reports", (
        "*.html", "*.pdf", "*.xlsx", "*.md", "charts/*.png",
    ))
    for path in sorted((target / "performance" / "reports").glob("*.html")):
        sanitize_text(path)

    # 产物 1：MANIFEST.json —— 每个复制文件的相对路径（统一正斜杠）与 SHA-256。
    manifest = {
        "change": options.change,
        "files": {
            str(path.relative_to(target)).replace("\\", "/"): sha256(path)
            for path in sorted(copied)
        },
    }
    (target / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # 产物 2：verification.json —— 测试用例编号到对应证据文件的映射，便于逐条核对。
    verification = {
        "change": options.change,
        "cases": {
            "S-PERF-LOAD-02": ["performance/results/load-10/metrics.json",
                              "performance/results/load-10/locust-report.html"],
            "S-PERF-STRESS-01": ["performance/results/stress/summary.json"],
            "S-PERF-CONC-01/02/03": ["performance/results/burst/report.json"],
            "S-PERF-LOAD-06": ["performance/results/import-load/report.json"],
            "NFR01-M-01..17": ["performance/results/nfr01/models.json",
                              "performance/reports/charts/nfr01-models-p95.png"],
            "NFR01-H-01": ["performance/results/nfr01/history.json"],
            "NFR01-E-01": ["performance/results/nfr01/explanation.json"],
            "F-PERF-LH-01/02/03": ["performance/results/frontend/summary.json",
                                  "performance/results/frontend/lighthouse-*-mobile.html",
                                  "performance/results/frontend/lighthouse-*-desktop.html"],
            "F-PERF-INT-01/02": ["performance/results/frontend/interactions.json"],
        },
    }
    (target / "verification.json").write_text(
        json.dumps(verification, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # 产物 3：冻结清单.json —— 列出目标目录中除自身外的全部文件（路径+哈希），
    # 再对这份列表计算一个整体哈希 sourceRunId，作为本次证据冻结的唯一标识。
    entries = [
        {"path": path.relative_to(target).as_posix(), "sha256": sha256(path)}
        for path in sorted(target.rglob("*"))
        if path.is_file() and path.name != "冻结清单.json"
    ]
    identity = hashlib.sha256(json.dumps(
        [{"path": entry["path"], "sha256": entry["sha256"]} for entry in entries],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    from datetime import datetime, timezone
    freeze = {
        "kind": "verification-evidence-freeze",
        "frozenUtc": datetime.now(timezone.utc).isoformat(),
        "sourceRunId": identity,
        "workspace": "system_test/performance",
        "excluded": ["fixtures/"],
        "copiedFromWorkspace": [entry["path"] for entry in entries],
        "fileCount": len(entries),
        "files": entries,
    }
    (target / "冻结清单.json").write_text(
        json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "target": str(target.relative_to(REPO)),
        "files": len(copied),
        "bytes": sum(path.stat().st_size for path in copied),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
