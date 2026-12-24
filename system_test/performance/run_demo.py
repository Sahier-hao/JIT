"""一键性能测试演示启动器（自动起停隔离后端 + 运行 Locust 压测 / 瞬时并发 / 实时网页仪表盘）。

[AI生成] 供课程答辩与本机演示使用；不修改仓库源码、不覆盖正式报告、不触碰默认数据库。

常用命令（在仓库根目录执行）：
  # 1. 无头压测 20 秒 + 瞬时并发（输出到 temp/perf-demo/，不覆盖正式结果）
  .cache\\perf-venv\\Scripts\\python.exe 交付包\\system_test\\performance\\run_demo.py --duration 20s --with-burst

  # 2. 启动 Locust 实时可视化网页仪表盘（自动打开 http://127.0.0.1:8089，按 Ctrl+C 自动收尾）
  .cache\\perf-venv\\Scripts\\python.exe 交付包\\system_test\\performance\\run_demo.py --web
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = ROOT / "backend"
BACKEND_PYTHON = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
PERF_SCRIPTS = ROOT / "system_test" / "performance" / "scripts"
LOCUSTFILE = PERF_SCRIPTS / "locustfile.py"
PREPARE_SCRIPT = PERF_SCRIPTS / "prepare_environment.py"
PROVISION_SCRIPT = PERF_SCRIPTS / "provision.py"
ENV_ROOT = ROOT / ".cache" / "perf-demo-run"
OUTPUT_DIR = ROOT / "temp" / "perf-demo"


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _wait_health(base_url: str, proc: subprocess.Popen[bytes], timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    url = f"{base_url}/api/health"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"隔离后端提前退出（退出码 {proc.returncode}），请检查上方报错。")
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.5)
    raise TimeoutError(f"等待隔离后端就绪超时（{timeout:.0f}s）：{url}")


def _random_password() -> str:
    return f"Demo!{secrets.token_urlsafe(12)}a1"


def _stop_process(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5.0)
    except OSError:
        pass


def _print_locust_summary(stats_csv: Path) -> None:
    if not stats_csv.is_file():
        return
    with stats_csv.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    agg = next((row for row in rows if row.get("Name") == "Aggregated"), None)
    if not agg:
        return
    print("\n=== Locust 压测摘要（全部请求汇总） ===")
    print(f"总请求数：{agg.get('Request Count', '?')}  |  失败数：{agg.get('Failure Count', '?')}")
    print(f"吞吐量：{agg.get('Requests/s', '?')} req/s  |  平均耗时：{agg.get('Average Response Time', '?')} ms")
    print(f"P95 耗时：{agg.get('95%', '?')} ms  |  P99 耗时：{agg.get('99%', '?')} ms")


def _run_burst(context_path: Path) -> dict[str, Any]:
    if str(PERF_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(PERF_SCRIPTS))
    import burst  # type: ignore[import-not-found]

    context = json.loads(context_path.read_text(encoding="utf-8"))
    report = {
        "kind": "burst-concurrency-demo",
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sameFileImports": burst._same_file_imports(context, 8),
        "sameAccountPredictions": burst._same_account_predictions(context, 20),
        "multiAccountPredictions": burst._multi_account_predictions(context, 5),
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / "burst-demo.json"
    out_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== 瞬时并发摘要（threading.Barrier 同时放行） ===")
    imp = report["sameFileImports"]
    same = report["sameAccountPredictions"]
    multi = report["multiAccountPredictions"]
    print(
        f"1. 同文件并发导入 8 次：状态 {imp.get('statuses')}，不同任务数 {imp.get('distinctTaskIds')}，"
        f"幂等复用 {imp.get('reusedTasks')} 次，错误 {len(imp.get('errors', []))} 个"
    )
    print(
        f"2. 同账号并发预测 20 次：状态 {same.get('statuses')}，唯一批次数 {same.get('distinctBatchIds')}，"
        f"重复批次数 {same.get('duplicateBatchIds')}，错误 {len(same.get('errors', []))} 个"
    )
    print(
        f"3. 4 账号各并发 5 次（共 20 次）：状态 {multi.get('statuses')}，唯一批次数 {multi.get('distinctBatchIds')}，"
        f"跨账号泄漏 {len(multi.get('crossAccountLeaks', []))} 个，错误 {len(multi.get('errors', []))} 个"
    )
    print(f"并发明细已写入：{out_file.relative_to(ROOT)}")
    return report


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="JIT 性能测试一键演示启动器（隔离环境，不改正式报告）")
    parser.add_argument("--users", type=int, default=10, help="无头压测并发用户数（默认 10）")
    parser.add_argument("--spawn-rate", type=float, default=5.0, help="每秒启动用户数（默认 5）")
    parser.add_argument("--duration", default="20s", help="无头压测持续时长（默认 20s，如 1m / 10m）")
    parser.add_argument("--port", type=int, default=18181, help="隔离后端端口（默认 18181）")
    parser.add_argument("--web-port", type=int, default=8089, help="Locust 实时网页端口（默认 8089）")
    parser.add_argument("--web", action="store_true", help="打开 Locust 实时可视化网页仪表盘")
    parser.add_argument("--with-burst", action="store_true", help="压测后顺带跑三类瞬时并发测试")
    parser.add_argument("--reuse-env", action="store_true", help="若隔离环境与 context.json 已就绪则直接复用")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    if not BACKEND_PYTHON.is_file():
        print(f"错误：未找到后端虚拟环境 Python：{BACKEND_PYTHON}", file=sys.stderr)
        return 1
    if _port_in_use(args.port):
        print(f"错误：隔离后端端口 {args.port} 已被占用，请改用 --port <其他空闲端口>。", file=sys.stderr)
        return 1
    if args.web and _port_in_use(args.web_port):
        print(f"错误：Locust 网页端口 {args.web_port} 已被占用，请改用 --web-port <其他空闲端口>。", file=sys.stderr)
        return 1

    base_url = f"http://127.0.0.1:{args.port}"
    context_path = ENV_ROOT / "context.json"
    reuse = False
    if args.reuse_env and context_path.is_file() and (ENV_ROOT / "catalog.sqlite3").is_file():
        try:
            existing = json.loads(context_path.read_text(encoding="utf-8"))
            reuse = existing.get("baseUrl") == base_url
        except (OSError, json.JSONDecodeError):
            reuse = False

    if not reuse:
        print(f"[1/4] 准备一次性隔离环境（{ENV_ROOT.relative_to(ROOT)}）...")
        prep = subprocess.run(
            [str(BACKEND_PYTHON), str(PREPARE_SCRIPT), "--root", str(ENV_ROOT), "--reset"],
            cwd=ROOT,
        )
        if prep.returncode != 0:
            print("错误：隔离环境准备失败。", file=sys.stderr)
            return prep.returncode
    else:
        print(f"[1/4] 复用已有隔离环境（{ENV_ROOT.relative_to(ROOT)}）...")

    backend_env = os.environ.copy()
    backend_env.update({
        "JIT_CATALOG_DATABASE": str(ENV_ROOT / "catalog.sqlite3"),
        "JIT_ARTIFACT_ROOT": str(ENV_ROOT / "artifacts"),
        "JIT_DATASET_ROOT": str(ENV_ROOT / "datasets"),
        "JIT_FRONTEND_PORT": "4174",
        "JIT_EXTRA_FRONTEND_PORTS": "4174",
    })
    backend_proc: subprocess.Popen[bytes] | None = None
    try:
        print(f"[2/4] 启动隔离后端（{base_url}，单 worker，不碰正式库）...")
        backend_proc = subprocess.Popen(
            [str(BACKEND_PYTHON), "-m", "jit_baseline.cli", "serve", "--port", str(args.port)],
            cwd=BACKEND_DIR,
            env=backend_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_health(base_url, backend_proc)
        print("      隔离后端已就绪。")

        if not reuse:
            print("[3/4] 预置 6 个临时测试账号与 1,853 行数据集/批次...")
            prov_env = os.environ.copy()
            prov_env["PERF_ADMIN_PASSWORD"] = _random_password()
            prov_env["PERF_USER_PASSWORD"] = _random_password()
            prov = subprocess.run(
                [
                    str(BACKEND_PYTHON),
                    str(PROVISION_SCRIPT),
                    "--root", str(ENV_ROOT),
                    "--base-url", base_url,
                    "--users", "6",
                ],
                cwd=ROOT,
                env=prov_env,
            )
            if prov.returncode != 0:
                print("错误：预置测试账号与数据失败。", file=sys.stderr)
                return prov.returncode
        else:
            print("[3/4] 跳过预置（复用现有账号与批次）。")

        locust_env = os.environ.copy()
        locust_env["PERF_CONTEXT"] = str(context_path)
        locust_env["PERF_HOST"] = base_url

        if args.web:
            web_url = f"http://127.0.0.1:{args.web_port}"
            print(f"[4/4] 启动 Locust 实时网页仪表盘：{web_url}")
            print(f"      在网页中填写 Number of users={args.users}、Ramp up={int(args.spawn_rate)}，点击 Start 即可实时看曲线。")
            print("      演示结束后回到本窗口按 Ctrl+C，脚本会自动关闭隔离后端。")
            timer = threading.Timer(2.0, lambda: webbrowser.open(web_url))
            timer.daemon = True
            timer.start()
            cmd = [
                sys.executable, "-m", "locust",
                "-f", str(LOCUSTFILE),
                "--host", base_url,
                "--web-port", str(args.web_port),
            ]
            try:
                subprocess.run(cmd, cwd=ROOT, env=locust_env)
            except KeyboardInterrupt:
                print("\n收到中断信号，正在收尾...")
            return 0

        if OUTPUT_DIR.exists():
            shutil.rmtree(OUTPUT_DIR)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        html_report = OUTPUT_DIR / "locust-report.html"
        csv_prefix = OUTPUT_DIR / "locust"
        print(f"[4/4] 开始 Locust 压测：{args.users} 并发 / 每秒起 {args.spawn_rate:g} / 持续 {args.duration} ...")
        cmd = [
            sys.executable, "-m", "locust",
            "-f", str(LOCUSTFILE),
            "--headless",
            "-u", str(args.users),
            "-r", str(args.spawn_rate),
            "-t", args.duration,
            "--host", base_url,
            "--csv", str(csv_prefix),
            "--html", str(html_report),
        ]
        res = subprocess.run(cmd, cwd=ROOT, env=locust_env)
        _print_locust_summary(OUTPUT_DIR / "locust_stats.csv")
        print(f"HTML 报告已生成：{html_report.relative_to(ROOT)}")
        exit_code = res.returncode

        if args.with_burst:
            burst_report = _run_burst(context_path)
            err_total = (
                len(burst_report["sameFileImports"].get("errors", []))
                + len(burst_report["sameAccountPredictions"].get("errors", []))
                + len(burst_report["multiAccountPredictions"].get("errors", []))
            )
            if err_total > 0 and exit_code == 0:
                exit_code = 1
        return exit_code
    finally:
        print("正在关闭隔离后端...")
        _stop_process(backend_proc)
        print("已清理完毕（未改动默认数据库与正式报告）。")


if __name__ == "__main__":
    raise SystemExit(main())
