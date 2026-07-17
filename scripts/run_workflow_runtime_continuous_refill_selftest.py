#!/usr/bin/env python3
"""Selftest workflow-runtime continuous refill route and contract metadata."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from skill_capability_lib import ROOT, read_text
from habit_concurrency import plan_adaptive_concurrency


BRIDGE = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
COMPILER = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_pattern_compiler.py"
ORCHESTRATOR = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_orchestrator.py"
WORKFLOWD = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflowd.py"
FOUNDATION_CTL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-runtime-foundation" / "assets" / "runtime" / "foundationctl.py"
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
    proc = subprocess.run(cmd, cwd=ROOT, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if proc.returncode != 0:
        payload.setdefault("status", "FAIL")
        payload.setdefault("stderr", proc.stderr.strip())
    return proc.returncode, payload


def collect_json_process(process: subprocess.Popen[str], *, timeout: float = 30.0) -> tuple[int, dict[str, Any]]:
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        stdout, stderr = process.communicate()
        return -1, {
            "status": "FAIL",
            "error_code": "process_timeout",
            "stdout": stdout,
            "stderr": stderr,
        }
    try:
        payload = json.loads(stdout) if stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {"status": "FAIL", "stdout": stdout, "stderr": stderr}
    if process.returncode != 0:
        payload.setdefault("status", "FAIL")
        payload.setdefault("stderr", stderr.strip())
    return int(process.returncode or 0), payload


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

def check_foundation_assignment_identity(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="foundation-assignment-") as tmp:
        root = Path(tmp)
        runtime_root = root / "runtime"
        results: list[Path] = []
        for index, assignment_id in enumerate(("assignment-a", "assignment-b", "assignment-a"), start=1):
            result_path = root / f"result-{index}.json"
            write_json(
                result_path,
                {
                    "assignment_id": assignment_id,
                    "runtime_agent_id": "agent-reused",
                    "work_unit_id": f"wu-{index}",
                    "scope": f"scope-{index}",
                    "status": "done",
                    "one_line_result": "ok",
                    "findings": [],
                    "evidence_links": [f"artifact://assignment/{index}"],
                },
            )
            results.append(result_path)
        payloads: list[dict[str, Any]] = []
        return_codes: list[int] = []
        for result_path in results:
            rc, payload = run_json(
                [
                    sys.executable,
                    str(FOUNDATION_CTL),
                    "--runtime-root",
                    str(runtime_root),
                    "spawn",
                    "ingest-result",
                    "--run-id",
                    "run-assignment-selftest",
                    "--result",
                    str(result_path),
                    "--format",
                    "json",
                ]
            )
            return_codes.append(rc)
            payloads.append(payload)
        expect(
            return_codes[:2] == [0, 0] and [item.get("delegation_id") for item in payloads[:2]] == ["assignment-a", "assignment-b"],
            f"one runtime thread must ingest two serial unique assignments: {payloads}",
            problems,
        )
        expect(
            payloads[2].get("error_code") == "duplicate_delegation_identity",
            f"duplicate assignment identity must still be rejected: {payloads[2]}",
            problems,
        )


        assignment_only_path = root / "result-assignment-only.json"
        write_json(
            assignment_only_path,
            {
                "assignment_id": "assignment-without-real-agent",
                "work_unit_id": "wu-assignment-only",
                "scope": "scope-assignment-only",
                "status": "done",
                "one_line_result": "must fail",
                "findings": [],
                "evidence_links": ["artifact://assignment/without-agent"],
            },
        )
        rc, assignment_only = run_json(
            [
                sys.executable,
                str(FOUNDATION_CTL),
                "--runtime-root",
                str(runtime_root),
                "spawn",
                "ingest-result",
                "--run-id",
                "run-assignment-selftest",
                "--result",
                str(assignment_only_path),
                "--format",
                "json",
            ]
        )
        expect(
            rc != 0 and assignment_only.get("error_code") == "missing_agent_id",
            f"assignment identity must not replace real runtime agent evidence: {assignment_only}",
            problems,
        )

def check_assignment_ledger_and_partial_barrier(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflow-refill-ledger-") as tmp:
        root = Path(tmp)
        state_path = root / "workflow-state.json"
        work_unit_ids = ["wu-done", "wu-inflight", "wu-ready", "wu-other"]
        prompts: dict[str, str] = {}
        for work_unit_id in work_unit_ids:
            prompt = root / f"{work_unit_id}.md"
            prompt.write_text(f"# {work_unit_id}\n", encoding="utf-8")
            prompts[work_unit_id] = str(prompt)
        contract_path = root / "contract.json"
        write_json(
            contract_path,
            {
                "allowed_reads": work_unit_ids,
                "allowed_files": [],
                "no_touch": [],
                "finding_dedupe_policy": {},
                "finding_verification_policy": "all-findings",
            },
        )
        done_result_path = root / "wu-done-result.json"
        write_json(
            done_result_path,
            {
                "assignment_id": "assignment-done",
                "runtime_agent_id": "agent-reuse",
                "work_unit_id": "wu-done",
                "scope": "wu-done",
                "role": "reader",
                "status": "done",
                "one_line_result": "already done",
                "findings": [],
                "evidence_links": ["artifact://ledger/done"],
            },
        )
        state = {
            "workflow_id": "wf-ledger-selftest",
            "run_id": "run-ledger-selftest",
            "workflow_root": str(root),
            "workflow_state_path": str(state_path),
            "status": "worker_results_partial",
            "completion_decision": "unverified",
            "finding_gate_status": "not_ready",
            "continuous_refill": {"enabled": True},
            "contract_path": str(contract_path),
            "foundation_ctl": str(FOUNDATION_CTL),
            "runtime_root": str(root / "runtime"),
            "work_units": [{"work_unit_id": item, "role": "reader", "scope": item, "allowed_paths": [item]} for item in work_unit_ids],
            "worker_prompts": prompts,
            "worker_results": {"wu-done": str(done_result_path)},
            "worker_assignments": {
                "assignment-done": {
                    "assignment_id": "assignment-done",
                    "sequence": 1,
                    "work_unit_id": "wu-done",
                    "runtime_agent_id": "agent-reuse",
                    "status": "completed",
                    "result_ingested": True,
                    "requeue_allowed": False,
                },
                "assignment-inflight": {
                    "assignment_id": "assignment-inflight",
                    "sequence": 2,
                    "work_unit_id": "wu-inflight",
                    "runtime_agent_id": "agent-active",
                    "status": "inflight",
                    "result_ingested": False,
                    "requeue_allowed": False,
                },
            },
            "assignment_sequence": 2,
            "verifier_prompts": {},
            "verifier_results": {},
            "verifier_targets_path": "",
            "finding_index_path": "",
            "synthesis_json_path": "",
        }
        write_json(state_path, state)
        rc, status = run_json([sys.executable, str(ORCHESTRATOR), "status", "--workflow-state", str(state_path), "--format", "json"])
        expect(rc == 0 and status.get("status") == "workflow_status", f"ledger status command failed: {status}", problems)
        expect(set(status.get("ready_work_unit_ids", [])) == {"wu-ready", "wu-other"}, f"only genuinely ready units may be delegated: {status}", problems)
        expect(status.get("inflight_work_unit_ids") == ["wu-inflight"], f"inflight work must be reported separately: {status}", problems)
        expect(
            [item.get("work_unit_id") for item in status.get("awaiting_worker_results", [])] == ["wu-inflight"],
            f"dispatched work must remain visible to result intake without becoming ready again: {status}",
            problems,
        )
        expect(status.get("counts", {}).get("ready_worker_results") == 2, f"ready worker count must exclude inflight work: {status}", problems)
        expect(status.get("counts", {}).get("awaiting_worker_results") == 1, f"awaiting worker count must include inflight work: {status}", problems)
        expect(status.get("next_action") == "host_delegate_workers", f"ready work must refill without re-dispatching inflight work: {status}", problems)
        rc, packet = run_json([sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"])
        expect(rc == 0 and packet.get("status") == "host_delegation_packet_ready", f"delegation packet failed: {packet}", problems)
        pending_by_unit = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
        ready_assignment_id = str(pending_by_unit.get("wu-ready", {}).get("assignment_id") or "")
        other_assignment_id = str(pending_by_unit.get("wu-other", {}).get("assignment_id") or "")
        expect(bool(ready_assignment_id and other_assignment_id), f"ready work must receive stable pre-dispatch assignment ids: {packet}", problems)
        rc, repeated_packet = run_json([sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"])
        repeated_by_unit = {str(item.get("work_unit_id") or ""): item for item in repeated_packet.get("pending_worker_prompts", [])}
        expect(
            rc == 0 and str(repeated_by_unit.get("wu-ready", {}).get("assignment_id") or "") == ready_assignment_id,
            f"pre-dispatch assignment id must remain stable across packet refreshes: {repeated_packet}",
            problems,
        )
        worker_result_template = json.loads((ROOT / "wuyong-workflow-runtime" / "templates" / "worker-result.json").read_text(encoding="utf-8"))
        expect("assignment_id" in worker_result_template, f"worker result template must expose assignment_id: {worker_result_template}", problems)
        intake_manifest_path = Path(str(packet.get("result_intake_manifest_path") or ""))
        intake_manifest = json.loads(intake_manifest_path.read_text(encoding="utf-8")) if intake_manifest_path.is_file() else {}
        expect("assignment_id" in intake_manifest.get("worker_required_fields", []), f"result intake contract must require assignment_id: {intake_manifest}", problems)
        ready_prompt_path = Path(str(pending_by_unit.get("wu-ready", {}).get("prompt_path") or ""))
        ready_prompt = ready_prompt_path.read_text(encoding="utf-8") if ready_prompt_path.is_file() else ""
        expect(f"assignment_id: {ready_assignment_id}" in ready_prompt, f"assignment-bound prompt must inject exact assignment id: {ready_prompt}", problems)
        expect("runtime_agent_id or spawn_call_id" in ready_prompt, f"assignment-bound prompt must still require real agent identity: {ready_prompt}", problems)
        expect(
            f"--assignment-id {ready_assignment_id}" in str(pending_by_unit.get("wu-ready", {}).get("assignment_event_command") or ""),
            f"dispatch event command must use the pre-bound assignment id: {pending_by_unit.get('wu-ready')}",
            problems,
        )

        rc, missing_dispatch_agent = run_json(
            [
                sys.executable,
                str(ORCHESTRATOR),
                "record-worker-assignment-event",
                "--workflow-state",
                str(state_path),
                "--event",
                "dispatched",
                "--work-unit-id",
                "wu-ready",
                "--assignment-id",
                ready_assignment_id,
                "--dispatch-method",
                "followup_task",
                "--format",
                "json",
            ]
        )
        expect(
            rc != 0 and missing_dispatch_agent.get("error_code") == "missing_agent_id",
            f"dispatch ledger must require real host agent evidence: {missing_dispatch_agent}",
            problems,
        )

        rc, reuse = run_json(
            [
                sys.executable,
                str(ORCHESTRATOR),
                "record-worker-assignment-event",
                "--workflow-state",
                str(state_path),
                "--event",
                "dispatched",
                "--work-unit-id",
                "wu-ready",
                "--assignment-id",
                ready_assignment_id,
                "--runtime-agent-id",
                "agent-reuse",
                "--dispatch-method",
                "followup_task",
                "--format",
                "json",
            ]
        )
        expect(reuse.get("status") == "assignment_event_recorded", f"terminal agent thread must be reusable with a new assignment: {reuse}", problems)
        rc, duplicate_active = run_json(
            [
                sys.executable,
                str(ORCHESTRATOR),
                "record-worker-assignment-event",
                "--workflow-state",
                str(state_path),
                "--event",
                "dispatched",
                "--work-unit-id",
                "wu-other",
                "--assignment-id",
                other_assignment_id,
                "--runtime-agent-id",
                "agent-reuse",
                "--dispatch-method",
                "followup_task",
                "--format",
                "json",
            ]
        )
        expect(duplicate_active.get("error_code") == "runtime_agent_already_inflight", f"one runtime thread must not receive two simultaneous assignments: {duplicate_active}", problems)
        wrong_assignment_result_path = root / "wu-ready-wrong-assignment.json"
        write_json(
            wrong_assignment_result_path,
            {
                "assignment_id": "assignment-wrong",
                "runtime_agent_id": "agent-reuse",
                "work_unit_id": "wu-ready",
                "scope": "wu-ready",
                "role": "reader",
                "status": "done",
                "one_line_result": "must fail with wrong assignment",
                "findings": [],
                "evidence_links": ["artifact://ledger/wrong-assignment"],
            },
        )
        rc, wrong_assignment_result = run_json(
            [sys.executable, str(ORCHESTRATOR), "ingest-worker-result", "--workflow-state", str(state_path), "--result", str(wrong_assignment_result_path), "--format", "json"]
        )
        expect(
            rc != 0 and wrong_assignment_result.get("error_code") == "assignment_not_found",
            f"workflow intake must reject a real agent result bound to the wrong assignment: {wrong_assignment_result}",
            problems,
        )
        assignment_only_result_path = root / "wu-ready-assignment-only.json"
        write_json(
            assignment_only_result_path,
            {
                "assignment_id": ready_assignment_id,
                "work_unit_id": "wu-ready",
                "scope": "wu-ready",
                "role": "reader",
                "status": "done",
                "one_line_result": "must fail without real agent",
                "findings": [],
                "evidence_links": ["artifact://ledger/assignment-only"],
            },
        )
        rc, assignment_only_result = run_json(
            [sys.executable, str(ORCHESTRATOR), "ingest-worker-result", "--workflow-state", str(state_path), "--result", str(assignment_only_result_path), "--format", "json"]
        )
        expect(
            rc != 0 and assignment_only_result.get("error_code") == "missing_worker_result_fields",
            f"workflow intake must reject assignment-only result evidence: {assignment_only_result}",
            problems,
        )

        valid_result_path = root / "wu-ready-valid.json"
        write_json(
            valid_result_path,
            {
                "assignment_id": ready_assignment_id,
                "runtime_agent_id": "agent-reuse",
                "work_unit_id": "wu-ready",
                "scope": "wu-ready",
                "role": "reader",
                "status": "done",
                "one_line_result": "assignment-bound result accepted",
                "findings": [],
                "evidence_links": ["artifact://ledger/valid"],
            },
        )
        rc, valid_result = run_json(
            [sys.executable, str(ORCHESTRATOR), "ingest-worker-result", "--workflow-state", str(state_path), "--result", str(valid_result_path), "--format", "json"]
        )
        expect(rc == 0 and valid_result.get("status") == "worker_results_partial", f"assignment plus real agent evidence must ingest end to end: {valid_result}", problems)
        updated_state = json.loads(state_path.read_text(encoding="utf-8"))
        updated_assignment = updated_state.get("worker_assignments", {}).get(ready_assignment_id, {})
        expect(updated_assignment.get("result_ingested") is True, f"successful intake must close the exact assignment ledger record: {updated_assignment}", problems)
        rc, verifier = run_json([sys.executable, str(ORCHESTRATOR), "build-verifier-wave", "--workflow-state", str(state_path), "--format", "json"])
        expect(verifier.get("error_code") == "worker_results_partial", f"partial worker results must not enter verifier wave: {verifier}", problems)


def write_assignment_fixture(root: Path, work_unit_ids: list[str]) -> Path:
    state_path = root / "workflow-state.json"
    prompts: dict[str, str] = {}
    for work_unit_id in work_unit_ids:
        prompt = root / f"{work_unit_id}.md"
        prompt.write_text(
            f"# Worker Prompt\nwork_unit_id: {work_unit_id}\nrole: reader\nscope: {work_unit_id}\n",
            encoding="utf-8",
        )
        prompts[work_unit_id] = str(prompt)
    contract_path = root / "contract.json"
    write_json(
        contract_path,
        {
            "allowed_reads": work_unit_ids,
            "allowed_files": [],
            "no_touch": [],
            "finding_dedupe_policy": {},
            "finding_verification_policy": "all-findings",
        },
    )
    write_json(
        state_path,
        {
            "workflow_id": "wf-assignment-fixture",
            "run_id": "run-assignment-fixture",
            "workflow_root": str(root),
            "workflow_state_path": str(state_path),
            "status": "worker_prompts_ready",
            "completion_decision": "unverified",
            "finding_gate_status": "not_ready",
            "continuous_refill": {"enabled": True},
            "contract_path": str(contract_path),
            "foundation_ctl": str(FOUNDATION_CTL),
            "runtime_root": str(root / "runtime"),
            "work_units": [
                {"work_unit_id": item, "role": "reader", "scope": item, "allowed_paths": [item]}
                for item in work_unit_ids
            ],
            "worker_prompts": prompts,
            "worker_results": {},
            "worker_assignments": {},
            "assignment_sequence": 0,
            "verifier_prompts": {},
            "verifier_results": {},
            "verifier_targets_path": "",
            "finding_index_path": "",
            "synthesis_json_path": "",
        },
    )
    return state_path


def check_terminal_assignment_identity_binding(problems: list[str]) -> None:
    for event in ("completed", "failed", "closed", "cancelled", "cleaned", "stale"):
        with tempfile.TemporaryDirectory(prefix=f"workflow-{event}-identity-") as tmp:
            root = Path(tmp)
            work_unit_id = f"wu-{event}-identity"
            owner_identity = f"runtime-{event}-owner"
            state_path = write_assignment_fixture(root, [work_unit_id])
            rc, packet = run_json(
                [sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"]
            )
            pending = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
            assignment_id = str(pending.get(work_unit_id, {}).get("assignment_id") or "")
            expect(rc == 0 and bool(assignment_id), f"{event} identity fixture packet failed: {packet}", problems)
            rc, dispatched = run_json(
                assignment_event_command(
                    state_path,
                    event="dispatched",
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    runtime_agent_id=owner_identity,
                )
            )
            expect(rc == 0 and dispatched.get("slot_released") is False, f"{event} identity fixture dispatch failed: {dispatched}", problems)

            before_missing = state_path.read_text(encoding="utf-8")
            rc, missing = run_json(
                assignment_event_command(
                    state_path,
                    event=event,
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                )
            )
            expect(
                rc != 0 and missing.get("error_code") == "missing_agent_id" and missing.get("slot_released") is False,
                f"{event} must require the assigned real runtime identity: {missing}",
                problems,
            )
            expect(
                state_path.read_text(encoding="utf-8") == before_missing,
                f"missing {event} identity must not mutate workflow state",
                problems,
            )

            before_wrong = state_path.read_text(encoding="utf-8")
            rc, wrong = run_json(
                assignment_event_command(
                    state_path,
                    event=event,
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    runtime_agent_id=f"runtime-{event}-impostor",
                )
            )
            expect(
                rc != 0 and wrong.get("error_code") == "assignment_agent_identity_mismatch" and wrong.get("slot_released") is False,
                f"{event} must reject a different real runtime identity: {wrong}",
                problems,
            )
            expect(
                state_path.read_text(encoding="utf-8") == before_wrong,
                f"wrong {event} identity must not mutate workflow state",
                problems,
            )

            rc, terminal = run_json(
                assignment_event_command(
                    state_path,
                    event=event,
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    spawn_call_id=owner_identity,
                )
            )
            expected_slot_released = event != "stale"
            expect(
                rc == 0
                and terminal.get("slot_released") is expected_slot_released
                and terminal.get("assignment", {}).get("status") == event,
                f"matching cross-field {event} identity must record the event with correct slot state: {terminal}",
                problems,
            )

            before_wrong_repeat = state_path.read_text(encoding="utf-8")
            rc, wrong_repeat = run_json(
                assignment_event_command(
                    state_path,
                    event=event,
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    runtime_agent_id=f"runtime-{event}-impostor",
                )
            )
            expect(
                rc != 0
                and wrong_repeat.get("error_code") == "assignment_agent_identity_mismatch"
                and wrong_repeat.get("slot_released") is False,
                f"idempotent {event} check must reject a different real runtime identity: {wrong_repeat}",
                problems,
            )
            expect(
                state_path.read_text(encoding="utf-8") == before_wrong_repeat,
                f"wrong repeated {event} identity must not mutate workflow state",
                problems,
            )

            rc, repeated = run_json(
                assignment_event_command(
                    state_path,
                    event=event,
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    spawn_call_id=owner_identity,
                )
            )
            expect(
                rc == 0 and repeated.get("idempotent") is True and repeated.get("slot_released") is False,
                f"matching repeated {event} identity must remain idempotent without releasing another slot: {repeated}",
                problems,
            )


def assignment_event_command(
    state_path: Path,
    *,
    event: str,
    work_unit_id: str,
    assignment_id: str,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
) -> list[str]:
    command = [
        sys.executable,
        str(ORCHESTRATOR),
        "record-worker-assignment-event",
        "--workflow-state",
        str(state_path),
        "--event",
        event,
        "--work-unit-id",
        work_unit_id,
        "--assignment-id",
        assignment_id,
        "--format",
        "json",
    ]
    if runtime_agent_id:
        command.extend(["--runtime-agent-id", runtime_agent_id])
    if spawn_call_id:
        command.extend(["--spawn-call-id", spawn_call_id])
    return command


def check_stale_recovery_and_result_binding(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflow-stale-recovery-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-stale", "wu-ready"])
        rc, packet = run_json(
            [sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"]
        )
        pending = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
        stale_assignment_id = str(pending.get("wu-stale", {}).get("assignment_id") or "")
        ready_assignment_id = str(pending.get("wu-ready", {}).get("assignment_id") or "")
        expect(rc == 0 and stale_assignment_id and ready_assignment_id, f"stale fixture packet failed: {packet}", problems)

        rc, dispatched = run_json(
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id="wu-stale",
                assignment_id=stale_assignment_id,
                runtime_agent_id="runtime-thread-a",
            )
        )
        expect(rc == 0 and dispatched.get("slot_released") is False, f"dispatch event failed: {dispatched}", problems)
        rc, stale = run_json(
            assignment_event_command(
                state_path,
                event="stale",
                work_unit_id="wu-stale",
                assignment_id=stale_assignment_id,
                runtime_agent_id="runtime-thread-a",
            )
        )
        expect(rc == 0 and stale.get("slot_released") is False, f"stale must keep occupying its slot: {stale}", problems)
        rc, repeated_stale = run_json(
            assignment_event_command(
                state_path,
                event="stale",
                work_unit_id="wu-stale",
                assignment_id=stale_assignment_id,
                spawn_call_id="runtime-thread-a",
            )
        )
        expect(
            rc == 0 and repeated_stale.get("idempotent") is True and repeated_stale.get("slot_released") is False,
            f"repeated stale event must be idempotent: {repeated_stale}",
            problems,
        )
        rc, status = run_json([sys.executable, str(ORCHESTRATOR), "status", "--workflow-state", str(state_path), "--format", "json"])
        expect(status.get("next_action") == "cleanup_or_reattach_stale_assignment", f"stale recovery must outrank ready refill: {status}", problems)
        expect(status.get("counts", {}).get("stale_worker_results") == 1, f"stale count missing: {status}", problems)
        expect(status.get("counts", {}).get("slot_occupying_worker_results") == 1, f"stale assignment must count as slot occupying: {status}", problems)
        expect(status.get("stale_work_unit_ids") == ["wu-stale"], f"stale status fields missing: {status}", problems)

        rc, stale_redispatch = run_json(
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id="wu-stale",
                assignment_id=stale_assignment_id,
                runtime_agent_id="runtime-thread-a",
            )
        )
        expect(
            rc != 0 and stale_redispatch.get("error_code") == "stale_assignment_requires_reattached_event",
            f"stale assignment must require explicit reattached event: {stale_redispatch}",
            problems,
        )
        rc, wrong_reattach = run_json(
            assignment_event_command(
                state_path,
                event="reattached",
                work_unit_id="wu-stale",
                assignment_id=stale_assignment_id,
                runtime_agent_id="runtime-thread-other",
            )
        )
        expect(
            rc != 0 and wrong_reattach.get("error_code") == "assignment_agent_identity_mismatch",
            f"reattach must bind to the original real runtime thread: {wrong_reattach}",
            problems,
        )
        rc, reattached = run_json(
            assignment_event_command(
                state_path,
                event="reattached",
                work_unit_id="wu-stale",
                assignment_id=stale_assignment_id,
                spawn_call_id="runtime-thread-a",
            )
        )
        expect(
            rc == 0 and reattached.get("slot_released") is False and reattached.get("assignment", {}).get("status") == "inflight",
            f"cross-field same real identity must restore stale assignment to inflight: {reattached}",
            problems,
        )
        rc, cross_field_duplicate = run_json(
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id="wu-ready",
                assignment_id=ready_assignment_id,
                spawn_call_id="runtime-thread-a",
            )
        )
        expect(
            rc != 0 and cross_field_duplicate.get("error_code") == "runtime_agent_already_inflight",
            f"cross-field real identity collision must reject a second inflight assignment: {cross_field_duplicate}",
            problems,
        )

        wrong_unit_path = root / "wrong-unit.json"
        write_json(
            wrong_unit_path,
            {
                "assignment_id": stale_assignment_id,
                "spawn_call_id": "runtime-thread-a",
                "work_unit_id": "wu-ready",
                "scope": "wu-ready",
                "role": "reader",
                "status": "done",
                "one_line_result": "wrong work unit",
                "findings": [],
                "evidence_links": ["artifact://stale/wrong-unit"],
            },
        )
        before_wrong_unit = state_path.read_text(encoding="utf-8")
        rc, wrong_unit = run_json(
            [sys.executable, str(ORCHESTRATOR), "ingest-worker-result", "--workflow-state", str(state_path), "--result", str(wrong_unit_path), "--format", "json"]
        )
        expect(rc != 0 and wrong_unit.get("error_code") == "assignment_work_unit_mismatch", f"assignment/work-unit mismatch must fail: {wrong_unit}", problems)
        expect(state_path.read_text(encoding="utf-8") == before_wrong_unit, "rejected wrong-unit result must not mutate workflow state", problems)

        missing_path = root / "missing-fields.json"
        write_json(
            missing_path,
            {
                "assignment_id": stale_assignment_id,
                "spawn_call_id": "runtime-thread-a",
                "work_unit_id": "wu-stale",
                "scope": "wu-stale",
                "status": "done",
                "one_line_result": "missing role",
                "findings": [],
                "evidence_links": ["artifact://stale/missing"],
            },
        )
        before_missing = state_path.read_text(encoding="utf-8")
        rc, missing = run_json(
            [sys.executable, str(ORCHESTRATOR), "ingest-worker-result", "--workflow-state", str(state_path), "--result", str(missing_path), "--format", "json"]
        )
        expect(rc != 0 and missing.get("error_code") == "missing_worker_result_fields", f"declared worker fields must be enforced: {missing}", problems)
        expect(state_path.read_text(encoding="utf-8") == before_missing, "rejected incomplete result must not mutate workflow state", problems)

        wrong_identity_path = root / "wrong-identity.json"
        write_json(
            wrong_identity_path,
            {
                "assignment_id": stale_assignment_id,
                "runtime_agent_id": "runtime-thread-other",
                "work_unit_id": "wu-stale",
                "scope": "wu-stale",
                "role": "reader",
                "status": "done",
                "one_line_result": "wrong identity",
                "findings": [],
                "evidence_links": ["artifact://stale/wrong-identity"],
            },
        )
        before_wrong_identity = state_path.read_text(encoding="utf-8")
        rc, wrong_identity = run_json(
            [sys.executable, str(ORCHESTRATOR), "ingest-worker-result", "--workflow-state", str(state_path), "--result", str(wrong_identity_path), "--format", "json"]
        )
        expect(rc != 0 and wrong_identity.get("error_code") == "assignment_agent_identity_mismatch", f"result identity must match assignment identity: {wrong_identity}", problems)
        expect(state_path.read_text(encoding="utf-8") == before_wrong_identity, "rejected wrong-identity result must not mutate workflow state", problems)

        valid_path = root / "valid-cross-field.json"
        write_json(
            valid_path,
            {
                "assignment_id": stale_assignment_id,
                "spawn_call_id": "runtime-thread-a",
                "work_unit_id": "wu-stale",
                "scope": "wu-stale",
                "role": "reader",
                "status": "done",
                "one_line_result": "cross-field identity accepted",
                "findings": [],
                "evidence_links": ["artifact://stale/valid"],
            },
        )
        rc, valid = run_json(
            [sys.executable, str(ORCHESTRATOR), "ingest-worker-result", "--workflow-state", str(state_path), "--result", str(valid_path), "--format", "json"]
        )
        expect(rc == 0 and valid.get("status") == "worker_results_partial", f"reattached assignment must accept original real thread result: {valid}", problems)


def check_stale_terminal_transition_barrier(problems: list[str]) -> None:
    for event in ("completed", "failed", "closed", "cancelled"):
        with tempfile.TemporaryDirectory(prefix=f"workflow-stale-{event}-") as tmp:
            root = Path(tmp)
            work_unit_id = f"wu-stale-{event}"
            state_path = write_assignment_fixture(root, [work_unit_id])
            rc, packet = run_json(
                [sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"]
            )
            pending = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
            assignment_id = str(pending.get(work_unit_id, {}).get("assignment_id") or "")
            expect(rc == 0 and bool(assignment_id), f"{event} stale transition fixture packet failed: {packet}", problems)
            rc, dispatched = run_json(
                assignment_event_command(
                    state_path,
                    event="dispatched",
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    runtime_agent_id=f"runtime-stale-{event}",
                )
            )
            expect(rc == 0 and dispatched.get("slot_released") is False, f"{event} stale fixture dispatch failed: {dispatched}", problems)
            rc, stale = run_json(
                assignment_event_command(
                    state_path,
                    event="stale",
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    runtime_agent_id=f"runtime-stale-{event}",
                )
            )
            expect(rc == 0 and stale.get("slot_released") is False, f"{event} stale fixture did not enter stale state: {stale}", problems)
            state_before_forbidden_transition = state_path.read_text(encoding="utf-8")
            rc, forbidden = run_json(
                assignment_event_command(
                    state_path,
                    event=event,
                    work_unit_id=work_unit_id,
                    assignment_id=assignment_id,
                    spawn_call_id=f"runtime-stale-{event}",
                )
            )
            expect(
                rc != 0 and forbidden.get("slot_released") is False,
                f"stale assignment must reject direct {event} without releasing its slot: {forbidden}",
                problems,
            )
            expect(
                state_path.read_text(encoding="utf-8") == state_before_forbidden_transition,
                f"rejected stale->{event} transition must leave workflow state byte-for-byte unchanged",
                problems,
            )
            state = json.loads(state_path.read_text(encoding="utf-8"))
            assignment = state.get("worker_assignments", {}).get(assignment_id, {})
            expect(assignment.get("status") == "stale", f"rejected stale->{event} transition must preserve stale status: {assignment}", problems)
            rc, status = run_json([sys.executable, str(ORCHESTRATOR), "status", "--workflow-state", str(state_path), "--format", "json"])
            expect(
                rc == 0 and status.get("counts", {}).get("slot_occupying_worker_results") == 1,
                f"rejected stale->{event} transition must keep the slot occupied: {status}",
                problems,
            )

    with tempfile.TemporaryDirectory(prefix="workflow-stale-cleaned-") as tmp:
        root = Path(tmp)
        work_unit_id = "wu-stale-cleaned"
        state_path = write_assignment_fixture(root, [work_unit_id])
        rc, packet = run_json(
            [sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"]
        )
        pending = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
        assignment_id = str(pending.get(work_unit_id, {}).get("assignment_id") or "")
        expect(rc == 0 and bool(assignment_id), f"cleaned stale transition fixture packet failed: {packet}", problems)
        run_json(
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id=work_unit_id,
                assignment_id=assignment_id,
                runtime_agent_id="runtime-stale-cleaned",
            )
        )
        run_json(
            assignment_event_command(
                state_path,
                event="stale",
                work_unit_id=work_unit_id,
                assignment_id=assignment_id,
                runtime_agent_id="runtime-stale-cleaned",
            )
        )
        rc, cleaned = run_json(
            assignment_event_command(
                state_path,
                event="cleaned",
                work_unit_id=work_unit_id,
                assignment_id=assignment_id,
                spawn_call_id="runtime-stale-cleaned",
            )
        )
        expect(
            rc == 0 and cleaned.get("slot_released") is True and cleaned.get("assignment", {}).get("status") == "cleaned",
            f"stale->cleaned must be the explicit slot-releasing cleanup transition: {cleaned}",
            problems,
        )
        rc, status = run_json([sys.executable, str(ORCHESTRATOR), "status", "--workflow-state", str(state_path), "--format", "json"])
        expect(
            rc == 0 and status.get("counts", {}).get("slot_occupying_worker_results") == 0,
            f"cleaned stale assignment must no longer occupy a slot: {status}",
            problems,
        )


def check_concurrent_assignment_state_updates(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflow-assignment-race-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-race-a", "wu-race-b"])
        rc, packet = run_json(
            [sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"]
        )
        pending = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
        expect(rc == 0 and len(pending) == 2, f"concurrent fixture packet failed: {packet}", problems)
        commands = [
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id=work_unit_id,
                assignment_id=str(pending.get(work_unit_id, {}).get("assignment_id") or ""),
                runtime_agent_id=f"runtime-{work_unit_id}",
            )
            for work_unit_id in ("wu-race-a", "wu-race-b")
        ]
        processes = [
            subprocess.Popen(command, cwd=ROOT, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for command in commands
        ]
        outcomes: list[tuple[int, dict[str, Any]]] = []
        for process in processes:
            stdout, stderr = process.communicate(timeout=30)
            try:
                payload = json.loads(stdout)
            except json.JSONDecodeError:
                payload = {"status": "FAIL", "stdout": stdout, "stderr": stderr}
            outcomes.append((process.returncode, payload))
        expect(all(code == 0 and payload.get("status") == "assignment_event_recorded" for code, payload in outcomes), f"concurrent assignment events failed: {outcomes}", problems)
        state = json.loads(state_path.read_text(encoding="utf-8"))
        assignments = list(state.get("worker_assignments", {}).values())
        expect(len(assignments) == 2, f"concurrent state updates must preserve both assignment records: {assignments}", problems)
        expect(sorted(int(item.get("sequence") or 0) for item in assignments) == [1, 2], f"assignment sequence must remain unique and monotonic: {assignments}", problems)
        reacquire = subprocess.Popen(
            assignment_event_command(
                state_path,
                event="completed",
                work_unit_id="wu-race-a",
                assignment_id=str(pending.get("wu-race-a", {}).get("assignment_id") or ""),
                runtime_agent_id="runtime-wu-race-a",
            ),
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        rc, reacquired = collect_json_process(reacquire, timeout=5)
        expect(
            rc == 0 and reacquired.get("status") == "assignment_event_recorded" and reacquired.get("slot_released") is True,
            f"workflow state lock must be released for immediate reacquisition after concurrent writes: {reacquired}",
            problems,
        )
        expected_lock = state_path.with_name(f"{state_path.name}.update.lock")
        lock_files = list(root.glob("*.update.lock"))
        expect(
            expected_lock in lock_files
            and expected_lock.is_file()
            and not expected_lock.is_symlink()
            and expected_lock.stat().st_nlink == 1,
            f"persistent advisory lock must exist as the expected regular file: expected={expected_lock} actual={lock_files}",
            problems,
        )


def check_lock_path_boundary(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflow-lock-boundary-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-lock-boundary"])
        lock_path = state_path.with_name(f"{state_path.name}.update.lock")
        victim = root / "outside-canary.txt"
        victim.write_bytes(b"DO-NOT-TOUCH\n")
        before = victim.read_bytes()
        for kind in ("symlink", "hardlink"):
            if lock_path.exists() or lock_path.is_symlink():
                lock_path.unlink()
            if kind == "symlink":
                lock_path.symlink_to(victim)
            else:
                os.link(victim, lock_path)
            rc, payload = run_json(
                [
                    sys.executable,
                    str(ORCHESTRATOR),
                    "export-host-delegation-packet",
                    "--workflow-state",
                    str(state_path),
                    "--format",
                    "json",
                ]
            )
            expect(
                rc != 0 and payload.get("status") == "FAIL",
                f"{kind} lock path must fail closed: {payload}",
                problems,
            )
            expect(
                victim.read_bytes() == before,
                f"{kind} lock path must not modify an outside canary",
                problems,
            )
        if lock_path.exists() or lock_path.is_symlink():
            lock_path.unlink()


def run_blocked_packet_state_race(
    root: Path,
    state_path: Path,
    concurrent_command: list[str],
    *,
    label: str,
) -> tuple[tuple[int, dict[str, Any]], tuple[int, dict[str, Any]], bool]:
    wrapper = root / f"packet-race-{label}.py"
    signal_path = root / f"packet-race-{label}.ready"
    release_path = root / f"packet-race-{label}.release"
    wrapper.write_text(
        """import importlib.util
