#!/usr/bin/env python3
"""Validate the minimal strong-model Wizard entry contract."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    managed = (ROOT / "wuyong-task-wizard" / "references" / "managed-workflow-trigger.md").read_text(encoding="utf-8")
    delegation = (ROOT / "wuyong-task-wizard" / "references" / "temporary-delegation.md").read_text(encoding="utf-8")
    problems: list[str] = []

    required = (
        "minimum_model_class: strong-agentic-coding-model",
        "default_execution: direct",
        "managed_runtime_only_when_needed: true",
        "default_user_interactions: 0",
        "max_user_interactions_per_task: 10",
        "scope_lock_required_for_writes: true",
        "high_risk_policy_gate: true",
        "completion_authority: verification_gate",
        "publish_requires_explicit_authorization: true",
        "Instruction Analysis",
        "Risk Classification",
        "Authorization Boundary",
        "Optional Runtime Admission",
        "Verification Gate",
        "Final Reporting",
        "Direct Execution",
        "Managed Workflow",
    )
    for marker in required:
        if marker not in wizard:
            problems.append(f"missing minimal Wizard marker {marker}")

    if "managed-workflow-trigger.md" not in wizard:
        problems.append("missing conditional Managed Workflow pointer")
    for marker in ("codex_context", "codex_artifact"):
        if marker not in managed or marker not in delegation:
            problems.append(f"missing branch-local Wizard marker {marker}")

    forbidden = (
        "default public menu exactly 6",
        "selected_menu_item: one of 1-8",
        "selected_menu_item: one of 1-6",
        "public_menu_count:",
        "selected_route_source",
        "not_applicable_menu_removed",
        "prompt-packs/task-wizard.md",
    )
    for marker in forbidden:
        if marker in wizard:
            problems.append(f"obsolete menu or prompt-pack marker remains {marker}")

    if problems:
        print("FAIL task-wizard-root-init-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS task-wizard-root-init-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
