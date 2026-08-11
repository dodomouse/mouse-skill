#!/usr/bin/env python3
# Generated working copy: scripts/run_discoverability_contract_selftest.py
"""Source of truth for the generated public discoverability selftest."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "wuyong-task-wizard": (True, True, False, True, "task-wizard"),
    "wuyong-task-resume": (
        False,
        True,
        False,
        True,
        "task-wizard+route_modifier=project-resume",
    ),
    "wuyong-code-map": (
        False,
        True,
        False,
        True,
        "task-wizard+route_modifier=code-map",
    ),
    "wuyong-business-map": (
        False,
        True,
        False,
        True,
        "task-wizard+route_modifier=business-map",
    ),
    "wuyong-business-knowledge": (
        False,
        True,
        False,
        True,
        "task-wizard+route_modifier=business-knowledge",
    ),
    "wuyong-workflow-runtime": (
        False,
        True,
        True,
        True,
        "task-wizard+route_modifier=workflow-runtime",
    ),
}


def main() -> int:
    failures: list[str] = []
    public_entries: list[str] = []
    public_modifiers: list[str] = []
    actual_dirs = {
        path.name
        for path in ROOT.glob("wuyong-*")
        if path.is_dir() and (path / "SKILL.md").is_file()
    }
    if actual_dirs != set(EXPECTED):
        failures.append(
            f"discoverable directory mismatch: expected={sorted(EXPECTED)!r}, "
            f"actual={sorted(actual_dirs)!r}"
        )
    for name, expected in EXPECTED.items():
        path = ROOT / name / "skill.capability.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        skill = data["skill"]
        routing = data["routing"]
        direct = routing["direct_activation"]
        actual = (
            skill.get("public_entry"),
            skill.get("discoverable"),
            routing.get("public_modifier"),
            direct.get("allowed"),
            direct.get("normalization_target"),
        )
        if actual != expected:
            failures.append(f"{name}: expected={expected!r} actual={actual!r}")
        if skill.get("public_entry") is True:
            public_entries.append(name)
        if routing.get("public_modifier") is True:
            public_modifiers.append(name)
    if public_entries != ["wuyong-task-wizard"]:
        failures.append(f"public entry mismatch: {public_entries!r}")
    if public_modifiers != ["wuyong-workflow-runtime"]:
        failures.append(f"public modifier mismatch: {public_modifiers!r}")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("PASS: six discoverable skills and one Wizard lifecycle are exact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
