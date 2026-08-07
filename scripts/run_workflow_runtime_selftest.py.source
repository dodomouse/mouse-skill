#!/usr/bin/env python3
from __future__ import annotations

import platform
import shutil
import subprocess
import sys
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

    completed = subprocess.run(cmd, cwd=ROOT, check=False)
    if completed.returncode != 0:
        return completed.returncode
    print("PASS: wuyong-workflow-runtime self-test")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
