#!/usr/bin/env python3
"""Small cross-platform process-tree containment primitive.

POSIX commands run in a new session and are always terminated by process group
before their result is returned.  Windows commands are started by a trusted
stdin-handshake wrapper.  The wrapper is assigned to a kill-on-close Job Object
before it receives the target specification, so the target and every inheriting
descendant are contained without the usual Popen/AssignProcessToJobObject race.
"""

from __future__ import annotations

import ctypes
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence


_MAX_HANDSHAKE_BYTES = 2 * 1024 * 1024
_WINDOWS_WRAPPER_CODE = r"""
import json
import subprocess
import sys

limit = 2 * 1024 * 1024
raw = sys.stdin.buffer.read(limit + 1)
if not raw or len(raw) > limit:
    raise SystemExit(125)
spec = json.loads(raw.decode("utf-8"))
if not isinstance(spec, dict) or set(spec) != {"argv", "cwd", "env"}:
    raise SystemExit(125)
argv = spec["argv"]
cwd = spec["cwd"]
environment = spec["env"]
if (
    not isinstance(argv, list)
    or not argv
    or any(not isinstance(item, str) or not item for item in argv)
    or (cwd is not None and (not isinstance(cwd, str) or not cwd))
    or not isinstance(environment, dict)
    or any(
        not isinstance(key, str)
        or not key
        or not isinstance(value, str)
        for key, value in environment.items()
    )
):
    raise SystemExit(125)
child = subprocess.Popen(
    argv,
    cwd=cwd,
    env=environment,
    stdin=subprocess.DEVNULL,
    stdout=None,
    stderr=None,
    shell=False,
    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
)
raise SystemExit(child.wait())
"""


def _normalized_command(args: Sequence[str]) -> list[str]:
    command = [str(item) for item in args]
    if not command or any(not item for item in command):
        raise ValueError("contained command must be a non-empty argv array")
    return command


def _normalized_environment(env: Mapping[str, str] | None) -> dict[str, str]:
    source = os.environ if env is None else env
    environment = {str(key): str(value) for key, value in source.items()}
    if any(not key for key in environment):
        raise ValueError("contained command environment contains an empty key")
    return environment


