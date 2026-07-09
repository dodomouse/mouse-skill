#!/usr/bin/env python3
"""Selftest internal module lazy routing behavior."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
LOADER_PATH = ROOT / "wuyong-task-wizard" / "scripts" / "internal_module_loader.py"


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
    loader = load_loader()
    wizard_root = ROOT / "wuyong-task-wizard"
    problems: list[str] = []
    warnings: list[str] = []

    validation = loader.validate_registry(wizard_root)
    if validation["status"] != "PASS":
        problems.extend(validation.get("problems", []))
    list_result = loader.command_list(wizard_root)
    declared_count = validation.get("declared_internal_module_count")
    if list_result.get("module_bodies_loaded") != 0:
        problems.append("list command must not load MODULE.md bodies")
    if declared_count is None:
        problems.append("registry must declare internal_module_count")
    elif len(list_result.get("modules", [])) != declared_count:
        problems.append(f"list command must report declared module count {declared_count}")

    route_expectations = {
        "bugfix": {"wuyong-bugfix-discipline", "wuyong-diagnose-loop", "wuyong-tdd-slice"},
        "code-analysis": {
            "wuyong-interface-designer",
            "wuyong-runtime-foundation",
            "wuyong-testcase-normalizer",
            "wuyong-codereview",
        },
        "large-playdown": {
            "wuyong-runtime-foundation",
            "wuyong-task-playdown",
            "wuyong-vertical-slice-planner",
            "wuyong-hmex-intake",
        },
        "closeout": {
            "wuyong-runtime-foundation",
            "wuyong-runtime-trace",
            "wuyong-policy-enforcer",
            "wuyong-closeout-sync",
        },
    }
    route_results: dict[str, Any] = {}
    for route_id, required in route_expectations.items():
        result = loader.command_route(wizard_root, route_id)
        route_results[route_id] = result
        loaded = {record["module_id"] for record in result.get("records", [])}
        if result["status"] != "PASS":
            problems.append(f"{route_id}: route did not pass: {result}")
            continue
        missing = sorted(required - loaded)
        if missing:
            problems.append(f"{route_id}: missing expected modules {missing}")
        if declared_count is not None and len(loaded) >= declared_count:
            problems.append(f"{route_id}: route loaded every internal module")
    diagram_resolve = loader.command_resolve(wizard_root, "wuyong-diagram-designer")
    if diagram_resolve.get("status") != "PASS":
        problems.append(f"diagram module must resolve lazily: {diagram_resolve}")
    route_result = loader.command_route(wizard_root, "code-analysis.diagram")
    if route_result.get("status") != "PASS":
        problems.append(f"code-analysis.diagram route must load: {route_result}")
    else:
        diagram_loaded = {record["module_id"] for record in route_result.get("records", [])}
        if "wuyong-diagram-designer" not in diagram_loaded:
            problems.append("code-analysis.diagram must load wuyong-diagram-designer")
        plain_analysis = loader.command_route(wizard_root, "code-analysis")
        plain_loaded = {record["module_id"] for record in plain_analysis.get("records", [])}
        if "wuyong-diagram-designer" in plain_loaded:
            problems.append("plain code-analysis route must not load wuyong-diagram-designer")
    bugfix_loaded = {record["module_id"] for record in route_results.get("bugfix", {}).get("records", [])}
    forbidden_bugfix = {"wuyong-task-playdown", "wuyong-interface-designer", "wuyong-testcase-normalizer", "wuyong-codereview"}
    leaked = sorted(bugfix_loaded & forbidden_bugfix)
    if leaked:
        problems.append(f"bugfix route loaded unrelated modules {leaked}")
    analysis_loaded = {record["module_id"] for record in route_results.get("code-analysis", {}).get("records", [])}
    forbidden_analysis = {"wuyong-bugfix-discipline", "wuyong-diagnose-loop", "wuyong-tdd-slice", "wuyong-task-playdown"}
    leaked = sorted(analysis_loaded & forbidden_analysis)
    if leaked:
        problems.append(f"code-analysis route loaded unrelated modules {leaked}")
    return {
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "warnings": warnings,
        "empty_start_module_bodies_loaded": list_result.get("module_bodies_loaded"),
        "route_loaded_counts": {
            route_id: result.get("loaded_module_count", 0)
            for route_id, result in route_results.items()
        },
        "validation_warning_count": len(validation.get("warnings", [])),
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"empty_start_module_bodies_loaded: {result.get('empty_start_module_bodies_loaded')}")
    print(f"route_loaded_counts: {result.get('route_loaded_counts')}")
    if result.get("problems"):
        print("problems:")
        for problem in result["problems"]:
            print(f"- {problem}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run internal module routing selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
