#!/usr/bin/env python3
"""Attach provider-neutral native-first method metadata to wizard routes."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any


BASE_ENGINE_PATH = Path(__file__).resolve().with_name("wuyong_route_engine.py")

METHOD_PLAN_WUYONG_OVERRIDES = [
    "risk-driven Policy Decision",
    "Path Boundary",
    "lightweight Test Oracle",
    "Runtime Observation Contract for runtime claims",
    "artifact-root-only raw evidence when persistence is required",
    "Verification Gate completion authority",
    "no implicit commit/push/branch/worktree",
]

NATIVE_ROUTE_CHAINS: dict[str, list[dict[str, str]]] = {
    "bugfix": [
        {"phase": "debugging", "native_module": "wuyong-diagnose-loop"},
        {"phase": "implementation", "native_module": "wuyong-bugfix-discipline"},
        {"phase": "verification", "native_module": "wuyong-verification-orchestrator"},
    ],
    "small-task": [
        {"phase": "planning", "native_module": "wuyong-vertical-slice-planner"},
        {"phase": "implementation", "native_module": "native-codex"},
        {"phase": "verification", "native_module": "wuyong-verification-orchestrator"},
    ],
    "large-playdown": [
        {"phase": "planning", "native_module": "wuyong-vertical-slice-planner"},
        {"phase": "execution", "native_module": "wuyong-task-playdown"},
        {"phase": "verification", "native_module": "wuyong-verification-orchestrator"},
    ],
    "code-analysis": [
        {"phase": "analysis", "native_module": "native-codex"},
        {"phase": "verification", "native_module": "wuyong-verification-orchestrator"},
    ],
    "healthcheck": [
        {"phase": "verification", "native_module": "wuyong-verification-orchestrator"},
    ],
}

SUPERPOWERS_PHASE_SKILLS = {
    "debugging": "superpowers:systematic-debugging",
    "implementation": "superpowers:test-driven-development",
    "planning": "superpowers:writing-plans",
    "execution": "superpowers:executing-plans",
    "analysis": "superpowers:systematic-debugging",
    "verification": "superpowers:verification-before-completion",
}


def _load_base_engine():
    spec = importlib.util.spec_from_file_location("wuyong_route_engine_base", BASE_ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {BASE_ENGINE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


BASE_ENGINE = _load_base_engine()


def method_plan(
    primary_route_id: str,
    *,
    user_text: str = "",
    superpowers_enabled: bool = False,
) -> dict[str, Any]:
    selected_by_text, strict = BASE_ENGINE._superpowers_selection(user_text)
    selected = bool(selected_by_text or superpowers_enabled)
    native_chain = copy.deepcopy(NATIVE_ROUTE_CHAINS.get(primary_route_id, []))
    chain: list[dict[str, Any]] = []
    for item in native_chain:
        planned = dict(item)
        planned["execution_authority"] = "native-codex"
        if selected:
            planned["provider_skill"] = SUPERPOWERS_PHASE_SKILLS.get(
                item["phase"],
                "superpowers:using-superpowers",
            )
            planned["invocation_status"] = "host-resolution-required"
        chain.append(planned)
    selection_status = "external-selected" if selected else "native-primary"
    return {
        "schema_version": "2.0",
        "selection_status": selection_status,
        "default_method_provider": "native-codex",
        "external_method_provider_policy": "explicit-or-opt-in",
        "provider_id": "superpowers" if selected else "native-codex",
        "external_provider_selected": selected,
        "adapter_module": "wuyong-external-capability-adapter" if selected else "",
        "unavailable_policy": "block" if strict else "native-fallback",
        "chain": chain,
        "wuyong_overrides": list(METHOD_PLAN_WUYONG_OVERRIDES),
        "execution_claim": "not_executed",
    }


def enrich_route(
    result: dict[str, Any],
    *,
    user_text: str = "",
    superpowers_enabled: bool = False,
) -> dict[str, Any]:
    enriched = copy.deepcopy(result)
    primary = str(enriched.get("primary_route_id") or "")
    plan = method_plan(
        primary,
        user_text=user_text,
        superpowers_enabled=superpowers_enabled,
    )
    enriched["method_plan"] = plan
    if plan["external_provider_selected"]:
        values = list(enriched.get("optional_skills") or [])
        if "wuyong-external-capability-adapter" not in values:
            values.append("wuyong-external-capability-adapter")
        enriched["optional_skills"] = values
        refresh = getattr(BASE_ENGINE, "_refresh_route_module_fields", None)
        if callable(refresh):
            refresh(enriched)
    return enriched


def decide_route(**kwargs: Any) -> dict[str, Any]:
    routed = dict(kwargs)
    superpowers_enabled = bool(routed.pop("superpowers_enabled", False))
    user_text = str(routed.get("user_text") or "")
    return enrich_route(
        BASE_ENGINE.decide_route(**routed),
        user_text=user_text,
        superpowers_enabled=superpowers_enabled,
    )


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
    parser.add_argument("--superpowers-enabled", action="store_true")
    args = parser.parse_args()
    print(json.dumps(decide_route(**vars(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