import json
import sys
import time
from pathlib import Path

orchestrator_path = Path(sys.argv[1])
state_path = Path(sys.argv[2])
signal_path = Path(sys.argv[3])
release_path = Path(sys.argv[4])
spec = importlib.util.spec_from_file_location("workflow_orchestrator_packet_race", orchestrator_path)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)
original_write_text = module.write_text

def blocking_write_text(path, text):
    path = Path(path)
    if path.name == "host_delegation_packet.md":
        signal_path.write_text("packet-state-loaded", encoding="utf-8")
        deadline = time.monotonic() + 20.0
        while not release_path.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("packet race release timed out")
            time.sleep(0.01)
    return original_write_text(path, text)

module.write_text = blocking_write_text
try:
    payload = module.host_delegation_packet(state_path)
    print(json.dumps(payload, sort_keys=True))
    raise SystemExit(0 if payload.get("status") == "host_delegation_packet_ready" else 1)
except Exception as exc:
    print(json.dumps({"status": "FAIL", "error_code": "packet_race_wrapper_failed", "message": str(exc)}, sort_keys=True))
    raise SystemExit(1)
""",
        encoding="utf-8",
    )
    packet_process = subprocess.Popen(
        [sys.executable, str(wrapper), str(ORCHESTRATOR), str(state_path), str(signal_path), str(release_path)],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    signal_deadline = time.monotonic() + 20.0
    while not signal_path.exists() and packet_process.poll() is None and time.monotonic() < signal_deadline:
        time.sleep(0.01)
    if not signal_path.exists():
        packet_outcome = collect_json_process(packet_process, timeout=2)
        return packet_outcome, (-1, {"status": "FAIL", "error_code": "packet_race_signal_missing", "label": label}), False

    contender_wrapper = root / f"packet-race-contender-{label}.py"
    contender_signal = root / f"packet-race-contender-{label}.ready"
    contender_wrapper.write_text(
        """import errno
