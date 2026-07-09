#!/usr/bin/env python3
"""Cross-platform local-only launcher for Codex Manager."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser


SCRIPT_DIR = Path(__file__).resolve().parent
CODEXMGR_ROOT = SCRIPT_DIR.parent
REPO_ROOT = SCRIPT_DIR.parents[1]
BACKEND = CODEXMGR_ROOT / "backend"
FRONTEND = CODEXMGR_ROOT / "frontend"
RUN_CODEXMGR = SCRIPT_DIR / "run_codexmgr.py"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.config import ManagerSettings  # noqa: E402


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True), flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Start local-only codexmgr")
    parser.add_argument("--task-context-root", default=None)
    parser.add_argument("--codexmgr-db", "--database", dest="database_path", default=None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--mode", choices=("api", "static", "dev"), default="static")
    parser.add_argument("--build-frontend", action="store_true")
    parser.add_argument("--install-frontend-deps", action="store_true")
    parser.add_argument("--install-backend-deps", action="store_true")
    parser.add_argument("--open", dest="open_browser", action="store_true")
    parser.add_argument("--no-open", dest="open_browser", action="store_false")
    parser.set_defaults(open_browser=False)
    parser.add_argument("--frontend-port", type=int, default=5173)
    parser.add_argument("--python", default="")
    parser.add_argument("--npm", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true", help="emit JSON status lines")
    return parser


def command_plan(args: argparse.Namespace, settings: ManagerSettings, python_bin: str, npm_bin: str) -> dict[str, Any]:
    backend_command = [
        python_bin,
        str(RUN_CODEXMGR),
        "--host",
        settings.host,
        "--port",
        str(settings.port),
    ]
    if args.task_context_root:
        backend_command.extend(["--task-context-root", args.task_context_root])
    if args.database_path:
        backend_command.extend(["--database", args.database_path])
    if args.mode == "static":
        backend_command.append("--serve-frontend")
    if args.mode == "dev":
        backend_command.extend(["--dev-frontend-port", str(args.frontend_port)])

    frontend_command: list[str] = []
    if args.mode == "dev":
        frontend_command = [
            npm_bin,
            "run",
            "dev",
            "--",
            "--host",
            settings.host,
            "--port",
            str(args.frontend_port),
        ]

    return {
        "status": "planned",
        "mode": args.mode,
        "backend_command": backend_command,
        "frontend_command": frontend_command,
        "frontend_env": {"VITE_CODEXMGR_API": f"http://{settings.host}:{settings.port}"} if args.mode == "dev" else {},
        "would_build_frontend": bool(args.build_frontend),
        "would_install_frontend_deps": bool(args.install_frontend_deps),
        "would_install_backend_deps": bool(args.install_backend_deps),
        "would_open_browser": bool(args.open_browser),
        "host": settings.host,
        "port": settings.port,
        "frontend_port": int(args.frontend_port),
    }


def run_checked(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    completed = subprocess.run(command, cwd=str(cwd) if cwd else None, env=env, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"command failed with exit code {completed.returncode}: {command[0]}")


def check_backend_deps(python_bin: str, *, install: bool) -> None:
    probe = subprocess.run([python_bin, "-c", "import fastapi, uvicorn"], check=False, capture_output=True, text=True)
    if probe.returncode == 0:
        return
    if install:
        run_checked([python_bin, "-m", "pip", "install", "-e", str(BACKEND)])
        return
    raise RuntimeError(
        "backend dependencies missing; run "
        f"{python_bin} -m pip install -e {BACKEND}"
        " or restart with --install-backend-deps"
    )


def resolve_npm(npm_arg: str) -> str:
    if npm_arg:
        return npm_arg
    found = shutil.which("npm")
    return found or "npm"


def require_npm(npm_bin: str) -> None:
    try:
        completed = subprocess.run([npm_bin, "--version"], check=False, capture_output=True, text=True)
    except OSError as exc:
        raise RuntimeError("npm is required; install Node.js/npm or pass --npm <path>") from exc
    if completed.returncode != 0:
        raise RuntimeError("npm is required; install Node.js/npm or pass --npm <path>")


def frontend_install_command(npm_bin: str) -> list[str]:
    return [npm_bin, "ci"] if (FRONTEND / "package-lock.json").exists() else [npm_bin, "install"]


def frontend_install_recommendation() -> str:
    command = "npm ci" if (FRONTEND / "package-lock.json").exists() else "npm install"
    return f"cd codexmgr/frontend && {command}"


def ensure_frontend_deps(npm_bin: str, *, install: bool) -> None:
    node_modules = FRONTEND / "node_modules"
    if node_modules.exists():
        return
    if install:
        run_checked(frontend_install_command(npm_bin), cwd=FRONTEND)
        return
    raise RuntimeError(
        f"frontend dependencies missing; run {frontend_install_recommendation()} "
        "or restart with --install-frontend-deps"
    )


def maybe_build_frontend(args: argparse.Namespace, npm_bin: str) -> None:
    if not args.build_frontend:
        return
    require_npm(npm_bin)
    ensure_frontend_deps(npm_bin, install=args.install_frontend_deps)
    run_checked([npm_bin, "run", "build"], cwd=FRONTEND)


def wait_health(port: int, *, timeout_seconds: float = 20.0) -> bool:
    deadline = time.time() + timeout_seconds
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=1.5) as response:
                if response.status == 200:
                    return True
        except (OSError, TimeoutError, URLError):
            time.sleep(0.3)
    return False


def terminate_processes(processes: list[subprocess.Popen[Any]]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    deadline = time.time() + 5
    for process in processes:
        while process.poll() is None and time.time() < deadline:
            time.sleep(0.1)
        if process.poll() is None:
            process.kill()


def browser_target(args: argparse.Namespace, settings: ManagerSettings) -> tuple[str, str]:
    if args.mode == "api":
        return f"http://{settings.host}:{settings.port}/api/health", "api-health"
    port = args.frontend_port if args.mode == "dev" else settings.port
    return f"http://{settings.host}:{port}/", "manager-page"


def run_processes(plan: dict[str, Any], args: argparse.Namespace, settings: ManagerSettings) -> int:
    processes: list[subprocess.Popen[Any]] = []
    backend = subprocess.Popen(plan["backend_command"], cwd=str(REPO_ROOT))
    processes.append(backend)
    emit({"status": "backend_started", "pid": backend.pid})

    if args.mode == "dev":
        frontend_env = os.environ.copy()
        frontend_env.update(plan["frontend_env"])
        frontend = subprocess.Popen(plan["frontend_command"], cwd=str(FRONTEND), env=frontend_env)
        processes.append(frontend)
        emit({"status": "frontend_started", "pid": frontend.pid})

    if args.open_browser:
        if wait_health(settings.port):
            target, target_kind = browser_target(args, settings)
            webbrowser.open(target)
            emit({"status": "browser_opened", "opened": True, "target": target_kind})
        else:
            emit({"status": "browser_open_blocked", "reason": "healthcheck-timeout"})

    try:
        while True:
            for process in processes:
                code = process.poll()
                if code is not None:
                    terminate_processes([item for item in processes if item is not process])
                    return int(code)
            time.sleep(0.5)
    except KeyboardInterrupt:
        terminate_processes(processes)
        emit({"status": "stopped", "reason": "keyboard_interrupt"})
        return 130


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    python_bin = args.python or sys.executable
    npm_bin = resolve_npm(args.npm)
    try:
        settings = ManagerSettings.from_inputs(
            task_context_root=args.task_context_root,
            database_path=args.database_path,
            host=args.host,
            port=args.port,
        )
        plan = command_plan(args, settings, python_bin, npm_bin)
        if args.dry_run:
            emit(plan)
            return 0
        emit({key: plan[key] for key in ("status", "mode", "host", "port", "frontend_port")})
        check_backend_deps(python_bin, install=args.install_backend_deps)
        if args.mode == "dev" or (args.mode == "static" and args.build_frontend):
            require_npm(npm_bin)
        if args.mode == "static":
            maybe_build_frontend(args, npm_bin)
            if not (FRONTEND / "dist").exists():
                raise RuntimeError("frontend dist missing; rerun with --build-frontend or use --mode api/dev")
        if args.mode == "dev":
            ensure_frontend_deps(npm_bin, install=args.install_frontend_deps)
        return run_processes(plan, args, settings)
    except Exception as exc:  # noqa: BLE001 - launcher should emit bounded status.
        emit({"status": "FAIL", "error": str(exc)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
