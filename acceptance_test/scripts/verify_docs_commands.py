"""按 README/运维文档实际执行部署关键步骤，记录可复核的退出码与响应。

不修改默认开发库：catalog-init 与 serve 都使用 backend/.cache 下的独立目录，
服务端口优先使用空闲端口。输出只写相对标签与脱敏结果，不写本机绝对路径。
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
PYTHON = sys.executable


def sanitize(text, runtime=None):
    if runtime is not None:
        text = text.replace(str(runtime), "<runtime>")
    text = text.replace(str(ROOT), "<repo>")
    text = text.replace(PYTHON, "<python>")
    text = text.replace(PYTHON.replace("\\", "/"), "<python>")
    normalized_root = str(ROOT).replace("\\", "/")
    text = text.replace(normalized_root, "<repo>")
    return text


def run(command, env=None, timeout=300, runtime=None):
    completed = subprocess.run(
        command, cwd=BACKEND,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1",
             **(env or {})},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )
    return {
        "command": sanitize(" ".join(str(item) for item in command), runtime),
        "exitCode": completed.returncode,
        "stdout": sanitize(completed.stdout.strip()[:4000], runtime),
        "stderr": sanitize(completed.stderr.strip()[:2000], runtime),
        "rawStdout": completed.stdout,
    }


def public_result(payload):
    return {key: value for key, value in payload.items() if key != "rawStdout"}


def free_port(preferred):
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return sock.getsockname()[1]
    raise RuntimeError("无法绑定空闲端口")


def wait_health(url, process, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            return False, f"服务提前退出，退出码 {process.returncode}"
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                return response.status == 200, response.read().decode("utf-8")[:500]
        except Exception:  # noqa: BLE001 - 服务尚未就绪时继续重试
            time.sleep(0.5)
    return False, "等待健康检查超时"


def main():
    parser = argparse.ArgumentParser(description="核对 README 部署命令")
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=4299)
    args = parser.parse_args()

    runtime = args.runtime.resolve()
    if "acceptance" not in str(runtime):
        raise SystemExit("运行时目录必须带 acceptance 标识")
    shutil.rmtree(runtime, ignore_errors=True)
    runtime.mkdir(parents=True)
    database = runtime / "docs.sqlite3"
    artifacts = runtime / "artifacts"
    datasets = runtime / "datasets"
    shutil.copytree(BACKEND / "data" / "datasets", datasets)

    report = {"format": "acceptance-docs-commands-v1", "checks": []}
    try:
        help_result = run([PYTHON, "-m", "jit_baseline.cli", "--help"], runtime=runtime)
        report["checks"].append({
            "id": "AC-DOC-01-a",
            "name": "CLI 帮助列出 catalog-init 与 serve",
            "passed": help_result["exitCode"] == 0
            and "catalog-init" in help_result["stdout"] and "serve" in help_result["stdout"],
            "result": public_result(help_result),
        })

        init_result = run([
            PYTHON, "-m", "jit_baseline.cli", "catalog-init",
            "--database", str(database), "--artifact-root", str(artifacts),
        ], timeout=600, runtime=runtime)
        init_payload = None
        try:
            init_payload = json.loads(init_result.get("rawStdout") or init_result["stdout"])
        except (ValueError, TypeError):
            pass
        current_schema = (init_payload or {}).get("currentSchemaPackage") or {}
        bundled = (init_payload or {}).get("bundledPackage") or {}
        packages_ok = (
            current_schema.get("status") == "completed" and not current_schema.get("failedCount")
            and bundled.get("status") == "completed" and not bundled.get("failedCount")
        )
        report["checks"].append({
            "id": "AC-DOC-01-b",
            "name": "catalog-init 可在独立目录完成",
            "passed": init_result["exitCode"] == 0 and database.is_file() and packages_ok,
            "databaseCreated": database.is_file(),
            "catalogVersion": (init_payload or {}).get("version"),
            "bundledStatus": bundled.get("status"),
            "currentSchemaStatus": current_schema.get("status"),
            "packageCounts": {
                "currentSchemaModels": current_schema.get("modelCount"),
                "bundledModels": bundled.get("modelCount"),
            },
            "result": public_result(init_result),
        })

        port = free_port(args.port)
        env = {
            "JIT_CATALOG_DATABASE": str(database),
            "JIT_ARTIFACT_ROOT": str(artifacts),
            "JIT_DATASET_ROOT": str(datasets),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        process = subprocess.Popen(
            [PYTHON, "-m", "jit_baseline.cli", "serve", "--port", str(port)],
            cwd=BACKEND, env={**os.environ, "PYTHONIOENCODING": "utf-8", **env},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace",
        )
        try:
            healthy, health_body = wait_health(f"http://127.0.0.1:{port}/api/health", process)
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
        report["checks"].append({
            "id": "AC-DOC-01-c",
            "name": "serve 启动后 /api/health 可访问",
            "passed": healthy,
            "port": port,
            "health": health_body,
        })

        dev_cmd = ROOT / "scripts" / "dev.cmd"
        dev_py = ROOT / "scripts" / "dev.py"
        dev_text = dev_py.read_text(encoding="utf-8", errors="replace") if dev_py.is_file() else ""
        report["checks"].append({
            "id": "AC-DOC-01-d",
            "name": "README 提供的一键开发脚本存在且包含前后端启动",
            "passed": dev_cmd.is_file() and dev_py.is_file()
            and "jit_baseline.cli" in dev_text and "serve" in dev_text and "run dev" in dev_text,
            "script": "scripts/dev.cmd -> scripts/dev.py",
        })

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        declared = None
        for line in readme.splitlines():
            if "数据库迁移" in line and "第" in line:
                declared = line.strip()
                break
        sys.path.insert(0, str(BACKEND))
        from jit_baseline.catalog_storage import VERSION

        report["checks"].append({
            "id": "AC-DOC-01-e",
            "name": "README 声明的数据库迁移版本与代码一致",
            "passed": bool(declared) and f"第 {VERSION} 版" in declared,
            "declared": declared,
            "actual": VERSION,
        })
        report["checks"].append({
            "id": "AC-DOC-01-f",
            "name": "README 包含 catalog-init 与一键开发入口说明",
            "passed": "catalog-init" in readme and "dev.cmd" in readme,
        })
    finally:
        report["passed"] = all(check["passed"] for check in report["checks"])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        shutil.rmtree(runtime, ignore_errors=True)


if __name__ == "__main__":
    main()
