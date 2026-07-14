#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "wuyong-task-wizard": (True, True, False, True, "task-wizard"),
    "wuyong-code-map": (False, True, False, True, "task-wizard+route_modifier=code-map"),
    "wuyong-business-map": (False, True, False, True, "task-wizard+route_modifier=business-map"),
    "wuyong-check-version": (False, True, False, True, "task-wizard+route_modifier=check-version"),
    "wuyong-workflow-runtime": (False, True, True, True, "task-wizard+route_modifier=workflow-runtime"),
    "wuyong-optimize-test": (False, True, False, True, "task-wizard+route_modifier=test-cochange"),
    "wuyong-loop-task": (False, True, True, True, "task-wizard+route_modifier=bounded-loop"),
    "wuyong-habit-ultra": (False, True, True, True, "task-wizard+habit_profile=ultra"),
}


def main() -> int:
    failures: list[str] = []
    public_entries: list[str] = []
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
    if public_entries != ["wuyong-task-wizard"]:
        failures.append(f"public entry mismatch: {public_entries!r}")
    public_modifiers = sorted(
        name
        for name in EXPECTED
        if json.loads((ROOT / name / "skill.capability.json").read_text(encoding="utf-8"))
        .get("routing", {})
        .get("public_modifier")
        is True
    )
    expected_modifiers = sorted(("wuyong-workflow-runtime", "wuyong-habit-ultra", "wuyong-loop-task"))
    if public_modifiers != expected_modifiers:
        failures.append(f"public modifier mismatch: expected={expected_modifiers!r} actual={public_modifiers!r}")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("PASS: discoverability, modifier and normalization contracts are exact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