import importlib.util
import json
import os
import sys
from pathlib import Path

command = json.loads(sys.argv[1])
signal_path = Path(sys.argv[2])
orchestrator_path = Path(sys.argv[3]).resolve()
if len(command) < 3 or Path(command[1]).resolve() != orchestrator_path:
    raise SystemExit("contender command does not target the expected orchestrator")

contention_errnos = {errno.EACCES, errno.EAGAIN, errno.EDEADLK}
if os.name == "nt":
    import msvcrt

    original_locking = msvcrt.locking

    def observing_locking(fd, mode, nbytes):
        try:
            return original_locking(fd, mode, nbytes)
        except OSError as exc:
            if exc.errno in contention_errnos:
                signal_path.write_text("lock-contended", encoding="utf-8")
            raise

    msvcrt.locking = observing_locking
else:
    import fcntl

    original_flock = fcntl.flock

    def observing_flock(fd, operation):
        try:
            return original_flock(fd, operation)
        except OSError as exc:
            if exc.errno in contention_errnos:
                signal_path.write_text("lock-contended", encoding="utf-8")
            raise

    fcntl.flock = observing_flock

spec = importlib.util.spec_from_file_location("workflow_orchestrator_contender", orchestrator_path)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)
sys.argv = [str(orchestrator_path), *command[2:]]
raise SystemExit(module.main())
""",
        encoding="utf-8",
    )
    concurrent_process = subprocess.Popen(
        [
            sys.executable,
            str(contender_wrapper),
            json.dumps(concurrent_command),
            str(contender_signal),
            str(ORCHESTRATOR),
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    contender_deadline = time.monotonic() + 20.0
    while not contender_signal.exists() and concurrent_process.poll() is None and time.monotonic() < contender_deadline:
        time.sleep(0.01)
    # The handshake is emitted only after the real contender receives EACCES/EAGAIN
    # from its first non-blocking advisory-lock attempt. The packet owner still holds
    # the lock here, so a live contender proves the state update is actually blocked.
    blocked_before_release = contender_signal.exists() and concurrent_process.poll() is None
    release_path.write_text("release", encoding="utf-8")
    packet_outcome = collect_json_process(packet_process, timeout=30)
    concurrent_outcome = collect_json_process(concurrent_process, timeout=30)
    return packet_outcome, concurrent_outcome, blocked_before_release


def check_concurrent_packet_export_state_updates(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflow-packet-state-race-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-packet-assignment", "wu-packet-result"])
        rc, packet = run_json(
            [sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"]
        )
        pending = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
        assignment_id = str(pending.get("wu-packet-assignment", {}).get("assignment_id") or "")
        result_assignment_id = str(pending.get("wu-packet-result", {}).get("assignment_id") or "")
        expect(rc == 0 and assignment_id and result_assignment_id, f"packet state race fixture failed: {packet}", problems)

        rc, result_dispatched = run_json(
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id="wu-packet-result",
                assignment_id=result_assignment_id,
                runtime_agent_id="runtime-packet-result",
            )
        )
        expect(rc == 0 and result_dispatched.get("status") == "assignment_event_recorded", f"packet/result race setup failed: {result_dispatched}", problems)

        packet_outcome, assignment_outcome, assignment_blocked = run_blocked_packet_state_race(
            root,
            state_path,
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id="wu-packet-assignment",
                assignment_id=assignment_id,
                runtime_agent_id="runtime-packet-assignment",
            ),
            label="assignment",
        )
        expect(assignment_blocked, "assignment contender must be observed blocked before packet release", problems)
        expect(
            packet_outcome[0] == 0 and packet_outcome[1].get("status") == "host_delegation_packet_ready",
            f"concurrent packet export failed during assignment race: {packet_outcome}",
            problems,
        )
        expect(
            assignment_outcome[0] == 0 and assignment_outcome[1].get("status") == "assignment_event_recorded",
            f"assignment event failed during packet export race: {assignment_outcome}",
            problems,
        )
        state_after_assignment_race = json.loads(state_path.read_text(encoding="utf-8"))
        expect(
            assignment_id in state_after_assignment_race.get("worker_assignments", {}),
            f"packet export must not overwrite a concurrent assignment state update: {state_after_assignment_race.get('worker_assignments')}",
            problems,
        )

        result_path = root / "wu-packet-result.json"
        write_json(
            result_path,
            {
                "assignment_id": result_assignment_id,
                "runtime_agent_id": "runtime-packet-result",
                "work_unit_id": "wu-packet-result",
                "scope": "wu-packet-result",
                "role": "reader",
                "status": "done",
                "one_line_result": "packet export race result",
                "findings": [],
                "evidence_links": ["artifact://packet-race/result"],
            },
        )
        packet_outcome, result_outcome, result_blocked = run_blocked_packet_state_race(
            root,
            state_path,
            [
                sys.executable,
                str(ORCHESTRATOR),
                "ingest-worker-result",
                "--workflow-state",
                str(state_path),
                "--result",
                str(result_path),
                "--format",
                "json",
            ],
            label="result",
        )
        expect(result_blocked, "result contender must be observed blocked before packet release", problems)
        expect(
            packet_outcome[0] == 0 and packet_outcome[1].get("status") == "host_delegation_packet_ready",
            f"concurrent packet export failed during result race: {packet_outcome}",
            problems,
        )
        expect(
            result_outcome[0] == 0 and result_outcome[1].get("status") == "worker_results_partial",
            f"worker result intake failed during packet export race: {result_outcome}",
            problems,
        )
        final_state = json.loads(state_path.read_text(encoding="utf-8"))
        final_result_assignment = final_state.get("worker_assignments", {}).get(result_assignment_id, {})
        expect(
            "wu-packet-result" in final_state.get("worker_results", {}) and final_result_assignment.get("result_ingested") is True,
            f"packet export must not overwrite a concurrent result intake state update: results={final_state.get('worker_results')} assignment={final_result_assignment}",
            problems,
        )


def check_workflowd_assignment_bound_auto_path(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflowd-assignment-bound-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-auto"])
        runtime_root = root / "runtime"
        fake_agent = root / "fake_agent.py"
        fake_agent.write_text(
            """import json
