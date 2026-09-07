#!/usr/bin/env python3
"""Real, offline uv cache lifecycle and unchanged cleanup safety regression."""

from __future__ import annotations

import errno
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import provider_manager as manager


class UvCacheLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        artifacts = ROOT / "codex_artifact"
        artifacts.mkdir(exist_ok=True)
        self.assertFalse(artifacts.is_symlink(), "test artifact root must be direct")
        temporary = tempfile.TemporaryDirectory(prefix="provider-uv-cache-", dir=artifacts)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def test_real_uv_uses_and_retires_private_temporary_cache(self) -> None:
        uv_path = shutil.which("uv.exe" if os.name == "nt" else "uv")
        if not uv_path:
            self.skipTest("SKIP: real uv unavailable on PATH; lifecycle was not executed")
        uv = Path(uv_path).resolve(strict=True)
        work = self.root / "stage"
        work.mkdir()
        user_state = self.root / "simulated-user-state"
        for name in ("home", "uv-cache", "xdg-cache", "temp"):
            directory = user_state / name
            directory.mkdir(parents=True)
            (directory / "sentinel.txt").write_text("must remain unchanged\n", encoding="utf-8")
        before = manager._tree_cleanup_identity(user_state)
        inherited = {
            "HOME": str(user_state / "home"),
            "USERPROFILE": str(user_state / "home"),
            "UV_CACHE_DIR": str(user_state / "uv-cache"),
            "XDG_CACHE_HOME": str(user_state / "xdg-cache"),
            "TMP": str(user_state / "temp"),
            "TEMP": str(user_state / "temp"),
            "TMPDIR": str(user_state / "temp"),
            "UV_NO_CACHE": "false",
        }
        # Only the inherited environment is changed; uv and the Manager's
        # environment and command builder execute normally.
        with mock.patch.dict(os.environ, inherited):
            environment, paths = manager._private_install_environment(work)
        for name in ("TMP", "TEMP", "TMPDIR"):
            self.assertEqual(Path(environment[name]), paths["temp"])
        command = manager._uv_command(uv, paths["uv_cache"], "--offline", "cache", "dir")
        version = subprocess.run([uv, "--version"], cwd=work, env=environment, timeout=30,
                                 capture_output=True, text=True, check=False)
        result = subprocess.run(command, cwd=work, env=environment, timeout=30,
                                capture_output=True, text=True, check=False)
        for observed in (version, result):
            self.assertEqual(observed.returncode, 0, observed.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        cache = Path(lines[0])
        self.assertTrue(cache.is_absolute())
        self.assertEqual(cache.parent, paths["temp"])
        self.assertNotEqual(cache, paths["uv_cache"])
        self.assertFalse(os.path.lexists(cache), "uv did not retire its operation-local cache")
        self.assertEqual(list(paths["uv_cache"].iterdir()), [])
        self.assertEqual(list(paths["temp"].iterdir()), [])
        self.assertEqual(manager._tree_cleanup_identity(user_state), before)
        manager._tree_cleanup_identity(work)
        print(f"real uv lifecycle: {version.stdout.strip()}; executable={uv}; retired_cache={cache}", flush=True)

    def test_cleanup_identity_still_rejects_and_preserves_unknown_symlink(self) -> None:
        work = self.root / "stage"
        work.mkdir()
        outside = self.root / "unknown-target"
        outside.mkdir()
        (outside / "sentinel.txt").write_text("keep unknown data\n", encoding="utf-8")
        before = manager._tree_cleanup_identity(outside)
        link = work / "unknown-cache-link"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            if exc.errno in {errno.EPERM, errno.EACCES, errno.ENOSYS, errno.ENOTSUP} or getattr(exc, "winerror", None) in {50, 1314}:
                self.skipTest(f"SKIP: directory symlink unavailable on this host: {exc}")
            raise
        link_target = os.readlink(link)
        with self.assertRaisesRegex(manager.ProviderError, "indirect directory"):
            manager._tree_cleanup_identity(work)
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), link_target)
        self.assertEqual(manager._tree_cleanup_identity(outside), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
