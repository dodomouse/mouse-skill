#!/usr/bin/env python3
"""Tests for the project-local single-snapshot task context engine."""

from __future__ import annotations

import copy
import importlib.util
import errno
import hashlib
import json
import os
import time
import pickle
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
TOOL = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-task-context"
    / "scripts"
    / "project_context_snapshot.py"
)
SPEC = importlib.util.spec_from_file_location("project_context_snapshot", TOOL)
assert SPEC is not None and SPEC.loader is not None
snapshot_tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(snapshot_tool)
WORKFLOW_ORCHESTRATOR = (
    ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_orchestrator.py"
)
WORKFLOW_SPEC = importlib.util.spec_from_file_location(
    "project_context_real_workflow_orchestrator", WORKFLOW_ORCHESTRATOR
)
assert WORKFLOW_SPEC is not None and WORKFLOW_SPEC.loader is not None
workflow_orchestrator = importlib.util.module_from_spec(WORKFLOW_SPEC)
sys.modules[WORKFLOW_SPEC.name] = workflow_orchestrator
WORKFLOW_SPEC.loader.exec_module(workflow_orchestrator)
CHECKPOINT_DRIVER = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-task-context"
    / "scripts"
    / "wizard_context_checkpoint.py"
)
PROJECT_SLUG = "project"
MANAGED_BASE_REQUIRED_BOUNDARIES = {
    "allowed_files",
    "allowed_reads",
    "allowed_writes",
    "done_when",
    "evidence_required",
    "max_change_budget",
    "no_touch",
    "policy_decision",
    "primary_goal",
    "primary_output",
    "admission_id",
    "stop_when",
    "verification_command",
}


def make_directory_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        completed = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            raise OSError(
                f"cannot create Windows junction for test: {completed.stderr.strip()}"
            )
        return
    link.symlink_to(target, target_is_directory=True)


def legacy_minimal_snapshot(label: str, *, status: str = "in_progress") -> dict[str, object]:
    return {
        "goal": f"实现 {label}",
        "status": status,
        "phase": "implementation",
        "route": "small-task",
        "scope": {
            "allowed_root": ".",
            "allowed_files": ["src/example.py", "test/test_example.py"],
        },
        "done_conditions": ["实现完成", "相关测试通过"],
        "progress": {
            "completed_steps": ["调查现状", "确认路径边界"],
            "current_step": "实现原子快照",
            "pending_steps": ["运行验证", "影响检查"],
        },
        "decisions": ["只使用工程内 codex_context", "每任务只保留 current-context.md"],
        "assumptions": ["implementation_root 已明确"],
        "authorization": {
            "writes": "current-repository-only",
            "commit": False,
            "push": False,
        },
        "workspace_state": {
            "branch": "main",
            "dirty": True,
        },
        "changed_files": ["src/example.py"],
        "validation": {"commands": ["python3 -m unittest"], "status": "pending"},
        "blockers": [],
        "risks": ["尚未运行完整验证"],
        "next_actions": ["完成测试"],
        "collaboration": {"active_assignments": [], "completed_assignments": []},
        "evidence_links": ["codex_artifact/logs/test.log"],
    }


