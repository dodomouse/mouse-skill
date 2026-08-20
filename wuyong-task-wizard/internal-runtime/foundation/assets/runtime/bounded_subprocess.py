"""Cross-platform bounded subprocess capture with process-tree cleanup."""

from __future__ import annotations

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import hashlib
import math
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
from typing import Mapping, Sequence


READ_CHUNK_BYTES = 64 * 1024


class BoundedSubprocessError(RuntimeError):
    """The bounded runner could not safely finish command collection."""


@dataclass(frozen=True)
class BoundedProcessResult:
    returncode: int
    output: bytes
    timed_out: bool
    truncated: bool


@dataclass(frozen=True)
class BoundedProcessStreamsResult:
    """Separately bounded stdout/stderr evidence for an owned process tree."""

    returncode: int
    stdout: bytes
    stderr: bytes
    stdout_bytes: int
    stderr_bytes: int
    stdout_sha256: str
    stderr_sha256: str
    stdout_truncated: bool
    stderr_truncated: bool
    timed_out: bool
    termination_reason: str


class _WindowsJob:
    """Kill-on-close Job Object that retains descendants after leader exit."""

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class BasicLimitInformation(ctypes.Structure):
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

        class IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class ExtendedLimitInformation(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimitInformation),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = [
            wintypes.HANDLE,
            wintypes.HANDLE,
        ]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise BoundedSubprocessError(
                f"CreateJobObjectW failed: {ctypes.get_last_error()}"
            )
        information = ExtendedLimitInformation()
        information.BasicLimitInformation.LimitFlags = 0x00002000
        if not kernel32.SetInformationJobObject(
            handle,
            9,
            ctypes.byref(information),
            ctypes.sizeof(information),
        ):
            error = ctypes.get_last_error()
            kernel32.CloseHandle(handle)
            raise BoundedSubprocessError(
                f"SetInformationJobObject failed: {error}"
            )
        if not kernel32.AssignProcessToJobObject(
            handle,
            wintypes.HANDLE(process._handle),  # type: ignore[attr-defined]
        ):
            error = ctypes.get_last_error()
            kernel32.CloseHandle(handle)
            raise BoundedSubprocessError(
                f"AssignProcessToJobObject failed: {error}"
            )
        self._kernel32 = kernel32
        self._handle = handle

    def close(self) -> None:
        if self._handle:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


def _resume_windows_process(process: subprocess.Popen[bytes]) -> None:
    """Resume a process only after its kill-on-close Job is attached."""

    ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    ntdll.NtResumeProcess.restype = ctypes.c_long
    status = ntdll.NtResumeProcess(
        wintypes.HANDLE(process._handle),  # type: ignore[attr-defined]
    )
    if status < 0:
        raise BoundedSubprocessError(
            f"NtResumeProcess failed with NTSTATUS 0x{status & 0xFFFFFFFF:08x}"
        )


def _terminate_process_tree(
    process: subprocess.Popen[bytes],
    windows_job: _WindowsJob | None,
) -> None:
    if os.name == "nt":
        if windows_job is not None:
            windows_job.close()
            return
        try:
            completed = subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=10,
            )
            taskkill_failed = completed.returncode != 0
        except (OSError, subprocess.TimeoutExpired):
            taskkill_failed = True
        if taskkill_failed and process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            process.kill()


class _BoundedStreamCapture:
    """Drain one byte stream while retaining only its configured prefix."""

    def __init__(self, limit: int, stop_event: threading.Event) -> None:
        self.limit = limit
        self.stop_event = stop_event
        self.retained = bytearray()
        self.digest = hashlib.sha256()
        self.total = 0
        self.error: BaseException | None = None

    def drain(self, stream: object) -> None:
        try:
            while True:
                reader = getattr(stream, "read1", None)
                chunk = (
                    reader(READ_CHUNK_BYTES)
                    if callable(reader)
                    else stream.read(READ_CHUNK_BYTES)  # type: ignore[attr-defined]
                )
                if not chunk:
                    return
                self.digest.update(chunk)
                self.total += len(chunk)
                remaining = self.limit - len(self.retained)
                if remaining > 0:
                    self.retained.extend(chunk[:remaining])
                if self.total > self.limit:
                    self.stop_event.set()
        except BaseException as exc:  # surfaced on the owner thread
            self.error = exc
            self.stop_event.set()
        finally:
            try:
                stream.close()  # type: ignore[attr-defined]
            except OSError:
                pass

    @property
    def truncated(self) -> bool:
        return self.total > self.limit


