"""Registered, deterministic explanation methods for repository scores."""
import math

import numpy as np
from sklearn.linear_model import LogisticRegression

from ..errors import BaselineError

DEFAULT_METHOD = "occlusion-mean-v1"
LINEAR_METHOD = "linear-logodds-v1"
LIME_METHOD = "lime-tabular-v1"
TREE_SHAP_METHOD = "tree-shap-v1"
INTEGRATED_GRADIENTS_METHOD = "integrated-gradients-v1"
SEMANTIC_BLOCK_METHOD = "semantic-block-v1"
TOP_K = 5
_ZERO = 1e-12
LIME_SEED = 2026
LIME_BACKGROUND_SAMPLES = 64
LIME_NUM_SAMPLES = 2400
IG_STEPS = 32
IG_TOLERANCE = 1e-3
UNITS = frozenset(("probability", "logit", "local-weight", "gradient"))
_REPOSITORY_SCHEMAS = frozenset(("openstack-six-v1", "kamei14-git-v1", "kamei14-git-v2"))

_TREE_MODELS = ("decision-tree", "random-forest", "gradient-boosting")
_DEEP_MODELS = (
    "torch-mlp",
    "torch-tabular-resnet",
    "torch-ft-transformer",
    "torch-wide-deep",
)

METHODS = {
    DEFAULT_METHOD: {
        "method": DEFAULT_METHOD,
        "name": "遮挡均值基线",
        "applicableModels": (
            "logistic-regression",
            "decision-tree",
            "random-forest",
            "gaussian-naive-bayes",
            "gradient-boosting",
            "torch-mlp",
            "torch-tabular-resnet",
            "torch-ft-transformer",
            "torch-wide-deep",
        ),
        "unit": "probability",
        "baseline": "training-partition-mean",
        "cost": "one batch prediction containing the original input and one replacement per input feature",
        "costClass": "medium",
        "deterministic": True,
        "approximation": None,
        "limitations": (
            "衡量单个字段被训练分区均值替换后的风险变化，不是可相加的模型分解。",
            "字段之间可能存在交互，逐个遮挡不能解释交互贡献。",
        ),
    },
    SEMANTIC_BLOCK_METHOD: {
        "method": SEMANTIC_BLOCK_METHOD,
        "name": "专家遮挡 + 语义块聚合",
        "applicableModels": ("logistic-regression", "mlp"),
        "unit": "probability",
        "baseline": "training-partition-mean",
        "cost": "one semantic encoding plus one batch prediction per occluded expert field",
        "costClass": "medium",
        "deterministic": True,
        "approximation": None,
        "limitations": (
            "语义块以 768 维整体替换为训练均值，不拆分词元或子维度。",
            "专家字段在语义块为均值时逐项遮挡；贡献按该顺序计算，不做因果分解。",
        ),
    },
    LINEAR_METHOD: {
        "method": LINEAR_METHOD,
        "name": "逻辑回归 log-odds 分解",
        "applicableModels": ("logistic-regression",),
        "unit": "logit",
        "baseline": "training-partition-mean",
        "cost": "one pipeline transform and one coefficient product",
        "costClass": "low",
        "deterministic": True,
        "approximation": None,
        "limitations": (
            "只适用于二元逻辑回归，贡献和等于当前输入相对基线的 log-odds 差。",
            "log-odds 与遮挡法的概率变化单位不同，不能相加或共同排名。",
        ),
    },
    LIME_METHOD: {
        "method": LIME_METHOD,
        "name": "LIME 局部代理",
        "applicableModels": (
            "logistic-regression",
            "decision-tree",
            "random-forest",
            "gaussian-naive-bayes",
            "gradient-boosting",
            *_DEEP_MODELS,
        ),
        "unit": "local-weight",
        "baseline": "training-partition-background",
        "cost": "fixed seeded local perturbations around one record",
        "costClass": "high",
        "deterministic": True,
        "approximation": {
            "kind": "lime-perturbation-sampling",
            "seed": LIME_SEED,
            "backgroundSamples": LIME_BACKGROUND_SAMPLES,
            "numSamples": LIME_NUM_SAMPLES,
        },
        "limitations": (
            "局部代理权重不是概率变化、log-odds、因果效应或可加模型分解。",
            "结果依赖训练分区背景样本；样本不足时明确不可用，不补造贡献。",
        ),
    },
    TREE_SHAP_METHOD: {
        "method": TREE_SHAP_METHOD,
        "name": "TreeSHAP 概率贡献",
        "applicableModels": _TREE_MODELS,
        "unit": "probability",
        "baseline": "training-partition-background",
        "cost": "one exact tree-path traversal for the selected record",
        "costClass": "low",
        "deterministic": True,
        "approximation": None,
        "limitations": (
            "解释标签 1 的概率输出；贡献和加基线应等于当前概率，否则不标记为支持。",
            "只适用于受支持的树模型，不会为其他模型静默切换方法。",
        ),
    },
    INTEGRATED_GRADIENTS_METHOD: {
        "method": INTEGRATED_GRADIENTS_METHOD,
        "name": "Integrated Gradients",
        "applicableModels": _DEEP_MODELS,
        "unit": "gradient",
        "baseline": "training-partition-mean",
        "cost": f"{IG_STEPS} deterministic gradient evaluations",
        "costClass": "medium",
        "deterministic": True,
        "approximation": {
            "kind": "riemann-midpoint-integration",
            "steps": IG_STEPS,
        },
        "limitations": (
            "梯度贡献以输入相对训练分区基线的积分近似表示，不是因果解释。",
            "只适用于可自动微分的项目深度模型；完整性超过容差时拒绝结果。",
        ),
    },
}

