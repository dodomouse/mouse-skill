#!/usr/bin/env python3
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_ADMISSION_CONTRACT_TEST = (
    "wuyong-workflow-runtime/selftests/test_workflow_admission_contracts.py"
)


def main() -> int:
    unittest_env = os.environ.copy()
    unittest_env["PYTHONDONTWRITEBYTECODE"] = "1"
    contract_test_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            WORKFLOW_ADMISSION_CONTRACT_TEST,
        ],
        cwd=ROOT,
        env=unittest_env,
    )
    if contract_test_result.returncode != 0:
        return contract_test_result.returncode

    admission_result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_forced_workflow_semantics_selftest.py")],
        cwd=ROOT,
    )
    if admission_result.returncode != 0:
        return admission_result.returncode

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

    return subprocess.run(cmd, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
