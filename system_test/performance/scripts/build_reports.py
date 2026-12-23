# ============================================================================
# 【中文导读】把原始性能结果汇总成 Excel 指标表、PNG 图表与 HTML 报告
# ----------------------------------------------------------------------------
# 用途：
#   读取 system_test/performance/results/ 下各脚本产出的原始 JSON/CSV/JSONL，以及
#   <TMP>/jit-perf-env/environment.json，生成：
#     - 服务端章节：环境、负载测试（10 并发 warmup/load）、压力测试阶梯（含曲线、
#       资源图与撤压恢复）、瞬时并发、异步导入、NFR-01（单模型 P95 / 1,853 条历史
#       列表 / 解释耗时拆分）；
#     - 前端章节：前端核心指标（FCP/LCP/TBT/CLS/TTFB/Load 等）、LCP/TBT 柱状图、
#       各页面 Lighthouse 资源瀑布与首屏关键请求表、接口瀑布摘要、交互耗时。
#   脚本刻意做成“宽容式”：只拼接原始文件存在的章节，因此只跑完部分测试也能生成
#   真实的部分报告，不编造缺失数据。
#
# 所属环节：
#   服务端与前端性能测试的统一报告生成器（最后一步汇总）。
#
# 依赖库：
#   matplotlib（Agg 无界面后端绘图）、pandas、openpyxl（写 xlsx；导入 pandas 后使用），
#   Python 标准库。
#
# 运行示例（需先跑完各测试脚本产生 results/）：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/build_reports.py
#
# 输出物（system_test/performance/reports/）：
#   服务端性能测试报告.html、前端性能测试报告.html、
#   server-performance-metrics.xlsx、frontend-performance-metrics.xlsx、charts/*.png。
# ============================================================================
"""Build Excel metric tables, PNG curves and HTML summaries from raw results.

The script is intentionally tolerant: it includes every section whose raw file
exists, so a partially completed run still produces a truthful partial report.

Usage:
    python build_reports.py
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

# 目录常量：PERF=performance 目录；RESULTS/C 分别存放原始结果与报告输出。
HERE = Path(__file__).resolve().parent
PERF = HERE.parent
RESULTS = PERF / "results"
REPORTS = PERF / "reports"
CHARTS = REPORTS / "charts"

# 中文字体回退链（Windows 雅黑/黑体 → DejaVu Sans），并让负号正常显示。
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


# 读取 JSON 文件；文件不存在时返回 None（宽容式报告：缺哪个章节就跳过哪个）。
def load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# 最近秩（nearest-rank）分位数：排序后取 ceil(p/100*n)-1 位置的真实观测值。
def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


# 从某个阶段的 requests.jsonl 原始明细重新计算整体（ALL）指标：
# 样本数、失败数（异常或 HTTP >= 400）、错误率、均值、P50/P95/P99、最大值。
def raw_aggregate(metrics: dict[str, Any]) -> dict[str, Any] | None:
    path = Path(metrics.get("rawRequests") or "")
    if not path.is_file():
        return None
    values: list[float] = []
    errors = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        values.append(float(row["responseTimeMs"]))
        status = row.get("status")
        if row.get("exception") or (status is not None and status >= 400):
            errors += 1
    if not values:
        return None
    return {
        "samples": len(values),
        "errors": errors,
        "errorRate": round(errors / len(values), 4),
        "meanMs": round(sum(values) / len(values), 2),
        "p50Ms": round(nearest_rank(values, 50), 2),
        "p95Ms": round(nearest_rank(values, 95), 2),
        "p99Ms": round(nearest_rank(values, 99), 2),
        "maxMs": round(max(values), 2),
    }


# 把一个阶段的 metrics.json 展开成表格行：
#   - 每个接口一行（来自 perEndpoint）；
#   - 再追加一行 endpoint="ALL" 的总体汇总（优先用原始 JSONL 重算，缺失时回退到
#     Locust 聚合 CSV 的列值），并附带吞吐量、进程 CPU/RSS 与主机 CPU。
def endpoint_rows(metrics: dict[str, Any], phase: str) -> list[dict[str, Any]]:
    rows = []
    for name, item in (metrics.get("perEndpoint") or {}).items():
        rows.append({"phase": phase, "endpoint": name, **item})
    aggregate = (metrics.get("locust") or {}).get("aggregate") or {}
    resources = metrics.get("resourceSummary") or {}
    if aggregate:
        raw = raw_aggregate(metrics) or {}
        rows.append({
            "phase": phase,
            "endpoint": "ALL",
            "samples": raw.get("samples", int(float(aggregate.get("Request Count") or 0))),
            "errors": raw.get("errors", int(float(aggregate.get("Failure Count") or 0))),
            "errorRate": raw.get("errorRate"),
            "meanMs": raw.get("meanMs", float(aggregate.get("Average Response Time") or 0)),
            "p50Ms": raw.get("p50Ms", float(aggregate.get("50%") or 0)),
            "p95Ms": raw.get("p95Ms", float(aggregate.get("95%") or 0)),
            "p99Ms": raw.get("p99Ms", float(aggregate.get("99%") or 0)),
            "maxMs": raw.get("maxMs", float(aggregate.get("Max Response Time") or 0)),
            "throughputRps": float(aggregate.get("Requests/s") or 0),
            "processCpuAverage": resources.get("processCpuPercent", {}).get("average"),
            "processRssMaxMb": round(resources.get("processRssBytes", {}).get("max", 0) / 1048576, 1),
            "hostCpuAverage": resources.get("hostCpuPercent", {}).get("average"),
        })
    return rows


# 画压力曲线（双 Y 轴）：左轴吞吐量（蓝），右轴单条预测 P95（红），并画出 2 秒目标线。
def stress_chart(summary: dict[str, Any]) -> Path:
    rows = summary.get("rows", [])
    users = [row["users"] for row in rows]
    fig, left = plt.subplots(figsize=(9, 5))
    left.plot(users, [row["throughputRps"] for row in rows], marker="o", color="#2563eb", label="Throughput (req/s)")
    left.set_xlabel("Concurrent users")
    left.set_ylabel("Throughput (req/s)", color="#2563eb")
    left.tick_params(axis="y", labelcolor="#2563eb")
    right = left.twinx()
    right.plot(users, [row["singleP95Ms"] for row in rows], marker="s", color="#dc2626", label="Single P95 (ms)")
    right.axhline(2000, color="#f59e0b", linestyle="--", linewidth=1, label="2s target")
    right.set_ylabel("Single prediction P95 (ms)", color="#dc2626")
    right.tick_params(axis="y", labelcolor="#dc2626")
    left.set_title("Stress curve: throughput and single-prediction tail latency")
    left.grid(alpha=0.25)
    fig.tight_layout()
    path = CHARTS / "stress-curve.png"
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


# 画压力资源曲线：左轴进程 CPU 与主机 CPU（%），右轴进程 RSS 峰值（MiB）。
def stress_resource_chart(summary: dict[str, Any]) -> Path:
    rows = summary.get("rows", [])
    users = [row["users"] for row in rows]
    fig, left = plt.subplots(figsize=(9, 4.5))
    left.plot(users, [row.get("processCpuAverage") or 0 for row in rows], marker="o",
              color="#059669", label="Process CPU (%)")
    left.plot(users, [row.get("hostCpuAverage") or 0 for row in rows], marker="^",
              color="#d97706", label="Host CPU (%)")
    left.set_xlabel("Concurrent users")
    left.set_ylabel("CPU (%)")
    right = left.twinx()
    right.plot(users, [row.get("processRssMaxMb") or 0 for row in rows], marker="s",
               color="#7c3aed", label="RSS peak (MiB)")
    right.set_ylabel("RSS peak (MiB)", color="#7c3aed")
    left.set_title("Stress resources: CPU and peak RSS")
    left.legend(loc="upper left")
    left.grid(alpha=0.25)
    fig.tight_layout()
    path = CHARTS / "stress-resources.png"
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


# 画单个负载阶段随时间（每秒一个采样点）的进程 CPU 与 RSS 曲线；资源 CSV 不存在则返回 None。
def load_chart(metrics: dict[str, Any]) -> Path | None:
    resources = Path(metrics.get("resources", ""))
    if not resources.is_file():
        return None
    rows = list(csv.DictReader(resources.open(encoding="utf-8")))
    if not rows:
        return None
    times = [index for index in range(len(rows))]
    cpu = [float(row["processCpuPercent"]) for row in rows]
    rss = [int(row["processRssBytes"]) / 1048576 for row in rows]
    fig, left = plt.subplots(figsize=(9, 4.5))
    left.plot(times, cpu, color="#059669", label="Process CPU (%)")
    left.set_xlabel("Sample (1 s)")
    left.set_ylabel("Process CPU (%)", color="#059669")
    right = left.twinx()
    right.plot(times, rss, color="#7c3aed", label="RSS (MiB)")
    right.set_ylabel("RSS (MiB)", color="#7c3aed")
    left.set_title(f"Load resources: {metrics.get('label', 'load')} ({metrics.get('users')} users)")
    left.grid(alpha=0.25)
    fig.tight_layout()
    path = CHARTS / f"load-{metrics.get('label', 'run')}-resources.png"
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


# 画 NFR-01 各模型单条预测 P95 柱状图：达标绿色、未达标红色，并画 2 秒目标虚线。
def models_chart(report: dict[str, Any]) -> Path:
    rows = report.get("models", [])
    names = [row["name"].replace(" · ", "\n") for row in rows]
    values = [row["p95Ms"] or 0 for row in rows]
    fig, axis = plt.subplots(figsize=(10, 5))
    colors = ["#059669" if row.get("meetsThreshold") else "#dc2626" for row in rows]
    axis.bar(range(len(rows)), values, color=colors)
    axis.axhline(2000, color="#f59e0b", linestyle="--", linewidth=1, label="2s target")
    axis.set_xticks(range(len(rows)))
    axis.set_xticklabels(names, rotation=35, ha="right", fontsize=8)
    axis.set_ylabel("P95 (ms)")
    axis.set_title("NFR-01: single JSON prediction P95 by model (200 samples each)")
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    path = CHARTS / "nfr01-models-p95.png"
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


# 画前端各页面×设备预设的 LCP 与 TBT 分组柱状图，并画 LCP 2.5 秒参考线。
def frontend_chart(summary: list[dict[str, Any]]) -> Path:
    labels = [f"{item['scenario']}-{item['preset']}" for item in summary]
    lcp = [item["metrics"]["largestContentfulPaintMs"] or 0 for item in summary]
    tbt = [item["metrics"]["totalBlockingTimeMs"] or 0 for item in summary]
    fig, axis = plt.subplots(figsize=(10, 4.5))
    positions = range(len(labels))
    axis.bar([value - 0.2 for value in positions], lcp, width=0.4, label="LCP (ms)", color="#2563eb")
    axis.bar([value + 0.2 for value in positions], tbt, width=0.4, label="TBT (ms)", color="#dc2626")
    axis.axhline(2500, color="#f59e0b", linestyle="--", linewidth=1, label="LCP 2.5s")
    axis.set_xticks(list(positions))
    axis.set_xticklabels(labels, rotation=30, ha="right", fontsize=8)
    axis.set_ylabel("Milliseconds")
    axis.set_title("Frontend: LCP and TBT by page and device preset")
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    path = CHARTS / "frontend-lcp-tbt.png"
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


# 解析 Lighthouse 的 LHR JSON 中 network-requests 审计项，画前 50 个请求的资源瀑布图
# （按请求类型着色、按开始时间排序），同时返回按顺序排列的前 15 个关键请求摘要列表。
# 文件不存在或没有网络请求时返回 None。
def waterfall_chart(lhr_path: Path, label: str) -> tuple[Path, list[dict[str, Any]]] | None:
    if not lhr_path.is_file():
        return None
    lhr = json.loads(lhr_path.read_text(encoding="utf-8"))
    items = (lhr.get("audits", {}).get("network-requests", {}).get("details", {})
             .get("items", []))
    if not items:
        return None
    items = sorted(items, key=lambda item: item.get("networkRequestTime", 0))[:50]
    # 以最早请求的开始时间作为 0 时刻，横轴表示相对毫秒数。
    base = min(item.get("networkRequestTime", 0) for item in items)
    colors = {"Document": "#111827", "Script": "#2563eb", "Stylesheet": "#7c3aed",
              "Image": "#059669", "Font": "#d97706", "Fetch": "#dc2626",
              "XHR": "#dc2626", "Other": "#6b7280"}
    fig, axis = plt.subplots(figsize=(10, max(3.5, len(items) * 0.18)))
    for index, item in enumerate(items):
        start = item.get("networkRequestTime", 0) - base
        end = item.get("networkEndTime", start) - base
        axis.barh(index, max(end - start, 0.5), left=start,
                  color=colors.get(item.get("resourceType"), "#6b7280"))
    axis.set_yticks(range(len(items)))
    axis.set_yticklabels([short_url(item.get("url", "")) for item in items], fontsize=6)
    axis.invert_yaxis()
    axis.set_xlabel("Milliseconds from first request")
    axis.set_title(f"Resource waterfall: {label}")
    axis.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    path = CHARTS / f"waterfall-{label}.png"
    fig.savefig(path, dpi=160)
    plt.close(fig)
    sequence = [{
        "order": index + 1,
        "url": short_url(item.get("url", "")),
        "type": item.get("resourceType"),
        "startMs": round(item.get("networkRequestTime", 0) - base, 2),
        "durationMs": round(item.get("networkEndTime", 0) - item.get("networkRequestTime", 0), 2),
        "bytes": item.get("transferSize"),
    } for index, item in enumerate(items[:15])]
    return path, sequence


# 截短 URL 用于图表标签和表格：去掉协议前缀，超过 90 字符时保留前 50 与后 35 个字符。
def short_url(url: str) -> str:
    text = url.split("://", 1)[-1]
    if len(text) > 90:
        text = text[:50] + "…" + text[-35:]
    return text


# 把多个 DataFrame 分别写入同一个 xlsx 的不同 sheet（Excel sheet 名最长 31 字符，自动截断）。
def excel_tables(tables: dict[str, pd.DataFrame], path: Path) -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in tables.items():
            frame.to_excel(writer, sheet_name=name[:31], index=False)
    return path


# 生成一个自包含的 HTML 报告：把若干 (章节标题, HTML 片段) 顺序拼入模板并写入 reports/<title>.html。
def html_report(title: str, sections: list[tuple[str, str]]) -> Path:
    body = "\n".join(f"<h2>{name}</h2>{content}" for name, content in sections)
    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{title}</title>
<style>
body {{ font-family: "Microsoft YaHei", sans-serif; margin: 32px; color: #111827; }}
table {{ border-collapse: collapse; margin: 12px 0; font-size: 13px; }}
th, td {{ border: 1px solid #d1d5db; padding: 6px 10px; text-align: right; }}
th {{ background: #f3f4f6; }}
td:first-child, th:first-child {{ text-align: left; }}
img {{ max-width: 100%; border: 1px solid #e5e7eb; margin: 8px 0; }}
code {{ background: #f3f4f6; padding: 1px 4px; }}
</style></head><body><h1>{title}</h1>{body}</body></html>"""
    path = REPORTS / f"{title}.html"
    path.write_text(page, encoding="utf-8")
    return path


