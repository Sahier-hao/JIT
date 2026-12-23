# 文件导读：verify_docs_commands.py —— README 部署命令实跑校验（AC-DOC-01）
# 用途：在 backend/.cache 下的隔离目录实际执行并记录六项子检查：
#   AC-DOC-01-a  CLI --help 列出 catalog-init 与 serve
#   AC-DOC-01-b  catalog-init 能在独立目录完成（建库 + 两个内置模型包导入成功）
#   AC-DOC-01-c  cli serve 启动后 /api/health 返回 200
#   AC-DOC-01-d  一键开发脚本 scripts/dev.cmd + scripts/dev.py 存在且包含前后端启动
#   AC-DOC-01-e  README 声明的数据库迁移版本与代码 VERSION 一致
#   AC-DOC-01-f  README 提到 catalog-init 与 dev.cmd 入口
# 对应验收项：AC-DOC-01（部署说明可执行），由 run_acceptance.mjs 调用。
# 依赖：Python 标准库；会临时启动再停止一个隔离 serve 进程（端口优先用 --port，被占用时改用系统空闲端口）。
# 运行方式（仓库根目录）：
#   backend/.venv/Scripts/python.exe acceptance_test/scripts/verify_docs_commands.py \
#       --runtime backend/.cache/acceptance-runtime/docs-check \
#       --output acceptance_test/execution_records/docs/docs-commands.json --port 4299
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
# 用当前解释器（验收时应为 backend/.venv 的 Python）执行子命令，保证依赖环境一致。


def sanitize(text, runtime=None):
# 把输出中的运行时目录、仓库根目录、Python 解释器路径替换成 <runtime>/<repo>/<python>，
# 保证报告里不出现本机绝对路径。
    if runtime is not None:
        text = text.replace(str(runtime), "<runtime>")
    text = text.replace(str(ROOT), "<repo>")
    text = text.replace(PYTHON, "<python>")
    text = text.replace(PYTHON.replace("\\", "/"), "<python>")
    normalized_root = str(ROOT).replace("\\", "/")
    text = text.replace(normalized_root, "<repo>")
    return text


def run(command, env=None, timeout=300, runtime=None):
# 在 backend 目录同步执行子命令并捕获输出：强制 UTF-8、禁止写 __pycache__、带超时；
# 返回脱敏后的退出码/stdout/stderr，以及未脱敏的 rawStdout 供解析 JSON。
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
# 去掉仅供内部解析的 rawStdout，只保留可写入报告的字段。
    return {key: value for key, value in payload.items() if key != "rawStdout"}


def free_port(preferred):
# 查找可用端口：先尝试首选端口，失败则绑定端口 0 让系统分配，取得端口后立即释放返回。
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
# 轮询健康检查接口直到返回 200：进程提前退出或等待超时都返回 (False, 原因)。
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
# 主流程：准备隔离目录 → 依次执行 a～f 六项子检查 → 统一写报告并清理隔离目录。
    parser = argparse.ArgumentParser(description="核对 README 部署命令")
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=4299)
    args = parser.parse_args()

    runtime = args.runtime.resolve()
    # 运行时目录必须带 acceptance 标识，防止误删非验收目录。
    if "acceptance" not in str(runtime):
        raise SystemExit("运行时目录必须带 acceptance 标识")
    shutil.rmtree(runtime, ignore_errors=True)
    runtime.mkdir(parents=True)
    database = runtime / "docs.sqlite3"
    artifacts = runtime / "artifacts"
    datasets = runtime / "datasets"
    shutil.copytree(BACKEND / "data" / "datasets", datasets)
    # 准备隔离 SQLite、模型产物目录，并复制数据集描述目录。

    report = {"format": "acceptance-docs-commands-v1", "checks": []}
    try:
        # AC-DOC-01-a：CLI 帮助必须同时列出 catalog-init 与 serve 两个子命令。
        help_result = run([PYTHON, "-m", "jit_baseline.cli", "--help"], runtime=runtime)
        report["checks"].append({
            "id": "AC-DOC-01-a",
            "name": "CLI 帮助列出 catalog-init 与 serve",
            "passed": help_result["exitCode"] == 0
            and "catalog-init" in help_result["stdout"] and "serve" in help_result["stdout"],
            "result": public_result(help_result),
        })

        # AC-DOC-01-b：在独立目录执行 catalog-init（建库并导入内置模型包），最长等待 600 秒。
        init_result = run([
            PYTHON, "-m", "jit_baseline.cli", "catalog-init",
            "--database", str(database), "--artifact-root", str(artifacts),
        ], timeout=600, runtime=runtime)
        init_payload = None
        try:
            init_payload = json.loads(init_result.get("rawStdout") or init_result["stdout"])
        except (ValueError, TypeError):
            pass
        # 解析 catalog-init 输出的 JSON 摘要，核对两个模型包状态均为 completed 且无失败模型。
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

        # AC-DOC-01-c：用隔离目录环境变量在该端口启动 cli serve，等待 /api/health 后再终止进程。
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

        # AC-DOC-01-d：检查一键开发脚本存在，且 dev.py 同时包含后端启动（jit_baseline.cli serve）与前端启动（run dev）。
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

        # AC-DOC-01-e：在 README 中找同时含“数据库迁移”与“第”的声明行，抽取“第 N 版”与代码 VERSION 比对。
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        declared = None
        for line in readme.splitlines():
            if "数据库迁移" in line and "第" in line:
                declared = line.strip()
                break
        sys.path.insert(0, str(BACKEND))
        from jit_baseline.catalog_storage import VERSION
        # 导入数据库结构版本号（依赖上面把 backend 加入 sys.path 的那一行）。

        report["checks"].append({
            "id": "AC-DOC-01-e",
            "name": "README 声明的数据库迁移版本与代码一致",
            "passed": bool(declared) and f"第 {VERSION} 版" in declared,
            "declared": declared,
            "actual": VERSION,
        })
        # AC-DOC-01-f：README 必须提及 catalog-init 与 dev.cmd 两个入口。
        report["checks"].append({
            "id": "AC-DOC-01-f",
            "name": "README 包含 catalog-init 与一键开发入口说明",
            "passed": "catalog-init" in readme and "dev.cmd" in readme,
        })
    finally:
        # 汇总全部子检查写入报告（passed = 所有子检查都通过），并删除隔离运行时目录。
        report["passed"] = all(check["passed"] for check in report["checks"])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        shutil.rmtree(runtime, ignore_errors=True)


if __name__ == "__main__":
    main()
