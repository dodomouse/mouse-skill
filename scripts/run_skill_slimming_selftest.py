#!/usr/bin/env python3
"""Validate the strong-model Wizard slimming contract."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SKILL_REGISTRY = ROOT / "wuyong-skill-versions.md"
MODULE_REGISTRY = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"
WIZARD_SKILL = ROOT / "wuyong-task-wizard" / "SKILL.md"

EXPECTED_SKILLS = {
    "wuyong-business-map",
    "wuyong-check-version",
    "wuyong-code-map",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
    "wuyong-task-resume",
    "wuyong-task-wizard",
    "wuyong-workflow-runtime",
}
REMOVED_MODULES = {
    "wuyong-bugfix-discipline",
    "wuyong-change-impact-reviewer",
    "wuyong-diagnose-loop",
    "wuyong-external-capability-adapter",
    "wuyong-tdd-slice",
    "wuyong-verification-orchestrator",
}
FORBIDDEN_ROOT_SKILLS = REMOVED_MODULES | {"wuyong-optimize-test"}
WIZARD_REQUIRED_TERMS = (
    "minimum_model_class: strong-agentic-coding-model",
    "gpt-5.6-sol",
    "weak_model_compatibility: best-effort",
    "Instruction Analysis",
    "Risk Classification",
    "Authorization Boundary",
    "Optional Runtime Admission",
    "Verification Gate",
    "Final Reporting",
    "Direct Execution",
    "Managed Workflow",
    "waived_by_user",
)
WIZARD_FORBIDDEN_TERMS = (
    "2～5 分钟",
)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_skill_registry() -> dict[str, Any]:
    text = SKILL_REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if match is None:
        raise ValueError("wuyong-skill-versions.md missing fenced JSON registry")
    payload = json.loads(match.group(1))
    if not isinstance(payload, dict):
        raise ValueError("skill registry must be an object")
    return payload


def validate() -> list[str]:
    problems: list[str] = []
    try:
        skill_registry = load_skill_registry()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return [f"cannot load skill registry: {exc}"]

    entries = skill_registry.get("skills")
    if not isinstance(entries, list):
        return ["skill registry skills must be an array"]
    registered_skills = {
        str(item.get("name") or "")
        for item in entries
        if isinstance(item, dict)
    }
    if registered_skills != EXPECTED_SKILLS:
        problems.append(
            "discoverable skills mismatch: "
            f"expected={sorted(EXPECTED_SKILLS)!r}, actual={sorted(registered_skills)!r}"
        )
    if skill_registry.get("discoverable_skill_count") != 8:
        problems.append("discoverable_skill_count must be 8")

    try:
        module_registry = load_json(MODULE_REGISTRY)
    except (OSError, json.JSONDecodeError) as exc:
        return problems + [f"cannot load internal module registry: {exc}"]
    modules = module_registry.get("modules")
    if not isinstance(modules, list):
        return problems + ["internal module registry modules must be an array"]
    module_ids = {
        str(item.get("module_id") or "")
        for item in modules
        if isinstance(item, dict)
    }
    if len(module_ids) != 30 or module_registry.get("internal_module_count") != 30:
        problems.append(
            f"internal module registry must contain 30 modules, found {len(module_ids)}"
        )
    residual_modules = sorted(module_ids & REMOVED_MODULES)
    if residual_modules:
        problems.append(f"removed internal modules remain registered: {residual_modules!r}")

    for name in sorted(FORBIDDEN_ROOT_SKILLS):
        if (ROOT / name).exists():
            problems.append(f"internalized/removed root skill directory remains: {name}")

    test_evidence_root = (
        ROOT / "wuyong-task-wizard" / "internal-runtime" / "test-evidence"
    )
    if not test_evidence_root.is_dir():
        problems.append(
            "Wizard internal Test Evidence tool is missing: "
            "wuyong-task-wizard/internal-runtime/test-evidence"
        )

    try:
        wizard_text = WIZARD_SKILL.read_text(encoding="utf-8")
    except OSError as exc:
        return problems + [f"cannot read Wizard SKILL.md: {exc}"]
    line_count = len(wizard_text.splitlines())
    if not 120 <= line_count <= 300:
        problems.append(f"Wizard SKILL.md must be 120..300 lines, found {line_count}")
    for term in WIZARD_REQUIRED_TERMS:
        if term not in wizard_text:
            problems.append(f"Wizard SKILL.md missing contract term: {term}")
    for term in WIZARD_FORBIDDEN_TERMS:
        if term in wizard_text:
            problems.append(f"Wizard SKILL.md contains obsolete term: {term}")

    return problems


def main() -> int:
    problems = validate()
    if problems:
        print("FAIL: strong-model skill slimming contract", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1
    print("PASS: strong-model skill slimming contract (8 skills, 30 modules)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
