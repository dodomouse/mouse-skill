"""Real validation command execution for Supervisor sessions."""

from __future__ import annotations

import hashlib
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any

from .models import utc_now_iso
from .paths import SupervisorPaths
from .evidence import EvidenceCollector


FORBIDDEN_VALIDATION_FRAGMENTS = (
    "git push",
    "git commit",
    "git reset",
    "git clean",
    "rm -rf",
    "curl | sh",
    "curl | bash",
    "wget | sh",
    "wget | bash",
    "powershell iex",
    "invoke-expression",
    "sudo",
    "del /s",
    "rmdir /s",
)


class VerificationRunner:
    def __init__(self, repo_root: Path, paths: SupervisorPaths, timeout_seconds: int = 60, evidence: EvidenceCollector | None = None):
        self.repo_root = repo_root.resolve()
        self.paths = paths
        self.timeout_seconds = timeout_seconds
        self.evidence = evidence

    def run_commands(self, commands: list[Any]) -> list[dict[str, Any]]:
        if not commands:
            result = {
                "command_id": "000-skipped",
                "cmd": "",
                "status": "skipped",
                "summary": "no validation command configured",
                "returncode": None,
                "checked_at": utc_now_iso(),
                "stdout_log": "",
                "stderr_log": "",
            }
            self._record(result)
            return [result]
        return [self.run_command(command, index) for index, command in enumerate(commands, start=1)]

    def run_command(self, command: Any, index: int) -> dict[str, Any]:
        checked_at = utc_now_iso()
        log_dir = self.paths.evidence_dir / "verification"
        log_dir.mkdir(parents=True, exist_ok=True)
        try:
            command_display, args = self._normalize_command(command)
        except Exception as exc:  # noqa: BLE001 - report unsupported specs as validation failures.
            command_display = str(command)
            command_id = f"{index:03d}-{hashlib.sha256(command_display.encode('utf-8')).hexdigest()[:10]}"
            stdout_path = log_dir / f"{command_id}.stdout.log"
            stderr_path = log_dir / f"{command_id}.stderr.log"
            stdout_path.write_text("", encoding="utf-8")
            stderr_path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            result = {
                "command_id": command_id,
                "cmd": command_display,
                "status": "fail",
                "summary": f"{type(exc).__name__}: {exc}",
                "returncode": None,
                "checked_at": checked_at,
                "stdout_log": str(stdout_path),
                "stderr_log": str(stderr_path),
            }
            self._record(result)
            return result
        command_id = f"{index:03d}-{hashlib.sha256(command_display.encode('utf-8')).hexdigest()[:10]}"
        stdout_path = log_dir / f"{command_id}.stdout.log"
        stderr_path = log_dir / f"{command_id}.stderr.log"
        lowered = command_display.lower()
        forbidden = next((fragment for fragment in FORBIDDEN_VALIDATION_FRAGMENTS if fragment in lowered), None)
        if forbidden:
            stdout_path.write_text("", encoding="utf-8")
            stderr_path.write_text(f"forbidden validation command fragment: {forbidden}\n", encoding="utf-8")
            result = {
                "command_id": command_id,
                "cmd": command_display,
                "status": "fail",
                "summary": f"forbidden validation command fragment: {forbidden}",
                "returncode": None,
                "checked_at": checked_at,
                "stdout_log": str(stdout_path),
                "stderr_log": str(stderr_path),
            }
            self._record(result)
            return result
        try:
            if not args:
                raise ValueError("empty validation command")
            completed = subprocess.run(
                args,
                cwd=self.repo_root,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
            stdout_path.write_text(completed.stdout, encoding="utf-8")
            stderr_path.write_text(completed.stderr, encoding="utf-8")
            result = {
                "command_id": command_id,
                "cmd": command_display,
                "status": "pass" if completed.returncode == 0 else "fail",
                "summary": f"returncode={completed.returncode}",
                "returncode": completed.returncode,
                "checked_at": checked_at,
                "stdout_log": str(stdout_path),
                "stderr_log": str(stderr_path),
            }
            self._record(result)
            return result
        except Exception as exc:  # noqa: BLE001 - report as validation failure.
            stdout_path.write_text("", encoding="utf-8")
            stderr_path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            result = {
                "command_id": command_id,
                "cmd": command_display,
                "status": "fail",
                "summary": f"{type(exc).__name__}: {exc}",
                "returncode": None,
                "checked_at": checked_at,
                "stdout_log": str(stdout_path),
                "stderr_log": str(stderr_path),
            }
            self._record(result)
            return result

    def _normalize_command(self, command: Any) -> tuple[str, list[str]]:
        if isinstance(command, dict):
            raw = command.get("cmd")
            if command.get("shell"):
                raise ValueError("validation command shell=true is not supported")
            return self._normalize_command(raw)
        if isinstance(command, (list, tuple)):
            args = [str(item) for item in command]
            return " ".join(shlex.quote(item) for item in args), args
        if isinstance(command, str):
            if os.name == "nt":
                raise ValueError("string validation commands are not supported on Windows; use list[str]")
            return command, shlex.split(command)
        raise ValueError(f"unsupported validation command spec: {type(command).__name__}")

    def _record(self, result: dict[str, Any]) -> None:
        if self.evidence is not None:
            self.evidence.record_validation_result(result)