FEATURE_LABELS = {
    "ns": "子系统数",
    "nd": "目录数",
    "nf": "文件数",
    "ent": "改动分散度",
    "entropy": "改动分散度",
    "la": "新增行数",
    "ld": "删除行数",
    "lt": "变更前规模",
    "fix": "修复标记",
    "ndev": "参与开发者数",
    "age": "变更间隔",
    "nuc": "历史变更数",
    "exp": "作者经验",
    "rexp": "作者近期经验",
    "sexp": "子系统经验",
    "code-semantic": "代码语义（768 维整体）",
}


def feature_label(feature):
    """复用产品现有中文名；未知字段保留原始键但不推测含义。"""
    return FEATURE_LABELS.get(feature, feature)


def feature_summary(items, unit, stability=None):
    """只用已保存贡献项生成模板摘要，不推断原因或补充未出现的特征。"""
    if unit not in UNITS:
        raise ValueError("unknown explanation unit")
    ordered = sorted(
        (item for item in items if item.get("feature")),
        key=lambda item: abs(float(item.get("delta") or 0.0)),
        reverse=True,
    )
    increases = [
        feature_label(item["feature"]) for item in ordered
        if item.get("direction") == "increases"
    ][:2]
    decreases = [
        feature_label(item["feature"]) for item in ordered
        if item.get("direction") == "decreases"
    ][:2]
    clauses = []
    effect = {
        "probability": "模型分数",
        "logit": "log-odds",
        "local-weight": "局部代理权重",
        "gradient": "梯度贡献",
    }[unit]
    separator = " " if unit in ("logit", "gradient") else ""
    if increases:
        clauses.append(f"{'、'.join(increases)}推高{separator}{effect}")
    if decreases:
        clauses.append(f"{'、'.join(decreases)}拉低{separator}{effect}")
    if not clauses:
        return None
    if unit in ("logit", "gradient"):
        summary = "相对保存的基线，" + "；".join(clauses) + "。"
    elif unit == "local-weight":
        summary = "局部代理显示" + "；".join(clauses) + "。"
    else:
        summary = "本次分数主要受" + "；".join(clauses) + "。"
    if isinstance(stability, dict) and stability.get("status") == "unstable":
        summary += "特征排序不稳定，不作为确定主因。"
    return summary


def method(method_id=DEFAULT_METHOD):
    """Return one registered method declaration; unknown ids never fall back."""
    try:
        result = dict(METHODS[method_id])
        result["approximation"] = (
            dict(result["approximation"]) if result.get("approximation") else None
        )
        return result
    except (KeyError, TypeError):
        raise BaselineError("EXPLANATION_METHOD_UNKNOWN", f"未注册的解释方法：{method_id}") from None


def _linear_model(pipeline):
    estimator = getattr(pipeline, "named_steps", {}).get("model")
    return estimator if isinstance(estimator, LogisticRegression) else None


