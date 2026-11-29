"""Canonical file-language mapping shared by collection and evaluation."""
from __future__ import annotations

from pathlib import Path

SUPPORTED_LANGUAGES = ("java", "javascript", "typescript", "python", "c", "cpp", "go")
LANGUAGE_LABELS = {
    "java": "Java",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "python": "Python",
    "c": "C",
    "cpp": "C++",
    "go": "Go",
}
EXTENSIONS = {
    ".java": "java",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".py": "python",
    ".c": "c",
    ".h": "header",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hh": "cpp",
    ".hpp": "cpp",
    ".hxx": "cpp",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".sh": "shell",
    ".bash": "shell",
    ".ps1": "powershell",
    ".sql": "sql",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".md": "markdown",
}


def language_for_path(path: str, *, hint: str | None = None) -> str:
    """Return a deterministic language; ambiguous .h needs an explicit hint."""
    suffix = Path(str(path)).suffix.lower()
    language = EXTENSIONS.get(suffix, "other")
    if language == "header":
        return hint if hint in ("c", "cpp") else "other"
    return language


def language_summary(file_paths, file_edits=(), *, hint: str | None = None) -> dict:
    """Build commit/file language facts without replacing unknown with repo language."""
    paths = [str(path) for path in file_paths]
    changes = {str(item.get("path")): int(item.get("added") or 0) + int(item.get("deleted") or 0)
               for item in file_edits if item.get("path")}
    by_path = {path: language_for_path(path, hint=hint) for path in paths}
    counts = {}
    for path, language in by_path.items():
        counts[language] = counts.get(language, 0) + int(changes.get(path) or 0)
    commit_languages = sorted({language for language in by_path.values()
                               if language in SUPPORTED_LANGUAGES})
    return {
        "fileCount": len(paths),
        "commitLanguages": commit_languages,
        "mixedLanguage": len(commit_languages) > 1,
        "languageByPath": by_path,
        "languageChanges": counts,
        "unknownLanguageFiles": sum(1 for value in by_path.values() if value == "other"),
    }
