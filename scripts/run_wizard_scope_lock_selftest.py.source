#!/usr/bin/env python3
"""Run the canonical Scope Guard regression and mirror parity checks.

The installable runtime keeps a compact embedded selftest, but its scenarios
overlap the authoritative unittest suite and are intentionally not replayed by
this repository wrapper.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent.parent
TEST_FILE = ROOT / "test" / "test_wizard_scope_lock.py"


def test_shards() -> tuple[list[str], list[str]]:
    tree = ast.parse(TEST_FILE.read_text(encoding="utf-8"))
    names = sorted(
        f"ScopeDriftTests.{item.name}"
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ScopeDriftTests"
        for item in node.body
        if isinstance(item, ast.FunctionDef) and item.name.startswith("test_")
    )
    return names[::2], names[1::2]


def main() -> int:
    # Every case owns a separate temporary Git repository and Session root, so
    # two shards have no shared write resource.  Lease/index conflict cases stay
    # serialized inside their own test process.
    # macOS exposes its default temp root through the /var -> /private/var
    # alias.  Scope Guard correctly rejects indirect repository roots, so use
    # a resolved external test root instead of weakening containment or
    # exposing transient untracked paths to concurrent repository checks.
    resolved_temp_root = Path(tempfile.gettempdir()).resolve()
    with tempfile.TemporaryDirectory(prefix="scope-lock-selftest-", dir=resolved_temp_root) as raw:
        child_env = os.environ.copy()
        child_env.update({"TMPDIR": raw, "TEMP": raw, "TMP": raw})
        processes = [
            subprocess.Popen(
                [sys.executable, "-X", "utf8", str(TEST_FILE), *shard],
                cwd=ROOT,
                env=child_env,
            )
            for shard in test_shards()
            if shard
        ]
        codes = [process.wait() for process in processes]
        if any(codes):
            return next(code for code in codes if code)
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", "scripts/sync_scope_guard_runtime.py", "--check"],
            cwd=ROOT,
            env=child_env,
            check=False,
        )
    if completed.returncode:
        return completed.returncode
    print("Wizard Scope Lock selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
