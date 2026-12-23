"""采集与评估共用的规范文件语言映射。"""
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


CPP_EXTENSIONS = (".cc", ".cpp", ".cxx", ".hh", ".hpp", ".hxx")
HEADER_EXTENSIONS = (".h",)


def language_for_path(path: str, *, hint: str | None = None) -> str:
    """返回确定的语言；歧义的 .h 需要显式提示。"""
    suffix = Path(str(path)).suffix.lower()
    language = EXTENSIONS.get(suffix, "other")
    if language == "header":
        return hint if hint in ("c", "cpp") else "other"
    return language


def header_language_hint(paths, languages=()) -> tuple[str | None, str]:
    """根据变更源码集合推断 `.h` 文件的 C/C++ 语义。

    头文件本身没有语言。只使用固定变更集中的证据：`.c` 与 C++ 专用扩展名没有歧义。两者同时出现时头文件保持歧义；两者都未出现时，仅声明 C 或 C++ 之一的模型作为最后的显式回退。返回状态会写入证据，因此被跳过的头文件可解释，而不是被静默丢弃。
    """
    suffixes = [Path(str(path)).suffix.lower() for path in paths]
    has_c = ".c" in suffixes
    has_cpp = any(suffix in CPP_EXTENSIONS for suffix in suffixes)
    if has_c and not has_cpp:
        return "c", "source-extension"
    if has_cpp and not has_c:
        return "cpp", "source-extension"
    if has_c and has_cpp:
        return None, "ambiguous-source-extensions"
    declared = [language for language in ("c", "cpp") if language in languages]
    if len(declared) == 1:
        return declared[0], "model-declared-language"
    return None, "no-source-hint"


def language_summary(file_paths, file_edits=(), *, hint: str | None = None) -> dict:
    """生成提交与文件语言事实，不用仓库语言替换未知项。"""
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
