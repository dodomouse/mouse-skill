#!/usr/bin/env python3
"""Validate the GPT-5.6 active-skill slimming and documentation contract."""

from __future__ import annotations

import ast
import concurrent.futures
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
VERSION_REGISTRY = ROOT / "wuyong-skill-versions.md"
RUN_ALL_CHECKS = ROOT / "scripts" / "run_all_checks.py"

REFACTOR_CONTRACT_SELFTESTS = (
    "test/test_external_dependency_bootstrap.py",
    "test/test_external_method_adapter.py",
    "test/test_superpowers_route_contract.py",
    "test/test_superpowers_bridge_contract.py",
    "test/test_autonomous_loop_runtime.py",
    "test/test_autonomous_host_runner.py",
    "test/test_autonomous_workflow_bridge.py",
    "test/test_autonomous_dispatcher.py",
    "test/test_cli_provider_adapter.py",
    "test/test_platform_external_dependency_integration.py",
    "test/test_task_wizard_installed_selftest.py",
)
REFACTOR_SELFTEST_TIMEOUT_SECONDS = 180
REFACTOR_SELFTEST_WORKERS = 2
REFACTOR_SELFTEST_ARGUMENTS: dict[str, tuple[str, ...]] = {
    # The complete 19-case dispatcher suite is a release validation command.
    # Quick healthcheck runs the critical admission/deadline/budget/gate/resume
    # contracts to avoid recursively launching the whole subprocess-heavy suite
    # inside an already parallel root healthcheck.
    "test/test_autonomous_dispatcher.py": (
        "AutonomousDispatcherTests.test_admission_receipt_is_external_hmac_root_of_trust",
        "AutonomousDispatcherTests.test_attempt_handoff_carries_hard_remaining_deadline_timeout",
        "AutonomousDispatcherTests.test_changed_file_and_actual_diff_byte_budgets_enforce_exact_and_plus_one",
        "AutonomousDispatcherTests.test_dispatcher_cli_consumes_canonical_gate_and_persists_bound_receipt",
        "AutonomousDispatcherTests.test_resume_reexecutes_canonical_gate_after_attacker_rehashes_receipt_and_state",
        "AutonomousDispatcherTests.test_blocked_wizard_admission_writes_no_loop_state",
    ),
}

ACTIVE_INSTRUCTIONS: dict[str, int] = {
    "wuyong-task-wizard/SKILL.md": 420,
    "wuyong-workflow-runtime/SKILL.md": 360,
    "wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md": 360,
    "wuyong-habit-ultra/SKILL.md": 100,
    "wuyong-loop-task/SKILL.md": 180,
    "wuyong-optimize-test/SKILL.md": 190,
    "wuyong-check-version/SKILL.md": 140,
    "wuyong-code-map/SKILL.md": 230,
    "wuyong-business-map/SKILL.md": 230,
}

EXPECTED_MODIFIERS = {
    "wuyong-workflow-runtime": "task-wizard+route_modifier=workflow-runtime",
    "wuyong-habit-ultra": "task-wizard+habit_profile=ultra",
    "wuyong-loop-task": "task-wizard+route_modifier=bounded-loop",
}

TARGET_VERSIONS = {
    "wuyong-task-wizard": "2.30",
    "wuyong-workflow-runtime": "1.3",
    "wuyong-habit-ultra": "0.7",
    "wuyong-loop-task": "0.3",
    "wuyong-optimize-test": "0.2",
    "wuyong-check-version": "0.2",
    "wuyong-code-map": "0.9",
    "wuyong-business-map": "0.4",
}