def applicable_methods(schema_name, pipeline):
    """Return only methods executable for this input schema and fitted pipeline."""
    if schema_name not in _REPOSITORY_SCHEMAS:
        return []
    from .explanation_input import ExplanationInput

    declaration = ExplanationInput(
        pipeline,
        ["placeholder"],
        [0.0],
        {"placeholder": 0.0},
    )
    result = [method(DEFAULT_METHOD), method(LIME_METHOD)]
    if declaration.is_tree():
        result.append(method(TREE_SHAP_METHOD))
    if declaration.is_torch():
        result.append(method(INTEGRATED_GRADIENTS_METHOD))
    if declaration.is_logistic():
        result.append(method(LINEAR_METHOD))
    return result


def require_applicable(method_id, schema_name, pipeline):
    declaration = method(method_id)
    if schema_name not in _REPOSITORY_SCHEMAS:
        raise BaselineError(
            "EXPLANATION_METHOD_UNSUPPORTED",
            f"输入 schema {schema_name} 不支持仓库解释",
        )
    if method_id == LINEAR_METHOD and _linear_model(pipeline) is None:
        raise BaselineError(
            "EXPLANATION_METHOD_UNSUPPORTED",
            "linear-logodds-v1 只适用于二元逻辑回归模型",
        )
    from .explanation_input import ExplanationInput

    input_adapter = ExplanationInput(
        pipeline,
        ["placeholder"],
        [0.0],
        {"placeholder": 0.0},
    )
    if method_id == TREE_SHAP_METHOD and not input_adapter.is_tree():
        raise BaselineError(
            "EXPLANATION_METHOD_UNSUPPORTED",
            "tree-shap-v1 只适用于决策树、随机森林或梯度提升树",
        )
    if method_id == INTEGRATED_GRADIENTS_METHOD and not input_adapter.is_torch():
        raise BaselineError(
            "EXPLANATION_METHOD_UNSUPPORTED",
            "integrated-gradients-v1 只适用于可自动微分的项目深度模型",
        )
    return declaration


def _logit_scores(pipeline, matrix):
    estimator = _linear_model(pipeline)
    if estimator is None:
        raise ValueError("linear explanation requires logistic regression")
    classes = list(getattr(estimator, "classes_", ()))
    try:
        positive = classes.index(1)
    except ValueError:
        raise ValueError("logistic regression does not contain positive class 1") from None
    values = np.asarray(pipeline.decision_function(matrix), dtype=np.float64)
    if values.ndim == 2:
        values = values[:, positive]
    if values.shape != (2,) or not np.isfinite(values).all():
        raise ValueError("logistic decision function returned invalid scores")
    return values


def linear_logodds(pipeline, features, baseline, names, top_k=TOP_K):
    """Exact logistic-regression decomposition in log-odds units.

    Both the current vector and baseline vector pass through the fitted pipeline's
    preprocessing. Coefficients are therefore applied to the same transformed space
    used during training. Missing baseline fields use zero before that transform.
    """
    if len(features) != len(names):
        raise ValueError("feature vector and names have different lengths")
    if top_k < 1:
        raise ValueError("top_k must be positive")
    estimator = _linear_model(pipeline)
    if estimator is None:
        raise ValueError("linear explanation requires logistic regression")
    coefficients = np.asarray(estimator.coef_, dtype=np.float64)
    if coefficients.ndim == 2 and coefficients.shape[0] == 1:
        coefficients = coefficients[0]
    if coefficients.shape != (len(names),) or not np.isfinite(coefficients).all():
        raise ValueError("logistic coefficients do not match input features")

    vector = np.asarray([[float(value) for value in features]], dtype=np.float64)
    base_vector = np.asarray(
        [[float(baseline.get(name, 0.0)) for name in names]], dtype=np.float64
    )
    matrix = np.vstack((vector, base_vector))
    preprocess = pipeline[:-1]
    transformed = np.asarray(preprocess.transform(matrix), dtype=np.float64)
    if transformed.shape != (2, len(names)) or not np.isfinite(transformed).all():
        raise ValueError("preprocessed explanation inputs are invalid")

    contributions = coefficients * (transformed[0] - transformed[1])
    scores = _logit_scores(pipeline, matrix)
    explained = float(np.sum(contributions))
    actual = float(scores[0] - scores[1])
    if not math.isclose(explained, actual, rel_tol=1e-9, abs_tol=1e-9):
        raise ValueError("linear contributions do not equal the log-odds difference")

    items = []
    for index, name in enumerate(names):
        delta = float(contributions[index])
        if abs(delta) <= _ZERO:
            continue
        items.append({
            "feature": name,
            "value": features[index],
            "baseline": baseline.get(name, 0.0),
            "delta": round(delta, 6),
            "direction": "increases" if delta > 0 else "decreases",
        })
    items.sort(key=lambda item: abs(item["delta"]), reverse=True)
    items = items[:top_k]
    return {
        "method": LINEAR_METHOD,
        "unit": "logit",
        "items": items,
        "summary": _linear_summary(items, actual),
        "contributionTotal": explained,
        "currentLogit": float(scores[0]),
        "baselineLogit": float(scores[1]),
        "currentOutput": float(scores[0]),
        "baselineOutput": float(scores[1]),
    }


