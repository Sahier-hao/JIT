"""从本地 Git 提交范围执行真实特征采集、模型推理和检查报告生成。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .. import candidate as candidate_rules
from ..catalog_storage import utc_now
from ..errors import BaselineError
from ..schemas import resolve
from . import attribution, collect, explanations
from .explanation_input import ExplanationInput


class CommitAnalysisError(BaselineError):
    def __init__(self, code, message, exit_code=1):
        super().__init__(code, message)
        self.exit_code = exit_code


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _commit_feature_names():
    return frozenset(resolve(collect.SCHEMA_NAME).in_model_names())


def compatible_models(catalog):
    """列出可由提交检查直接使用的真实模型。

    表格模型只返回目录库状态为 ready、当前启用且所有入模字段都能由提交采集
    生成的模型；语义模型按目录库登记的 schema 追加（本地提交链路提供提交分，
    JIT-Smart/JIT-Fine/JITLine 另提供行级证据；CodeBERT 需要本机编码器与依赖）。
    产物加载、schema 校验或本地运行依赖不满足时跳过，不猜测、不回退到其他模型。
    """
    from . import commit_analysis_trial as trial
    from .catalog import JITLINE_SCHEMAS, PR_TRIAL_SCHEMAS

    required = _commit_feature_names()
    result = []
    for saved in catalog.registered_models(state="ready"):
        if not saved.get("enabled"):
            continue
        model_id = saved.get("modelId")
        if not model_id:
            continue
        schema_version = saved.get("featureSchemaVersion")
        if schema_version in JITLINE_SCHEMAS:
            declared = saved.get("languages")
            if not isinstance(declared, list) or not declared:
                declared = ["java"] if schema_version == "jitline-git-java-v1" else []
            result.append({
                "modelId": model_id,
                "name": saved.get("name"),
                "method": saved.get("method") or saved.get("artifactModelId"),
                "featureSchema": schema_version,
                "isDefault": bool(saved.get("isDefault")),
                "runId": saved.get("artifactRunId") or saved.get("runId"),
                "capability": "commit-score+lime-line-evidence",
                "languages": list(declared),
            })
            continue
        if schema_version in PR_TRIAL_SCHEMAS:
            if trial.local_availability_reason(schema_version) is not None:
                continue
            declared = saved.get("languages")
            if not isinstance(declared, list) or not declared or not all(
                isinstance(item, str) and item for item in declared
            ):
                declared = ["java"] if schema_version.endswith("-java-v1") else []
            result.append({
                "modelId": model_id,
                "name": saved.get("name"),
                "method": saved.get("method") or saved.get("artifactModelId"),
                "featureSchema": schema_version,
                "isDefault": bool(saved.get("isDefault")),
                "runId": saved.get("artifactRunId") or saved.get("runId"),
                "capability": trial.CAPABILITIES.get(schema_version, "commit-score"),
                "languages": list(declared),
            })
            continue
        try:
            snapshot, payload = catalog.load_model(model_id)
        except BaselineError:
            continue
        if snapshot.schema.name not in (collect.SCHEMA_NAME, collect.LEGACY_SCHEMA_NAME):
            continue
        if snapshot.schema.semantic is not None:
            continue
        if not set(snapshot.schema.in_model_names()).issubset(required):
            continue
        result.append({
            "modelId": model_id,
            "name": payload.get("name"),
            "method": payload.get("method")
            or snapshot.manifest.get("config", {}).get("algorithmVersion"),
            "featureSchema": snapshot.schema.name,
            "isDefault": bool(saved.get("isDefault")),
            "runId": payload.get("artifactRunId") or snapshot.manifest.get("runId"),
        })
    result.sort(key=lambda item: (not item["isDefault"], item["name"] or "", item["modelId"]))
    return result


def _git(repo, args, code="REPOSITORY_UNAVAILABLE", message="Git 命令失败", exit_code=4):
    result = collect._run(repo, args, check=False)
    if result.returncode != 0:
        raise CommitAnalysisError(code, message, exit_code)
    return result.stdout


def resolve_range(repo_path, base, head_ref):
    repo = collect.repository(repo_path)
    head_result = collect._run(repo, ["rev-parse", "--verify", f"{head_ref}^{{commit}}"], check=False)
    if head_result.returncode != 0:
        raise CommitAnalysisError("IDENTITY_MISMATCH", f"目标提交不可用：{head_ref}", 3)
    head_sha = head_result.stdout.strip()
    base_result = collect._run(repo, ["rev-parse", "--verify", f"{base}^{{commit}}"], check=False)
    if base_result.returncode != 0:
        raise CommitAnalysisError("IDENTITY_MISMATCH", f"基准提交不可用：{base}", 3)
    base_sha = base_result.stdout.strip()
    ancestor = collect._run(repo, ["merge-base", "--is-ancestor", base_sha, head_sha], check=False)
    if ancestor.returncode != 0:
        raise CommitAnalysisError("IDENTITY_MISMATCH", "基准提交不是目标提交的祖先", 3)
    if base_sha == head_sha:
        raise CommitAnalysisError("NO_CHANGES", "基准与目标相同，没有可分析的提交", 2)
    ids = [line.strip() for line in _git(
        repo, ["rev-list", "--no-merges", "--reverse", f"{base_sha}..{head_sha}"]).splitlines()
        if line.strip()]
    if not ids:
        raise CommitAnalysisError("NO_CHANGES", "范围内没有可分析的提交", 2)
    return repo, base_sha, head_sha, ids


def _features_from_entries(entries, wanted, *, schema=collect.SCHEMA_NAME):
    """沿第一父链重建历史状态，只为指定提交计算真实 Kamei 特征。"""
    remaining = {commit["id"]: 0 for commit in entries}
    for commit in entries:
        if commit["parents"] and commit["parents"][0] in remaining:
            remaining[commit["parents"][0]] += 1
    states = {}

    def take(parent):
        if parent not in states:
            return collect._History()
        if remaining[parent] > 1:
            remaining[parent] -= 1
            return states[parent].clone()
        remaining[parent] -= 1
        return states.pop(parent)

    records = []
    for commit in entries:
        parent = commit["parents"][0] if commit["parents"] else None
        state = take(parent) if parent is not None else collect._History()
        if len(commit["parents"]) > 1:
            states[commit["id"]] = state
            if remaining[commit["id"]] == 0:
                states.pop(commit["id"], None)
            continue
        if commit["id"] in wanted and commit["files"]:
            metrics = state.features(commit, schema=schema)
            metrics.pop("_negativeFileAges", None)
            records.append({
                "id": commit["id"], "epoch": commit["epoch"],
                "time": commit["time"].isoformat(timespec="seconds").replace("+00:00", "Z"),
                "subject": commit["subject"], "authorName": commit["author"],
                "filePaths": [item["path"] for item in commit["files"]],
                "metrics": metrics,
            })
        state.advance(commit)
        states[commit["id"]] = state
        if remaining[commit["id"]] == 0:
            states.pop(commit["id"], None)
    records.sort(key=lambda item: item["epoch"])
    return records


def collect_features(repo, head_sha, wanted, *, schema=collect.SCHEMA_NAME):
    """沿第一父链重建历史状态，只为指定提交计算真实 Kamei 特征。"""
    entries, unparsed = collect._entries(repo, head_sha)
    return _features_from_entries(entries, wanted, schema=schema), unparsed


def _candidate_coverage(repo, head_sha, paths, limit=50):
    analyzed, skipped, items = [], [], []
    rule_sets = {}
    for path in paths[:limit]:
        analyzer = candidate_rules.analyzer_for(path)
        if analyzer is None:
            skipped.append({"path": path, "reason": "unsupported-language"})
            continue
        result = collect._run(repo, ["show", f"{head_sha}:{path}"], check=False)
        if result.returncode != 0:
            skipped.append({"path": path, "reason": "content-unavailable"})
            continue
        found, error = candidate_rules.analyze(path, "head", result.stdout)
        if error:
            skipped.append({"path": path, "reason": error})
            continue
        analyzed.append(path)
        rule_sets[(analyzer["analyzerVersion"], analyzer["ruleVersion"])] = {
            "analyzerVersion": analyzer["analyzerVersion"],
            "ruleVersion": analyzer["ruleVersion"],
            "language": analyzer["language"],
            "status": "current",
        }
        items.extend(dict(item, suggestion=candidate_rules.suggestion(item)) for item in found)
    if len(paths) > limit:
        skipped.append({"path": f"<{len(paths) - limit} more>", "reason": "limit-exceeded"})
    return {"analyzed": analyzed, "skipped": skipped, "candidates": items,
            "ruleSets": list(rule_sets.values()), "side": "head"}


def _not_supported(reason):
    return {"status": "not-supported", "method": None, "items": [],
            "summary": f"{reason} 提交级预测分数仍然有效。"}


def _single_commit_line_evidence(repo, record):
    if len(record.get("filePaths") or []) != 1:
        return {
            "status": "not-available",
            "reason": "单提交多文件时不自动选择行级模型证据",
            "researchScore": None,
            "researchScoreLabel": "研究排序分，不是缺陷概率",
            "contributions": [],
            "lines": [],
        }
    from ..services.commit_line_evidence import commit_line_evidence

    path = record["filePaths"][0]
    result = commit_line_evidence(
        {"url": str(repo), "displayName": Path(repo).name},
        record["id"],
        path,
        allow_local=True,
    )
    if result.get("status") != "supported" or not result.get("lines"):
        return {
            "status": "not-available",
            "reason": result.get("reason") or result.get("status"),
            "researchScore": None,
            "researchScoreLabel": "研究排序分，不是缺陷概率",
            "contributions": [],
            "lines": [],
        }
    ranked = sorted(result["lines"], key=lambda item: item["score"], reverse=True)
    lead = ranked[0]
    coverage = result.get("coverage") or {}
    return {
        "status": "available",
        "reason": None,
        "researchScore": lead["score"],
        "researchScoreLabel": "研究排序分，不是缺陷概率",
        "researchScoreKind": "uncalibrated-research-ranking",
        "language": result.get("language"),
        "languageCoverage": coverage,
        "supportedLanguages": coverage.get("supportedLanguages") or [],
        "locationSource": "fixed-commit-patch",
        "location": {
            "kind": "fixed-commit-patch",
            "commitId": record["id"],
            "path": path,
            "side": "head",
        },
        "attribution": result.get("attribution"),
        "artifactSha256": result.get("artifactSha256"),
        "caveats": list(result.get("caveats") or []),
        "model": result.get("model"),
        "contributions": [
            {
                "feature": item["feature"],
                "value": item.get("value", 0),
                "baseline": item.get("baseline", 0),
                "delta": item["contribution"],
                "direction": "increases" if item["contribution"] > 0 else "decreases",
            }
            for item in lead.get("contributions", [])[:5]
        ],
        "lines": ranked,
    }


def _commit_explanations(catalog, model_id, payload, snapshot, names, records,
                         method_ids):
    """Generate selected methods independently; one failure never changes a score."""
    from .model import predict_risks

    baseline, background, partition_ids = {}, None, None
    dataset_version = payload.get("artifactDatasetVersion")
    store = getattr(catalog, "store", None)
    note = None
    try:
        info = catalog.feature_baseline(model_id, names, dataset_version=dataset_version)
        partition_ids = info['trainingIds'] or None
        if store is not None and dataset_version:
            baseline = info['means']
            rows = []
            for commit_id in list(dict.fromkeys(partition_ids or []))[:64]:
                saved = store.commit(dataset_version, commit_id)
                if saved is None:
                    continue
                try:
                    rows.append([saved["features"][name] for name in names])
                except (KeyError, TypeError):
                    continue
            background = rows or None
        if not baseline:
            note = "训练分区基线不可用，缺失字段按零基线计算。"
        elif any(name not in baseline for name in names):
            note = "部分字段缺少训练分区均值，缺失字段按零基线计算。"
    except Exception:
        note = "训练分区基线不可用，缺失字段按零基线计算。"

    selected = []
    for method_id in method_ids:
        try:
            selected.append(explanations.require_applicable(
                method_id, snapshot.schema.name, snapshot.model,
            ))
        except BaselineError as exc:
            raise CommitAnalysisError(
                exc.code,
                f"所选解释方法不可用：{exc}",
                5,
            ) from exc

    result = {}
    for record in records:
        values = record["features"]
        current = float(predict_risks(
            snapshot.model,
            [{"features": values}],
            snapshot.schema,
        )[0])

        def predict(vector):
            return predict_risks(
                snapshot.model,
                [{"features": vector}],
                snapshot.schema,
            )[0]

        adapter = ExplanationInput(
            snapshot.model,
            names,
            values,
            baseline,
            background=background,
        )
        generated = []
        for declaration in selected:
            method_id = declaration["method"]
            try:
                if method_id == explanations.LINEAR_METHOD:
                    explained = explanations.linear_logodds(
                        snapshot.model, values, baseline, names,
                    )
                    stable = explanations.linear_stability(
                        snapshot.model, values, baseline, names,
                    )
                elif method_id == explanations.LIME_METHOD:
                    explained = explanations.lime_tabular(adapter)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.lime_tabular(
                            ExplanationInput(
                                snapshot.model, names, perturbed, baseline,
                                background=background,
                            )
                        ),
                        adapter,
                    )
                elif method_id == explanations.TREE_SHAP_METHOD:
                    explained = explanations.tree_shap(adapter)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.tree_shap(
                            ExplanationInput(
                                snapshot.model, names, perturbed, baseline,
                                background=background,
                            )
                        ),
                        adapter,
                    )
                elif method_id == explanations.INTEGRATED_GRADIENTS_METHOD:
                    explained = explanations.integrated_gradients(adapter)
                    stable = explanations.contribution_stability(
                        lambda perturbed: explanations.integrated_gradients(
                            ExplanationInput(
                                snapshot.model, names, perturbed, baseline,
                            )
                        ),
                        adapter,
                    )
                else:
                    explained = attribution.explain(
                        predict, values, baseline, names,
                    )
                    stable = attribution.stability(
                        predict, values, baseline, names,
                    )
                explanations.validate_explanation(declaration, {
                    **explained,
                    "currentOutput": explained.get("currentOutput", current),
                    "baselineOutput": explained.get("baselineOutput", 0.0),
                })
                summary = explained["summary"]
                if note:
                    summary = f"{summary}（{note}）"
                generated.append({
                    "status": "supported",
                    "method": method_id,
                    "unit": declaration["unit"],
                    "items": explained["items"],
                    "summary": summary,
                    "featureSummary": explanations.feature_summary(
                        explained["items"], declaration["unit"], stable,
                    ),
                    "contributionTotal": explained.get("contributionTotal"),
                    "currentOutput": explained.get("currentOutput", current),
                    "baselineOutput": explained.get("baselineOutput", 0.0),
                    "baselineSource": explained.get("baselineSource") or (
                        "training-partition-mean"
                        if partition_ids and not any(
                            name not in baseline for name in names
                        )
                        else "mixed"
                    ),
                    "completeness": explained.get("completeness"),
                    "approximation": explained.get("approximation"),
                    "stability": stable,
                    "limitations": list(declaration["limitations"]),
                })
            except BaselineError as exc:
                generated.append({
                    "status": "not-supported",
                    "method": method_id,
                    "unit": declaration["unit"],
                    "items": [],
                    "summary": f"{exc} 提交级预测分数仍然有效。",
                    "featureSummary": None,
                    "reasonCode": exc.code,
                    "reason": str(exc),
                    "limitations": list(declaration["limitations"]),
                })
            except Exception:
                generated.append({
                    "status": "not-supported",
                    "method": method_id,
                    "unit": declaration["unit"],
                    "items": [],
                    "summary": "本次解释计算不可用。提交级预测分数仍然有效。",
                    "featureSummary": None,
                    "reasonCode": "EXPLANATION_FAILED",
                    "reason": "本次解释计算不可用。",
                    "limitations": list(declaration["limitations"]),
                })
        result[record["id"]] = generated
    return result


def _registered_identity(catalog, model_id):
    """读取已登记模型的只读身份，仅用于选择本地分析链路与声明语言。"""
    identity = getattr(catalog, "identity", None)
    if not callable(identity):
        return None
    try:
        view = identity(model_id)
    except BaselineError:
        return None
    return view if isinstance(view, dict) else None


def analyze(repo_path, base, head_ref, catalog, model_id, *, max_commits=200,
            max_candidate_files=50, methods=None):
    repo, base_sha, head_sha, ids = resolve_range(repo_path, base, head_ref)
    if len(ids) > max_commits:
        raise CommitAnalysisError(
            "INPUT_INVALID", f"范围内提交数 {len(ids)} 超过上限 {max_commits}", 4)
    from .catalog import JITLINE_SCHEMAS, PR_TRIAL_SCHEMAS, SEMANTIC_PR_SCHEMA

    registered = _registered_identity(catalog, model_id)
    schema_hint = registered.get("featureSchemaVersion") if registered else None
    if schema_hint in JITLINE_SCHEMAS:
        from .commit_analysis_jitline import analyze_jitline

        return analyze_jitline(
            repo, base_sha, head_sha, ids, catalog, model_id, schema_hint,
            max_candidate_files=max_candidate_files, identity=registered,
        )
    if schema_hint in PR_TRIAL_SCHEMAS:
        if schema_hint == SEMANTIC_PR_SCHEMA:
            from .commit_analysis_semantic import analyze_semantic

            return analyze_semantic(
                repo, base_sha, head_sha, ids, catalog, model_id, schema_hint,
                max_candidate_files=max_candidate_files, identity=registered,
            )
        from .commit_analysis_trial import analyze_pr_trial

        return analyze_pr_trial(
            repo, base_sha, head_sha, ids, catalog, model_id, schema_hint,
            max_candidate_files=max_candidate_files, identity=registered,
        )
    records, unparsed = collect_features(repo, head_sha, set(ids))
    if not records:
        raise CommitAnalysisError("NO_CHANGES", "范围内没有带文件改动的可分析提交", 2)
    try:
        snapshot, payload = catalog.load_model(model_id)
    except BaselineError as exc:
        raise CommitAnalysisError(getattr(exc, "code", "MODEL_UNAVAILABLE"),
                                  f"模型不可用：{exc}", 2) from exc
    names = list(snapshot.schema.in_model_names())
    missing = [name for name in names if name not in records[0]["metrics"]]
    if missing or snapshot.schema.semantic:
        raise CommitAnalysisError(
            "SCHEMA_UNSUPPORTED",
            f"模型特征 schema {snapshot.schema.name} 不能由提交采集直接生成", 5)
    for record in records:
        record["features"] = [record["metrics"][name] for name in names]
    method_ids = methods or [explanations.DEFAULT_METHOD]
    if not isinstance(method_ids, (list, tuple)) or not all(
        isinstance(item, str) and item for item in method_ids
    ):
        raise CommitAnalysisError("INPUT_INVALID", "解释方法列表无效", 4)
    method_ids = list(dict.fromkeys(method_ids))
    method_directory = explanations.applicable_methods(
        snapshot.schema.name, snapshot.model,
    )
    from .model import predict_risks
    risks = predict_risks(snapshot.model, records, snapshot.schema)
    explained_by_commit = _commit_explanations(
        catalog, model_id, payload, snapshot, names, records, method_ids,
    )
    line_by_commit = {}
    if len(records) == 1:
        try:
            line_by_commit[records[0]["id"]] = _single_commit_line_evidence(
                repo, records[0],
            )
        except Exception as exc:
            line_by_commit[records[0]["id"]] = {
                "status": "not-available",
                "reason": f"行级研究证据生成失败：{type(exc).__name__}",
                "researchScore": None,
                "researchScoreLabel": "研究排序分，不是缺陷概率",
                "contributions": [],
                "lines": [],
            }
    commits = [{
        "commitId": record["id"], "epoch": record["epoch"], "time": record["time"],
        "subject": record["subject"], "authorName": record["authorName"],
        "risk": float(risk), "addedLines": record["metrics"]["la"],
        "deletedLines": record["metrics"]["ld"], "files": record["metrics"]["nf"],
        "filePaths": record["filePaths"],
        "explanation": next(
            (
                item for item in explained_by_commit[record["id"]]
                if item["status"] == "supported"
            ),
            explained_by_commit[record["id"]][0] if explained_by_commit[record["id"]] else _not_supported(
                "所选方法均不可用。",
            ),
        ),
        "explanations": explained_by_commit[record["id"]],
        "lineEvidence": line_by_commit.get(record["id"], {
            "status": "not-available",
            "reason": "本报告未运行可用的行级研究模型；静态规则候选另行展示。",
            "researchScore": None,
            "researchScoreLabel": "研究排序分，不是缺陷概率",
            "contributions": [],
            "lines": [],
        }),
    } for record, risk in zip(records, risks, strict=True)]
    paths = sorted({path for record in records for path in record["filePaths"]})
    participants = _candidate_coverage(repo, head_sha, paths, max_candidate_files)
    fingerprint = _digest({"baseSha": base_sha, "headSha": head_sha,
                           "modelRunId": snapshot.manifest["runId"],
                           "commits": [item["commitId"] for item in commits]})
    for candidate in participants["candidates"]:
        candidate["evidenceKind"] = "rule"
        candidate["lineEvidenceStatus"] = "rule-only"
        candidate["researchScore"] = None
    body = {
        "format": "jit-commit-analysis-v2",
        "generatedAt": utc_now(),
        "analysisId": fingerprint[:16],
        "contentSha256": None,
        "repository": {"path": str(repo), "baseSha": base_sha, "headSha": head_sha,
                       "commitsInRange": len(ids)},
        "model": {
            "modelId": payload.get("modelId"),
            "name": payload.get("name"),
            "runId": snapshot.manifest["runId"],
            "method": snapshot.manifest["config"].get("algorithmVersion"),
            "featureSchema": snapshot.schema.name,
            "parameters": snapshot.manifest["config"].get("model"),
            "modelSha256": snapshot.summary.get("modelSha256"),
        },
        "methodDirectory": method_directory,
        "selectedMethods": method_ids,
        "explanationsStatus": (
            "supported" if any(
                item["status"] == "supported"
                for values in explained_by_commit.values()
                for item in values
            ) else "not-supported"
        ),
        "coverage": {"commitsTotal": len(ids), "commitsScored": len(commits),
                     "commitsWithoutChanges": len(ids) - len(commits),
                     "unparsedHistory": unparsed,
                     "candidateFiles": len(paths), "candidates": participants["analyzed"],
                     "candidatesSkipped": participants["skipped"], "ruleSets": participants["ruleSets"]},
        "commits": sorted(commits, key=lambda item: (-item["risk"], item["commitId"])),
        "candidates": participants["candidates"],
        "limitations": [
            "分数是提交级模型估计，不是缺陷概率，也不是行级定位。",
            "候选位置来自静态规则，与模型分数分属不同依据，不换算成行级概率。",
            "历史特征依赖第一父链；合并提交不进入评分。",
            "行级研究排序分（若提供）不是缺陷概率，也不与提交级特征贡献相加。",
            "报告默认不评论 PR、不阻断合并、不修改远端配置。",
        ],
    }
    body["contentSha256"] = _digest({key: value for key, value in body.items()
                                     if key not in ("generatedAt", "contentSha256")})
    return body


def write_report(report, output, markdown=None):
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    if markdown is not None:
        target = Path(markdown)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(markdown_report(report), encoding="utf-8")


def markdown_report(report):
    lines = [
        "# 提交范围检查报告",
        "",
        f"- 基准：`{report['repository']['baseSha']}`",
        f"- 目标：`{report['repository']['headSha']}`",
        f"- 模型：{report['model']['name']} · 运行 `{report['model']['runId']}`",
        f"- 覆盖：{report['coverage']['commitsScored']}/{report['coverage']['commitsTotal']} 个提交",
        f"- 解释方法：{', '.join(item['name'] for item in report.get('methodDirectory', []))}",
        "",
        "## 提交分数",
        "",
        "| 提交 | 分数 | 新增行 | 删除行 | 文件数 | 标题 |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in report["commits"]:
        lines.append(f"| `{item['commitId'][:12]}` | {item['risk']:.4f} | {item['addedLines']} | "
                     f"{item['deletedLines']} | {item['files']} | {(item['subject'] or '')[:80]} |")
    lines += ["", "## 提交解释", ""]
    for commit in report["commits"]:
        lines.append(f"### `{commit['commitId'][:12]}`")
        lines.append("")
        for explanation in commit.get("explanations", []):
            unit = explanation.get("unit") or "unavailable"
            lines.append(
                f"- {explanation.get('method')} · {unit} · {explanation.get('status')}："
                f"{explanation.get('summary') or '不可用'}"
            )
        lines.append("")
        line_status = commit.get("lineEvidence") or {}
        if line_status.get("status") != "available":
            lines.append(f"- 行级研究证据不可用：{line_status.get('reason') or '未运行行级研究模型'}")
            lines.append("")
        elif line_status.get("lines"):
            for item in line_status["lines"][:20]:
                lines.append(
                    f"- `{item.get('path')}:{item.get('line')}` 研究排序分 "
                    f"{float(item.get('score') or 0.0):.6f}（非缺陷概率）："
                    f"{str(item.get('text') or '')[:80]}"
                )
            lines.append("")
    if report["candidates"]:
        lines += ["", "## 静态候选", ""]
        for item in report["candidates"]:
            lines.append(f"- `{item['path']}:{item['line']}` {item['ruleId']} · {item['message']}")
    lines += ["", "## 限制", ""] + [f"- {item}" for item in report["limitations"]]
    return "\n".join(lines) + "\n"
