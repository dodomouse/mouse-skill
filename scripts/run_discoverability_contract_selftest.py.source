#!/usr/bin/env python3
# Generated working copy: scripts/run_discoverability_contract_selftest.py
"""Validate public inventory, invocation axes and Wizard lifecycle metadata."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "wuyong-image": (False, True, True, False, True, False, "task-wizard+route_modifier=image"),
    "wuyong-vedio": (False, True, True, False, True, False, "task-wizard+route_modifier=video"),
    "wuyong-voice": (False, True, True, False, True, False, "task-wizard+route_modifier=voice"),
    "wuyong-less-ai-tone": (False, True, True, False, True, False, "task-wizard+route_modifier=less-ai-tone"),
    "wuyong-simplified-technical-chinese": (False, True, True, False, True, False, "task-wizard+route_modifier=simplified-technical-chinese"),
    "wuyong-task-wizard": (True, True, True, False, True, False, "task-wizard"),
    "wuyong-task-resume": (False, False, True, False, True, False, "task-wizard+route_modifier=project-resume"),
    "wuyong-code-map": (False, True, True, False, True, False, "task-wizard+route_modifier=code-map"),
    "wuyong-architecture": (False, True, True, False, True, False, "task-wizard+route_modifier=architecture"),
    "wuyong-business-map": (False, True, True, False, True, False, "task-wizard+route_modifier=business-map"),
    "wuyong-business-knowledge": (False, True, True, False, True, False, "task-wizard+route_modifier=business-knowledge"),
    "wuyong-code-review": (False, True, True, False, True, False, "task-wizard+route_modifier=code-review"),
    "wuyong-workflow-runtime": (False, True, True, False, True, True, "task-wizard+route_modifier=workflow-runtime"),
}


def main() -> int:
    failures: list[str] = []
    public_entries: list[str] = []
    actual_dirs = {
        path.name
        for path in ROOT.glob("wuyong-*")
        if path.is_dir() and (path / "SKILL.md").is_file()
    }
    if actual_dirs != set(EXPECTED):
        failures.append(f"public directory mismatch: expected={sorted(EXPECTED)!r}, actual={sorted(actual_dirs)!r}")
    for name, expected in EXPECTED.items():
        data = json.loads((ROOT / name / "skill.capability.json").read_text(encoding="utf-8"))
        skill = data["skill"]
        routing = data["routing"]
        direct = routing["direct_activation"]
        invocation = data["invocation"]
        actual = (
            skill.get("public_entry"),
            invocation.get("model_discoverable"),
            invocation.get("user_entry"),
            invocation.get("internal_only"),
            direct.get("allowed"),
            routing.get("public_modifier"),
            direct.get("normalization_target"),
        )
        if actual != expected:
            failures.append(f"{name}: expected={expected!r} actual={actual!r}")
        if skill.get("discoverable") is not invocation.get("model_discoverable"):
            failures.append(f"{name}: legacy discoverable field differs from model_discoverable")
        if skill.get("public_entry") is True:
            public_entries.append(name)
    if public_entries != ["wuyong-task-wizard"]:
        failures.append(f"Wizard lifecycle entry mismatch: {public_entries!r}")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("PASS: public skills, invocation axes and one Wizard lifecycle are exact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
