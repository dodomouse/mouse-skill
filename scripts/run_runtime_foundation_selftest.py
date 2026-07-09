#!/usr/bin/env python3
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RUNTIME_FOUNDATION_ROOT = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-runtime-foundation"


def main() -> int:
    if os.name == "nt":
        powershell = shutil.which("pwsh") or shutil.which("powershell")
        if powershell is None:
            print("SKIP runtime foundation selftest: pwsh/powershell unavailable")
            return 0
        command = [
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(RUNTIME_FOUNDATION_ROOT / "scripts" / "self-test.ps1"),
        ]
    else:
        bash = shutil.which("bash")
        if bash is None:
            print("SKIP runtime foundation selftest: bash unavailable")
            return 0
        command = [bash, str(RUNTIME_FOUNDATION_ROOT / "scripts" / "self-test.sh")]
    completed = subprocess.run(command, cwd=ROOT, text=True)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
