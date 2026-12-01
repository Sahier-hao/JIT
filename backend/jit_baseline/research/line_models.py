"""Frozen research line-model catalog.

Line research models stay outside the model catalog: this module only maps a
source language to a committed portable artifact.  It never trains, registers
or changes the project default model.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import BACKEND

LINE_MODELS: tuple[dict[str, Any], ...] = (
    {
        "id": "line-model-v1",
        "name": "JavaScript / TypeScript 行级研究模型",
        "shortName": "JS/TS 行级模型",
        "method": "linear-logodds-line-v1",
        "version": "line-preview-model-v1",
        "languages": ("javascript", "typescript"),
        "path": BACKEND / "research" / "line-model-v1.json",
        "status": "research-preview",
        "evidence": "docs/审计/2026-11-26-行级定位影子评估.md",
    },
    {
        "id": "line-model-java-v1",
        "name": "Java 行级研究模型",
        "shortName": "Java 行级模型",
        "method": "linear-logodds-line-v1",
        "version": "line-preview-model-v1",
        "languages": ("java",),
        "path": BACKEND / "research" / "line-model-java-v1.json",
        "status": "research-preview",
        "evidence": "docs/evidence/add-java-line-review-model/README.md",
    },
)


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry["id"],
        "name": entry["name"],
        "shortName": entry["shortName"],
        "method": entry["method"],
        "version": entry["version"],
        "languages": list(entry["languages"]),
        "status": entry["status"],
        "evidence": entry["evidence"],
    }


def for_language(language: str | None) -> dict[str, Any] | None:
    normalized = str(language or "").strip().lower()
    for entry in LINE_MODELS:
        if normalized in entry["languages"]:
            return entry
    return None


def by_id(model_id: str | None) -> dict[str, Any] | None:
    for entry in LINE_MODELS:
        if entry["id"] == model_id:
            return entry
    return None


def supported_languages() -> list[str]:
    return sorted({language for entry in LINE_MODELS for language in entry["languages"]})


def path_for(entry: dict[str, Any], configured: str | Path | None = None) -> Path:
    return Path(configured) if configured else Path(entry["path"])


def public_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return _public(entry)