def run_bounded_streams(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout_seconds: float,
    max_stdout_bytes: int,
    max_stderr_bytes: int,
) -> BoundedProcessStreamsResult:
    """Run argv with separate hard capture limits and owned-tree cleanup.

    Crossing either limit terminates the process tree immediately. Closing the
    Windows Job (or the owned POSIX process group) also removes descendants
    that remain in that boundary when the leader exits normally.  The Windows
    Job guarantee is stronger; a POSIX descendant that deliberately creates a
    new session is outside this Windows-first contract.
    """

    if not argv or any(not isinstance(item, str) or not item for item in argv):
        raise BoundedSubprocessError("argv must contain non-empty strings")
    for name, value in (
        ("max_stdout_bytes", max_stdout_bytes),
        ("max_stderr_bytes", max_stderr_bytes),
    ):
        if type(value) is not int or value <= 0:
            raise BoundedSubprocessError(f"{name} must be positive")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        raise BoundedSubprocessError("timeout_seconds must be a finite positive number")

    popen_options: dict[str, object] = {
        "cwd": cwd,
        "env": dict(env),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "shell": False,
    }
    if os.name == "nt":
        popen_options["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP
            | getattr(subprocess, "CREATE_SUSPENDED", 0x00000004)
        )
    else:
        popen_options["start_new_session"] = True

    process = subprocess.Popen(list(argv), **popen_options)
    windows_job: _WindowsJob | None = None
    try:
        if os.name == "nt":
            windows_job = _WindowsJob(process)
            _resume_windows_process(process)
        if process.stdout is None or process.stderr is None:
            raise BoundedSubprocessError("subprocess output pipes are unavailable")

        stop_event = threading.Event()
        stdout_capture = _BoundedStreamCapture(max_stdout_bytes, stop_event)
        stderr_capture = _BoundedStreamCapture(max_stderr_bytes, stop_event)
        stdout_reader = threading.Thread(
            target=stdout_capture.drain,
            args=(process.stdout,),
            name=f"wuyong-bounded-stdout-{process.pid}",
            daemon=True,
        )
        stderr_reader = threading.Thread(
            target=stderr_capture.drain,
            args=(process.stderr,),
            name=f"wuyong-bounded-stderr-{process.pid}",
            daemon=True,
        )
        stdout_reader.start()
        stderr_reader.start()

        deadline = time.monotonic() + float(timeout_seconds)
        timed_out = False
        termination_reason = "completed"
        while True:
            if stop_event.is_set():
                if stdout_capture.error is not None or stderr_capture.error is not None:
                    termination_reason = "capture_error"
                elif stdout_capture.truncated and stderr_capture.truncated:
                    termination_reason = "stdout_stderr_limit"
                elif stdout_capture.truncated:
                    termination_reason = "stdout_limit"
                else:
                    termination_reason = "stderr_limit"
                _terminate_process_tree(process, windows_job)
                break
            if process.poll() is not None:
                # Always close the owned tree even after a successful leader
                # exit. Descendants must not outlive the public CLI boundary.
                _terminate_process_tree(process, windows_job)
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                termination_reason = "timeout"
                _terminate_process_tree(process, windows_job)
                break
            stop_event.wait(timeout=min(0.02, remaining))

        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired as exc:
            _terminate_process_tree(process, windows_job)
            raise BoundedSubprocessError("process tree did not terminate") from exc
        stdout_reader.join(timeout=10)
        stderr_reader.join(timeout=10)
        if stdout_reader.is_alive() or stderr_reader.is_alive():
            raise BoundedSubprocessError("process output readers did not terminate")
        if stdout_capture.error is not None or stderr_capture.error is not None:
            error = stdout_capture.error or stderr_capture.error
            raise BoundedSubprocessError(f"process output capture failed: {error}")
        if termination_reason == "completed":
            if stdout_capture.truncated and stderr_capture.truncated:
                termination_reason = "stdout_stderr_limit"
            elif stdout_capture.truncated:
                termination_reason = "stdout_limit"
            elif stderr_capture.truncated:
                termination_reason = "stderr_limit"
        returncode = process.returncode
        if type(returncode) is not int:
            raise BoundedSubprocessError("subprocess returned no integer returncode")
        return BoundedProcessStreamsResult(
            returncode=returncode,
            stdout=bytes(stdout_capture.retained),
            stderr=bytes(stderr_capture.retained),
            stdout_bytes=stdout_capture.total,
            stderr_bytes=stderr_capture.total,
            stdout_sha256=stdout_capture.digest.hexdigest(),
            stderr_sha256=stderr_capture.digest.hexdigest(),
            stdout_truncated=stdout_capture.truncated,
            stderr_truncated=stderr_capture.truncated,
            timed_out=timed_out,
            termination_reason=termination_reason,
        )
    except BaseException:
        _terminate_process_tree(process, windows_job)
        try:
            process.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass
        raise
    finally:
        if windows_job is not None:
            windows_job.close()


