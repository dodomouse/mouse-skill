#!/usr/bin/env python3
"""Run the deterministic wuyong-chrome-access self-test."""

from __future__ import annotations

import subprocess
import platform
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CHROME_ACCESS_DIR = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-chrome-access"


def main() -> int:
    if platform.system().lower().startswith("win"):
        shell = shutil.which("powershell") or shutil.which("pwsh")
        if not shell:
            print("SKIP wuyong-chrome-access selftest: PowerShell unavailable")
            return 0
        command = [
            shell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(CHROME_ACCESS_DIR / "scripts" / "self-test.ps1"),
        ]
    else:
        shell = shutil.which("bash")
        if not shell:
            print("SKIP wuyong-chrome-access selftest: bash unavailable")
            return 0
        command = [shell, str(CHROME_ACCESS_DIR / "scripts" / "self-test.sh")]

    result = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
