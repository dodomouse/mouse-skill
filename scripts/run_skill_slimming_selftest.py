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
EXPECTED_SKILLS = {
    "wuyong-business-map",
    "wuyong-business-knowledge",
    "wuyong-code-map",
    "wuyong-architecture",
    "wuyong-task-resume",
    "wuyong-task-wizard",
    "wuyong-workflow-runtime",
}
EXPECTED_MODULES = {
    "wuyong-artifact-provenance",
    "wuyong-chrome-access",
    "wuyong-diagram-designer",
    "wuyong-policy-enforcer",
    "wuyong-skill-maintenance",
    "wuyong-task-context",
    "wuyong-task-init",
    "wuyong-verification-gate",
}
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
    skill_names = {
        str(item.get("name") or "")
        for item in registry.get("skills", [])
        if isinstance(item, dict)
    }
    if skill_names != EXPECTED_SKILLS:
        problems.append(
            f"discoverable skills mismatch: expected={sorted(EXPECTED_SKILLS)!r}, "
            f"actual={sorted(skill_names)!r}"
        )
    if registry.get("discoverable_skill_count") != len(EXPECTED_SKILLS):
        problems.append("discoverable_skill_count must be 7")

    internal = json.loads(MODULE_REGISTRY.read_text(encoding="utf-8"))
    module_names = {
        str(item.get("module_id") or "")
        for item in internal.get("modules", [])
        if isinstance(item, dict)
    }
    if module_names != EXPECTED_MODULES:
        problems.append(
            f"internal modules mismatch: expected={sorted(EXPECTED_MODULES)!r}, "
            f"actual={sorted(module_names)!r}"
        )
    if internal.get("internal_module_count") != len(EXPECTED_MODULES):
        problems.append("internal_module_count must be 8")

    for name in REMOVED_PUBLIC:
        if (ROOT / name).exists():
            problems.append(f"retired public Skill directory still exists: {name}")
    for name in REMOVED_MODULES:
        if (WIZARD_ROOT / "internal-modules" / name).exists():
            problems.append(f"retired routed Module directory still exists: {name}")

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
