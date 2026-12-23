# ============================================================================
# 【中文导读】合并 NFR-01 各模型的单条预测测试结果（NFR-01 汇总步骤）
# ----------------------------------------------------------------------------
# 用途：
#   把分批跑出的 NFR-01 结果合并成一份可审阅报告：
#     - models-openstack.json / models-openstack-logistic.json：OpenStack 六字段
#       模型按 200 样本完整协议测得的结果，标注 protocol="full"；
#     - models-v2.json：current-v2 模型只测 20 样本的缩减协议，标注 protocol="reduced"
#       （原因：每次请求约 4.5 秒耗在训练分区基线查询上，200 样本/模型需 2 小时以上，
#        作为已记录的缺口 PERF-DEF-02 单独说明）。
#   合并后按 schema / method / name 排序，写 models.json 与 models.csv，并打印汇总：
#   模型数、达标/未达标数、完整/缩减协议数量、总请求数。
#
# 所属环节：
#   NFR-01 模型时延测试的汇总步骤；之后可运行 attach_model_identity.py 补充运行身份。
#
# 依赖库：
#   Python 标准库（json / csv）。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/combine_nfr.py
#
# 输出物：
#   system_test/performance/results/nfr01/models.json 与 models.csv。
# ============================================================================
"""Combine NFR-01 model runs into one reviewable report.

The OpenStack six-field models completed the full 200-sample protocol. The
current-v2 models are recorded separately at 20 samples because each request
spends about 4.5 seconds in the training-partition baseline query; 200 samples
per model would take more than two hours and is blocked as a documented gap.

Usage:
    python combine_nfr.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "nfr01"


# 读取 results/nfr01/<label>.json；文件不存在时返回 None，表示该来源本轮未测。
def load(label: str) -> dict[str, Any] | None:
    path = RESULTS / f"{label}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def main() -> None:
    # 三份输入：OpenStack 完整协议两批 + current-v2 缩减协议一批。
    openstack = load("models-openstack")
    logistic = load("models-openstack-logistic")
    v2 = load("models-v2")
    rows: list[dict[str, Any]] = []
    # 为每行补充 protocol（full / reduced）与中文/英文说明字段 protocolNote。
    for source, protocol in ((openstack, "full"), (logistic, "full"), (v2, "reduced")):
        if not source:
            continue
        for row in source.get("models", []):
            rows.append({
                **row,
                "protocol": protocol,
                "protocolNote": ("200 samples" if protocol == "full"
                                 else "20 samples; 200/模型预计 >2h，受基线查询缺陷阻塞"),
            })
    rows.sort(key=lambda item: (item["schema"], item["method"], item["name"]))
    report = {
        "kind": "nfr01-models",
        "sampledAt": "2026-12-08",
        "percentileMethod": "nearest-rank",
        "thresholdMs": 2000,
        "protocol": {
            "requiredSamplesPerModel": 200,
            "openstackModels": "complete",
            "currentV2Models": "reduced: 20 samples each; blocked by PERF-DEF-02",
        },
        "models": rows,
        "summary": {
            "models": len(rows),
            "passed": sum(1 for row in rows if row.get("meetsThreshold")),
            "failed": sum(1 for row in rows if not row.get("meetsThreshold")),
            "fullProtocol": sum(1 for row in rows if row.get("protocol") == "full"),
            "reducedProtocol": sum(1 for row in rows if row.get("protocol") == "reduced"),
            "totalRequests": sum(row.get("samples", 0) + row.get("failures", 0) for row in rows),
        },
    }
    (RESULTS / "models.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (RESULTS / "models.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "modelId", "name", "method", "schema", "samples", "failures",
            "coldStartMs", "meanMs", "p50Ms", "p95Ms", "p99Ms", "maxMs",
            "thresholdMs", "meetsThreshold", "protocol", "protocolNote",
        ])
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in writer.fieldnames})
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