import re
import sys
from pathlib import Path

prompt = Path(sys.argv[1]).read_text(encoding="utf-8")
output = Path(sys.argv[2])

def field(name):
    match = re.search(rf"(?m)^{name}:\\s*(.+)$", prompt)
    return match.group(1).strip() if match else ""

assignment_id = field("assignment_id")
if not assignment_id:
    raise SystemExit(7)
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({
    "assignment_id": assignment_id,
    "runtime_agent_id": "workflowd-real-agent",
    "work_unit_id": field("work_unit_id"),
    "scope": field("scope"),
    "role": field("role"),
    "status": "done",
    "one_line_result": "assignment-bound workflowd result",
    "findings": [],
    "evidence_links": ["artifact://workflowd/assignment-bound"]
}, sort_keys=True), encoding="utf-8")
""",
            encoding="utf-8",
        )
        policy_path = runtime_root / "workflowd" / "agent-driver-policy.json"
        policy_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(
            policy_path,
            {
                "allow_command_template_driver": True,
                "agent_command_templates": [
                    {"command": [sys.executable, str(fake_agent), "{prompt}", "{expected_result}"]}
                ],
                "timeout_seconds": 30,
            },
        )
        rc, result = run_json(
            [
                sys.executable,
                str(WORKFLOWD),
                "run-once",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
        )
        expect(rc == 0 and result.get("status") == "workflowd_run_once_complete", f"workflowd assignment-bound run failed: {result}", problems)
        assignment_events = result.get("assignment_events", [])
        expect(
            len(assignment_events) == 1 and assignment_events[0].get("assignment_event", {}).get("status") == "assignment_event_recorded",
            f"workflowd must record dispatched before intake: {assignment_events}",
            problems,
        )
        expect(
            result.get("ingested_results", [{}])[0].get("status") == "worker_results_collected",
            f"workflowd must ingest only after assignment event succeeds: {result.get('ingested_results')}",
            problems,
        )
        state = json.loads(state_path.read_text(encoding="utf-8"))
        assignments = list(state.get("worker_assignments", {}).values())
        expect(len(assignments) == 1 and assignments[0].get("dispatch_method") == "auto-driver", f"workflowd assignment ledger missing auto-driver dispatch: {assignments}", problems)
        expect(assignments[0].get("result_ingested") is True, f"workflowd result must close the exact assignment: {assignments}", problems)
        stored_result = json.loads(Path(state.get("worker_results", {}).get("wu-auto", "")).read_text(encoding="utf-8"))
        expect(stored_result.get("assignment_id") == assignments[0].get("assignment_id"), f"workflowd result must preserve bound assignment id: {stored_result}", problems)


def check_workflowd_single_run_claim(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflowd-single-run-claim-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-single-run"])
        runtime_root = root / "runtime"
        invocations = root / "driver-invocations.log"
        release = root / "release-driver"
        fake_agent = root / "fake_single_run_agent.py"
        fake_agent.write_text(
            """import json