def run_bounded(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout_seconds: float,
    max_output_bytes: int,
) -> BoundedProcessResult:
    """Run argv while retaining at most max_output_bytes in memory."""

    if type(max_output_bytes) is not int or max_output_bytes <= 0:
        raise BoundedSubprocessError("max_output_bytes must be positive")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        raise BoundedSubprocessError(
            "timeout_seconds must be a finite positive number"
        )
    popen_options: dict[str, object] = {
        "cwd": cwd,
        "env": dict(env),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        popen_options["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP
            | getattr(subprocess, "CREATE_SUSPENDED", 0x00000004)
        )
    else:
        popen_options["start_new_session"] = True
    process = subprocess.Popen(list(argv), **popen_options)
    windows_job: _WindowsJob | None = None
    if os.name == "nt":
        try:
            windows_job = _WindowsJob(process)
            _resume_windows_process(process)
        except BaseException:
            if windows_job is not None:
                windows_job.close()
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
            raise
    if process.stdout is None:
        process.kill()
        raise BoundedSubprocessError("subprocess stdout pipe is unavailable")

    retained = bytearray()
    truncated = threading.Event()
    reader_errors: list[BaseException] = []

    def drain() -> None:
        try:
            while True:
                chunk = process.stdout.read(READ_CHUNK_BYTES)
                if not chunk:
                    return
                remaining = max_output_bytes - len(retained)
                if remaining > 0:
                    retained.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    truncated.set()
        except BaseException as exc:  # surfaced in the trusted host thread
            reader_errors.append(exc)

    reader = threading.Thread(
        target=drain,
        name=f"wuyong-bounded-output-{process.pid}",
        daemon=True,
    )
    reader.start()
    timed_out = False
    try:
        deadline = time.monotonic() + timeout_seconds
        while True:
            leader_finished = process.poll() is not None
            pipe_finished = not reader.is_alive()
            if leader_finished and pipe_finished:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                _terminate_process_tree(process, windows_job)
                break
            time.sleep(min(0.02, remaining))
        if timed_out:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired as exc:
                process.kill()
                raise BoundedSubprocessError(
                    "timed-out process tree did not terminate"
                ) from exc
        elif process.returncode is None:
            process.wait(timeout=max(0.1, deadline - time.monotonic()))
    finally:
        if windows_job is not None:
            windows_job.close()
        # A timed-out process tree must share the command deadline instead of
        # adding an unconditional pipe-reader wait. A descendant may inherit
        # stdout even after the leader exits, so allow only a bounded graceful
        # drain. Do not call BufferedReader.close() from this thread while the
        # reader owns its lock: on Windows that close can itself block until an
        # inherited pipe handle disappears. The daemon reader will observe EOF
        # after Job cleanup; if it does not do so within this budget, the caller
        # fails closed below without extending the timeout contract.
        reader_join_timeout = (
            min(1.0, max(0.1, timeout_seconds)) if timed_out else 10
        )
        reader.join(timeout=reader_join_timeout)
    if reader.is_alive():
        raise BoundedSubprocessError("output reader did not terminate")
    # The reader has observed EOF and released the BufferedReader lock. Close
    # the parent handle now so repeated Managed verification cannot accumulate
    # process pipe handles in the long-lived host.
    if process.stdout is not None:
        try:
            process.stdout.close()
        except OSError as exc:
            raise BoundedSubprocessError("failed to close subprocess output") from exc
    if reader_errors:
        raise BoundedSubprocessError(
            f"output reader failed: {reader_errors[0]}"
        )
    returncode = process.returncode
    if type(returncode) is not int:
        raise BoundedSubprocessError("subprocess returned no integer returncode")
    return BoundedProcessResult(
        returncode=returncode,
        output=bytes(retained),
        timed_out=timed_out,
        truncated=truncated.is_set(),
    )
