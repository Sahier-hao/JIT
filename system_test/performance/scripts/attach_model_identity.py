# ============================================================================
# 【中文导读】给 NFR-01 模型结果补充“注册运行身份 + 合法输入来源”
# ----------------------------------------------------------------------------
# 用途：
#   NFR-01 模型时延报告除了展示名，还需要每个模型的业务运行身份与合法输入来源：
#     1) 只读打开隔离 catalog.sqlite3，查询 model_version 表的 id / run_id /
#        payload_json，提取 artifactRunId、artifactDatasetVersion、featureSchema、
#        jsonPredictionSupported，写入 results/nfr01/models.json 的每个模型条目；
#     2) 按模型所在 artifact 目录找到冻结的 test-input.json，记录相对路径
#        sampleSource、SHA-256（sampleSha256）与记录数 sampleRecords；
#     3) 用包含新增字段的列集合重写 results/nfr01/models.csv。
#
# 所属环节：
#   NFR-01 模型时延测试的后处理步骤，在 combine_nfr.py 生成 models.json 之后运行。
#
# 依赖库：
#   Python 标准库（sqlite3 / hashlib / csv / json）。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/attach_model_identity.py \
#     --context <TMP>/jit-perf-env/context.json
#
# 输出物：
#   原地更新 system_test/performance/results/nfr01/models.json 与 models.csv。
# ============================================================================
"""Attach registered run identity and legal-sample provenance to NFR results.

The NFR model report needs the model's business run identity and the exact
legal input source, not only the display name. This script reads the isolated
catalog (read-only) and the frozen ``test-input.json`` hash for every model.

Usage:
    python attach_model_identity.py --context <context.json>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "nfr01"


# 计算整个文件的 SHA-256 十六进制摘要（test-input.json 体积很小，可一次读入）。
def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# 根据模型的特征 schema 与方法名推算其在 artifactRoot 下的目录：
#   openstack-six-v1：逻辑回归落在 baseline 目录，其余方法落在同名方法目录；
#   current-v2：统一落在 jit-current-v2-pooled-<method> 目录。
def artifact_directory(context: dict, model: dict) -> Path:
    root = Path(context["artifactRoot"])
    if model["schema"] == "openstack-six-v1":
        name = "baseline" if model["method"] == "logistic-regression-l2-v1" else model["method"]
        return root / name
    return root / f"jit-current-v2-pooled-{model['method']}"


def main() -> None:
    # 参数：--context 指向 provision.py 生成的 context.json（提供 database 与 artifactRoot 路径）。
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    # 读取 combine_nfr.py 生成的模型汇总，随后原地补字段。
    report = json.loads((RESULTS / "models.json").read_text(encoding="utf-8"))
    # 只读查询隔离 catalog 的 model_version 表，建立 modelId -> 运行身份 的映射。
    connection = sqlite3.connect(Path(context["database"]))
    connection.row_factory = sqlite3.Row
    identities = {}
    for row in connection.execute("SELECT id, run_id, payload_json FROM model_version"):
        payload = json.loads(row["payload_json"])
        identities[row["id"]] = {
            "runId": row["run_id"],
            "artifactRunId": payload.get("artifactRunId"),
            "artifactDatasetVersion": payload.get("artifactDatasetVersion"),
            "featureSchema": payload.get("featureSchema"),
            "jsonPredictionSupported": payload.get("jsonPredictionSupported"),
        }
    connection.close()
    # 逐个模型写入运行身份与合法输入样本信息（相对 artifactRoot 的路径、哈希、记录数）。
    for model in report["models"]:
        identity = identities.get(model["modelId"], {})
        model.update(identity)
        directory = artifact_directory(context, model)
        sample = directory / "test-input.json"
        model["sampleSource"] = str(sample.relative_to(Path(context["artifactRoot"]))).replace("\\", "/")
        model["sampleSha256"] = _sha256(sample) if sample.is_file() else None
        model["sampleRecords"] = len(json.loads(sample.read_text(encoding="utf-8"))["records"]) if sample.is_file() else 0
    (RESULTS / "models.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # 重写 CSV，列集合包含 runId / artifactDatasetVersion / sampleSource / sampleSha256 等新增字段。
    import csv
    fields = ["modelId", "name", "method", "schema", "runId", "artifactDatasetVersion",
              "samples", "failures", "coldStartMs", "p95Ms", "p99Ms", "meetsThreshold",
              "protocol", "sampleSource", "sampleSha256"]
    with (RESULTS / "models.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for model in report["models"]:
            writer.writerow({key: model.get(key) for key in fields})
    print(json.dumps({"models": len(report["models"]),
                      "withRunId": sum(1 for item in report["models"] if item.get("runId")),
                      "withSample": sum(1 for item in report["models"] if item.get("sampleSha256"))},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