import os
import re
import sys
import time
from pathlib import Path

prompt = Path(sys.argv[1]).read_text(encoding="utf-8")
output = Path(sys.argv[2])
invocations = Path(sys.argv[3])
release = Path(sys.argv[4])

def field(name):
    match = re.search(rf"(?m)^{name}:\\s*(.+)$", prompt)
    return match.group(1).strip() if match else ""

invocations.parent.mkdir(parents=True, exist_ok=True)
with invocations.open("a", encoding="utf-8") as handle:
    handle.write(f"{os.getpid()}\\n")
    handle.flush()
    os.fsync(handle.fileno())
deadline = time.time() + 10
while not release.exists() and time.time() < deadline:
    time.sleep(0.01)
if not release.exists():
    raise SystemExit(9)
payload = {
    "assignment_id": field("assignment_id"),
    "runtime_agent_id": f"workflowd-single-run-{os.getpid()}",
    "work_unit_id": field("work_unit_id"),
    "scope": field("scope"),
    "role": field("role"),
    "status": "done",
    "one_line_result": "single-run claim result",
    "findings": [],
    "evidence_links": ["artifact://workflowd/single-run"],
}
output.parent.mkdir(parents=True, exist_ok=True)
staged = output.with_name(f"{output.name}.{os.getpid()}.tmp")
staged.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
os.replace(staged, output)
""",
            encoding="utf-8",
        )
        policy_path = runtime_root / "workflowd" / "agent-driver-policy.json"
        policy_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(
            policy_path,
            {
                "allow_command_template_driver": True,
                "agent_command_templates": [
                    {
                        "command": [
                            sys.executable,
                            str(fake_agent),
                            "{prompt}",
                            "{expected_result}",
                            str(invocations),
                            str(release),
                        ]
                    }
                ],
                "timeout_seconds": 30,
            },
        )
        command = [
            sys.executable,
            str(WORKFLOWD),
            "run-once",
            "--workflow-state",
            str(state_path),
            "--runtime-root",
            str(runtime_root),
            "--driver",
            "command-template-gated",
            "--format",
            "json",
        ]
        first = subprocess.Popen(command, cwd=ROOT, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        first_started_deadline = time.monotonic() + 5
        while time.monotonic() < first_started_deadline:
            if invocations.exists() and invocations.read_text(encoding="utf-8").splitlines():
                break
            if first.poll() is not None:
                break
            time.sleep(0.01)
        first_started = invocations.exists() and len(invocations.read_text(encoding="utf-8").splitlines()) == 1
        expect(first_started, "first workflowd run must enter the driver before contention", problems)

        second = subprocess.Popen(command, cwd=ROOT, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        second_busy_deadline = time.monotonic() + 2
        while second.poll() is None and time.monotonic() < second_busy_deadline:
            time.sleep(0.01)
        second_returned_while_first_held = second.poll() is not None
        release.write_text("release\n", encoding="utf-8")
        first_outcome = collect_json_process(first, timeout=20)
        second_outcome = collect_json_process(second, timeout=20)
        outcomes = [first_outcome, second_outcome]
        statuses = [str(payload.get("status") or "") for _, payload in outcomes]
        invocation_ids = invocations.read_text(encoding="utf-8").splitlines() if invocations.exists() else []
        expect(second_returned_while_first_held, f"contending workflowd run must return busy without waiting for the driver: {outcomes}", problems)
        expect(len(invocation_ids) == 1, f"single-run claim must allow exactly one driver invocation: {invocation_ids}", problems)
        expect(
            statuses.count("workflowd_run_once_complete") == 1 and statuses.count("workflowd_run_once_busy") == 1,
            f"concurrent run-once calls must produce one complete and one busy result: {outcomes}",
            problems,
        )
        busy_payloads = [payload for _, payload in outcomes if payload.get("status") == "workflowd_run_once_busy"]
        expect(
            len(busy_payloads) == 1
            and busy_payloads[0].get("pending_agents") == 0
            and not busy_payloads[0].get("driver_results"),
            f"busy workflowd run must report no driver execution: {busy_payloads}",
            problems,
        )
        state = json.loads(state_path.read_text(encoding="utf-8"))
        expect(len(state.get("worker_assignments", {})) == 1, f"single-run claim must create exactly one assignment: {state.get('worker_assignments')}", problems)
        expect(len(state.get("worker_results", {})) == 1, f"single-run claim must ingest exactly one result: {state.get('worker_results')}", problems)
        run_lock = state_path.with_name(f"{state_path.name}.workflowd.run.lock")
        expect(
            run_lock.is_file() and not run_lock.is_symlink() and run_lock.stat().st_nlink == 1,
            f"workflowd single-run claim must use a persistent regular single-link lock: {run_lock}",
            problems,
        )

    if os.name != "nt":
        with tempfile.TemporaryDirectory(prefix="workflowd-single-run-lock-replacement-") as tmp:
            root = Path(tmp)
            state_path = write_assignment_fixture(root, ["wu-lock-replacement"])
            runtime_root = root / "runtime"
            invocations = root / "driver-invocations.log"
            release = root / "release-driver"
            fake_agent = root / "fake_lock_replacement_agent.py"
            fake_agent.write_text(
                """import json
