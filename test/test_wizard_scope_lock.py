#!/usr/bin/env python3
"""Contract tests for the lightweight Wizard Scope Lock."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SCOPE_GUARD = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "scope-lock"
    / "scope_guard.py"
)
VERIFICATION_GATE = (
    ROOT
    / "scripts"
    / "verification_gate.py"
)
PRESSURE = ROOT / "test" / "skill-pressure-scenarios" / "scope-creep.json"
LOADER = (
    ROOT
    / "wuyong-task-wizard"
    / "scripts"
    / "internal_module_loader.py"
)


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scope_payload() -> dict:
    return {
        "primary_goal": "requested change",
        "acceptance": [{"id": "A1"}],
        "expected_write_paths": ["src/requested.py"],
        "no_touch": [],
        "preexisting_dirty_files": [],
        "changed_files": ["src/requested.py"],
        "change_scope_map": [
            {
                "file": "src/requested.py",
                "acceptance_id": "A1",
                "reason": "requested_change",
            }
        ],
    }


def main() -> int:
    problems: list[str] = []
    guard = load(SCOPE_GUARD, "scope_guard_contract_test")
    if guard.evaluate_scope_lock(scope_payload())["status"] != "in_scope":
        problems.append("mapped requested change must be in_scope")

    payload = scope_payload()
    payload["change_scope_map"] = []
    result = guard.evaluate_scope_lock(payload)
    if result.get("status") != "out_of_scope":
        problems.append("unmapped Changed File must be out_of_scope")

    verification = load(VERIFICATION_GATE, "verification_scope_contract_test")
    gate_payload = {
        "acceptance_criteria": [],
        "command_results": [],
        "evidence": [],
        "changed_files": ["src/requested.py"],
        "allowed_paths": ["src"],
        "expected_write_paths": ["src/requested.py"],
        "no_touch": [],
        "preexisting_dirty_files": [],
        "change_scope_map": [],
    }
    gate_result = verification.evaluate_verification_gate(gate_payload)
    if gate_result.get("completion_decision") != "blocked":
        problems.append("Verification Gate must block an unmapped Changed File")
    if gate_result.get("reason") != "unmapped_changed_files":
        problems.append("unmapped Changed File must expose reason=unmapped_changed_files")

    pressure = json.loads(PRESSURE.read_text(encoding="utf-8"))
    scenarios = pressure.get("scenarios", [])
    expected_ids = {
        "bugfix-login-button",
        "interface-field",
        "test-only",
        "compile-error",
        "button-style",
        "configuration-x",
        "read-only-analysis",
        "unrelated-failing-test",
        "preexisting-dirty-file",
        "unmapped-diff",
    }
    observed_ids = {
        str(item.get("id")) for item in scenarios if isinstance(item, dict)
    }
    if observed_ids != expected_ids or len(scenarios) != 10:
        problems.append("scope-creep pressure fixture must contain ten canonical scenarios")
    for scenario in scenarios:
        if not scenario.get("allowed") or not scenario.get("forbidden"):
            problems.append(f"{scenario.get('id')}: allowed and forbidden are required")

    loader = load(LOADER, "scope_lock_loader_test")
    direct_routes = ("healthcheck", "bugfix", "code-analysis", "small-task")
    for route in direct_routes:
        if "wuyong-slice-contract" in loader.ROUTE_MODULES[route]:
            problems.append(f"{route}: Direct Execution must not load full Slice Contract")
    for route in ("managed-workflow", "large-playdown", "takeover", "execution.runtime"):
        if "wuyong-slice-contract" not in loader.ROUTE_MODULES[route]:
            problems.append(f"{route}: Managed route must retain full Slice Contract")

    if problems:
        print("Wizard Scope Lock contract test: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Wizard Scope Lock contract test: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
