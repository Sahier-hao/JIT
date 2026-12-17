"""Q5 演示走查编排：隔离脱敏副本 → 在线走查 → 断开外部依赖离线走查。

流程（所有写入只落在 ``--root``，正式库/模型/服务不被修改）：

1. 可选调用 ``prepare_isolated.py`` 从正式目录库只读备份并脱敏、镜像数据集与模型产物；
2. 从 ``<root>/backend`` 启动隔离后端（独立回环端口），经产品接口建立一次性账户；
3. 从当前工作树 ``frontend/dist`` 启动独立的 Vite 预览服务（代理到隔离后端）；
4. 运行 ``walkthrough.mjs`` 逐步截图、计时与断言（online）；
5. 以仅作用于测试进程的失效代理/失效 Git 代理重启隔离后端，重复核心走查并验证
   离线缓存回退（offline）；不修改全机网络或系统代理；
6. 停止自己启动的进程并写出可复核摘要。

用法::

    python run_demo.py --root D:/tmp/jit-q5-demo \
        --source-backend D:/code/jit-defect-prediction/backend

前置条件：``frontend/dist`` 已由当前工作树构建（``cd frontend && npm run build``），
``node`` 在 PATH 中，Chrome 位于默认路径或由 ``--chrome`` / ``DEMO_CHROME`` 指定。
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
ROOT_DEFAULT_UNUSED = None
OFFLINE_CLAUDE_OVERVIEW_REPO = "8014faa6-8eec-5ed0-9f20-6f4d9344b12a"


def log(message: str) -> None:
    print(f"[demo] {message}", flush=True)


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def pick_port(preferred: int, *, avoid: tuple[int, ...] = (19280, 19281)) -> int:
    port = preferred
    while port in avoid or not port_free(port):
        port += 1
        if port > preferred + 40:
            raise SystemExit("no free loopback port found")
    return port


def http_json(url: str, *, method: str = "GET", payload=None, cookies: dict | None = None,
              timeout: float = 60.0):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/json", **({"Content-Type": "application/json"} if data else {}),
    })
    if cookies:
        request.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read()
            parsed = json.loads(body) if body else None
            set_cookies = response.headers.get_all("Set-Cookie") or []
            return response.status, parsed, set_cookies
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            parsed = json.loads(body)
        except ValueError:
            parsed = body.decode("utf-8", "replace")
        return exc.code, parsed, []


def wait_http(url: str, timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.time() < deadline:
        try:
            with opener.open(url, timeout=3.0) as response:
                if response.status == 200:
                    response.read(64)
                    return True
        except (OSError, ValueError):
            pass
        time.sleep(0.8)
    return False


def parse_cookies(headers: list[str]) -> dict:
    cookies = {}
    for header in headers:
        pair = header.split(";", 1)[0]
        if "=" in pair:
            name, value = pair.split("=", 1)
            cookies[name.strip()] = value.strip()
    return cookies


class OrphanKiller:
    """只停止本脚本启动的进程。"""

    def __init__(self):
        self.processes: list[subprocess.Popen] = []

    def spawn(self, args: list[str], *, cwd: Path, env: dict, log_path: Path) -> subprocess.Popen:
        handle = log_path.open("wb")
        process = subprocess.Popen(args, cwd=str(cwd), env=env, stdout=handle, stderr=subprocess.STDOUT)
        process._log_handle = handle  # type: ignore[attr-defined]
        self.processes.append(process)
        return process

    def stop(self, process: subprocess.Popen | None) -> None:
        if process is None:
            return
        if process.poll() is None:
            try:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, check=False)
            except OSError:
                process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
        handle = getattr(process, "_log_handle", None)
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass
        if process in self.processes:
            self.processes.remove(process)

    def stop_all(self) -> None:
        for process in list(self.processes):
            self.stop(process)


def backend_env(root: Path, repo: Path, frontend_port: int, mode: str) -> dict:
    env = dict(os.environ)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy",
                "NO_PROXY", "no_proxy", "JIT_GIT_PROXY", "GIT_CONFIG_GLOBAL", "JIT_GITHUB_TOKEN",
                "GITHUB_TOKEN", "GH_TOKEN"):
        env.pop(key, None)
    mirror = root / "backend"
    artifacts = mirror / "artifacts"
    env.update({
        "JIT_CATALOG_DATABASE": str(root / "catalog.sqlite3"),
        "JIT_ARTIFACT_ROOT": str(artifacts),
        "JIT_DATASET_ROOT": str(mirror / "data" / "datasets"),
        "JIT_REPO_CACHE_DIR": str(root / "repo-cache"),
        "JIT_AUTHOR_MATERIAL_ROOT": str(mirror),
        "JIT_FRONTEND_PORT": str(frontend_port),
        "JIT_EXTRA_FRONTEND_PORTS": str(frontend_port),
        "JIT_MODEL_DIAGNOSTICS_ROOT": os.pathsep.join([
            str(repo / "docs" / "evidence" / "model-diagnostics"), str(artifacts / "model-diagnostics")]),
        "JIT_BENEFIT_REPORT_ROOT": os.pathsep.join([str(repo / "docs" / "evidence"), str(artifacts)]),
        "JIT_RELEASE_REPORT_ROOT": os.pathsep.join([str(repo / "docs" / "evidence"), str(artifacts)]),
        "JIT_MULTI_PROJECT_REPORT_ROOT": os.pathsep.join([str(repo / "docs" / "evidence"), str(artifacts)]),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    })
    if mode == "online":
        env["NO_PROXY"] = env["no_proxy"] = (
            "api.github.com,github.com,raw.githubusercontent.com,127.0.0.1,localhost")
    else:
        dead = "http://127.0.0.1:9"
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env[key] = dead
        env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost,::1"
        env["JIT_GIT_PROXY"] = dead
        gitconfig = root / "runtime" / "offline.gitconfig"
        gitconfig.parent.mkdir(parents=True, exist_ok=True)
        gitconfig.write_text(
            "[http]\n\tproxy = http://127.0.0.1:9\n[https]\n\tproxy = http://127.0.0.1:9\n",
            encoding="utf-8",
        )
        env["GIT_CONFIG_GLOBAL"] = str(gitconfig)
    return env


def provision(root: Path, base_url: str) -> dict:
    creds_path = root / "runtime" / "credentials.json"
    creds_path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(2):
        if creds_path.exists():
            creds = json.loads(creds_path.read_text(encoding="utf-8"))
        else:
            creds = {
                "user": {"username": "demo-user", "password": secrets.token_urlsafe(18)},
                "admin": {"username": "demo-admin", "password": secrets.token_urlsafe(18)},
            }
            creds_path.write_text(json.dumps(creds, ensure_ascii=False, indent=2), encoding="utf-8")
        admin_status, _, _ = http_json(
            f"{base_url}/api/admin/login", method="POST", payload=creds["admin"])
        if admin_status != 200:
            status, _, _ = http_json(
                f"{base_url}/api/admin/setup", method="POST", payload=creds["admin"])
            if status in (200, 201):
                admin_status = 200
        user_status, _, _ = http_json(
            f"{base_url}/api/user/login", method="POST", payload=creds["user"])
        if user_status != 200:
            status, _, _ = http_json(
                f"{base_url}/api/user/register", method="POST", payload=creds["user"])
            if status in (200, 201):
                user_status = 200
        if admin_status == 200 and user_status == 200:
            return creds
        creds_path.unlink(missing_ok=True)
        log(f"provision retry {attempt + 1}: admin={admin_status} user={user_status}")
    raise SystemExit("unable to provision disposable demo accounts in the isolated copy")


def run_walkthrough(repo: Path, root: Path, base_url: str, mode: str, creds: dict,
                    evidence_dir: Path, chrome: str | None, extra_env: dict | None = None) -> dict:
    env = dict(os.environ)
    env.update({
        "DEMO_REPO": str(repo),
        "DEMO_BASE_URL": base_url,
        "DEMO_MODE": mode,
        "DEMO_EVIDENCE_DIR": str(evidence_dir),
        "DEMO_USER_USERNAME": creds["user"]["username"],
        "DEMO_USER_PASSWORD": creds["user"]["password"],
        "DEMO_ADMIN_USERNAME": creds["admin"]["username"],
        "DEMO_ADMIN_PASSWORD": creds["admin"]["password"],
    })
    if chrome:
        env["DEMO_CHROME"] = chrome
    if extra_env:
        env.update(extra_env)
    node = shutil.which("node") or "node"
    log(f"walkthrough mode={mode} base={base_url}")
    started = time.time()
    completed = subprocess.run([node, str(HERE / "walkthrough.mjs")], check=False, cwd=str(repo), env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
    elapsed = round(time.time() - started, 1)
    log_path = evidence_dir / "data" / f"walkthrough-{mode}.log.txt"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(completed.stdout + ("\n[stderr]\n" + completed.stderr if completed.stderr else ""),
                        encoding="utf-8")
    for line in completed.stdout.splitlines():
        if line.startswith(("PASS", "FAIL", "     check failed", "online:", "offline:")):
            log(line)
    if completed.stderr.strip():
        log(f"walkthrough stderr tail: {completed.stderr.strip()[-400:]}")
    return {"exitCode": completed.returncode, "elapsedSeconds": elapsed}


def age_offline_overview_cache(root: Path) -> str:
    database = root / "catalog.sqlite3"
    connection = sqlite3.connect(str(database))
    try:
        connection.execute(
            "UPDATE repository_overview SET fetched_at=? WHERE repository_id=?",
            ("2026-01-01T00:00:00Z", OFFLINE_CLAUDE_OVERVIEW_REPO),
        )
        connection.commit()
        fetched = connection.execute(
            "SELECT fetched_at FROM repository_overview WHERE repository_id=?",
            (OFFLINE_CLAUDE_OVERVIEW_REPO,)).fetchone()
    finally:
        connection.close()
    return fetched[0] if fetched else ""


def reset_copy_state(root: Path) -> None:
    """每次走查前只清空隔离副本中的个人工作单，保证从干净演示状态开始。"""
    database = root / "catalog.sqlite3"
    connection = sqlite3.connect(str(database))
    try:
        connection.execute("DELETE FROM review_work")
        connection.commit()
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument("--source-backend", type=Path, default=None,
                        help="正式 backend 目录，仅 prepare 阶段只读使用")
    parser.add_argument("--mode", choices=["online", "offline", "both"], default="both")
    parser.add_argument("--backend-port", type=int, default=19380)
    parser.add_argument("--frontend-port", type=int, default=19381)
    parser.add_argument("--chrome", default=os.environ.get("DEMO_CHROME"))
    parser.add_argument("--skip-prepare", action="store_true")
    parser.add_argument("--skip-build", action="store_true", help="跳过前端 dist 存在性检查")
    args = parser.parse_args()

    root = args.root.resolve()
    repo = args.repo.resolve()
    evidence_dir = repo / "docs" / "evidence" / "demo-walkthrough"
    python = sys.executable
    killer = OrphanKiller()
    backend = None
    frontend = None
    results = {"modes": {}, "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        if not args.skip_prepare:
            if args.source_backend is None:
                raise SystemExit("--source-backend is required unless --skip-prepare is given")
            log("prepare isolated desensitized copy")
            prepared = subprocess.run([
                python, str(HERE / "prepare_isolated.py"),
                "--code-backend", str(repo / "backend"),
                "--source-backend", str(args.source_backend.resolve()),
                "--root", str(root),
            ], check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
            print(prepared.stdout[-1500:], flush=True)
            if prepared.returncode != 0:
                print(prepared.stderr[-1500:], flush=True)
                raise SystemExit(f"prepare_isolated failed with exit {prepared.returncode}")
        isolation_path = root / "isolation.json"
        if isolation_path.exists():
            (evidence_dir / "data").mkdir(parents=True, exist_ok=True)
            shutil.copy2(isolation_path, evidence_dir / "data" / "isolation.json")
        dist_index = repo / "frontend" / "dist" / "index.html"
        if not dist_index.is_file() and not args.skip_build:
            raise SystemExit("frontend/dist/index.html is missing; run `cd frontend && npm run build` first")

        backend_port = pick_port(args.backend_port)
        frontend_port = pick_port(args.frontend_port, avoid=(19280, 19281, backend_port))
        results["ports"] = {"backend": backend_port, "frontend": frontend_port}
        log(f"ports backend={backend_port} frontend={frontend_port}")

        # 预览服务与后端端口固定；每个模式只重启后端（前端代理指向同一后端端口）。
        node = shutil.which("node") or "node"
        preview_env = dict(os.environ)
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
            preview_env.pop(key, None)
        preview_env.update({
            "JIT_FRONTEND_PORT": str(frontend_port),
            "JIT_API_PROXY_TARGET": f"http://127.0.0.1:{backend_port}",
        })
        vite_bin = repo / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
        frontend = killer.spawn(
            [node, str(vite_bin), "preview", "--host", "127.0.0.1", "--port", str(frontend_port)],
            cwd=repo / "frontend", env=preview_env, log_path=root / "runtime" / "frontend.log")
        if not wait_http(f"http://127.0.0.1:{frontend_port}/", 40):
            raise SystemExit("frontend preview did not become ready")
        base_url = f"http://127.0.0.1:{frontend_port}"

        modes = ["online", "offline"] if args.mode == "both" else [args.mode]
        creds = None
        for mode in modes:
            reset_copy_state(root)
            log(f"start isolated backend mode={mode}")
            backend = killer.spawn(
                [python, "-m", "jit_baseline.cli", "serve", "--port", str(backend_port)],
                cwd=root / "backend",
                env=backend_env(root, repo, frontend_port, mode),
                log_path=root / "runtime" / f"backend-{mode}.log",
            )
            if not wait_http(f"http://127.0.0.1:{backend_port}/api/health", 90):
                raise SystemExit(f"isolated backend ({mode}) did not become ready")
            creds = provision(root, f"http://127.0.0.1:{backend_port}")
            if mode == "offline":
                aged = age_offline_overview_cache(root)
                offline_setup = {
                    "note": "离线测试只作用于隔离后端进程：失效 HTTP/HTTPS/Git 代理与失效 Git 全局配置，不改全机网络；概览缓存时间被置旧以验证缓存回退。",
                    "overviewCacheAgedTo": aged,
                }
                (evidence_dir / "data" / "offline-setup.json").write_text(
                    json.dumps(offline_setup, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                walk_extra = {"DEMO_EXPECT_STALE_OVERVIEW": "1"}
            else:
                walk_extra = {}
            run = run_walkthrough(repo, root, base_url, mode, creds, evidence_dir, args.chrome, walk_extra)
            results["modes"][mode] = run
            killer.stop(backend)
            backend = None
        (evidence_dir / "data").mkdir(parents=True, exist_ok=True)
        (evidence_dir / "data" / "run-summary.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        failed = [mode for mode, run in results["modes"].items() if run.get("exitCode") != 0]
        return 1 if failed else 0
    finally:
        killer.stop(backend)
        killer.stop(frontend)
        killer.stop_all()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