REQUIRED_CONTRACTS: dict[str, dict[str, tuple[str, ...]]] = {
    "wuyong-task-wizard/SKILL.md": {
        "only public entry": ("唯一公开任务入口",),
        "instruction analysis": ("Instruction Analysis", "指令分析"),
        "workflow admission": ("Workflow Admission / Control",),
        "policy decision": ("Policy Decision",),
        "resume and recovery": ("Resume / Recovery", "恢复与承接"),
        "verification authority": ("Verification Gate",),
        "project-local roots": (
            "CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context",
            "ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact",
        ),
        "control-only without runtime artifact": ("control-only", "no-runtime-artifact"),
        "simplified Chinese output": ("简体中文",),
    },
    "wuyong-workflow-runtime/SKILL.md": {
        "admission heading": ("Workflow Admission / Control",),
        "admission decisions": ("control-only", "contract-required", "full-runtime"),
        "admission before artifact": ("admission-before-artifact",),
        "habit request only": ("requested_habit_profile", "habit_profile_authority: wuyong-habit"),
        "foundation consumption": ("wuyong-runtime-foundation", "runner primitives"),
        "verification authority": ("Verification Gate",),
        "artifact boundary": ("artifact-root-only",),
    },
    "wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md": {
        "canonical identity": ("Canonical Identity",),
        "sole profile authority": ("唯一 profile authority", "sole profile authority"),
        "profile selection": ("Profile Selection",),
        "concurrency contract": ("Concurrency Contract",),
        "continuous refill": ("Continuous Agent Refill",),
        "spawn driver": ("Spawn Driver Integration", "wuyong-runtime-foundation.spawn-driver"),
        "verification remains external": ("Verification Gate",),
    },
    "wuyong-habit-ultra/SKILL.md": {
        "canonical normalization": ("wuyong-habit", "profile=ultra"),
        "declared target": ("declared_target_agent_count: 8",),
        "effective range": ("effective_target_agent_count: 0..8",),
        "downshift": ("Downshift Record",),
        "refill": ("continuous refill", "Continuous Agent Refill"),
        "real evidence": ("runtime_agent_id", "spawn_call_id"),
    },
    "wuyong-loop-task/SKILL.md": {
        "canonical combined call": ("$wuyong-task-wizard $wuyong-loop-task <task>",),
        "direct compatibility normalization": ("direct compatibility normalization",),
        "runtime primitives only": ("runtime primitives only",),
        "human checkpoint": ("human checkpoint",),
        "verification authority": ("Verification Gate",),
    },
    "wuyong-optimize-test/SKILL.md": {
        "canonical root": ("<IMPLEMENTATION_ROOT>/test",),
        "confirmed native adapter": ("confirmed_native_location",),
        "detected only restriction": ("detected-only",),
        "waiver": ("waived_by_user",),
        "verification authority": ("Verification Gate",),
    },
    "wuyong-check-version/SKILL.md": {
        "exact relations": ("equal", "ahead", "behind", "diverged"),
        "read only": ("只读",),
        "no habit requirement": ("habit_mode_requirement: none",),
        "no automatic upgrade": ("不执行升级", "不自动升级"),
    },
    "wuyong-code-map/SKILL.md": {
        "deterministic impact query": ("deterministic impact query",),
        "evidence provenance": ("evidence provenance",),
        "confidence": ("置信度",),
        "candidate is not verified": ("候选", "未验证"),
        "no workflow takeover": ("不接管 workflow",),
    },
    "wuyong-business-map/SKILL.md": {
        "source registry": ("source registry",),
        "claim source": ("claim-source",),
        "ontology": ("ontology",),
        "graph": ("graph",),
        "verification gaps": ("验证缺口",),
        "no workflow takeover": ("不接管 workflow",),
    },
}

CANONICAL_CALLS = (
    "$wuyong-task-wizard <task>",
    "$wuyong-task-wizard $wuyong-workflow-runtime <task>",
    "$wuyong-task-wizard $wuyong-habit-ultra <task>",
    "$wuyong-task-wizard $wuyong-loop-task <task>",
)

EXPECTED_WIZARD_OUTPUT_FIELDS = (
    "instruction_summary:",
    "route:",
    "workflow_control_decision:",
    "current_slice:",
    "delegation_summary:",
    "verification_decision:",
    "result_or_next_decision:",
)