import os
import re
import sys
import time
from pathlib import Path

prompt = Path(sys.argv[1]).read_text(encoding="utf-8")
output = Path(sys.argv[2])
invocations = Path(sys.argv[3])
release = Path(sys.argv[4])

def field(name):
    match = re.search(rf"(?m)^{name}:\\s*(.+)$", prompt)
    return match.group(1).strip() if match else ""

with invocations.open("a", encoding="utf-8") as handle:
    handle.write(f"{os.getpid()}\\n")
    handle.flush()
    os.fsync(handle.fileno())
deadline = time.time() + 10
while not release.exists() and time.time() < deadline:
    time.sleep(0.01)
if not release.exists():
    raise SystemExit(9)
payload = {
    "assignment_id": field("assignment_id"),
    "runtime_agent_id": f"workflowd-lock-replacement-{os.getpid()}",
    "work_unit_id": field("work_unit_id"),
    "scope": field("scope"),
    "role": field("role"),
    "status": "done",
    "one_line_result": "lock replacement result",
    "findings": [],
    "evidence_links": ["artifact://workflowd/lock-replacement"],
}
output.parent.mkdir(parents=True, exist_ok=True)
staged = output.with_name(f"{output.name}.{os.getpid()}.tmp")
staged.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
os.replace(staged, output)
""",
                encoding="utf-8",
            )
            policy_path = runtime_root / "workflowd" / "agent-driver-policy.json"
            policy_path.parent.mkdir(parents=True, exist_ok=True)
            write_json(
                policy_path,
                {
                    "allow_command_template_driver": True,
                    "agent_command_templates": [
                        {
                            "command": [
                                sys.executable,
                                str(fake_agent),
                                "{prompt}",
                                "{expected_result}",
                                str(invocations),
                                str(release),
                            ]
                        }
                    ],
                    "timeout_seconds": 30,
                },
            )
            command = [
                sys.executable,
                str(WORKFLOWD),
                "run-once",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
            first = subprocess.Popen(command, cwd=ROOT, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            first_started_deadline = time.monotonic() + 5
            while time.monotonic() < first_started_deadline:
                if invocations.exists() and invocations.read_text(encoding="utf-8").splitlines():
                    break
                if first.poll() is not None:
                    break
                time.sleep(0.01)
            expect(
                invocations.exists() and len(invocations.read_text(encoding="utf-8").splitlines()) == 1,
                "lock replacement fixture must enter the first driver before replacing the lock path",
                problems,
            )

            run_lock = state_path.with_name(f"{state_path.name}.workflowd.run.lock")
            run_lock.unlink()
            replacement_fd = os.open(run_lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                os.write(replacement_fd, b"\0")
            finally:
                os.close(replacement_fd)
            contender = subprocess.Popen(command, cwd=ROOT, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            contender_deadline = time.monotonic() + 2
            while contender.poll() is None and time.monotonic() < contender_deadline:
                if invocations.exists() and len(invocations.read_text(encoding="utf-8").splitlines()) > 1:
                    break
                time.sleep(0.01)
            contender_returned_while_first_held = contender.poll() is not None
            invocation_ids_while_held = invocations.read_text(encoding="utf-8").splitlines() if invocations.exists() else []
            release.write_text("release\n", encoding="utf-8")
            first_outcome = collect_json_process(first, timeout=20)
            contender_outcome = collect_json_process(contender, timeout=20)
            expect(
                contender_returned_while_first_held,
                f"replacement-lock contender must return busy while the stable parent claim is held: {contender_outcome}",
                problems,
            )
            expect(
                len(invocation_ids_while_held) == 1,
                f"replacing the POSIX lock path must not permit a second driver invocation: {invocation_ids_while_held}",
                problems,
            )
            expect(
                contender_outcome[0] == 0 and contender_outcome[1].get("status") == "workflowd_run_once_busy",
                f"replacement-lock contender must report busy without executing the driver: {contender_outcome}",
                problems,
            )
            expect(
                first_outcome[0] != 0
                and first_outcome[1].get("error_code") == "workflowd_exception"
                and "workflow run lock path changed" in str(first_outcome[1].get("message") or ""),
                f"lock owner must detect replacement before releasing its claim: {first_outcome}",
                problems,
            )
            state = json.loads(state_path.read_text(encoding="utf-8"))
            expect(len(state.get("worker_results", {})) == 1, f"lock replacement must still permit exactly one result intake: {first_outcome}", problems)

    with tempfile.TemporaryDirectory(prefix="workflowd-single-run-lock-boundary-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-lock-boundary"])
        runtime_root = root / "runtime"
        run_lock = state_path.with_name(f"{state_path.name}.workflowd.run.lock")
        victim = root / "outside-canary.txt"
        victim.write_bytes(b"DO-NOT-TOUCH\n")
        before = victim.read_bytes()
        tested = 0
        for kind in ("symlink", "hardlink"):
            if run_lock.exists() or run_lock.is_symlink():
                run_lock.unlink()
            try:
                if kind == "symlink":
                    run_lock.symlink_to(victim)
                else:
                    os.link(victim, run_lock)
            except OSError:
                continue
            tested += 1
            rc, result = run_json(
                [
                    sys.executable,
                    str(WORKFLOWD),
                    "run-once",
                    "--workflow-state",
                    str(state_path),
                    "--runtime-root",
                    str(runtime_root),
                    "--driver",
                    "auto-host-readonly",
                    "--format",
                    "json",
                ]
            )
            expect(
                rc != 0
                and result.get("status") == "workflowd_run_once_claim_failed"
                and result.get("error_code") == "workflow_single_run_claim_failed",
                f"workflowd must fail closed for an unsafe {kind} run lock: {result}",
                problems,
            )
            expect(victim.read_bytes() == before, f"unsafe {kind} run lock must not mutate its target", problems)
        expect(tested >= 1, "workflowd run-lock boundary test requires symlink or hardlink support", problems)


def check_workflowd_step_failure_propagation(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflowd-assignment-event-failure-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-active", "wu-assignment-fail"])
        runtime_root = root / "runtime"
        rc, packet = run_json(
            [sys.executable, str(ORCHESTRATOR), "export-host-delegation-packet", "--workflow-state", str(state_path), "--format", "json"]
        )
        pending = {str(item.get("work_unit_id") or ""): item for item in packet.get("pending_worker_prompts", [])}
        active_assignment_id = str(pending.get("wu-active", {}).get("assignment_id") or "")
        expect(rc == 0 and bool(active_assignment_id), f"assignment failure fixture packet failed: {packet}", problems)
        rc, active = run_json(
            assignment_event_command(
                state_path,
                event="dispatched",
                work_unit_id="wu-active",
                assignment_id=active_assignment_id,
                runtime_agent_id="workflowd-duplicate-runtime",
            )
        )
        expect(rc == 0 and active.get("status") == "assignment_event_recorded", f"assignment failure fixture dispatch failed: {active}", problems)
        fake_agent = root / "fake_assignment_failure_agent.py"
        fake_agent.write_text(
            """import json
