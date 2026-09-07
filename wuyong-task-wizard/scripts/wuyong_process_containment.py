#!/usr/bin/env python3
"""Small cross-platform process-tree containment primitive.

POSIX commands are started by a trusted supervisor through a bounded stdin
handshake.  The supervisor watches a private parent-liveness pipe and owns a
separate target process group, so ordinary in-group descendants are terminated
even when the calling Python process exits abruptly.  Windows commands use the
same admission shape with a kill-on-close Job Object assigned before the target
specification is released.
"""

from __future__ import annotations

import ctypes
import json
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence


_MAX_HANDSHAKE_BYTES = 2 * 1024 * 1024
_MAX_POSIX_STATUS_BYTES = 4096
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

_POSIX_WRAPPER_CODE = r"""
import ctypes
import json
import os
import select
import signal
import subprocess
import sys
import time

limit = 2 * 1024 * 1024
status_limit = 4096
control_fd = -1
status_fd = -1


def send_status(fd, payload):
    raw = (json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
    if not raw or len(raw) > status_limit:
        raise RuntimeError("POSIX containment status exceeds its fixed bound")
    view = memoryview(raw)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise BrokenPipeError("POSIX containment status pipe closed")
        view = view[written:]


def group_exists(group_id):
    try:
        os.killpg(group_id, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def process_start_identity(pid):
    proc_stat = "/proc/{}/stat".format(pid)
    if os.path.isfile(proc_stat):
        with open(proc_stat, "r", encoding="utf-8") as handle:
            raw = handle.read()
        _, separator, suffix = raw.rpartition(")")
        fields = suffix.split() if separator else []
        if len(fields) <= 19:
            raise RuntimeError("POSIX target process identity is unavailable")
        return "linux-start-ticks:{}".format(fields[19])
    if sys.platform == "darwin":
        class ProcBsdInfo(ctypes.Structure):
            _fields_ = [
                ("leading", ctypes.c_uint32 * 12),
                ("command", ctypes.c_char * 16),
                ("name", ctypes.c_char * 32),
                ("trailing", ctypes.c_uint32 * 6),
                ("start_seconds", ctypes.c_uint64),
                ("start_microseconds", ctypes.c_uint64),
            ]

        library = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        library.proc_pidinfo.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_int,
        ]
        library.proc_pidinfo.restype = ctypes.c_int
        info = ProcBsdInfo()
        size = library.proc_pidinfo(pid, 3, 0, ctypes.byref(info), ctypes.sizeof(info))
        if size == ctypes.sizeof(info):
            return "macos-start-time:{}:{}".format(
                info.start_seconds,
                info.start_microseconds,
            )
    raise RuntimeError("POSIX target process identity is unavailable")


def terminate_group(group_id, child, timeout_seconds=10.0):
    try:
        os.killpg(group_id, signal.SIGKILL)
    except ProcessLookupError:
        return
    # Do not let the supervisor disappear while any member of the owned group
    # is still observable.  A later recovery may use supervisor liveness as the
    # proof that parent-death cleanup has completed.
    deadline = time.monotonic() + timeout_seconds
    while group_exists(group_id):
        child.poll()
        if time.monotonic() >= deadline:
            raise RuntimeError("POSIX target process group did not become empty")
        time.sleep(0.01)


raw = sys.stdin.buffer.read(limit + 1)
if not raw or len(raw) > limit:
    raise SystemExit(125)
spec = json.loads(raw.decode("utf-8"))
if not isinstance(spec, dict) or set(spec) != {"argv", "control_fd", "cwd", "env", "status_fd"}:
    raise SystemExit(125)
argv = spec["argv"]
cwd = spec["cwd"]
environment = spec["env"]
control_fd = spec["control_fd"]
status_fd = spec["status_fd"]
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
    or not isinstance(control_fd, int)
    or control_fd < 0
    or not isinstance(status_fd, int)
    or status_fd < 0
    or control_fd == status_fd
):
    raise SystemExit(125)

child = None
try:
    child = subprocess.Popen(
        argv,
        cwd=cwd,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=None,
        stderr=None,
        shell=False,
        close_fds=True,
        start_new_session=True,
    )
    target_group = os.getpgid(child.pid)
    if target_group != child.pid:
        raise RuntimeError("POSIX contained target did not own its process group")
    send_status(
        status_fd,
        {
            "kind": "ready",
            "target_pid": child.pid,
            "target_process_group": target_group,
            "target_start_identity": process_start_identity(child.pid),
        },
    )

    # The target inherited stdout/stderr, so the supervisor must drop its own
    # copies.  Output readers can then observe descendants that retain either
    # pipe instead of being held open by this supervisor.
    for descriptor in (1, 2):
        try:
            os.close(descriptor)
        except OSError:
            pass

    while True:
        ready, _, _ = select.select([control_fd], [], [], 0.02)
        if ready:
            control = os.read(control_fd, 1)
            if control:
                raise RuntimeError("POSIX containment control pipe accepted unexpected data")
            terminate_group(target_group, child)
            try:
                child.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                continue
            raise SystemExit(125)
        returncode = child.poll()
        if returncode is None:
            continue
        background_started = group_exists(target_group)
        if background_started:
            terminate_group(target_group, child)
        send_status(
            status_fd,
            {
                "background_processes_started": background_started,
                "kind": "exit",
                "returncode": returncode,
            },
        )
        if returncode < 0:
            signal.signal(-returncode, signal.SIG_DFL)
            os.kill(os.getpid(), -returncode)
            raise SystemExit(128 + (-returncode))
        raise SystemExit(returncode)
except BaseException:
    if child is not None:
        try:
            terminate_group(child.pid, child)
        except BaseException:
            # Remaining alive is safer than reporting that the owned target
            # group was closed when termination cannot be proved.
            while True:
                child.poll()
                time.sleep(60)
    raise
finally:
    for descriptor in (control_fd, status_fd):
        try:
            os.close(descriptor)
        except OSError:
            pass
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
    _JOB_OBJECT_BASIC_PROCESS_ID_LIST_CLASS = 3
    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    _MAX_WINDOWS_JOB_PROCESS_IDS = 4096
    _MAX_WINDOWS_JOB_SNAPSHOT_ATTEMPTS = 8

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
    _KERNEL32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _KERNEL32.OpenProcess.restype = wintypes.HANDLE
    _KERNEL32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _KERNEL32.WaitForSingleObject.restype = wintypes.DWORD
    _KERNEL32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    _KERNEL32.CreateFileW.restype = wintypes.HANDLE


def _wait_windows_directory_release(path: str | None, timeout_seconds: float = 2.0) -> None:
    if os.name != "nt" or path is None:
        return
    try:
        if Path(path).resolve(strict=False) == Path.cwd().resolve(strict=False):
            return
    except OSError:
        pass
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while True:
        handle = _KERNEL32.CreateFileW(
            str(path),
            0x00010000,  # DELETE: detects a still-active cwd handle without mutating the directory.
            0x00000001 | 0x00000002 | 0x00000004,
            None,
            3,  # OPEN_EXISTING
            0x02000000,  # FILE_FLAG_BACKUP_SEMANTICS
            None,
        )
        if int(handle) != ctypes.c_void_p(-1).value:
            _KERNEL32.CloseHandle(handle)
            return
        error = ctypes.get_last_error()
        if error != 32:  # Only a sharing violation proves a live directory user.
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("Windows contained process retained its working-directory handle")
        time.sleep(0.01)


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

    def _process_ids(self) -> tuple[int, ...]:
        """Read a complete bounded snapshot, including nested Job members."""
        if self._handle is None:
            raise RuntimeError("Windows Job Object is already closed")
        capacity = 64
        for _ in range(_MAX_WINDOWS_JOB_SNAPSHOT_ATTEMPTS):
            class ProcessIdList(ctypes.Structure):
                _fields_ = [
                    ("assigned", wintypes.DWORD),
                    ("returned", wintypes.DWORD),
                    ("pids", ctypes.c_size_t * capacity),
                ]

            listing = ProcessIdList()
            succeeded = _KERNEL32.QueryInformationJobObject(
                wintypes.HANDLE(self._handle),
                _JOB_OBJECT_BASIC_PROCESS_ID_LIST_CLASS,
                ctypes.byref(listing),
                ctypes.sizeof(listing),
                None,
            )
            error = ctypes.get_last_error() if not succeeded else 0
            if not succeeded and error != 234:  # ERROR_MORE_DATA
                raise ctypes.WinError(error)
            if listing.returned > capacity or listing.returned > listing.assigned:
                raise RuntimeError("Windows Job Object returned an invalid process list")
            if not succeeded or listing.returned < listing.assigned:
                capacity = max(capacity * 2, int(listing.assigned))
                if capacity > _MAX_WINDOWS_JOB_PROCESS_IDS:
                    raise RuntimeError("Windows Job Object process list exceeds its fixed bound")
                continue
            pids = tuple(int(pid) for pid in listing.pids[:listing.returned])
            if len(set(pids)) != len(pids) or any(pid <= 0 or pid > 0xFFFFFFFF for pid in pids):
                raise RuntimeError("Windows Job Object returned invalid process identities")
            return pids
        raise RuntimeError("Windows Job Object process list did not stabilize")

    def _has_live_processes(self, root_process: subprocess.Popen[bytes]) -> bool:
        """Use member handles, not the association accounting counter, for liveness."""
        members = self._process_ids()
        if not members:
            return False
        root_handle = getattr(root_process, "_handle", None)
        opened: list[int] = []
        signaled: set[int] = set()
        try:
            for pid in members:
                if pid == root_process.pid:
                    if root_handle is None:
                        raise RuntimeError("Windows containment root handle is unavailable")
                    handle = int(root_handle)
                else:
                    # Keep every opened handle until the second snapshot so a
                    # terminated member's PID cannot be reused under this proof.
                    handle = _KERNEL32.OpenProcess(0x00100000 | 0x1000, False, pid)
                    if not handle:
                        raise ctypes.WinError(ctypes.get_last_error())
                    handle = int(handle)
                    opened.append(handle)
                assigned = wintypes.BOOL()
                if not _KERNEL32.IsProcessInJob(
                    wintypes.HANDLE(handle),
                    wintypes.HANDLE(self._handle),
                    ctypes.byref(assigned),
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
                if not assigned.value:
                    raise RuntimeError("Windows Job Object member identity changed")
                state = _KERNEL32.WaitForSingleObject(wintypes.HANDLE(handle), 0)
                if state == 258:  # WAIT_TIMEOUT: the actual member is still alive.
                    return True
                if state != 0:  # WAIT_OBJECT_0 is the only proved terminated state.
                    raise RuntimeError("Windows Job Object member exit state is unavailable")
                signaled.add(pid)
            # A member may spawn a descendant before it exits. A new member
            # makes this observation conservative, even if it exits quickly.
            return not set(self._process_ids()).issubset(signaled)
        finally:
            close_failed = False
            for handle in opened:
                if not _KERNEL32.CloseHandle(wintypes.HANDLE(handle)):
                    close_failed = True
            if close_failed:
                raise RuntimeError("Windows Job Object member handle cleanup failed")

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
        posix_control: int | None = None,
        posix_status: int | None = None,
        posix_status_buffer: bytes = b"",
        target_pid: int | None = None,
        target_process_group: int | None = None,
        target_start_identity: str | None = None,
        contained_cwd: str | None = None,
    ) -> None:
        self._process = process
        self._windows_job = windows_job
        self._posix_control = posix_control
        self._posix_status = posix_status
        self._posix_status_buffer = posix_status_buffer
        self._target_pid = target_pid
        self._target_process_group = target_process_group
        self._target_start_identity = target_start_identity
        self._contained_cwd = contained_cwd
        self._target_returncode: int | None = None
        self._background_processes_started = False
        self._tree_closed = False

    @property
    def pid(self) -> int:
        return self._target_pid if self._target_pid is not None else self._process.pid

    @property
    def target_process_group(self) -> int | None:
        return self._target_process_group

    @property
    def target_start_identity(self) -> str | None:
        return self._target_start_identity

    @property
    def supervisor_pid(self) -> int:
        return self._process.pid

    @property
    def returncode(self) -> int | None:
        return self._target_returncode if self._target_returncode is not None else self._process.returncode

    @property
    def background_processes_started(self) -> bool:
        if self._windows_job is not None:
            try:
                if self._process.poll() is not None and self._windows_job._handle is not None:
                    return self._windows_job._has_live_processes(self._process)
            except Exception:
                # Unknown membership must reject the command, while keeping
                # this property non-throwing so the caller still closes its Job.
                return True
        return self._background_processes_started

    @property
    def stdout(self) -> Any:
        return self._process.stdout

    @property
    def stderr(self) -> Any:
        return self._process.stderr

    def poll(self) -> int | None:
        wrapper_returncode = self._process.poll()
        if wrapper_returncode is None:
            return None
        self._consume_posix_exit_status(timeout_seconds=0.25, required=not self._tree_closed)
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        wrapper_returncode = self._process.wait(timeout=timeout)
        self._consume_posix_exit_status(timeout_seconds=0.25, required=not self._tree_closed)
        return self._target_returncode if self._target_returncode is not None else wrapper_returncode

    def _consume_posix_exit_status(self, *, timeout_seconds: float, required: bool) -> None:
        descriptor = self._posix_status
        if descriptor is None or self._target_returncode is not None:
            return
        try:
            payload, remainder = _read_posix_status_record(
                descriptor,
                self._posix_status_buffer,
                timeout_seconds=timeout_seconds,
            )
        except (EOFError, TimeoutError):
            if required:
                raise RuntimeError("POSIX containment supervisor exited without a target result")
            return
        self._posix_status_buffer = remainder
        if (
            not isinstance(payload, dict)
            or set(payload) != {"background_processes_started", "kind", "returncode"}
            or payload.get("kind") != "exit"
            or not isinstance(payload.get("returncode"), int)
            or not isinstance(payload.get("background_processes_started"), bool)
        ):
            raise RuntimeError("POSIX containment supervisor returned a malformed target result")
        self._target_returncode = int(payload["returncode"])
        self._background_processes_started = bool(payload["background_processes_started"])

    def terminate_tree(self) -> None:
        if self._tree_closed:
            return
        if os.name == "nt":
            if self._windows_job is not None:
                self._windows_job.close(terminate=True)
                self._windows_job = None
            _wait_windows_directory_release(self._contained_cwd)
            self._tree_closed = True
            return
        if self._posix_control is not None:
            descriptor, self._posix_control = self._posix_control, None
            os.close(descriptor)
            try:
                self._process.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                pass
            if self._target_process_group is None or self._target_pid is None:
                raise RuntimeError("POSIX containment target identity is unavailable")
            _terminate_posix_group_exact(
                self._target_process_group,
                target_pid=self._target_pid,
                target_start_identity=self._target_start_identity,
                timeout_seconds=5.0,
            )
            if self._process.poll() is None:
                # The supervisor is our still-unreaped direct child and owns a
                # separate session. Once the target group is proved empty it
                # is safe to stop a supervisor that did not react to EOF.
                try:
                    os.killpg(self._process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    self._process.wait(timeout=5.0)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError("POSIX containment supervisor did not terminate") from exc
            self._consume_posix_exit_status(timeout_seconds=0.0, required=False)
            if self._posix_status is not None:
                os.close(self._posix_status)
                self._posix_status = None
            self._tree_closed = True
            return
        self._tree_closed = True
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


def _read_posix_status_record(
    descriptor: int,
    initial: bytes,
    *,
    timeout_seconds: float,
) -> tuple[dict[str, Any], bytes]:
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    buffer = bytearray(initial)
    while b"\n" not in buffer:
        remaining = deadline - time.monotonic()
        if remaining < 0:
            raise TimeoutError("POSIX containment status handshake timed out")
        ready, _, _ = select.select([descriptor], [], [], remaining)
        if not ready:
            raise TimeoutError("POSIX containment status handshake timed out")
        chunk = os.read(descriptor, _MAX_POSIX_STATUS_BYTES + 1)
        if not chunk:
            raise EOFError("POSIX containment status pipe closed")
        buffer.extend(chunk)
        if len(buffer) > _MAX_POSIX_STATUS_BYTES:
            raise ValueError("POSIX containment status exceeds its fixed bound")
    raw, remainder = bytes(buffer).split(b"\n", 1)
    try:
        payload = json.loads(raw.decode("ascii"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("POSIX containment status is malformed") from exc
    if not isinstance(payload, dict):
        raise ValueError("POSIX containment status is not an object")
    return payload, remainder


def _observe_posix_start_identity(pid: int) -> tuple[str, str | None]:
    """Return a process start identity without following a reused PID."""

    if pid <= 0:
        raise ValueError("POSIX process id must be positive")
    if sys.platform.startswith("linux"):
        try:
            raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        except FileNotFoundError:
            return "absent", None
        except (OSError, UnicodeError):
            return "unavailable", None
        _, separator, suffix = raw.rpartition(")")
        fields = suffix.split() if separator else []
        if len(fields) <= 19:
            return "unavailable", None
        return "present", f"linux-start-ticks:{fields[19]}"
    if sys.platform == "darwin":
        class ProcBsdInfo(ctypes.Structure):
            _fields_ = [
                ("leading", ctypes.c_uint32 * 12),
                ("command", ctypes.c_char * 16),
                ("name", ctypes.c_char * 32),
                ("trailing", ctypes.c_uint32 * 6),
                ("start_seconds", ctypes.c_uint64),
                ("start_microseconds", ctypes.c_uint64),
            ]

        try:
            library = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
            library.proc_pidinfo.argtypes = [
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint64,
                ctypes.c_void_p,
                ctypes.c_int,
            ]
            library.proc_pidinfo.restype = ctypes.c_int
            info = ProcBsdInfo()
            size = library.proc_pidinfo(
                pid,
                3,
                0,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
        except OSError:
            return "unavailable", None
        if size != ctypes.sizeof(info):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return "absent", None
            except PermissionError:
                return "unavailable", None
            return "unavailable", None
        return (
            "present",
            f"macos-start-time:{info.start_seconds}:{info.start_microseconds}",
        )
    return "unavailable", None


def _posix_group_exists(group_id: int) -> bool:
    try:
        os.killpg(group_id, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _terminate_posix_group_exact(
    group_id: int,
    *,
    target_pid: int,
    target_start_identity: str | None,
    timeout_seconds: float,
) -> None:
    """Terminate an admitted group without signaling a reused leader PID."""

    if group_id <= 0 or target_pid <= 0 or group_id != target_pid:
        raise RuntimeError("POSIX containment target process-group identity is invalid")
    if not _posix_group_exists(group_id):
        return
    state, observed_identity = _observe_posix_start_identity(target_pid)
    if state == "present":
        if not target_start_identity or observed_identity != target_start_identity:
            raise RuntimeError("POSIX containment target identity changed before termination")
    elif state == "unavailable":
        raise RuntimeError("POSIX containment target identity cannot be verified")
    # If the leader is absent while its group still exists, a new group cannot
    # reuse that identifier until every old member has disappeared.
    try:
        os.killpg(group_id, signal.SIGKILL)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while _posix_group_exists(group_id):
        if time.monotonic() >= deadline:
            raise RuntimeError("POSIX containment target process group did not become empty")
        time.sleep(0.01)


def _complete_failed_posix_admission(
    process: subprocess.Popen[bytes],
    *,
    target_identity: tuple[int, int, str] | None,
) -> None:
    """Finish a rejected admission without abandoning a separate target group."""

    try:
        process.wait(timeout=12.0)
    except subprocess.TimeoutExpired:
        if target_identity is None:
            # The trusted supervisor deliberately remains alive if it cannot
            # prove cleanup. Without an admitted target identity, terminating
            # only the supervisor could abandon an unknown separate group.
            raise RuntimeError(
                "POSIX containment admission failed before target cleanup could be proved"
            )
    if process.returncode is not None and process.returncode < 0 and target_identity is None:
        raise RuntimeError(
            "POSIX containment supervisor ended before target cleanup could be proved"
        )
    if target_identity is not None:
        target_pid, target_group, target_start_identity = target_identity
        _terminate_posix_group_exact(
            target_group,
            target_pid=target_pid,
            target_start_identity=target_start_identity,
            timeout_seconds=5.0,
        )
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5.0)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("POSIX containment supervisor did not terminate") from exc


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
        return ContainedProcess(process, windows_job=job, contained_cwd=cwd)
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


def _spawn_posix(
    command: list[str],
    *,
    cwd: str | None,
    env: dict[str, str],
    stdout: Any,
    stderr: Any,
) -> ContainedProcess:
    interpreter = Path(sys.executable).resolve(strict=True)
    if not interpreter.is_file():
        raise RuntimeError("trusted Python supervisor interpreter is not a regular file")
    control_read, control_write = os.pipe()
    status_read, status_write = os.pipe()
    for descriptor in (control_read, control_write, status_read, status_write):
        os.set_inheritable(descriptor, False)
    payload = json.dumps(
        {
            "argv": command,
            "control_fd": control_read,
            "cwd": cwd,
            "env": env,
            "status_fd": status_write,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    if not payload or len(payload) > _MAX_HANDSHAKE_BYTES:
        for descriptor in (control_read, control_write, status_read, status_write):
            os.close(descriptor)
        raise ValueError("contained POSIX process handshake exceeds its fixed bound")
    process: subprocess.Popen[bytes] | None = None
    status_buffer = b""
    target_identity: tuple[int, int, str] | None = None
    try:
        process = subprocess.Popen(
            [str(interpreter), "-I", "-S", "-B", "-c", _POSIX_WRAPPER_CODE],
            cwd=None,
            env={"PYTHONUTF8": "1"},
            stdin=subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            text=False,
            shell=False,
            close_fds=True,
            pass_fds=(control_read, status_write),
            start_new_session=True,
        )
        os.close(control_read)
        control_read = -1
        os.close(status_write)
        status_write = -1
        if process.poll() is not None:
            raise RuntimeError("POSIX containment supervisor exited before target admission")
        if process.stdin is None:
            raise RuntimeError("POSIX containment supervisor handshake pipe is unavailable")
        process.stdin.write(payload)
        process.stdin.close()
        process.stdin = None
        ready, status_buffer = _read_posix_status_record(
            status_read,
            b"",
            timeout_seconds=10.0,
        )
        if (
            isinstance(ready.get("target_pid"), int)
            and isinstance(ready.get("target_process_group"), int)
            and isinstance(ready.get("target_start_identity"), str)
            and ready.get("target_start_identity")
            and int(ready["target_pid"]) > 0
            and int(ready["target_process_group"]) == int(ready["target_pid"])
        ):
            target_identity = (
                int(ready["target_pid"]),
                int(ready["target_process_group"]),
                str(ready["target_start_identity"]),
            )
        if (
            set(ready)
            != {"kind", "target_pid", "target_process_group", "target_start_identity"}
            or ready.get("kind") != "ready"
            or not isinstance(ready.get("target_pid"), int)
            or not isinstance(ready.get("target_process_group"), int)
            or not isinstance(ready.get("target_start_identity"), str)
            or not ready.get("target_start_identity")
            or int(ready["target_pid"]) <= 0
            or int(ready["target_process_group"]) != int(ready["target_pid"])
        ):
            raise RuntimeError("POSIX containment supervisor returned a malformed admission result")
        contained = ContainedProcess(
            process,
            posix_control=control_write,
            posix_status=status_read,
            posix_status_buffer=status_buffer,
            target_pid=int(ready["target_pid"]),
            target_process_group=int(ready["target_process_group"]),
            target_start_identity=str(ready["target_start_identity"]),
        )
        control_write = -1
        status_read = -1
        return contained
    except BaseException:
        if process is not None and process.stdin is not None:
            try:
                process.stdin.close()
            finally:
                process.stdin = None
        if control_write >= 0:
            os.close(control_write)
            control_write = -1
        if process is not None:
            try:
                _complete_failed_posix_admission(
                    process,
                    target_identity=target_identity,
                )
            finally:
                for stream in (process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()
        raise
    finally:
        for descriptor in (control_read, status_read, status_write):
            if descriptor >= 0:
                os.close(descriptor)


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
    return _spawn_posix(
        command,
        cwd=normalized_cwd,
        env=environment,
        stdout=stdout,
        stderr=stderr,
    )