if os.name == "nt":
    from ctypes import wintypes

    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
    _JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION_CLASS = 1
    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class _JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", ctypes.c_longlong),
            ("TotalKernelTime", ctypes.c_longlong),
            ("ThisPeriodTotalUserTime", ctypes.c_longlong),
            ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _KERNEL32.CreateJobObjectW.restype = wintypes.HANDLE
    _KERNEL32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _KERNEL32.SetInformationJobObject.restype = wintypes.BOOL
    _KERNEL32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _KERNEL32.AssignProcessToJobObject.restype = wintypes.BOOL
    _KERNEL32.IsProcessInJob.argtypes = [
        wintypes.HANDLE,
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.BOOL),
    ]
    _KERNEL32.IsProcessInJob.restype = wintypes.BOOL
    _KERNEL32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _KERNEL32.QueryInformationJobObject.restype = wintypes.BOOL
    _KERNEL32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _KERNEL32.TerminateJobObject.restype = wintypes.BOOL
    _KERNEL32.CloseHandle.argtypes = [wintypes.HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL


class _WindowsJob:
    def __init__(self) -> None:
        if os.name != "nt":
            raise RuntimeError("Windows Job Objects are unavailable on this host")
        handle = _KERNEL32.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle: int | None = int(handle)
        limits = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _KERNEL32.SetInformationJobObject(
            wintypes.HANDLE(self._handle),
            _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        ):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close(terminate=False)
            raise error

    def assign(self, process: subprocess.Popen[bytes]) -> None:
        if self._handle is None:
            raise RuntimeError("Windows Job Object is already closed")
        process_handle = getattr(process, "_handle", None)
        if process_handle is None or not _KERNEL32.AssignProcessToJobObject(
            wintypes.HANDLE(self._handle), wintypes.HANDLE(int(process_handle))
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        assigned = wintypes.BOOL()
        if not _KERNEL32.IsProcessInJob(
            wintypes.HANDLE(int(process_handle)),
            wintypes.HANDLE(self._handle),
            ctypes.byref(assigned),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if not assigned.value:
            raise RuntimeError("Windows containment wrapper was not assigned to its Job Object")

    def _wait_empty(self, handle: int, timeout_seconds: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout_seconds
        while True:
            accounting = _JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
            if not _KERNEL32.QueryInformationJobObject(
                wintypes.HANDLE(handle),
                _JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION_CLASS,
                ctypes.byref(accounting),
                ctypes.sizeof(accounting),
                None,
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            if accounting.ActiveProcesses == 0:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)

    def close(self, *, terminate: bool = True) -> None:
        handle = self._handle
        if handle is None:
            return
        operation_error: BaseException | None = None
        empty = not terminate
        try:
            if terminate and not _KERNEL32.TerminateJobObject(
                wintypes.HANDLE(handle), 1
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            if terminate:
                empty = self._wait_empty(handle)
        except BaseException as exc:
            operation_error = exc
        finally:
            self._handle = None
            if not _KERNEL32.CloseHandle(wintypes.HANDLE(handle)):
                close_error = ctypes.WinError(ctypes.get_last_error())
                if operation_error is None:
                    operation_error = close_error
        if operation_error is not None:
            raise operation_error
        if terminate and not empty:
            raise RuntimeError("Windows containment Job Object did not become empty")


class ContainedProcess:
    """Popen-compatible foreground handle with an explicit tree boundary."""

    def __init__(
        self,
        process: subprocess.Popen[bytes],
        *,
        windows_job: _WindowsJob | None = None,
    ) -> None:
        self._process = process
        self._windows_job = windows_job
        self._tree_closed = False

    @property
    def pid(self) -> int:
        return self._process.pid

    @property
    def returncode(self) -> int | None:
        return self._process.returncode

    @property
    def stdout(self) -> Any:
        return self._process.stdout

    @property
    def stderr(self) -> Any:
        return self._process.stderr

    def poll(self) -> int | None:
        return self._process.poll()

    def wait(self, timeout: float | None = None) -> int:
        return self._process.wait(timeout=timeout)

    def terminate_tree(self) -> None:
        if self._tree_closed:
            return
        self._tree_closed = True
        if self._windows_job is not None:
            self._windows_job.close(terminate=True)
            self._windows_job = None
            return
        try:
            os.killpg(self.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if self._process.poll() is None:
            self._process.kill()

    def kill(self) -> None:
        self.terminate_tree()


def _windows_wrapper_environment() -> dict[str, str]:
    environment: dict[str, str] = {"PYTHONUTF8": "1"}
    for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        if os.environ.get(key):
            environment[key] = str(os.environ[key])
    if not (environment.get("SYSTEMROOT") or environment.get("WINDIR")):
        raise RuntimeError("cannot derive Windows system root for process containment")
    return environment


def _spawn_windows(
    command: list[str],
    *,
    cwd: str | None,
    env: dict[str, str],
    stdout: Any,
    stderr: Any,
) -> ContainedProcess:
    interpreter = Path(sys.executable).resolve(strict=True)
    if not interpreter.is_file():
        raise RuntimeError("trusted Python wrapper interpreter is not a regular file")
    payload = json.dumps(
        {"argv": command, "cwd": cwd, "env": env},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    if not payload or len(payload) > _MAX_HANDSHAKE_BYTES:
        raise ValueError("contained Windows process handshake exceeds its fixed bound")
    job = _WindowsJob()
    process: subprocess.Popen[bytes] | None = None
    try:
        process = subprocess.Popen(
            [str(interpreter), "-I", "-S", "-B", "-c", _WINDOWS_WRAPPER_CODE],
            cwd=None,
            env=_windows_wrapper_environment(),
            stdin=subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            text=False,
            shell=False,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        job.assign(process)
        if process.poll() is not None:
            raise RuntimeError("Windows containment wrapper exited before target admission")
        if process.stdin is None:
            raise RuntimeError("Windows containment wrapper handshake pipe is unavailable")
        process.stdin.write(payload)
        process.stdin.close()
        process.stdin = None
        return ContainedProcess(process, windows_job=job)
    except BaseException:
        try:
            job.close(terminate=True)
        finally:
            if process is not None:
                try:
                    process.wait(timeout=1.0)
                except (OSError, subprocess.TimeoutExpired):
                    process.kill()
        raise


def spawn_contained(
    args: Sequence[str],
    *,
    cwd: Path | str | None,
    env: Mapping[str, str] | None,
    stdout: Any,
    stderr: Any,
) -> ContainedProcess:
    """Start an argv-only command inside a boundary that survives leader exit."""

    command = _normalized_command(args)
    environment = _normalized_environment(env)
    normalized_cwd = str(Path(cwd).resolve(strict=False)) if cwd is not None else None
    if os.name == "nt":
        return _spawn_windows(
            command,
            cwd=normalized_cwd,
            env=environment,
            stdout=stdout,
            stderr=stderr,
        )
    process = subprocess.Popen(
        command,
        cwd=normalized_cwd,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=stdout,
        stderr=stderr,
        text=False,
        shell=False,
        start_new_session=True,
    )
    return ContainedProcess(process)
