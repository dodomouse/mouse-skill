#!/usr/bin/env python3
from __future__ import annotations

import subprocess
import sys
import platform
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RUNTIME_EXECUTION_DIR = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-runtime-execution"


def main() -> int:
    if platform.system() == "Windows":
        script = RUNTIME_EXECUTION_DIR / "scripts" / "self-test.ps1"
        shell = shutil.which("powershell") or shutil.which("pwsh")
        if not shell:
            print("SKIP runtime-execution-selftest: powershell/pwsh unavailable")
            return 0
        command = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    else:
        script = RUNTIME_EXECUTION_DIR / "scripts" / "self-test.sh"
        shell = shutil.which("bash")
        if not shell:
            print("SKIP runtime-execution-selftest: bash unavailable")
            return 0
        command = [shell, str(script)]

    proc = subprocess.run(command, cwd=ROOT, text=True)
    if proc.returncode != 0:
        print("FAIL runtime-execution-selftest")
        return proc.returncode
    print("PASS runtime-execution-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
