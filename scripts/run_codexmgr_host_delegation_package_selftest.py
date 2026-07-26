#!/usr/bin/env python3
"""验证 Host Delegation 生产模块进入非 editable wheel。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
REQUIRED_MEMBERS = {
    "codexmgr/services/host_delegation_adapter.py",
    "codexmgr/services/host_delegation_capability.py",
}


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="codexmgr-host-wheel-") as raw:
        wheelhouse = Path(raw)
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--no-build-isolation",
                str(BACKEND),
                "-w",
                str(wheelhouse),
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            print(
                json.dumps(
                    {
                        "status": "fail",
                        "reason": "wheel build failed",
                        "exit_code": completed.returncode,
                        "output_tail": (completed.stdout + completed.stderr)[-2000:],
                    },
                    ensure_ascii=False,
                )
            )
            return 1
        wheels = sorted(wheelhouse.glob("*.whl"))
        if len(wheels) != 1:
            print(
                json.dumps(
                    {
                        "status": "fail",
                        "reason": "expected exactly one wheel",
                        "wheels": [path.name for path in wheels],
                    },
                    ensure_ascii=False,
                )
            )
            return 1
        with zipfile.ZipFile(wheels[0]) as archive:
            members = set(archive.namelist())
        missing = sorted(REQUIRED_MEMBERS - members)
        print(
            json.dumps(
                {
                    "status": "pass" if not missing else "fail",
                    "wheel": wheels[0].name,
                    "required_members": sorted(REQUIRED_MEMBERS),
                    "missing": missing,
                },
                ensure_ascii=False,
            )
        )
        return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
