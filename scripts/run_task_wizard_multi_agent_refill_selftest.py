#!/usr/bin/env python3
"""Selftest Wizard delegation hints after refill retirement."""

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
    intent = {"delegation_requested": True, "user_requested_workflow": True}
    policy = BRIDGE.continuous_refill_policy(intent)
    if policy.get("status") != "retired" or policy.get("enabled") is not False:
        problems.append("Wizard bridge must return a retired refill tombstone")
    hint = BRIDGE.delegation_decision_hint(
        {"primary_goal": "independent tasks", "primary_output": "results"},
        intent,
    )
    if hint.get("continuous_refill_required") is not False:
        problems.append("delegation intent must not imply continuous refill")
    if hint.get("no_refill_requires_downshift_record") is not False:
        problems.append("retired refill must not require a downshift record")
    legacy_only = {"continuous_refill": True}
    if BRIDGE.explicit_delegation_requested(legacy_only):
        problems.append("legacy continuous_refill input must not imply delegation intent")
    if BRIDGE.suggested_work_units(
        {"primary_goal": "legacy input", "primary_output": "none"},
        legacy_only,
    ):
        problems.append("legacy continuous_refill input must not materialize work units")
    ultra_units = BRIDGE.suggested_work_units(
        {"primary_goal": "workflow", "primary_output": "result"},
        {"user_requested_workflow": True, "user_requested_habit_ultra": True},
    )
    if len(ultra_units) == 8:
        problems.append("Ultra workflow must not synthesize a fixed eight-unit cohort")
    if BRIDGE.ultra_workflow_materialization_target({"target_agents": 8}) != 0:
        problems.append("legacy target_agents must not restore profile-count materialization")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
