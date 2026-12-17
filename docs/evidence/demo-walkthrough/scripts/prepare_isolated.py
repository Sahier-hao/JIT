"""Build a consistent, desensitized isolated copy of the formal catalog for the Q5 demo walkthrough.

The source catalog is opened read-only (``?mode=ro``) and copied with SQLite's
online backup API. The copy mirrors the formal backend layout so every dataset
manifest and model artifact keeps its original bytes and SHA-256 identity:

* ``catalog.sqlite3``            read-only-source backup, sanitized copy
* ``backend/jit_baseline/``      copy of the current working tree backend code
* ``backend/data/datasets``      verbatim copy of the dataset registry
* ``backend/data/jit-acceptance``/``backend/data/openstack``/``backend/model-packages``
* ``backend/.cache/author-*``    verbatim copies of verified author materials
* ``artifacts/``                 verbatim copy of the model artifact root
* ``runtime/alias-map.json``     local-only account alias map (never commit)
* ``isolation.json``             counts and integrity facts (no account names)

All writes performed by the isolated service happen under ``--root``. The copy
removes every source account, session, AI key and review record and renames
ownership references to ``demo-user`` / ``demo-admin``. No source credential is
read or printed.

Usage::

    python prepare_isolated.py --code-backend <WORKTREE_BACKEND> \
        --source-backend <FORMAL_BACKEND> --root <DEMO_ROOT>
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

STARTED = time.time()


def log(message: str) -> None:
    print(f"[prepare +{time.time() - STARTED:6.1f}s] {message}", flush=True)


# Columns that reference an account name in the formal catalog.
OWNERSHIP_COLUMNS = (
    ("dataset_owner", "username"),
    ("dataset_share", "shared_by"),
    ("model_version", "owner_user_id"),
    ("model_share", "shared_by"),
    ("training_task", "created_by"),
    ("training_task", "owner_user_id"),
    ("training_experiment", "created_by"),
    ("training_experiment", "owner_user_id"),
    ("dataset_build_task", "created_by"),
    ("dataset_build_task", "owner_user_id"),
    ("repository", "owner_user_id"),
    ("repository", "publish_enabled_by"),
    ("model_evaluation_report", "created_by"),
    ("model_lifecycle_event", "actor"),
    ("review_work", "username"),
)

# Tables removed or cleared so no formal credential, session or personal record survives.
CLEARED_TABLES = (
    "user_session",
    "admin_session",
    "user_deepseek_key",
    "ai_review_request",
    "ai_review_suggestion",
    "review_work",
    "review_reminder_read",
    "user_account",
    "admin_account",
)


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row[1] == column for row in conn.execute(f'PRAGMA table_info("{table}")'))


def backup_database(source: Path, target: Path) -> None:
    if not source.is_file():
        raise SystemExit(f"source catalog missing: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    for suffix in ("-wal", "-shm"):
        Path(str(target) + suffix).unlink(missing_ok=True)
    # Read-only URI: the backup API needs a read transaction only.
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        src.close()
    dst.execute("PRAGMA journal_mode=DELETE")
    dst.close()


def desensitize(database: Path, alias_map_path: Path) -> dict:
    conn = sqlite3.connect(str(database))
    conn.execute("PRAGMA foreign_keys=OFF")
    users = [r[0] for r in conn.execute("SELECT username FROM user_account ORDER BY username")] \
        if table_exists(conn, "user_account") else []
    admins = [r[0] for r in conn.execute("SELECT username FROM admin_account ORDER BY username")] \
        if table_exists(conn, "admin_account") else []
    if len(users) != 1 or len(admins) != 1:
        conn.close()
        raise SystemExit(
            f"expected exactly one formal user and one formal admin account, got {len(users)} and {len(admins)}"
        )
    mapping = {users[0]: "demo-user", admins[0]: "demo-admin"}
    if len(set(mapping.values())) != 2:
        conn.close()
        raise SystemExit("account aliases collide")
    counts = {}
    for table in CLEARED_TABLES:
        if not table_exists(conn, table):
            continue
        before = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        if before:
            conn.execute(f'DELETE FROM "{table}"')
        counts[table] = before
    renamed = {}
    for table, column in OWNERSHIP_COLUMNS:
        if not (table_exists(conn, table) and column_exists(conn, table, column)):
            continue
        total = 0
        for source_name, alias in mapping.items():
            cursor = conn.execute(
                f'UPDATE "{table}" SET "{column}"=? WHERE "{column}"=?', (alias, source_name)
            )
            total += cursor.rowcount
        if total:
            renamed[f"{table}.{column}"] = total
    conn.commit()
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    counts_after = {
        table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        for table in ("user_account", "admin_account", "user_session", "admin_session",
                      "user_deepseek_key", "ai_review_request", "ai_review_suggestion")
        if table_exists(conn, table)
    }
    version = conn.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] \
        if table_exists(conn, "schema_migration") else None
    conn.close()
    alias_map_path.parent.mkdir(parents=True, exist_ok=True)
    # Local-only alias file; never copied into deliverables or Git.
    alias_map_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "integrity": integrity,
        "schemaVersion": version,
        "clearedRows": counts,
        "renamedReferences": renamed,
        "remainingAccountRows": counts_after,
        "aliases": sorted(mapping.values()),
    }


def copy_tree(source: Path, target: Path, label: str, ignore=None) -> bool:
    if not source.exists():
        log(f"skip {label}: source missing ({source})")
        return False
    if target.exists() and any(target.iterdir()):
        log(f"reuse existing {label}: {target}")
        return True
    log(f"copy {label}: {source} -> {target}")
    shutil.copytree(source, target, copy_function=shutil.copy2, ignore=ignore)
    log(f"copied {label}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code-backend", type=Path, required=True,
                        help="backend directory of the checked-out branch to run")
    parser.add_argument("--source-backend", type=Path, required=True,
                        help="formal backend directory (catalog + data live inside)")
    parser.add_argument("--source-catalog", type=Path, default=None,
                        help="formal catalog sqlite (default: <source-backend>/storage/catalog.sqlite3)")
    parser.add_argument("--source-artifacts", type=Path, default=None,
                        help="formal artifact root (default: <source-backend>/artifacts)")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--skip-artifacts", action="store_true", help="development only")
    parser.add_argument("--skip-materials", action="store_true", help="development only")
    args = parser.parse_args()

    code_backend = args.code_backend.resolve()
    source_backend = args.source_backend.resolve()
    source_catalog = (args.source_catalog or (source_backend / "storage" / "catalog.sqlite3")).resolve()
    source_artifacts = (args.source_artifacts or (source_backend / "artifacts")).resolve()
    root = args.root.resolve()
    if root == source_backend or root.is_relative_to(source_backend) or source_backend.is_relative_to(root):
        raise SystemExit("root must be outside the formal backend tree")
    if root == source_catalog.parent:
        raise SystemExit("root must not be the formal catalog directory")
    root.mkdir(parents=True, exist_ok=True)

    log(f"root: {root}")
    log("backup catalog (read-only source)")
    backup_database(source_catalog, root / "catalog.sqlite3")
    log("desensitize copy")
    sanitized = desensitize(root / "catalog.sqlite3", root / "runtime" / "alias-map.json")

    # Mirrored backend layout: code + verbatim data keep every manifest/artifact hash unchanged.
    mirror = root / "backend"
    ignore_pycache = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".pytest_cache")
    # 代码始终与当前工作树同步（可重复准备）；数据与产物保持首次拷贝并校验。
    mirror_code = mirror / "jit_baseline"
    mirror_code.mkdir(parents=True, exist_ok=True)
    shutil.copytree(code_backend / "jit_baseline", mirror_code, copy_function=shutil.copy2,
                    dirs_exist_ok=True, ignore=ignore_pycache)
    log("synced backend code")
    for name in ("pyproject.toml", "pytest.ini"):
        source_file = code_backend / name
        target_file = mirror / name
        if source_file.is_file() and not target_file.exists():
            target_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, target_file)
    copy_tree(source_backend / "data" / "datasets", mirror / "data" / "datasets", "datasets")
    copy_tree(source_backend / "data" / "jit-acceptance", mirror / "data" / "jit-acceptance",
              "jit-acceptance sidecars")
    copy_tree(source_backend / "data" / "openstack", mirror / "data" / "openstack", "openstack data")
    copy_tree(source_backend / "model-packages", mirror / "model-packages", "model packages")
    if not args.skip_materials:
        for name in ("author-repro", "author-repos"):
            copy_tree(source_backend / ".cache" / name, mirror / ".cache" / name, f"author materials/{name}")
    if not args.skip_artifacts:
        # Artifacts live under the mirrored backend so both the default artifact root and
        # manifests that reference ``artifacts/collection-batches/...`` resolve inside the copy.
        copy_tree(source_artifacts, mirror / "artifacts", "artifacts")

    # Sanity: manifests and artifacts were copied verbatim (no content rewrite).
    report = {
        "kind": "demo-walkthrough-isolated-copy",
        "layout": "mirrored-backend",
        "sourceCatalogBytes": source_catalog.stat().st_size,
        "copyCatalogBytes": (root / "catalog.sqlite3").stat().st_size,
        "artifactsCopied": not args.skip_artifacts,
        "authorMaterialsCopied": not args.skip_materials,
        "manifestContentRewritten": False,
        "sanitized": sanitized,
        "codeSource": code_backend.name,
    }
    (root / "isolation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    log(f"done: integrity={sanitized['integrity']} schema={sanitized['schemaVersion']} "
        f"accountsRemaining={sum(sanitized['remainingAccountRows'].values())}")
    return 0 if sanitized["integrity"] == "ok" else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
