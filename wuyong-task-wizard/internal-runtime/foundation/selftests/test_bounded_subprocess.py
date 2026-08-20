#!/usr/bin/env python3
"""Native process-boundary tests for the canonical bounded runner."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest


RUNTIME_ROOT = Path(__file__).resolve().parents[1] / "assets" / "runtime"
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from bounded_subprocess import run_bounded, run_bounded_streams  # noqa: E402


def _process_is_alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return exit_code.value == 259
    finally:
        kernel32.CloseHandle(handle)


class BoundedSubprocessTests(unittest.TestCase):
    def setUp(self) -> None:
        parent = os.environ.get("TEMP") or os.environ.get("TMP")
        self.temporary = tempfile.TemporaryDirectory(prefix="bounded-process-", dir=parent)
        self.root = Path(self.temporary.name)
        self.env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in {
                "PATH",
                "PATHEXT",
                "SYSTEMROOT",
                "WINDIR",
                "COMSPEC",
                "TEMP",
                "TMP",
                "PYTHONPYCACHEPREFIX",
                "PYTHONDONTWRITEBYTECODE",
            }
        }

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def run_script(
        self,
        source: str,
        *,
        timeout: float = 5.0,
        stdout_limit: int = 8192,
        stderr_limit: int = 8192,
        extra: tuple[str, ...] = (),
    ):
        return run_bounded_streams(
            [sys.executable, "-c", source, *extra],
            cwd=self.root,
            env=self.env,
            timeout_seconds=timeout,
            max_stdout_bytes=stdout_limit,
            max_stderr_bytes=stderr_limit,
        )

    def test_stdout_limit_is_hard_and_immediate(self) -> None:
        result = self.run_script(
            "import os,threading; os.write(1,b'x'*65536); threading.Event().wait(120)",
            stdout_limit=4096,
        )
        self.assertTrue(result.stdout_truncated)
        self.assertFalse(result.timed_out)
        self.assertLessEqual(len(result.stdout), 4096)
        self.assertEqual(result.termination_reason, "stdout_limit")

    def test_stderr_limit_is_hard_and_immediate(self) -> None:
        result = self.run_script(
            "import os,threading; os.write(2,b'e'*65536); threading.Event().wait(120)",
            stderr_limit=4096,
        )
        self.assertTrue(result.stderr_truncated)
        self.assertFalse(result.timed_out)
        self.assertLessEqual(len(result.stderr), 4096)
        self.assertEqual(result.termination_reason, "stderr_limit")

    def test_simultaneous_continuous_output_is_separately_bounded(self) -> None:
        source = "import os\nwhile True:\n os.write(1,b'o'*4096)\n os.write(2,b'e'*4096)"
        result = self.run_script(source, stdout_limit=8192, stderr_limit=8192)
        self.assertLessEqual(len(result.stdout), 8192)
        self.assertLessEqual(len(result.stderr), 8192)
        self.assertTrue(result.stdout_truncated or result.stderr_truncated)
        self.assertIn(
            result.termination_reason,
            {"stdout_limit", "stderr_limit", "stdout_stderr_limit"},
        )

    def test_no_newline_output_does_not_bypass_limit(self) -> None:
        result = self.run_script("import os; os.write(1, b'n' * 500000)", stdout_limit=1024)
        self.assertEqual(len(result.stdout), 1024)
        self.assertNotIn(b"\n", result.stdout)
        self.assertTrue(result.stdout_truncated)
        self.assertNotEqual(result.termination_reason, "completed")

    def test_invalid_utf8_is_preserved_as_bytes(self) -> None:
        result = self.run_script("import os; os.write(1, bytes([255,254,128]))")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, bytes([255, 254, 128]))
        self.assertEqual(result.stdout_sha256, hashlib.sha256(result.stdout).hexdigest())
        self.assertIn("\ufffd", result.stdout.decode("utf-8", errors="replace"))

    def test_timeout_terminates_the_owned_tree(self) -> None:
        pid_file = self.root / "timeout-child.pid"
        source = (
            "import pathlib,subprocess,sys,threading\n"
            "child=subprocess.Popen([sys.executable,'-c',"
            "'import threading; threading.Event().wait(120)'])\n"
            "pathlib.Path(sys.argv[1]).write_text(str(child.pid),encoding='ascii')\n"
            "threading.Event().wait(120)"
        )
        result = self.run_script(source, timeout=2.0, extra=(str(pid_file),))
        self.assertTrue(result.timed_out)
        self.assertEqual(result.termination_reason, "timeout")
        self.assertTrue(pid_file.is_file())
        self.assertFalse(_process_is_alive(int(pid_file.read_text(encoding="ascii"))))

    def test_normal_parent_exit_still_cleans_up_descendant(self) -> None:
        pid_file = self.root / "detached-child.pid"
        source = (
            "import pathlib,subprocess,sys\n"
            "child=subprocess.Popen([sys.executable,'-c',"
            "'import threading; threading.Event().wait(120)'])\n"
            "pathlib.Path(sys.argv[1]).write_text(str(child.pid),encoding='ascii')"
        )
        result = self.run_script(source, extra=(str(pid_file),))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.termination_reason, "completed")
        self.assertTrue(pid_file.is_file())
        self.assertFalse(_process_is_alive(int(pid_file.read_text(encoding="ascii"))))

    def test_normal_json_result_has_no_behavior_regression(self) -> None:
        payload = {"ok": True, "message": "bounded"}
        result = self.run_script(
            "import json; print(json.dumps({'ok':True,'message':'bounded'},sort_keys=True))"
        )
        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.timed_out)
        self.assertFalse(result.stdout_truncated)
        self.assertFalse(result.stderr_truncated)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(json.loads(result.stdout.decode("utf-8")), payload)

    def test_legacy_merged_output_api_remains_compatible(self) -> None:
        result = run_bounded(
            [
                sys.executable,
                "-c",
                "import sys; print('stdout'); print('stderr', file=sys.stderr)",
            ],
            cwd=self.root,
            env=self.env,
            timeout_seconds=5.0,
            max_output_bytes=4096,
        )
        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.timed_out)
        self.assertFalse(result.truncated)
        self.assertIn(b"stdout", result.output)
        self.assertIn(b"stderr", result.output)


if __name__ == "__main__":
    unittest.main()