def _linear_summary(items, total):
    if not items:
        return "当前输入与训练分区基线没有可测的 log-odds 差异；这不是缺陷结论。"
    lead = items[0]
    verb = "推高" if lead["direction"] == "increases" else "拉低"
    return (
        f"相对训练分区基线，log-odds 总变化为 {total:.6f}； "
        f"影响最大的字段为 {lead['feature']}，{verb} {abs(lead['delta']):.6f}。"
        "该结果来自逻辑回归分解，不是缺陷结论。"
    )


def linear_stability(pipeline, features, baseline, names, rounds=3):
    """Apply the same legal small perturbation used by occlusion stability."""
    base = linear_logodds(pipeline, features, baseline, names)["items"]
    base_order = [item["feature"] for item in base[:3]]
    orders = []
    for index in range(rounds):
        factor = 0.9 if index % 2 == 0 else 1.1
        perturbed = [max(0.0, float(value) * factor) for value in features]
        items = linear_logodds(pipeline, perturbed, baseline, names)["items"]
        orders.append([item["feature"] for item in items[:3]])
    stable = all(order == base_order for order in orders)
    return {
        "status": "stable" if stable else "unstable",
        "rounds": rounds,
        "topFeatures": orders,
        "baseOrder": base_order,
    }


def _contribution_items(input_adapter, deltas, top_k=TOP_K):
    items = []
    for index, name in enumerate(input_adapter.names):
        delta = float(deltas[index])
        if not math.isfinite(delta):
            raise ValueError("explanation contribution is not finite")
        if abs(delta) <= _ZERO:
            continue
        items.append({
            "feature": name,
            "value": float(input_adapter.features[index]),
            "baseline": float(input_adapter.baseline[name]),
            "delta": round(delta, 8),
            "direction": "increases" if delta > 0 else "decreases",
        })
    items.sort(key=lambda item: abs(item["delta"]), reverse=True)
    return items[:top_k]


def validate_explanation(declaration, result):
    """Validate unit-specific ranges and direction before a result is persisted."""
    if not isinstance(declaration, dict):
        declaration = method(declaration)
    unit = declaration["unit"]
    if unit not in UNITS:
        raise ValueError("unknown explanation unit")
    if result.get("unit", unit) != unit:
        raise ValueError("explanation method and unit do not match")
    items = result.get("items")
    if not isinstance(items, list):
        raise ValueError("explanation items are invalid")
    seen = set()
    previous = None
    for item in items:
        feature = item.get("feature")
        delta = item.get("delta")
        if not isinstance(feature, str) or not feature or feature in seen:
            raise ValueError("explanation feature is invalid or duplicated")
        seen.add(feature)
        if (
            isinstance(delta, bool)
            or not isinstance(delta, (int, float))
            or not math.isfinite(float(delta))
            or float(delta) == 0
        ):
            raise ValueError("explanation contribution is invalid")
        delta = float(delta)
        if unit == "probability" and abs(delta) > 1:
            raise ValueError("probability contribution is outside [-1,1]")
        if item.get("direction") != ("increases" if delta > 0 else "decreases"):
            raise ValueError("explanation direction does not match contribution")
        if previous is not None and abs(delta) > previous:
            raise ValueError("explanation items are not ordered by absolute contribution")
        previous = abs(delta)
    total = result.get("contributionTotal")
    if total is not None and (
        isinstance(total, bool)
        or not isinstance(total, (int, float))
        or not math.isfinite(float(total))
    ):
        raise ValueError("explanation contribution total is invalid")
    for key in ("currentOutput", "baselineOutput"):
        value = result.get(key)
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
        ):
            raise ValueError(f"explanation {key} is invalid")
    completeness = result.get("completeness")
    if completeness is not None:
        error = completeness.get("error")
        tolerance = completeness.get("tolerance")
        if (
            not isinstance(error, (int, float))
            or not isinstance(tolerance, (int, float))
            or not math.isfinite(float(error))
            or not math.isfinite(float(tolerance))
            or tolerance < 0
        ):
            raise ValueError("explanation completeness metadata is invalid")
    return result


