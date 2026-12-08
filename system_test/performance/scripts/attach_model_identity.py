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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def artifact_directory(context: dict, model: dict) -> Path:
    root = Path(context["artifactRoot"])
    if model["schema"] == "openstack-six-v1":
        name = "baseline" if model["method"] == "logistic-regression-l2-v1" else model["method"]
        return root / name
    return root / f"jit-current-v2-pooled-{model['method']}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", type=Path, default=Path("D:/tmp/jit-perf-env/context.json"))
    options = parser.parse_args()
    context = json.loads(options.context.read_text(encoding="utf-8"))
    report = json.loads((RESULTS / "models.json").read_text(encoding="utf-8"))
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
