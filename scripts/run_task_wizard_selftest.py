#!/usr/bin/env python3
"""Validate the minimal strong-model Wizard and legacy normalization contract."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent.parent
WIZARD = ROOT / "wuyong-task-wizard"
SIX_RESPONSIBILITIES = (
    "Instruction Analysis",
    "Risk Classification",
    "Authorization Boundary",
    "Optional Runtime Admission",
    "Verification Gate",
    "Final Reporting",
)
CORE_CONTRACT = (
    "default_execution: direct",
    "managed_runtime_only_when_needed: true",
    "default_user_interactions: 0",
    "max_user_interactions_per_task: 10",
    "scope_lock_required_for_writes: true",
    "high_risk_policy_gate: true",
    "completion_authority: verification_gate",
    "publish_requires_explicit_authorization: true",
)
DIRECT_MINIMAL_LOAD = (
    "runtime_modules_loaded: 0",
    "runtime_artifacts_created: wizard-session-pair-if-available",
    "task_id_created: false",
    "task_context_loaded: false",
    "workflow_loaded: false",
    "context_persistence: bounded-wizard-session",
    "session_retention: newest-3",
    "startup_references_loaded: 0",
)
LEGACY_ALIASES = (
    "wuyong-habit-ultra",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-loop-task",
)


def load_parser():
    path = WIZARD / "scripts" / "parse_task_wizard_activation.py"
    spec = importlib.util.spec_from_file_location("wizard_activation_selftest", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load activation parser: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_selftest(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(path)],
        cwd=str(ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=60,
    )


def main() -> int:
    problems: list[str] = []
    wizard_text = (WIZARD / "SKILL.md").read_text(encoding="utf-8")
    alias_payload = json.loads(
        (WIZARD / "internal-modules" / "legacy-invocation-map.json").read_text(
            encoding="utf-8"
        )
    )
    aliases = alias_payload.get("legacy_aliases") or {}

    for marker in (*SIX_RESPONSIBILITIES, *CORE_CONTRACT, *DIRECT_MINIMAL_LOAD):
        if marker not in wizard_text:
            problems.append(f"Wizard missing minimal contract marker: {marker}")

    template_dir = WIZARD / "templates"
    unexpected_templates = (
        sorted(path.name for path in template_dir.iterdir())
        if template_dir.exists()
        else []
    )
    if unexpected_templates:
        problems.append(f"Wizard retains method templates: {unexpected_templates}")

    for alias in LEGACY_ALIASES:
        record = aliases.get(alias)
        if not isinstance(record, dict):
            problems.append(f"legacy alias missing: {alias}")
            continue
        if record.get("load_components") != []:
            problems.append(f"legacy alias loads components: {alias}")
        if record.get("create_runtime_artifact") is not False:
            problems.append(f"legacy alias creates runtime artifact: {alias}")
        if record.get("user_confirmation") is not False:
            problems.append(f"legacy alias requires confirmation: {alias}")

    parser = load_parser()
    direct = parser.parse_activation_text("$wuyong-task-wizard 修复单文件")
    if direct.get("requested_modifiers") != []:
        problems.append("ordinary Direct Execution unexpectedly selected a modifier")
    if direct.get("runtime_artifact_created") is not False:
        problems.append("activation parsing unexpectedly created a runtime artifact")
    for alias in LEGACY_ALIASES:
        result = parser.parse_activation_text(f"${alias} 修复问题")
        if alias not in (result.get("legacy_aliases") or []):
            problems.append(f"parser did not normalize legacy alias: {alias}")
        if result.get("runtime_artifact_created") is not False:
            problems.append(f"parser created artifact during alias normalization: {alias}")
        records = result.get("normalization_records") or []
        if any(record.get("loaded_components") for record in records):
            problems.append(f"parser loaded retired component: {alias}")

    loop = parser.parse_activation_text("$wuyong-loop-task 修复问题")
    if "bounded-recovery" not in (loop.get("requested_modifiers") or []):
        problems.append("loop alias did not normalize to bounded-recovery")
    if loop.get("runtime") != "wuyong-workflow-runtime":
        problems.append("loop alias did not select workflow runtime")

    selftests = (
        (
            "Lieflat offline diagnostics",
            ROOT / "wuyong-less-ai-tone" / "scripts" / "lieflat_selftest.py",
        ),
        (
            "Less AI tone routing",
            ROOT / "scripts" / "run_less_ai_tone_routing_selftest.py",
        ),
        (
            "Less AI tone",
            ROOT / "wuyong-less-ai-tone" / "scripts" / "selftest.py",
        ),
        (
            "Agent Map Context",
            WIZARD / "internal-runtime" / "agent-context" / "selftest.py",
        ),
        (
            "Wizard Session Store",
            WIZARD / "internal-runtime" / "session-store" / "selftest.py.source",
        ),
    )
    for label, path in selftests:
        completed = run_selftest(path)
        if completed.returncode != 0:
            problems.append(
                f"{label} selftest failed: "
                + (completed.stderr or completed.stdout)[-1000:]
            )

    if problems:
        print("FAIL task-wizard-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(
        "PASS task-wizard-selftest: six responsibilities, Direct bounded session, "
        "Agent Map Context, legacy aliases"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
