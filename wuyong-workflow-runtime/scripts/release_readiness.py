#!/usr/bin/env python3
"""Release readiness checks for the Workflow Runtime 2.3 contract."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


SKILL_DIR = Path(__file__).resolve().parent.parent
ROOT = SKILL_DIR.parent
EXPECTED_VERSION = "2.3"
MARKER = "workflow-runtime-release-readiness-v2"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(read_text(path))


def registry_version() -> str:
    text = read_text(ROOT / "wuyong-skill-versions.md")
    match = re.search(r"```json\n(.*?)\n```", text, re.S)
    if not match:
        return ""
    payload = json.loads(match.group(1))
    for item in payload.get("skills", []):
        if item.get("name") == "wuyong-workflow-runtime":
            return str(item.get("version", ""))
    return ""


def marker_check(text: str, markers: tuple[str, ...]) -> list[str]:
    return [marker for marker in markers if marker not in text]


def main() -> int:
    problems: list[str] = []
    version = read_text(SKILL_DIR / "VERSION").strip()
    capability = load_json(SKILL_DIR / "skill.capability.json")
    capability_version = str(capability.get("skill", {}).get("version", ""))

    for name, actual in (
        ("VERSION", version),
        ("version registry", registry_version()),
        ("capability version", capability_version),
    ):
        if actual != EXPECTED_VERSION:
            problems.append(f"{name}: expected={EXPECTED_VERSION} actual={actual}")

    skill_text = read_text(SKILL_DIR / "SKILL.md")
    missing_skill = marker_check(
        skill_text,
        (
            "普通只读分析、healthcheck、单 bug",
            "delegation_decision: single_agent_fallback",
            "real_parallel_required=true",
            "max_iterations: 10",
            "same_failure_limit: 3",
            "no_progress_limit: 2",
            "failure fingerprint",
            "unknown-outcome reconciliation",
            "evidence links",
            "completion_authority: Verification Gate",
        ),
    )
    if missing_skill:
        problems.append("SKILL.md missing: " + ", ".join(missing_skill))

    readme_text = read_text(SKILL_DIR / "README.md")
    missing_readme = marker_check(
        readme_text,
        (
            "当前版本：`2.3`",
            "Direct Execution 不进入 Workflow Admission",
            "max_iterations: 10",
            "same_failure_limit: 3",
            "no_progress_limit: 2",
            "Failure Fingerprint",
            "Unknown Outcome Reconciliation",
            "Evidence Links",
            "delegation_decision: single_agent_fallback",
            "real_parallel_required: true",
        ),
    )
    if missing_readme:
        problems.append("README.md missing: " + ", ".join(missing_readme))

    wizard_text = read_text(ROOT / "wuyong-task-wizard" / "SKILL.md")
    missing_wizard = marker_check(
        wizard_text,
        (
            "### Direct Execution",
            "### Managed Workflow",
            "不进入 Managed Workflow",
            "max_iterations: 10",
            "same_failure_limit: 3",
            "no_progress_limit: 2",
            "completion_authority: verification-gate",
        ),
    )
    if missing_wizard:
        problems.append("Wizard contract missing: " + ", ".join(missing_wizard))

    routing = capability.get("routing", {})
    direct_activation = routing.get("direct_activation", {})
    if capability.get("skill", {}).get("public_entry") is not False:
        problems.append("capability public_entry must be false")
    if routing.get("public_modifier") is not True:
        problems.append("capability public_modifier must be true")
    if direct_activation.get("normalization_target") != "task-wizard+route_modifier=workflow-runtime":
        problems.append("capability normalization_target is stale")

    required_paths = (
        SKILL_DIR / "scripts" / "workflow_wizard_bridge.py",
        SKILL_DIR / "scripts" / "workflow_pattern_compiler.py",
        SKILL_DIR / "scripts" / "workflow_orchestrator.py",
        SKILL_DIR / "scripts" / "autonomous_dispatcher.py",
        SKILL_DIR / "scripts" / "autonomous_loop.py",
        ROOT
        / "wuyong-task-wizard"
        / "internal-modules"
        / "wuyong-runtime-foundation"
        / "MODULE.md",
    )
    missing_paths = [path.relative_to(ROOT).as_posix() for path in required_paths if not path.is_file()]
    if missing_paths:
        problems.append("missing runtime path: " + ", ".join(missing_paths))

    result = {
        "marker": MARKER,
        "expected_version": EXPECTED_VERSION,
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
