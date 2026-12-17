"""从公开数据集 manifest 与可信本地训练产物只读复算统一交集评价。

用法示例（仓库根目录）：
  python backend/scripts/evaluate_rigor.py \
    --manifest <数据集 manifest.json> \
    --artifacts-root <可信本地产物根目录> \
    --identity <身份清单.json> \
    --repository <仓库 id> \
    --output <新的输出目录>

输出目录写入 rigor.json（指标、区间与配对基线）和 verification.json
（数据、切分、身份与模型摘要核对结果），不覆盖非空目录。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jit_baseline.errors import BaselineError
from jit_baseline.reports.rigor_identity import SPLIT_PRESET
from jit_baseline.reports.rigor_reproduction import run_reproduction, summary_view


def _check_output(path: Path) -> Path:
    if path.exists():
        if not path.is_dir():
            raise BaselineError("RIGOR_OUTPUT_INVALID", "输出路径已存在且不是目录")
        if any(path.iterdir()):
            raise BaselineError("RIGOR_OUTPUT_EXISTS", "输出目录非空，拒绝覆盖既有结果")
    return path


def _write_new_json(path: Path, payload: dict) -> None:
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    except FileExistsError as exc:
        raise BaselineError("RIGOR_OUTPUT_EXISTS", f"输出文件已存在：{path.name}") from exc


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True,
                        help="公开数据集 manifest JSON")
    parser.add_argument("--artifacts-root", type=Path, required=True,
                        help="可信本地训练产物根目录（含 artifactKey 子目录与 embeddings/codebert）")
    parser.add_argument("--identity", type=Path, required=True,
                        help="可信身份清单 JSON（multilanguage-jit-q3-identities-v1）")
    parser.add_argument("--repository", help="身份清单中的仓库 id；清单仅一个仓库时可省略")
    parser.add_argument("--output", type=Path, required=True,
                        help="新的输出目录；已存在且非空时拒绝覆盖")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--runs", type=int, default=1000)
    parser.add_argument("--split-preset", default=SPLIT_PRESET)
    args = parser.parse_args(argv)
    try:
        output = _check_output(args.output)
        result = run_reproduction(
            manifest_path=args.manifest,
            artifacts_root=args.artifacts_root,
            identity_path=args.identity,
            repository_id=args.repository,
            seed=args.seed,
            runs=args.runs,
            split_preset=args.split_preset,
        )
        output.mkdir(parents=True, exist_ok=True)
        _write_new_json(output / "rigor.json", result["rigor"])
        _write_new_json(output / "verification.json", result["verification"])
    except BaselineError as exc:
        print(f"[{exc.code}] {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary_view(result["rigor"]), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
