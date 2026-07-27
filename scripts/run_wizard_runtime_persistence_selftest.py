#!/usr/bin/env python3
"""End-to-end checks for V9 managed-workflow context persistence."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
ROUTE_ENGINE = ROOT / "scripts" / "wuyong_route_engine.py"
WORKFLOW_BRIDGE = (
    ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
)
CONTEXT_SCRIPTS = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-task-context"
    / "scripts"
)
CHECKPOINT_DRIVER = CONTEXT_SCRIPTS / "wizard_context_checkpoint.py"
SNAPSHOT_ENGINE = CONTEXT_SCRIPTS / "project_context_snapshot.py"
_CHECKPOINT_DRIVER_MODULE: Any | None = None
CHECKPOINT_ADMISSION_SCHEMA = "wuyong-checkpoint-admission/v1"
WORKFLOW_BINDING_SCHEMA = "wuyong-workflow-checkpoint-binding/v1"
CHECKPOINT_DOMAINS = {
    "implementation_root": (
        "wuyong-checkpoint-admission/v1:implementation-root"
    ),
    "route": "wuyong-checkpoint-admission/v1:route",
    "slice_contract": "wuyong-checkpoint-admission/v1:slice-contract",
    "intent": "wuyong-checkpoint-admission/v1:intent",
    "decision": "wuyong-checkpoint-admission/v1:decision",
    "binding": "wuyong-checkpoint-admission/v1:binding",
}


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def checkpoint_driver_module() -> Any:
    global _CHECKPOINT_DRIVER_MODULE
    if _CHECKPOINT_DRIVER_MODULE is not None:
        return _CHECKPOINT_DRIVER_MODULE
    context_scripts = str(CONTEXT_SCRIPTS)
    if context_scripts not in sys.path:
        sys.path.insert(0, context_scripts)
    spec = importlib.util.spec_from_file_location(
        "wizard_runtime_persistence_checkpoint_driver",
        CHECKPOINT_DRIVER,
    )
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load checkpoint driver module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _CHECKPOINT_DRIVER_MODULE = module
    return module


def run_json(
    command: list[str],
    *,
    expected_returncode: int = 0,
) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
    except subprocess.TimeoutExpired as exc:
        raise AssertionError(
            f"command blocked instead of returning within 5 seconds: {' '.join(command)}"
        ) from exc
    if completed.returncode != expected_returncode:
        raise AssertionError(
            f"command returned {completed.returncode}, expected {expected_returncode}: "
            f"{' '.join(command)}\nstdout={completed.stdout}\nstderr={completed.stderr}"
        )
    stream = completed.stdout if expected_returncode == 0 else completed.stderr
    try:
        payload = json.loads(stream)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"command did not emit JSON: {' '.join(command)}\n"
            f"stdout={completed.stdout}\nstderr={completed.stderr}"
        ) from exc
    assert_true(isinstance(payload, dict), "command JSON output must be an object")
    return payload


def test_checkpoint_driver_help_semantics() -> None:
    completed = subprocess.run(
        [sys.executable, str(CHECKPOINT_DRIVER), "--help"],
        cwd=ROOT,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=5,
    )
    assert_true(
        completed.returncode == 0,
        f"checkpoint driver --help failed: {completed.stderr}",
    )
    normalized_help = " ".join(completed.stdout.split())
    assert_true(
        (
            "Direct execution and a valid control-only decision are the only "
            "successful no-ops"
        )
        in normalized_help,
        "checkpoint driver help must limit successful no-op semantics",
    )
    assert_true(
        (
            "A blocked route or any non-admitted managed-route inconsistency "
            "fails closed with exit code 3 and zero writes"
        )
        in normalized_help,
        "checkpoint driver help must document fail-closed blocked semantics",
    )


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def domain_digest(domain: str, value: Any) -> str:
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(
        domain.encode("utf-8") + b"\0" + canonical.encode("utf-8")
    ).hexdigest()


def route_packet(text: str) -> dict[str, Any]:
    return run_json([sys.executable, str(ROUTE_ENGINE), "--user-text", text])


def readonly_slice(slice_id: str) -> dict[str, Any]:
    return {
        "slice_id": slice_id,
        "primary_goal": "验证工作流检查点持久化",
        "primary_output": "可恢复快照",
        "allowed_reads": ["scripts"],
        "allowed_writes": [],
        "allowed_files": [],
        "no_touch": [".git", "codex_artifact"],
        "max_change_budget": "readonly",
        "verification_command": "python3 scripts/run_wizard_runtime_persistence_selftest.py",
        "done_when": "检查点驱动的 E2E 验证通过",
        "stop_when": "任一准入或 CAS 不变量失败",
        "evidence_required": ["selftest result"],
        "policy_decision": {"decision": "allow"},
    }


def admission_packet(
    fixture_root: Path,
    *,
    label: str,
    mode: str,
    route: dict[str, Any] | None = None,
    implementation_root: Path | None = None,
    project_slug: str | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    contract = readonly_slice(f"slice-{label}")
    intent: dict[str, Any] = {
        "task_kind": "code-analysis",
        "readonly": True,
        "policy_decision": {"decision": "allow"},
    }
    if mode == "contract-required":
        intent.update(
            {
                "independent_work_unit_count": 2,
                "canonical_habit_resolution": {
                    "canonical_habit_skill": "wuyong-habit",
                    "habit_profile": "lite",
                },
            }
        )
    elif mode == "full-runtime":
        intent.update(
            {
                "task_kind": "bounded-loop",
                "canonical_habit_resolution": {
                    "canonical_habit_skill": "wuyong-habit",
                    "habit_profile": "full",
                },
            }
        )
    elif mode == "blocked":
        contract.pop("allowed_reads")
    elif mode != "control-only":
        raise AssertionError(f"unknown admission mode: {mode}")

    contract_path = fixture_root / f"{label}-slice.json"
    intent_path = fixture_root / f"{label}-intent.json"
    write_json(contract_path, contract)
    write_json(intent_path, intent)
    command = [
        sys.executable,
        str(WORKFLOW_BRIDGE),
        "--format",
        "json",
        "admit-route",
        "--slice-contract",
        str(contract_path),
        "--intent",
        str(intent_path),
    ]
    checkpoint_context = (route, implementation_root, project_slug, task_id)
    if any(value is not None for value in checkpoint_context):
        assert_true(
            all(value is not None for value in checkpoint_context),
            "checkpoint context fixture arguments must be all-or-none",
        )
        route_path = fixture_root / f"{label}-route.json"
        write_json(route_path, route)
        command.extend(
            [
                "--route-packet",
                str(route_path),
                "--implementation-root",
                str(implementation_root),
                "--project-slug",
                str(project_slug),
                "--task-id",
                str(task_id),
            ]
        )
    result = run_json(command)
    expected = mode
    actual = result.get("workflow_control_decision", {}).get("status")
    assert_true(
        actual == expected,
        f"bridge admission status should be {expected}, got {actual}",
    )
    return result


def snapshot_candidate(
    task_id: str,
    *,
    label: str,
    current_step: str = "写入首个检查点",
) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "goal": f"验证 {label}",
        "status": "in_progress",
        "phase": "implementation",
        "route": "managed-workflow",
        "scope": {
            "allowed_root": ".",
            "allowed_files": [
                "scripts/run_wizard_runtime_persistence_selftest.py",
                (
                    "wuyong-task-wizard/internal-modules/"
                    "wuyong-task-context/scripts/wizard_context_checkpoint.py"
                ),
            ],
            "forbidden_files": [".git"],
            "original_request": "验证 V9 管理工作流检查点持久化",
            "deliverables": ["受准入控制的当前任务快照"],
            "acceptance_criteria": ["exclusive create 与 CAS update 都正确"],
            "out_of_scope": ["commit", "push"],
        },
        "done_conditions": [
            {"summary": "准入边界正确", "status": "pending"},
            {"summary": "CAS 更新正确", "status": "pending"},
        ],
        "progress": {
            "completed_steps": ["读取 V9 route 与 admit-route 输出"],
            "current_step": current_step,
            "pending_steps": ["运行端到端验证"],
            "recent_success": "管理工作流准入已满足",
            "recent_incomplete": "最终验证尚未完成",
        },
        "decisions": [
            {
                "summary": "只持久化受限工作流绑定",
                "reason": "原始状态和日志属于 artifact 边界",
                "status": "accepted",
            }
        ],
        "assumptions": [
            {
                "summary": "工作流状态已由运行时生成",
                "validation": "驱动以相对路径安全读取并验证 SHA-256",
            }
        ],
        "authorization": {
            "writes": "current-repository-only",
            "commit": False,
            "push": False,
            "source": "explicit-user-engineering-request",
        },
        "workspace_state": {
            "cwd": ".",
            "repo_root": ".",
            "branch": "main",
            "head": "0123456789abcdef0123456789abcdef01234567",
            "dirty": True,
            "status_summary": "检查点驱动正在联调",
            "unrelated_dirty_changes": [],
            "generated_unreviewed": [],
            "rollback_notes": "移除对应任务的 current-context.md",
        },
        "changed_files": [
            {
                "path": (
                    "wuyong-task-wizard/internal-modules/"
                    "wuyong-task-context/scripts/wizard_context_checkpoint.py"
                ),
                "summary": "接入 V9 管理工作流准入",
                "ownership": "task-owned",
                "rollback_hint": "恢复驱动文件",
            }
        ],
        "validation": {
            "commands": ["python3 scripts/run_wizard_runtime_persistence_selftest.py"],
            "status": "pending",
            "results": [
                {
                    "command": "python3 scripts/run_wizard_runtime_persistence_selftest.py",
                    "status": "pending",
                    "exit_code": -1,
                    "summary": "等待运行",
                }
            ],
            "acceptance_matrix": [
                {
                    "criterion": "管理工作流检查点通过准入后可恢复",
                    "status": "pending",
                    "summary": "等待端到端验证",
                }
            ],
            "completion_decision": "not_ready",
            "pending": ["python3 scripts/run_wizard_runtime_persistence_selftest.py"],
        },
        "blockers": [],
        "risks": [
            {
                "summary": "并发更新可能使用陈旧基线",
                "mitigation": "强制 revision 与 digest 双重 CAS",
                "status": "mitigated",
            }
        ],
        "next_actions": [
            {"summary": "运行端到端验证", "owner": "main-agent", "status": "pending"}
        ],
        "collaboration": {
            "active_assignments": [],
            "completed_assignments": [],
            "failed_assignments": [],
            "coordination": "managed workflow",
            "effective_agents": 1,
        },
        "evidence_links": [],
    }


def binding(
    status: str,
    *,
    suffix: str = "one",
    slice_suffix: str = "contract",
) -> dict[str, str]:
    return {
        "binding_schema_version": WORKFLOW_BINDING_SCHEMA,
        "workflow_id": f"workflow-{suffix}",
        "run_id": f"run-{suffix}",
        "slice_id": f"slice-{slice_suffix}",
        "workflow_control_status": status,
    }


def bind_checkpoint_admission(
    *,
    implementation_root: Path,
    project_slug: str,
    task_id: str,
    route: dict[str, Any],
    admission: dict[str, Any],
    slice_id: str,
) -> dict[str, Any]:
    bound = json.loads(json.dumps(admission))
    decision = bound.get("workflow_control_decision")
    if not isinstance(decision, dict):
        return bound
    existing = bound.get("checkpoint_admission")
    core = {
        "schema_version": CHECKPOINT_ADMISSION_SCHEMA,
        "project_slug": project_slug,
        "implementation_root_sha256": domain_digest(
            CHECKPOINT_DOMAINS["implementation_root"],
            str(implementation_root.resolve(strict=True)),
        ),
        "task_id": task_id,
        "route_id": route["primary_route_id"],
        "route_sha256": domain_digest(CHECKPOINT_DOMAINS["route"], route),
        "slice_id": slice_id,
        "slice_contract_sha256": (
            existing.get("slice_contract_sha256")
            if isinstance(existing, dict)
            else domain_digest(
                CHECKPOINT_DOMAINS["slice_contract"],
                readonly_slice(slice_id),
            )
        ),
        "intent_sha256": (
            existing.get("intent_sha256")
            if isinstance(existing, dict)
            else domain_digest(
                CHECKPOINT_DOMAINS["intent"],
                {"selftest_fixture": True},
            )
        ),
        "decision_sha256": domain_digest(
            CHECKPOINT_DOMAINS["decision"],
            decision,
        ),
    }
    core["binding_sha256"] = domain_digest(
        CHECKPOINT_DOMAINS["binding"],
        core,
    )
    bound["checkpoint_admission"] = core
    return bound


def complete_binding(
    workflow_binding: dict[str, str],
    admission: dict[str, Any],
) -> dict[str, str]:
    completed = dict(workflow_binding)
    completed["checkpoint_admission_sha256"] = admission[
        "checkpoint_admission"
    ]["binding_sha256"]
    return completed


def rehash_checkpoint_admission(admission: dict[str, Any]) -> dict[str, Any]:
    rebound = json.loads(json.dumps(admission))
    checkpoint_admission = rebound["checkpoint_admission"]
    binding_core = {
        key: value
        for key, value in checkpoint_admission.items()
        if key != "binding_sha256"
    }
    checkpoint_admission["binding_sha256"] = domain_digest(
        CHECKPOINT_DOMAINS["binding"],
        binding_core,
    )
    return rebound


def canonical_state_relative_path(workflow_binding: dict[str, str]) -> str:
    return (
        "codex_artifact/aiskill-runtime/runs/"
        f"{workflow_binding['run_id']}/workflows/"
        f"{workflow_binding['workflow_id']}/workflow-state.json"
    )


def write_workflow_state(
    implementation_root: Path,
    workflow_binding: dict[str, str],
    *,
    updates: dict[str, Any] | None = None,
) -> tuple[str, str]:
    state_relative_path = canonical_state_relative_path(workflow_binding)
    state_path = implementation_root / state_relative_path
    state_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "workflow_id": workflow_binding["workflow_id"],
        "run_id": workflow_binding["run_id"],
        "slice_id": workflow_binding["slice_id"],
        "status": "running",
    }
    if updates:
        payload.update(updates)
    state_path.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return state_relative_path, hashlib.sha256(state_path.read_bytes()).hexdigest()


def driver_command(
    implementation_root: Path,
    project_slug: str,
    task_id: str,
    route: dict[str, Any],
    admission: dict[str, Any],
    *,
    event: str = "managed-checkpoint",
    workflow_binding: dict[str, Any] | None = None,
    state_relative_path: str | None = None,
    state_sha256: str | None = None,
    snapshot: dict[str, Any] | None = None,
    raw_snapshot: str | None = None,
    expected_revision: int | None = None,
    expected_digest: str | None = None,
    bind_controls: bool = True,
) -> list[str]:
    prepared_admission = admission
    prepared_binding = workflow_binding
    decision_status = admission.get("workflow_control_decision", {}).get("status")
    if (
        bind_controls
        and decision_status in {"contract-required", "full-runtime"}
        and workflow_binding is not None
    ):
        checkpoint_admission = admission.get("checkpoint_admission")
        context_matches = (
            isinstance(checkpoint_admission, dict)
            and checkpoint_admission.get("project_slug") == project_slug
            and checkpoint_admission.get("task_id") == task_id
            and checkpoint_admission.get("route_id")
            == route.get("primary_route_id")
            and checkpoint_admission.get("slice_id")
            == workflow_binding.get("slice_id")
            and checkpoint_admission.get("implementation_root_sha256")
            == domain_digest(
                CHECKPOINT_DOMAINS["implementation_root"],
                str(implementation_root.resolve(strict=True)),
            )
        )
        if context_matches:
            prepared_admission = admission
        else:
            prepared_admission = bind_checkpoint_admission(
                implementation_root=implementation_root,
                project_slug=project_slug,
                task_id=task_id,
                route=route,
                admission=admission,
                slice_id=str(workflow_binding.get("slice_id", "")),
            )
        prepared_binding = dict(workflow_binding)
        prepared_binding.setdefault(
            "checkpoint_admission_sha256",
            prepared_admission["checkpoint_admission"]["binding_sha256"],
        )
    command = [
        sys.executable,
        str(CHECKPOINT_DRIVER),
        "--implementation-root",
        str(implementation_root),
        "--project-slug",
        project_slug,
        "--route-json",
        json.dumps(route, ensure_ascii=False),
        "--admission-json",
        json.dumps(prepared_admission, ensure_ascii=False),
        "--event",
        event,
        "--task-id",
        task_id,
    ]
    if prepared_binding is not None:
        command.extend(
            ["--workflow-binding", json.dumps(prepared_binding, ensure_ascii=False)]
        )
    if state_relative_path is not None:
        command.extend(["--state-relative-path", state_relative_path])
    if state_sha256 is not None:
        command.extend(["--state-sha256", state_sha256])
    if snapshot is not None:
        command.extend(["--snapshot-json", json.dumps(snapshot, ensure_ascii=False)])
    if raw_snapshot is not None:
        command.extend(["--snapshot-json", raw_snapshot])
    if expected_revision is not None:
        command.extend(["--expected-revision", str(expected_revision)])
    if expected_digest is not None:
        command.extend(["--expected-digest", expected_digest])
    return command


def resume(
    implementation_root: Path,
    project_slug: str,
    task_id: str,
) -> dict[str, Any]:
    return run_json(
        [
            sys.executable,
            str(SNAPSHOT_ENGINE),
            "--implementation-root",
            str(implementation_root),
            "--project-slug",
            project_slug,
            "resume",
            "--task-id",
            task_id,
        ]
    )


def test_no_op_routes_create_zero_directories(
    fixture_root: Path,
    *,
    direct_route: dict[str, Any],
    managed_route: dict[str, Any],
    contract_admission: dict[str, Any],
    control_admission: dict[str, Any],
    blocked_admission: dict[str, Any],
) -> None:
    implementation_root = fixture_root / "noop-project"
    implementation_root.mkdir()

    cases = [
        ("direct", direct_route, contract_admission, "direct-execution"),
        ("control", managed_route, control_admission, "workflow-control-only"),
    ]
    for label, route, admission, expected_reason in cases:
        result = run_json(
            driver_command(
                implementation_root,
                "noop-project",
                f"task-{label}",
                route,
                admission,
                workflow_binding={"unexpected": "must-not-be-read"},
                state_relative_path="../../must-not-be-read",
                state_sha256="not-a-digest",
                raw_snapshot="{definitely-not-json",
            )
        )
        assert_true(result.get("status") == "not_required", f"{label} must be no-op")
        assert_true(result.get("write_performed") is False, f"{label} must not write")
        assert_true(result.get("reason") == expected_reason, f"{label} no-op reason")

    blocked_cases: list[tuple[str, dict[str, Any], dict[str, Any], str]] = [
        (
            "route-not-ok",
            {**managed_route, "status": "block"},
            contract_admission,
            "route-not-ok",
        ),
        (
            "admission-blocked",
            managed_route,
            blocked_admission,
            "workflow-control-blocked",
        ),
    ]
    policy_blocked_route = json.loads(json.dumps(managed_route))
    policy_blocked_route["policy_decision"]["decision"] = "block"
    blocked_cases.append(
        (
            "route-policy-blocked",
            policy_blocked_route,
            contract_admission,
            "route-policy-decision-not-allow",
        )
    )
    gate_not_pending_route = json.loads(json.dumps(managed_route))
    gate_not_pending_route["workflow_control_gate_status"] = "satisfied"
    blocked_cases.append(
        (
            "route-gate-not-pending",
            gate_not_pending_route,
            contract_admission,
            "route-workflow-control-gate-not-pending-admission",
        )
    )
    skill_missing_route = json.loads(json.dumps(managed_route))
    skill_missing_route["required_route_skills"] = []
    blocked_cases.append(
        (
            "route-runtime-skill-missing",
            skill_missing_route,
            contract_admission,
            "route-workflow-runtime-skill-not-required",
        )
    )
    for wrapper_field in ("executes_workflow", "spawns_agents", "writes_artifacts"):
        wrapper_invalid = json.loads(json.dumps(contract_admission))
        wrapper_invalid[wrapper_field] = True
        blocked_cases.append(
            (
                f"wrapper-{wrapper_field}",
                managed_route,
                wrapper_invalid,
                f"workflow-admission-wrapper-{wrapper_field}-not-false",
            )
        )
    wrapper_unknown = json.loads(json.dumps(contract_admission))
    wrapper_unknown["safe_to_compile"] = True
    blocked_cases.append(
        (
            "wrapper-unknown-field",
            managed_route,
            wrapper_unknown,
            "workflow-admission-wrapper-fields-incomplete-or-unknown",
        )
    )
    decision_unknown = json.loads(json.dumps(contract_admission))
    decision_unknown["workflow_control_decision"]["lookalike_gate"] = True
    blocked_cases.append(
        (
            "decision-unknown-field",
            managed_route,
            decision_unknown,
            "workflow-control-decision-fields-incomplete-or-unknown",
        )
    )
    decision_reason_missing = json.loads(json.dumps(contract_admission))
    decision_reason_missing["workflow_control_decision"]["reason"] = ""
    blocked_cases.append(
        (
            "decision-reason-missing",
            managed_route,
            decision_reason_missing,
            "workflow-control-decision-reason-invalid",
        )
    )
    boundary_blocked = json.loads(json.dumps(contract_admission))
    boundary_blocked["workflow_control_decision"]["boundary_status"] = "blocked"
    blocked_cases.append(
        (
            "boundary-blocked",
            managed_route,
            boundary_blocked,
            "workflow-boundary-not-satisfied",
        )
    )
    missing_boundary = json.loads(json.dumps(contract_admission))
    missing_boundary["workflow_control_decision"]["missing_boundaries"] = [
        "allowed_reads"
    ]
    blocked_cases.append(
        (
            "missing-boundary",
            managed_route,
            missing_boundary,
            "workflow-boundaries-missing-or-inconsistent",
        )
    )
    duplicate_required_boundary = json.loads(json.dumps(contract_admission))
    duplicate_required_boundary["workflow_control_decision"][
        "required_boundaries"
    ].append("allowed_reads")
    blocked_cases.append(
        (
            "duplicate-required-boundary",
            managed_route,
            duplicate_required_boundary,
            "workflow-required-boundaries-not-canonical",
        )
    )
    unexpected_required_boundary = json.loads(json.dumps(contract_admission))
    unexpected_required_boundary["workflow_control_decision"][
        "required_boundaries"
    ].append("untrusted_gate")
    unexpected_required_boundary["workflow_control_decision"][
        "required_boundaries"
    ].sort()
    blocked_cases.append(
        (
            "unexpected-required-boundary",
            managed_route,
            unexpected_required_boundary,
            "workflow-required-boundaries-not-canonical",
        )
    )
    invalid_work_unit_count = json.loads(json.dumps(contract_admission))
    invalid_work_unit_count["workflow_control_decision"][
        "materialized_work_unit_count"
    ] = True
    blocked_cases.append(
        (
            "invalid-work-unit-count",
            managed_route,
            invalid_work_unit_count,
            "workflow-materialized-work-unit-count-invalid",
        )
    )
    negative_work_unit_count = json.loads(json.dumps(contract_admission))
    negative_work_unit_count["workflow_control_decision"][
        "materialized_work_unit_count"
    ] = -1
    blocked_cases.append(
        (
            "negative-work-unit-count",
            managed_route,
            negative_work_unit_count,
            "workflow-materialized-work-unit-count-invalid",
        )
    )
    invalid_serial_section = json.loads(json.dumps(contract_admission))
    invalid_serial_section["workflow_control_decision"][
        "serial_critical_section"
    ] = "false"
    blocked_cases.append(
        (
            "invalid-serial-critical-section",
            managed_route,
            invalid_serial_section,
            "workflow-serial-critical-section-invalid",
        )
    )
    persistence_blocked = json.loads(json.dumps(contract_admission))
    persistence_blocked["workflow_control_decision"][
        "artifact_persistence_required"
    ] = False
    blocked_cases.append(
        (
            "persistence-blocked",
            managed_route,
            persistence_blocked,
            "artifact-persistence-gate-not-satisfied",
        )
    )
    readiness_blocked = json.loads(json.dumps(contract_admission))
    readiness_blocked["workflow_control_decision"][
        "workflow_control_execution_ready"
    ] = False
    blocked_cases.append(
        (
            "readiness-blocked",
            managed_route,
            readiness_blocked,
            "workflow-control-not-ready",
        )
    )
    version_invalid = json.loads(json.dumps(contract_admission))
    version_invalid["workflow_control_decision"]["workflow_admission_version"] = "v1"
    blocked_cases.append(
        (
            "admission-version-invalid",
            managed_route,
            version_invalid,
            "workflow-admission-version-not-v2",
        )
    )
    compile_blocked = json.loads(json.dumps(contract_admission))
    compile_blocked["workflow_control_decision"]["compile_required"] = False
    blocked_cases.append(
        (
            "compile-blocked",
            managed_route,
            compile_blocked,
            "workflow-compile-gate-not-satisfied",
        )
    )
    foundation_inconsistent = json.loads(json.dumps(contract_admission))
    foundation_inconsistent["workflow_control_decision"]["foundation_required"] = True
    blocked_cases.append(
        (
            "foundation-inconsistent",
            managed_route,
            foundation_inconsistent,
            "workflow-foundation-gate-inconsistent-with-status",
        )
    )
    binding_not_ready = json.loads(json.dumps(contract_admission))
    binding_not_ready["workflow_control_decision"][
        "habit_profile_binding_status"
    ] = "pending"
    blocked_cases.append(
        (
            "habit-binding-not-ready",
            managed_route,
            binding_not_ready,
            "workflow-habit-binding-not-ready",
        )
    )
    habit_profile_mismatch = json.loads(json.dumps(contract_admission))
    habit_profile_mismatch["workflow_control_decision"][
        "requested_habit_profile"
    ] = "full"
    blocked_cases.append(
        (
            "habit-profile-mismatch",
            managed_route,
            habit_profile_mismatch,
            "workflow-habit-binding-not-ready",
        )
    )
    control_not_ready = json.loads(json.dumps(control_admission))
    control_not_ready["workflow_control_decision"][
        "workflow_control_execution_ready"
    ] = False
    blocked_cases.append(
        (
            "control-not-ready",
            managed_route,
            control_not_ready,
            "workflow-control-not-ready",
        )
    )
    control_compile_inconsistent = json.loads(json.dumps(control_admission))
    control_compile_inconsistent["workflow_control_decision"][
        "compile_required"
    ] = True
    blocked_cases.append(
        (
            "control-compile-inconsistent",
            managed_route,
            control_compile_inconsistent,
            "control-only-compile-gate-invalid",
        )
    )
    control_foundation_inconsistent = json.loads(json.dumps(control_admission))
    control_foundation_inconsistent["workflow_control_decision"][
        "foundation_required"
    ] = True
    blocked_cases.append(
        (
            "control-foundation-inconsistent",
            managed_route,
            control_foundation_inconsistent,
            "control-only-foundation-gate-invalid",
        )
    )
    control_persistence_inconsistent = json.loads(json.dumps(control_admission))
    control_persistence_inconsistent["workflow_control_decision"][
        "artifact_persistence_required"
    ] = True
    blocked_cases.append(
        (
            "control-persistence-inconsistent",
            managed_route,
            control_persistence_inconsistent,
            "control-only-persistence-gate-invalid",
        )
    )
    control_habit_inconsistent = json.loads(json.dumps(control_admission))
    control_habit_inconsistent["workflow_control_decision"][
        "habit_profile_authority"
    ] = "lookalike-habit"
    blocked_cases.append(
        (
            "control-habit-inconsistent",
            managed_route,
            control_habit_inconsistent,
            "control-only-habit-binding-not-ready",
        )
    )
    control_count_inconsistent = json.loads(json.dumps(control_admission))
    control_count_inconsistent["workflow_control_decision"][
        "materialized_work_unit_count"
    ] = 2
    blocked_cases.append(
        (
            "control-count-inconsistent",
            managed_route,
            control_count_inconsistent,
            "workflow-control-status-inconsistent-with-work-unit-count",
        )
    )
    for label, route, admission, expected_reason in blocked_cases:
        result = run_json(
            driver_command(
                implementation_root,
                "noop-project",
                f"task-{label}",
                route,
                admission,
                raw_snapshot="{definitely-not-json",
            ),
            expected_returncode=3,
        )
        assert_true(result.get("status") == "blocked", f"{label} must block")
        assert_true(result.get("write_performed") is False, f"{label} must not write")
        assert_true(result.get("reason") == expected_reason, f"{label} blocked reason")

    assert_true(
        not (implementation_root / "codex_context").exists(),
        "direct/control-only/blocked routes must create zero context directories",
    )
    assert_true(
        not (implementation_root / "codex_artifact").exists(),
        "checkpoint driver must not create artifact directories for no-op routes",
    )


def test_managed_checkpoint_create_update_and_stale_cas(
    fixture_root: Path,
    *,
    managed_route: dict[str, Any],
    contract_admission: dict[str, Any],
) -> None:
    implementation_root = fixture_root / "managed-project"
    raw_state_marker = "RAW-WORKFLOW-STATE-MUST-NOT-ENTER-CONTEXT"
    task_id = "task-managed"
    project_slug = "managed-project"
    workflow_binding = binding("contract-required")
    state_relative_path, state_sha256 = write_workflow_state(
        implementation_root,
        workflow_binding,
        updates={"raw_marker": raw_state_marker},
    )
    contract_admission = admission_packet(
        fixture_root,
        label="contract",
        mode="contract-required",
        route=managed_route,
        implementation_root=implementation_root,
        project_slug=project_slug,
        task_id=task_id,
    )
    assert_true(
        contract_admission.get("checkpoint_admission", {}).get("slice_id")
        == workflow_binding["slice_id"],
        "bridge admission slice must match the positive workflow binding",
    )

    created = run_json(
        driver_command(
            implementation_root,
            project_slug,
            task_id,
            managed_route,
            contract_admission,
            state_relative_path=state_relative_path,
            state_sha256=state_sha256,
            snapshot=snapshot_candidate(task_id, label="首个检查点"),
        )
    )
    assert_true(created.get("checkpoint_mode") == "exclusive-create", "first save mode")
    assert_true(created.get("revision") == 1, "first save revision")
    assert_true(created.get("write_performed") is True, "first save write evidence")
    assert_true(
        created.get("checkpoint_driver_schema")
        == "wuyong-wizard-context-checkpoint/v3",
        "managed checkpoint must identify driver schema v3",
    )
    saved_binding = created.get("workflow_binding", {})
    assert_true(
        set(saved_binding)
        == {
            "binding_schema_version",
            "workflow_id",
            "run_id",
            "slice_id",
            "workflow_control_status",
            "checkpoint_admission_sha256",
        },
        "driver must derive the exact six-field workflow binding",
    )
    assert_true(
        created.get("workflow_binding_source")
        == "derived-from-state-and-admission"
        and created.get("supplied_workflow_binding_verified") is False,
        "production checkpoint must materialize binding without caller input",
    )
    managed_workflow = created.get("managed_workflow", {})
    assert_true(
        set(managed_workflow)
        == {
            "binding_schema_version",
            "workflow_id",
            "run_id",
            "slice_id",
            "workflow_control_status",
            "checkpoint_admission_sha256",
            "route_id",
            "route_sha256",
            "implementation_root_sha256",
            "state_relative_path",
            "state_sha256",
            "checkpoint_event",
            "completion_authority",
        },
        "persisted managed_workflow must use the exact v4 binding fields",
    )
    assert_true(
        managed_workflow.get("state_relative_path") == state_relative_path,
        "state path",
    )
    assert_true(
        managed_workflow.get("state_sha256") == state_sha256,
        "state hash",
    )
    assert_true(
        managed_workflow.get("completion_authority") == "Verification Gate",
        "completion authority",
    )

    current_path = Path(str(created["path"]))
    expected_path = (
        implementation_root.resolve()
        / "codex_context"
        / project_slug
        / "tasks"
        / task_id
        / "snapshot"
        / "current-context.md"
    )
    assert_true(current_path == expected_path, "snapshot must use project-slug namespace")
    rendered = current_path.read_text(encoding="utf-8")
    assert_true(raw_state_marker not in rendered, "raw workflow state must not enter context")
    assert_true(state_relative_path in rendered, "state relative path must be persisted")
    assert_true(state_sha256 in rendered, "state hash must be persisted")
    assert_true(
        hashlib.sha256((implementation_root / state_relative_path).read_bytes()).hexdigest()
        == state_sha256,
        "checkpoint driver must not mutate workflow state",
    )

    updated_candidate = snapshot_candidate(
        task_id,
        label="CAS 更新",
        current_step="写入第二个检查点",
    )
    updated = run_json(
        driver_command(
            implementation_root,
            project_slug,
            task_id,
            managed_route,
            contract_admission,
            workflow_binding=workflow_binding,
            state_relative_path=state_relative_path,
            state_sha256=state_sha256,
            snapshot=updated_candidate,
            expected_revision=int(created["revision"]),
            expected_digest=str(created["digest"]),
        )
    )
    assert_true(updated.get("checkpoint_mode") == "cas-update", "update mode")
    assert_true(updated.get("revision") == 2, "update revision")
    assert_true(
        updated.get("supplied_workflow_binding_verified") is True,
        "matching supplied binding must be accepted as an audit assertion",
    )

    stale_candidate = snapshot_candidate(
        task_id,
        label="陈旧 CAS",
        current_step="陈旧内容不得覆盖",
    )
    stale = run_json(
        driver_command(
            implementation_root,
            project_slug,
            task_id,
            managed_route,
            contract_admission,
            workflow_binding=workflow_binding,
            state_relative_path=state_relative_path,
            state_sha256=state_sha256,
            snapshot=stale_candidate,
            expected_revision=int(created["revision"]),
            expected_digest=str(created["digest"]),
        ),
        expected_returncode=2,
    )
    assert_true(stale.get("status") == "error", "stale CAS must fail")
    assert_true("CAS conflict" in str(stale.get("error")), "stale CAS error")
    current = resume(implementation_root, project_slug, task_id)
    assert_true(current.get("revision") == 2, "stale CAS must retain revision 2")
    assert_true(
        current.get("snapshot", {}).get("progress", {}).get("current_step")
        == "写入第二个检查点",
        "stale CAS must not overwrite current snapshot",
    )

    terminal_candidate = snapshot_candidate(
        "task-terminal-mismatch",
        label="运行态不得映射完成快照",
    )
    terminal_candidate["status"] = "completed"
    terminal_mismatch = run_json(
        driver_command(
            implementation_root,
            project_slug,
            "task-terminal-mismatch",
            managed_route,
            contract_admission,
            workflow_binding=workflow_binding,
            state_relative_path=state_relative_path,
            state_sha256=state_sha256,
            snapshot=terminal_candidate,
        ),
        expected_returncode=3,
    )
    assert_true(
        "status=closed_done and completion_decision=done"
        in str(terminal_mismatch.get("reason")),
        "running workflow state must not authorize a completed snapshot",
    )
    assert_true(
        not (
            implementation_root
            / "codex_context"
            / project_slug
            / "tasks"
            / "task-terminal-mismatch"
        ).exists(),
        "terminal mismatch must not create a task directory",
    )

    wrong_hash = run_json(
        driver_command(
            implementation_root,
            project_slug,
            "task-wrong-hash",
            managed_route,
            contract_admission,
            workflow_binding=workflow_binding,
            state_relative_path=state_relative_path,
            state_sha256="0" * 64,
            snapshot=snapshot_candidate("task-wrong-hash", label="错误状态哈希"),
        ),
        expected_returncode=3,
    )
    assert_true(
        "does not match" in str(wrong_hash.get("reason")),
        "wrong state hash fails",
    )
    assert_true(
        not (
            implementation_root
            / "codex_context"
            / project_slug
            / "tasks"
            / "task-wrong-hash"
        ).exists(),
        "failed state verification must not create a task directory",
    )

    forbidden_binding = {
        **binding("contract-required", suffix="raw"),
        "raw_state": {"status": "running"},
    }
    forbidden = run_json(
        driver_command(
            implementation_root,
            project_slug,
            "task-forbidden-binding",
            managed_route,
            contract_admission,
            workflow_binding=forbidden_binding,
            state_relative_path=state_relative_path,
            state_sha256=state_sha256,
            snapshot=snapshot_candidate(
                "task-forbidden-binding",
                label="禁止原始状态绑定",
            ),
        ),
        expected_returncode=3,
    )
    assert_true(
        "forbidden fields" in str(forbidden.get("reason")),
        "raw workflow binding fields must fail closed",
    )
    assert_true(
        not (
            implementation_root
            / "codex_context"
            / project_slug
            / "tasks"
            / "task-forbidden-binding"
        ).exists(),
        "forbidden binding must not create a task directory",
    )

    noncanonical = run_json(
        driver_command(
            implementation_root,
            project_slug,
            "task-noncanonical-state",
            managed_route,
            contract_admission,
            workflow_binding=workflow_binding,
            state_relative_path="runtime/workflow-state.json",
            state_sha256=state_sha256,
            snapshot=snapshot_candidate(
                "task-noncanonical-state",
                label="非 canonical 状态路径",
            ),
        ),
        expected_returncode=3,
    )
    assert_true(
        "canonical workflow namespace" in str(noncanonical.get("reason")),
        "state path outside canonical runtime namespace must fail closed",
    )

    conflicting_binding = binding("contract-required", suffix="identity")
    conflicting_path, conflicting_digest = write_workflow_state(
        implementation_root,
        conflicting_binding,
        updates={"slice_id": "slice-conflict"},
    )
    identity_conflict = run_json(
        driver_command(
            implementation_root,
            project_slug,
            "task-identity-conflict",
            managed_route,
            contract_admission,
            workflow_binding=conflicting_binding,
            state_relative_path=conflicting_path,
            state_sha256=conflicting_digest,
            snapshot=snapshot_candidate(
                "task-identity-conflict",
                label="状态身份冲突",
            ),
        ),
        expected_returncode=3,
    )
    assert_true(
        "slice_id conflicts" in str(identity_conflict.get("reason")),
        "workflow state identity must match the restricted binding",
    )
    assert_true(
        not (
            implementation_root
            / "codex_context"
            / project_slug
            / "tasks"
            / "task-identity-conflict"
        ).exists(),
        "identity conflict must not create a task directory",
    )

    malformed_binding = binding("contract-required", suffix="malformed")
    malformed_relative_path = canonical_state_relative_path(malformed_binding)
    malformed_path = implementation_root / malformed_relative_path
    malformed_path.parent.mkdir(parents=True, exist_ok=True)
    malformed_path.write_text('{"workflow_id":"unterminated"', encoding="utf-8")
    malformed_digest = hashlib.sha256(malformed_path.read_bytes()).hexdigest()
    malformed = run_json(
        driver_command(
            implementation_root,
            project_slug,
            "task-malformed-state",
            managed_route,
            contract_admission,
            workflow_binding=malformed_binding,
            state_relative_path=malformed_relative_path,
            state_sha256=malformed_digest,
            snapshot=snapshot_candidate(
                "task-malformed-state",
                label="畸形状态 JSON",
            ),
        ),
        expected_returncode=3,
    )
    assert_true(
        "workflow state is not valid JSON" in str(malformed.get("reason")),
        "malformed workflow state JSON must fail closed",
    )


def test_managed_snapshot_requires_internal_receipt(
    fixture_root: Path,
) -> None:
    module = checkpoint_driver_module()
    snapshot_engine = module.snapshot_engine
    implementation_root = fixture_root / "missing-receipt-project"
    task_id = "task-missing-receipt"
    workflow_binding = binding("contract-required", suffix="missing-receipt")
    candidate = snapshot_candidate(task_id, label="缺失内部授权回执")
    candidate["managed_workflow"] = {
        **workflow_binding,
        "state_relative_path": canonical_state_relative_path(workflow_binding),
        "state_sha256": "0" * 64,
        "checkpoint_event": "managed-checkpoint",
        "completion_authority": "Verification Gate",
    }
    try:
        snapshot_engine.save_snapshot(
            implementation_root,
            "missing-receipt-project",
            task_id,
            candidate,
            create=True,
        )
    except snapshot_engine.SnapshotError as exc:
        assert_true(
            str(exc).startswith("managed checkpoint authorization"),
            "managed save without an internal receipt must fail at authorization",
        )
    else:
        raise AssertionError(
            "managed save without an internal authorization receipt must fail"
        )
    assert_true(
        not (implementation_root / "codex_context").exists(),
        "missing authorization receipt must fail before creating context storage",
    )


def test_legacy_v3_snapshot_is_cas_upgraded_to_bound_v4(
    fixture_root: Path,
    *,
    managed_route: dict[str, Any],
    contract_admission: dict[str, Any],
) -> None:
    module = checkpoint_driver_module()
    snapshot_engine = module.snapshot_engine
    implementation_root = fixture_root / "legacy-v3-project"
    project_slug = "legacy-v3-project"
    task_id = "task-legacy-v3"
    workflow = binding("contract-required", suffix="legacy-v3")
    state_relative_path, state_sha256 = write_workflow_state(
        implementation_root,
        workflow,
    )
    legacy_candidate = snapshot_candidate(task_id, label="legacy v3")
    legacy_candidate["managed_workflow"] = {
        "workflow_id": workflow["workflow_id"],
        "run_id": workflow["run_id"],
        "slice_id": workflow["slice_id"],
        "workflow_control_status": workflow["workflow_control_status"],
        "state_relative_path": state_relative_path,
        "state_sha256": state_sha256,
        "checkpoint_event": "legacy-checkpoint",
        "completion_authority": "Verification Gate",
    }
    legacy_snapshot = snapshot_engine.validate_snapshot_payload(
        legacy_candidate,
        task_id,
        schema_version=snapshot_engine.LEGACY_SCHEMA_VERSION,
    )
    canonical_root = implementation_root.resolve(strict=True)
    legacy_envelope = {
        "schema_version": snapshot_engine.LEGACY_SCHEMA_VERSION,
        "project_slug": project_slug,
        "task_id": task_id,
        "revision": 1,
        "saved_at": snapshot_engine.now_iso(),
        "implementation_root": str(canonical_root),
        "implementation_root_identity": snapshot_engine._root_identity(
            canonical_root,
            os.stat(canonical_root),
        ),
        "snapshot_sha256": snapshot_engine.sha256_text(
            snapshot_engine.canonical_json(legacy_snapshot)
        ),
        "snapshot": legacy_snapshot,
    }
    legacy_markdown = snapshot_engine.render_markdown(legacy_envelope)
    current_path = (
        canonical_root
        / "codex_context"
        / project_slug
        / "tasks"
        / task_id
        / "snapshot"
        / "current-context.md"
    )
    current_path.parent.mkdir(parents=True)
    current_path.write_text(legacy_markdown, encoding="utf-8")
    legacy_resume = resume(implementation_root, project_slug, task_id)
    assert_true(
        legacy_resume.get("revision") == 1,
        "legacy v3 fixture must be readable before upgrade",
    )

    bound_admission = bind_checkpoint_admission(
        implementation_root=implementation_root,
        project_slug=project_slug,
        task_id=task_id,
        route=managed_route,
        admission=contract_admission,
        slice_id=workflow["slice_id"],
    )
    upgraded = run_json(
        driver_command(
            implementation_root,
            project_slug,
            task_id,
            managed_route,
            bound_admission,
            state_relative_path=state_relative_path,
            state_sha256=state_sha256,
            snapshot=snapshot_candidate(task_id, label="bound v4 upgrade"),
            expected_revision=int(legacy_resume["revision"]),
            expected_digest=str(legacy_resume["digest"]),
            bind_controls=False,
        )
    )
    assert_true(
        upgraded.get("checkpoint_mode") == "cas-update"
        and upgraded.get("revision") == 2,
        "driver must CAS-upgrade a real legacy v3 snapshot",
    )
    upgraded_envelope = snapshot_engine.parse_markdown(
        current_path.read_text(encoding="utf-8"),
        expected_project_slug=project_slug,
        expected_task_id=task_id,
        expected_implementation_root=canonical_root,
        expected_implementation_root_identity=legacy_envelope[
            "implementation_root_identity"
        ],
    )
    assert_true(
        upgraded_envelope.get("schema_version") == snapshot_engine.SCHEMA_VERSION,
        "CAS upgrade must rewrite the envelope as v4",
    )
    assert_true(
        set(
            upgraded_envelope.get("snapshot", {}).get(
                "managed_workflow",
                {},
            )
        )
        == {
            "binding_schema_version",
            "workflow_id",
            "run_id",
            "slice_id",
            "workflow_control_status",
            "checkpoint_admission_sha256",
            "route_id",
            "route_sha256",
            "implementation_root_sha256",
            "state_relative_path",
            "state_sha256",
            "checkpoint_event",
            "completion_authority",
        },
        "v3 upgrade must materialize the exact bound v4 managed_workflow",
    )


def test_checkpoint_binding_replay_and_receipt_isolation(
    fixture_root: Path,
    *,
    managed_route: dict[str, Any],
    contract_admission: dict[str, Any],
) -> None:
    implementation_root = fixture_root / "binding-replay-project"
    implementation_root.mkdir()
    project_slug = "binding-replay-project"
    task_id = "task-binding-base"
    workflow_binding = binding("contract-required", suffix="binding-base")
    base_admission = bind_checkpoint_admission(
        implementation_root=implementation_root,
        project_slug=project_slug,
        task_id=task_id,
        route=managed_route,
        admission=contract_admission,
        slice_id=workflow_binding["slice_id"],
    )
    bound_binding = complete_binding(workflow_binding, base_admission)
    state_relative_path, state_sha256 = write_workflow_state(
        implementation_root,
        bound_binding,
    )

    def expect_blocked(
        label: str,
        *,
        admission: dict[str, Any] | None = None,
        workflow: dict[str, Any] | None = None,
        route: dict[str, Any] | None = None,
        root: Path | None = None,
        project: str | None = None,
        task: str | None = None,
        state_path: str | None = None,
        state_digest: str | None = None,
    ) -> None:
        target_root = root or implementation_root
        target_root.mkdir(exist_ok=True)
        result = run_json(
            driver_command(
                target_root,
                project or project_slug,
                task or task_id,
                route or managed_route,
                admission or base_admission,
                workflow_binding=workflow if workflow is not None else bound_binding,
                state_relative_path=state_path or state_relative_path,
                state_sha256=state_digest or state_sha256,
                snapshot=snapshot_candidate(task or task_id, label=label),
                bind_controls=False,
            ),
            expected_returncode=3,
        )
        assert_true(
            result.get("status") == "blocked"
            and result.get("write_performed") is False,
            f"{label} must block before writes",
        )

    missing_envelope = json.loads(json.dumps(base_admission))
    missing_envelope.pop("checkpoint_admission")
    expect_blocked("missing-envelope", admission=missing_envelope)

    old_envelope = json.loads(json.dumps(base_admission))
    old_envelope["checkpoint_admission"]["schema_version"] = (
        "wuyong-checkpoint-admission/v0"
    )
    expect_blocked("old-envelope", admission=old_envelope)

    old_binding = {
        key: value
        for key, value in bound_binding.items()
        if key not in {"binding_schema_version", "checkpoint_admission_sha256"}
    }
    expect_blocked("old-binding", workflow=old_binding)
    expect_blocked(
        "unbound-binding",
        workflow={**bound_binding, "checkpoint_admission_sha256": "0" * 64},
    )
    supplied_mismatches = {
        "binding_schema_version": "wuyong-workflow-checkpoint-binding/v0",
        "workflow_id": "workflow-other",
        "run_id": "run-other",
        "slice_id": "slice-other",
        "workflow_control_status": "full-runtime",
        "checkpoint_admission_sha256": "0" * 64,
    }
    for field, mismatched_value in supplied_mismatches.items():
        expect_blocked(
            f"supplied-{field}-mismatch",
            workflow={**bound_binding, field: mismatched_value},
        )
    noncanonical_state_paths = {
        "leading-dot": f"./{state_relative_path}",
        "embedded-dot": state_relative_path.replace(
            "/workflows/",
            "/./workflows/",
        ),
        "trailing-separator": f"{state_relative_path}/",
    }
    for label, noncanonical_path in noncanonical_state_paths.items():
        expect_blocked(
            f"state-path-{label}",
            state_path=noncanonical_path,
        )

    behavior_write_route = json.loads(json.dumps(managed_route))
    behavior_write_route["can_write_by_default"] = True
    behavior_task = "task-behavior-write-oracle-missing"
    behavior_admission = bind_checkpoint_admission(
        implementation_root=implementation_root,
        project_slug=project_slug,
        task_id=behavior_task,
        route=behavior_write_route,
        admission=contract_admission,
        slice_id=workflow_binding["slice_id"],
    )
    behavior_boundary = run_json(
        driver_command(
            implementation_root,
            project_slug,
            behavior_task,
            behavior_write_route,
            behavior_admission,
            state_relative_path=state_relative_path,
            state_sha256=state_sha256,
            snapshot=snapshot_candidate(
                behavior_task,
                label="behavior write oracle missing",
            ),
            bind_controls=False,
        ),
        expected_returncode=3,
    )
    assert_true(
        behavior_boundary.get("status") == "blocked"
        and behavior_boundary.get("write_performed") is False,
        "behavior-write route without test oracle boundary must block before writes",
    )

    project_replay = json.loads(json.dumps(base_admission))
    project_replay["checkpoint_admission"]["project_slug"] = "other-project"
    expect_blocked("project-replay", admission=project_replay)
    task_replay = json.loads(json.dumps(base_admission))
    task_replay["checkpoint_admission"]["task_id"] = "task-other"
    expect_blocked("task-replay", admission=task_replay)
    route_id_replay = json.loads(json.dumps(base_admission))
    route_id_replay["checkpoint_admission"]["route_id"] = "other-route"
    expect_blocked("route-id-replay", admission=route_id_replay)
    root_replay = fixture_root / "binding-other-root"
    root_replay.mkdir()
    expect_blocked("root-replay", root=root_replay)

    route_packet_replay = json.loads(json.dumps(managed_route))
    route_packet_replay["selected_route_source"] = "replayed-route"
    expect_blocked("route-digest-replay", route=route_packet_replay)
    decision_replay = json.loads(json.dumps(base_admission))
    decision_replay["workflow_control_decision"]["reason"] = "replayed decision"
    expect_blocked("decision-digest-replay", admission=decision_replay)
    for field in (
        "route_sha256",
        "decision_sha256",
        "binding_sha256",
        "slice_contract_sha256",
        "intent_sha256",
    ):
        digest_replay = json.loads(json.dumps(base_admission))
        digest_replay["checkpoint_admission"][field] = "0" * 64
        expect_blocked(f"{field}-replay", admission=digest_replay)

    slice_replay_admission = json.loads(json.dumps(base_admission))
    slice_replay_admission["checkpoint_admission"]["slice_id"] = "slice-other"
    slice_replay_admission = rehash_checkpoint_admission(slice_replay_admission)
    slice_state_binding = binding(
        "contract-required",
        suffix="slice-replay",
        slice_suffix="other",
    )
    slice_state_path, slice_state_digest = write_workflow_state(
        implementation_root,
        slice_state_binding,
    )
    slice_replay_binding = {
        **complete_binding(slice_state_binding, slice_replay_admission),
        "slice_id": "slice-contract",
        "checkpoint_admission_sha256": (
            slice_replay_admission["checkpoint_admission"]["binding_sha256"]
        ),
    }
    expect_blocked(
        "slice-replay",
        admission=slice_replay_admission,
        workflow=slice_replay_binding,
        state_path=slice_state_path,
        state_digest=slice_state_digest,
    )

    for identity_field in ("workflow_id", "run_id"):
        mismatch_binding = binding(
            "contract-required",
            suffix=f"{identity_field}-mismatch",
        )
        mismatch_task_id = f"task-{identity_field}-state-mismatch"
        mismatch_admission = bind_checkpoint_admission(
            implementation_root=implementation_root,
            project_slug=project_slug,
            task_id=mismatch_task_id,
            route=managed_route,
            admission=contract_admission,
            slice_id=mismatch_binding["slice_id"],
        )
        mismatch_binding = complete_binding(
            mismatch_binding,
            mismatch_admission,
        )
        mismatch_path, mismatch_digest = write_workflow_state(
            implementation_root,
            mismatch_binding,
            updates={identity_field: f"{identity_field}-other"},
        )
        mismatch_result = run_json(
            driver_command(
                implementation_root,
                project_slug,
                mismatch_task_id,
                managed_route,
                mismatch_admission,
                workflow_binding=mismatch_binding,
                state_relative_path=mismatch_path,
                state_sha256=mismatch_digest,
                snapshot=snapshot_candidate(
                    mismatch_task_id,
                    label=f"{identity_field} state mismatch",
                ),
                bind_controls=False,
            ),
            expected_returncode=3,
        )
        assert_true(
            f"{identity_field} conflicts" in str(mismatch_result.get("reason")),
            f"{identity_field} state mismatch must fail closed",
        )

    state_digest_result = run_json(
        driver_command(
            implementation_root,
            project_slug,
            "task-state-digest-mismatch",
            managed_route,
            contract_admission,
            workflow_binding=workflow_binding,
            state_relative_path=state_relative_path,
            state_sha256="0" * 64,
            snapshot=snapshot_candidate(
                "task-state-digest-mismatch",
                label="state digest mismatch",
            ),
        ),
        expected_returncode=3,
    )
    assert_true(
        "does not match" in str(state_digest_result.get("reason")),
        "workflow state digest mismatch must fail closed",
    )

    module = checkpoint_driver_module()
    snapshot_engine = module.snapshot_engine
    receipt = snapshot_engine.authorize_managed_checkpoint(
        managed_route,
        base_admission,
        project_slug=project_slug,
        task_id=task_id,
        workflow_binding=bound_binding,
        state_sha256=state_sha256,
        implementation_root_sha256=(
            base_admission["checkpoint_admission"][
                "implementation_root_sha256"
            ]
        ),
    )
    receipt_managed_workflow = {
        **bound_binding,
        "route_id": base_admission["checkpoint_admission"]["route_id"],
        "route_sha256": base_admission["checkpoint_admission"]["route_sha256"],
        "implementation_root_sha256": (
            base_admission["checkpoint_admission"][
                "implementation_root_sha256"
            ]
        ),
        "state_relative_path": canonical_state_relative_path(bound_binding),
        "state_sha256": state_sha256,
        "checkpoint_event": "managed-checkpoint",
        "completion_authority": "Verification Gate",
    }
    for field, replay_value in (
        ("workflow_id", "workflow-cross-run"),
        ("run_id", "run-cross-run"),
        ("state_sha256", "0" * 64),
    ):
        receipt_replay = dict(receipt_managed_workflow)
        receipt_replay[field] = replay_value
        if field in {"workflow_id", "run_id"}:
            receipt_replay["state_relative_path"] = (
                canonical_state_relative_path(receipt_replay)
            )
        replay_candidate = snapshot_candidate(
            task_id,
            label=f"receipt {field} replay",
        )
        replay_candidate["managed_workflow"] = receipt_replay
        try:
            snapshot_engine.save_snapshot(
                implementation_root,
                project_slug,
                task_id,
                replay_candidate,
                authorization=receipt,
                create=True,
            )
        except snapshot_engine.SnapshotError as exc:
            assert_true(
                f"{field} conflicts" in str(exc),
                f"receipt must reject a replayed {field}",
            )
        else:
            raise AssertionError(
                f"receipt must not authorize a different {field}"
            )

    assert_true(
        not (implementation_root / "codex_context").exists()
        and not (root_replay / "codex_context").exists(),
        "all replay and receipt mismatch cases must create zero context directories",
    )


def test_full_runtime_and_nested_gate(
    fixture_root: Path,
    *,
    managed_route: dict[str, Any],
    full_admission: dict[str, Any],
    contract_admission: dict[str, Any],
) -> None:
    implementation_root = fixture_root / "full-runtime-project"
    workflow_binding = binding(
        "full-runtime",
        suffix="full",
        slice_suffix="full",
    )
    state_relative_path, digest = write_workflow_state(
        implementation_root,
        workflow_binding,
    )
    full_admission = admission_packet(
        fixture_root,
        label="full",
        mode="full-runtime",
        route=managed_route,
        implementation_root=implementation_root,
        project_slug="full-runtime-project",
        task_id="task-full-runtime",
    )

    created = run_json(
        driver_command(
            implementation_root,
            "full-runtime-project",
            "task-full-runtime",
            managed_route,
            full_admission,
            workflow_binding=workflow_binding,
            state_relative_path=state_relative_path,
            state_sha256=digest,
            snapshot=snapshot_candidate("task-full-runtime", label="full runtime"),
        )
    )
    assert_true(created.get("revision") == 1, "full-runtime admission must save")
    assert_true(
        created.get("workflow_binding", {}).get("workflow_control_status")
        == "full-runtime",
        "full-runtime binding status",
    )
    assert_true(
        created.get("supplied_workflow_binding_verified") is True,
        "matching full-runtime supplied binding must be audit-verified",
    )

    nested_not_ready = json.loads(json.dumps(contract_admission))
    nested_not_ready["workflow_control_decision"][
        "workflow_control_execution_ready"
    ] = False
    nested_not_ready["workflow_control_execution_ready"] = True
    result = run_json(
        driver_command(
            implementation_root,
            "full-runtime-project",
            "task-nested-not-ready",
            managed_route,
            nested_not_ready,
            raw_snapshot="{not-json",
        ),
        expected_returncode=3,
    )
    assert_true(
        result.get("status") == "blocked",
        "nested readiness failure must return blocked",
    )
    assert_true(
        result.get("reason")
        == "workflow-admission-wrapper-fields-incomplete-or-unknown",
        "driver must reject a top-level readiness lookalike",
    )
    assert_true(
        not (
            implementation_root
            / "codex_context"
            / "full-runtime-project"
            / "tasks"
            / "task-nested-not-ready"
        ).exists(),
        "nested not-ready gate must not create a task directory",
    )

    foundation_not_required = json.loads(json.dumps(full_admission))
    foundation_not_required["workflow_control_decision"]["foundation_required"] = False
    foundation_blocked = run_json(
        driver_command(
            implementation_root,
            "full-runtime-project",
            "task-full-foundation-mismatch",
            managed_route,
            foundation_not_required,
            raw_snapshot="{not-json",
        ),
        expected_returncode=3,
    )
    assert_true(
        foundation_blocked.get("reason")
        == "workflow-foundation-gate-inconsistent-with-status",
        "full-runtime must require the runtime foundation",
    )


def test_control_packet_toctou_is_rejected(
    fixture_root: Path,
    *,
    managed_route: dict[str, Any],
    contract_admission: dict[str, Any],
) -> None:
    module = checkpoint_driver_module()
    control_path = fixture_root / "route-packet-toctou.json"
    original = (
        json.dumps(managed_route, ensure_ascii=False).encode("utf-8")
        + (b" " * (128 * 1024))
    )

    def expect_rejected(label: str, mutation: Any) -> None:
        control_path.write_bytes(original)
        real_read = os.read
        mutation_performed = False

        def read_then_mutate(descriptor: int, size: int) -> bytes:
            nonlocal mutation_performed
            chunk = real_read(descriptor, size)
            if chunk and not mutation_performed:
                mutation_performed = True
                mutation()
            return chunk

        try:
            with mock.patch.object(module.os, "read", new=read_then_mutate):
                module._read_bounded_regular_file(
                    str(control_path),
                    "route packet",
                )
        except module.CheckpointDriverError as exc:
            assert_true(
                "changed or was replaced during secure read" in str(exc),
                f"{label} must fail with the secure-read TOCTOU reason",
            )
        else:
            raise AssertionError(f"{label} must fail closed")
        assert_true(mutation_performed, f"{label} mutation hook must execute")

    def append_during_read() -> None:
        with control_path.open("ab") as stream:
            stream.write(b" ")

    replacement_path = fixture_root / "route-packet-replacement.json"

    def replace_during_read() -> None:
        replacement_path.write_bytes(original + b" ")
        os.replace(replacement_path, control_path)

    expect_rejected("control packet modification during read", append_during_read)
    expect_rejected("control packet replacement during read", replace_during_read)

    ancestor_project = fixture_root / "ancestor-project"
    ancestor_project.mkdir()
    ancestor_admission = bind_checkpoint_admission(
        implementation_root=ancestor_project,
        project_slug="ancestor-project",
        task_id="task-admission-ancestor-swap",
        route=managed_route,
        admission=contract_admission,
        slice_id="slice-contract",
    )
    live_parent = fixture_root / "admission-live-parent"
    moved_parent = fixture_root / "admission-moved-parent"
    live_parent.mkdir()
    admission_path = live_parent / "admission.json"
    padded_admission = (
        json.dumps(ancestor_admission, ensure_ascii=False).encode("utf-8")
        + (b" " * (128 * 1024))
    )
    admission_path.write_bytes(padded_admission)
    real_read = os.read
    ancestor_swapped = False

    def read_then_swap_ancestor(descriptor: int, size: int) -> bytes:
        nonlocal ancestor_swapped
        chunk = real_read(descriptor, size)
        if chunk and not ancestor_swapped:
            ancestor_swapped = True
            os.rename(live_parent, moved_parent)
            live_parent.mkdir()
            (live_parent / "admission.json").write_bytes(padded_admission)
        return chunk

    try:
        with mock.patch.object(module.os, "read", new=read_then_swap_ancestor):
            module._read_bounded_regular_file(
                str(admission_path),
                "workflow admission",
            )
    except module.CheckpointDriverError as exc:
        assert_true(
            "parent changed or was replaced during secure read" in str(exc),
            "admission ancestor replacement must fail anchored revalidation",
        )
    else:
        raise AssertionError("admission ancestor replacement must fail closed")
    assert_true(
        ancestor_swapped,
        "admission ancestor replacement hook must execute",
    )


def test_special_files_fail_without_blocking(
    fixture_root: Path,
    *,
    managed_route: dict[str, Any],
    contract_admission: dict[str, Any],
) -> None:
    implementation_root = fixture_root / "special-file-project"
    implementation_root.mkdir()

    def control_file_command(path: Path, label: str) -> list[str]:
        return [
            sys.executable,
            str(CHECKPOINT_DRIVER),
            "--implementation-root",
            str(implementation_root),
            "--project-slug",
            "special-file-project",
            "--route-file",
            str(path),
            "--admission-json",
            json.dumps(contract_admission, ensure_ascii=False),
            "--event",
            "managed-checkpoint",
            "--task-id",
            f"task-{label}",
        ]

    def admission_file_command(path: Path, label: str) -> list[str]:
        return [
            sys.executable,
            str(CHECKPOINT_DRIVER),
            "--implementation-root",
            str(implementation_root),
            "--project-slug",
            "special-file-project",
            "--route-json",
            json.dumps(managed_route, ensure_ascii=False),
            "--admission-file",
            str(path),
            "--event",
            "managed-checkpoint",
            "--task-id",
            f"task-{label}",
        ]

    if hasattr(os, "mkfifo"):
        route_fifo = fixture_root / "route-packet.fifo"
        os.mkfifo(route_fifo)
        fifo_result = run_json(
            control_file_command(route_fifo, "route-fifo"),
            expected_returncode=2,
        )
        assert_true(
            fifo_result.get("status") == "error",
            "FIFO control packet must fail securely without blocking",
        )

    if hasattr(socket, "AF_UNIX"):
        with tempfile.TemporaryDirectory(prefix="wrs-socket-") as socket_tmp:
            route_socket_path = Path(socket_tmp).resolve() / "route.sock"
            route_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                route_socket.bind(str(route_socket_path))
                socket_result = run_json(
                    control_file_command(route_socket_path, "route-socket"),
                    expected_returncode=2,
                )
                assert_true(
                    socket_result.get("status") == "error",
                    "socket control packet must fail without blocking",
                )
            finally:
                route_socket.close()

    null_device = Path("/dev/null")
    if null_device.exists():
        device_result = run_json(
            control_file_command(null_device, "route-device"),
            expected_returncode=2,
        )
        assert_true(
            "regular file" in str(device_result.get("error")),
            "device control packet must fail regular-file validation without blocking",
        )

    regular_route_path = fixture_root / "regular-route-packet.json"
    write_json(regular_route_path, managed_route)
    final_symlink = fixture_root / "route-packet-final-symlink.json"
    try:
        final_symlink.symlink_to(regular_route_path)
    except (NotImplementedError, OSError):
        final_symlink = None
    if final_symlink is not None:
        final_symlink_result = run_json(
            control_file_command(final_symlink, "route-final-symlink"),
            expected_returncode=2,
        )
        assert_true(
            final_symlink_result.get("status") == "error",
            "final control packet symlink must fail O_NOFOLLOW validation",
        )

    real_parent = fixture_root / "real-control-parent"
    real_parent.mkdir()
    write_json(real_parent / "route.json", managed_route)
    symlink_parent = fixture_root / "symlink-control-parent"
    try:
        symlink_parent.symlink_to(real_parent, target_is_directory=True)
    except (NotImplementedError, OSError):
        symlink_parent = None
    if symlink_parent is not None:
        parent_symlink_result = run_json(
            control_file_command(
                symlink_parent / "route.json",
                "route-parent-symlink",
            ),
            expected_returncode=2,
        )
        assert_true(
            parent_symlink_result.get("status") == "error",
            "control packet parent symlink must fail anchored ancestry validation",
        )

    regular_admission = bind_checkpoint_admission(
        implementation_root=implementation_root,
        project_slug="special-file-project",
        task_id="task-admission-regular",
        route=managed_route,
        admission=contract_admission,
        slice_id="slice-contract",
    )
    regular_admission_path = fixture_root / "regular-admission.json"
    write_json(regular_admission_path, regular_admission)
    regular_admission_result = run_json(
        admission_file_command(regular_admission_path, "admission-regular"),
        expected_returncode=2,
    )
    assert_true(
        "requires --state-relative-path and --state-sha256" in str(
            regular_admission_result.get("error")
        ),
        "regular admission file must be read before required state arguments are checked",
    )

    if hasattr(os, "mkfifo"):
        admission_fifo = fixture_root / "admission-packet.fifo"
        os.mkfifo(admission_fifo)
        admission_fifo_result = run_json(
            admission_file_command(admission_fifo, "admission-fifo"),
            expected_returncode=2,
        )
        assert_true(
            admission_fifo_result.get("status") == "error",
            "FIFO admission file must fail securely without blocking",
        )

    if hasattr(socket, "AF_UNIX"):
        with tempfile.TemporaryDirectory(prefix="wrs-admission-socket-") as socket_tmp:
            admission_socket_path = Path(socket_tmp).resolve() / "admission.sock"
            admission_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                admission_socket.bind(str(admission_socket_path))
                admission_socket_result = run_json(
                    admission_file_command(
                        admission_socket_path,
                        "admission-socket",
                    ),
                    expected_returncode=2,
                )
                assert_true(
                    admission_socket_result.get("status") == "error",
                    "socket admission file must fail without blocking",
                )
            finally:
                admission_socket.close()

    if null_device.exists():
        admission_device_result = run_json(
            admission_file_command(null_device, "admission-device"),
            expected_returncode=2,
        )
        assert_true(
            "regular file" in str(admission_device_result.get("error")),
            "device admission file must fail regular-file validation",
        )

    admission_symlink = fixture_root / "admission-final-symlink.json"
    try:
        admission_symlink.symlink_to(regular_admission_path)
    except (NotImplementedError, OSError):
        admission_symlink = None
    if admission_symlink is not None:
        admission_symlink_result = run_json(
            admission_file_command(
                admission_symlink,
                "admission-final-symlink",
            ),
            expected_returncode=2,
        )
        assert_true(
            admission_symlink_result.get("status") == "error",
            "final admission symlink must fail O_NOFOLLOW validation",
        )

    real_admission_parent = fixture_root / "real-admission-parent"
    real_admission_parent.mkdir()
    write_json(real_admission_parent / "admission.json", regular_admission)
    symlink_admission_parent = fixture_root / "symlink-admission-parent"
    try:
        symlink_admission_parent.symlink_to(
            real_admission_parent,
            target_is_directory=True,
        )
    except (NotImplementedError, OSError):
        symlink_admission_parent = None
    if symlink_admission_parent is not None:
        admission_parent_result = run_json(
            admission_file_command(
                symlink_admission_parent / "admission.json",
                "admission-parent-symlink",
            ),
            expected_returncode=2,
        )
        assert_true(
            admission_parent_result.get("status") == "error",
            "admission parent symlink must fail anchored ancestry validation",
        )

    if hasattr(os, "mkfifo"):
        workflow_binding = binding("contract-required", suffix="state-fifo")
        state_relative_path = canonical_state_relative_path(workflow_binding)
        state_fifo = implementation_root / state_relative_path
        state_fifo.parent.mkdir(parents=True, exist_ok=True)
        os.mkfifo(state_fifo)
        state_fifo_result = run_json(
            driver_command(
                implementation_root,
                "special-file-project",
                "task-state-fifo",
                managed_route,
                contract_admission,
                workflow_binding=workflow_binding,
                state_relative_path=state_relative_path,
                state_sha256="0" * 64,
                snapshot=snapshot_candidate(
                    "task-state-fifo",
                    label="FIFO 工作流状态",
                ),
            ),
            expected_returncode=3,
        )
        assert_true(
            "regular file" in str(state_fifo_result.get("reason")),
            "FIFO workflow state must fail final-open validation without blocking",
        )
        assert_true(
            not (implementation_root / "codex_context").exists(),
            "special-file failures must not create context directories",
        )


def main() -> int:
    try:
        test_checkpoint_driver_help_semantics()
        with tempfile.TemporaryDirectory(prefix="wizard-runtime-persistence-") as tmp:
            fixture_root = Path(tmp).resolve()
            direct_route = route_packet("分析这个仓库的架构问题")
            managed_route = route_packet("多阶段迁移长任务，需要拆分执行")
            assert_true(
                direct_route.get("execution_mode") == "direct-execution",
                "route engine must produce a direct V9 packet",
            )
            assert_true(
                managed_route.get("execution_mode") == "managed-workflow",
                "route engine must produce a managed V9 packet",
            )

            control_admission = admission_packet(
                fixture_root,
                label="control",
                mode="control-only",
            )
            contract_admission = admission_packet(
                fixture_root,
                label="contract",
                mode="contract-required",
            )
            full_admission = admission_packet(
                fixture_root,
                label="full",
                mode="full-runtime",
            )
            blocked_admission = admission_packet(
                fixture_root,
                label="blocked",
                mode="blocked",
            )

            test_no_op_routes_create_zero_directories(
                fixture_root,
                direct_route=direct_route,
                managed_route=managed_route,
                contract_admission=contract_admission,
                control_admission=control_admission,
                blocked_admission=blocked_admission,
            )
            test_managed_checkpoint_create_update_and_stale_cas(
                fixture_root,
                managed_route=managed_route,
                contract_admission=contract_admission,
            )
            test_managed_snapshot_requires_internal_receipt(fixture_root)
            test_legacy_v3_snapshot_is_cas_upgraded_to_bound_v4(
                fixture_root,
                managed_route=managed_route,
                contract_admission=contract_admission,
            )
            test_checkpoint_binding_replay_and_receipt_isolation(
                fixture_root,
                managed_route=managed_route,
                contract_admission=contract_admission,
            )
            test_full_runtime_and_nested_gate(
                fixture_root,
                managed_route=managed_route,
                full_admission=full_admission,
                contract_admission=contract_admission,
            )
            test_control_packet_toctou_is_rejected(
                fixture_root,
                managed_route=managed_route,
                contract_admission=contract_admission,
            )
            test_special_files_fail_without_blocking(
                fixture_root,
                managed_route=managed_route,
                contract_admission=contract_admission,
            )
    except AssertionError as exc:
        print("FAIL wizard-runtime-persistence-selftest")
        print(f"- {exc}")
        return 1
    print("PASS wizard-runtime-persistence-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