import re
import sys
from pathlib import Path

prompt = Path(sys.argv[1]).read_text(encoding="utf-8")
output = Path(sys.argv[2])
def field(name):
    match = re.search(rf"(?m)^{name}:\\s*(.+)$", prompt)
    return match.group(1).strip() if match else ""
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({
    "assignment_id": field("assignment_id"),
    "runtime_agent_id": "workflowd-duplicate-runtime",
    "work_unit_id": field("work_unit_id"),
    "scope": field("scope"),
    "role": field("role"),
    "status": "done",
    "one_line_result": "assignment event must fail",
    "findings": [],
    "evidence_links": ["artifact://workflowd/assignment-failure"],
}, sort_keys=True), encoding="utf-8")
""",
            encoding="utf-8",
        )
        policy_path = runtime_root / "workflowd" / "agent-driver-policy.json"
        policy_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(
            policy_path,
            {
                "allow_command_template_driver": True,
                "agent_command_templates": [{"command": [sys.executable, str(fake_agent), "{prompt}", "{expected_result}"]}],
                "timeout_seconds": 30,
            },
        )
        rc, result = run_json(
            [
                sys.executable,
                str(WORKFLOWD),
                "run-once",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
        )
        expect(
            rc != 0
            and result.get("status") == "workflowd_assignment_event_failed"
            and result.get("error_code") == "runtime_agent_already_inflight",
            f"assignment event failure must propagate as a non-zero workflowd result: {result}",
            problems,
        )
        expect(not result.get("ingested_results"), f"failed assignment event must prevent result intake: {result}", problems)

    with tempfile.TemporaryDirectory(prefix="workflowd-result-intake-failure-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-intake-fail"])
        runtime_root = root / "runtime"
        fake_agent = root / "fake_intake_failure_agent.py"
        fake_agent.write_text(
            """import json
import re
import sys
from pathlib import Path

prompt = Path(sys.argv[1]).read_text(encoding="utf-8")
output = Path(sys.argv[2])
def field(name):
    match = re.search(rf"(?m)^{name}:\\s*(.+)$", prompt)
    return match.group(1).strip() if match else ""
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({
    "assignment_id": field("assignment_id"),
    "runtime_agent_id": "workflowd-intake-runtime",
    "work_unit_id": field("work_unit_id"),
    "scope": field("scope"),
    "role": "wrong-role",
    "status": "done",
    "one_line_result": "result intake must fail",
    "findings": [],
    "evidence_links": ["artifact://workflowd/intake-failure"],
}, sort_keys=True), encoding="utf-8")
""",
            encoding="utf-8",
        )
        policy_path = runtime_root / "workflowd" / "agent-driver-policy.json"
        policy_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(
            policy_path,
            {
                "allow_command_template_driver": True,
                "agent_command_templates": [{"command": [sys.executable, str(fake_agent), "{prompt}", "{expected_result}"]}],
                "timeout_seconds": 30,
            },
        )
        rc, result = run_json(
            [
                sys.executable,
                str(WORKFLOWD),
                "run-once",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
        )
        expect(
            rc != 0
            and result.get("status") == "workflowd_result_intake_failed"
            and result.get("error_code") == "worker_role_mismatch",
            f"result intake failure must propagate as a non-zero workflowd result: {result}",
            problems,
        )
        expect(
            len(result.get("assignment_events", [])) == 1
            and result.get("assignment_events", [{}])[0].get("assignment_event", {}).get("status") == "assignment_event_recorded",
            f"intake failure fixture must record assignment before intake fails: {result}",
            problems,
        )
        result_path = Path(str(result.get("driver_results", [{}])[0].get("driver_result", {}).get("expected_result") or ""))
        repaired_result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else {}
        repaired_result["role"] = "reader"
        write_json(result_path, repaired_result)
        rc, recovered = run_json(
            [
                sys.executable,
                str(WORKFLOWD),
                "run-once",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
        )
        recovered_state = json.loads(state_path.read_text(encoding="utf-8"))
        recovered_assignments = list(recovered_state.get("worker_assignments", {}).values())
        expect(
            rc == 0
            and recovered.get("status") == "workflowd_run_once_complete"
            and len(recovered.get("ingested_results", [])) == 1,
            f"corrected awaiting worker result must be retried and ingested on the next run: {recovered}",
            problems,
        )
        expect(
            len(recovered_assignments) == 1
            and recovered_assignments[0].get("result_ingested") is True
            and "wu-intake-fail" in recovered_state.get("worker_results", {}),
            f"successful intake retry must close the original assignment: {recovered_state}",
            problems,
        )


def check_workflowd_packet_export_failure_barrier(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflowd-packet-export-failure-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-packet-failure"])
        runtime_root = root / "runtime"
        verifier_prompt = root / "verifier-packet-failure.md"
        verifier_prompt.write_text(
            "# Verifier Prompt\nverifier_id: verifier-packet-failure\ntarget_work_unit_id: wu-packet-failure\n",
            encoding="utf-8",
        )
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state["verifier_prompts"] = {"verifier-packet-failure": str(verifier_prompt)}
        write_json(state_path, state)

        driver_sentinel = runtime_root / "workflowd" / "packet-export-failure-driver-ran"
        fake_agent = root / "fake_packet_failure_agent.py"
        fake_agent.write_text(
            """import json
import sys
from pathlib import Path

