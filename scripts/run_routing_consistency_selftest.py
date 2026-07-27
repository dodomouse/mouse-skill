#!/usr/bin/env python3
"""Check strong-model routing docs and executable route metadata."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
ROUTES = (
    "healthcheck",
    "bugfix",
    "code-analysis",
    "small-task",
    "large-playdown",
    "takeover",
    "project-init",
)
RETIRED_PROVIDER_WORD = "super" + "powers"
REMOVED_CAPABILITIES = (
    "wuyong-bugfix-discipline",
    "wuyong-diagnose-loop",
    "wuyong-tdd-slice",
    "wuyong-change-impact-reviewer",
    "wuyong-verification-orchestrator",
    "wuyong-optimize-test",
)
REMOVED_PROVIDER_MARKERS = (
    "TRUSTED_" + "SUPER" + "POWERS",
    RETIRED_PROVIDER_WORD + "@openai-curated",
    RETIRED_PROVIDER_WORD + "_enabled",
    RETIRED_PROVIDER_WORD + "_required",
    "Method" + "Invocation",
    "with-" + RETIRED_PROVIDER_WORD,
    "check-" + RETIRED_PROVIDER_WORD,
    "plan-" + RETIRED_PROVIDER_WORD + "-install",
)


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def run_selftest(root: Path = ROOT) -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    routing_path = root / "wuyong-task-wizard" / "references" / "routing-matrix.md"
    coverage_path = root / "wuyong-task-wizard" / "references" / "internal-skill-coverage.md"
    legacy_path = root / "wuyong-task-wizard" / "references" / "legacy-input-normalization.md"
    route_engine_path = root / "scripts" / "wuyong_route_engine.py"
    root_parser_path = root / "scripts" / "parse_task_wizard_activation.py"
    packaged_parser_path = root / "wuyong-task-wizard" / "scripts" / "parse_task_wizard_activation.py"
    project_init_selftest_path = root / "scripts" / "run_project_init_routing_selftest.py"
    required = (
        routing_path,
        coverage_path,
        legacy_path,
        route_engine_path,
        root_parser_path,
        packaged_parser_path,
        project_init_selftest_path,
    )
    for path in required:
        if not path.is_file():
            problems.append(f"missing file: {path.relative_to(root).as_posix()}")
    if problems:
        return {"status": "FAIL", "problems": problems, "warnings": warnings}

    routing = routing_path.read_text(encoding="utf-8")
    coverage = coverage_path.read_text(encoding="utf-8")
    legacy = legacy_path.read_text(encoding="utf-8")
    engine = route_engine_path.read_text(encoding="utf-8")
    parser = root_parser_path.read_text(encoding="utf-8")
    combined_docs = "\n".join((routing, coverage, legacy))
    execution_sources = "\n".join((engine, parser))

    model_markers = (
        "minimum_model_class: strong-agentic-coding-model",
        "gpt-5.6-sol",
        "stronger-successor-models",
        "weak_model_compatibility: best-effort",
    )
    for marker in model_markers:
        if marker not in routing:
            problems.append(f"routing metadata missing: {marker}")

    for marker in (
        "startup_references_loaded: 0",
        "default_runtime_artifacts: none",
        "default_user_confirmations: 0",
        "default_user_interactions: 0",
        "max_user_interactions_per_task: 10",
        "dominant_safe_option: auto_resolve",
        "plan_output_required: false",
        "Direct Execution",
        "Managed Workflow",
        "Verification Gate",
        "required_route_skills: []",
    ):
        if marker not in combined_docs:
            problems.append(f"strong-model routing contract missing: {marker}")

    for route in ROUTES:
        if not any(line.startswith(f"| `{route}` |") for line in routing.splitlines()):
            problems.append(f"routing matrix missing row: {route}")

    for marker in (
        "legacy_request: superpowers",
        "normalized_to: wizard-strict-execution",
        "external_provider_called: false",
        "Superpowers 支持已移除",
    ):
        if marker not in legacy:
            problems.append(f"legacy normalization contract missing: {marker}")

    for marker in REMOVED_CAPABILITIES + REMOVED_PROVIDER_MARKERS:
        if marker in execution_sources:
            problems.append(f"executable routing source retains removed marker: {marker}")
    for marker in REMOVED_CAPABILITIES:
        if marker in combined_docs:
            problems.append(f"routing docs retain removed capability: {marker}")

    removed_paths = (
        "scripts/wuyong_method_route_bridge.py",
        "test/test_external_method_adapter.py",
        f"test/test_{RETIRED_PROVIDER_WORD}_route_contract.py",
        f"test/test_{RETIRED_PROVIDER_WORD}_bridge_contract.py",
        "wuyong-task-wizard/schemas/wuyong-method-invocation.schema.json",
    )
    for relative in removed_paths:
        if (root / relative).exists():
            problems.append(f"removed provider path still exists: {relative}")

    if root_parser_path.read_bytes() != packaged_parser_path.read_bytes():
        problems.append("root and packaged activation parsers differ")
    if "blocked-control-plane-removed" not in coverage + legacy + engine:
        problems.append("removed Supervisor compatibility marker is missing")
    if "single-agent-when-real-subagent-unavailable" not in engine:
        problems.append("route engine lacks automatic single-agent delegation fallback")
    for marker in (
        "route: project-init",
        "internal_module: wuyong-task-init",
        "task_init_action: initialize | refresh | validate",
        "project_mode: existing-project | greenfield-project",
        "wuyong-code-map",
        "wuyong-business-map",
    ):
        if marker not in routing:
            problems.append(f"project-init routing contract missing: {marker}")
    for marker in (
        '"project-init"',
        '"wuyong-task-init"',
        '"task_init_action"',
        '"project_mode"',
        '"interaction_policy"',
        '"decision_policy"',
        '"maximum": MAX_USER_INTERACTIONS_PER_TASK',
        '"technical_choice": "agent_decides"',
    ):
        if marker not in engine:
            problems.append(f"project-init executable routing marker missing: {marker}")
    if '"max_iterations"' in engine:
        problems.append(
            "route engine must not reuse Managed Workflow max_iterations as an interaction counter"
        )

    return {
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "warnings": warnings,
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
        for warning in result["warnings"]:
            print(f"warning: {warning}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
