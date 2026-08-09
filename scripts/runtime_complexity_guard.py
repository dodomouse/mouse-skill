#!/usr/bin/env python3
"""Static regression guard for retired deterministic-runtime architecture.

The guard deliberately checks architectural invariants and call sites instead
of imposing a fragile absolute LOC ceiling.  It is safe to run on protected
Windows workspaces because canonical UTF-8 ``.source`` files are preferred.
"""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]

PRODUCTION_SOURCES = (
    "wuyong-task-wizard/internal-runtime/scope-lock/git_scope.py.source",
    "wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py.source",
    "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_runtime.py.source",
    "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/trusted_command_runner.py.source",
    "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_gate_core.py.source",
    "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_gate_runtime.py",
    "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/policy_engine.py.source",
    "wuyong-workflow-runtime/scripts/autonomous_loop.py.source",
    "wuyong-workflow-runtime/scripts/workflow_orchestrator.py.source",
    "wuyong-workflow-runtime/scripts/autonomous_workflow_bridge.py.source",
    "wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py.source",
    "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/project_context_snapshot.py.source",
    "wuyong-task-resume/scripts/resume_task.py.source",
)

FORBIDDEN_REINTRODUCTIONS = (
    "authorize_dirty_waiver",
    "authorize_path",
    "authorize_expansion",
    "decision_session",
    "route_admission_capability_required",
    "branch_switch_authorized",
    "desktop_input_authorized",
    "authorize-dirty-waiver",
    "authorize-path",
    "authorize-expansion",
    "decision-session",
    "route-admission-capability-required",
    "branch-switch-authorized",
    "desktop-input-authorized",
)


def _text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _function_metrics(relative: str) -> list[dict[str, Any]]:
    tree = ast.parse(_text(relative), filename=relative)
    metrics: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls: list[str] = []
        literals: list[str] = []
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                target = child.func
                if isinstance(target, ast.Name):
                    calls.append(target.id)
                elif isinstance(target, ast.Attribute):
                    calls.append(target.attr)
            elif isinstance(child, ast.Constant) and isinstance(child.value, str):
                literals.append(child.value)
        metrics.append({"function": node.name, "calls": calls, "literals": literals})
    return metrics


def _count_calls(metrics: Iterable[dict[str, Any]], names: set[str]) -> int:
    return sum(call in names for item in metrics for call in item["calls"])


def collect() -> dict[str, Any]:
    missing = [path for path in PRODUCTION_SOURCES if not (ROOT / path).is_file()]
    existing = [path for path in PRODUCTION_SOURCES if (ROOT / path).is_file()]
    obsolete_capability_mirrors = sorted(
        path.relative_to(ROOT).as_posix()
        for path in ROOT.glob("wuyong-*/skill.capability.json.source")
    )
    forbidden_hits: list[dict[str, Any]] = []
    for relative in existing:
        source = _text(relative)
        for token in FORBIDDEN_REINTRODUCTIONS:
            if token in source:
                forbidden_hits.append({"file": relative, "token": token})

    scope_path = "wuyong-task-wizard/internal-runtime/scope-lock/git_scope.py.source"
    verification_path = (
        "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/"
        "verification_runtime.py.source"
    )
    scope_metrics = _function_metrics(scope_path)
    verification_sources = (
        verification_path,
        "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_gate_core.py.source",
    )
    verification_metrics = [
        metric
        for relative in verification_sources
        for metric in _function_metrics(relative)
    ]
    scope_scan_functions = sorted(
        item["function"]
        for item in scope_metrics
        if "_run_git" in item["calls"]
        and any(value in {"status", "ls-files", "diff"} for value in item["literals"])
    )
    migration_call_sites = _count_calls(scope_metrics, {"_migrate_legacy_scope_session"})
    verification_hot_metrics = [
        item for item in verification_metrics if item["function"] == "_execute"
    ]
    verification_scope_reinterpretations = _count_calls(
        verification_hot_metrics, {"evaluate_scope_lock", "calculate_actual_diff"}
    )
    gate_fallback_evaluators = _count_calls(
        _function_metrics(verification_sources[1]), {"evaluate_scope_lock"}
    )
    gate_runtime_path = (
        "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/"
        "verification_gate_runtime.py"
    )
    gate_runtime_text = _text(gate_runtime_path)
    gate_runtime_functions = {
        item["function"] for item in _function_metrics(gate_runtime_path)
    }
    gate_runtime_is_thin = (
        "verification_gate_core.py" in gate_runtime_text
        and not gate_runtime_functions.intersection(
            {"evaluate_verification_gate", "_command_records", "_evidence_records"}
        )
    )
    contracts = {
        "all_mandatory_sources_present": not missing,
        "no_retired_authorization_architecture": not forbidden_hits,
        "verification_consumes_canonical_scope_audit": (
            verification_scope_reinterpretations == 0
            and gate_fallback_evaluators == 1
        ),
        "legacy_migration_has_single_loader_entry": migration_call_sites == 1,
        "scope_full_scan_surface_bounded": len(scope_scan_functions) <= 4,
        "verification_gate_runtime_is_thin_loader": gate_runtime_is_thin,
        "no_obsolete_capability_source_mirrors": not obsolete_capability_mirrors,
    }

    return {
        "status": "pass" if all(contracts.values()) else "fail",
        "missing_mandatory_sources": missing,
        "forbidden_reintroductions": forbidden_hits,
        "obsolete_capability_source_mirrors": obsolete_capability_mirrors,
        "metrics": {
            "scope_full_git_scan_functions": scope_scan_functions,
            "scope_full_git_scan_function_count": len(scope_scan_functions),
            "session_migration_call_sites": migration_call_sites,
            "verification_scope_reinterpretation_calls": verification_scope_reinterpretations,
            "gate_untrusted_fallback_evaluator_calls": gate_fallback_evaluators,
            "production_source_files": len(existing),
            "canonical_runtime_loc": sum(_text(path).count("\n") + 1 for path in existing),
            "obsolete_capability_source_mirror_count": len(obsolete_capability_mirrors),
        },
        "contracts": contracts,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args()
    result = collect()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(result["status"])
        for key, value in result["metrics"].items():
            print(f"{key}: {value}")
        for hit in result["forbidden_reintroductions"]:
            print(f"forbidden: {hit['file']} -> {hit['token']}")
        for path in result["obsolete_capability_source_mirrors"]:
            print(f"obsolete capability mirror: {path}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
