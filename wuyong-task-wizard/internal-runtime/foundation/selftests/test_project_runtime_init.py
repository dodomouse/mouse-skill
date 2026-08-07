#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
FOUNDATION = ROOT / "wuyong-task-wizard" / "internal-runtime" / "foundation"
INITIALIZER = FOUNDATION / "scripts" / "init_project_runtime.py"


class ProjectRuntimeInitTest(unittest.TestCase):
    def invoke(self, implementation_root: Path, mode: str) -> dict[str, object]:
        result = subprocess.run(
            [
                sys.executable,
                str(INITIALIZER),
                "--implementation-root",
                str(implementation_root),
                "--context-root",
                str(implementation_root / "codex_context"),
                "--artifact-root",
                str(implementation_root / "codex_artifact"),
                "--execution-mode",
                mode,
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_direct_execution_is_zero_write(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            implementation_root = Path(raw)
            payload = self.invoke(implementation_root, "direct")
            self.assertEqual(payload["status"], "direct_execution_noop")
            self.assertFalse(payload["writes_performed"])
            self.assertFalse((implementation_root / "codex_context").exists())
            self.assertFalse((implementation_root / "codex_artifact").exists())

    def test_managed_runtime_does_not_copy_code_into_context(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            implementation_root = Path(raw)
            payload = self.invoke(implementation_root, "managed")
            self.assertEqual(payload["status"], "PASS")
            self.assertFalse(payload["executable_code_copied"])
            self.assertNotIn("runtime_code_root", payload)
            self.assertEqual(Path(str(payload["foundation_package"])), FOUNDATION)
            self.assertFalse((implementation_root / "codex_context" / "internal-runtime").exists())
            self.assertTrue((implementation_root / "codex_artifact" / "aiskill-runtime" / "runtime.sqlite").is_file())

    def test_repo_private_sources_and_policies_are_in_sync(self) -> None:
        pairs = [
            (
                FOUNDATION / "scripts" / "init_project_runtime.py",
                FOUNDATION / "scripts" / "init_project_runtime.py.source",
            ),
            (
                FOUNDATION / "assets" / "runtime" / "runtime_core.py",
                FOUNDATION / "assets" / "runtime" / "runtime_core.py.source",
            ),
            (
                FOUNDATION / "assets" / "runtime" / "runtime.policy.json",
                FOUNDATION / "templates" / "runtime.policy.json",
            ),
        ]
        for actual, source in pairs:
            self.assertEqual(actual.read_bytes(), source.read_bytes(), f"parity drift: {actual}")


if __name__ == "__main__":
    unittest.main()
