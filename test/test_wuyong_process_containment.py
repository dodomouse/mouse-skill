#!/usr/bin/env python3
"""Cross-platform contracts for the Wizard process containment primitive."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "wuyong-task-wizard" / "scripts" / "wuyong_process_containment.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("_wuyong_process_containment_selftest", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load process containment owner: {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _process_running(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            exit_code = wintypes.DWORD()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))) and exit_code.value == 259
        finally:
            kernel32.CloseHandle(handle)
    if sys.platform.startswith("linux"):
        stat_path = Path(f"/proc/{pid}/stat")
        if not stat_path.is_file():
            return False
        try:
            fields = stat_path.read_text(encoding="utf-8").split()
        except (OSError, UnicodeError):
            return False
        return len(fields) > 2 and fields[2] != "Z"
    try:
        observed = subprocess.run(
            ["/bin/ps", "-o", "state=", "-p", str(pid)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            env={"PATH": "/usr/bin:/bin"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    state = observed.stdout.strip()
    return observed.returncode == 0 and bool(state) and not state.startswith("Z")


def _wait_for_file(path: Path, timeout: float = 10.0) -> dict[str, int]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, UnicodeError, json.JSONDecodeError):
            time.sleep(0.02)
            continue
        if isinstance(payload, dict) and all(isinstance(value, int) for value in payload.values()):
            return payload
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for helper state: {path}")


def _wait_not_running(pids: list[int], timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(_process_running(pid) for pid in pids):
            return
        time.sleep(0.02)
    alive = [pid for pid in pids if _process_running(pid)]
    raise AssertionError(f"contained processes remained alive: {alive}")


def _write_state(path: Path, payload: dict[str, int]) -> None:
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def _target_helper(state_path: Path, *, exit_immediately: bool) -> int:
    descendant = subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    _write_state(
        state_path,
        {"target_pid": os.getpid(), "descendant_pid": descendant.pid},
    )
    if exit_immediately:
        return 0
    time.sleep(120)
    return 0


def _parent_helper(state_path: Path) -> int:
    containment = _load_module()
    environment = dict(os.environ)
    environment["PYTHONUTF8"] = "1"
    process = containment.spawn_contained(
        [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--target", str(state_path)],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    process.wait(timeout=120)
    process.terminate_tree()
    return 0


class ProcessContainmentProtocolTests(unittest.TestCase):
    def test_posix_wrapper_is_bounded_and_uses_separate_control_channel(self) -> None:
        containment = _load_module()
        compile(containment._POSIX_WRAPPER_CODE, "<posix-containment-wrapper>", "exec")
        self.assertLess(len(containment._POSIX_WRAPPER_CODE.encode("utf-8")), containment._MAX_HANDSHAKE_BYTES)
        self.assertIn("import ctypes", containment._POSIX_WRAPPER_CODE)
        self.assertIn('set(spec) != {"argv", "control_fd", "cwd", "env", "status_fd"}', containment._POSIX_WRAPPER_CODE)
        self.assertIn("close_fds=True", containment._POSIX_WRAPPER_CODE)
        self.assertIn("start_new_session=True", containment._POSIX_WRAPPER_CODE)
        self.assertIn('"target_start_identity": process_start_identity(child.pid)', containment._POSIX_WRAPPER_CODE)
        self.assertIn("child.poll()", containment._POSIX_WRAPPER_CODE)

    def test_posix_fallback_refuses_a_reused_target_leader(self) -> None:
        containment = _load_module()
        with (
            mock.patch.object(containment, "_posix_group_exists", return_value=True),
            mock.patch.object(
                containment,
                "_observe_posix_start_identity",
                return_value=("present", "linux-start-ticks:replacement"),
            ),
            mock.patch.object(containment.os, "killpg", create=True) as kill_group,
        ):
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                containment._terminate_posix_group_exact(
                    731,
                    target_pid=731,
                    target_start_identity="linux-start-ticks:admitted",
                    timeout_seconds=0.01,
                )
        kill_group.assert_not_called()

    def test_posix_fallback_may_close_a_group_after_its_leader_exits(self) -> None:
        containment = _load_module()
        with (
            mock.patch.object(containment, "_posix_group_exists", side_effect=[True, False]),
            mock.patch.object(
                containment,
                "_observe_posix_start_identity",
                return_value=("absent", None),
            ),
            mock.patch.object(containment.os, "killpg", create=True) as kill_group,
            mock.patch.object(containment.signal, "SIGKILL", 9, create=True),
        ):
            containment._terminate_posix_group_exact(
                811,
                target_pid=811,
                target_start_identity="linux-start-ticks:admitted",
                timeout_seconds=0.01,
            )
        kill_group.assert_called_once_with(811, 9)

    def test_posix_failed_admission_does_not_kill_supervisor_without_target_identity(self) -> None:
        containment = _load_module()
        process = mock.Mock()
        process.wait.side_effect = subprocess.TimeoutExpired(["supervisor"], 12)
        with (
            mock.patch.object(containment.os, "killpg", create=True) as kill_group,
            self.assertRaisesRegex(RuntimeError, "before target cleanup could be proved"),
        ):
            containment._complete_failed_posix_admission(process, target_identity=None)
        kill_group.assert_not_called()

    def test_posix_failed_admission_uses_admitted_target_identity_before_supervisor(self) -> None:
        containment = _load_module()
        process = mock.Mock()
        process.pid = 919
        process.returncode = None
        process.wait.side_effect = [subprocess.TimeoutExpired(["supervisor"], 12), 0]
        process.poll.return_value = None
        with (
            mock.patch.object(containment, "_terminate_posix_group_exact") as terminate_target,
            mock.patch.object(containment.os, "killpg", create=True) as kill_group,
            mock.patch.object(containment.signal, "SIGKILL", 9, create=True),
        ):
            containment._complete_failed_posix_admission(
                process,
                target_identity=(823, 823, "linux-start-ticks:admitted"),
            )
        terminate_target.assert_called_once_with(
            823,
            target_pid=823,
            target_start_identity="linux-start-ticks:admitted",
            timeout_seconds=5.0,
        )
        kill_group.assert_called_once_with(919, 9)

    def test_windows_spawn_path_remains_the_job_object_wrapper(self) -> None:
        containment = _load_module()
        with (
            mock.patch.object(containment.os, "name", "nt"),
            mock.patch.object(containment, "_spawn_windows", return_value=object()) as windows_spawn,
        ):
            result = containment.spawn_contained(
                [str(Path(sys.executable).resolve(strict=True)), "--version"],
                cwd=ROOT,
                env={"PYTHONUTF8": "1"},
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        self.assertIs(result, windows_spawn.return_value)
        windows_spawn.assert_called_once()


class PlatformProcessContainmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.containment = _load_module()
        self.temporary = tempfile.TemporaryDirectory(prefix="wuyong-containment-")
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_normal_exit_preserves_result_and_output(self) -> None:
        environment = dict(os.environ)
        environment["PYTHONUTF8"] = "1"
        process = self.containment.spawn_contained(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                "-c",
                "import sys; print('stdout-ok'); print('stderr-ok', file=sys.stderr); raise SystemExit(7)",
            ],
            cwd=self.root,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(process.wait(timeout=10), 7)
        process.terminate_tree()
        self.assertEqual(process.poll(), 7)
        self.assertFalse(process.background_processes_started)
        self.assertEqual(process.stdout.read().decode("utf-8").strip(), "stdout-ok")
        self.assertEqual(process.stderr.read().decode("utf-8").strip(), "stderr-ok")
        process.stdout.close()
        process.stderr.close()

    def test_timeout_termination_closes_target_group(self) -> None:
        state = self.root / "timeout.json"
        environment = dict(os.environ)
        environment["PYTHONUTF8"] = "1"
        process = self.containment.spawn_contained(
            [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--target", str(state)],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        observed = _wait_for_file(state)
        with self.assertRaises(subprocess.TimeoutExpired):
            process.wait(timeout=0.05)
        process.terminate_tree()
        process.wait(timeout=5)
        _wait_not_running(list(observed.values()))

    def test_leader_exit_closes_and_reports_background_descendant(self) -> None:
        state = self.root / "background.json"
        environment = dict(os.environ)
        environment["PYTHONUTF8"] = "1"
        process = self.containment.spawn_contained(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                str(Path(__file__).resolve()),
                "--target-exit",
                str(state),
            ],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        observed = _wait_for_file(state)
        self.assertEqual(process.wait(timeout=10), 0)
        if os.name == "posix":
            self.assertTrue(process.background_processes_started)
        else:
            self.assertTrue(process.background_processes_started)
            job = process._windows_job
            self.assertIsNotNone(job)
            self.assertFalse(job._wait_empty(job._handle, timeout_seconds=0.0))
        process.terminate_tree()
        process.stdout.close()
        process.stderr.close()
        _wait_not_running(list(observed.values()))

    def test_parent_termination_closes_target_and_descendant(self) -> None:
        state = self.root / "parent-kill.json"
        parent = subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--parent", str(state)],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            close_fds=True,
            start_new_session=True,
        )
        observed = _wait_for_file(state)
        parent.kill()
        parent.wait(timeout=5)
        if parent.stderr is not None:
            parent.stderr.close()
        _wait_not_running(list(observed.values()))

    def test_supervisor_exit_cannot_leave_target_group_running(self) -> None:
        state = self.root / "supervisor-exit.json"
        environment = dict(os.environ)
        environment["PYTHONUTF8"] = "1"
        process = self.containment.spawn_contained(
            [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--target", str(state)],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        observed = _wait_for_file(state)
        process._process.kill()
        process._process.wait(timeout=5)
        if os.name == "posix":
            with self.assertRaisesRegex(RuntimeError, "without a target result"):
                process.wait(timeout=1)
        process.terminate_tree()
        _wait_not_running(list(observed.values()))

    def test_background_cleanup_releases_working_directory_before_return(self) -> None:
        working_directory = self.root / "background-cwd"
        working_directory.mkdir()
        environment = dict(os.environ)
        environment["PYTHONUTF8"] = "1"
        process = self.containment.spawn_contained(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                "-c",
                (
                    "import subprocess,sys; "
                    "subprocess.Popen([sys.executable,'-I','-S','-B','-c',"
                    "'import time; time.sleep(120)'],stdin=subprocess.DEVNULL,"
                    "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)"
                ),
            ],
            cwd=working_directory,
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.assertEqual(process.wait(timeout=10), 0)
        self.assertTrue(process.background_processes_started)
        process.terminate_tree()
        working_directory.rmdir()


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--target", type=Path)
    parser.add_argument("--target-exit", type=Path)
    args, remaining = parser.parse_known_args()
    if args.parent is not None:
        return _parent_helper(args.parent)
    if args.target is not None:
        return _target_helper(args.target, exit_immediately=False)
    if args.target_exit is not None:
        return _target_helper(args.target_exit, exit_immediately=True)
    unittest.main(argv=[sys.argv[0], *remaining])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
