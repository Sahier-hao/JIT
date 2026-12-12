"""Language-aware static rule registry.

Each language owns an independent analyzer and rule version. Files that do not
match a language are recorded under a coverage-only bucket so the UI can show
``unsupported-language`` without inventing a rule set.
"""
from ..review_suggestions import rule_suggestion as suggestion
from . import java_rules, python_rules

COVERAGE_ANALYZER_VERSION = "rule-coverage-v1"

PYTHON_ANALYZER = {
    "language": python_rules.LANGUAGE,
    "analyzerVersion": python_rules.ANALYZER_VERSION,
    "ruleVersion": python_rules.RULE_VERSION,
    "suffixes": python_rules.SUFFIXES,
    "analyze": python_rules.analyze,
}
JAVA_ANALYZER = {
    "language": java_rules.LANGUAGE,
    "analyzerVersion": java_rules.ANALYZER_VERSION,
    "ruleVersion": java_rules.RULE_VERSION,
    "suffixes": java_rules.SUFFIXES,
    "analyze": java_rules.analyze,
}
ANALYZERS = (PYTHON_ANALYZER, JAVA_ANALYZER)
CURRENT_ANALYZER_VERSIONS = tuple(item["analyzerVersion"] for item in ANALYZERS)
SUPPORTED_SUFFIXES = tuple(
    suffix for analyzer in ANALYZERS for suffix in analyzer["suffixes"]
)
LEGACY_RULE_VERSIONS = {"python-ast-v1": "1"}

# Compatibility constants for callers that still refer to the Python analyzer.
ANALYZER_VERSION = python_rules.ANALYZER_VERSION
RULE_VERSION = python_rules.RULE_VERSION


def analyzer_for(path):
    """Return the analyzer descriptor for a path, or None when unsupported."""
    lowered = (path or "").lower()
    for analyzer in ANALYZERS:
        if any(lowered.endswith(suffix) for suffix in analyzer["suffixes"]):
            return analyzer
    return None


def analyzer_version_for(path):
    analyzer = analyzer_for(path)
    return analyzer["analyzerVersion"] if analyzer else None


def rule_version_for(analyzer_version):
    """Resolve a stored analyzer version to its rule version."""
    for analyzer in ANALYZERS:
        if analyzer["analyzerVersion"] == analyzer_version:
            return analyzer["ruleVersion"]
    return LEGACY_RULE_VERSIONS.get(analyzer_version, RULE_VERSION)


def analyze(path, side, content):
    """Analyze one file with its language analyzer."""
    analyzer = analyzer_for(path)
    if analyzer is None:
        return [], "unsupported-language"
    return analyzer["analyze"](path, side, content)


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
