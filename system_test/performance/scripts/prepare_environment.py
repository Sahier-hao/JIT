# ============================================================================
# 【中文导读】创建隔离的性能测试环境（服务端性能测试 · 环境准备第 1 步）
# ----------------------------------------------------------------------------
# 用途：
#   在指定的临时根目录下建立一套完全独立于正式数据的性能测试环境，不触碰默认
#   catalog 数据库与共享 artifacts，也不启动任何服务。依次执行 3 个后端 CLI：
#     1) catalog-init：把随包内置的 9 个模型与 current-v2 模型包导入全新的
#        SQLite catalog 与 artifacts 目录；
#     2) register-dataset：把 OpenStack 基准数据集描述写入临时 dataset 注册目录；
#     3) import-dataset：把该数据集的 12,374 行特征导入临时库，使后续解释基线
#        能使用真实训练集特征均值。
#   同时把 1,853 行性能测试 CSV 复制到 <root>/fixtures/ 并记录 SHA-256。
#
# 安全保护：
#   拒绝把仓库根/backend 目录当作临时根；拒绝默认数据库与共享 artifact 根；
#   临时根非空时必须显式传 --reset，且目录内必须存在本脚本写出的 environment.json
#   才允许删除重建，防止误删其他目录。
#
# 所属环节：
#   服务端性能测试环境准备第 1 步（之后需启动隔离服务，再运行 provision.py）。
#
# 依赖：
#   backend 虚拟环境中的 jit_baseline.cli 模块（通过子进程调用）；本脚本仅用标准库。
#
# 运行示例：
#   backend/.venv/Scripts/python.exe system_test/performance/scripts/prepare_environment.py \
#     --root <TMP>/jit-perf-env
#
# 输出物：
#   <root>/catalog.sqlite3、<root>/artifacts/、<root>/datasets/、
#   <root>/fixtures/openstack-test-1853.csv、<root>/environment.json
# ============================================================================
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

# 路径常量：HERE=scripts 目录；REPO=仓库根；BACKEND=backend 目录；
# DEFAULT_DATABASE / SHARED_ARTIFACTS 是必须避开的生产/共享路径；
# FIXTURE 是随测试数据提供的 1,853 行 OpenStack CSV；VERSION 标识本次环境协议版本。
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BACKEND = REPO / "backend"
DEFAULT_DATABASE = BACKEND / "storage" / "catalog.sqlite3"
SHARED_ARTIFACTS = BACKEND / "artifacts"
FIXTURE = HERE.parent / "data" / "openstack-test-1853.csv"
VERSION = "2026-12-08"


# 通过 Windows API GlobalMemoryStatusEx 读取本机物理内存总字节数，写入 environment.json
# 记录测试主机信息；非 Windows 平台或调用失败时返回 None（不影响后续步骤）。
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


# 按 1 MiB 分块读取文件并计算 SHA-256，用于记录测试数据夹具的完整性指纹。
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# 以当前虚拟环境解释器运行 `python -m jit_baseline.cli <arguments>`（工作目录 backend），
# 强制 UTF-8 输出；非零退出码直接终止并附带输出尾部；成功时解析 stdout 的 JSON。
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
    # 参数：--root 必填，指定隔离环境根目录；--reset 允许重建已存在的本协议环境目录。
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--reset", action="store_true")
    options = parser.parse_args()
    root = options.root.resolve()

    # 安全检查 1：拒绝直接使用仓库根或 backend 目录作为临时根。
    if root.resolve() == BACKEND.resolve() or root.resolve() == REPO.resolve():
        raise SystemExit("refusing the repository root as the temporary root")
    # 安全检查 2：非空目录必须带 --reset，且只有存在 environment.json（本脚本产物）才允许删除。
    if root.exists() and any(root.iterdir()):
        if not options.reset:
            raise SystemExit(f"temporary root is not empty: {root}; pass --reset to recreate it")
        if not (root / "environment.json").is_file():
            raise SystemExit(f"refusing to delete an unrecognised directory: {root}")
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "fixtures").mkdir(exist_ok=True)
    # 把固定 1,853 行 CSV 复制进临时根，后续 provision/压测都从 fixture 读取。
    shutil.copy2(FIXTURE, root / "fixtures" / FIXTURE.name)

    database = root / "catalog.sqlite3"
    artifacts = root / "artifacts"
    datasets = root / "datasets"
    # 安全检查 3：临时库与 artifacts 不能与默认库/共享目录指向同一路径。
    if database.resolve() == DEFAULT_DATABASE.resolve():
        raise SystemExit("refusing the default catalog database")
    if artifacts.resolve() == SHARED_ARTIFACTS.resolve():
        raise SystemExit("refusing the shared artifact root")
    datasets.mkdir(exist_ok=True)

    # 步骤 1：初始化临时 catalog 与 artifact 根（导入内置 9 个模型与 current-v2 模型包）。
    commands = {
        "catalogInit": _run([
            "catalog-init", "--database", str(database), "--artifact-root", str(artifacts),
        ]),
        # 步骤 2：把 OpenStack 基准数据集描述注册到临时 datasets 目录。
        "registerDataset": _run([
            "register-dataset", "--output", str(datasets),
        ]),
    }
    # register-dataset 输出的清单路径固定为 openstack-six-v1 下的基准版本描述文件。
    manifest = datasets / "openstack-six-v1" / "openstack-six-v1-2011-11-29_2014-02-28.json"
    # 步骤 3：把清单中的 12,374 行特征导入临时库，供解释基线计算真实训练均值。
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
        # 记录测试主机信息，便于复现与解释性能差异。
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
        # 模型总数 = 内置旧包模型数 + current-v2 包模型数。
        "models": len(commands["catalogInit"].get("bundledPackage", {}).get("models", [])
                      + commands["catalogInit"].get("currentSchemaPackage", {}).get("models", [])),
        "fixtureSha256": environment["fixture"]["sha256"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