def complete_recovery_snapshot(label: str, *, status: str = "in_progress") -> dict[str, object]:
    completion_decision = "completed" if status in {"completed", "closed", "cancelled"} else "not_ready"
    validation_status = "pass" if status in {"completed", "closed"} else "pending"
    return {
        "goal": f"实现 {label}",
        "status": status,
        "phase": "implementation",
        "route": "managed-workflow",
        "scope": {
            "allowed_root": ".",
            "allowed_files": ["src/example.py", "test/test_example.py"],
            "forbidden_files": [],
            "original_request": f"实现并验证 {label}",
            "deliverables": ["实现代码", "回归测试"],
            "acceptance_criteria": ["相关验证通过", "恢复信息完整"],
            "out_of_scope": ["commit", "push"],
        },
        "done_conditions": [
            {"summary": "实现完成", "status": "pending"},
            {"summary": "相关测试通过", "status": "pending"},
        ],
        "progress": {
            "completed_steps": ["调查现状", "确认路径边界"],
            "current_step": "实现原子快照",
            "pending_steps": ["运行验证", "影响检查"],
            "recent_success": "已确认工程边界",
            "recent_incomplete": "完整验证尚未运行",
        },
        "decisions": [
            {
                "summary": "只使用工程内 codex_context",
                "reason": "跨账号恢复不能依赖用户私有目录",
                "status": "accepted",
            },
            {
                "summary": "每任务只保留 current-context.md",
                "reason": "避免旧上下文与当前状态冲突",
                "status": "accepted",
            },
        ],
        "assumptions": [
            {
                "summary": "implementation_root 已明确",
                "validation": "由调用方提供绝对路径并由 engine 校验",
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
            "status_summary": "src/example.py modified for this task",
            "unrelated_dirty_changes": [],
            "generated_unreviewed": [],
            "rollback_notes": "revert only the task-owned changed file",
        },
        "changed_files": [
            {
                "path": "src/example.py",
                "summary": "实现任务行为",
                "ownership": "task-owned",
                "rollback_hint": "restore this file from the pre-task revision",
            }
        ],
        "validation": {
            "commands": ["python3 -m unittest"],
            "status": validation_status,
            "results": [
                {
                    "command": "python3 -m unittest",
                    "status": validation_status,
                    "exit_code": 0 if validation_status == "pass" else -1,
                    "summary": "验证通过" if validation_status == "pass" else "尚未运行",
                }
            ],
            "acceptance_matrix": [
                {
                    "criterion": "相关验证通过",
                    "status": validation_status,
                    "summary": "等待验证" if validation_status == "pending" else "已通过",
                }
            ],
            "completion_decision": completion_decision,
            "pending": [] if validation_status == "pass" else ["python3 -m unittest"],
        },
        "blockers": [],
        "risks": [
            {
                "summary": "尚未运行完整验证",
                "mitigation": "完成定向与全量验证",
                "status": "open",
            }
        ],
        "next_actions": (
            []
            if status in {"completed", "closed", "cancelled"}
            else [{"summary": "完成测试", "owner": "main-agent", "status": "pending"}]
        ),
        "collaboration": {
            "active_assignments": [],
            "completed_assignments": [],
            "failed_assignments": [],
            "coordination": "single-agent",
            "effective_agents": 1,
        },
        "evidence_links": [
            {
                "path": "codex_artifact/logs/test.log",
                "sha256": "0" * 64,
                "source_command": "python3 -m unittest",
                "conclusion": "pending" if validation_status == "pending" else "pass",
            }
        ],
    }


def detailed_snapshot(label: str, *, status: str = "in_progress") -> dict[str, object]:
    return complete_recovery_snapshot(label, status=status)


def checkpoint_digest(domain_suffix: str, value: object) -> str:
    domain = f"wuyong-checkpoint-admission/v1:{domain_suffix}"
    payload = (
        domain.encode("utf-8")
        + b"\0"
        + json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    )
    return hashlib.sha256(payload).hexdigest()


def managed_workflow_binding(
    *,
    state_relative_path: str = (
        "codex_artifact/aiskill-runtime/runs/run-managed-123456/"
        "workflows/wf-managed-123456/workflow-state.json"
    ),
    state_sha256: str = "1" * 64,
) -> dict[str, str]:
    return {
        "workflow_id": "wf-managed-123456",
        "run_id": "run-managed-123456",
        "slice_id": "slice-managed-123456",
        "workflow_control_status": "contract-required",
        "state_relative_path": state_relative_path,
        "state_sha256": state_sha256,
        "checkpoint_event": "checkpoint",
        "completion_authority": "Verification Gate",
    }


def managed_workflow_state_bytes(
    *,
    workflow_id: str = "wf-managed-123456",
    run_id: str = "run-managed-123456",
    slice_id: str = "slice-managed-123456",
    status: str = "running",
    completion_decision: str = "unverified",
    extra: dict[str, object] | None = None,
) -> bytes:
    state: dict[str, object] = {
        "workflow_id": workflow_id,
        "run_id": run_id,
        "slice_id": slice_id,
        "status": status,
        "completion_decision": completion_decision,
    }
    if extra:
        state.update(extra)
    return (json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def managed_route_packet(*, can_write_by_default: bool = False) -> dict[str, object]:
    return {
        "status": "ok",
        "primary_route_id": "managed-workflow",
        "execution_mode": "managed-workflow",
        "workflow_control_required": True,
        "task_persistence_required": True,
        "runtime_artifacts": "project-local-on-admission",
        "policy_decision": {
            "decision": "allow",
            "authorization_source": "explicit-user-engineering-request",
            "scope": "current-repository-only",
        },
        "can_write_by_default": can_write_by_default,
        "required_route_skills": ["wuyong-workflow-runtime"],
    }


def managed_admission_packet(
    workflow_control_status: str = "contract-required",
    *,
    behavior_write: bool = False,
    route: dict[str, object] | None = None,
    project_slug: str = PROJECT_SLUG,
    task_id: str = "authorized",
    implementation_root_sha256: str = "0" * 64,
    slice_id: str = "slice-managed-123456",
) -> dict[str, object]:
    effective_route = route or managed_route_packet(
        can_write_by_default=behavior_write
    )
    boundaries = set(MANAGED_BASE_REQUIRED_BOUNDARIES)
    if behavior_write:
        boundaries.add("test_oracle_contract")
    decision = {
        "status": workflow_control_status,
        "reason": "test managed workflow admission",
        "boundary_status": "satisfied",
        "required_boundaries": sorted(boundaries),
        "missing_boundaries": [],
        "materialized_work_unit_count": 2,
        "compile_required": True,
        "foundation_required": workflow_control_status == "full-runtime",
        "artifact_persistence_required": True,
        "workflow_control_execution_ready": True,
        "serial_critical_section": False,
        "workflow_admission_version": "v2",
    }
    checkpoint_core = {
        "schema_version": "wuyong-checkpoint-admission/v1",
        "project_slug": project_slug,
        "implementation_root_sha256": implementation_root_sha256,
        "task_id": task_id,
        "route_id": effective_route["primary_route_id"],
        "route_sha256": checkpoint_digest("route", effective_route),
        "slice_id": slice_id,
        "slice_contract_sha256": checkpoint_digest(
            "slice-contract", {"slice_id": slice_id}
        ),
        "intent_sha256": checkpoint_digest("intent", {"task_id": task_id}),
        "decision_sha256": checkpoint_digest("decision", decision),
    }
    checkpoint_admission = {
        **checkpoint_core,
        "binding_sha256": checkpoint_digest("binding", checkpoint_core),
    }
    return {
        "status": "workflow_control_decided",
        "executes_workflow": False,
        "spawns_agents": False,
        "writes_artifacts": False,
        "workflow_control_decision": decision,
        "checkpoint_admission": checkpoint_admission,
    }


def managed_authorization(
    workflow_control_status: str = "contract-required",
    *,
    project_slug: str = PROJECT_SLUG,
    task_id: str = "authorized",
    implementation_root_sha256: str = "0" * 64,
    binding: dict[str, object] | None = None,
    route: dict[str, object] | None = None,
    behavior_write: bool = False,
) -> object:
    effective_route = route or managed_route_packet(
        can_write_by_default=behavior_write
    )
    effective_binding = binding or managed_workflow_binding()
    slice_id = str(effective_binding.get("slice_id", "slice-managed-123456"))
    admission = managed_admission_packet(
        workflow_control_status,
        behavior_write=behavior_write,
        route=effective_route,
        project_slug=project_slug,
        task_id=task_id,
        implementation_root_sha256=implementation_root_sha256,
        slice_id=slice_id,
    )
    checkpoint_admission = admission["checkpoint_admission"]
    workflow_binding = {
        "binding_schema_version": "wuyong-workflow-checkpoint-binding/v1",
        "workflow_id": effective_binding.get("workflow_id"),
        "run_id": effective_binding.get("run_id"),
        "slice_id": effective_binding.get("slice_id"),
        "workflow_control_status": workflow_control_status,
        "checkpoint_admission_sha256": checkpoint_admission["binding_sha256"],
    }
    return snapshot_tool.bind_managed_checkpoint(
        effective_route,
        admission,
        project_slug=project_slug,
        task_id=task_id,
        workflow_binding=workflow_binding,
        state_sha256=str(effective_binding.get("state_sha256", "")),
        implementation_root_sha256=implementation_root_sha256,
    )


def authorize_test_packet(
    route: dict[str, object],
    admission: dict[str, object],
    *,
    project_slug: str = PROJECT_SLUG,
    task_id: str = "authorized",
    implementation_root_sha256: str = "0" * 64,
    state_sha256: str = "1" * 64,
) -> object:
    checkpoint = admission.get("checkpoint_admission")
    decision = admission.get("workflow_control_decision")
    if not isinstance(checkpoint, dict) or not isinstance(decision, dict):
        checkpoint = {}
        decision = {}
    workflow_binding = {
        "binding_schema_version": "wuyong-workflow-checkpoint-binding/v1",
        "workflow_id": "wf-managed-123456",
        "run_id": "run-managed-123456",
        "slice_id": checkpoint.get("slice_id", "slice-managed-123456"),
        "workflow_control_status": decision.get("status", "contract-required"),
        "checkpoint_admission_sha256": checkpoint.get("binding_sha256", "0" * 64),
    }
    return snapshot_tool.bind_managed_checkpoint(
        route,
        admission,
        project_slug=project_slug,
        task_id=task_id,
        workflow_binding=workflow_binding,
        state_sha256=state_sha256,
        implementation_root_sha256=implementation_root_sha256,
    )


def prepare_managed_snapshot(
    project: Path,
    task_id: str,
    snapshot: dict[str, object],
    *,
    route_id: str = "managed-workflow",
) -> object:
    binding = snapshot.get("managed_workflow")
    workflow_control_status = "contract-required"
    if isinstance(binding, dict):
        candidate_status = binding.get("workflow_control_status")
        if candidate_status in {"contract-required", "full-runtime"}:
            workflow_control_status = str(candidate_status)
    else:
        terminal = snapshot.get("status") == "completed" or snapshot.get("status") == "closed"
        safe_suffix = "".join(
            character if character.isalnum() or character in "._-" else "-"
            for character in task_id
        )[:64]
        workflow_id = f"wf-{safe_suffix}"
        run_id = f"run-{safe_suffix}"
        slice_id = f"slice-{safe_suffix}"
        state_bytes = managed_workflow_state_bytes(
            workflow_id=workflow_id,
            run_id=run_id,
            slice_id=slice_id,
            status="closed_done" if terminal else "running",
            completion_decision="done" if terminal else "unverified",
        )
        state_relative_path = (
            f"codex_artifact/aiskill-runtime/runs/{run_id}/"
            f"workflows/{workflow_id}/workflow-state.json"
        )
        binding = {
            "workflow_id": workflow_id,
            "run_id": run_id,
            "slice_id": slice_id,
            "workflow_control_status": workflow_control_status,
            "state_relative_path": state_relative_path,
            "state_sha256": hashlib.sha256(state_bytes).hexdigest(),
            "checkpoint_event": "checkpoint",
            "completion_authority": "Verification Gate",
        }
        state_path = project / binding["state_relative_path"]
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_bytes(state_bytes)
        snapshot["managed_workflow"] = binding
    if not isinstance(binding, dict):
        raise AssertionError("test managed workflow binding must be an object")
    root_sha256 = checkpoint_digest("implementation-root", str(project.resolve(strict=True)))
    route = managed_route_packet()
    route["primary_route_id"] = route_id
    admission = managed_admission_packet(
        workflow_control_status,
        route=route,
        project_slug=PROJECT_SLUG,
        task_id=task_id,
        implementation_root_sha256=root_sha256,
        slice_id=str(binding.get("slice_id", "")),
    )
    checkpoint = admission["checkpoint_admission"]
    binding.setdefault(
        "binding_schema_version",
        "wuyong-workflow-checkpoint-binding/v1",
    )
    binding.setdefault("checkpoint_admission_sha256", checkpoint["binding_sha256"])
    binding.setdefault("route_id", route["primary_route_id"])
    binding.setdefault("route_sha256", checkpoint["route_sha256"])
    binding.setdefault("implementation_root_sha256", root_sha256)
    workflow_binding = {
        "binding_schema_version": binding.get("binding_schema_version"),
        "workflow_id": binding.get("workflow_id"),
        "run_id": binding.get("run_id"),
        "slice_id": binding.get("slice_id"),
        "workflow_control_status": binding.get("workflow_control_status"),
        "checkpoint_admission_sha256": binding.get("checkpoint_admission_sha256"),
    }
    return snapshot_tool.bind_managed_checkpoint(
        route,
        admission,
        project_slug=PROJECT_SLUG,
        task_id=task_id,
        workflow_binding=workflow_binding,
        state_sha256=str(binding.get("state_sha256", "")),
        implementation_root_sha256=root_sha256,
    )


def create_snapshot(project: Path, task_id: str, snapshot: dict[str, object]) -> dict[str, object]:
    project = snapshot_tool.resolve_implementation_root(project)
    snapshot_tool.validate_task_id(task_id)
    authorization = prepare_managed_snapshot(project, task_id, snapshot)
    return snapshot_tool.save_snapshot(
        project,
        PROJECT_SLUG,
        task_id,
        snapshot,
        authorization=authorization,
        create=True,
    )


def create_leased_snapshot(
    project: Path,
    task_id: str,
    label: str,
    *,
    workflow_id: str,
    run_id: str,
    expires_at: datetime,
    holder_identity: str | None = None,
) -> dict[str, object]:
    project = snapshot_tool.resolve_implementation_root(project)
    snapshot = detailed_snapshot(label)
    state_relative_path = (
        f"codex_artifact/aiskill-runtime/runs/{run_id}/"
        f"workflows/{workflow_id}/workflow-state.json"
    )
    acquired = min(
        datetime.now(timezone.utc) - timedelta(minutes=1),
        expires_at.astimezone(timezone.utc) - timedelta(minutes=1),
    )
    lease = {
        "lease_id": hashlib.sha256(f"{workflow_id}:{run_id}".encode()).hexdigest(),
        "holder_identity": holder_identity or run_id,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "implementation_root": str(project),
        "status": "active",
        "acquired_at": acquired.isoformat().replace("+00:00", "Z"),
        "updated_at": acquired.isoformat().replace("+00:00", "Z"),
        "expires_at": expires_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    state_bytes = managed_workflow_state_bytes(
        workflow_id=workflow_id,
        run_id=run_id,
        slice_id=f"slice-{task_id}",
        extra={"lease": lease},
    )
    state_path = project / state_relative_path
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_bytes(state_bytes)
    snapshot["managed_workflow"] = {
        "workflow_id": workflow_id,
        "run_id": run_id,
        "slice_id": f"slice-{task_id}",
        "workflow_control_status": "contract-required",
        "state_relative_path": state_relative_path,
        "state_sha256": hashlib.sha256(state_bytes).hexdigest(),
        "checkpoint_event": "checkpoint",
        "completion_authority": "Verification Gate",
    }
    authorization = prepare_managed_snapshot(project, task_id, snapshot)
    return snapshot_tool.save_snapshot(
        project,
        PROJECT_SLUG,
        task_id,
        snapshot,
        authorization=authorization,
        create=True,
    )


def update_snapshot(
    project: Path,
    task_id: str,
    snapshot: dict[str, object],
    previous: dict[str, object] | None = None,
) -> dict[str, object]:
    project = snapshot_tool.resolve_implementation_root(project)
    current = previous or snapshot_tool.resume_snapshot(project, PROJECT_SLUG, task_id)
    authorization = prepare_managed_snapshot(project, task_id, snapshot)
    return snapshot_tool.save_snapshot(
        project,
        PROJECT_SLUG,
        task_id,
        snapshot,
        authorization=authorization,
        expected_revision=current["revision"],
        expected_digest=current["digest"],
    )


class ProjectContextSnapshotTests(unittest.TestCase):
    def make_project(self, base: Path) -> Path:
        project = base / "workspace" / "project"
        project.mkdir(parents=True)
        return project

    def test_real_canonical_workflow_runtime_checkpoints_and_resumes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-real-runtime-") as tmp:
            project = self.make_project(Path(tmp)).resolve()
            task_id = "real-runtime-task"
            workflow_id = "wf-real-runtime"
            run_id = "run-real-runtime"
            slice_id = "admission-real-runtime"
            work_unit_id = "unit-real-runtime"
            contract = {
                "workflow_id": workflow_id,
                "source_run_id": run_id,
                "admission_id": slice_id,
                "primary_goal": "prove canonical Workflow and Task Context integration",
                "primary_output": "resumable canonical snapshot",
                "allowed_reads": ["src/example.py"],
                "allowed_writes": ["src/example.py"],
                "allowed_files": ["src/example.py"],
                "no_touch": [".git"],
                "auto_commit_policy": "forbidden",
                "auto_push_policy": "forbidden",
                "work_units": [
                    {
                        "work_unit_id": work_unit_id,
                        "depends_on": [],
                        "allowed_paths": ["src/example.py"],
                        "acceptance": ["canonical resume succeeds"],
                        "verification": ["Task Context selftest passes"],
                        "ownership": "host-agent",
                        "budget": {"max_files": 1},
                        "resource_class": "default",
                    }
                ],
                "snapshot_binding": {
                    "slice_id": slice_id,
                    "work_unit_id": work_unit_id,
                },
            }
            contract_path = project / "workflow-contract.json"
            contract_path.write_text(json.dumps(contract), encoding="utf-8")
            runtime_root = project / "codex_artifact" / "aiskill-runtime"
            initialized = workflow_orchestrator.initialize_runtime(
                contract_path, project, runtime_root
            )
            self.assertEqual(initialized["status"], "runtime_initialized")
            state_path = Path(initialized["workflow_state"])
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertNotIn("slice_id", state)
            self.assertEqual(state["admission_id"], slice_id)
            self.assertEqual(state["snapshot_binding"]["work_unit_id"], work_unit_id)
            state_sha256 = hashlib.sha256(state_path.read_bytes()).hexdigest()
            state_relative_path = state_path.relative_to(project).as_posix()

            route = managed_route_packet()
            root_sha256 = checkpoint_digest("implementation-root", str(project))
            admission = managed_admission_packet(
                "contract-required",
                route=route,
                project_slug=PROJECT_SLUG,
                task_id=task_id,
                implementation_root_sha256=root_sha256,
                slice_id=slice_id,
            )
            decision = admission["workflow_control_decision"]
            decision["required_boundaries"] = sorted(
                "slice_id" if item == "admission_id" else item
                for item in decision["required_boundaries"]
            )
            checkpoint_admission = admission["checkpoint_admission"]
            checkpoint_admission["decision_sha256"] = checkpoint_digest(
                "decision", decision
            )
            checkpoint_core = {
                field: value
                for field, value in checkpoint_admission.items()
                if field != "binding_sha256"
            }
            checkpoint_admission["binding_sha256"] = checkpoint_digest(
                "binding", checkpoint_core
            )
            command = [
                sys.executable,
                str(CHECKPOINT_DRIVER),
                "--implementation-root", str(project),
                "--project-slug", PROJECT_SLUG,
                "--route-json", json.dumps(route),
                "--admission-json", json.dumps(admission),
                "--event", "checkpoint",
                "--task-id", task_id,
                "--state-relative-path", state_relative_path,
                "--state-sha256", state_sha256,
                "--snapshot-json", json.dumps(detailed_snapshot("real runtime")),
            ]
            checkpoint = subprocess.run(
                command,
                cwd=str(project),
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(checkpoint.returncode, 0, checkpoint.stderr)
            checkpoint_result = json.loads(checkpoint.stdout)
            self.assertEqual(checkpoint_result["status"], "saved")
            self.assertTrue(checkpoint_result["write_performed"])
            self.assertNotIn("needs_user_decision", checkpoint.stdout)
            self.assertNotIn("requires_confirmation", checkpoint.stdout)

            snapshot_path = Path(checkpoint_result["path"])
            first_snapshot_bytes = snapshot_path.read_bytes()
            advanced = workflow_orchestrator.prepare_worker_dispatch(
                state_path,
                expected_revision=0,
            )
            self.assertEqual(advanced["status"], "dispatch_ready")
            advanced_state_sha256 = hashlib.sha256(state_path.read_bytes()).hexdigest()
            self.assertNotEqual(advanced_state_sha256, state_sha256)

            def update_command(
                *,
                current_state_sha256: str = advanced_state_sha256,
                expected_revision: int = checkpoint_result["revision"],
                expected_digest: str = checkpoint_result["digest"],
            ) -> list[str]:
                return [
                    sys.executable,
                    str(CHECKPOINT_DRIVER),
                    "--implementation-root", str(project),
                    "--project-slug", PROJECT_SLUG,
                    "--route-json", json.dumps(route),
                    "--admission-json", json.dumps(admission),
                    "--event", "checkpoint",
                    "--task-id", task_id,
                    "--state-relative-path", state_relative_path,
                    "--state-sha256", current_state_sha256,
                    "--snapshot-json", json.dumps(detailed_snapshot("real runtime advanced")),
                    "--expected-revision", str(expected_revision),
                    "--expected-digest", expected_digest,
                ]

            wrong_current_state = subprocess.run(
                update_command(current_state_sha256="0" * 64),
                cwd=str(project),
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(wrong_current_state.returncode, 3)
            self.assertEqual(snapshot_path.read_bytes(), first_snapshot_bytes)

            wrong_cas = subprocess.run(
                update_command(expected_revision=checkpoint_result["revision"] + 1),
                cwd=str(project),
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(wrong_cas.returncode, 2)
            self.assertIn("CAS conflict", wrong_cas.stderr)
            self.assertEqual(snapshot_path.read_bytes(), first_snapshot_bytes)

            updated = subprocess.run(
                update_command(),
                cwd=str(project),
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(updated.returncode, 0, updated.stderr)
            updated_result = json.loads(updated.stdout)
            self.assertEqual(updated_result["revision"], 2)
            self.assertEqual(updated_result["checkpoint_mode"], "cas-update")

            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG, task_id)
            self.assertEqual(resumed["status"], "ready")
            self.assertEqual(resumed["revision"], 2)
            self.assertEqual(
                resumed["snapshot"]["managed_workflow"]["state_sha256"],
                advanced_state_sha256,
            )
            self.assertEqual(resumed["snapshot"]["managed_workflow"]["workflow_id"], workflow_id)
            self.assertEqual(resumed["snapshot"]["managed_workflow"]["run_id"], run_id)
            self.assertEqual(resumed["snapshot"]["managed_workflow"]["slice_id"], slice_id)
            self.assertTrue(resumed["lease"]["active"])

    def test_save_uses_atomic_replace_and_retains_one_snapshot(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-atomic-") as tmp:
            project = self.make_project(Path(tmp))
            real_replace = snapshot_tool._replace_child
            replacements: list[tuple[Path, Path]] = []

            def recording_replace(parent: object, source: str, target: str) -> None:
                replacements.append((Path(source), Path(target)))
                real_replace(parent, source, target)

            with mock.patch.object(snapshot_tool, "_replace_child", side_effect=recording_replace):
                result = create_snapshot(project, "123456", detailed_snapshot("任务"))

            self.assertEqual(result["status"], "saved")
            self.assertEqual(result["revision"], 1)
            self.assertEqual(result["retained_snapshot_count"], 1)
            self.assertFalse(result["replaced_previous"])
            self.assertEqual(len(replacements), 1)
            self.assertEqual(replacements[0][1].name, "current-context.md")
            self.assertNotEqual(replacements[0][0], replacements[0][1])
            self.assertFalse(replacements[0][0].exists())
            snapshot_dir = (
                project
                / "codex_context"
                / PROJECT_SLUG
                / "tasks"
                / "123456"
                / "snapshot"
            )
            self.assertEqual([path.name for path in snapshot_dir.iterdir()], ["current-context.md"])
            self.assertTrue(
                snapshot_tool.validate_snapshots(project, PROJECT_SLUG, "123456")["valid"]
            )

    def test_snapshot_subdirectory_coexists_with_v9_task_skeleton(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-v9-layout-") as tmp:
            project = self.make_project(Path(tmp))
            task_dir = (
                project / "codex_context" / PROJECT_SLUG / "tasks" / "task-123456"
            )
            (task_dir / "runs").mkdir(parents=True)
            (task_dir / "task-kb").mkdir()
            task_card = task_dir / "00-task-card.md"
            task_card.write_text("# Task Card\n", encoding="utf-8")

            saved = create_snapshot(
                project,
                "task-123456",
                detailed_snapshot("V9 task skeleton"),
            )

            self.assertEqual(
                Path(saved["path"]),
                task_dir.resolve() / "snapshot" / "current-context.md",
            )
            self.assertEqual(task_card.read_text(encoding="utf-8"), "# Task Card\n")
            self.assertTrue((task_dir / "runs").is_dir())
            self.assertTrue((task_dir / "task-kb").is_dir())
            listing = snapshot_tool.list_snapshots(project, PROJECT_SLUG)
            self.assertEqual([item["task_id"] for item in listing["tasks"]], ["task-123456"])
            self.assertEqual(listing["invalid_entries"], [])

    def test_new_save_removes_old_content_without_backup_or_history(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-replace-") as tmp:
            project = self.make_project(Path(tmp))
            first = detailed_snapshot("OLD_UNIQUE_MARKER")
            second = detailed_snapshot("NEW_UNIQUE_MARKER")
            first_result = create_snapshot(project, "task-123456", first)
            result = update_snapshot(project, "task-123456", second, first_result)

            path = Path(result["path"])
            content = path.read_text(encoding="utf-8")
            self.assertTrue(result["replaced_previous"])
            self.assertEqual(result["revision"], 2)
            self.assertNotIn("OLD_UNIQUE_MARKER", content)
            self.assertIn("NEW_UNIQUE_MARKER", content)
            self.assertEqual([item.name for item in path.parent.iterdir()], ["current-context.md"])
            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "task-123456")
            self.assertEqual(resumed["revision"], 2)
            self.assertEqual(resumed["snapshot"], {**second, "task_id": "task-123456"})

    def test_failed_replace_preserves_previous_snapshot_and_cleans_temp(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-failure-") as tmp:
            project = self.make_project(Path(tmp))
            saved = create_snapshot(project, "123456", detailed_snapshot("OLD"))
            path = Path(saved["path"])
            original = path.read_bytes()

            with mock.patch.object(
                snapshot_tool,
                "_replace_child",
                side_effect=OSError("injected"),
            ):
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "previous snapshot was retained"):
                    update_snapshot(project, "123456", detailed_snapshot("NEW"), saved)

            self.assertEqual(path.read_bytes(), original)
            self.assertEqual([item.name for item in path.parent.iterdir()], ["current-context.md"])
            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "123456")
            self.assertEqual(resumed["snapshot"]["goal"], "实现 OLD")
            self.assertEqual(resumed["revision"], 1)
            recovered = update_snapshot(project, "123456", detailed_snapshot("RECOVERED"), saved)
            self.assertEqual(recovered["revision"], 2)

    @unittest.skipUnless(os.name == "nt", "Windows handle backend regression")
    def test_windows_snapshot_directory_is_rejected_as_a_special_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-windows-special-") as tmp:
            project = self.make_project(Path(tmp))
            saved = create_snapshot(project, "windows-special", detailed_snapshot("regular"))
            snapshot_path = Path(saved["path"])
            snapshot_path.unlink()
            snapshot_path.mkdir()

            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "regular file|securely open"):
                snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "windows-special")

    @unittest.skipUnless(os.name == "nt", "Windows named-mutex regression")
    def test_windows_concurrent_cas_update_commits_exactly_one_snapshot(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-windows-cas-") as tmp:
            project = self.make_project(Path(tmp))
            first = create_snapshot(project, "windows-cas", detailed_snapshot("first"))
            candidates = [detailed_snapshot("candidate-a"), detailed_snapshot("candidate-b")]
            authorizations = [
                prepare_managed_snapshot(project, "windows-cas", candidate)
                for candidate in candidates
            ]

            def attempt(index: int) -> dict[str, object] | str:
                try:
                    return snapshot_tool.save_snapshot(
                        project,
                        PROJECT_SLUG,
                        "windows-cas",
                        candidates[index],
                        authorization=authorizations[index],
                        expected_revision=first["revision"],
                        expected_digest=first["digest"],
                    )
                except snapshot_tool.SnapshotError as exc:
                    return str(exc)

            with ThreadPoolExecutor(max_workers=2) as executor:
                outcomes = list(executor.map(attempt, (0, 1)))

            committed = [item for item in outcomes if isinstance(item, dict)]
            conflicts = [item for item in outcomes if isinstance(item, str)]
            self.assertEqual(len(committed), 1)
            self.assertEqual(len(conflicts), 1)
            self.assertRegex(conflicts[0], "CAS conflict|changed")
            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "windows-cas")
            self.assertEqual(resumed["revision"], 2)
            self.assertIn(resumed["snapshot"]["goal"], {
                candidates[0]["goal"],
                candidates[1]["goal"],
            })
            self.assertEqual(
                [item.name for item in Path(resumed["path"]).parent.iterdir()],
                ["current-context.md"],
            )

    @unittest.skipUnless(os.name == "nt", "Windows handle backend regression")
    def test_windows_verified_parent_ignores_cached_path_for_list_and_replace(self) -> None:
        backend = snapshot_tool.windows_storage
        with tempfile.TemporaryDirectory(prefix="project-context-windows-anchor-") as tmp:
            base = Path(tmp)
            anchored = base / "anchored"
            external = base / "external"
            anchored.mkdir()
            external.mkdir()
            (external / "external-marker").write_bytes(b"external")
            handle, _ = backend.open_root(anchored, create_files=True)
            try:
                descriptor = backend.create_regular_temp(handle, ".snapshot.tmp")
                try:
                    os.write(descriptor, b"anchored")
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)

                handle.path = external
                self.assertEqual(backend.list_directory(handle), [".snapshot.tmp"])
                backend.replace_child(handle, ".snapshot.tmp", "current-context.md")
            finally:
                backend.close_directory(handle)

            self.assertEqual((anchored / "current-context.md").read_bytes(), b"anchored")
            self.assertEqual(
                [item.name for item in external.iterdir()],
                ["external-marker"],
            )

    @unittest.skipUnless(os.name == "nt", "Windows least-privilege regression")
    def test_windows_read_only_directory_access_excludes_mutation_rights(self) -> None:
        backend = snapshot_tool.windows_storage
        mutation = (
            backend.FILE_ADD_FILE
            | backend.FILE_ADD_SUBDIRECTORY
            | backend.FILE_DELETE_CHILD
        )
        read_access = backend._directory_access()
        directory_create_access = backend._directory_access(create_children=True)
        file_create_access = backend._directory_access(create_files=True)
        self.assertEqual(read_access & mutation, 0)
        self.assertEqual(directory_create_access & mutation, backend.FILE_ADD_SUBDIRECTORY)
        self.assertEqual(file_create_access & mutation, backend.FILE_ADD_FILE)

        with tempfile.TemporaryDirectory(prefix="project-context-windows-flush-") as tmp:
            handle, _ = backend.open_root(Path(tmp), create_files=True)
            try:
                backend.flush_directory(handle)
            finally:
                backend.close_directory(handle)

    @unittest.skipUnless(os.name == "nt", "Windows handle cleanup regression")
    def test_windows_delete_open_closes_handle_when_identity_query_fails(self) -> None:
        backend = snapshot_tool.windows_storage
        with tempfile.TemporaryDirectory(prefix="project-context-windows-handle-") as tmp:
            directory = Path(tmp)
            handle, _ = backend.open_root(directory, create_files=True)
            raw = None
            try:
                descriptor = backend.create_regular_temp(handle, ".snapshot.tmp")
                os.close(descriptor)
                with mock.patch.object(
                    backend,
                    "stat_handle",
                    side_effect=OSError("injected identity query failure"),
                ):
                    with self.assertRaisesRegex(OSError, "identity query"):
                        backend._open_delete_handle(handle, ".snapshot.tmp")
                raw = backend._open_delete_handle(handle, ".snapshot.tmp")
            finally:
                if raw is not None:
                    backend.kernel32.CloseHandle(backend.wintypes.HANDLE(raw))
                backend.close_directory(handle)

    @unittest.skipUnless(os.name == "nt", "Windows cross-process mutex regression")
    def test_windows_named_mutex_serializes_another_process(self) -> None:
        backend = snapshot_tool.windows_storage
        backend_path = TOOL.parent / "windows_snapshot_storage.py"
        key = f"cross-process-{os.getpid()}-{id(self)}"
        child_code = (
            "import importlib.util,sys;"
            "spec=importlib.util.spec_from_file_location('mutex_backend',sys.argv[1]);"
            "module=importlib.util.module_from_spec(spec);"
            "sys.modules['mutex_backend']=module;spec.loader.exec_module(module);"
            "lock=module.acquire_mutex(('cross-process',sys.argv[2]));"
            "print('acquired',flush=True);module.release_mutex(lock)"
        )
        lock = backend.acquire_mutex(("cross-process", key))
        process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-c", child_code, str(backend_path), key],
            text=True,
            encoding="utf-8",
            errors="strict",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(timeout=0.25)
        finally:
            backend.release_mutex(lock)
        stdout, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 0, stderr)
        self.assertIn("acquired", stdout)

    def test_cross_account_environment_never_changes_storage_or_resume(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-account-") as tmp:
            base = Path(tmp)
            project = self.make_project(base)
            fake_home = base / "other-account"
            fake_codex_home = base / "private-codex"
            fake_task_root = base / "global-task-context"
            env = os.environ.copy()
            env.update(
                {
                    "HOME": str(fake_home),
                    "CODEX_HOME": str(fake_codex_home),
                    "TASK_CONTEXT_ROOT": str(fake_task_root),
                    "WUYONG_TASK_CONTEXT_ROOT": str(base / "other-wuyong-root"),
                    "PYTHONDONTWRITEBYTECODE": "1",
                }
            )
            with mock.patch.dict(os.environ, env, clear=True):
                save_result = create_snapshot(
                    project,
                    "123456",
                    detailed_snapshot("跨账号"),
                )
            resume = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(TOOL),
                    "--implementation-root",
                    str(project),
                    "--project-slug",
                    PROJECT_SLUG,
                    "resume",
                    "--task-id",
                    "123456",
                ],
                cwd=base,
                env=env,
                check=True,
                text=True,
                encoding="utf-8",
                errors="strict",
                capture_output=True,
            )
            resume_result = json.loads(resume.stdout)

            self.assertEqual(
                Path(save_result["path"]),
                project.resolve()
                / "codex_context"
                / PROJECT_SLUG
                / "tasks"
                / "123456"
                / "snapshot"
                / "current-context.md",
            )
            self.assertEqual(
                resume_result["resume_source"],
                "implementation_root/codex_context/project_slug/tasks",
            )
            self.assertEqual(resume_result["revision"], 1)
            self.assertEqual(resume_result["snapshot"]["goal"], "实现 跨账号")
            self.assertEqual(list(fake_home.rglob("current-context.md")), [])
            self.assertFalse(fake_codex_home.exists())
            self.assertFalse(fake_task_root.exists())
            self.assertFalse((base / "other-wuyong-root").exists())

    def test_list_latest_is_metadata_but_distinct_goals_require_evidence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-latest-") as tmp:
            project = self.make_project(Path(tmp))
            timestamps = iter(
                [
                    "2026-07-24T01:00:00.000000Z",
                    "2026-07-24T02:00:00.000000Z",
                    "2026-07-24T01:30:00.000000Z",
                ]
            )
            with mock.patch.object(snapshot_tool, "now_iso", side_effect=lambda: next(timestamps)):
                create_snapshot(project, "task-a", detailed_snapshot("A"))
                create_snapshot(project, "task-b", detailed_snapshot("B"))
                create_snapshot(project, "task-c", detailed_snapshot("C"))

            listing = snapshot_tool.list_snapshots(project, PROJECT_SLUG)
            self.assertEqual(listing["latest_task_id"], "task-b")
            self.assertEqual([item["task_id"] for item in listing["tasks"]], ["task-b", "task-c", "task-a"])
            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG)
            self.assertEqual(resumed["status"], "needs_user_decision")
            self.assertTrue(resumed["requires_user_decision"])
            self.assertEqual(
                [item["task_id"] for item in resumed["candidates"]],
                ["task-a", "task-b", "task-c"],
            )

    def test_resume_without_task_id_safely_selects_only_unfinished_candidate(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-safe-resume-") as tmp:
            project = self.make_project(Path(tmp))
            create_snapshot(project, "finished-a", detailed_snapshot("A", status="completed"))
            create_snapshot(project, "active-b", detailed_snapshot("B"))
            create_snapshot(project, "finished-c", detailed_snapshot("C", status="closed"))

            with mock.patch.object(
                snapshot_tool,
                "_verify_managed_workflow_state",
                wraps=snapshot_tool._verify_managed_workflow_state,
            ) as workflow_reads:
                resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG)
            self.assertEqual(resumed["task_id"], "active-b")
            self.assertEqual(resumed["snapshot"]["goal"], "实现 B")
            self.assertEqual(
                workflow_reads.call_count,
                2,
                "completed history must stay out of the workflow-state shortlist",
            )

    def test_resume_dominance_prefers_current_branch_and_reconciles_drift(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-dominance-") as tmp:
            project = self.make_project(Path(tmp))
            main_snapshot = detailed_snapshot("main")
            feature_snapshot = detailed_snapshot("feature")
            feature_snapshot["workspace_state"]["branch"] = "feature"  # type: ignore[index]
            timestamps = iter(["2026-07-24T01:00:00.000000Z", "2026-07-24T02:00:00.000000Z"])
            with mock.patch.object(snapshot_tool, "now_iso", side_effect=lambda: next(timestamps)):
                create_snapshot(project, "task-main", main_snapshot)
                create_snapshot(project, "task-feature", feature_snapshot)
            current = {
                "available": True,
                "repo_root": str(project.resolve()),
                "worktree": str(project.resolve()),
                "branch": "main",
                "head": "f" * 40,
                "dirty": False,
                "status_summary": "",
            }
            with mock.patch.object(
                snapshot_tool, "_current_git_workspace", return_value=current
            ) as workspace_reads:
                resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG)
            self.assertEqual(workspace_reads.call_count, 1)
            self.assertEqual(resumed["task_id"], "task-main")
            self.assertEqual(resumed["selection_reason"], "current_branch_or_worktree_match")
            self.assertEqual(resumed["workspace_reconciliation"]["status"], "reconciled")
            self.assertTrue(resumed["workspace_reconciliation"]["requires_revalidation"])
            self.assertFalse(resumed["workspace_reconciliation"]["requires_user_decision"])
            self.assertEqual(resumed["wizard_preflight"]["workspace_baseline"], current)
            self.assertEqual(
                resumed["wizard_preflight"]["affected_verification_plan"]["execution_status"],
                "not_run",
            )
            self.assertTrue(
                resumed["wizard_preflight"]["affected_verification_plan"]["commands"]
            )

    def test_resume_dominance_validates_active_lease_expiry_and_identity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-lease-dominance-") as tmp:
            project = self.make_project(Path(tmp))
            timestamps = iter(["2026-07-24T01:00:00.000000Z", "2026-07-24T02:00:00.000000Z"])
            with mock.patch.object(snapshot_tool, "now_iso", side_effect=lambda: next(timestamps)):
                create_leased_snapshot(
                    project,
                    "task-leased",
                    "leased goal",
                    workflow_id="wf-leased",
                    run_id="run-leased",
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                )
                create_snapshot(project, "task-latest", detailed_snapshot("latest goal"))
            current = {
                "available": True,
                "repo_root": str(project.resolve()),
                "worktree": str(project.resolve()),
                "branch": "main",
                "head": "f" * 40,
                "dirty": False,
                "status_summary": "",
            }
            with mock.patch.object(snapshot_tool, "_current_git_workspace", return_value=current):
                resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG)
            self.assertEqual(resumed["task_id"], "task-leased")
            self.assertEqual(resumed["selection_reason"], "active_valid_lease_matching_workspace")

            invalid_project = self.make_project(Path(tmp) / "invalid")
            create_leased_snapshot(
                invalid_project,
                "task-invalid",
                "invalid lease",
                workflow_id="wf-invalid",
                run_id="run-invalid",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                holder_identity="other-run",
            )
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "lease identity"):
                snapshot_tool.resume_snapshot(invalid_project, PROJECT_SLUG, "task-invalid")

    def test_resume_workflow_run_identity_is_a_coherent_pair(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-identity-pair-") as tmp:
            project = self.make_project(Path(tmp))
            timestamps = iter(["2026-07-24T01:00:00.000000Z", "2026-07-24T02:00:00.000000Z"])
            with mock.patch.object(snapshot_tool, "now_iso", side_effect=lambda: next(timestamps)):
                create_leased_snapshot(
                    project, "task-one", "one",
                    workflow_id="wf-one", run_id="run-one",
                    expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
                )
                create_leased_snapshot(
                    project, "task-two", "two",
                    workflow_id="wf-two", run_id="run-two",
                    expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
                )
            current = {"available": False, "repo_root": str(project), "worktree": str(project)}
            with mock.patch.object(snapshot_tool, "_current_git_workspace", return_value=current):
                mismatched = snapshot_tool.resume_snapshot(
                    project, PROJECT_SLUG,
                    current_workflow_id="wf-one", current_run_id="run-two",
                )
                matched = snapshot_tool.resume_snapshot(
                    project, PROJECT_SLUG,
                    current_workflow_id="wf-one", current_run_id="run-one",
                )
            self.assertEqual(mismatched["status"], "needs_user_decision")
            self.assertEqual(matched["task_id"], "task-one")
            self.assertEqual(matched["selection_reason"], "current_workflow_run_identity")

            with mock.patch.object(snapshot_tool, "_current_git_workspace", return_value=current):
                half_pair = snapshot_tool.resume_snapshot(
                    project, PROJECT_SLUG, current_workflow_id="wf-one"
                )
            self.assertEqual(half_pair["status"], "needs_user_decision")
            self.assertEqual(
                half_pair["identity_diagnostic"], "partial_workflow_run_identity_ignored"
            )

    def test_invalid_inventory_is_isolated_when_one_valid_candidate_dominates(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-invalid-isolation-") as tmp:
            project = self.make_project(Path(tmp))
            create_snapshot(project, "task-valid", detailed_snapshot("valid goal"))
            invalid = (
                project / "codex_context" / PROJECT_SLUG / "tasks"
                / "task-invalid" / "snapshot" / "current-context.md"
            )
            invalid.parent.mkdir(parents=True)
            invalid.write_text("not a canonical snapshot", encoding="utf-8")
            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG)
            self.assertEqual(resumed["task_id"], "task-valid")
            self.assertEqual(resumed["inventory_diagnostics"]["ignored_invalid_count"], 1)
            self.assertEqual(
                resumed["inventory_diagnostics"]["invalid_entries"][0]["entry"],
                "task-invalid",
            )
            with self.assertRaises(snapshot_tool.SnapshotError):
                snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "task-invalid")

    def test_resume_only_asks_for_equal_trust_distinct_business_outcomes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-true-ambiguity-") as tmp:
            project = self.make_project(Path(tmp))
            with mock.patch.object(snapshot_tool, "now_iso", return_value="2026-07-24T01:00:00.000000Z"):
                create_snapshot(project, "task-a", detailed_snapshot("business A"))
                create_snapshot(project, "task-b", detailed_snapshot("business B"))
            with mock.patch.object(
                snapshot_tool,
                "_current_git_workspace",
                return_value={"available": False, "repo_root": str(project), "worktree": str(project)},
            ):
                result = snapshot_tool.resume_snapshot(project, PROJECT_SLUG)
            self.assertEqual(result["status"], "needs_user_decision")
            self.assertTrue(result["requires_user_decision"])
            self.assertEqual([item["task_id"] for item in result["candidates"]], ["task-a", "task-b"])

    def test_completed_resume_requires_goal_evidence_when_multiple(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-completed-resume-") as tmp:
            base = Path(tmp)
            single = self.make_project(base / "single")
            create_snapshot(single, "finished", detailed_snapshot("完成", status="completed"))
            self.assertEqual(
                snapshot_tool.resume_snapshot(single, PROJECT_SLUG)["task_id"],
                "finished",
            )

            multiple = self.make_project(base / "multiple")
            create_snapshot(multiple, "finished-a", detailed_snapshot("A", status="completed"))
            create_snapshot(multiple, "finished-b", detailed_snapshot("B", status="closed"))
            resumed = snapshot_tool.resume_snapshot(multiple, PROJECT_SLUG)
            self.assertEqual(resumed["status"], "needs_user_decision")
            self.assertTrue(resumed["requires_user_decision"])

    def test_malicious_and_unsafe_task_ids_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-task-id-") as tmp:
            project = self.make_project(Path(tmp))
            malicious = (
                "../escape",
                "..",
                ".",
                "/absolute",
                "nested/task",
                r"nested\\task",
                "bad task",
                "NUL",
                "trailing.",
                "x" * 81,
                "",
            )
            for task_id in malicious:
                with self.subTest(task_id=task_id):
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        create_snapshot(project, task_id, detailed_snapshot("拒绝"))
            self.assertFalse((Path(tmp) / "escape").exists())

    def test_project_slug_is_required_safe_and_bound_to_the_snapshot(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-project-slug-") as tmp:
            project = self.make_project(Path(tmp))
            malicious = (
                "../escape",
                "..",
                ".",
                "/absolute",
                "nested/project",
                r"nested\\project",
                "bad project",
                "NUL",
                "trailing.",
                "x" * 81,
                "",
            )
            for project_slug in malicious:
                with self.subTest(project_slug=project_slug):
                    candidate = detailed_snapshot("拒绝非法项目标识")
                    authorization = prepare_managed_snapshot(project, "task-123456", candidate)
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        snapshot_tool.save_snapshot(
                            project,
                            project_slug,
                            "task-123456",
                            candidate,
                            authorization=authorization,
                            create=True,
                        )
            self.assertFalse((project / "codex_context").exists())

            saved = create_snapshot(
                project,
                "task-123456",
                detailed_snapshot("项目绑定"),
            )
            other_snapshot_dir = (
                project
                / "codex_context"
                / "other-project"
                / "tasks"
                / "task-123456"
                / "snapshot"
            )
            other_snapshot_dir.mkdir(parents=True)
            shutil.copyfile(saved["path"], other_snapshot_dir / "current-context.md")
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "project_slug|project directory"):
                snapshot_tool.resume_snapshot(project, "other-project", "task-123456")

    def test_symlink_escape_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-symlink-") as tmp:
            base = Path(tmp)
            project = self.make_project(base)
            external = base / "external"
            external.mkdir()
            make_directory_link(project / "codex_context", external)

            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "symlink|reparse"):
                create_snapshot(project, "123456", detailed_snapshot("拒绝逃逸"))
            self.assertEqual(list(external.iterdir()), [])

    def test_secret_and_raw_transcript_fields_are_rejected_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-sensitive-") as tmp:
            project = self.make_project(Path(tmp))
            saved = create_snapshot(project, "123456", detailed_snapshot("SAFE"))
            path = Path(saved["path"])
            original = path.read_bytes()

            forbidden = (
                {**detailed_snapshot("x"), "api_key": "not-even-written"},
                {**detailed_snapshot("x"), "context": {"raw_transcript": "user: private"}},
                {**detailed_snapshot("x"), "tool_results": [{"result": "private"}]},
                {**detailed_snapshot("x"), "note": "Bearer abcdefghijklmnopqrstuvwxyz"},
            )
            for snapshot in forbidden:
                with self.subTest(snapshot=snapshot):
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        update_snapshot(project, "123456", snapshot, saved)
                    self.assertEqual(path.read_bytes(), original)

    def test_markdown_has_one_bounded_machine_readable_control_block(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-markdown-") as tmp:
            project = self.make_project(Path(tmp))
            result = create_snapshot(project, "123456", detailed_snapshot("完整恢复"))
            content = Path(result["path"]).read_text(encoding="utf-8")

            self.assertEqual(content.count(snapshot_tool.CONTROL_BEGIN), 1)
            self.assertEqual(content.count(snapshot_tool.CONTROL_END), 1)
            self.assertIn("任务目标", content)
            self.assertIn("当前进度", content)
            envelope = snapshot_tool.parse_markdown(
                content,
                expected_project_slug=PROJECT_SLUG,
                expected_task_id="123456",
            )
            self.assertEqual(envelope["project_slug"], PROJECT_SLUG)
            self.assertEqual(envelope["revision"], 1)
            self.assertEqual(envelope["snapshot"]["task_id"], "123456")
            self.assertEqual(envelope["snapshot"]["changed_files"][0]["path"], "src/example.py")
            self.assertEqual(result["digest"], snapshot_tool.sha256_text(content))

    def test_revision_must_be_positive_and_increases_once_per_successful_save(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-revision-") as tmp:
            project = self.make_project(Path(tmp))
            first = create_snapshot(project, "123456", detailed_snapshot("第一版"))
            second = update_snapshot(project, "123456", detailed_snapshot("第二版"), first)
            self.assertEqual((first["revision"], second["revision"]), (1, 2))

            path = Path(second["path"])
            content = path.read_text(encoding="utf-8")
            envelope = snapshot_tool.parse_markdown(
                content,
                expected_project_slug=PROJECT_SLUG,
                expected_task_id="123456",
            )
            for invalid_revision in (0, -1, True, "2"):
                with self.subTest(revision=invalid_revision):
                    invalid_envelope = {**envelope, "revision": invalid_revision}
                    path.write_text(
                        snapshot_tool.render_markdown(invalid_envelope),
                        encoding="utf-8",
                    )
                    with self.assertRaisesRegex(snapshot_tool.SnapshotError, "positive integer"):
                        snapshot_tool.validate_snapshots(project, PROJECT_SLUG, "123456")

    def test_required_recovery_schema_and_field_types_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-schema-") as tmp:
            project = self.make_project(Path(tmp))
            base = detailed_snapshot("schema")

            for field in sorted(snapshot_tool.REQUIRED_SNAPSHOT_FIELDS - {"task_id"}):
                invalid = dict(base)
                invalid.pop(field)
                with self.subTest(missing=field):
                    with self.assertRaisesRegex(snapshot_tool.SnapshotError, "missing required"):
                        create_snapshot(project, "123456", invalid)

            wrong_types = {
                **{field: [] for field in snapshot_tool.STRING_SNAPSHOT_FIELDS},
                **{field: [] for field in snapshot_tool.OBJECT_SNAPSHOT_FIELDS},
                **{field: {} for field in snapshot_tool.LIST_SNAPSHOT_FIELDS},
            }
            for field, wrong_value in wrong_types.items():
                if field == "task_id":
                    continue
                invalid = {**base, field: wrong_value}
                with self.subTest(wrong_type=field):
                    with self.assertRaisesRegex(snapshot_tool.SnapshotError, "must be"):
                        create_snapshot(project, "123456", invalid)

            for field in ("goal", "status", "phase"):
                with self.subTest(empty=field):
                    with self.assertRaisesRegex(snapshot_tool.SnapshotError, "non-empty"):
                        create_snapshot(project, "123456", {**base, field: "  "})

    def test_changed_files_and_evidence_links_reject_unsafe_references(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-references-") as tmp:
            project = self.make_project(Path(tmp))
            unsafe = (
                "../escape.py",
                "src/../../escape.py",
                "/absolute/path",
                r"C:\\workspace\\secret.txt",
                "https://example.com/raw.log",
                "file:///tmp/raw.log",
                "",
            )
            for field in ("changed_files", "evidence_links"):
                for value in unsafe:
                    with self.subTest(field=field, value=value):
                        snapshot = {**detailed_snapshot("paths"), field: [value]}
                        with self.assertRaisesRegex(snapshot_tool.SnapshotError, field):
                            create_snapshot(project, "123456", snapshot)

    def test_implementation_root_must_be_explicit_absolute_without_home_expansion(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-absolute-root-") as tmp:
            base = Path(tmp)
            project = self.make_project(base)
            relative_project = Path("workspace") / f"project-{os.getpid()}-{time.time_ns()}"
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "explicit absolute"):
                create_snapshot(relative_project, "123456", detailed_snapshot("relative"))
            self.assertFalse(relative_project.exists())
            candidate = detailed_snapshot("home")
            authorization = prepare_managed_snapshot(project, "123456", candidate)
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "explicit absolute"):
                snapshot_tool.save_snapshot(
                    "~/project",
                    PROJECT_SLUG,
                    "123456",
                    candidate,
                    authorization=authorization,
                    create=True,
                )
            self.assertFalse((project / "codex_context").exists())

    def test_validate_detects_tampering(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-tamper-") as tmp:
            project = self.make_project(Path(tmp))
            result = create_snapshot(project, "123456", detailed_snapshot("原始"))
            path = Path(result["path"])
            path.write_text(path.read_text(encoding="utf-8").replace("实现 原始", "实现 篡改", 1), encoding="utf-8")

            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "deterministic"):
                snapshot_tool.validate_snapshots(project, PROJECT_SLUG, "123456")

    def test_resume_rejects_checksum_consistent_route_binding_mismatch(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-route-mismatch-") as tmp:
            project = self.make_project(Path(tmp))
            result = create_snapshot(project, "123456", detailed_snapshot("route binding"))
            path = Path(result["path"])
            envelope = snapshot_tool.parse_markdown(path.read_text(encoding="utf-8"))
            envelope["snapshot"]["route"] = "other-route"
            envelope["snapshot_sha256"] = snapshot_tool.sha256_text(
                snapshot_tool.canonical_json(envelope["snapshot"])
            )
            path.write_text(snapshot_tool.render_markdown(envelope), encoding="utf-8")

            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "route must equal managed_workflow.route_id",
            ):
                snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "123456")

    def test_save_requires_exclusive_create_or_complete_update_cas(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-cas-contract-") as tmp:
            project = self.make_project(Path(tmp))
            ambiguous = detailed_snapshot("ambiguous")
            ambiguous_authorization = prepare_managed_snapshot(project, "123456", ambiguous)
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "create|expected_revision"):
                snapshot_tool.save_snapshot(
                    project,
                    PROJECT_SLUG,
                    "123456",
                    ambiguous,
                    authorization=ambiguous_authorization,
                )

            first = create_snapshot(project, "123456", detailed_snapshot("first"))
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "already exists|exclusive"):
                create_snapshot(project, "123456", detailed_snapshot("duplicate"))
            for kwargs in (
                {"expected_revision": first["revision"]},
                {"expected_digest": first["digest"]},
                {"create": True, "expected_revision": first["revision"], "expected_digest": first["digest"]},
            ):
                with self.subTest(kwargs=kwargs):
                    candidate = detailed_snapshot("bad-cas")
                    authorization = prepare_managed_snapshot(project, "123456", candidate)
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        snapshot_tool.save_snapshot(
                            project,
                            PROJECT_SLUG,
                            "123456",
                            candidate,
                            authorization=authorization,
                            **kwargs,
                        )

            stale = detailed_snapshot("stale")
            stale_authorization = prepare_managed_snapshot(project, "123456", stale)
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "CAS|changed|digest"):
                snapshot_tool.save_snapshot(
                    project,
                    PROJECT_SLUG,
                    "123456",
                    stale,
                    authorization=stale_authorization,
                    expected_revision=first["revision"],
                    expected_digest="0" * 64,
                )
            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "123456")
            self.assertEqual(resumed["revision"], 1)
            self.assertEqual(resumed["snapshot"]["goal"], "实现 first")

    def test_invalid_candidate_is_rejected_before_storage_directories_are_created(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-prevalidate-") as tmp:
            project = self.make_project(Path(tmp))
            invalid = {**detailed_snapshot("invalid"), "rawOutput": "must not persist"}
            with self.assertRaises(snapshot_tool.SnapshotError):
                create_snapshot(project, "123456", invalid)
            self.assertFalse((project / "codex_context").exists())

    def test_managed_save_rejects_top_level_route_mismatch_before_context_write(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-route-binding-") as tmp:
            project = self.make_project(Path(tmp))
            candidate = detailed_snapshot("route mismatch")
            authorization = prepare_managed_snapshot(project, "route-mismatch", candidate)
            candidate["route"] = "other-route"

            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "route must equal managed_workflow.route_id",
            ):
                snapshot_tool.save_snapshot(
                    project,
                    PROJECT_SLUG,
                    "route-mismatch",
                    candidate,
                    authorization=authorization,
                    create=True,
                )
            self.assertFalse((project / "codex_context").exists())

    def test_platform_without_secure_dir_fd_primitives_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-platform-") as tmp:
            project = self.make_project(Path(tmp))
            with (
                mock.patch.object(snapshot_tool, "windows_storage", None),
                mock.patch.object(snapshot_tool, "fcntl", None),
            ):
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "unsupported secure snapshot platform"):
                    create_snapshot(project, "123456", detailed_snapshot("unsupported"))
            self.assertFalse((project / "codex_context").exists())

    def test_platform_without_o_nonblock_fails_closed(self) -> None:
        real_hasattr = hasattr

        def hide_o_nonblock(target: object, name: str) -> bool:
            if target is snapshot_tool.os and name == "O_NONBLOCK":
                return False
            return real_hasattr(target, name)

        with (
            mock.patch.object(snapshot_tool, "windows_storage", None),
            mock.patch("builtins.hasattr", side_effect=hide_o_nonblock),
        ):
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "O_NONBLOCK",
            ):
                snapshot_tool._require_secure_storage_platform()

    def test_managed_save_requires_an_authentic_consistent_persistence_binding(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-authorization-") as tmp:
            project = self.make_project(Path(tmp))
            candidate = detailed_snapshot("authorized")
            authorization = prepare_managed_snapshot(project, "authorized", candidate)
            with self.assertRaises(AttributeError):
                authorization.workflow_control_status = "full-runtime"  # type: ignore[attr-defined]

            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "trusted persistence binding is required",
            ):
                snapshot_tool.save_snapshot(
                    project,
                    PROJECT_SLUG,
                    "missing-binding",
                    candidate,
                    create=True,
                )

            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "requires snapshot managed_workflow",
            ):
                snapshot_tool.save_snapshot(
                    project,
                    PROJECT_SLUG,
                    "nonmanaged",
                    detailed_snapshot("nonmanaged"),
                    authorization=managed_authorization(
                        task_id="nonmanaged",
                        implementation_root_sha256=checkpoint_digest(
                            "implementation-root",
                            str(project.resolve(strict=True)),
                        ),
                    ),
                    create=True,
                )

            inconsistent_admission = managed_admission_packet()
            inconsistent_admission["workflow_control_decision"]["foundation_required"] = True  # type: ignore[index]
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "admission gates are inconsistent",
            ):
                authorize_test_packet(
                    managed_route_packet(),
                    inconsistent_admission,
                )

            direct_route = managed_route_packet()
            direct_route["execution_mode"] = "direct-execution"
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "route field execution_mode is inconsistent",
            ):
                authorize_test_packet(
                    direct_route,
                    managed_admission_packet(),
                )

            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "cannot be constructed directly",
            ):
                snapshot_tool.TrustedPersistenceBinding()
            self.assertFalse(
                hasattr(
                    snapshot_tool,
                    "_MANAGED_CHECKPOINT_AUTHORIZATION_MARKER",
                )
            )

            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "workflow status conflicts",
            ):
                snapshot_tool.save_snapshot(
                    project,
                    PROJECT_SLUG,
                    "status-mismatch",
                    candidate,
                    authorization=managed_authorization(
                        "full-runtime",
                        task_id="status-mismatch",
                        implementation_root_sha256=checkpoint_digest(
                            "implementation-root",
                            str(project.resolve(strict=True)),
                        ),
                        binding=candidate["managed_workflow"],  # type: ignore[arg-type]
                    ),
                    create=True,
                )
            self.assertFalse((project / "codex_context").exists())

    def test_managed_authorization_requires_canonical_bridge_boundaries(self) -> None:
        canonical = sorted(MANAGED_BASE_REQUIRED_BOUNDARIES)
        invalid_boundaries = {
            "duplicate": sorted([*canonical, "allowed_reads"]),
            "unexpected": sorted([*canonical, "untrusted_gate"]),
            "missing": canonical[1:],
            "misordered": [canonical[1], canonical[0], *canonical[2:]],
        }
        for label, required_boundaries in invalid_boundaries.items():
            with self.subTest(label=label):
                admission = managed_admission_packet()
                admission["workflow_control_decision"]["required_boundaries"] = (  # type: ignore[index]
                    required_boundaries
                )
                with self.assertRaisesRegex(
                    snapshot_tool.SnapshotError,
                    "boundaries are not canonical",
                ):
                    authorize_test_packet(
                        managed_route_packet(),
                        admission,
                    )

        with self.assertRaisesRegex(
            snapshot_tool.SnapshotError,
            "behavior-write.*test_oracle_contract",
        ):
            authorize_test_packet(
                managed_route_packet(can_write_by_default=True),
                managed_admission_packet(),
            )

        behavior_write_route = managed_route_packet(can_write_by_default=True)
        behavior_write_binding = authorize_test_packet(
            behavior_write_route,
            managed_admission_packet(
                behavior_write=True,
                route=behavior_write_route,
            ),
        )
        self.assertIsInstance(
            behavior_write_binding,
            snapshot_tool.TrustedPersistenceBinding,
        )

    def test_managed_authorization_binds_every_checkpoint_identity_and_is_nonpersistable(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-bound-binding-") as tmp:
            project = self.make_project(Path(tmp))
            candidate = detailed_snapshot("bound binding")
            binding = prepare_managed_snapshot(project, "bound-task", candidate)
            with self.assertRaisesRegex(TypeError, "non-persistable"):
                pickle.dumps(binding)

            cases: dict[str, tuple[str, dict[str, object]]] = {}
            for field, value in {
                "slice_id": "slice-other",
                "workflow_id": "wf-other",
                "run_id": "run-other",
                "state_sha256": "2" * 64,
                "workflow_control_status": "full-runtime",
                "route_id": "other-route",
                "route_sha256": "3" * 64,
                "checkpoint_admission_sha256": "4" * 64,
                "implementation_root_sha256": "5" * 64,
            }.items():
                mutated = json.loads(json.dumps(candidate))
                managed = mutated["managed_workflow"]
                managed[field] = value
                if field in {"workflow_id", "run_id"}:
                    managed["state_relative_path"] = (
                        f"codex_artifact/aiskill-runtime/runs/{managed['run_id']}/"
                        f"workflows/{managed['workflow_id']}/workflow-state.json"
                    )
                if field == "route_id":
                    mutated["route"] = value
                cases[field] = ("bound-task", mutated)
            cases["task_id"] = ("other-task", candidate)

            for label, (task_id, mutated) in cases.items():
                with self.subTest(label=label):
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "trusted persistence binding .*conflicts",
                    ):
                        snapshot_tool.save_snapshot(
                            project,
                            PROJECT_SLUG,
                            task_id,
                            mutated,
                            authorization=binding,
                            create=True,
                        )
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "project or task conflicts",
            ):
                snapshot_tool.save_snapshot(
                    project,
                    "other-project",
                    "bound-task",
                    candidate,
                    authorization=binding,
                    create=True,
                )
            other_project = self.make_project(Path(tmp) / "other")
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "implementation root digest conflicts",
            ):
                snapshot_tool.save_snapshot(
                    other_project,
                    PROJECT_SLUG,
                    "bound-task",
                    candidate,
                    authorization=binding,
                    create=True,
                )
            self.assertFalse((project / "codex_context").exists())

    def test_managed_authorization_is_factory_issued_immutable_and_integrity_sealed(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-sealed-binding-") as tmp:
            project = self.make_project(Path(tmp))
            candidate = detailed_snapshot("sealed binding")
            binding = prepare_managed_snapshot(project, "sealed-task", candidate)

            for field in (
                "_project_slug",
                "_task_id",
                "_route_id",
                "_route_sha256",
                "_implementation_root_sha256",
                "_checkpoint_admission_sha256",
                "_workflow_id",
                "_run_id",
                "_slice_id",
                "_workflow_control_status",
                "_state_sha256",
            ):
                with self.subTest(ordinary_setattr=field):
                    with self.assertRaisesRegex(
                        AttributeError,
                        "immutable|cannot modify",
                    ):
                        setattr(binding, field, getattr(binding, field))

            with self.assertRaisesRegex(TypeError, "non-persistable|cannot be copied"):
                copy.copy(binding)
            with self.assertRaisesRegex(TypeError, "non-persistable|cannot be copied"):
                copy.deepcopy(binding)
            with self.assertRaisesRegex(TypeError, "non-persistable"):
                pickle.dumps(binding)

            for index, field in enumerate(
                (
                    "_project_slug",
                    "_task_id",
                    "_route_id",
                    "_route_sha256",
                    "_implementation_root_sha256",
                    "_checkpoint_admission_sha256",
                    "_workflow_id",
                    "_run_id",
                    "_slice_id",
                    "_workflow_control_status",
                    "_state_sha256",
                ),
                start=1,
            ):
                with self.subTest(sealed_mutation=field):
                    tampered = prepare_managed_snapshot(
                        project,
                        "sealed-task",
                        candidate,
                    )
                    object.__setattr__(
                        tampered,
                        field,
                        f"tampered-{index}",
                    )
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "integrity seal|factory-issued",
                    ):
                        snapshot_tool.save_snapshot(
                            project,
                            PROJECT_SLUG,
                            "sealed-task",
                            candidate,
                            authorization=tampered,
                            create=True,
                        )

            cloned = object.__new__(
                snapshot_tool.TrustedPersistenceBinding
            )
            for field in snapshot_tool.TrustedPersistenceBinding.__slots__:
                if field == "__weakref__":
                    continue
                object.__setattr__(cloned, field, getattr(binding, field))
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "factory-issued",
            ):
                snapshot_tool.save_snapshot(
                    project,
                    PROJECT_SLUG,
                    "sealed-task",
                    candidate,
                    authorization=cloned,
                    create=True,
                )
            self.assertFalse((project / "codex_context").exists())

    def test_checkpoint_authorization_rejects_route_decision_and_binding_digest_tamper(
        self,
    ) -> None:
        route = managed_route_packet()
        admission = managed_admission_packet(route=route)

        tampered_route = json.loads(json.dumps(route))
        tampered_route["required_route_skills"].append("tampered")
        with self.assertRaisesRegex(snapshot_tool.SnapshotError, "route digest is invalid"):
            authorize_test_packet(tampered_route, admission)

        tampered_decision = json.loads(json.dumps(admission))
        tampered_decision["workflow_control_decision"]["reason"] = "tampered"
        with self.assertRaisesRegex(snapshot_tool.SnapshotError, "decision digest is invalid"):
            authorize_test_packet(route, tampered_decision)

        tampered_binding = json.loads(json.dumps(admission))
        tampered_binding["checkpoint_admission"]["binding_sha256"] = "2" * 64
        with self.assertRaisesRegex(snapshot_tool.SnapshotError, "binding digest is invalid"):
            authorize_test_packet(route, tampered_binding)

    def test_v4_managed_workflow_requires_all_checkpoint_binding_fields(self) -> None:
        snapshot = detailed_snapshot("v4 exact binding")
        binding = managed_workflow_binding()
        binding.update(
            {
                "binding_schema_version": "wuyong-workflow-checkpoint-binding/v1",
                "checkpoint_admission_sha256": "0" * 64,
                "route_id": "managed-workflow",
                "route_sha256": "1" * 64,
                "implementation_root_sha256": "2" * 64,
            }
        )
        for field in (
            "binding_schema_version",
            "checkpoint_admission_sha256",
            "route_id",
            "route_sha256",
            "implementation_root_sha256",
        ):
            with self.subTest(field=field):
                incomplete = json.loads(json.dumps(snapshot))
                incomplete["managed_workflow"] = {
                    key: value for key, value in binding.items() if key != field
                }
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "incomplete"):
                    snapshot_tool.validate_snapshot_payload(incomplete, "v4-exact")

    def test_current_v4_route_must_equal_managed_workflow_route_id(self) -> None:
        snapshot = detailed_snapshot("v4 route binding")
        binding = managed_workflow_binding()
        binding.update(
            {
                "binding_schema_version": "wuyong-workflow-checkpoint-binding/v1",
                "checkpoint_admission_sha256": "0" * 64,
                "route_id": "managed-workflow",
                "route_sha256": "1" * 64,
                "implementation_root_sha256": "2" * 64,
            }
        )
        snapshot["managed_workflow"] = binding
        normalized = snapshot_tool.validate_snapshot_payload(snapshot, "v4-route")
        self.assertEqual(
            normalized["route"],
            normalized["managed_workflow"]["route_id"],
        )

        mismatched = json.loads(json.dumps(snapshot))
        mismatched["route"] = "other-route"
        with self.assertRaisesRegex(
            snapshot_tool.SnapshotError,
            "route must equal managed_workflow.route_id",
        ):
            snapshot_tool.validate_snapshot_payload(mismatched, "v4-route")

    def test_current_v4_matching_historical_route_remains_resumable(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-historical-route-") as tmp:
            project = self.make_project(Path(tmp))
            task_id = "historical-route"
            historical_route = "large-playdown"
            candidate = detailed_snapshot("historical route")
            candidate["route"] = historical_route
            authorization = prepare_managed_snapshot(
                project,
                task_id,
                candidate,
                route_id=historical_route,
            )

            normalized = snapshot_tool.validate_snapshot_payload(candidate, task_id)
            self.assertEqual(normalized["route"], historical_route)
            self.assertEqual(
                normalized["managed_workflow"]["route_id"],
                historical_route,
            )
            snapshot_tool.save_snapshot(
                project,
                PROJECT_SLUG,
                task_id,
                candidate,
                authorization=authorization,
                create=True,
            )

            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG, task_id)
            self.assertEqual(resumed["snapshot"]["route"], historical_route)
            self.assertEqual(
                resumed["snapshot"]["managed_workflow"]["route_id"],
                historical_route,
            )

    def test_legacy_v3_reads_and_requires_bound_cas_upgrade_to_v4(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-v3-upgrade-") as tmp:
            project = self.make_project(Path(tmp))
            task_id = "legacy-v3"
            initial = create_snapshot(project, task_id, detailed_snapshot("legacy v3"))
            snapshot_path = Path(initial["path"])
            envelope = snapshot_tool.parse_markdown(
                snapshot_path.read_text(encoding="utf-8")
            )
            envelope["schema_version"] = snapshot_tool.LEGACY_SCHEMA_VERSION
            legacy_snapshot = envelope["snapshot"]
            for field in (
                "binding_schema_version",
                "checkpoint_admission_sha256",
                "route_id",
                "route_sha256",
                "implementation_root_sha256",
            ):
                legacy_snapshot["managed_workflow"].pop(field)
            envelope["snapshot_sha256"] = snapshot_tool.sha256_text(
                snapshot_tool.canonical_json(legacy_snapshot)
            )
            legacy_content = snapshot_tool.render_markdown(envelope)
            snapshot_path.write_text(legacy_content, encoding="utf-8")

            resumed = snapshot_tool.resume_snapshot(
                project, PROJECT_SLUG, task_id
            )
            self.assertEqual(resumed["revision"], 1)
            self.assertEqual(
                snapshot_tool.list_snapshots(project, PROJECT_SLUG)["task_count"],
                1,
            )
            self.assertTrue(
                snapshot_tool.validate_snapshots(
                    project, PROJECT_SLUG, task_id
                )["valid"]
            )

            candidate = resumed["snapshot"]
            candidate["progress"]["current_step"] = "upgrade v4"
            authorization = prepare_managed_snapshot(project, task_id, candidate)
            upgraded = snapshot_tool.save_snapshot(
                project,
                PROJECT_SLUG,
                task_id,
                candidate,
                authorization=authorization,
                expected_revision=1,
                expected_digest=resumed["digest"],
            )
            self.assertEqual(upgraded["revision"], 2)
            upgraded_envelope = snapshot_tool.parse_markdown(
                snapshot_path.read_text(encoding="utf-8")
            )
            self.assertEqual(
                upgraded_envelope["schema_version"],
                snapshot_tool.SCHEMA_VERSION,
            )

    @unittest.skipUnless(os.name == "posix", "special-file nonblocking reads require POSIX")
    def test_snapshot_file_special_types_are_rejected_without_blocking(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-special-", dir="/tmp") as tmp:
            base = Path(tmp).resolve()
            regular = base / "snapshot.json"
            regular.write_text("{}", encoding="utf-8")
            symlink = base / "snapshot.link"
            symlink.symlink_to(regular)
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "cannot read|securely open|identity changed|regular file",
            ):
                snapshot_tool.read_snapshot_argument(None, str(symlink))

            external = base / "external"
            external.mkdir()
            (external / "snapshot.json").write_text("{}", encoding="utf-8")
            linked_parent = base / "linked-parent"
            linked_parent.symlink_to(external, target_is_directory=True)
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "symlink|parent|securely open",
            ):
                snapshot_tool.read_snapshot_argument(
                    None,
                    str(linked_parent / "snapshot.json"),
                )

            if hasattr(os, "mkfifo"):
                fifo = base / "snapshot.fifo"
                os.mkfifo(fifo)
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "regular file"):
                    snapshot_tool.read_snapshot_argument(None, str(fifo))

            if hasattr(socket, "AF_UNIX"):
                socket_path = base / "snapshot.sock"
                listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    listener.bind(str(socket_path))
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "regular file|cannot read|securely open",
                    ):
                        snapshot_tool.read_snapshot_argument(None, str(socket_path))
                finally:
                    listener.close()

            if Path("/dev/null").exists():
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "regular file"):
                    snapshot_tool.read_snapshot_argument(None, "/dev/null")

    @unittest.skipUnless(os.name == "posix", "anchored snapshot reads require POSIX")
    def test_snapshot_file_rejects_in_read_mutation_and_ancestor_replacement(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-snapshot-input-toctou-", dir="/tmp") as tmp:
            base = Path(tmp).resolve()
            payload = b'{"probe":true}' + (b" " * (128 * 1024))
            source = base / "snapshot.json"
            real_read = os.read

            def expect_mutation_rejected(
                label: str,
                mutation: object,
            ) -> None:
                source.write_bytes(payload)
                mutation_performed = False

                def read_then_mutate(descriptor: int, size: int) -> bytes:
                    nonlocal mutation_performed
                    chunk = real_read(descriptor, size)
                    if chunk and not mutation_performed:
                        mutation_performed = True
                        mutation()  # type: ignore[operator]
                    return chunk

                with mock.patch.object(
                    snapshot_tool.os,
                    "read",
                    side_effect=read_then_mutate,
                ):
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "changed|replaced|identity",
                    ):
                        snapshot_tool.read_snapshot_argument(None, str(source))
                self.assertTrue(mutation_performed, label)

            def append_source() -> None:
                with source.open("ab") as stream:
                    stream.write(b" ")

            expect_mutation_rejected("append during read", append_source)

            replacement = base / "replacement.json"

            def replace_source() -> None:
                replacement.write_bytes(payload)
                os.replace(replacement, source)

            expect_mutation_rejected("replace during read", replace_source)

            live_parent = base / "live-parent"
            moved_parent = base / "moved-parent"
            replacement_parent = base / "replacement-parent"
            live_parent.mkdir()
            replacement_parent.mkdir()
            live_source = live_parent / "snapshot.json"
            live_source.write_bytes(payload)
            os.link(live_source, replacement_parent / "snapshot.json")
            ancestor_swapped = False

            def read_then_swap_ancestor(descriptor: int, size: int) -> bytes:
                nonlocal ancestor_swapped
                chunk = real_read(descriptor, size)
                if chunk and not ancestor_swapped:
                    ancestor_swapped = True
                    os.rename(live_parent, moved_parent)
                    os.rename(replacement_parent, live_parent)
                return chunk

            with mock.patch.object(
                snapshot_tool.os,
                "read",
                side_effect=read_then_swap_ancestor,
            ):
                with self.assertRaisesRegex(
                    snapshot_tool.SnapshotError,
                    "parent changed|replaced",
                ):
                    snapshot_tool.read_snapshot_argument(
                        None,
                        str(live_parent / "snapshot.json"),
                    )
            self.assertTrue(ancestor_swapped)

    def test_cli_save_is_disabled_without_a_trusted_persistence_binding(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-process-cas-") as tmp:
            project = self.make_project(Path(tmp))
            completed = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(TOOL),
                    "--implementation-root",
                    str(project),
                    "--project-slug",
                    PROJECT_SLUG,
                    "save",
                    "--task-id",
                    "cli-bypass",
                    "--create",
                    "--snapshot-json",
                    json.dumps(detailed_snapshot("CLI bypass"), ensure_ascii=False),
                ],
                cwd=tmp,
                text=True,
                encoding="utf-8",
                errors="strict",
                capture_output=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertIn("CLI save is disabled", completed.stderr)
            self.assertFalse((project / "codex_context").exists())

    @unittest.skipUnless(os.name == "posix", "dir_fd symlink swap defense is POSIX-specific")
    def test_task_directory_symlink_swap_cannot_write_external_or_report_saved(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-swap-") as tmp:
            base = Path(tmp)
            project = self.make_project(base)
            external = base / "external"
            external.mkdir()
            displaced = base / "displaced-task"
            task_dir = project / "codex_context" / PROJECT_SLUG / "tasks" / "123456"
            real_replace = os.replace
            swapped = False

            def swapping_replace(
                source: os.PathLike[str],
                target: os.PathLike[str],
                **kwargs: object,
            ) -> None:
                nonlocal swapped
                if not swapped:
                    os.rename(task_dir, displaced)
                    task_dir.symlink_to(external, target_is_directory=True)
                    swapped = True
                real_replace(source, target, **kwargs)

            with mock.patch.object(snapshot_tool.os, "replace", side_effect=swapping_replace):
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "identity|changed|swapped"):
                    create_snapshot(project, "123456", detailed_snapshot("must-not-escape"))

            self.assertTrue(swapped)
            self.assertEqual(list(external.iterdir()), [])
            self.assertFalse((external / "current-context.md").exists())

    def test_snapshot_envelope_is_bound_to_canonical_implementation_root(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-root-binding-") as tmp:
            base = Path(tmp)
            project_a = self.make_project(base / "a")
            project_b = self.make_project(base / "b")
            saved = create_snapshot(project_a, "123456", detailed_snapshot("project-a"))
            copied_dir = (
                project_b
                / "codex_context"
                / PROJECT_SLUG
                / "tasks"
                / "123456"
                / "snapshot"
            )
            copied_dir.mkdir(parents=True)
            shutil.copyfile(saved["path"], copied_dir / "current-context.md")

            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "implementation_root|project identity"):
                snapshot_tool.resume_snapshot(project_b, PROJECT_SLUG, "123456")
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "implementation_root|project identity"):
                snapshot_tool.validate_snapshots(project_b, PROJECT_SLUG, "123456")

    def test_directory_fsync_eio_never_returns_saved(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-fsync-eio-") as tmp:
            project = self.make_project(Path(tmp))
            first = create_snapshot(project, "123456", detailed_snapshot("first"))
            with mock.patch.object(
                snapshot_tool,
                "_fsync_directory_fd",
                side_effect=OSError(errno.EIO, "injected directory fsync failure"),
            ) as flush:
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "durability|fsync|indeterminate"):
                    update_snapshot(project, "123456", detailed_snapshot("second"), first)
            flush.assert_called_once()
            self.assertTrue(
                snapshot_tool.validate_snapshots(project, PROJECT_SLUG, "123456")["valid"]
            )

    def test_parent_directory_creation_fsync_eio_never_returns_saved(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-parent-fsync-") as tmp:
            project = self.make_project(Path(tmp))
            with mock.patch.object(
                snapshot_tool,
                "_fsync_directory_fd",
                side_effect=snapshot_tool.SnapshotError(
                    "injected parent directory fsync failure; durability is indeterminate"
                ),
            ):
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "durability|fsync|indeterminate"):
                    create_snapshot(project, "123456", detailed_snapshot("must-not-report-saved"))
            self.assertEqual(list(project.rglob("current-context.md")), [])

    def test_owned_orphan_temp_is_cleaned_but_backup_or_extra_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-orphans-") as tmp:
            project = self.make_project(Path(tmp))
            first = create_snapshot(project, "123456", detailed_snapshot("first"))
            task_dir = Path(first["path"]).parent
            orphan = task_dir / ".current-context.crash.tmp"
            orphan.write_text("partial", encoding="utf-8")
            second = update_snapshot(project, "123456", detailed_snapshot("second"), first)
            self.assertFalse(orphan.exists())
            self.assertEqual(second["retained_snapshot_count"], 1)
            self.assertEqual([item.name for item in task_dir.iterdir()], ["current-context.md"])
            current_bytes = Path(second["path"]).read_bytes()

            extra = task_dir / "previous-context.md"
            extra.write_text("forbidden history", encoding="utf-8")
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "extra|history|unexpected"):
                snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "123456")
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "extra|history|unexpected"):
                update_snapshot(project, "123456", detailed_snapshot("third"), second)
            self.assertEqual(Path(second["path"]).read_bytes(), current_bytes)

    def test_camel_case_sensitive_fields_and_large_raw_content_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-camel-raw-") as tmp:
            project = self.make_project(Path(tmp))
            forbidden_fields = (
                "rawOutput",
                "toolOutput",
                "clientSecret",
                "accessToken",
                "privateKey",
                "authorizationHeader",
                "terminalOutput",
                "fullChatHistory",
            )
            for index, field in enumerate(forbidden_fields):
                with self.subTest(field=field):
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        create_snapshot(
                            project,
                            f"forbidden-{index}",
                            {**detailed_snapshot("forbidden"), field: "sensitive payload"},
                        )

            nested = detailed_snapshot("nested")
            nested["progress"] = {**nested["progress"], "terminalOutput": "raw output"}  # type: ignore[arg-type]
            with self.assertRaises(snapshot_tool.SnapshotError):
                create_snapshot(project, "nested-raw", nested)

            long_decision = {**detailed_snapshot("raw"), "decisions": ["x" * (64 * 1024)]}
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "summar|raw|large"):
                create_snapshot(project, "large-raw", long_decision)

            transcript = {
                **detailed_snapshot("transcript"),
                "decisions": [
                    {
                        "summary": "user: private request\nassistant: full response\ntool: full payload",
                        "reason": "unsafe raw transcript fixture",
                    }
                ],
            }
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "transcript|raw"):
                create_snapshot(project, "transcript", transcript)

    def test_current_snapshot_read_is_bounded_before_utf8_parse(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-bounded-read-") as tmp:
            project = self.make_project(Path(tmp))
            task_dir = (
                project
                / "codex_context"
                / PROJECT_SLUG
                / "tasks"
                / "oversized"
                / "snapshot"
            )
            task_dir.mkdir(parents=True)
            path = task_dir / "current-context.md"
            path.write_bytes(b"x" * (snapshot_tool.MAX_SNAPSHOT_BYTES + 1024))
            real_read = os.read
            requested: list[int] = []

            def recording_read(descriptor: int, count: int) -> bytes:
                requested.append(count)
                return real_read(descriptor, count)

            with mock.patch.object(snapshot_tool.os, "read", side_effect=recording_read):
                with self.assertRaisesRegex(snapshot_tool.SnapshotError, "exceeds|large"):
                    snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "oversized")
            self.assertTrue(requested, "snapshot reader did not use a bounded file-descriptor read")
            self.assertLessEqual(sum(requested), snapshot_tool.MAX_SNAPSHOT_BYTES + 1)

    @unittest.skipUnless(os.name == "posix", "anchored snapshot reads require POSIX")
    def test_current_snapshot_rejects_in_read_mutation_and_ancestor_replacement(
        self,
    ) -> None:
        real_read = os.read

        def expect_mutation_rejected(
            label: str,
            prepare_mutation: Callable[[Path, Path], Callable[[], None]],
        ) -> None:
            with tempfile.TemporaryDirectory(
                prefix=f"project-context-current-toctou-{label}-",
            ) as tmp:
                project = self.make_project(Path(tmp))
                task_id = f"current-{label}"
                saved = create_snapshot(
                    project,
                    task_id,
                    detailed_snapshot(f"current {label}"),
                )
                snapshot_path = Path(saved["path"])
                mutate = prepare_mutation(snapshot_path, project)
                mutation_performed = False

                def read_then_mutate(descriptor: int, size: int) -> bytes:
                    nonlocal mutation_performed
                    chunk = real_read(descriptor, size)
                    if not chunk and not mutation_performed:
                        mutation_performed = True
                        mutate()
                    return chunk

                with mock.patch.object(
                    snapshot_tool.os,
                    "read",
                    side_effect=read_then_mutate,
                ):
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "changed|replaced|identity",
                    ):
                        snapshot_tool.resume_snapshot(
                            project,
                            PROJECT_SLUG,
                            task_id,
                        )
                self.assertTrue(mutation_performed, label)

        def prepare_append(
            snapshot_path: Path,
            _project: Path,
        ) -> Callable[[], None]:
            def append_after_eof() -> None:
                with snapshot_path.open("ab") as stream:
                    stream.write(b" ")

            return append_after_eof

        def prepare_replace(
            snapshot_path: Path,
            project: Path,
        ) -> Callable[[], None]:
            replacement = project / "replacement-current-context.md"
            replacement.write_bytes(snapshot_path.read_bytes())

            def replace_after_eof() -> None:
                os.replace(replacement, snapshot_path)

            return replace_after_eof

        def prepare_ancestor_swap(
            snapshot_path: Path,
            _project: Path,
        ) -> Callable[[], None]:
            snapshot_dir = snapshot_path.parent
            task_dir = snapshot_dir.parent
            replacement_dir = task_dir / "replacement-snapshot"
            moved_dir = task_dir / "moved-snapshot"
            replacement_dir.mkdir()
            os.link(
                snapshot_path,
                replacement_dir / snapshot_tool.SNAPSHOT_FILENAME,
            )

            def swap_after_eof() -> None:
                os.rename(snapshot_dir, moved_dir)
                os.rename(replacement_dir, snapshot_dir)

            return swap_after_eof

        expect_mutation_rejected("append", prepare_append)
        expect_mutation_rejected("replace", prepare_replace)
        expect_mutation_rejected("ancestor-swap", prepare_ancestor_swap)

    def test_nested_schema_status_machine_and_semantic_completeness_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-semantic-schema-") as tmp:
            project = self.make_project(Path(tmp))
            invalid_cases = {
                "unknown_status": {**detailed_snapshot("x"), "status": "almost_done"},
                "empty_route": {**detailed_snapshot("x"), "route": " "},
                "unknown_top": {**detailed_snapshot("x"), "surprise": "field"},
                "empty_progress": {**detailed_snapshot("x"), "progress": {}},
                "unknown_nested": {
                    **detailed_snapshot("x"),
                    "validation": {"commands": ["test"], "status": "pending", "mystery": True},
                },
                "empty_nested_value": {
                    **detailed_snapshot("x"),
                    "progress": {
                        "completed_steps": [],
                        "current_step": " ",
                        "pending_steps": ["next"],
                    },
                },
            }
            for name, snapshot in invalid_cases.items():
                with self.subTest(name=name):
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        create_snapshot(project, name, snapshot)

            completed = detailed_snapshot("completed", status="completed")
            completed["next_actions"] = []
            completed["collaboration"] = {"na_reason": "single-agent task"}
            result = create_snapshot(project, "completed", completed)
            self.assertEqual(result["revision"], 1)

    def test_completed_and_closed_require_consistent_verification_gate_fields(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-completion-gate-") as tmp:
            project = self.make_project(Path(tmp))
            invalid_cases: dict[str, dict[str, object]] = {}

            pending_validation = detailed_snapshot("pending-validation", status="completed")
            pending_validation["validation"]["status"] = "pending"  # type: ignore[index]
            invalid_cases["pending-validation"] = pending_validation

            incomplete_decision = detailed_snapshot("incomplete-decision", status="completed")
            incomplete_decision["validation"]["completion_decision"] = "not_ready"  # type: ignore[index]
            invalid_cases["incomplete-decision"] = incomplete_decision

            pending_commands = detailed_snapshot("pending-commands", status="closed")
            pending_commands["validation"]["pending"] = ["python3 -m unittest"]  # type: ignore[index]
            invalid_cases["pending-commands"] = pending_commands

            unresolved_blocker = detailed_snapshot("unresolved-blocker", status="completed")
            unresolved_blocker["blockers"] = [
                {
                    "summary": "verification evidence missing",
                    "status": "blocked",
                    "retry": "after evidence is available",
                    "next_action": "run verification",
                }
            ]
            invalid_cases["unresolved-blocker"] = unresolved_blocker

            pending_acceptance = detailed_snapshot("pending-acceptance", status="closed")
            pending_acceptance["validation"]["acceptance_matrix"][0]["status"] = "pending"  # type: ignore[index]
            invalid_cases["pending-acceptance"] = pending_acceptance

            for task_id, payload in invalid_cases.items():
                with self.subTest(task_id=task_id):
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "completed|closed|validation|acceptance|blockers",
                    ):
                        create_snapshot(project, task_id, payload)

            closed = create_snapshot(
                project,
                "closed-valid",
                detailed_snapshot("closed-valid", status="closed"),
            )
            self.assertEqual(closed["revision"], 1)
            cancelled = create_snapshot(
                project,
                "cancelled-independent",
                detailed_snapshot("cancelled-independent", status="cancelled"),
            )
            self.assertEqual(cancelled["revision"], 1)

    def test_managed_workflow_binding_is_bounded_and_context_safe(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-binding-") as tmp:
            project = self.make_project(Path(tmp))
            state_relative_path = (
                "codex_artifact/aiskill-runtime/runs/run-managed-123456/"
                "workflows/wf-managed-123456/workflow-state.json"
            )
            state_path = project / state_relative_path
            state_path.parent.mkdir(parents=True)
            state_path.write_bytes(managed_workflow_state_bytes())
            binding = managed_workflow_binding(
                state_relative_path=state_relative_path,
                state_sha256=hashlib.sha256(state_path.read_bytes()).hexdigest(),
            )
            valid = {
                **detailed_snapshot("managed workflow"),
                "managed_workflow": binding,
            }
            saved = create_snapshot(project, "task-123456", valid)
            resumed = snapshot_tool.resume_snapshot(
                project,
                PROJECT_SLUG,
                "task-123456",
            )
            self.assertEqual(
                resumed["snapshot"]["managed_workflow"],
                binding,
            )
            self.assertEqual(saved["project_slug"], PROJECT_SLUG)

            invalid_bindings = {
                "missing-run": {
                    key: value
                    for key, value in managed_workflow_binding().items()
                    if key != "run_id"
                },
                "unknown-field": {
                    **managed_workflow_binding(),
                    "raw_state": {"status": "running"},
                },
                "bad-status": {
                    **managed_workflow_binding(),
                    "workflow_control_status": "control-only",
                },
                "bad-path": {
                    **managed_workflow_binding(),
                    "state_relative_path": "../workflow-state.json",
                },
                "noncanonical-path": {
                    **managed_workflow_binding(),
                    "state_relative_path": "codex_artifact/aiskill-runtime/workflow-state.json",
                },
                "bad-hash": {
                    **managed_workflow_binding(),
                    "state_sha256": "ABC",
                },
                "bad-event": {
                    **managed_workflow_binding(),
                    "checkpoint_event": "checkpoint event",
                },
                "bad-authority": {
                    **managed_workflow_binding(),
                    "completion_authority": "workflow runtime",
                },
                "na-reason": {"na_reason": "not applicable"},
            }
            for task_id, binding in invalid_bindings.items():
                with self.subTest(task_id=task_id):
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        create_snapshot(
                            project,
                            task_id,
                            {
                                **detailed_snapshot(task_id),
                                "managed_workflow": binding,
                            },
                        )

    def test_managed_workflow_state_reference_cannot_cross_symlink(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-state-link-") as tmp:
            base = Path(tmp)
            project = self.make_project(base)
            external = base / "external"
            external.mkdir()
            external_state = (
                external
                / "aiskill-runtime"
                / "runs"
                / "run-managed-123456"
                / "workflows"
                / "wf-managed-123456"
                / "workflow-state.json"
            )
            external_state.parent.mkdir(parents=True)
            external_state.write_bytes(managed_workflow_state_bytes())
            artifact_root = project / "codex_artifact"
            make_directory_link(artifact_root, external)
            binding = managed_workflow_binding(
                state_sha256=hashlib.sha256(external_state.read_bytes()).hexdigest(),
            )
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "managed_workflow.state_relative_path|symlink|reparse|escape",
            ):
                create_snapshot(
                    project,
                    "task-123456",
                    {
                        **detailed_snapshot("managed state symlink"),
                        "managed_workflow": binding,
                    },
                )
            self.assertFalse((project / "codex_context").exists())

    @unittest.skipUnless(os.name == "posix", "special-file workflow-state checks require POSIX")
    def test_managed_workflow_state_final_special_types_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pcs-state-special-", dir="/tmp") as tmp:
            base = Path(tmp)
            state_bytes = managed_workflow_state_bytes()
            expected_digest = hashlib.sha256(state_bytes).hexdigest()

            symlink_project = self.make_project(base / "symlink")
            symlink_binding = managed_workflow_binding(state_sha256=expected_digest)
            symlink_state = symlink_project / symlink_binding["state_relative_path"]
            symlink_state.parent.mkdir(parents=True)
            external_state = base / "external-workflow-state.json"
            external_state.write_bytes(state_bytes)
            symlink_state.symlink_to(external_state)
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError,
                "without following (?:symlinks|links/reparse points)|regular file|identity changed",
            ):
                create_snapshot(
                    symlink_project,
                    "task-final-symlink",
                    {
                        **detailed_snapshot("final workflow-state symlink"),
                        "managed_workflow": symlink_binding,
                    },
                )
            self.assertFalse((symlink_project / "codex_context").exists())

            if hasattr(socket, "AF_UNIX"):
                socket_project = self.make_project(base / "socket")
                socket_binding = managed_workflow_binding(state_sha256=expected_digest)
                socket_state = socket_project / socket_binding["state_relative_path"]
                socket_state.parent.mkdir(parents=True)
                short_socket_path = base / "workflow-state.sock"
                listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    listener.bind(str(short_socket_path))
                    short_socket_path.rename(socket_state)
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "without following (?:symlinks|links/reparse points)|regular file",
                    ):
                        create_snapshot(
                            socket_project,
                            "task-final-socket",
                            {
                                **detailed_snapshot("final workflow-state socket"),
                                "managed_workflow": socket_binding,
                            },
                        )
                finally:
                    listener.close()
                self.assertFalse((socket_project / "codex_context").exists())

            if Path("/dev/null").exists():
                device_project = self.make_project(base / "device")
                device_binding = managed_workflow_binding(state_sha256=expected_digest)
                device_state = device_project / device_binding["state_relative_path"]
                device_state.parent.mkdir(parents=True)
                device_state.write_bytes(state_bytes)
                root_fd = os.open(device_project, snapshot_tool._directory_open_flags())
                real_open = os.open

                def substitute_final_device(
                    path: object,
                    flags: int,
                    *args: object,
                    **kwargs: object,
                ) -> int:
                    if path == "workflow-state.json":
                        return real_open("/dev/null", flags)
                    return real_open(path, flags, *args, **kwargs)

                try:
                    with mock.patch.object(
                        snapshot_tool.os,
                        "open",
                        side_effect=substitute_final_device,
                    ):
                        with self.assertRaisesRegex(
                            snapshot_tool.SnapshotError,
                            "regular file",
                        ):
                            snapshot_tool._verify_managed_workflow_state(
                                root_fd,
                                device_binding,
                            )
                finally:
                    os.close(root_fd)

    def test_managed_workflow_resume_revalidates_state_file_and_hash(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-resume-") as tmp:
            project = self.make_project(Path(tmp))
            state_relative_path = (
                "codex_artifact/aiskill-runtime/runs/run-managed-123456/"
                "workflows/wf-managed-123456/workflow-state.json"
            )
            state_path = project / state_relative_path
            state_path.parent.mkdir(parents=True)
            original = managed_workflow_state_bytes()
            state_path.write_bytes(original)
            binding = managed_workflow_binding(
                state_relative_path=state_relative_path,
                state_sha256=hashlib.sha256(original).hexdigest(),
            )
            create_snapshot(
                project,
                "task-managed-resume",
                {
                    **detailed_snapshot("managed resume"),
                    "managed_workflow": binding,
                },
            )

            state_path.write_bytes(
                managed_workflow_state_bytes(extra={"replacement_marker": True})
            )
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "SHA-256|state_sha256"):
                snapshot_tool.resume_snapshot(
                    project,
                    PROJECT_SLUG,
                    "task-managed-resume",
                )
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "SHA-256|state_sha256"):
                snapshot_tool.validate_snapshots(
                    project,
                    PROJECT_SLUG,
                    "task-managed-resume",
                )

            state_path.unlink()
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "does not exist"):
                snapshot_tool.resume_snapshot(
                    project,
                    PROJECT_SLUG,
                    "task-managed-resume",
                )

    def test_managed_workflow_state_must_remain_regular_and_bounded(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-state-bounds-") as tmp:
            project = self.make_project(Path(tmp))
            state_relative_path = managed_workflow_binding()["state_relative_path"]
            state_path = project / state_relative_path
            state_path.parent.mkdir(parents=True)
            original = managed_workflow_state_bytes()
            state_path.write_bytes(original)
            binding = managed_workflow_binding(
                state_relative_path=state_relative_path,
                state_sha256=hashlib.sha256(original).hexdigest(),
            )
            create_snapshot(
                project,
                "task-managed-bounds",
                {
                    **detailed_snapshot("managed bounds"),
                    "managed_workflow": binding,
                },
            )

            state_path.write_bytes(b"x" * (snapshot_tool.MAX_WORKFLOW_STATE_BYTES + 1))
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "exceeds"):
                snapshot_tool.resume_snapshot(
                    project,
                    PROJECT_SLUG,
                    "task-managed-bounds",
                )

            state_path.unlink()
            state_path.mkdir()
            with self.assertRaisesRegex(snapshot_tool.SnapshotError, "regular file|opened"):
                snapshot_tool.resume_snapshot(
                    project,
                    PROJECT_SLUG,
                    "task-managed-bounds",
                )

    @unittest.skipUnless(os.name == "posix", "direct dir_fd race probe is POSIX-specific")
    def test_managed_workflow_state_rejects_basename_swap_during_ancestor_revalidation(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-state-swap-") as tmp:
            project = self.make_project(Path(tmp))
            state_relative_path = managed_workflow_binding()["state_relative_path"]
            state_path = project / state_relative_path
            state_path.parent.mkdir(parents=True)
            original = managed_workflow_state_bytes()
            state_path.write_bytes(original)
            replacement_path = project / "replacement-workflow-state.json"
            replacement_path.write_bytes(
                managed_workflow_state_bytes(extra={"replacement_marker": True})
            )
            binding = managed_workflow_binding(
                state_relative_path=state_relative_path,
                state_sha256=hashlib.sha256(original).hexdigest(),
            )
            root_fd = os.open(project, snapshot_tool._directory_open_flags())
            original_revalidate = snapshot_tool._revalidate_open_directory
            directory_count = len(Path(state_relative_path).parts) - 1
            calls = 0

            def swap_during_final_revalidation(*args: object, **kwargs: object) -> None:
                nonlocal calls
                original_revalidate(*args, **kwargs)
                calls += 1
                if calls == directory_count + 1:
                    os.replace(replacement_path, state_path)

            try:
                with mock.patch.object(
                    snapshot_tool,
                    "_revalidate_open_directory",
                    side_effect=swap_during_final_revalidation,
                ):
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "identity changed|swapped",
                    ):
                        snapshot_tool._verify_managed_workflow_state(root_fd, binding)
            finally:
                os.close(root_fd)
            self.assertEqual(calls, directory_count * 2)

    @unittest.skipUnless(os.name == "posix", "direct dir_fd race probe is POSIX-specific")
    def test_managed_workflow_state_rejects_in_place_mutation_during_read(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-state-mutate-") as tmp:
            project = self.make_project(Path(tmp))
            binding = managed_workflow_binding()
            state_path = project / binding["state_relative_path"]
            state_path.parent.mkdir(parents=True)
            original = managed_workflow_state_bytes()
            replacement = original.replace(b'"running"', b'"stopped"')
            self.assertEqual(len(replacement), len(original))
            state_path.write_bytes(original)
            binding["state_sha256"] = hashlib.sha256(original).hexdigest()
            original_stat = state_path.stat()
            root_fd = os.open(project, snapshot_tool._directory_open_flags())
            real_read = os.read
            mutated = False

            def mutate_after_first_read(descriptor: int, length: int) -> bytes:
                nonlocal mutated
                chunk = real_read(descriptor, length)
                if chunk and not mutated:
                    mutated = True
                    state_path.write_bytes(replacement)
                    os.utime(
                        state_path,
                        ns=(
                            original_stat.st_atime_ns,
                            original_stat.st_mtime_ns + 1_000_000_000,
                        ),
                    )
                return chunk

            try:
                with mock.patch.object(
                    snapshot_tool.os,
                    "read",
                    side_effect=mutate_after_first_read,
                ):
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "changed while its SHA-256 was being verified",
                    ):
                        snapshot_tool._verify_managed_workflow_state(
                            root_fd,
                            binding,
                        )
            finally:
                os.close(root_fd)
            self.assertTrue(mutated)

    @unittest.skipUnless(os.name == "posix", "direct dir_fd race probe is POSIX-specific")
    def test_managed_workflow_state_closes_child_fd_when_revalidation_fails(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-state-fd-") as tmp:
            project = self.make_project(Path(tmp))
            binding = managed_workflow_binding()
            state_path = project / binding["state_relative_path"]
            state_path.parent.mkdir(parents=True)
            state_bytes = managed_workflow_state_bytes()
            state_path.write_bytes(state_bytes)
            binding["state_sha256"] = hashlib.sha256(state_bytes).hexdigest()
            root_fd = os.open(project, snapshot_tool._directory_open_flags())
            real_open = os.open
            captured_child_fds: list[int] = []

            def tracking_open(path: object, flags: int, *args: object, **kwargs: object) -> int:
                descriptor = real_open(path, flags, *args, **kwargs)
                if path == "codex_artifact":
                    captured_child_fds.append(descriptor)
                return descriptor

            try:
                with (
                    mock.patch.object(snapshot_tool.os, "open", side_effect=tracking_open),
                    mock.patch.object(
                        snapshot_tool,
                        "_revalidate_open_directory",
                        side_effect=snapshot_tool.SnapshotError("forced identity race"),
                    ),
                ):
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "forced identity race",
                    ):
                        snapshot_tool._verify_managed_workflow_state(
                            root_fd,
                            binding,
                        )
                self.assertEqual(len(captured_child_fds), 1)
                with self.assertRaises(OSError) as closed:
                    os.fstat(captured_child_fds[0])
                self.assertEqual(closed.exception.errno, errno.EBADF)
            finally:
                os.close(root_fd)

    def test_managed_workflow_state_requires_strict_json_and_matching_identity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-state-json-") as tmp:
            project = self.make_project(Path(tmp))
            state_relative_path = managed_workflow_binding()["state_relative_path"]
            state_path = project / state_relative_path
            state_path.parent.mkdir(parents=True)

            deep_value: object = 0
            for _ in range(snapshot_tool.MAX_JSON_DEPTH + 2):
                deep_value = [deep_value]
            malformed_states = {
                "malformed": b"{",
                "invalid-utf8": b"\xff",
                "duplicate": (
                    b'{"workflow_id":"wf-managed-123456",'
                    b'"workflow_id":"wf-managed-123456",'
                    b'"run_id":"run-managed-123456",'
                    b'"slice_id":"slice-managed-123456",'
                    b'"status":"running","completion_decision":"unverified"}'
                ),
                "nonfinite": (
                    b'{"workflow_id":"wf-managed-123456",'
                    b'"run_id":"run-managed-123456",'
                    b'"slice_id":"slice-managed-123456",'
                    b'"status":"running","completion_decision":"unverified","metric":NaN}'
                ),
                "too-deep": managed_workflow_state_bytes(extra={"nested": deep_value}),
                "too-many-nodes": managed_workflow_state_bytes(
                    extra={"nodes": [None] * snapshot_tool.MAX_JSON_NODES}
                ),
                "wrong-workflow": managed_workflow_state_bytes(workflow_id="wf-other"),
                "wrong-run": managed_workflow_state_bytes(run_id="run-other"),
                "wrong-slice": managed_workflow_state_bytes(slice_id="slice-other"),
            }
            for task_id, state_bytes in malformed_states.items():
                with self.subTest(task_id=task_id):
                    state_path.write_bytes(state_bytes)
                    binding = managed_workflow_binding(
                        state_sha256=hashlib.sha256(state_bytes).hexdigest(),
                    )
                    with self.assertRaises(snapshot_tool.SnapshotError):
                        create_snapshot(
                            project,
                            f"task-{task_id}",
                            {
                                **detailed_snapshot(task_id),
                                "managed_workflow": binding,
                            },
                        )

    def test_managed_workflow_terminal_snapshot_requires_terminal_runtime_state(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-managed-terminal-") as tmp:
            project = self.make_project(Path(tmp))
            state_relative_path = managed_workflow_binding()["state_relative_path"]
            state_path = project / state_relative_path
            state_path.parent.mkdir(parents=True)

            invalid_terminal_states = {
                "running": managed_workflow_state_bytes(),
                "decision-not-done": managed_workflow_state_bytes(
                    status="closed_done",
                    completion_decision="unverified",
                ),
            }
            for task_id, state_bytes in invalid_terminal_states.items():
                with self.subTest(task_id=task_id):
                    state_path.write_bytes(state_bytes)
                    binding = managed_workflow_binding(
                        state_sha256=hashlib.sha256(state_bytes).hexdigest(),
                    )
                    with self.assertRaisesRegex(
                        snapshot_tool.SnapshotError,
                        "closed_done|completion_decision=done",
                    ):
                        create_snapshot(
                            project,
                            f"terminal-{task_id}",
                            {
                                **detailed_snapshot(task_id, status="completed"),
                                "managed_workflow": binding,
                            },
                        )

            terminal_bytes = managed_workflow_state_bytes(
                status="closed_done",
                completion_decision="done",
            )
            state_path.write_bytes(terminal_bytes)
            terminal_binding = managed_workflow_binding(
                state_sha256=hashlib.sha256(terminal_bytes).hexdigest(),
            )
            completed = create_snapshot(
                project,
                "terminal-valid",
                {
                    **detailed_snapshot("terminal-valid", status="completed"),
                    "managed_workflow": terminal_binding,
                },
            )
            self.assertEqual(completed["revision"], 1)

            running_bytes = managed_workflow_state_bytes()
            state_path.write_bytes(running_bytes)
            cancelled = create_snapshot(
                project,
                "terminal-cancelled",
                {
                    **detailed_snapshot("terminal-cancelled", status="cancelled"),
                    "managed_workflow": managed_workflow_binding(
                        state_sha256=hashlib.sha256(running_bytes).hexdigest(),
                    ),
                },
            )
            self.assertEqual(cancelled["revision"], 1)

    def test_evidence_link_existing_symlink_ancestor_cannot_escape_project(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-evidence-link-") as tmp:
            base = Path(tmp)
            project = self.make_project(base)
            external = base / "external"
            external.mkdir()
            (external / "raw.log").write_text("raw", encoding="utf-8")
            make_directory_link(project / "codex_artifact", external)
            snapshot = {
                **detailed_snapshot("symlink-evidence"),
                "evidence_links": ["codex_artifact/raw.log"],
            }
            with self.assertRaisesRegex(
                snapshot_tool.SnapshotError, "symlink|reparse|evidence_links|escape"
            ):
                create_snapshot(project, "123456", snapshot)
            self.assertFalse((project / "codex_context").exists())

    def test_save_help_explains_cli_disabled_and_driver_api_contract(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(TOOL),
                "--implementation-root",
                "/tmp",
                "--project-slug",
                PROJECT_SLUG,
                "save",
                "--help",
            ],
            check=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            capture_output=True,
        )
        normalized_help = " ".join(completed.stdout.split())
        self.assertIn("--create", completed.stdout)
        self.assertIn("--expected-revision", completed.stdout)
        self.assertIn("--expected-digest", completed.stdout)
        self.assertIn("CLI save is disabled", normalized_help)
        self.assertIn("Python API", normalized_help)
        self.assertIn("admitted managed checkpoint driver", normalized_help)
        self.assertNotIn("Exclusive first save; fail", normalized_help)
        self.assertNotIn("CAS update:", normalized_help)
        self.assertIsNotNone(snapshot_tool.__doc__)
        assert snapshot_tool.__doc__ is not None
        normalized_doc = " ".join(snapshot_tool.__doc__.split())
        self.assertIn("CLI save is disabled", normalized_doc)
        self.assertIn("Python API", normalized_doc)
        self.assertNotIn("CLI ``save --create``", normalized_doc)

    def test_list_on_new_project_is_empty_and_does_not_create_context(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-empty-") as tmp:
            project = self.make_project(Path(tmp))
            listing = snapshot_tool.list_snapshots(project, PROJECT_SLUG)
            self.assertEqual(listing["task_count"], 0)
            self.assertIsNone(listing["latest_task_id"])
            self.assertFalse((project / "codex_context").exists())

    def test_complete_recovery_contract_accepts_detailed_structured_payload(self) -> None:
        normalized = snapshot_tool.validate_snapshot_payload(
            complete_recovery_snapshot("完整恢复"),
            "complete-recovery",
        )
        self.assertEqual(normalized["workspace_state"]["cwd"], ".")
        self.assertEqual(normalized["decisions"][0]["status"], "accepted")
        self.assertEqual(normalized["validation"]["results"][0]["exit_code"], -1)
        self.assertEqual(normalized["evidence_links"][0]["sha256"], "0" * 64)

    def test_legacy_minimal_payload_is_rejected_as_incomplete(self) -> None:
        with self.assertRaisesRegex(snapshot_tool.SnapshotError, "incomplete|missing|required"):
            snapshot_tool.validate_snapshot_payload(
                legacy_minimal_snapshot("旧版最小载荷"),
                "legacy-minimal",
            )

    def test_complete_schema_rejects_missing_recovery_facts_and_unbound_assignments(self) -> None:
        cases: dict[str, dict[str, object]] = {}

        missing_deliverables = complete_recovery_snapshot("missing-deliverables")
        del missing_deliverables["scope"]["deliverables"]  # type: ignore[index]
        cases["missing-deliverables"] = missing_deliverables

        missing_recent_action = complete_recovery_snapshot("missing-recent-action")
        del missing_recent_action["progress"]["recent_incomplete"]  # type: ignore[index]
        cases["missing-recent-action"] = missing_recent_action

        missing_head = complete_recovery_snapshot("missing-head")
        del missing_head["workspace_state"]["head"]  # type: ignore[index]
        cases["missing-head"] = missing_head

        decision_without_reason = complete_recovery_snapshot("decision-without-reason")
        decision_without_reason["decisions"] = [{"summary": "accept the design"}]
        cases["decision-without-reason"] = decision_without_reason

        changed_file_without_summary = complete_recovery_snapshot("changed-file-without-summary")
        changed_file_without_summary["changed_files"] = [
            {
                "path": "src/example.py",
                "ownership": "task-owned",
                "rollback_hint": "restore the prior revision",
            }
        ]
        cases["changed-file-without-summary"] = changed_file_without_summary

        validation_without_matrix = complete_recovery_snapshot("validation-without-matrix")
        del validation_without_matrix["validation"]["acceptance_matrix"]  # type: ignore[index]
        cases["validation-without-matrix"] = validation_without_matrix

        evidence_without_hash = complete_recovery_snapshot("evidence-without-hash")
        evidence_without_hash["evidence_links"] = [
            {
                "path": "codex_artifact/logs/test.log",
                "source_command": "python3 -m unittest",
                "conclusion": "pass",
            }
        ]
        cases["evidence-without-hash"] = evidence_without_hash

        assignment_without_runtime_identity = complete_recovery_snapshot(
            "assignment-without-runtime-identity"
        )
        assignment_without_runtime_identity["collaboration"] = {
            "active_assignments": [
                {
                    "assignment_id": "review-001",
                    "task": "review snapshot engine",
                    "status": "in_progress",
                    "summary": "reviewing",
                }
            ],
            "completed_assignments": [],
        }
        cases["assignment-without-runtime-identity"] = assignment_without_runtime_identity

        for task_id, payload in cases.items():
            with self.subTest(task_id=task_id):
                with self.assertRaisesRegex(
                    snapshot_tool.SnapshotError,
                    "incomplete|missing|required|runtime_agent_id|spawn_call_id",
                ):
                    snapshot_tool.validate_snapshot_payload(payload, task_id)

    def test_allowed_summary_fields_reject_embedded_credentials_and_bulk_raw_output(self) -> None:
        unsafe_values = (
            "password=hunter2",
            "Cookie: session=abc123",
            "Authorization: Basic dXNlcjpwYXNz",
            "xoxb-" + "1234567890-abcdefghij",
            "command output: " + ("x" * 12_000),
        )
        for index, value in enumerate(unsafe_values):
            with self.subTest(index=index):
                payload = detailed_snapshot(f"unsafe-{index}")
                payload["goal"] = value
                with self.assertRaisesRegex(
                    snapshot_tool.SnapshotError,
                    "credential|secret|raw|summary|output",
                ):
                    snapshot_tool.validate_snapshot_payload(payload, f"unsafe-{index}")

        short_summary = detailed_snapshot("short-output-summary")
        short_summary["goal"] = "command output: unit tests failed with exit code 1"
        snapshot_tool.validate_snapshot_payload(short_summary, "short-output-summary")

    def test_read_only_resume_list_validate_preserve_owned_orphan_temp(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-readonly-orphan-") as tmp:
            project = self.make_project(Path(tmp))
            saved = create_snapshot(project, "read-only", detailed_snapshot("read-only"))
            orphan = Path(saved["path"]).parent / ".current-context.crash.tmp"
            orphan.write_text("partial candidate", encoding="utf-8")
            original = orphan.read_bytes()

            resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG, "read-only")
            listing = snapshot_tool.list_snapshots(project, PROJECT_SLUG)
            validated = snapshot_tool.validate_snapshots(
                project,
                PROJECT_SLUG,
                "read-only",
            )

            self.assertEqual(resumed["status"], "ready")
            self.assertEqual(listing["status"], "ready")
            self.assertTrue(validated["valid"])
            self.assertTrue(orphan.is_file())
            self.assertEqual(orphan.read_bytes(), original)

    def test_disabled_cli_save_cannot_race_taskless_resume(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project-context-inventory-lock-") as tmp:
            project = self.make_project(Path(tmp))
            create_snapshot(project, "task-a", detailed_snapshot("A"))
            command = [
                sys.executable,
                "-X",
                "utf8",
                str(TOOL),
                "--implementation-root",
                str(project),
                "--project-slug",
                PROJECT_SLUG,
                "save",
                "--task-id",
                "task-b",
                "--create",
                "--snapshot-json",
                json.dumps(detailed_snapshot("B"), ensure_ascii=False),
            ]
            real_listdir = snapshot_tool._list_directory
            writer: subprocess.Popen[str] | None = None

            def race_listdir(path: object) -> list[str]:
                nonlocal writer
                entries = real_listdir(path)
                if writer is None:
                    writer = subprocess.Popen(
                        command,
                        cwd=tmp,
                        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                        text=True,
                        encoding="utf-8",
                        errors="strict",
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                    writer.wait(timeout=1.0)
                return entries

            with mock.patch.object(snapshot_tool, "_list_directory", side_effect=race_listdir):
                resumed = snapshot_tool.resume_snapshot(project, PROJECT_SLUG)

            self.assertEqual(resumed["task_id"], "task-a")
            assert writer is not None
            stdout, stderr = writer.communicate(timeout=5)
            self.assertEqual(writer.returncode, 2)
            self.assertIn("CLI save is disabled", stderr)
            self.assertFalse(
                (
                    project
                    / "codex_context"
                    / PROJECT_SLUG
                    / "tasks"
                    / "task-b"
                ).exists()
            )


if __name__ == "__main__":
    unittest.main()
