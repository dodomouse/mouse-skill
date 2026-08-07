#!/usr/bin/env python3
"""Run the GPT-5.6 skill-consolidation integration contract."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TEST_FILES = (
    ROOT / "test" / "test_gpt56_skill_consolidation.py",
    ROOT / "test" / "test_wizard_strong_model_contract.py",
)


def main() -> int:
    for test_file in TEST_FILES:
        completed = subprocess.run(
            [sys.executable, str(test_file)],
            cwd=ROOT,
            check=False,
        )
        if completed.returncode:
            return int(completed.returncode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
