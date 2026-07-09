#!/usr/bin/env python3
"""Negative and drift selftests for capability metadata tooling."""

from __future__ import annotations

import copy
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

import skill_capability_lib
from build_skill_capability_registry import run as run_build_registry
from run_routing_consistency_selftest import run_selftest as run_routing_selftest
from run_trigger_eval_selftest import run_selftest as run_trigger_selftest
from skill_capability_lib import CAPABILITY_FILENAME, stable_json, sync_capabilities, validate_capabilities


def base_capability(name: str, version: str, path: str, public_entry: bool = False) -> dict[str, Any]:
    return {
        "notes": {
            "human_summary": f"Synthetic capability for {name}.",
            "manual_review_required": False,
            "unknowns": [],
        },
        "metadata_sync": {
            "generated_fields": [
                "skill",
                "routing.references",
                "routing.templates",
                "routing.selftests",
                "validation.required_files",
                "validation.commands",
            ],
            "last_synced_at": "2026-05-09T00:00:00Z",
            "manual_fields": [
                "scheduling",
                "risk",
                "notes",
                "validation.trigger_eval_cases",
            ],
            "mode": "hybrid",
            "source_hashes": {},
            "sync_tool": "scripts/sync_skill_capabilities.py",
        },
        "risk": {
            "forbidden_operations": ["no destructive operation in synthetic fixture"],
            "may_access_credentials": False,
            "may_access_network": False,
            "may_commit": False,
            "may_push": False,
            "raw_evidence_policy": "none",
            "reads": ["synthetic-docs"],
            "requires_user_confirmation": [],
            "risk_level": "low",
            "runs_commands": False,
            "uses_git": False,
            "writes": [],
        },
        "routing": {
            "canonical_internal_name": name,
            "direct_activation": {
                "allowed": public_entry,
                "syntax": ["$wuyong-task-wizard <instruction>"] if public_entry else [],
                "reason": "synthetic public entry" if public_entry else "not directly activated; routed by wuyong-task-wizard",
            },
            "prompt_packs": [],
            "public_menu_visible": False,
            "references": [],
            "selftests": [],
            "templates": [],
            "wizard_branches": [],
        },
        "scheduling": {
            "activation_priority": "required" if public_entry else "internal-only",
            "compatible_skills": [],
            "conflicting_skills": [],
            "habit_mode_requirement": "none",
            "intent_signatures": [f"synthetic trigger for {name}"],
            "menu_branches": [],
            "when_not_to_use": [f"unrelated request for {name}"],
            "when_to_use": [f"use {name} in synthetic fixture"],
        },
        "schema_version": "1.0",
        "skill": {
            "name": name,
            "path": path,
            "public_entry": public_entry,
            "role": "public-entry" if public_entry else "internal-support",
            "source_of_truth": {
                "skill_md": f"{path}/SKILL.md",
                "version_file": f"{path}/VERSION",
                "version_registry": "wuyong-skill-versions.md",
            },
            "version": version,
        },
        "validation": {
            "commands": ["python3 scripts/validate_skill_capabilities.py"],
            "covered_by": ["synthetic capability selftest"],
            "required_files": ["SKILL.md", "VERSION", CAPABILITY_FILENAME],
            "required_markers": [name],
            "trigger_eval_cases": {
                "should_not_trigger": [f"unrelated request for {name}"],
                "should_trigger": [f"synthetic user intent for {name}"],
            },
        },
    }


