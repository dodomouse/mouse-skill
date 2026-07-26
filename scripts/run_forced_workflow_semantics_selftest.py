#!/usr/bin/env python3
"""Selftest that forced workflow does not restore a fixed agent pool."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "wuyong-workflow-runtime" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
SPEC = importlib.util.spec_from_file_location("workflow_wizard_bridge", SCRIPT_DIR / "workflow_wizard_bridge.py")
assert SPEC and SPEC.loader
BRIDGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BRIDGE)


def main() -> int:
    problems: list[str] = []
    for intent in (
        {"user_requested_workflow": True},
        {"user_requested_workflow": True, "requested_habit_profile": "ultra"},
        {"continuous_refill": True, "delegation_requested": True},
    ):
        policy = BRIDGE.continuous_refill_policy(intent)
        if policy.get("status") != "retired" or policy.get("enabled") is not False:
            problems.append(f"workflow refill must be retired: {policy}")
        if policy.get("maintain_until_exhausted") is not False:
            problems.append(f"workflow must not maintain a pool: {policy}")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