REFERENCE_CONTRACTS: dict[str, tuple[str, ...]] = {
    "wuyong-task-wizard/references/routing-matrix.md": (
        "Public Entry And Modifier Normalization",
        "public modifier surface",
        "control-only | contract-required | full-runtime | blocked",
        "no-runtime-artifact",
        "effective target is 0..8",
    ),
    "wuyong-task-wizard/references/internal-skill-coverage.md": (
        "三个显式 modifier",
        "唯一 profile authority / sole profile authority",
        "effective 为 0..8",
        "不固定 Ultra",
    ),
    "wuyong-task-wizard/templates/task-wizard-output-template.md": (
        "requested_modifiers",
        "normalized_call",
        "no-runtime-artifact",
    ),
    "wuyong-workflow-runtime/references/runtime-contract.md": (
        "workflow_control_decision: contract-required | full-runtime",
        "habit_profile_authority: wuyong-habit",
        "requested_habit_profile: lite | full | ultra | auto",
        "completion_authority: Verification Gate",
    ),
    "wuyong-workflow-runtime/references/wizard-integration.md": (
        "required admission/control engine",
        "control-only",
        "no-runtime-artifact",
        "habit_profile_authority: wuyong-habit",
        "declared/concurrent/refill target 8",
    ),
    "wuyong-optimize-test/references/project-test-root-contract.md": (
        "<IMPLEMENTATION_ROOT>/test",
        "confirmed_native_location",
        "detected-only",
        "不得取消、替代或迁移",
    ),
    "wuyong-optimize-test/references/framework-adapter-policy.md": (
        "confirmed_native_location",
        "detected-only",
        "不能 pass",
    ),
    "wuyong-optimize-test/references/test-cochange-policy.md": (
        "confirmed_native_location",
        "detected-only",
        "<IMPLEMENTATION_ROOT>/test",
    ),
    "prompt-packs/task-wizard.md": (
        "admission-before-artifact",
        "no-runtime-artifact",
        "declared_target_agent_count: 8",
        "effective_target_agent_count: 0..8",
        "每个 executable task / slice / resume start",
    ),
}

REFERENCE_FORBIDDEN: dict[str, tuple[str, ...]] = {
    "wuyong-workflow-runtime/references/runtime-contract.md": (
        '"selected_menu_branch":',
        "selected_menu_branch 仍只能是",
        "habit_profile: ultra",
        "requested_skill: wuyong-habit-ultra",
        "explicit-workflow-skill",
    ),
    "wuyong-workflow-runtime/references/wizard-integration.md": (
        "是 optional_route_skill",
        "当前 1-6 菜单",
        "selected_menu_branch 仍只能是",
        "fallback 到 6",
        "未显式请求 profile 时默认 full / 4",
    ),
    "prompt-packs/task-wizard.md": (
        "is an internal execution mode",
        "very large code-map may upgrade",
        "默认输出包含以下栏目",
    ),
}

VERSION_HEADING = re.compile(r"^#{2,6}\s+[Vv]\d+(?:\.\d+)+\b")
VERSION_CHANGE_LINE = re.compile(
    r"^\s*[-*]\s+[Vv]\d+(?:\.\d+)+(?:\.\d+)?\b.*(?:新增|增加|修复|stabilization|hardening)",
    re.IGNORECASE,
)


def read_text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def load_version_registry() -> dict[str, Any]:
    text = VERSION_REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if not match:
        raise ValueError("wuyong-skill-versions.md has no fenced JSON registry")
    payload = json.loads(match.group(1))
    if not isinstance(payload, dict):
        raise ValueError("version registry root must be an object")
    return payload


