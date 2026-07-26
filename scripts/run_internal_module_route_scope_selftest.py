#!/usr/bin/env python3
"""Check that heavy closeout/review modules are loaded only by narrow routes."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
LOADER_PATH = ROOT / "wuyong-task-wizard" / "scripts" / "internal_module_loader.py"

EXPECTED_ROUTES = {
    "wuyong-closeout-sync": {
        "managed-workflow",
        "resume",
        "publish",
        "explicit-knowledge-sync",
    },
    "wuyong-codereview": {
        "explicit-review",
        "high-risk-review",
        "publish",
    },
}
DIRECT_ROUTES = ("healthcheck", "bugfix", "code-analysis", "small-task")
HEAVY_MODULES = set(EXPECTED_ROUTES)
SCOPE_MODULE = "wuyong-slice-contract"
SLICED_ROUTES = ("managed-workflow", "large-playdown", "takeover", "execution.runtime")
EXPECTED_EXPLICIT_LOADS = {
    "managed-workflow": {"wuyong-closeout-sync"},
    "resume": {"wuyong-closeout-sync"},
    "publish": {"wuyong-closeout-sync", "wuyong-codereview"},
    "explicit-knowledge-sync": {"wuyong-closeout-sync"},
    "explicit-review": {"wuyong-codereview"},
    "high-risk-review": {"wuyong-codereview"},
}


def load_loader() -> Any:
    spec = importlib.util.spec_from_file_location("internal_module_loader", LOADER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {LOADER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_selftest() -> dict[str, Any]:
    loader = load_loader()
    wizard_root = ROOT / "wuyong-task-wizard"
    listed = {
        str(item.get("module_id") or ""): item
        for item in loader.command_list(wizard_root).get("modules", [])
        if isinstance(item, dict)
    }
    problems: list[str] = []

    for module_id, expected in EXPECTED_ROUTES.items():
        actual = set(listed.get(module_id, {}).get("routes", []))
        if actual != expected:
            problems.append(
                f"{module_id}: routes must be exactly {sorted(expected)}; "
                f"found {sorted(actual)}"
            )

    direct_route_modules: dict[str, list[str]] = {}
    for route in DIRECT_ROUTES:
        result = loader.command_route(wizard_root, route)
        loaded = {
            str(item.get("module_id") or "")
            for item in result.get("records", [])
            if isinstance(item, dict)
        }
        direct_route_modules[route] = sorted(loaded)
        unexpected = sorted(loaded & HEAVY_MODULES)
        if unexpected:
            problems.append(
                f"{route}: Direct Execution must not default-load {unexpected}"
            )
        if SCOPE_MODULE in loaded:
            problems.append(
                f"{route}: Direct Execution must use lightweight Scope Lock, not full Slice Contract"
            )

    explicit_route_modules: dict[str, list[str]] = {}
    for route, expected in EXPECTED_EXPLICIT_LOADS.items():
        result = loader.command_route(wizard_root, route)
        loaded = {
            str(item.get("module_id") or "")
            for item in result.get("records", [])
            if isinstance(item, dict)
        }
        explicit_route_modules[route] = sorted(loaded)
        actual_heavy = loaded & HEAVY_MODULES
        if actual_heavy != expected:
            problems.append(
                f"{route}: heavy modules must be exactly {sorted(expected)}; "
                f"found {sorted(actual_heavy)}"
            )

    for route in SLICED_ROUTES:
        result = loader.command_route(wizard_root, route)
        loaded = {
            str(item.get("module_id") or "")
            for item in result.get("records", [])
            if isinstance(item, dict)
        }
        if SCOPE_MODULE not in loaded:
            problems.append(f"{route}: full Slice Contract must remain available")

    return {
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "expected_routes": {
            key: sorted(value) for key, value in EXPECTED_ROUTES.items()
        },
        "direct_route_modules": direct_route_modules,
        "explicit_route_modules": explicit_route_modules,
    }


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