def write_skill(root: Path, name: str, version: str, public_entry: bool = False) -> None:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_dir.joinpath("SKILL.md").write_text(
        f"---\nname: {name}\ndescription: synthetic fixture for {name}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    skill_dir.joinpath("VERSION").write_text(version + "\n", encoding="utf-8")
    skill_dir.joinpath(CAPABILITY_FILENAME).write_text(
        stable_json(base_capability(name, version, name, public_entry=public_entry)),
        encoding="utf-8",
    )


def write_registry(root: Path, skills: list[tuple[str, str]]) -> None:
    data = {
        "skills": [
            {
                "description": f"synthetic fixture for {name}",
                "name": name,
                "path": name,
                "version": version,
            }
            for name, version in skills
        ],
        "updated_at": "2026-05-09",
    }
    root.joinpath("wuyong-skill-versions.md").write_text(
        "# Wuyong Skill Versions\n\n```json\n" + stable_json(data) + "```\n",
        encoding="utf-8",
    )


def write_routing_docs(root: Path) -> None:
    routing_dir = root / "wuyong-task-wizard" / "references"
    template_dir = root / "wuyong-task-wizard" / "templates"
    prompt_dir = root / "prompt-packs"
    internal_registry_dir = root / "wuyong-task-wizard" / "internal-modules"
    routing_dir.mkdir(parents=True, exist_ok=True)
    template_dir.mkdir(parents=True, exist_ok=True)
    prompt_dir.mkdir(parents=True, exist_ok=True)
    internal_registry_dir.mkdir(parents=True, exist_ok=True)
    routing_dir.joinpath("routing-matrix.md").write_text(
        """# Routing Matrix

public menu removed
public_menu_count: 0
Instruction Analysis
Task Decomposition
required_route_skills
Workflow Runtime Control
continuous_refill
wuyong-workflow-runtime
wuyong-task-playdown
wuyong-habit
superpowers
explicit optional gate

| route template | slice template | default execution |
| --- | --- | --- |
| `healthcheck` | healthcheck slice template | workflow runtime controlled |
| `bugfix` | bugfix slice template | workflow runtime controlled |
| `code-analysis` | code-analysis slice template | workflow runtime controlled |
| `small-task` | small-task slice template | workflow runtime controlled |
| `large-playdown` | large-playdown slice template | plan-only; block formal execution before approval |
| `takeover` | takeover slice template | workflow runtime controlled |

## Routing Decision Record

selected_route_source and not_applicable_menu_removed are required.

## Large Playdown Route

Default is plan-only. The current active slice must keep ready independent work units parallel-first and use continuous_refill when capacity opens.

## Takeover Route

Default action: freeze and inspect before changing code.

## Root Layout Route

Detect README.md and AGENTS.md without adding a menu.
""",
        encoding="utf-8",
    )
    routing_dir.joinpath("internal-skill-coverage.md").write_text(
        "# Internal Skill Coverage\n\n- wuyong-habit\n- wuyong-habit-lite\n- wuyong-habit-full\n- wuyong-task-playdown\n- wuyong-workflow-runtime\n",
        encoding="utf-8",
    )
    (root / "wuyong-task-wizard" / "SKILL.md").write_text(
        "---\nname: wuyong-task-wizard\ndescription: synthetic wizard\n---\n\n"
        "public menu removed\npublic_menu_count: 0\nInstruction Analysis\nTask Decomposition\n"
        "required_route_skills\nWorkflow Runtime Control\ncontinuous_refill\n"
        "wuyong-workflow-runtime\nwuyong-task-playdown\nwuyong-habit\nsuperpowers\n"
        "explicit optional gate\nselected_route_source\nnot_applicable_menu_removed\n"
        "workflow-runtime route control\nworkflow_wizard_bridge.py\nbranch_inference_status\n"
        "\u53ea\u6709 active Slice Contract \u53ef\u7528\u540e\u624d\u542f\u7528\n"
        "route packet \u4e0d\u80fd\u66ff\u4ee3 Verification Gate\n",
        encoding="utf-8",
    )
    template_dir.joinpath("task-wizard-output-template.md").write_text(
        "public menu removed\npublic_menu_count: 0\nInstruction Analysis\nTask Decomposition\n"
        "required_route_skills\nWorkflow Runtime Control\ncontinuous_refill\n"
        "wuyong-workflow-runtime\nwuyong-task-playdown\nwuyong-habit\nsuperpowers\n"
        "selected_route_source\nnot_applicable_menu_removed\n",
        encoding="utf-8",
    )
    prompt_dir.joinpath("task-wizard.md").write_text(
        "public menu removed\npublic_menu_count: 0\nInstruction Analysis\nTask Decomposition\n"
        "required_route_skills\nWorkflow Runtime Control\ncontinuous_refill\n"
        "wuyong-workflow-runtime\nwuyong-task-playdown\nwuyong-habit\nsuperpowers\n"
        "explicit optional gate\n",
        encoding="utf-8",
    )
    internal_registry_dir.joinpath("registry.json").write_text(
        stable_json({"modules": [{"module_id": "wuyong-task-playdown"}]}),
        encoding="utf-8",
    )


def write_schema(root: Path) -> None:
    schema_src = Path(__file__).resolve().parent.parent / "schemas" / "wuyong-skill-capability.schema.json"
    schema_dest = root / "schemas" / "wuyong-skill-capability.schema.json"
    schema_dest.parent.mkdir(parents=True, exist_ok=True)
    schema_dest.write_text(schema_src.read_text(encoding="utf-8"), encoding="utf-8")


def make_root() -> Path:
    root = Path(tempfile.mkdtemp(prefix="wuyong-capability-selftest-"))
    write_registry(
        root,
        [
            ("wuyong-task-wizard", "1.0"),
            ("wuyong-habit", "1.0"),
            ("wuyong-habit-lite", "1.0"),
            ("wuyong-habit-full", "1.0"),
            ("wuyong-workflow-runtime", "1.0"),
        ],
    )
    write_skill(root, "wuyong-task-wizard", "1.0", public_entry=True)
    write_skill(root, "wuyong-habit", "1.0", public_entry=False)
    write_skill(root, "wuyong-habit-lite", "1.0", public_entry=False)
    write_skill(root, "wuyong-habit-full", "1.0", public_entry=False)
    write_skill(root, "wuyong-workflow-runtime", "1.0", public_entry=False)
    workflow_path = root / "wuyong-workflow-runtime" / CAPABILITY_FILENAME
    workflow_data = json.loads(workflow_path.read_text(encoding="utf-8"))
    workflow_data["runtime"] = {
        "supported_wizard_bridge_commands": [
            "classify-route",
            "recommend-pattern",
            "build-wizard-route-packet",
            "compile-from-wizard",
            "resume-from-wizard",
        ],
        "v1_0_features": [
            "wizard-route-packet",
            "wizard-pattern-recommendation",
            "wizard-compile-bridge",
            "wizard-resume-bridge",
            "context-safe-wizard-summary",
            "no-menu-instruction-analysis-route",
            "wizard-foundation-preflight",
            "wizard-route-provided-inputs",
            "branch-inference-status",
            "wizard-bridge-cli-consistency-guard",
            "artifact-root-output-guard",
            "route-id-input-hash",
            "wizard-next-action-record",
            "helper-cli-consistency-guard",
            "workflow-runtime-release-readiness",
        ],
    }
    workflow_path.write_text(stable_json(workflow_data), encoding="utf-8")
    write_routing_docs(root)
    write_schema(root)
    return root


def run_case(name: str, mutate: Any, expect_pass: bool) -> tuple[str, bool, str]:
    root = make_root()
    try:
        mutate(root)
        result = validate_capabilities(root)
        passed = result["status"] == "PASS"
        ok = passed is expect_pass
        return name, ok, result["status"]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_schema_case(name: str, mutate: Any, expect_pass: bool) -> tuple[str, bool, str]:
    root = make_root()
    try:
        mutate(root)
        result = validate_capabilities(root, use_schema=True)
        passed = result["status"] == "PASS"
        ok = passed is expect_pass
        return name, ok, result["status"]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_sync_case(name: str, mutate: Any, expect_pass: bool, write_first: bool = True) -> tuple[str, bool, str]:
    root = make_root()
    try:
        if write_first:
            skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
            sync_capabilities(root, write=True)
        mutate(root)
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        result = sync_capabilities(root, write=False)
        passed = result["status"] == "PASS"
        ok = passed is expect_pass
        return name, ok, result["status"]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    cases: list[tuple[str, bool, str]] = []
    cases.append(run_case("valid metadata passes", lambda root: None, True))
    cases.append(run_case("missing capability fails", lambda root: (root / "wuyong-habit-lite" / CAPABILITY_FILENAME).unlink(), False))

    def mismatch(root: Path) -> None:
        path = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["skill"]["version"] = "9.9"
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("capability version mismatch fails", mismatch, False))

    def two_public(root: Path) -> None:
        path = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["skill"]["public_entry"] = True
        data["routing"]["public_menu_visible"] = False
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("multiple public entries fail", two_public, False))

    def wrong_public(root: Path) -> None:
        wizard = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        habit = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        wizard_data = json.loads(wizard.read_text(encoding="utf-8"))
        habit_data = json.loads(habit.read_text(encoding="utf-8"))
        wizard_data["skill"]["public_entry"] = False
        wizard_data["routing"]["public_menu_visible"] = False
        habit_data["skill"]["public_entry"] = True
        habit_data["routing"]["public_menu_visible"] = False
        wizard.write_text(stable_json(wizard_data), encoding="utf-8")
        habit.write_text(stable_json(habit_data), encoding="utf-8")

    cases.append(run_case("public entry not wizard fails", wrong_public, False))

    def internal_visible(root: Path) -> None:
        path = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["routing"]["public_menu_visible"] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("internal public menu visible fails", internal_visible, False))

    def public_entry_visible(root: Path) -> None:
        path = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["routing"]["public_menu_visible"] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("public entry public menu visible fails", public_entry_visible, False))

    def schema_extra_field(root: Path) -> None:
        path = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["unexpected_extra_field"] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_schema_case("schema validation rejects extra field", schema_extra_field, False))

    def schema_enum_error(root: Path) -> None:
        path = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["risk"]["raw_evidence_policy"] = "raw-everywhere"
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_schema_case("schema validation rejects enum error", schema_enum_error, False))

    def schema_required_missing(root: Path) -> None:
        path = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["routing"]["direct_activation"]
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_schema_case("schema validation rejects missing required field", schema_required_missing, False))

    def skill_md_changed(root: Path) -> None:
        path = root / "wuyong-habit-lite" / "SKILL.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nChanged source text.\n", encoding="utf-8")

    cases.append(run_sync_case("sync detects SKILL.md hash drift", skill_md_changed, False))

    def reference_added(root: Path) -> None:
        ref = root / "wuyong-habit-lite" / "references" / "new-rule.md"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_text("# New rule\n", encoding="utf-8")

    cases.append(run_sync_case("sync detects new reference file drift", reference_added, False))

    def write_after_reference_added(root: Path) -> None:
        reference_added(root)
        sync_capabilities(root, write=True)

    cases.append(run_sync_case("sync write repairs reference drift", write_after_reference_added, True))

    root = make_root()
    try:
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        sync_capabilities(root, write=True)
        build_result = run_build_registry(root, check=False)
        check_result = run_build_registry(root, check=True)
        cases.append(("registry check passes after build", build_result["status"] == "PASS" and check_result["status"] == "PASS", check_result["status"]))
        mismatch(root)
        drift_result = run_build_registry(root, check=True)
        cases.append(("registry check detects capability drift", drift_result["status"] == "FAIL", drift_result["status"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = make_root()
    try:
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        sync_capabilities(root, write=True)
        run_build_registry(root, check=False)
        skill_md_changed(root)
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        stale_result = run_build_registry(root, check=True)
        cases.append(("registry check detects sync stale skill", stale_result["status"] == "FAIL", stale_result["status"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = make_root()
    try:
        path = root / "wuyong-habit-lite" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["validation"]["trigger_eval_cases"]["should_trigger"] = []
        path.write_text(stable_json(data), encoding="utf-8")
        trigger_result = run_trigger_selftest(root)
        cases.append(("trigger eval missing should_trigger fails", trigger_result["status"] == "FAIL", trigger_result["status"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = make_root()
    try:
        run_build_registry(root, check=False)
        routing_path = root / "wuyong-task-wizard" / "references" / "routing-matrix.md"
        routing_path.write_text(routing_path.read_text(encoding="utf-8") + "\n`wuyong-missing-skill`\n", encoding="utf-8")
        routing_result = run_routing_selftest(root)
        cases.append(("routing unknown skill fails", routing_result["status"] == "FAIL", routing_result["status"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    problems = [f"{name}: got {status}" for name, ok, status in cases if not ok]
    result = {
        "status": "FAIL" if problems else "PASS",
        "checked_cases": len(cases),
        "problems": problems,
        "cases": [{"name": name, "ok": ok, "status": status} for name, ok, status in cases],
    }
    print(stable_json(result), end="")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
