"""Compatibility façade for static rule analysis.

The canonical implementation lives in ``services.rules``: each language owns
its analyzer and rule version, and user-facing advice lives in
``services.rules.suggestions``.
"""
from .rules import (
    ANALYZER_VERSION,
    ANALYZERS,
    COVERAGE_ANALYZER_VERSION,
    CURRENT_ANALYZER_VERSIONS,
    JAVA_ANALYZER,
    LEGACY_RULE_VERSIONS,
    PYTHON_ANALYZER,
    RULE_VERSION,
    SUPPORTED_SUFFIXES,
    analyze,
    analyzer_for,
    analyzer_version_for,
    rule_version_for,
    suggestion,
)

__all__ = [
    "ANALYZERS",
    "ANALYZER_VERSION",
    "COVERAGE_ANALYZER_VERSION",
    "CURRENT_ANALYZER_VERSIONS",
    "JAVA_ANALYZER",
    "LEGACY_RULE_VERSIONS",
    "PYTHON_ANALYZER",
    "RULE_VERSION",
    "SUPPORTED_SUFFIXES",
    "analyze",
    "analyzer_for",
    "analyzer_version_for",
    "rule_version_for",
    "suggestion",
]
