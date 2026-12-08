"""Create the isolated performance environment under a temporary root.

Steps (all use the backend virtual environment):
  1. ``catalog-init`` imports the bundled nine-model and current-v2 packages into
     a fresh SQLite catalog and artifact root.
  2. ``register-dataset`` writes the OpenStack benchmark descriptor into the
     temporary dataset registry.
  3. ``import-dataset`` loads its 12,374 feature rows into the temporary catalog,
     so explanation baselines use real training means.

The script refuses the default database, the shared artifact root and a
non-empty root that was not created by this protocol. It never starts a service.

Usage:
    backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py \
        --root D:/tmp/jit-perf-env
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BACKEND = REPO / "backend"
DEFAULT_DATABASE = BACKEND / "storage" / "catalog.sqlite3"
SHARED_ARTIFACTS = BACKEND / "artifacts"
FIXTURE = HERE.parent / "data" / "openstack-test-1853.csv"
VERSION = "2026-12-08"


def _ram_bytes() -> int | None:
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.ullTotalPhys
    except Exception:
        pass
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(arguments: list[str]) -> dict:
    completed = subprocess.run(
        [sys.executable, "-m", "jit_baseline.cli", *arguments],
        cwd=BACKEND,
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if completed.returncode != 0:
        raise SystemExit(
            f"command failed ({completed.returncode}): {' '.join(arguments)}\n"
            f"{completed.stdout[-2000:]}\n{completed.stderr[-2000:]}"
        )
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {"raw": completed.stdout.strip()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--reset", action="store_true")
    options = parser.parse_args()
    root = options.root.resolve()

    if root.resolve() == BACKEND.resolve() or root.resolve() == REPO.resolve():
        raise SystemExit("refusing the repository root as the temporary root")
    if root.exists() and any(root.iterdir()):
        if not options.reset:
            raise SystemExit(f"temporary root is not empty: {root}; pass --reset to recreate it")
        if not (root / "environment.json").is_file():
            raise SystemExit(f"refusing to delete an unrecognised directory: {root}")
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "fixtures").mkdir(exist_ok=True)
    shutil.copy2(FIXTURE, root / "fixtures" / FIXTURE.name)

    database = root / "catalog.sqlite3"
    artifacts = root / "artifacts"
    datasets = root / "datasets"
    if database.resolve() == DEFAULT_DATABASE.resolve():
        raise SystemExit("refusing the default catalog database")
    if artifacts.resolve() == SHARED_ARTIFACTS.resolve():
        raise SystemExit("refusing the shared artifact root")
    datasets.mkdir(exist_ok=True)

    commands = {
        "catalogInit": _run([
            "catalog-init", "--database", str(database), "--artifact-root", str(artifacts),
        ]),
        "registerDataset": _run([
            "register-dataset", "--output", str(datasets),
        ]),
    }
    manifest = datasets / "openstack-six-v1" / "openstack-six-v1-2011-11-29_2014-02-28.json"
    commands["importDataset"] = _run([
        "import-dataset", "--manifest", str(manifest), "--database", str(database),
    ])
    environment = {
        "kind": "sprint3-performance-environment",
        "version": VERSION,
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": str(root),
        "database": str(database),
        "artifactRoot": str(artifacts),
        "datasetRoot": str(datasets),
        "fixture": {
            "path": str(root / "fixtures" / FIXTURE.name),
            "sha256": _sha256(FIXTURE),
            "rows": 1853,
        },
        "host": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "processor": platform.processor(),
            "cpuCount": os.cpu_count(),
            "ramTotalBytes": _ram_bytes(),
        },
        "commands": commands,
    }
    (root / "environment.json").write_text(
        json.dumps(environment, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "root": str(root),
        "database": str(database),
        "datasetVersion": commands["importDataset"].get("datasetVersion"),
        "commits": commands["importDataset"].get("commits"),
        "models": len(commands["catalogInit"].get("bundledPackage", {}).get("models", [])
                      + commands["catalogInit"].get("currentSchemaPackage", {}).get("models", [])),
        "fixtureSha256": environment["fixture"]["sha256"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
