from __future__ import annotations

import os
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Union

from .results import ResultRecord, tail_text


Command = Union[list[str], str]


def is_windows() -> bool:
    return platform.system().lower().startswith("win")


def command_to_string(command: Command) -> str:
    if isinstance(command, str):
        return command
    return " ".join(str(part) for part in command)


def normalized_timeout(timeout_seconds: float | int | None) -> float | None:
    if timeout_seconds is None:
        return None
    timeout = float(timeout_seconds)
    return None if timeout <= 0 else timeout


def child_process_env(env: dict[str, str] | None = None) -> dict[str, str]:
    child_env = os.environ.copy() if env is None else env.copy()
    child_env["PYTHONIOENCODING"] = "utf-8:replace"
    child_env["PYTHONUTF8"] = "1"
    child_env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    return child_env


@dataclass(frozen=True)
class CommandExecution:
    command: str
    returncode: int
    stdout: str = ""
    stderr: str = ""
    timeout_seconds: float | None = None
    timed_out: bool = False
    os_error: str = ""

    @property
    def stdout_tail(self) -> str:
        return tail_text(self.stdout)

    @property
    def stderr_tail(self) -> str:
        return tail_text(self.stderr)

    def to_result(self, *, name: str, status: str) -> ResultRecord:
        return ResultRecord(
            name=name,
            command=self.command,
            status=status,
            returncode=self.returncode,
            stdout_tail=self.stdout_tail,
            stderr_tail=self.stderr_tail,
            timeout_seconds=self.timeout_seconds,
            errors=(self.os_error,) if self.os_error else (),
        )


def run_command(
    command: Command,
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout_seconds: float | int | None = None,
    display_command: str | None = None,
    shell_executable: str | None = None,
) -> CommandExecution:
    """Run a local command and return normalized execution data.

    This is a subprocess adapter for deterministic repository scripts. It does
    not retry, spawn agents, mutate policy, or interpret success by itself.
    """

    timeout = normalized_timeout(timeout_seconds)
    command_text = display_command or command_to_string(command)
    kwargs: dict[str, Any] = {
        "cwd": cwd,
        "env": child_process_env(env),
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "capture_output": True,
        "check": False,
        "timeout": timeout,
    }
    try:
        if isinstance(command, str):
            if shell_executable:
                completed = subprocess.run(command, shell=True, executable=shell_executable, **kwargs)
            else:
                completed = subprocess.run(command, shell=True, **kwargs)
        else:
            completed = subprocess.run(command, **kwargs)
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        timeout_label = timeout if timeout is not None else timeout_seconds
        reason = f"check timed out after {timeout_label:g} seconds" if timeout_label is not None else "check timed out"
        return CommandExecution(
            command=command_text,
            returncode=124,
            stdout=stdout,
            stderr="\n".join(part for part in (stderr, reason) if part),
            timeout_seconds=timeout,
            timed_out=True,
        )
    except OSError as exc:
        message = f"{type(exc).__name__}: {exc}"
        return CommandExecution(
            command=command_text,
            returncode=getattr(exc, "errno", 1) or 1,
            stdout="",
            stderr=message,
            timeout_seconds=timeout,
            os_error=message,
        )
    return CommandExecution(
        command=command_text,
        returncode=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
        timeout_seconds=timeout,
    )


def run_check_command(
    name: str,
    command: Command,
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout_seconds: float | int | None = None,
    display_command: str | None = None,
    shell_executable: str | None = None,
    success_status: str = "PASS",
) -> ResultRecord:
    execution = run_command(
        command,
        cwd=cwd,
        env=env,
        timeout_seconds=timeout_seconds,
        display_command=display_command,
        shell_executable=shell_executable,
    )
    if execution.timed_out:
        status = "TIMEOUT"
    elif execution.os_error:
        status = "FAIL"
    else:
        status = success_status if execution.returncode == 0 else "FAIL"
    return execution.to_result(name=name, status=status)
