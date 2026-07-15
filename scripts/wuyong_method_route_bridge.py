#!/usr/bin/env python3
"""Add provider-neutral MethodPlan metadata to the deterministic route engine."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BASE_ENGINE_PATH = Path(__file__).resolve().with_name("wuyong_route_engine.py")

METHOD_PLAN_WUYONG_OVERRIDES = [
    "Policy Decision",
    "Path Boundary",
    "Test Oracle Contract",
    "Runtime Observation Contract",
    "artifact-root-only raw evidence",
    "Verification Gate completion authority",
    "no implicit commit/push/branch/worktree",
]

BUGFIX_METHOD_CHAIN = [
    {
        "phase": "debugging",
        "provider_skill": "superpowers:systematic-debugging",
        "fallback_module": "wuyong-diagnose-loop",
        "invocation_status": "host-resolution-required",
    },
    {
        "phase": "tdd",
        "provider_skill": "superpowers:test-driven-development",
        "fallback_module": "wuyong-tdd-slice",
        "invocation_status": "host-resolution-required",
    },
    {
        "phase": "verification",
        "provider_skill": "superpowers:verification-before-completion",
        "fallback_module": "wuyong-verification-orchestrator",
        "invocation_status": "host-resolution-required",
    },
]


def _load_base_engine():
    spec = importlib.util.spec_from_file_location("wuyong_route_engine_base", BASE_ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {BASE_ENGINE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


BASE_ENGINE = _load_base_engine()


def method_plan(primary_route_id: str) -> dict[str, Any]:
    if primary_route_id != "bugfix":
        return {
            "schema_version": "1.0",
            "mode": "not-required",
            "provider_id": "superpowers",
            "chain": [],
            "wuyong_overrides": list(METHOD_PLAN_WUYONG_OVERRIDES),
            "execution_claim": "not_executed",
        }
    return {
        "schema_version": "1.0",
        "mode": "external-primary",
        "provider_id": "superpowers",
        "adapter_module": "wuyong-external-capability-adapter",
        "chain": copy.deepcopy(BUGFIX_METHOD_CHAIN),
        "wuyong_overrides": list(METHOD_PLAN_WUYONG_OVERRIDES),
        "execution_claim": "not_executed",
    }


def enrich_route(result: dict[str, Any]) -> dict[str, Any]:
    enriched = copy.deepcopy(result)
    primary = str(enriched.get("primary_route_id") or "")
    enriched["method_plan"] = method_plan(primary)
    if primary == "bugfix":
        for field in ("optional_skills", "conditional_pending_skills"):
            values = list(enriched.get(field) or [])
            if "wuyong-external-capability-adapter" not in values:
                values.append("wuyong-external-capability-adapter")
            enriched[field] = values
        refresh = getattr(BASE_ENGINE, "_refresh_route_module_fields", None)
        if callable(refresh):
            refresh(enriched)
    return enriched


def decide_route(**kwargs: Any) -> dict[str, Any]:
    return enrich_route(BASE_ENGINE.decide_route(**kwargs))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-text", default="")
    parser.add_argument("--selected-menu-item", default=None)
    parser.add_argument("--supervisor-requested", action="store_true")
    parser.add_argument("--task-no", default=None)
    parser.add_argument("--healthcheck-mode", default=None)
    parser.add_argument("--task-intent", default=None)
    parser.add_argument("--scaffold-authorized", action="store_true")
    parser.add_argument("--formal-execution-confirmed", action="store_true")
    parser.add_argument("--worktree-authorized", action="store_true")
    parser.add_argument("--publish-authorized", action="store_true")
    args = parser.parse_args()
    print(json.dumps(decide_route(**vars(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