def lime_tabular(input_adapter, top_k=TOP_K):
    """Seeded local surrogate weights on raw feature values."""
    from lime.lime_tabular import LimeTabularExplainer

    background = input_adapter.require_background()
    if len(background) > LIME_BACKGROUND_SAMPLES:
        background = background[:LIME_BACKGROUND_SAMPLES]

    def predict_probability(matrix):
        # Repository features are non-negative; LIME can sample outside the
        # observed range, so project each generated row back to the valid domain.
        positive = input_adapter.predict_probability(np.maximum(matrix, 0.0))
        return np.column_stack((1.0 - positive, positive))

    explainer = LimeTabularExplainer(
        background,
        feature_names=list(input_adapter.names),
        mode="classification",
        discretize_continuous=False,
        random_state=LIME_SEED,
    )
    explanation = explainer.explain_instance(
        input_adapter.features,
        predict_probability,
        labels=(1,),
        top_labels=1,
        num_features=len(input_adapter.names),
        num_samples=LIME_NUM_SAMPLES,
    )
    weights = dict(explanation.local_exp[1])
    deltas = np.asarray(
        [weights.get(index, 0.0) for index in range(len(input_adapter.names))],
        dtype=np.float64,
    )
    items = _contribution_items(input_adapter, deltas, top_k)
    return {
        "method": LIME_METHOD,
        "unit": "local-weight",
        "items": items,
        "summary": feature_summary(items, "local-weight"),
        "contributionTotal": None,
        "currentOutput": input_adapter.current_probability(),
        "baselineOutput": input_adapter.baseline_probability(),
        "approximation": {
            "seed": LIME_SEED,
            "backgroundSamples": len(background),
            "numSamples": LIME_NUM_SAMPLES,
            "numFeatures": len(input_adapter.names),
            "localScore": float(getattr(explanation, "score", 0.0)),
        },
    }


def _positive_shap_values(values, expected, classes):
    values = np.asarray(values)
    class_count = len(classes)
    try:
        positive = list(classes).index(1)
    except ValueError:
        raise ValueError("tree model does not contain positive class 1") from None
    expected_values = np.asarray(expected, dtype=np.float64).reshape(-1)
    if values.ndim == 2:
        if len(expected_values) != 1:
            raise ValueError("tree SHAP output has an unexpected class dimension")
        if values.shape[0] != 1:
            raise ValueError("tree SHAP returned contributions for the wrong number of rows")
        return values[0], float(expected_values[0])
    if values.ndim != 3:
        raise ValueError("tree SHAP output has an unexpected shape")
    if values.shape[-1] == class_count:
        return values[0, :, positive], float(expected_values[positive])
    if values.shape[0] == class_count:
        return values[positive, 0, :], float(expected_values[positive])
    raise ValueError("tree SHAP output does not expose the positive class")


def tree_shap(input_adapter, top_k=TOP_K):
    """Exact TreeSHAP additive decomposition of positive-class probability."""
    import shap

    estimator = input_adapter.require_tree()
    current = input_adapter.transform(input_adapter.features)
    if input_adapter.background is None:
        if type(estimator).__name__ == "GradientBoostingClassifier":
            raise BaselineError(
                "EXPLANATION_BACKGROUND_INSUFFICIENT",
                "梯度提升树生成概率 TreeSHAP 需要训练分区背景样本",
            )
        explainer = shap.TreeExplainer(
            estimator,
            model_output="raw",
            feature_perturbation="tree_path_dependent",
        )
        baseline_source = "model-tree-path-dependent"
    else:
        background = input_adapter.background[:LIME_BACKGROUND_SAMPLES]
        explainer = shap.TreeExplainer(
            estimator,
            data=input_adapter.transform(background),
            model_output="probability",
            feature_perturbation="interventional",
        )
        baseline_source = "training-partition-background"
    raw_values = explainer.shap_values(current)
    deltas, baseline_output = _positive_shap_values(
        raw_values,
        explainer.expected_value,
        estimator.classes_,
    )
    total = float(np.sum(deltas))
    current_output = input_adapter.current_probability()
    completeness_error = abs((baseline_output + total) - current_output)
    if completeness_error > 1e-6:
        raise ValueError("tree SHAP contributions do not reproduce model output")
    items = _contribution_items(input_adapter, deltas, top_k)
    return {
        "method": TREE_SHAP_METHOD,
        "unit": "probability",
        "items": items,
        "summary": feature_summary(items, "probability"),
        "contributionTotal": total,
        "currentOutput": current_output,
        "baselineOutput": baseline_output,
        "baselineSource": baseline_source,
        "completeness": {
            "error": completeness_error,
            "tolerance": 1e-6,
            "additive": True,
        },
        "approximation": None,
    }


