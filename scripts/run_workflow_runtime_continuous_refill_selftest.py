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
        "explicit_skill_calls": ["wuyong-task-wizard", "wuyong-habit-full", "wuyong-workflow-runtime"],
        "user_text": "启用多 agents，尽可能并发执行，agent 结束后继续启动新的 agent",
        "expected_deliverables": ["analysis", "diagram", "fix", "verification", "report", "audit"],
        "multi_deliverable_task": True,
        "user_requested_multi_agent": True,
        "user_requested_workflow_runtime": True,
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
                "task_phase": "execution",
                "host_delegation_capability": "available",
                "runtime_spawn_capacity": 8,
                "current_active_agent_count": 0,
                "continuous_refill": True,
                "ready_work_units": units,
            }
        )
        expect(plan.get("desired_target_agent_count") == 8, f"ultra fallback must keep desired target 8: {plan}", problems)
        expect(plan.get("effective_target_agent_count", 0) >= 5, f"ultra fallback should match the highest materialized count, not 3: {plan}", problems)
        expect(plan.get("spawn_batch_size", 0) >= 5, f"ultra fallback should expose at least five first-wave spawns: {plan}", problems)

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
        expect(classified.get("continuous_refill", {}).get("baseline_refill_target") == 8, "workflow route must use ultra refill baseline 8", problems)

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
        expect(refill.get("baseline_refill_target") == 8, "contract must use baseline refill target 8", problems)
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
        executable_contract = json.loads(executable_contract_path.read_text(encoding="utf-8"))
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
                    "requested_skill": "wuyong-habit-full",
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


def check_orchestrator_markers(problems: list[str]) -> None:
    text = read_text(ORCHESTRATOR)
    for marker in ("continuous_refill", "next_refill_action", "refill_behavior", "remaining_work_units"):
        expect(marker in text, f"orchestrator missing marker: {marker}", problems)


def main() -> int:
    problems: list[str] = []
    check_ultra_workflow_fallback_materialization(problems)
    check_bridge_and_contract(problems)
    check_orchestrator_markers(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
