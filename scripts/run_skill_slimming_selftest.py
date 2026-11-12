#!/usr/bin/env python3
# Generated working copy: scripts/run_skill_slimming_selftest.py
"""Source of truth for the generated GPT-5.6 Wizard slimming selftest."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
WIZARD_ROOT = ROOT / "wuyong-task-wizard"
SKILL_REGISTRY = ROOT / "wuyong-skill-versions.md"
MODULE_REGISTRY = WIZARD_ROOT / "internal-modules" / "registry.json"
WIZARD_SKILL = WIZARD_ROOT / "SKILL.md"
LOADER_PATH = WIZARD_ROOT / "scripts" / "internal_module_loader.py"
REMOVED_PUBLIC = {
    "wuyong-check-version",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
}
REMOVED_MODULES = {
    "wuyong-ci-adapter",
    "wuyong-closeout-sync",
    "wuyong-codereview",
    "wuyong-context-budgeter",
    "wuyong-correction-memory",
    "wuyong-environment-doctor",
    "wuyong-evidence-guardian",
    "wuyong-external-reference-intake",
    "wuyong-frontend-business-map",
    "wuyong-habit",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-hmex-intake",
    "wuyong-interface-designer",
    "wuyong-knowledge-distiller",
    "wuyong-knowledge-router",
    "wuyong-operation-guardrails",
    "wuyong-runtime-execution",
    "wuyong-runtime-foundation",
    "wuyong-runtime-trace",
    "wuyong-skill-auditor",
    "wuyong-slice-contract",
    "wuyong-task-playdown",
    "wuyong-testcase-normalizer",
    "wuyong-vertical-slice-planner",
}
WIZARD_REQUIRED_TERMS = (
    "minimum_model_class: strong-agentic-coding-model",
    "gpt-5.6-sol",
    "Instruction Analysis",
    "Risk Classification",
    "Authorization Boundary",
    "Optional Runtime Admission",
    "Verification Gate",
    "Final Reporting",
    "default_execution: direct",
    "managed_runtime_only_when_needed: true",
    "default_user_interactions: 0",
    "max_user_interactions_per_task: 10",
    "scope_lock_required_for_writes: true",
    "high_risk_policy_gate: true",
    "completion_authority: verification_gate",
    "publish_requires_explicit_authorization: true",
)
WIZARD_FORBIDDEN_TERMS = (
    "supervisor prompt",
    "worker one-shot prompt",
    "maker/checker",
    "habit profile",
    "固定 Agent cohort",
    "普通 Bug 调试教程",
    "普通测试类型教程",
)
DIRECT_ROUTES = (
    "healthcheck",
    "bugfix",
    "code-analysis",
    "direct-task",
    "takeover",
    "direct-execution",
)


def load_skill_registry() -> dict[str, Any]:
    text = SKILL_REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match is None:
        raise ValueError("wuyong-skill-versions.md missing fenced JSON registry")
    return json.loads(match.group(1))


def load_loader() -> Any:
    spec = importlib.util.spec_from_file_location("slimming_loader", LOADER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {LOADER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate() -> list[str]:
    problems: list[str] = []
    registry = load_skill_registry()
    skill_rows = registry.get("skills", [])
    skill_names = {
        str(item.get("name") or "")
        for item in skill_rows
        if isinstance(item, dict)
    }
    if registry.get("registry_scope") != "public_installable_skills":
        problems.append("public skill registry_scope must be public_installable_skills")
    if "" in skill_names or len(skill_names) != len(skill_rows):
        problems.append("public installable skill names must be non-empty and unique")
    if registry.get("installable_skill_count") != len(skill_names):
        problems.append("installable_skill_count must match the canonical skill rows")
    if registry.get("discoverable_skill_count") != registry.get("installable_skill_count"):
        problems.append(
            "legacy discoverable_skill_count compatibility alias must match installable_skill_count"
        )
    if registry.get("public_entry") not in skill_names:
        problems.append("public_entry must name one canonical installable skill")

    internal = json.loads(MODULE_REGISTRY.read_text(encoding="utf-8"))
    module_rows = internal.get("modules", [])
    module_names = {
        str(item.get("module_id") or "")
        for item in module_rows
        if isinstance(item, dict)
    }
    if "" in module_names or len(module_names) != len(module_rows):
        problems.append("internal module ids must be non-empty and unique")
    if internal.get("internal_module_count") != len(module_names):
        problems.append("internal_module_count must match the canonical module rows")

    for name in REMOVED_PUBLIC:
        if (ROOT / name).exists():
            problems.append(f"retired public Skill directory still exists: {name}")
        if name in skill_names:
            problems.append(f"retired public Skill remains registered: {name}")
    for name in REMOVED_MODULES:
        if (WIZARD_ROOT / "internal-modules" / name).exists():
            problems.append(f"retired routed Module directory still exists: {name}")
        if name in module_names:
            problems.append(f"retired routed Module remains registered: {name}")

    wizard = WIZARD_SKILL.read_text(encoding="utf-8")
    for term in WIZARD_REQUIRED_TERMS:
        if term not in wizard:
            problems.append(f"Wizard missing minimal contract term: {term}")
    folded = wizard.casefold()
    for term in WIZARD_FORBIDDEN_TERMS:
        if term.casefold() in folded:
            problems.append(f"Wizard retains retired methodology term: {term}")
    if len(wizard.splitlines()) > 160:
        problems.append(f"Wizard must remain concise; found {len(wizard.splitlines())} lines")

    loader = load_loader()
    for route in DIRECT_ROUTES:
        result = loader.command_route(WIZARD_ROOT, route)
        if result.get("loaded_module_count") != 0:
            problems.append(f"{route}: ordinary route loads a registered Module")
        if result.get("module_bodies_loaded") != 0:
            problems.append(f"{route}: ordinary route loads a Module body")

    foundation = WIZARD_ROOT / "internal-runtime" / "foundation"
    if not foundation.is_dir():
        problems.append("deterministic internal foundation package is missing")
    if (foundation / "MODULE.md").exists():
        problems.append("internal foundation package must not remain a routed Module")
    return problems


def main() -> int:
    try:
        problems = validate()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        problems = [str(exc)]
    if problems:
        print("FAIL skill-slimming-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS skill-slimming-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