def validate_public_contract(registry: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    entries = registry.get("skills")
    if not isinstance(entries, list):
        return ["version registry skills must be a list"]
    public_entries: list[str] = []
    capabilities: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append("version registry contains a non-object skill")
            continue
        name = str(entry.get("name") or "")
        path = str(entry.get("path") or "")
        capability_path = ROOT / path / "skill.capability.json"
        if not capability_path.is_file():
            problems.append(f"{name}: capability file is missing")
            continue
        capability = json.loads(capability_path.read_text(encoding="utf-8"))
        capabilities[name] = capability
        if capability.get("skill", {}).get("public_entry") is True:
            public_entries.append(name)
    if public_entries != ["wuyong-task-wizard"]:
        problems.append(f"only wuyong-task-wizard may be public_entry=true: {public_entries!r}")
    public_modifiers = sorted(
        name
        for name, capability in capabilities.items()
        if capability.get("routing", {}).get("public_modifier") is True
    )
    expected_public_modifiers = sorted(EXPECTED_MODIFIERS)
    if public_modifiers != expected_public_modifiers:
        problems.append(
            "public modifiers must be exactly workflow-runtime, habit-ultra and loop-task: "
            f"expected={expected_public_modifiers!r}, actual={public_modifiers!r}"
        )
    for name, normalization_target in EXPECTED_MODIFIERS.items():
        capability = capabilities.get(name, {})
        skill = capability.get("skill", {})
        routing = capability.get("routing", {})
        direct = routing.get("direct_activation", {})
        actual = (
            skill.get("public_entry"),
            skill.get("discoverable"),
            routing.get("public_modifier"),
            direct.get("allowed"),
            direct.get("normalization_target"),
        )
        expected = (False, True, True, True, normalization_target)
        if actual != expected:
            problems.append(f"{name}: modifier/normalization mismatch {actual!r}")
    check_version = capabilities.get("wuyong-check-version", {})
    if check_version.get("scheduling", {}).get("habit_mode_requirement") != "none":
        problems.append("wuyong-check-version must have habit_mode_requirement=none")
    return problems


def validate_active_instructions() -> list[str]:
    problems: list[str] = []
    for relative, budget in ACTIVE_INSTRUCTIONS.items():
        path = ROOT / relative
        if not path.is_file():
            problems.append(f"missing active instruction: {relative}")
            continue
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if len(lines) > budget:
            problems.append(f"{relative}: line budget exceeded ({len(lines)} > {budget})")
        if "版本历史与架构叙事" not in text:
            problems.append(f"{relative}: missing version-history/architecture relocation marker")
        if "README.md" not in text or "WUYONG_SKILL_CLUSTER.md" not in text:
            problems.append(f"{relative}: must link README.md and WUYONG_SKILL_CLUSTER.md")
        embedded = [
            index
            for index, line in enumerate(lines, start=1)
            if VERSION_HEADING.search(line) or VERSION_CHANGE_LINE.search(line)
        ]
        if embedded:
            problems.append(f"{relative}: embeds version narrative at lines {embedded!r}")
        for label, markers in REQUIRED_CONTRACTS.get(relative, {}).items():
            missing = [marker for marker in markers if marker not in text]
            if missing:
                problems.append(f"{relative}: missing {label} markers {missing!r}")
    return problems


def validate_authority_and_lifecycle() -> list[str]:
    problems: list[str] = []
    for relative in ACTIVE_INSTRUCTIONS:
        text = read_text(relative)
        for match in re.finditer(r"habit_profile_authority\s*:\s*([^\s`]+)", text):
            if match.group(1) != "wuyong-habit":
                problems.append(f"{relative}: invents habit profile authority {match.group(1)!r}")
    for skill in EXPECTED_MODIFIERS:
        if "不创建独立 lifecycle" not in read_text(f"{skill}/SKILL.md"):
            problems.append(f"{skill}: must deny an independent public lifecycle")
    for relative in (
        "wuyong-task-wizard/SKILL.md",
        "wuyong-workflow-runtime/SKILL.md",
        "wuyong-loop-task/SKILL.md",
        "wuyong-optimize-test/SKILL.md",
    ):
        if "completion_authority: Verification Gate" not in read_text(relative):
            problems.append(f"{relative}: must name Verification Gate as completion authority")
    return problems


def validate_docs_alignment() -> list[str]:
    problems: list[str] = []
    readme = read_text("README.md")
    cluster = read_text("WUYONG_SKILL_CLUSTER.md")
    prompt = read_text("prompt-packs/task-wizard.md")
    for marker in CANONICAL_CALLS:
        if marker not in readme:
            problems.append(f"README.md missing canonical call: {marker}")
        if marker not in prompt:
            problems.append(f"prompt-packs/task-wizard.md missing canonical call: {marker}")
    for relative, text in (("README.md", readme), ("WUYONG_SKILL_CLUSTER.md", cluster)):
        if "三个显式 modifier" not in text:
            problems.append(f"{relative}: missing one-entry/three-modifier statement")
    if not (ROOT / "RELEASE_NOTES_V8.3.md").is_file():
        problems.append("RELEASE_NOTES_V8.3.md is missing")
    stale_docs = {
        "wuyong-workflow-runtime/references/runtime-contract.md": (
            '"selected_menu_branch": "1"',
            "selected_menu_branch 仍只能是 1-6",
        ),
        "wuyong-workflow-runtime/references/wizard-integration.md": (
            "当前 1-6 菜单",
            "selected_menu_branch 仍只能是 1-6",
        ),
    }
    for relative, markers in stale_docs.items():
        text = read_text(relative)
        for marker in markers:
            if marker in text:
                problems.append(f"{relative}: contains retired menu lifecycle marker {marker!r}")
    return problems


def validate_reference_contracts() -> list[str]:
    problems: list[str] = []
    for relative, markers in REFERENCE_CONTRACTS.items():
        text = read_text(relative)
        for marker in markers:
            if marker not in text:
                problems.append(f"{relative}: missing reference contract marker {marker!r}")
    for relative, markers in REFERENCE_FORBIDDEN.items():
        text = read_text(relative)
        for marker in markers:
            if marker in text:
                problems.append(f"{relative}: contains retired reference marker {marker!r}")

    prompt = read_text("prompt-packs/task-wizard.md")
    try:
        output_section = prompt.split("### Default Output Shape", 1)[1]
        block = output_section.split("```yaml\n", 1)[1].split("\n```", 1)[0]
    except IndexError:
        problems.append("prompt-packs/task-wizard.md: missing Default Output Shape YAML block")
    else:
        actual = tuple(line.strip() for line in block.splitlines() if line.strip())
        if actual != EXPECTED_WIZARD_OUTPUT_FIELDS:
            problems.append(
                "prompt-packs/task-wizard.md: default output must have exactly seven canonical fields "
                f"{actual!r}"
            )
    return problems


def validate_versions(registry: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    entries = registry.get("skills") if isinstance(registry.get("skills"), list) else []
    registered = {
        str(entry.get("name")): str(entry.get("version"))
        for entry in entries
        if isinstance(entry, dict)
    }
    for skill, target in TARGET_VERSIONS.items():
        version = read_text(f"{skill}/VERSION").strip()
        capability = json.loads(read_text(f"{skill}/skill.capability.json"))
        actual = (
            version,
            registered.get(skill),
            str(capability.get("skill", {}).get("version")),
        )
        if actual != (target, target, target):
            problems.append(f"{skill}: target version {target}, found {actual!r}")
    habit_version = read_text("wuyong-task-wizard/internal-modules/wuyong-habit/VERSION").strip()
    habit_capability = json.loads(
        read_text("wuyong-task-wizard/internal-modules/wuyong-habit/module.capability.json")
    )
    internal_registry = json.loads(read_text("wuyong-task-wizard/internal-modules/registry.json"))
    habit_entries = [
        item
        for item in internal_registry.get("modules", [])
        if isinstance(item, dict) and item.get("module_id") == "wuyong-habit"
    ]
    habit_registry_version = habit_entries[0].get("version") if len(habit_entries) == 1 else None
    habit_actual = (
        habit_version,
        habit_capability.get("module", {}).get("version"),
        habit_registry_version,
    )
    if habit_actual != ("1.3", "1.3", "1.3"):
        problems.append(f"wuyong-habit: target version 1.3, found {habit_actual!r}")
    return problems


def _assigned_value(node: ast.AST) -> ast.AST | None:
    if isinstance(node, ast.Assign):
        return node.value
    if isinstance(node, ast.AnnAssign):
        return node.value
    return None


def _assigned_names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Assign):
        return {target.id for target in node.targets if isinstance(target, ast.Name)}
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return {node.target.id}
    return set()


def _direct_marker_count(node: ast.AST, marker: str) -> int:
    if not isinstance(node, (ast.List, ast.Tuple)):
        return 0
    return sum(isinstance(item, ast.Name) and item.id == marker for item in node.elts)


def _total_marker_count(node: ast.AST, marker: str) -> int:
    return sum(isinstance(item, ast.Name) and item.id == marker for item in ast.walk(node))


def validate_run_all_wiring() -> list[str]:
    marker = "SKILL_SLIMMING_SELFTEST"
    try:
        tree = ast.parse(RUN_ALL_CHECKS.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        return [f"cannot parse scripts/run_all_checks.py: {exc}"]
    definitions: list[ast.AST] = []
    capability_values: list[ast.AST] = []
    quick_functions: list[ast.FunctionDef] = []
    for node in tree.body:
        names = _assigned_names(node)
        value = _assigned_value(node)
        if marker in names and value is not None:
            definitions.append(value)
        if "CAPABILITY_CHECKS" in names and value is not None:
            capability_values.append(value)
        if isinstance(node, ast.FunctionDef) and node.name == "quick_checks_raw":
            quick_functions.append(node)
    if len(definitions) != 1:
        return ["run_all_checks.py must define SKILL_SLIMMING_SELFTEST exactly once"]
    definition = definitions[0]
    definition_ok = (
        isinstance(definition, ast.Tuple)
        and len(definition.elts) == 2
        and isinstance(definition.elts[0], ast.Constant)
        and definition.elts[0].value == "skill-slimming-selftest"
        and isinstance(definition.elts[1], ast.List)
        and len(definition.elts[1].elts) == 2
        and isinstance(definition.elts[1].elts[0], ast.Attribute)
        and isinstance(definition.elts[1].elts[0].value, ast.Name)
        and definition.elts[1].elts[0].value.id == "sys"
        and definition.elts[1].elts[0].attr == "executable"
        and isinstance(definition.elts[1].elts[1], ast.Constant)
        and definition.elts[1].elts[1].value == "scripts/run_skill_slimming_selftest.py"
    )
    problems: list[str] = []
    if not definition_ok:
        problems.append("SKILL_SLIMMING_SELFTEST definition must use the exact name/command tuple")
    if len(capability_values) != 1:
        problems.append("CAPABILITY_CHECKS must be defined exactly once")
    elif (
        _direct_marker_count(capability_values[0], marker) != 1
        or _total_marker_count(capability_values[0], marker) != 1
    ):
        problems.append("CAPABILITY_CHECKS must schedule skill slimming exactly once")
    if len(quick_functions) != 1:
        problems.append("quick_checks_raw must be defined exactly once")
    else:
        returns = [item for item in quick_functions[0].body if isinstance(item, ast.Return)]
        if len(returns) != 1 or returns[0].value is None:
            problems.append("quick_checks_raw must have one direct return")
        elif (
            _direct_marker_count(returns[0].value, marker) != 1
            or _total_marker_count(returns[0].value, marker) != 1
        ):
            problems.append("quick_checks_raw must schedule skill slimming exactly once")
    return problems


def validate_refactor_contract_selftests() -> list[str]:
    def run_one(relative: str) -> str | None:
        try:
            completed = subprocess.run(
                [sys.executable, relative, *REFACTOR_SELFTEST_ARGUMENTS.get(relative, ())],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=REFACTOR_SELFTEST_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            tail = "\n".join((stdout + "\n" + stderr).splitlines()[-12:])
            return (
                f"{relative}: contract selftest timed out after "
                f"{REFACTOR_SELFTEST_TIMEOUT_SECONDS}s\n{tail}"
            )
        if completed.returncode == 0:
            return None
        tail = "\n".join((completed.stdout + "\n" + completed.stderr).splitlines()[-12:])
        return f"{relative}: contract selftest failed\n{tail}"

    # The root check runner already schedules capability checks concurrently.
    # A small bounded pool prevents these independent subprocess suites from
    # serially consuming the root check's 300-second wall-clock allowance.
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=min(REFACTOR_SELFTEST_WORKERS, len(REFACTOR_CONTRACT_SELFTESTS))
    ) as executor:
        results = list(executor.map(run_one, REFACTOR_CONTRACT_SELFTESTS))
    return [problem for problem in results if problem is not None]


def main() -> int:
    try:
        registry = load_version_registry()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL: cannot load version registry: {exc}", file=sys.stderr)
        return 1
    problems = (
        validate_public_contract(registry)
        + validate_active_instructions()
        + validate_authority_and_lifecycle()
        + validate_docs_alignment()
        + validate_reference_contracts()
        + validate_versions(registry)
        + validate_run_all_wiring()
        + validate_refactor_contract_selftests()
    )
    if problems:
        print("FAIL: GPT-5.6 skill slimming contract", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1
    print("PASS: GPT-5.6 skill slimming contract (9 active instructions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
