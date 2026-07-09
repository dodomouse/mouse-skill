#!/usr/bin/env python3
"""Run the codexmgr frontend build only when local prerequisites are ready or requested."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "codexmgr" / "frontend"
RUN_ENV = "CODEXMGR_RUN_FRONTEND_BUILD"
REQUIRE_ENV = "CODEXMGR_REQUIRE_FRONTEND_BUILD"
TIMEOUT_SECONDS = float(os.environ.get("CODEXMGR_FRONTEND_BUILD_TIMEOUT_SECONDS", "300"))
MANUAL_COMMAND = "cd codexmgr/frontend && npm ci && npm run build"
TAIL_LIMIT = 2000


def env_enabled(name: str) -> bool:
    return os.environ.get(name) == "1"


def status(kind: str, message: str) -> None:
    print(f"STATUS={kind} codexmgr frontend build selftest: {message}", flush=True)


def skip_or_fail(message: str, *, required: bool) -> int:
    detail = f"{message}; run manually with: {MANUAL_COMMAND}"
    if required:
        status("FAIL", detail)
        return 1
    status("SKIP", detail)
    return 0


def emit_command_details(command: list[str], stdout: str, stderr: str) -> None:
    print(f"command: {shlex.join(command)}", flush=True)
    if stdout.strip():
        print("stdout_tail:", flush=True)
        print(stdout[-TAIL_LIMIT:], flush=True)
    if stderr.strip():
        print("stderr_tail:", flush=True)
        print(stderr[-TAIL_LIMIT:], flush=True)


def run_command(command: list[str]) -> tuple[int, str, str, str]:
    env = os.environ.copy()
    env.setdefault("npm_config_audit", "false")
    env.setdefault("npm_config_fund", "false")
    env.setdefault("npm_config_progress", "false")
    try:
        completed = subprocess.run(
            command,
            cwd=FRONTEND_DIR,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        return 1, stdout, stderr, f"{shlex.join(command)} timed out after {TIMEOUT_SECONDS:g}s"
    except FileNotFoundError as exc:
        return 127, "", "", f"command unavailable: {exc.filename}"
    if completed.returncode != 0:
        return completed.returncode or 1, completed.stdout, completed.stderr, (
            f"{shlex.join(command)} exited with {completed.returncode}"
        )
    return 0, completed.stdout, completed.stderr, ""


def run_or_fail(command: list[str]) -> bool:
    code, stdout, stderr, message = run_command(command)
    if code == 0:
        return True
    status("FAIL", message)
    emit_command_details(command, stdout, stderr)
    return False


def has_lockfile() -> bool:
    return (FRONTEND_DIR / "package-lock.json").exists() or (FRONTEND_DIR / "npm-shrinkwrap.json").exists()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the optional codexmgr frontend build selftest")
    parser.add_argument(
        "--run",
        action="store_true",
        help="Run npm ci when a lockfile is present, then run npm run build. Missing node/npm may SKIP.",
    )
    parser.add_argument(
        "--require",
        action="store_true",
        help="Require node/npm, lockfile, npm ci, and npm run build to succeed.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    required = args.require or env_enabled(REQUIRE_ENV)
    run_requested = required or args.run or env_enabled(RUN_ENV)

    if not (FRONTEND_DIR / "package.json").exists():
        status("FAIL", f"missing package.json at {FRONTEND_DIR}")
        return 1

    node = shutil.which("node")
    npm = shutil.which("npm")
    missing = [name for name, path in (("node", node), ("npm", npm)) if not path]
    if missing:
        return skip_or_fail(f"missing {'/'.join(missing)}", required=required)

    assert npm is not None
    node_modules = FRONTEND_DIR / "node_modules"

    if run_requested:
        if not has_lockfile():
            if required:
                status("FAIL", f"missing npm lockfile; run manually with: {MANUAL_COMMAND}")
                return 1
            if not node_modules.exists():
                return skip_or_fail("missing npm lockfile and node_modules is not available", required=required)
        elif not run_or_fail([npm, "ci"]):
            return 1
    elif not node_modules.exists():
        return skip_or_fail("node_modules is missing and npm ci is not run by default", required=required)

    if not run_or_fail([npm, "run", "build"]):
        return 1

    install_note = " after npm ci" if run_requested and has_lockfile() else " using existing node_modules"
    status("PASS", f"npm run build completed{install_note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
