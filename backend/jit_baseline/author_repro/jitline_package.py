"""部署可信 JITLine 权重并复核线上推理与固定离线样本的一致性。"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
from scipy.sparse import load_npz, save_npz

from ..errors import BaselineError
from . import jitline
from .catalog import digest, verify_material

METHOD = "jitline-java-trial-v1"
INPUT_SCHEMA = "jitline-git-java-v1"
LOCAL_METHOD = "jitline-multilanguage-trial-v1"
USER_METHOD = "jitline-user-v1"
LOCAL_SCHEMA = "jitline-git-multilanguage-v1"
SCHEMAS = {METHOD: INPUT_SCHEMA, LOCAL_METHOD: LOCAL_SCHEMA, USER_METHOD: LOCAL_SCHEMA}
NAME = "JITLine · Java 试用"
USER_NAME = "JITLine · 我的训练"
MANIFEST = "jitline-package.json"
WEIGHTS = "model.joblib"
BACKGROUND = "lime-background.npz"
SOURCE_WEIGHT_SHA256 = "b24ffbddf0f560be64c66676638c9635c187c45d24e2297ed8787935cd9194af"
EXPLANATION = {"kind": "lime-token-contribution", "seed": 42, "samples": 512,
               "backgroundRows": 256, "aggregation": "sum-positive-token-weights",
               "discretizeContinuous": False, "randomStateScope": "commit"}
LIMITATIONS = ["训练使用 JIT-Fine 固定 Java 数据。线上历史特征来自平台 Git 采集，属于迁移试用。",
               "LIME 解释的是当前模型的局部近似。行分用于排序。"]


def added_code(lines):
    """统一仓库训练与固定 PR 的新增行输入。"""
    tokens = {prepared for line in lines if (prepared := jitline.preprocess_code_line(line))}
    return " \n ".join(sorted(tokens))


def _versions():
    return {name: version(name) for name in ("scikit-learn", "lime", "numpy", "scipy", "joblib")}


def _weights(value):
    bundle = joblib.load(io.BytesIO(value))
    vectorizer, model = bundle["vectorizer"], bundle["model"]
    names = [*vectorizer.get_feature_names_out(), *jitline.METRIC_FEATURES]
    if (bundle["metrics"] != jitline.METRIC_FEATURES or bundle["featureNames"] != names
            or model.n_features_in_ != len(names) or list(model.classes_) != [0, 1]):
        raise BaselineError("ARTIFACT_INVALID", "JITLine 词表、特征顺序或分类类别不匹配")
    return vectorizer, model, names


def prepare(source: Path, target: Path):
    """从已固定的本地训练运行重建背景。服务部署不需要训练材料。"""
    value = (source / WEIGHTS).read_bytes()
    if hashlib.sha256(value).hexdigest() != SOURCE_WEIGHT_SHA256:
        raise BaselineError("INTEGRITY_ERROR", "JITLine 源权重哈希不匹配")
    material = verify_material("jit-fine-jit-defect4j")
    if not material["available"]:
        raise BaselineError("AUTHOR_MATERIAL_MISSING", "缺少已校验的 Java 训练材料")
    vectorizer, model, feature_names = _weights(value)
    train, test, _ = jitline.load_jitline()
    background = jitline.sample_background(jitline.input_matrix(vectorizer, train), EXPLANATION["seed"])
    parity = verify_offline(source, vectorizer, model, feature_names, background, test)
    target.mkdir(parents=True, exist_ok=False)
    (target / WEIGHTS).write_bytes(value)
    save_npz(target / BACKGROUND, background)
    manifest = {"format": METHOD, "inputSchema": INPUT_SCHEMA, "features": jitline.METRIC_FEATURES,
                "dataset": {"variant": "jitfine-baseline", "materialSha256": material["hashes"],
                            "trainingRows": len(train)},
                "dependencies": _versions(), "explanation": EXPLANATION,
                "files": {name: digest(target / name) for name in (WEIGHTS, BACKGROUND)}}
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"manifestSha256": digest(target / MANIFEST), **parity}


def verify_offline(source, vectorizer, model, names, background, test):
    def records(name):
        return [json.loads(line) for line in (source / name).read_text(encoding="utf-8").splitlines()]

    saved = records("predictions.jsonl")
    by_id = {row["id"]: row for row in test}
    candidates = records("line-predictions.jsonl")
    first = candidates[0]["commitId"]
    original = next(row["score"] for row in saved if row["commitId"] == first)
    row = jitline.input_matrix(vectorizer, [by_id[first]])
    score = float(model.predict_proba(row)[0, 1])
    explainer = jitline.make_explainer(background, names, EXPLANATION["seed"])
    weights = jitline._explain_lines(model, explainer, row.toarray()[0], num_samples=EXPLANATION["samples"])
    lines = [line for line in candidates if line["commitId"] == first]
    expected = {(line["path"], line["idx"], line["tokenPosition"], line["token"]): line["weight"]
                for line in records("token-line-map.jsonl") if line["commitId"] == first}
    actual, line_delta = {}, 0.0
    for line in lines:
        contributions = jitline.token_contributions(line["text"], weights)
        line_delta = max(line_delta, abs(line["lineScore"] - sum(w for _, _, w in contributions if w > 0)))
        for position, token, weight in contributions:
            actual[line["path"], line["idx"], position, token] = weight
    token_delta = max((abs(actual[key] - expected[key]) for key in expected.keys() & actual.keys()), default=0.0)
    if actual.keys() != expected.keys() or max(abs(score - original), line_delta, token_delta) > 1e-8:
        raise BaselineError("INTEGRITY_ERROR", "JITLine 重建背景未通过离线数值对照")
    return {"offlineCommit": first, "commitScore": score, "comparedLines": len(lines),
            "comparedTokenContributions": len(actual), "maxLineDelta": line_delta, "maxTokenDelta": token_delta}


def load(directory, manifest_sha256):
    try:
        raw_manifest = (directory / MANIFEST).read_bytes()
        if hashlib.sha256(raw_manifest).hexdigest() != manifest_sha256:
            raise BaselineError("INTEGRITY_ERROR", "JITLine 产物清单与登记摘要不匹配")
        manifest = json.loads(raw_manifest)
        method = manifest["format"]
        if (method not in SCHEMAS or manifest["inputSchema"] != SCHEMAS[method]
                or manifest["features"] != jitline.METRIC_FEATURES or manifest["explanation"] != EXPLANATION
                or set(manifest["files"]) != {WEIGHTS, BACKGROUND}
                or (method == METHOD and manifest["files"][WEIGHTS] != SOURCE_WEIGHT_SHA256)):
            raise BaselineError("ARTIFACT_INVALID", "JITLine 产物契约不匹配")
        if method in (LOCAL_METHOD, USER_METHOD):
            from ..multilang_languages import SUPPORTED_LANGUAGES

            languages = manifest['languages']
            datasets = manifest['dataset']['sources']
            if (not isinstance(languages, list) or not languages or len(languages) != len(set(languages))
                    or not set(languages).issubset(SUPPORTED_LANGUAGES)
                    or set(datasets) != set(languages) or any(source['trainPositives'] < 1 for source in datasets.values())):
                raise BaselineError('ARTIFACT_INVALID', 'JITLine 试用语言与训练来源不匹配')
        if manifest["dependencies"] != _versions():
            raise BaselineError("MODEL_NOT_READY", "JITLine 运行依赖版本与产物清单不一致")
        values = {name: (directory / name).read_bytes() for name in (WEIGHTS, BACKGROUND)}
        if any(hashlib.sha256(value).hexdigest() != manifest["files"][name] for name, value in values.items()):
            raise BaselineError("INTEGRITY_ERROR", "JITLine 模型或背景摘要不匹配")
        vectorizer, model, names = _weights(values[WEIGHTS])
        background = load_npz(io.BytesIO(values[BACKGROUND])).tocsr()
        if background.shape != (EXPLANATION["backgroundRows"], len(names)) or not np.isfinite(background.data).all():
            raise BaselineError("ARTIFACT_INVALID", "JITLine LIME 背景与特征不匹配")
    except BaselineError:
        raise
    except FileNotFoundError as exc:
        raise BaselineError("ARTIFACT_UNAVAILABLE", "缺少已登记的 JITLine 产物") from exc
    except (OSError, ValueError, TypeError, KeyError, ImportError) as exc:
        raise BaselineError("ARTIFACT_INVALID", "JITLine 产物不可读，请维护者检查部署与依赖") from exc
    return vectorizer, model, names, background, manifest


def predict(bundle, commits):
    vectorizer, model, names, background, manifest = bundle
    local = manifest['format'] in (LOCAL_METHOD, USER_METHOD)
    matrix = jitline.input_matrix(vectorizer, commits)
    if not np.isfinite(matrix.data).all():
        raise BaselineError("INPUT_INVALID", "JITLine 输入包含非有限数值")
    scores = model.predict_proba(matrix)[:, 1]
    for index, (commit, score) in enumerate(zip(commits, scores, strict=True)):
        explainer = jitline.make_explainer(background, names, EXPLANATION["seed"])
        with np.errstate(over="raise", invalid="raise"):
            weights = jitline._explain_lines(model, explainer, matrix[index].toarray()[0],
                                             num_samples=EXPLANATION["samples"])
        if not all(math.isfinite(weight) for weight in weights.values()):
            raise BaselineError("MODEL_NOT_READY", "JITLine 未能生成有效的词元贡献")
        lines = []
        for line in commit["lines"]:
            if local and line['side'] != 'head':
                continue
            contributions = jitline.token_contributions(line["text"], weights)
            row = dict(line, score=sum(w for _, _, w in contributions if w > 0),
                       tokens=[{"position": p, "token": t, "weight": w} for p, t, w in contributions])
            if local and not contributions:
                row.update(score=None, reason='no-token-contribution')
            lines.append(row)
        output = {"commitId": commit["id"], "score": float(score), "lines": lines}
        if local:
            output['coverage'] = {'candidates': len(lines), 'covered': sum(line['score'] is not None for line in lines)}
        yield output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    packing = sub.add_parser("prepare")
    packing.add_argument("source", type=Path)
    packing.add_argument("target", type=Path)
    training = sub.add_parser("train-local")
    training.add_argument("target", type=Path)
    training.add_argument("languages", nargs="+")
    registering = sub.add_parser("register")
    registering.add_argument("--database", type=Path, required=True)
    registering.add_argument("--artifact-root", type=Path, required=True)
    registering.add_argument("--key", required=True)
    registering.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    if args.action == "prepare":
        result = prepare(args.source, args.target)
    elif args.action == 'train-local':
        from .jitline_training import train_package

        result = train_package(args.target, args.languages)
    else:
        from ..catalog import ModelCatalog
        from ..catalog_storage import CatalogStorage

        result = ModelCatalog(CatalogStorage(args.database), args.artifact_root).register_jitline(
            args.key, args.manifest_sha256)
    print(json.dumps(result, ensure_ascii=False, default=lambda value: value.item()))


if __name__ == "__main__":
    main()
