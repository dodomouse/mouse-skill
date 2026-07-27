#!/usr/bin/env python3
"""Validate that Wizard routes no longer load cognitive method modules."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
LOADER_PATH = ROOT / "wuyong-task-wizard" / "scripts" / "internal_module_loader.py"
TASK_CONTEXT_MODULE_ID = "wuyong-task-context"
TASK_INIT_MODULE_ID = "wuyong-task-init"
TASK_CONTEXT_ACTIVE_SOURCE = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / TASK_CONTEXT_MODULE_ID
    / "scripts"
    / "tool.py"
)
REMOVED_MODULES = {
    "wuyong-bugfix-discipline",
    "wuyong-diagnose-loop",
    "wuyong-tdd-slice",
    "wuyong-change-impact-reviewer",
    "wuyong-verification-orchestrator",
    "wuyong-external-capability-adapter",
}


def load_loader() -> Any:
    spec = importlib.util.spec_from_file_location("internal_module_loader", LOADER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {LOADER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    loader = load_loader()
    wizard_root = ROOT / "wuyong-task-wizard"

    list_result = loader.command_list(wizard_root)
    if list_result.get("module_bodies_loaded") != 0:
        problems.append("startup/list must load zero MODULE.md bodies")
    listed = {item.get("module_id") for item in list_result.get("modules", [])}
    leaked_registry = sorted(REMOVED_MODULES & listed)
    if leaked_registry:
        problems.append(f"internal registry retains removed modules: {leaked_registry}")
    task_context_record = next(
        (
            item
            for item in list_result.get("modules", [])
            if item.get("module_id") == TASK_CONTEXT_MODULE_ID
        ),
        None,
    )
    if task_context_record is None:
        problems.append("internal registry must retain Task Context runtime module")
    else:
        expected_routes = {
            "healthcheck",
            "bugfix",
            "code-analysis",
            "small-task",
            "large-playdown",
            "takeover",
        }
        registered_routes = set(task_context_record.get("routes", []))
        if not expected_routes.issubset(registered_routes):
            problems.append("Task Context registry routes must remain reachable for persisted/resume contracts")
    if not TASK_CONTEXT_ACTIVE_SOURCE.is_file():
        problems.append("Task Context registry points to a missing active tool.py")

    route_loaded_counts: dict[str, int] = {}
    for route in (
        "healthcheck",
        "bugfix",
        "code-analysis",
        "small-task",
        "large-playdown",
        "takeover",
        "project-init",
        "closeout",
        "execution.test-evidence",
        "execution.runtime",
    ):
        result = loader.command_route(wizard_root, route)
        if result.get("status") != "PASS":
            if route == "execution.test-evidence":
                problems.append("internal test-evidence route must be registered")
            continue
        loaded = {record.get("module_id") for record in result.get("records", [])}
        route_loaded_counts[route] = len(loaded)
        leaked = sorted(REMOVED_MODULES & loaded)
        if leaked:
            problems.append(f"{route}: loads removed cognitive modules {leaked}")
        if route == "project-init":
            if loaded != {TASK_INIT_MODULE_ID}:
                problems.append(
                    "project-init: must load exactly the wuyong-task-init module"
                )
        elif TASK_INIT_MODULE_ID in loaded:
            problems.append(f"{route}: ordinary route must not load wuyong-task-init")

    source = LOADER_PATH.read_text(encoding="utf-8")
    for module in REMOVED_MODULES:
        if module in source:
            problems.append(f"internal module loader source retains removed module: {module}")
    if "execution.test-cochange" in source:
        problems.append("internal loader retains old public test-cochange route")

    return {
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "warnings": warnings,
        "empty_start_module_bodies_loaded": list_result.get("module_bodies_loaded"),
        "route_loaded_counts": route_loaded_counts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
        for problem in result["problems"]:
            print(f"- {problem}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
