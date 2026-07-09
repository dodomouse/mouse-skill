#!/usr/bin/env python3
"""Gracefully stop local Codex Manager processes without touching SQLite."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
CODEXMGR_PORT_FALLBACK = 8766


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    ppid: int
    command: str


@dataclass(frozen=True)
class Target:
    pid: int
    ppid: int
    kind: str
    port: int
    command: str


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gracefully stop local-only codexmgr")
    parser.add_argument("--port", type=int, default=CODEXMGR_PORT_FALLBACK, help="codexmgr backend port to stop")
    parser.add_argument("--all", action="store_true", help="stop all detected codexmgr backend/launcher processes")
    parser.add_argument("--pid", type=int, action="append", default=[], help="specific codexmgr PID to stop")
    parser.add_argument("--timeout", type=float, default=10.0, help="seconds to wait after graceful terminate")
    parser.add_argument("--dry-run", action="store_true", help="show matched processes without stopping them")
    parser.add_argument("--json", action="store_true", help="emit JSON output")
    return parser


def redact_command(command: str) -> str:
    redacted = re.sub(r"(?i)(token=)[^\s&]+", r"\1<redacted>", command)
    redacted = re.sub(r"(?i)(--token\s+)\S+", r"\1<redacted>", redacted)
    return redacted


def tokenize(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def extract_port(command: str, *, default: int = CODEXMGR_PORT_FALLBACK) -> int:
    parts = tokenize(command)
    for index, part in enumerate(parts):
        if part == "--port" and index + 1 < len(parts):
            try:
                return int(parts[index + 1])
            except ValueError:
                return default
        if part.startswith("--port="):
            try:
                return int(part.split("=", 1)[1])
            except ValueError:
                return default
    return default


def classify(command: str) -> str:
    normalized = command.replace("\\", "/")
    if "--help" in tokenize(command) or "-h" in tokenize(command):
        return ""
    if "stop_codexmgr.py" in normalized:
        return ""
    if "codexmgr/scripts/run_codexmgr.py" in normalized or normalized.endswith("run_codexmgr.py"):
        return "backend"
    if "codexmgr/scripts/start_codexmgr.py" in normalized or normalized.endswith("start_codexmgr.py"):
        return "launcher"
    return ""


def resolve_windows_powershell() -> str | None:
    for name in ("pwsh", "powershell", "powershell.exe"):
        resolved = shutil.which(name)
        if resolved:
            return resolved
    return None


def collect_posix_processes() -> list[ProcessInfo]:
    completed = subprocess.run(
        ["ps", "-axo", "pid=,ppid=,command="],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError("failed to inspect local process table with ps")
    processes: list[ProcessInfo] = []
    for line in completed.stdout.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
        except ValueError:
            continue
        processes.append(ProcessInfo(pid=pid, ppid=ppid, command=parts[2]))
    return processes


def collect_windows_processes() -> list[ProcessInfo]:
    powershell = resolve_windows_powershell()
    if powershell is None:
        return []
    command = (
        "Get-CimInstance Win32_Process | "
        "Where-Object { $_.CommandLine -like '*codexmgr*' } | "
        "Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    completed = subprocess.run(
        [powershell, "-NoProfile", "-Command", command],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0 or not completed.stdout.strip():
        return []
    raw = json.loads(completed.stdout)
    rows = raw if isinstance(raw, list) else [raw]
    processes: list[ProcessInfo] = []
    for row in rows:
        try:
            processes.append(
                ProcessInfo(
                    pid=int(row["ProcessId"]),
                    ppid=int(row.get("ParentProcessId") or 0),
                    command=str(row.get("CommandLine") or ""),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return processes


def collect_processes() -> list[ProcessInfo]:
    if os.name == "nt":
        return collect_windows_processes()
    return collect_posix_processes()


def rejected_explicit_pids(processes: list[ProcessInfo], existing: list[Target], *, pids: list[int]) -> list[dict[str, Any]]:
    existing_pids = {target.pid for target in existing}
    process_by_pid = {process.pid: process for process in processes}
    rejected: list[dict[str, Any]] = []
    for pid in sorted(set(pids)):
        if pid in existing_pids:
            continue
        if pid == os.getpid():
            rejected.append({"pid": pid, "reason": "refusing-to-stop-current-process"})
            continue
        if not pid_alive(pid):
            rejected.append({"pid": pid, "reason": "pid-not-running"})
            continue
        process = process_by_pid.get(pid)
        if process is None:
            rejected.append({"pid": pid, "reason": "pid-not-visible-in-codexmgr-process-scan"})
            continue
        if not classify(process.command):
            rejected.append({"pid": pid, "reason": "pid-is-not-classified-codexmgr"})
            continue
        rejected.append({"pid": pid, "reason": "pid-not-matched"})
    return rejected


def detect_targets(processes: list[ProcessInfo], *, port: int, all_ports: bool, pids: list[int]) -> list[Target]:
    requested_pids = set(pids)
    current_pid = os.getpid()
    targets: list[Target] = []
    for process in processes:
        if process.pid == current_pid:
            continue
        kind = classify(process.command)
        if not kind:
            continue
        process_port = extract_port(process.command)
        if requested_pids:
            if process.pid not in requested_pids:
                continue
        elif not all_ports and process_port != port:
            continue
        targets.append(
            Target(
                pid=process.pid,
                ppid=process.ppid,
                kind=kind,
                port=process_port,
                command=redact_command(process.command),
            )
        )
    return sorted(targets, key=lambda item: (0 if item.kind == "backend" else 1, item.pid))


def windows_pid_alive(pid: int) -> bool:
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return False

    process_query_limited_information = 0x1000
    still_active = 259
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(process_query_limited_information, False, int(pid))
    if not handle:
        return False
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return int(exit_code.value) == still_active
    finally:
        kernel32.CloseHandle(handle)


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return windows_pid_alive(pid)
    try:
        os.kill(pid, 0)
        completed = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False)
        state = (completed.stdout or "").strip()
        if completed.returncode != 0 or not state:
            return False
        return not state.startswith("Z")
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def terminate(pid: int) -> None:
    if os.name == "nt":
        try:
            os.kill(pid, signal.SIGTERM)
            return
        except (OSError, ValueError):
            pass
        subprocess.run(["taskkill", "/PID", str(pid), "/T"], check=False, capture_output=True, text=True)
        return
    os.kill(pid, signal.SIGTERM)


def stop_targets(targets: list[Target], *, timeout: float, dry_run: bool) -> dict[str, Any]:
    if dry_run:
        return {
            "status": "planned",
            "matched_count": len(targets),
            "matched_processes": [target_to_json(target) for target in targets],
            "sqlite_touched": False,
            "database_mutation": False,
            "force_kill_used": False,
        }
    signalled: list[int] = []
    signal_errors: list[dict[str, Any]] = []
    for target in targets:
        try:
            if pid_alive(target.pid):
                terminate(target.pid)
                signalled.append(target.pid)
        except Exception as exc:  # noqa: BLE001 - bounded CLI output.
            signal_errors.append({"pid": target.pid, "error": str(exc)})

    deadline = time.time() + max(0.1, timeout)
    while time.time() < deadline:
        still_running = [target.pid for target in targets if pid_alive(target.pid)]
        if not still_running:
            break
        time.sleep(0.2)

    still_running = [target.pid for target in targets if pid_alive(target.pid)]
    status = "ok" if not still_running and not signal_errors else "blocked"
    return {
        "status": status,
        "matched_count": len(targets),
        "matched_processes": [target_to_json(target) for target in targets],
        "signalled_pids": signalled,
        "still_running_pids": still_running,
        "signal_errors": signal_errors,
        "sqlite_touched": False,
        "database_mutation": False,
        "force_kill_used": False,
        "reason": "graceful-terminate" if status == "ok" else "graceful-terminate-timeout-or-error",
    }


def target_to_json(target: Target) -> dict[str, Any]:
    return {
        "pid": target.pid,
        "ppid": target.ppid,
        "kind": target.kind,
        "port": target.port,
        "command": target.command,
    }


def emit(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return
    status = payload.get("status")
    print(f"codexmgr stop status: {status}")
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        processes = collect_processes()
        targets = detect_targets(processes, port=args.port, all_ports=args.all, pids=args.pid)
        if args.pid:
            rejected_pids = rejected_explicit_pids(processes, targets, pids=args.pid)
            if rejected_pids:
                payload = {
                    "status": "blocked",
                    "reason": "explicit --pid may only target classified codexmgr backend/launcher processes",
                    "rejected_pids": rejected_pids,
                    "matched_count": len(targets),
                    "matched_processes": [target_to_json(target) for target in targets],
                    "explicit_pid_policy": "classified-codexmgr-only",
                    "sqlite_touched": False,
                    "database_mutation": False,
                    "force_kill_used": False,
                }
                emit(payload, as_json=args.json)
                return 2
        if not targets:
            payload = {
                "status": "not_found",
                "port": args.port,
                "matched_count": 0,
                "explicit_pid_policy": "classified-codexmgr-only",
                "sqlite_touched": False,
                "database_mutation": False,
                "force_kill_used": False,
            }
            emit(payload, as_json=args.json)
            return 0
        payload = stop_targets(targets, timeout=args.timeout, dry_run=args.dry_run)
        payload["port"] = args.port
        payload["explicit_pid_policy"] = "classified-codexmgr-only"
        payload["windows_ctrl_break_event_used"] = False
        emit(payload, as_json=args.json)
        return 0 if payload["status"] in {"ok", "planned"} else 2
    except Exception as exc:  # noqa: BLE001
        payload = {
            "status": "FAIL",
            "error": str(exc),
            "sqlite_touched": False,
            "database_mutation": False,
            "force_kill_used": False,
        }
        emit(payload, as_json=args.json)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