# 把 DataFrame 转成 HTML 表格字符串（不输出索引、带边框、内容做 HTML 转义）。
def frame_html(frame: pd.DataFrame) -> str:
    return frame.to_html(index=False, border=1, escape=True)


def main() -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    # sections/frontend_sections：HTML 报告的章节列表（标题, HTML 片段）；
    # tables/frontend_tables：Excel 各 sheet 的 DataFrame（键名即 sheet 名）。
    sections: list[tuple[str, str]] = []
    frontend_sections: list[tuple[str, str]] = []
    tables: dict[str, pd.DataFrame] = {}
    frontend_tables: dict[str, pd.DataFrame] = {}

    # 章节 1：测试环境信息（来自 prepare_environment.py 写出的 environment.json）。
    environment = load_json(Path("D:/tmp/jit-perf-env/environment.json")) or {}
    if environment:
        host = environment.get("host", {})
        tables["Environment"] = pd.DataFrame([{
            "platform": host.get("platform"),
            "python": host.get("python"),
            "cpuCount": host.get("cpuCount"),
            "ramGiB": round((host.get("ramTotalBytes") or 0) / 1073741824, 1),
            "fixtureSha256": environment.get("fixture", {}).get("sha256"),
        }])
        sections.append(("环境", frame_html(tables["Environment"])))

    # 章节 2：负载测试（warmup-10 预热 2 分钟 + load-10 正式 10 分钟，各 10 并发）。
    warmup = load_json(RESULTS / "warmup-10" / "metrics.json")
    load = load_json(RESULTS / "load-10" / "metrics.json")
    load_rows = []
    for phase, metrics in (("warmup-2m", warmup), ("load-10m", load)):
        if metrics:
            load_rows.extend(endpoint_rows(metrics, phase))
    if load_rows:
        tables["Load"] = pd.DataFrame(load_rows)
        sections.append(("负载测试（10 并发）", frame_html(tables["Load"])))
    if load:
        chart = load_chart(load)
        if chart:
            sections.append(("负载资源", f'<img src="charts/{chart.name}" alt="load resources">'))

    # 章节 3：压力测试阶梯表、吞吐—P95 曲线、资源曲线与撤压恢复结果。
    stress = load_json(RESULTS / "stress" / "summary.json")
    if stress:
        tables["Stress"] = pd.DataFrame(stress.get("rows", []))
        sections.append(("压力测试阶梯", frame_html(tables["Stress"])))
        sections.append(("压力曲线", f'<img src="charts/{stress_chart(stress).name}" alt="stress curve">'))
        sections.append(("压力资源", f'<img src="charts/{stress_resource_chart(stress).name}" alt="stress resources">'))
        sections.append(("撤压恢复", frame_html(pd.DataFrame([stress.get("recovery", {})]))))

    # 章节 4：瞬时并发三类场景汇总（去重任务/批次数、复用数、错误数、跨账号泄漏数）。
    burst = load_json(RESULTS / "burst" / "report.json")
    if burst:
        rows = []
        for key in ("sameFileImports", "sameAccountPredictions", "multiAccountPredictions"):
            item = burst.get(key, {})
            rows.append({
                "scenario": key,
                "requests": item.get("requests"),
                "statuses": item.get("statuses"),
                "distinctTasksOrBatches": item.get("distinctTaskIds") or item.get("distinctBatchIds"),
                "reusedTasks": item.get("reusedTasks"),
                "terminalStatuses": item.get("terminalStatuses"),
                "recordCounts": item.get("recordCounts"),
                "errors": len(item.get("errors") or []),
                "crossAccountLeaks": len(item.get("crossAccountLeaks") or []),
            })
        tables["Burst"] = pd.DataFrame(rows)
        sections.append(("瞬时并发", frame_html(tables["Burst"])))

    # 章节 5：异步导入负载（受理延迟、终态延迟、写入行数等）。
    imports = load_json(RESULTS / "import-load" / "report.json")
    if imports:
        row = {key: imports.get(key) for key in
               ("requests", "roundWallMs", "acceptanceMs", "terminalMs", "statuses",
                "terminalStatuses", "rowsWritten")}
        tables["Import"] = pd.DataFrame([row])
        sections.append(("异步导入", frame_html(tables["Import"])))

    # 章节 6：NFR-01 单模型 P95 表与柱状图。
    models = load_json(RESULTS / "nfr01" / "models.json")
    if models:
        tables["NFR01-Models"] = pd.DataFrame(models.get("models", []))
        sections.append(("NFR-01 单模型预测", frame_html(tables["NFR01-Models"])))
        sections.append(("NFR-01 模型 P95", f'<img src="charts/{models_chart(models).name}" alt="model p95">'))

    # 章节 7：NFR-01 1,853 条历史列表（单客户端 / 4 本地并发 / 旧版兼容端点）。
    history = load_json(RESULTS / "nfr01" / "history.json")
    if history:
        rows = [{
            "scene": "single-client",
            "elapsedMs": history.get("singleClient", {}).get("elapsedMs"),
            "records": history.get("singleClient", {}).get("records"),
            "complete": history.get("singleClient", {}).get("complete"),
        }, {
            "scene": "four-loopback-clients",
            "elapsedMs": history.get("localhostFourClients", {}).get("maxMs"),
            "records": history.get("records"),
            "complete": history.get("localhostFourClients", {}).get("allComplete"),
        }, {
            "scene": "legacy-review-batch",
            "elapsedMs": history.get("legacyReviewBatch", {}).get("elapsedMs"),
            "records": history.get("legacyReviewBatch", {}).get("records"),
            "complete": True,
        }]
        tables["NFR01-History"] = pd.DataFrame(rows)
        sections.append(("NFR-01 1,853 条列表", frame_html(tables["NFR01-History"])))

    # 章节 8：解释耗时拆分（推理 / 解释 / 带解释保存 / 不带解释保存的 P95 与均值差）。
    explanation = load_json(RESULTS / "nfr01" / "explanation.json")
    if explanation:
        rows = []
        for item in explanation.get("models", []):
            rows.append({
                "model": item["name"],
                "inferenceP95Ms": item["inference"]["p95Ms"],
                "explanationP95Ms": item["explanation"]["p95Ms"],
                "saveWithExplanationP95Ms": item["saveWithExplanation"]["p95Ms"],
                "saveWithoutExplanationP95Ms": item["saveWithoutExplanation"]["p95Ms"],
                "overheadMeanMs": item["explanationOverheadMeanMs"],
            })
        tables["Explanation"] = pd.DataFrame(rows)
        sections.append(("解释耗时拆分", frame_html(tables["Explanation"])))

    # 前端章节 1：前端核心指标表（FCP/LCP/TBT/CLS/TTFB/Load 映射自 frontend_perf.mjs 的 summary.json）
    # 与 LCP/TBT 图；并逐个场景读取 Lighthouse LHR 生成资源瀑布图与首屏关键请求表。
    frontend = load_json(RESULTS / "frontend" / "summary.json")
    if frontend:
        rows = []
        for item in frontend:
            rows.append({
                "page": item["scenario"],
                "preset": item["preset"],
                "score": item["metrics"]["performanceScore"],
                "FCP": item["metrics"]["firstContentfulPaintMs"],
                "LCP": item["metrics"]["largestContentfulPaintMs"],
                "TBT": item["metrics"]["totalBlockingTimeMs"],
                "CLS": item["metrics"]["cumulativeLayoutShift"],
                "TTFB": item["metrics"]["timeToFirstByteMs"],
                "Load": item["metrics"]["observedLoadMs"],
                "requests": item["requests"]["count"],
                "bytes": item["metrics"]["totalByteWeight"],
            })
        tables["Frontend"] = pd.DataFrame(rows)
        # Frontend 表只进前端 Excel/HTML，这里从服务端 tables 移到 frontend_tables。
        frontend_tables["Frontend"] = tables.pop("Frontend")
        frontend_sections.append(("前端核心指标", frame_html(frontend_tables["Frontend"])))
        frontend_sections.append(("前端 LCP/TBT", f'<img src="charts/{frontend_chart(frontend).name}" alt="frontend">'))
        for item in frontend:
            label = f"{item['scenario']}-{item['preset']}"
            waterfall = waterfall_chart(RESULTS / "frontend" / f"lighthouse-{label}.json", label)
            if waterfall:
                path, sequence = waterfall
                frontend_sections.append((f"资源瀑布 {label}",
                                          f'<img src="charts/{path.name}" alt="waterfall {label}">'))
                frontend_sections.append((f"首屏关键请求 {label}",
                                          frame_html(pd.DataFrame(sequence))))
    # 前端章节 2：接口瀑布摘要 —— 汇总每个页面每个 /api 路径的调用次数、最长耗时与超过 1 秒的调用数。
    api_rows = []
    for item in frontend:
        label = f"{item['scenario']}-{item['preset']}"
        grouped: dict[str, list[float]] = {}
        for call in item.get("requests", {}).get("api", []):
            path = call["url"].split("://", 1)[-1].split("/", 1)[-1].split("?")[0]
            grouped.setdefault(path, []).append(call["durationMs"])
        for path, durations in grouped.items():
            api_rows.append({
                "page": label,
                "api": path,
                "calls": len(durations),
                "maxMs": round(max(durations), 2),
                "overOneSecond": sum(1 for value in durations if value > 1000),
            })
    if api_rows:
        frontend_tables["API"] = pd.DataFrame(api_rows)
        frontend_sections.append(("接口瀑布摘要", frame_html(frontend_tables["API"])))

    # 前端章节 3：交互耗时（来自 frontend_interactions.mjs 的 interactions.json 中位数）。
    interactions = load_json(RESULTS / "frontend" / "interactions.json")
    if interactions:
        rows = [{
            "operation": "upload-accepted",
            "medianMs": interactions["upload"].get("acceptedMedianMs"),
        }, {
            "operation": "upload-completed-visible",
            "medianMs": interactions["upload"].get("completeMedianMs"),
        }, {
            "operation": "prediction-created",
            "medianMs": interactions["prediction"].get("createdMedianMs"),
        }, {
            "operation": "prediction-results-visible",
            "medianMs": interactions["prediction"].get("visibleMedianMs"),
        }]
        frontend_tables["Interaction"] = pd.DataFrame(rows)
        frontend_sections.append(("交互耗时", frame_html(frontend_tables["Interaction"])))

    # 写出两套 Excel 与两份 HTML 报告，并在终端打印每个 sheet 的行数。
    excel_tables(tables, REPORTS / "server-performance-metrics.xlsx")
    excel_tables(frontend_tables, REPORTS / "frontend-performance-metrics.xlsx")
    html_report("服务端性能测试报告", sections)
    html_report("前端性能测试报告", frontend_sections)
    print(json.dumps({"tables": {name: len(frame) for name, frame in tables.items()},
                      "reports": str(REPORTS)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
