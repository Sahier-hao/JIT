"""Shared numerical adapter for repository explanation methods."""
from __future__ import annotations

import math

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier

from ..errors import BaselineError


def _finite_vector(values, names):
    if len(values) != len(names):
        raise ValueError("feature vector and names have different lengths")
    result = np.asarray(values, dtype=np.float64)
    if result.ndim != 1 or not np.isfinite(result).all():
        raise ValueError("feature vector contains non-finite values")
    return result


class ExplanationInput:
    """Validated raw input plus fitted preprocessing and prediction functions."""

    def __init__(self, pipeline, names, features, baseline, background=None):
        self.pipeline = pipeline
        self.names = tuple(names)
        self.features = _finite_vector(features, self.names)
        missing = [name for name in self.names if name not in baseline]
        self.baseline = {
            name: float(baseline.get(name, 0.0)) for name in self.names
        }
        if not all(math.isfinite(value) for value in self.baseline.values()):
            raise ValueError("baseline contains non-finite values")
        self.missing_baseline_features = missing
        self.background = None
        if background is not None:
            matrix = np.asarray(background, dtype=np.float64)
            if (
                matrix.ndim != 2
                or matrix.shape[1] != len(self.names)
                or not len(matrix)
                or not np.isfinite(matrix).all()
            ):
                raise ValueError("background matrix is invalid")
            self.background = matrix
        self.estimator = getattr(pipeline, "named_steps", {}).get("model")
        if self.estimator is None:
            raise ValueError("explanation pipeline has no model step")
        self.preprocess = pipeline[:-1]

    @property
    def baseline_vector(self):
        return np.asarray([self.baseline[name] for name in self.names], dtype=np.float64)

    def transform(self, matrix):
        values = np.asarray(matrix, dtype=np.float64)
        if values.ndim == 1:
            values = values.reshape(1, -1)
        if values.ndim != 2 or values.shape[1] != len(self.names):
            raise ValueError("input matrix does not match explanation features")
        transformed = np.asarray(self.preprocess.transform(values), dtype=np.float64)
        if (
            transformed.ndim != 2
            or transformed.shape[1] != len(self.names)
            or not np.isfinite(transformed).all()
        ):
            raise ValueError("preprocessed explanation matrix is invalid")
        return transformed

    def predict_probability(self, matrix):
        values = np.asarray(matrix, dtype=np.float64)
        if values.ndim == 1:
            values = values.reshape(1, -1)
        classes = list(getattr(self.pipeline, "classes_", ()))
        try:
            positive = classes.index(1)
        except ValueError:
            raise ValueError("model does not contain positive class 1") from None
        result = np.asarray(self.pipeline.predict_proba(values), dtype=np.float64)
        if result.ndim != 2 or result.shape[0] != len(values):
            raise ValueError("model probability output is invalid")
        result = result[:, positive]
        if not np.isfinite(result).all() or (result < 0).any() or (result > 1).any():
            raise ValueError("model probability output is outside [0,1]")
        return result

    def current_probability(self):
        return float(self.predict_probability(self.features)[0])

    def baseline_probability(self):
        return float(self.predict_probability(self.baseline_vector)[0])

    def is_tree(self):
        return isinstance(
            self.estimator,
            (DecisionTreeClassifier, RandomForestClassifier, GradientBoostingClassifier),
        )

    def is_logistic(self):
        return isinstance(self.estimator, LogisticRegression)

    def is_torch(self):
        return type(self.estimator).__name__ == "TorchTabularClassifier"

    def require_background(self, minimum=5):
        if self.background is None or len(self.background) < minimum:
            raise BaselineError(
                "EXPLANATION_BACKGROUND_INSUFFICIENT",
                f"训练分区背景少于 {minimum} 条，无法生成可复现的局部解释",
            )
        return self.background

    def require_tree(self):
        if not self.is_tree():
            raise BaselineError(
                "EXPLANATION_METHOD_UNSUPPORTED",
                "tree-shap-v1 只适用于决策树、随机森林或梯度提升树",
            )
        return self.estimator

    def require_torch(self):
        if not self.is_torch():
            raise BaselineError(
                "EXPLANATION_METHOD_UNSUPPORTED",
                "integrated-gradients-v1 只适用于可自动微分的项目深度模型",
            )
        return self.estimator