def integrated_gradients(input_adapter, steps=IG_STEPS, top_k=TOP_K):
    """Deterministic midpoint Integrated Gradients on a model's raw logit."""
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 2:
        raise ValueError("integrated gradients steps must be at least 2")
    estimator = input_adapter.require_torch()
    try:
        import torch
    except ImportError as exc:
        raise BaselineError(
            "EXPLANATION_METHOD_UNSUPPORTED",
            "Integrated Gradients 需要可用的 torch 环境",
        ) from exc
    if estimator.module_ is None:
        raise ValueError("integrated gradients requires a fitted torch model")
    current = torch.as_tensor(
        input_adapter.transform(input_adapter.features)[0],
        dtype=torch.float32,
    )
    baseline = torch.as_tensor(
        input_adapter.transform(input_adapter.baseline_vector)[0],
        dtype=torch.float32,
    )
    module = estimator.module_
    was_training = module.training
    module.eval()
    try:
        with torch.no_grad():
            current_output = float(module(current.unsqueeze(0))[0].item())
            baseline_output = float(module(baseline.unsqueeze(0))[0].item())
        average_gradients = torch.zeros_like(current)
        for index in range(steps + 1):
            alpha = index / steps
            point = (baseline + alpha * (current - baseline)).detach().requires_grad_(True)
            output = module(point.unsqueeze(0))[0]
            gradient, = torch.autograd.grad(output, point)
            weight = 0.5 if index in (0, steps) else 1.0
            average_gradients += weight * gradient.detach()
        average_gradients /= steps
        contributions = ((current - baseline) * average_gradients).detach().cpu().numpy()
    finally:
        module.train(was_training)
    if not np.isfinite(contributions).all():
        raise ValueError("integrated gradients returned non-finite contributions")
    total = float(np.sum(contributions))
    completeness_error = abs((baseline_output + total) - current_output)
    if completeness_error > IG_TOLERANCE:
        raise ValueError(
            "integrated gradients do not satisfy completeness tolerance: "
            f"{completeness_error:.8g}"
        )
    items = _contribution_items(input_adapter, contributions, top_k)
    return {
        "method": INTEGRATED_GRADIENTS_METHOD,
        "unit": "gradient",
        "items": items,
        "summary": feature_summary(items, "gradient"),
        "contributionTotal": total,
        "currentOutput": current_output,
        "baselineOutput": baseline_output,
        "baselineSource": "training-partition-mean",
        "completeness": {
            "error": completeness_error,
            "tolerance": IG_TOLERANCE,
            "steps": steps,
            "outputSpace": "logit",
            "passed": True,
        },
        "approximation": {
            "kind": "riemann-midpoint-integration",
            "steps": steps,
        },
    }


def contribution_stability(explain_with_features, input_adapter, rounds=2):
    """Compare method-specific top-order changes without ranking across units."""
    base = explain_with_features(input_adapter.features)
    base_order = [item["feature"] for item in base["items"][:3]]
    orders = []
    for index in range(rounds):
        factor = 0.9 if index % 2 == 0 else 1.1
        perturbed = (input_adapter.features * factor).tolist()
        result = explain_with_features(perturbed)
        orders.append([item["feature"] for item in result["items"][:3]])
    return {
        "status": "stable" if all(order == base_order for order in orders) else "unstable",
        "rounds": rounds,
        "topFeatures": orders,
        "baseOrder": base_order,
        "unit": base["unit"],
    }
