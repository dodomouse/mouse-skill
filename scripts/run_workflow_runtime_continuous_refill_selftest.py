#!/usr/bin/env python3
"""Selftest workflow-runtime continuous refill route and contract metadata."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from skill_capability_lib import ROOT, read_text
from habit_concurrency import plan_adaptive_concurrency


BRIDGE = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
COMPILER = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_pattern_compiler.py"
ORCHESTRATOR = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_orchestrator.py"
REQUIRED_WORK_UNIT_FIELDS = {
    "work_unit_id",
    "scope_key",
    "resource_class",
    "state",
    "depends_on",
    "allowed_paths",
    "no_touch_paths",
    "risk_level",
    "verification_hint",
}


def run_json(cmd: list[str]) -> tuple[int, dict[str, Any]]:
    proc = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if proc.returncode != 0:
        payload.setdefault("status", "FAIL")
        payload.setdefault("stderr", proc.stderr.strip())
    return proc.returncode, payload


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def expect(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def check_profile_contract(
    label: str,
    contract: dict[str, Any],
    requested: str,
    resolved: str,
    binding: str,
    baseline: int,
    problems: list[str],
) -> None:
    expect(contract.get("canonical_habit_skill") == "wuyong-habit", f"{label} must keep wuyong-habit as sole authority", problems)
    expect(contract.get("requested_habit_profile") == requested, f"{label} requested profile mismatch: {contract}", problems)
    expect(contract.get("resolved_habit_profile") == resolved, f"{label} resolved profile mismatch: {contract}", problems)
    expect(contract.get("habit_profile_binding_status") == binding, f"{label} binding status mismatch: {contract}", problems)
    projected_profile = resolved if binding == "resolved" else requested
    projection_source = "resolved_habit_profile" if binding == "resolved" else "requested_habit_profile"
    expect(contract.get("habit_profile") == projected_profile, f"{label} legacy habit_profile projection mismatch", problems)
    requested_skill_projection = "wuyong-habit-ultra" if requested == "ultra" else "wuyong-habit"
    expect(contract.get("requested_skill") == requested_skill_projection, f"{label} legacy requested_skill projection mismatch", problems)
    expect(contract.get("legacy_profile_projection_source") == projection_source, f"{label} legacy profile projection source mismatch", problems)
    expect(contract.get("legacy_profile_projection_authority") == "none", f"{label} legacy projection must not become profile authority", problems)
    expect(contract.get("legacy_alias_used") is False, f"{label} must not claim a legacy alias call from a profile projection", problems)
    expect(contract.get("baseline_target_preference") == baseline, f"{label} baseline target mismatch", problems)
    refill = contract.get("continuous_refill", {})
    expect(refill.get("target_profile") == projected_profile, f"{label} refill profile mismatch: {refill}", problems)
    expect(refill.get("baseline_refill_target") == baseline, f"{label} refill baseline mismatch: {refill}", problems)
    expected_ceiling = 8 if projected_profile == "ultra" else None
    expect(contract.get("mode_hard_ceiling") == expected_ceiling, f"{label} hard ceiling mismatch", problems)


def check_contract_validation(
    label: str,
    contract_path: Path,
    problems: list[str],
    *,
    expected_valid: bool = True,
) -> None:
    rc, payload = run_json(
        [
            sys.executable,
            str(ORCHESTRATOR),
            "validate-contract",
            "--contract",
            str(contract_path),
            "--format",
            "json",
        ]
    )
    actual_valid = rc == 0 and payload.get("status") == "OK"
    expect(actual_valid is expected_valid, f"{label} validator result mismatch: {payload}", problems)


def check_canonical_work_units(label: str, units: list[dict[str, Any]], problems: list[str]) -> None:
    for index, unit in enumerate(units):
        missing = sorted(field for field in REQUIRED_WORK_UNIT_FIELDS if field not in unit)
        expect(not missing, f"{label}[{index}] missing canonical fields: {missing}", problems)
        expect(unit.get("state") == "ready", f"{label}[{index}] state must be ready", problems)
        expect(isinstance(unit.get("depends_on"), list), f"{label}[{index}] depends_on must be list", problems)
        expect(isinstance(unit.get("allowed_paths"), list), f"{label}[{index}] allowed_paths must be list", problems)
        expect(isinstance(unit.get("no_touch_paths"), list), f"{label}[{index}] no_touch_paths must be list", problems)


def check_dependency_and_auditor_semantics(label: str, units: list[dict[str, Any]], problems: list[str]) -> None:
    by_id = {str(unit.get("work_unit_id") or ""): unit for unit in units}
    if {"implementation-worker", "integration-worker"} <= set(by_id):
        expect(
            "implementation-worker" in by_id["integration-worker"].get("depends_on", []),
            f"{label} integration-worker must depend on implementation-worker when present",
            problems,
        )
    if {"implementation-worker", "verifier-worker"} <= set(by_id):
        expect(
            "implementation-worker" in by_id["verifier-worker"].get("depends_on", []),
            f"{label} verifier-worker must depend on implementation-worker when present",
            problems,
        )
    if {"integration-worker", "verifier-worker"} <= set(by_id):
        expect(
            "integration-worker" in by_id["verifier-worker"].get("depends_on", []),
            f"{label} verifier-worker must retain integration dependency when present",
            problems,
        )
    if "auditor-worker" in by_id:
        auditor = by_id["auditor-worker"]
        expect(auditor.get("resource_class") == "readonly", f"{label} auditor-worker must be readonly: {auditor}", problems)
        expect("auditor" in str(auditor.get("role", "")).lower(), f"{label} auditor-worker role must preserve auditor kind", problems)


def sample_slice() -> dict[str, Any]:
    return {
        "slice_id": "slice-continuous-refill",
        "primary_goal": "多 deliverable workflow route selftest",
        "primary_output": "analysis, diagram, fix plan, verification, report",
        "allowed_reads": ["docs", "src"],
        "allowed_writes": ["src"],
        "allowed_files": ["src"],
        "no_touch": [".git", "codex_context", "codex_artifact"],
        "max_change_budget": "small",
        "verification_command": "python3 -m pytest",
        "done_when": "all findings verified",
        "stop_when": "boundary violation",
        "evidence_required": ["verification output"],
        "status": "pending",
    }


def sample_intent() -> dict[str, Any]:
    return {
        "selected_menu_branch": "5",
        "task_kind": "large-playdown",
        "explicit_skill_calls": ["wuyong-task-wizard", "wuyong-workflow-runtime"],
        "user_text": "启用多 agents，尽可能并发执行，agent 结束后继续启动新的 agent",
        "expected_deliverables": ["analysis", "diagram", "fix", "verification", "report", "audit"],
        "multi_deliverable_task": True,
        "user_requested_multi_agent": True,
        "user_requested_workflow_runtime": True,
        "policy_decision": {"decision": "allow"},
        "test_oracle_contract": {"status": "pass"},
        "canonical_habit_resolution": {
            "canonical_habit_skill": "wuyong-habit",
            "habit_profile": "full",
        },
    }



def ultra_fallback_slice() -> dict[str, Any]:
    return {
        "slice_id": "slice-ultra-fallback",
        "primary_goal": "optimize wizard habit ultra workflow runtime materialization",
        "primary_output": "runtime bridge fix and validation",
        "allowed_reads": [
            "wuyong-task-wizard",
            "wuyong-habit",
            "wuyong-habit-ultra",
            "wuyong-workflow-runtime",
            "scripts",
            "selftests",
        ],
        "allowed_writes": ["wuyong-workflow-runtime", "scripts"],
        "allowed_files": ["wuyong-workflow-runtime", "scripts"],
        "no_touch": [".git", "codex_context", "codex_artifact"],
        "max_change_budget": "small",
        "verification_command": "python3 scripts/run_workflow_runtime_continuous_refill_selftest.py",
        "done_when": "ultra workflow fallback materializes enough ready work units",
        "stop_when": "boundary violation",
        "evidence_required": ["selftest output"],
        "status": "pending",
    }


def ultra_fallback_intent() -> dict[str, Any]:
    return {
        "selected_menu_branch": "5",
        "task_kind": "large-playdown",
        "explicit_skill_calls": ["wuyong-task-wizard", "wuyong-habit-ultra", "wuyong-workflow-runtime"],
        "user_text": "$wuyong-task-wizard $wuyong-habit-ultra $wuyong-workflow-runtime optimize complex task agent matching",
        "expected_deliverables": [],
        "multi_deliverable_task": False,
        "user_requested_multi_agent": True,
        "user_requested_workflow_runtime": True,
    }


def check_ultra_workflow_fallback_materialization(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        slice_path = root / "slice.json"
        intent_path = root / "intent.json"
        write_json(slice_path, ultra_fallback_slice())
        write_json(intent_path, ultra_fallback_intent())

        rc, classified = run_json(
            [
                sys.executable,
                str(BRIDGE),
                "classify-route",
                "--slice-contract",
                str(slice_path),
                "--intent",
                str(intent_path),
                "--format",
                "json",
            ]
        )
        expect(rc == 0 and classified.get("status") == "workflow_route_classified", f"ultra fallback classify failed: {classified}", problems)
        units = classified.get("suggested_work_units", [])
        hint = classified.get("delegation_decision_hint", {})
        expect(hint.get("requested_habit_profile") == "ultra", f"ultra fallback must preserve ultra profile: {hint}", problems)
        expect(hint.get("materializable_work_unit_count", 0) >= 5, f"ultra fallback must not collapse to three work units: {hint}", problems)
        expect(len(units) >= 5, f"ultra fallback must materialize at least five work units: {units}", problems)
        check_canonical_work_units("ultra_fallback.suggested_work_units", units, problems)

        plan = plan_adaptive_concurrency(
            {
                "requested_skill": "wuyong-habit-ultra",
                "requested_profile": "ultra",
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "runtime_spawn_capacity": 8,
                "current_active_agent_count": 0,
                "continuous_refill": True,
                "ready_work_units": units,
            }
        )
        expect(plan.get("declared_target_agent_count") == 8, f"workflow Ultra must declare target 8: {plan}", problems)
        expect(plan.get("concurrent_pool_target") == 8, f"workflow Ultra concurrent pool target must be 8: {plan}", problems)
        expect(plan.get("continuous_refill_target") == 8, f"workflow Ultra refill target must be 8: {plan}", problems)
        expect(plan.get("desired_target_agent_count") == 8, f"ultra fallback must keep desired target 8: {plan}", problems)
        expect(plan.get("effective_target_agent_count") == 8, f"eight workflow units and capacity eight must yield effective target 8: {plan}", problems)
        expect(plan.get("spawn_batch_size") == 8, f"workflow Ultra first wave must contain eight spawns: {plan}", problems)
        first_wave_ids = [str(unit.get("work_unit_id") or "") for unit in plan.get("runnable_now", [])]
        expect(len(first_wave_ids) == 8 and len(set(first_wave_ids)) == 8, f"workflow Ultra first wave must contain eight unique units: {plan}", problems)
        expect(
            plan.get("downshift_record", {}).get("required") is False,
            f"workflow Ultra with eight conflict-free units and capacity eight must not downshift: {plan}",
            problems,
        )

def check_bridge_and_contract(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        slice_path = root / "slice.json"
        intent_path = root / "intent.json"
        write_json(slice_path, sample_slice())
        write_json(intent_path, sample_intent())

        classify_cmd = [
            sys.executable,
            str(BRIDGE),
            "classify-route",
            "--slice-contract",
            str(slice_path),
            "--intent",
            str(intent_path),
            "--format",
            "json",
        ]
        rc, classified = run_json(classify_cmd)
        expect(rc == 0 and classified.get("status") == "workflow_route_classified", f"classify-route failed: {classified}", problems)
        hint = classified.get("delegation_decision_hint", {})
        expect(hint.get("explicit_workflow_intent") is True, "classify must set explicit workflow intent", problems)
        expect(hint.get("explicit_delegation_intent") is True, "classify must set explicit delegation intent", problems)
        expect(hint.get("continuous_refill_required") is True, "classify must require continuous refill", problems)
        expect(hint.get("silent_no_spawn_allowed") is False, "classify must forbid silent no_spawn", problems)
        expect(hint.get("no_refill_requires_downshift_record") is True, "classify must require no-refill downshift record", problems)
        expect(classified.get("runtime_execution_layer", {}).get("status") == "disabled", "non-execution workflow classify must keep runtime execution disabled", problems)
        classified_units = classified.get("suggested_work_units", [])
        expect(len(classified_units) >= 4, "classify must suggest at least four work units", problems)
        check_canonical_work_units("classified.suggested_work_units", classified_units, problems)
        check_dependency_and_auditor_semantics("classified.suggested_work_units", classified_units, problems)
        classified_refill = classified.get("continuous_refill", {})
        expect(classified_refill.get("target_profile") == "auto", "implicit workflow route must remain auto before refill scheduling", problems)
        expect(classified_refill.get("baseline_refill_target") is None, "implicit auto route must not prefill a concrete baseline", problems)

        runtime_root = root / "runtime"
        packet_cmd = [
            sys.executable,
            str(BRIDGE),
            "build-wizard-route-packet",
            "--slice-contract",
            str(slice_path),
            "--intent",
            str(intent_path),
            "--implementation-root",
            str(ROOT),
            "--runtime-root",
            str(runtime_root),
            "--output-root",
            str(runtime_root / "routes"),
            "--format",
            "json",
        ]
        rc, packet = run_json(packet_cmd)
        expect(rc == 0 and packet.get("status") == "wizard_workflow_route_packet_ready", f"route packet failed: {packet}", problems)
        expect(packet.get("continuous_refill", {}).get("enabled") is True, "route packet must include continuous_refill.enabled", problems)
        expect(packet.get("runtime_execution_layer", {}).get("status") == "disabled", "non-execution route packet must keep runtime execution disabled", problems)

        bridge_contract_path = runtime_root / "bridge-full-contract.json"
        bridge_compile_cmd = [
            sys.executable,
            str(BRIDGE),
            "compile-from-wizard",
            "--slice-contract",
            str(slice_path),
            "--intent",
            str(intent_path),
            "--implementation-root",
            str(ROOT),
            "--runtime-root",
            str(runtime_root),
            "--output",
            str(bridge_contract_path),
            "--format",
            "json",
        ]
        rc, bridge_compiled = run_json(bridge_compile_cmd)
        expect(
            rc == 0 and bridge_compiled.get("status") == "wizard_workflow_compiled",
            f"bridge compile-from-wizard failed: {bridge_compiled}",
            problems,
        )
        if bridge_contract_path.exists():
            bridge_contract = json.loads(bridge_contract_path.read_text(encoding="utf-8"))
            check_profile_contract(
                "bridge auto-resolved-full contract",
                bridge_contract,
                "auto",
                "full",
                "resolved",
                4,
                problems,
            )
            check_contract_validation("bridge full contract", bridge_contract_path, problems)
        else:
            problems.append("bridge compile-from-wizard did not create its contract")
        packet_units = packet.get("suggested_work_units", [])
        expect(len(packet_units) >= 4, "route packet must include suggested work units", problems)
        check_canonical_work_units("packet.suggested_work_units", packet_units, problems)
        check_dependency_and_auditor_semantics("packet.suggested_work_units", packet_units, problems)

        work_units_path = root / "work-units.json"
        write_json(work_units_path, {"work_units": packet.get("suggested_work_units", [])})
        contract_path = root / "workflow-contract.json"
        compile_cmd = [
            sys.executable,
            str(COMPILER),
            "compile-from-work-units",
            "--slice-contract",
            str(slice_path),
            "--work-units",
            str(work_units_path),
            "--pattern",
            "fan-out-and-synthesize",
            "--workflow-id",
            "wf-continuous-refill",
            "--output",
            str(contract_path),
            "--format",
            "json",
        ]
        rc, compiled = run_json(compile_cmd)
        expect(rc == 0 and compiled.get("status") == "written", f"compile-from-work-units failed: {compiled}", problems)
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        refill = contract.get("continuous_refill", {})
        expect(refill.get("enabled") is True, "contract must enable continuous_refill", problems)
        expect(refill.get("maintain_until_exhausted") is True, "contract must maintain until exhausted", problems)
        expect(refill.get("baseline_refill_target") == 4, "default compiler contract must use full refill target 4", problems)
        check_profile_contract("default compiler contract", contract, "full", "not-required", "pending", 4, problems)
        check_contract_validation("default compiler contract", contract_path, problems)
        invalid_pending_contract = dict(contract)
        invalid_pending_contract["resolved_habit_profile"] = "full"
        invalid_pending_path = root / "invalid-pending-resolved-contract.json"
        write_json(invalid_pending_path, invalid_pending_contract)
        check_contract_validation(
            "pending contract claiming resolved profile",
            invalid_pending_path,
            problems,
            expected_valid=False,
        )
        invalid_not_required_contract = dict(contract)
        invalid_not_required_contract["habit_profile_binding_status"] = "not-required"
        invalid_not_required_contract["resolved_habit_profile"] = "not-required"
        invalid_not_required_path = root / "invalid-new-not-required-binding.json"
        write_json(invalid_not_required_path, invalid_not_required_contract)
        check_contract_validation(
            "new profile contract with not-required binding",
            invalid_not_required_path,
            problems,
            expected_valid=False,
        )
        contract_units = contract.get("work_units", [])
        runtime_execution = contract.get("runtime_execution_layer", {})
        expect("runtime_execution_skill" in contract.get("after_decompose_hooks", []), "contract must include runtime execution after_decompose hook", problems)
        expect(runtime_execution.get("skill") == "wuyong-runtime-execution", "contract must name wuyong-runtime-execution", problems)
        expect(runtime_execution.get("bridge_call") == "aiskill.runtime_bridge.execute(work_unit)", "contract must require runtime bridge call", problems)
        expect(runtime_execution.get("status") == "planning_required", "non-executable workflow units must leave runtime execution planning_required", problems)
        expect(runtime_execution.get("execution_claim") == "not_executed", "compiled contract must not claim runtime execution", problems)
        expect(len(contract_units) >= 4, "contract must preserve granular work units", problems)
        check_canonical_work_units("contract.work_units", contract_units, problems)
        check_dependency_and_auditor_semantics("contract.work_units", contract_units, problems)

        executable_work_units_path = root / "work-units-with-executable.json"
        executable_source = dict((packet.get("suggested_work_units") or [{"work_unit_id": "facts-worker"}])[0])
        write_json(
            executable_work_units_path,
            {
                "work_units": packet.get("suggested_work_units", []),
                "executable_work_units": [
                    {
                        "id": "exec-runtime-command",
                        "work_unit_id": "exec-runtime-command",
                        "planner_source_work_unit_id": executable_source.get("work_unit_id", "facts-worker"),
                        "action": "execute_command",
                        "target": "local-process",
                        "params": {
                            "command": [sys.executable, "-c", "print('workflow runtime executable materializer')"],
                            "artifact_root": str(root / "runtime-execution-artifacts"),
                            "implementation_root": str(ROOT),
                        },
                    }
                ],
            },
        )
        executable_contract_path = root / "workflow-contract-executable.json"
        executable_compile_cmd = [
            sys.executable,
            str(COMPILER),
            "compile-from-work-units",
            "--slice-contract",
            str(slice_path),
            "--requested-habit-profile",
            "ultra",
            "--resolved-habit-profile",
            "not-required",
            "--habit-profile-binding-status",
            "pending",
            "--work-units",
            str(executable_work_units_path),
            "--pattern",
            "fan-out-and-synthesize",
            "--workflow-id",
            "wf-continuous-refill-executable",
            "--output",
            str(executable_contract_path),
            "--format",
            "json",
        ]
        rc, executable_compiled = run_json(executable_compile_cmd)
        expect(rc == 0 and executable_compiled.get("status") == "written", f"compile executable work units failed: {executable_compiled}", problems)
        executable_contract = json.loads(executable_contract_path.read_text(encoding="utf-8")) if executable_contract_path.exists() else {}
        expect(bool(executable_contract), "explicit Ultra compiler command must create a contract", problems)
        if executable_contract:
            check_profile_contract("explicit Ultra compiler contract", executable_contract, "ultra", "not-required", "pending", 8, problems)
            check_contract_validation("explicit Ultra compiler contract", executable_contract_path, problems)
        executable_runtime = executable_contract.get("runtime_execution_layer", {})
        expect(executable_runtime.get("status") == "ready", "explicit executable work unit must make runtime execution layer ready", problems)
        expect(executable_runtime.get("executable_work_unit_count") == 1, "runtime execution layer must count explicit executable work unit", problems)
        expect(executable_runtime.get("executable_work_unit_ids") == ["exec-runtime-command"], "runtime execution layer must expose executable work unit id only", problems)
        expect(len(executable_contract.get("planner_work_units", [])) == len(contract_units), "contract must preserve planner_work_units separately", problems)
        expect(len(executable_contract.get("executable_work_units", [])) == 1, "contract must persist executable_work_units separately", problems)
        expect(executable_contract.get("executable_work_units", [{}])[0].get("execution_claim") == "not_executed", "materialized executable work unit must not claim execution", problems)

        plan = plan_adaptive_concurrency(
            {
                "requested_skill": "wuyong-habit-ultra",
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "runtime_spawn_capacity": 8,
                "current_active_agent_count": 0,
                "continuous_refill": True,
                "ready_work_units": contract_units,
            }
        )
        expect(plan.get("work_unit_contract_status") == "ok", f"compiled units must satisfy habit planner: {plan.get('work_unit_contract_violations')}", problems)
        expect(plan.get("spawn_decision") == "spawn", f"compiled units must be spawnable: {plan.get('spawn_decision')}", problems)
        expect(plan.get("continuous_refill", {}).get("enabled") is True, "planner must keep continuous_refill enabled", problems)
        expect(plan.get("continuous_refill", {}).get("status") in {"refill_required", "refill_ready"}, "planner must require/ready refill for compiled units", problems)
        expect(plan.get("runnable_now_count", 0) >= 2, f"compiled units should expose at least two runnable first-wave units: {plan.get('runnable_now_count')}", problems)
        by_id = {str(unit.get("work_unit_id") or ""): unit for unit in packet_units}
        auditor = dict(by_id.get("auditor-worker") or {})
        if auditor:
            auditor["depends_on"] = []
            auditor_peer = dict(auditor)
            auditor_peer["work_unit_id"] = "auditor-worker-peer"
            auditor_peer["scope"] = "audit peer"
            auditor_peer["scope_key"] = "audit:peer"
            auditor_plan = plan_adaptive_concurrency(
                {
                    "requested_skill": "wuyong-habit",
                    "requested_profile": "full",
                    "task_phase": "execution",
                    "host_delegation_capability": "available",
                    "runtime_spawn_capacity": 4,
                    "current_active_agent_count": 0,
                    "closed_agent_count": 2,


                    "continuous_refill": True,
                    "remaining_readonly_auditor_units": 2,
                    "ready_work_units": [auditor, auditor_peer],
                }
            )
            expect(auditor_plan.get("continuous_refill", {}).get("refill_unit_kind") == "auditor", f"readonly workflow auditor must remain auditor kind: {auditor_plan.get('continuous_refill')}", problems)
            expect(auditor_plan.get("spawn_batch_size") == 2, f"readonly workflow auditor refill must spawn both auditors: {auditor_plan.get('spawn_batch_size')}", problems)
    legacy_contract_path = ROOT / "wuyong-workflow-runtime" / "selftests" / "sample-workflow-contract.json"
    check_contract_validation(
        "legacy Ultra contract compatibility",
        legacy_contract_path,
        problems,
    )


def check_compiler_profile_matrix(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        slice_path = root / "slice.json"
        refs_path = root / "refs.json"
        output_path = root / "lite-ref-contract.json"
        write_json(slice_path, sample_slice())
        write_json(
            refs_path,
            {
                "repo_identity": "workflow-profile-selftest",
                "refs": [
                    {
                        "label": "main branch",
                        "ref": "refs/heads/main",
                    }
                ],
            },
        )
        rc, compiled = run_json(
            [
                sys.executable,
                str(COMPILER),
                "compile-ref-matrix-analysis",
                "--slice-contract",
                str(slice_path),
                "--refs",
                str(refs_path),
                "--workflow-id",
                "wf-lite-ref-profile",
                "--output",
                str(output_path),
                "--requested-habit-profile",
                "lite",
                "--resolved-habit-profile",
                "not-required",
                "--habit-profile-binding-status",
                "pending",
                "--format",
                "json",
            ]
        )
        expect(rc == 0 and compiled.get("status") == "written", f"lite ref compiler failed: {compiled}", problems)
        contract = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() else {}
        expect(bool(contract), "lite ref compiler must create a contract", problems)
        if contract:
            check_profile_contract("lite ref compiler contract", contract, "lite", "not-required", "pending", 2, problems)
            check_contract_validation("lite ref compiler contract", output_path, problems)

        for resolved_profile, baseline in (("lite", 2), ("full", 4), ("ultra", 8)):
            matrix_output = root / f"auto-resolved-{resolved_profile}.json"
            rc, matrix_compiled = run_json(
                [
                    sys.executable,
                    str(COMPILER),
                    "compile-from-slice",
                    "--slice-contract",
                    str(slice_path),
                    "--pattern",
                    "fan-out-and-synthesize",
                    "--workflow-id",
                    f"wf-auto-{resolved_profile}",
                    "--output",
                    str(matrix_output),
                    "--requested-habit-profile",
                    "auto",
                    "--resolved-habit-profile",
                    resolved_profile,
                    "--habit-profile-binding-status",
                    "resolved",
                    "--format",
                    "json",
                ]
            )
            expect(rc == 0 and matrix_compiled.get("status") == "written", f"auto->{resolved_profile} compiler failed: {matrix_compiled}", problems)
            matrix_contract = json.loads(matrix_output.read_text(encoding="utf-8")) if matrix_output.exists() else {}
            expect(bool(matrix_contract), f"auto->{resolved_profile} compiler must create a contract", problems)
            if matrix_contract:
                check_profile_contract(
                    f"auto->{resolved_profile} contract",
                    matrix_contract,
                    "auto",
                    resolved_profile,
                    "resolved",
                    baseline,
                    problems,
                )
                check_contract_validation(f"auto->{resolved_profile} contract", matrix_output, problems)

        for label, requested, resolved, binding in (
            ("auto-pending", "auto", "not-required", "pending"),
            ("explicit-ultra-mismatch", "ultra", "full", "resolved"),
        ):
            invalid_output = root / f"invalid-{label}.json"
            rc, invalid = run_json(
                [
                    sys.executable,
                    str(COMPILER),
                    "compile-from-slice",
                    "--slice-contract",
                    str(slice_path),
                    "--pattern",
                    "fan-out-and-synthesize",
                    "--workflow-id",
                    f"wf-invalid-{label}",
                    "--output",
                    str(invalid_output),
                    "--requested-habit-profile",
                    requested,
                    "--resolved-habit-profile",
                    resolved,
                    "--habit-profile-binding-status",
                    binding,
                    "--format",
                    "json",
                ]
            )
            expect(rc != 0 and invalid.get("status") == "FAIL", f"{label} compiler input must be rejected: {invalid}", problems)
            expect(not invalid_output.exists(), f"{label} must not create a runnable contract", problems)

def check_orchestrator_markers(problems: list[str]) -> None:
    text = read_text(ORCHESTRATOR)
    for marker in ("continuous_refill", "next_refill_action", "refill_behavior", "remaining_work_units"):
        expect(marker in text, f"orchestrator missing marker: {marker}", problems)


def main() -> int:
    problems: list[str] = []
    check_compiler_profile_matrix(problems)
    check_ultra_workflow_fallback_materialization(problems)
    check_bridge_and_contract(problems)
    check_orchestrator_markers(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