output = Path(sys.argv[2])
sentinel = Path(sys.argv[3])
sentinel.parent.mkdir(parents=True, exist_ok=True)
sentinel.write_text("driver-ran", encoding="utf-8")
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({
    "verifier_id": "verifier-packet-failure",
    "runtime_agent_id": "workflowd-packet-failure-agent",
    "target_work_unit_id": "wu-packet-failure",
    "target_scope": "work_unit_summary",
    "status": "insufficient_evidence",
    "challenge_summary": "packet export failure must prevent this execution",
    "evidence_review": [],
    "required_followup": []
}, sort_keys=True), encoding="utf-8")
""",
            encoding="utf-8",
        )
        policy_path = runtime_root / "workflowd" / "agent-driver-policy.json"
        policy_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(
            policy_path,
            {
                "allow_command_template_driver": True,
                "agent_command_templates": [
                    {
                        "command": [
                            sys.executable,
                            str(fake_agent),
                            "{prompt}",
                            "{expected_result}",
                            str(driver_sentinel),
                        ]
                    }
                ],
                "timeout_seconds": 30,
            },
        )

        # A directory at the packet file path deterministically makes packet export fail
        # after manifest preparation, without relying on platform-specific chmod behavior.
        (root / "host_delegation_packet.json").mkdir()
        rc, result = run_json(
            [
                sys.executable,
                str(WORKFLOWD),
                "run-once",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
        )
        expect(
            rc != 0
            and result.get("status") == "workflowd_packet_export_failed"
            and result.get("error_code") == "host_delegation_packet_export_failed",
            f"workflowd packet export failure must be a non-zero hard barrier: {result}",
            problems,
        )
        expect(not result.get("driver_results"), f"packet export failure must prevent all driver results: {result}", problems)
        expect(not result.get("assignment_events"), f"packet export failure must prevent assignment events: {result}", problems)
        expect(not result.get("ingested_results"), f"packet export failure must prevent result intake: {result}", problems)
        expect(not driver_sentinel.exists(), "packet export failure must not invoke the configured agent driver", problems)
        expect(
            not (root / "incoming" / "verifiers" / "verifier-packet-failure.json").exists(),
            "packet export failure must not create an auto-driver result",
            problems,
        )
        final_state = json.loads(state_path.read_text(encoding="utf-8"))
        expect(final_state.get("worker_assignments") == {}, f"packet export failure must not record worker assignments: {final_state}", problems)
        expect(final_state.get("worker_results") == {}, f"packet export failure must not ingest worker results: {final_state}", problems)
        expect(final_state.get("verifier_results") == {}, f"packet export failure must not ingest verifier results: {final_state}", problems)


def check_workflowd_tick_packet_export_failure_barrier(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="workflowd-tick-packet-export-failure-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-tick-packet-failure"])
        runtime_root = root / "runtime"
        verifier_prompt = root / "verifier-tick-packet-failure.md"
        verifier_prompt.write_text(
            "# Verifier Prompt\nverifier_id: verifier-tick-packet-failure\ntarget_work_unit_id: wu-tick-packet-failure\n",
            encoding="utf-8",
        )
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state["verifier_prompts"] = {"verifier-tick-packet-failure": str(verifier_prompt)}
        write_json(state_path, state)

        driver_sentinel = runtime_root / "workflowd" / "tick-packet-export-failure-driver-ran"
        fake_agent = root / "fake_tick_packet_failure_agent.py"
        fake_agent.write_text(
            """import json
import sys
from pathlib import Path

output = Path(sys.argv[2])
sentinel = Path(sys.argv[3])
sentinel.parent.mkdir(parents=True, exist_ok=True)
sentinel.write_text("driver-ran", encoding="utf-8")
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({
    "verifier_id": "verifier-tick-packet-failure",
    "runtime_agent_id": "workflowd-tick-packet-failure-agent",
    "target_work_unit_id": "wu-tick-packet-failure",
    "target_scope": "work_unit_summary",
    "status": "insufficient_evidence",
    "challenge_summary": "tick packet export failure must prevent this execution",
    "evidence_review": [],
    "required_followup": []
}, sort_keys=True), encoding="utf-8")
""",
            encoding="utf-8",
        )
        policy_path = runtime_root / "workflowd" / "agent-driver-policy.json"
        policy_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(
            policy_path,
            {
                "allow_command_template_driver": True,
                "agent_command_templates": [
                    {
                        "command": [
                            sys.executable,
                            str(fake_agent),
                            "{prompt}",
                            "{expected_result}",
                            str(driver_sentinel),
                        ]
                    }
                ],
                "timeout_seconds": 30,
            },
        )
        rc, attached = run_json(
            [
                sys.executable,
                str(WORKFLOWD),
                "attach",
                "--workflow-state",
                str(state_path),
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
        )
        expect(rc == 0 and attached.get("status") == "attached", f"workflowd tick failure fixture attach failed: {attached}", problems)
        (root / "host_delegation_packet.json").mkdir()
        rc, result = run_json(
            [
                sys.executable,
                str(WORKFLOWD),
                "tick",
                "--runtime-root",
                str(runtime_root),
                "--driver",
                "command-template-gated",
                "--format",
                "json",
            ]
        )
        inner_results = result.get("results", []) if isinstance(result.get("results"), list) else []
        inner = inner_results[0] if inner_results and isinstance(inner_results[0], dict) else {}
        expect(
            rc != 0
            and result.get("status") == "workflowd_tick_failed"
            and result.get("error_code") == "host_delegation_packet_export_failed"
            and result.get("blocked_reason") == "workflowd_packet_export_failed",
            f"workflowd tick must propagate packet export failure as a non-zero top-level result: {result}",
            problems,
        )
        expect(
            inner.get("status") == "workflowd_packet_export_failed"
            and inner.get("error_code") == "host_delegation_packet_export_failed",
            f"workflowd tick failure must retain the diagnosable inner run-once result: {inner}",
            problems,
        )
        expect(not inner.get("driver_results"), f"failed workflowd tick must not expose driver results: {inner}", problems)
        expect(not inner.get("assignment_events"), f"failed workflowd tick must not record assignment events: {inner}", problems)
        expect(not inner.get("ingested_results"), f"failed workflowd tick must not intake results: {inner}", problems)
        expect(not driver_sentinel.exists(), "failed workflowd tick must not invoke the configured agent driver", problems)
        expect(
            not (root / "incoming" / "verifiers" / "verifier-tick-packet-failure.json").exists(),
            "failed workflowd tick must not create an auto-driver result",
            problems,
        )
        final_state = json.loads(state_path.read_text(encoding="utf-8"))
        expect(final_state.get("worker_assignments") == {}, f"failed workflowd tick must not record worker assignments: {final_state}", problems)
        expect(final_state.get("worker_results") == {}, f"failed workflowd tick must not ingest worker results: {final_state}", problems)
        expect(final_state.get("verifier_results") == {}, f"failed workflowd tick must not ingest verifier results: {final_state}", problems)


def check_auto_run_packet_export_failure_barrier(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="auto-run-packet-export-failure-") as tmp:
        root = Path(tmp)
        state_path = write_assignment_fixture(root, ["wu-auto-run-packet-failure"])
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state["workflow_execution_mode"] = "managed-auto-readonly"
        write_json(state_path, state)
        (root / "host_delegation_packet.json").mkdir()

        rc, result = run_json(
            [
                sys.executable,
                str(ORCHESTRATOR),
                "auto-run",
                "--workflow-state",
                str(state_path),
                "--driver",
                "auto-host-readonly",
                "--max-ticks",
                "1",
                "--format",
                "json",
            ]
        )
        tick_results = result.get("tick_results", []) if isinstance(result.get("tick_results"), list) else []
        inner = tick_results[0] if tick_results and isinstance(tick_results[0], dict) else {}
        expect(
            rc != 0
            and result.get("status") == "auto_run_failed"
            and result.get("error_code") == "host_delegation_packet_export_failed"
            and result.get("blocked_reason") == "workflowd_packet_export_failed",
            f"auto-run must propagate packet export failure as a non-zero hard failure: {result}",
            problems,
        )
        expect(
            inner.get("status") == "workflowd_packet_export_failed"
            and inner.get("error_code") == "host_delegation_packet_export_failed",
            f"auto-run failure must retain the diagnosable workflowd result: {inner}",
            problems,
        )
        final_state = json.loads(state_path.read_text(encoding="utf-8"))
        expect(
            final_state.get("auto_agent_driver_status") != "workflowd_packet_export_failed",
            f"packet export failure must not be misclassified as agent-driver capability: {final_state.get('auto_agent_driver_status')}",
            problems,
        )
        expect(final_state.get("worker_assignments") == {}, f"failed auto-run must not record assignments: {final_state}", problems)
        expect(final_state.get("worker_results") == {}, f"failed auto-run must not ingest worker results: {final_state}", problems)
        expect(final_state.get("verifier_results") == {}, f"failed auto-run must not ingest verifier results: {final_state}", problems)


def check_orchestrator_markers(problems: list[str]) -> None:
    text = read_text(ORCHESTRATOR)
    for marker in (
        "continuous_refill",
        "next_refill_action",
        "refill_behavior",
        "remaining_work_units",
        "host_refill_event_contract",
        '"strategy": "event-driven-slot-refill"',
        '"completion_wait_mode": "any-agent-terminal-event"',
        '"wait_for_all_before_refill": False',
        '"rerun_continuity_gate_after_each_terminal_event": True',
        '"refill_dispatch_order": ["followup_task", "spawn_agent"]',
        '"reuse_just_idled_agent_first": True',
        '"assignment_identity_required": True',
        '"worker_assignments": {}',
        'awaiting_worker_result_items',
        'record-worker-assignment-event',
        '"contract_generator_invokes_collaboration_tools": False',
    ):
        expect(marker in text, f"orchestrator missing marker: {marker}", problems)
    expect(
        '"next_action": "build-verifier-wave" if collected == total else "host_delegate_workers"' in text,
        "partial worker result must continue host delegation instead of starting verifier wave",
        problems,
    )
    expect(
        '"next_action": "build-verifier-wave" if collected else "host_delegate_workers"' not in text,
        "truthy collected count must not act as an all-workers barrier",
        problems,
    )


def main() -> int:
    problems: list[str] = []
    check_compiler_profile_matrix(problems)
    check_ultra_workflow_fallback_materialization(problems)
    check_bridge_and_contract(problems)
    check_foundation_assignment_identity(problems)
    check_assignment_ledger_and_partial_barrier(problems)
    check_terminal_assignment_identity_binding(problems)
    check_stale_recovery_and_result_binding(problems)
    check_stale_terminal_transition_barrier(problems)
    check_concurrent_assignment_state_updates(problems)
    check_lock_path_boundary(problems)
    check_concurrent_packet_export_state_updates(problems)
    check_workflowd_assignment_bound_auto_path(problems)
    check_workflowd_single_run_claim(problems)
    check_workflowd_step_failure_propagation(problems)
    check_workflowd_packet_export_failure_barrier(problems)
    check_workflowd_tick_packet_export_failure_barrier(problems)
    check_auto_run_packet_export_failure_barrier(problems)
    check_orchestrator_markers(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
