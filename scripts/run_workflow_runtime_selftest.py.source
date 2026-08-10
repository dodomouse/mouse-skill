#!/usr/bin/env python3
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
def main() -> int:
    if platform.system().lower().startswith("win"):
        shell = shutil.which("powershell") or shutil.which("pwsh")
        if not shell:
            print("SKIP: PowerShell unavailable for workflow-runtime Windows self-test")
            return 0
        cmd = [shell, "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "wuyong-workflow-runtime" / "scripts" / "self-test.ps1")]
    else:
        shell = shutil.which("bash")
        if not shell:
            print("SKIP: bash unavailable for workflow-runtime self-test")
            return 0
        cmd = [shell, str(ROOT / "wuyong-workflow-runtime" / "scripts" / "self-test.sh")]

    # Keep security-sensitive control-file fixtures under the canonical repo
    # path.  On macOS the system temp alias /var resolves through /private/var;
    # the Runtime correctly rejects that indirect component, so the wrapper
    # provides a resolved external test root instead of weakening the path
    # contract or exposing a transient untracked directory to concurrent checks.
    resolved_temp_root = Path(tempfile.gettempdir()).resolve()
    with tempfile.TemporaryDirectory(
        prefix="workflow-runtime-selftest-", dir=resolved_temp_root
    ) as temporary_root:
        child_env = os.environ.copy()
        child_env.update(
            {"TMPDIR": temporary_root, "TEMP": temporary_root, "TMP": temporary_root}
        )
        completed = subprocess.run(cmd, cwd=ROOT, env=child_env, check=False)
    if completed.returncode != 0:
        return completed.returncode
    print("PASS: wuyong-workflow-runtime self-test")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
