#!/usr/bin/env python3
# Generated working copy: scripts/run_internal_module_route_scope_selftest.py
"""Source of truth for generated lazy-route scope assertions."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
WIZARD_ROOT = ROOT / "wuyong-task-wizard"
LOADER_PATH = WIZARD_ROOT / "scripts" / "internal_module_loader.py"
DIRECT_ROUTES = (
    "healthcheck",
    "bugfix",
    "code-analysis",
    "direct-task",
    "takeover",
    "direct-execution",
)
MANAGED_ONLY = {"wuyong-task-context"}
EXPLICIT_ONLY = {
    "wuyong-chrome-access",
    "wuyong-diagram-designer",
    "wuyong-policy-enforcer",
    "wuyong-skill-maintenance",
    "wuyong-task-init",
    "wuyong-verification-gate",
}


def load_loader() -> Any:
    spec = importlib.util.spec_from_file_location("route_scope_loader", LOADER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {LOADER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ids(result: dict[str, Any]) -> set[str]:
    return {
        str(record.get("module_id") or "")
        for record in result.get("records", [])
        if isinstance(record, dict)
    }


def run_selftest() -> dict[str, Any]:
    loader = load_loader()
    problems: list[str] = []
    direct_route_modules: dict[str, list[str]] = {}
    for route in DIRECT_ROUTES:
        result = loader.command_route(WIZARD_ROOT, route)
        loaded = ids(result)
        direct_route_modules[route] = sorted(loaded)
        if loaded:
            problems.append(
                f"{route}: ordinary Direct Execution must load zero routed Modules; "
                f"found {sorted(loaded)}"
            )

    managed = ids(loader.command_route(WIZARD_ROOT, "managed-workflow"))
    if managed != MANAGED_ONLY:
        problems.append(
            "managed-workflow admission must load only project task state: "
            f"expected={sorted(MANAGED_ONLY)!r}, actual={sorted(managed)!r}"
        )

    explicit_expectations = {
        "explicit-chrome-access": {"wuyong-chrome-access"},
        "diagram": {"wuyong-diagram-designer"},
        "high-risk-policy": {"wuyong-policy-enforcer"},
        "skill-maintenance": {"wuyong-skill-maintenance"},
        "project-init": {"wuyong-task-init"},
        "verification": {"wuyong-verification-gate"},
        "managed-artifact": {"wuyong-artifact-provenance"},
    }
    explicit_route_modules: dict[str, list[str]] = {}
    for route, expected in explicit_expectations.items():
        loaded = ids(loader.command_route(WIZARD_ROOT, route))
        explicit_route_modules[route] = sorted(loaded)
        if loaded != expected:
            problems.append(
                f"{route}: expected exactly {sorted(expected)!r}; found {sorted(loaded)!r}"
            )

    listed = {
        str(record.get("module_id") or "")
        for record in loader.command_list(WIZARD_ROOT).get("modules", [])
        if isinstance(record, dict)
    }
    if not (MANAGED_ONLY | EXPLICIT_ONLY) <= listed:
        problems.append("consolidated capability set is not fully registered")

    return {
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "direct_route_modules": direct_route_modules,
        "managed_route_modules": sorted(managed),
        "explicit_route_modules": explicit_route_modules,
    }


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
