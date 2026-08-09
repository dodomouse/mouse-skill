#!/usr/bin/env python3
"""Self-test the read-only project resume alias against canonical v4 snapshots."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


SKILL_ROOT = Path(__file__).resolve().parent.parent
INSTALL_ROOT = SKILL_ROOT.parent
WRAPPER = SKILL_ROOT / "scripts" / "resume_task.py"
CANONICAL_RELATIVE = Path(
    "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/"
    "project_context_snapshot.py"
)
PREFLIGHT_BRIDGE_RELATIVE = Path(
    "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/"
    "wizard_resume_preflight_bridge.py"
)
CHECKPOINT_DRIVER_RELATIVE = Path(
    "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/"
    "wizard_context_checkpoint.py"
)
WORKFLOW_BRIDGE_RELATIVE = Path(
    "wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py"
)
ROUTE_ENGINE_RELATIVE = Path("scripts/wuyong_route_engine.py")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def poison_environment() -> dict[str, str]:
    environment = dict(os.environ)
    poison_root = Path(tempfile.gettempdir()) / "wuyong-task-resume-poison"
    environment["HOME"] = str(poison_root / "home")
    environment["CODEX_HOME"] = str(poison_root / "codex-home")
    environment["TASK_CONTEXT_ROOT"] = str(poison_root / "task-context")
    environment["WUYONG_TASK_CONTEXT_ROOT"] = str(poison_root / "wuyong-task-context")
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    return environment


def run_command(
    command: list[str],
    *,
    cwd: Path,
    timeout: float = 20,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        env=poison_environment(),
        timeout=timeout,
    )


def run_json(
    command: list[str],
    *,
    cwd: Path,
    expected_returncode: int = 0,
) -> dict[str, Any]:
    result = run_command(command, cwd=cwd)
    check(
        result.returncode == expected_returncode,
        (
            f"command returned {result.returncode}, expected {expected_returncode}: "
            f"{' '.join(command)}\nstdout={result.stdout}\nstderr={result.stderr}"
        ),
    )
    stream = result.stdout if expected_returncode == 0 else result.stderr
    try:
        payload = json.loads(stream)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"command did not emit JSON: {' '.join(command)}\n"
            f"stdout={result.stdout}\nstderr={result.stderr}"
        ) from exc
    check(isinstance(payload, dict), "command JSON output must be an object")
    return payload


def run_wrapper(
    wrapper: Path,
    implementation_root: Path | str,
    project_slug: str | None,
    *arguments: str,
    install_root: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    target = wrapper
    if install_root is not None:
        target = install_root / "wuyong-task-resume" / "scripts" / "resume_task.py"
    command = [
        sys.executable,
        str(target),
        "--implementation-root",
        str(implementation_root),
    ]
    if project_slug is not None:
        command.extend(("--project-slug", project_slug))
    command.extend(arguments)
    return run_command(command, cwd=Path.cwd())


def make_fake_install(temp_root: Path) -> tuple[Path, Path]:
    install_root = temp_root / "skills"
    wrapper_dir = install_root / "wuyong-task-resume" / "scripts"
    wrapper_dir.mkdir(parents=True)
    shutil.copy2(WRAPPER, wrapper_dir / "resume_task.py")

    canonical = install_root / CANONICAL_RELATIVE
    canonical.parent.mkdir(parents=True)
    canonical.write_text(
        """import json, sys
args = sys.argv[1:]
if 'resume' in args:
    root = args[args.index('--implementation-root') + 1]
    task_id = args[args.index('--task-id') + 1] if '--task-id' in args else 'latest-task'
    print(json.dumps({
        'status': 'ready', 'task_id': task_id, 'revision': 1, 'digest': 'a' * 64,
        'implementation_root': root, 'delegated_arguments': args,
        'workspace_reconciliation': {'changed_paths': []},
        'wizard_preflight': {
            'verification_execution_status': 'not_run',
            'workspace_baseline': {'repo_root': root},
            'affected_verification_plan': {'commands': ['python -m unittest'], 'execution_status': 'not_run'},
        },
    }))
else:
    print(json.dumps(args))
""",
        encoding="utf-8",
    )
    bridge = install_root / PREFLIGHT_BRIDGE_RELATIVE
    bridge.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(INSTALL_ROOT / PREFLIGHT_BRIDGE_RELATIVE, bridge)
    return install_root, canonical


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def managed_route() -> dict[str, Any]:
    route = run_json(
        [
            sys.executable,
            str(INSTALL_ROOT / ROUTE_ENGINE_RELATIVE),
            "--user-text",
            "$wuyong-workflow-runtime",
        ],
        cwd=INSTALL_ROOT,
    )
    check(
        route.get("primary_route_id") == "managed-workflow",
        "route primary id is not managed-workflow",
    )
    check(route.get("execution_mode") == "managed-workflow", "route is not managed")
    check(route.get("workflow_control_required") is True, "workflow gate is missing")
    check(route.get("task_persistence_required") is True, "persistence gate is missing")
    for retired in (
        "execution_decision",
        "required_contract_fields",
        "workflow_control_gate_status",
        "authorization_source",
        "authorization_scope",
    ):
        check(retired not in route, f"retired route field restored: {retired}")
    return route


def managed_admission_contract(admission_id: str) -> dict[str, Any]:
    return {
        "admission_id": admission_id,
        "primary_goal": "验证项目本地只读恢复别名",
        "primary_output": "canonical v4 current snapshot",
        "allowed_reads": ["codex_context"],
        "allowed_writes": [],
        "allowed_files": [],
        "no_touch": [".git"],
        "max_change_budget": "readonly",
        "verification_command": "bash wuyong-task-resume/scripts/self-test.sh",
        "done_when": "别名恢复通过",
        "stop_when": "任一项目、任务或安全绑定失败",
        "evidence_required": ["selftest result"],
        "policy_decision": {"decision": "allow"},
    }


def workflow_intent() -> dict[str, Any]:
    return {
        "task_kind": "code-analysis",
        "readonly": True,
        "independent_work_unit_count": 2,
        "materialized_work_units": [
            {
                "work_unit_id": "read-current-snapshot",
                "depends_on": [],
                "allowed_paths": ["codex_context"],
                "no_touch_paths": [".git"],
                "acceptance": ["canonical current snapshot is read securely"],
                "verification": ["snapshot integrity and CAS bindings validate"],
                "owner": "resume-selftest",
                "budget": "read-only",
                "resource_class": "readonly",
                "status": "ready",
            },
            {
                "work_unit_id": "verify-resume-alias",
                "depends_on": ["read-current-snapshot"],
                "allowed_paths": ["codex_context"],
                "no_touch_paths": [".git"],
                "acceptance": ["alias returns the exact current revision"],
                "verification": ["resume alias integration self-test passes"],
                "owner": "resume-selftest",
                "budget": "read-only",
                "resource_class": "readonly",
                "status": "blocked",
            },
        ],
    }


def checkpoint_candidate(
    task_id: str,
    *,
    current_step: str,
    goal: str = "验证工程本地 canonical v4 恢复",
) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "goal": goal,
        "status": "in_progress",
        "phase": "execution",
        "route": "managed-workflow",
        "scope": {
            "allowed_root": ".",
            "allowed_files": ["README.md"],
            "forbidden_files": [".git"],
            "original_request": "从当前工程安全恢复 Wizard 任务",
            "deliverables": ["已校验的 project-local resume payload"],
            "acceptance_criteria": ["alias 返回唯一 current snapshot"],
            "out_of_scope": ["alias 写入", "全局 fallback", "原生 session 迁移"],
        },
        "done_conditions": [
            {"summary": "alias 返回当前 revision", "status": "pending"}
        ],
        "progress": {
            "completed_steps": ["Managed checkpoint admission 已建立"],
            "current_step": current_step,
            "pending_steps": ["通过只读 alias 恢复"],
            "recent_success": "canonical v4 snapshot 已由 checkpoint driver 保存",
            "recent_incomplete": "alias 尚未读取本 revision",
        },
        "decisions": [
            {
                "summary": "只从当前工程读取唯一快照",
                "reason": "避免跨工程和全局状态回退",
                "status": "accepted",
            }
        ],
        "assumptions": [
            {
                "summary": "implementation root 与 project slug 已显式绑定",
                "validation": "checkpoint admission 和 snapshot envelope 均校验绑定",
            }
        ],
        "authorization": {
            "writes": "checkpoint driver temporary self-test project only",
            "commit": False,
            "push": False,
            "source": "resume alias integration self-test",
        },
        "workspace_state": {
            "cwd": ".",
            "repo_root": ".",
            "branch": "self-test",
            "head": "0123456789abcdef0123456789abcdef01234567",
            "dirty": False,
            "status_summary": "temporary project contains only self-test state",
            "unrelated_dirty_changes": [],
            "generated_unreviewed": [],
            "rollback_notes": "remove the temporary directory",
        },
        "changed_files": [],
        "validation": {
            "status": "partial",
            "commands": ["bash wuyong-task-resume/scripts/self-test.sh"],
            "results": [
                {
                    "command": "checkpoint driver exclusive create or CAS",
                    "status": "pass",
                    "exit_code": 0,
                    "summary": "canonical v4 fixture was saved through the admitted driver",
                }
            ],
            "acceptance_matrix": [
                {
                    "criterion": "alias returns the exact current snapshot",
                    "status": "pending",
                    "summary": "read-only wrapper invocation is the next action",
                }
            ],
            "completion_decision": "not_ready",
            "pending": ["resume through the alias"],
        },
        "blockers": [],
        "risks": [],
        "next_actions": [
            {
                "summary": "resume through the alias",
                "owner": "resume alias self-test",
                "status": "pending",
            }
        ],
        "collaboration": {
            "active_assignments": [],
            "completed_assignments": [],
            "failed_assignments": [],
            "coordination": "single deterministic self-test process",
            "effective_agents": 0,
        },
        "evidence_links": [],
    }


def create_admission(
    *,
    fixture_root: Path,
    implementation_root: Path,
    project_slug: str,
    task_id: str,
    workflow_bridge: Path,
) -> tuple[dict[str, Any], str]:
    admission_id = f"admission-{task_id}"
    admission_contract_path = fixture_root / f"{task_id}-managed-admission.json"
    intent_path = fixture_root / f"{task_id}-intent.json"
    route_path = fixture_root / f"{task_id}-route.json"
    write_json(admission_contract_path, managed_admission_contract(admission_id))
    write_json(intent_path, workflow_intent())
    write_json(route_path, managed_route())
    admission = run_json(
        [
            sys.executable,
            str(workflow_bridge),
            "--format",
            "json",
            "admit-route",
            "--admission-contract",
            str(admission_contract_path),
            "--intent",
            str(intent_path),
            "--route-packet",
            str(route_path),
            "--implementation-root",
            str(implementation_root),
            "--project-slug",
            project_slug,
            "--task-id",
            task_id,
        ],
        cwd=implementation_root,
    )
    check(
        admission.get("workflow_control_decision", {}).get("status")
        == "contract-required",
        f"fixture admission was not contract-required: {admission}",
    )
    return admission, admission_id


def write_workflow_state(
    implementation_root: Path,
    *,
    task_id: str,
    slice_id: str,
) -> tuple[str, str]:
    run_id = f"run-{task_id}"
    workflow_id = f"workflow-{task_id}"
    relative = (
        "codex_artifact/aiskill-runtime/runs/"
        f"{run_id}/workflows/{workflow_id}/workflow-state.json"
    )
    path = implementation_root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        path,
        {
            "workflow_id": workflow_id,
            "run_id": run_id,
            "slice_id": slice_id,
            "status": "running",
        },
    )
    return relative, hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoint_v4(
    *,
    fixture_root: Path,
    implementation_root: Path,
    project_slug: str,
    task_id: str,
    current_step: str,
    workflow_bridge: Path,
    checkpoint_driver: Path,
    expected_revision: int | None = None,
    expected_digest: str | None = None,
    goal: str = "验证工程本地 canonical v4 恢复",
) -> dict[str, Any]:
    admission, admission_id = create_admission(
        fixture_root=fixture_root,
        implementation_root=implementation_root,
        project_slug=project_slug,
        task_id=task_id,
        workflow_bridge=workflow_bridge,
    )
    state_relative_path, state_sha256 = write_workflow_state(
        implementation_root,
        task_id=task_id,
        slice_id=admission_id,
    )
    command = [
        sys.executable,
        str(checkpoint_driver),
        "--implementation-root",
        str(implementation_root),
        "--project-slug",
        project_slug,
        "--route-json",
        json.dumps(managed_route(), ensure_ascii=False),
        "--admission-json",
        json.dumps(admission, ensure_ascii=False),
        "--event",
        "resume-alias-selftest",
        "--task-id",
        task_id,
        "--state-relative-path",
        state_relative_path,
        "--state-sha256",
        state_sha256,
        "--snapshot-json",
        json.dumps(
            checkpoint_candidate(task_id, current_step=current_step, goal=goal),
            ensure_ascii=False,
        ),
    ]
    if expected_revision is not None or expected_digest is not None:
        check(
            expected_revision is not None and expected_digest is not None,
            "checkpoint update requires both revision and digest",
        )
        command.extend(
            (
                "--expected-revision",
                str(expected_revision),
                "--expected-digest",
                expected_digest,
            )
        )
    return run_json(command, cwd=implementation_root)


def test_wrapper_delegation_and_boundaries() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-task-resume-unit-") as raw_temp:
        temp_root = Path(raw_temp)
        project = temp_root / "project"
        (project / "codex_context").mkdir(parents=True)
        install_root, canonical = make_fake_install(temp_root)

        resumed = run_wrapper(
            WRAPPER,
            project.resolve(),
            "project-alpha",
            "resume",
            "--task-id",
            "task-alpha",
            install_root=install_root,
        )
        check(resumed.returncode == 0, f"resume delegation failed: {resumed.stderr}")
        resumed_payload = json.loads(resumed.stdout)
        check(
            resumed_payload["delegated_arguments"]
            == [
                "--implementation-root",
                str(project.resolve()),
                "--project-slug",
                "project-alpha",
                "resume",
                "--task-id",
                "task-alpha",
            ],
            f"unexpected resume arguments: {resumed.stdout}",
        )
        check(
            resumed_payload["wizard_preflight_execution"]["status"]
            == "ready_for_wizard_execution",
            "fake delegation did not invoke the canonical Wizard preflight bridge",
        )

        for command in ("list", "validate"):
            delegated = run_wrapper(
                WRAPPER,
                project.resolve(),
                "project-alpha",
                command,
                install_root=install_root,
            )
            check(
                delegated.returncode == 0,
                f"{command} delegation failed: {delegated.stderr}",
            )
            check(
                json.loads(delegated.stdout)[-1] == command,
                f"{command} was not delegated",
            )

        missing_slug = run_wrapper(
            WRAPPER,
            project.resolve(),
            None,
            "resume",
            install_root=install_root,
        )
        check(missing_slug.returncode == 2, "missing project slug was accepted")

        relative = run_wrapper(
            WRAPPER,
            "relative-project",
            "project-alpha",
            "resume",
            install_root=install_root,
        )
        check(relative.returncode == 3, "relative implementation root was accepted")
        check(
            "implementation_root_must_be_absolute" in relative.stderr,
            "relative-root failure reason missing",
        )

        missing_context = temp_root / "missing-context"
        missing_context.mkdir()
        absent = run_wrapper(
            WRAPPER,
            missing_context.resolve(),
            "project-alpha",
            "resume",
            install_root=install_root,
        )
        check(absent.returncode == 3, "missing codex_context was accepted")
        check(
            "project_codex_context_not_found" in absent.stderr,
            "missing-context reason missing",
        )

        if hasattr(os, "symlink"):
            escaped_project = temp_root / "escaped-project"
            outside = temp_root / "outside-context"
            escaped_project.mkdir()
            outside.mkdir()
            try:
                (escaped_project / "codex_context").symlink_to(
                    outside,
                    target_is_directory=True,
                )
            except OSError:
                pass
            else:
                escaped = run_wrapper(
                    WRAPPER,
                    escaped_project.resolve(),
                    "project-alpha",
                    "resume",
                    install_root=install_root,
                )
                check(
                    escaped.returncode == 3,
                    "escaping codex_context symlink was accepted",
                )
                check(
                    "project_codex_context_escapes_implementation_root"
                    in escaped.stderr,
                    "escaping-symlink reason missing",
                )

        canonical.unlink()
        missing_tool = run_wrapper(
            WRAPPER,
            project.resolve(),
            "project-alpha",
            "resume",
            install_root=install_root,
        )
        check(missing_tool.returncode == 4, "missing canonical tool was accepted")
        check(
            "sibling_wizard_snapshot_tool_missing" in missing_tool.stderr,
            "missing canonical tool reason missing",
        )


def test_real_v4_resume() -> None:
    canonical = INSTALL_ROOT / CANONICAL_RELATIVE
    checkpoint_driver = INSTALL_ROOT / CHECKPOINT_DRIVER_RELATIVE
    workflow_bridge = INSTALL_ROOT / WORKFLOW_BRIDGE_RELATIVE
    for path in (canonical, checkpoint_driver, workflow_bridge):
        check(path.is_file(), f"missing sibling integration tool: {path}")

    with tempfile.TemporaryDirectory(
        prefix="wuyong-task-resume-integration-"
    ) as raw_temp:
        fixture_root = Path(raw_temp).resolve()
        project = fixture_root / "project"
        project.mkdir()
        project_slug = "project-alpha"
        task_id = "task-alpha"

        created = checkpoint_v4(
            fixture_root=fixture_root,
            implementation_root=project,
            project_slug=project_slug,
            task_id=task_id,
            current_step="first checkpoint",
            workflow_bridge=workflow_bridge,
            checkpoint_driver=checkpoint_driver,
        )
        check(created.get("revision") == 1, "driver did not create revision 1")
        check(
            created.get("checkpoint_driver_schema")
            == "wuyong-wizard-context-checkpoint/v3",
            "fixture did not use the canonical checkpoint driver",
        )

        updated = checkpoint_v4(
            fixture_root=fixture_root,
            implementation_root=project,
            project_slug=project_slug,
            task_id=task_id,
            current_step="second checkpoint",
            workflow_bridge=workflow_bridge,
            checkpoint_driver=checkpoint_driver,
            expected_revision=int(created["revision"]),
            expected_digest=str(created["digest"]),
        )
        check(updated.get("revision") == 2, "driver did not create revision 2")

        snapshot_path = Path(str(updated["path"]))
        before_bytes = snapshot_path.read_bytes()
        before_files = sorted(
            path.relative_to(project).as_posix()
            for path in project.rglob("*")
            if path.is_file()
        )

        resumed = run_wrapper(
            WRAPPER,
            project.resolve(),
            project_slug,
            "resume",
            "--task-id",
            task_id,
        )
        check(resumed.returncode == 0, f"real alias resume failed: {resumed.stderr}")
        resume_result = json.loads(resumed.stdout)
        check(resume_result["status"] == "ready", "alias did not return ready")
        check(resume_result["project_slug"] == project_slug, "project slug drifted")
        check(resume_result["revision"] == 2, "alias returned an obsolete revision")
        check(
            resume_result["snapshot"]["progress"]["current_step"]
            == "second checkpoint",
            "alias returned obsolete snapshot content",
        )
        check(
            resume_result["resume_source"]
            == "implementation_root/codex_context/project_slug/tasks",
            "alias used a non-project resume source",
        )

        listed = run_wrapper(
            WRAPPER,
            project.resolve(),
            project_slug,
            "list",
        )
        check(listed.returncode == 0, f"real alias list failed: {listed.stderr}")
        listing = json.loads(listed.stdout)
        check(listing["task_count"] == 1, "list did not return one current task")

        validated = run_wrapper(
            WRAPPER,
            project.resolve(),
            project_slug,
            "validate",
            "--task-id",
            task_id,
        )
        check(
            validated.returncode == 0,
            f"real alias validate failed: {validated.stderr}",
        )
        check(json.loads(validated.stdout)["valid"] is True, "validate was not valid")

        after_files = sorted(
            path.relative_to(project).as_posix()
            for path in project.rglob("*")
            if path.is_file()
        )
        check(snapshot_path.read_bytes() == before_bytes, "alias rewrote current snapshot")
        check(after_files == before_files, "alias created or removed project files")

        invalid_slug = run_wrapper(
            WRAPPER,
            project.resolve(),
            "../other-project",
            "resume",
            "--task-id",
            task_id,
        )
        check(invalid_slug.returncode != 0, "invalid project slug was accepted")
        check(
            "project_slug" in invalid_slug.stderr,
            "invalid project slug reason missing",
        )

        cli_save = run_command(
            [
                sys.executable,
                str(canonical),
                "--implementation-root",
                str(project),
                "--project-slug",
                project_slug,
                "save",
                "--task-id",
                "forbidden-save",
                "--create",
                "--snapshot-json",
                "{}",
            ],
            cwd=project,
        )
        check(cli_save.returncode != 0, "canonical CLI save was unexpectedly enabled")
        check(
            "CLI save is disabled" in cli_save.stderr,
            "canonical CLI save rejection reason missing",
        )

    with tempfile.TemporaryDirectory(
        prefix="wuyong-task-resume-selection-"
    ) as raw_temp:
        fixture_root = Path(raw_temp).resolve()
        project = fixture_root / "project"
        project.mkdir()
        project_slug = "selection-project"

        checkpoint_v4(
            fixture_root=fixture_root,
            implementation_root=project,
            project_slug=project_slug,
            task_id="task-one",
            current_step="only unfinished task",
            workflow_bridge=workflow_bridge,
            checkpoint_driver=checkpoint_driver,
        )
        unique = run_wrapper(
            WRAPPER,
            project.resolve(),
            project_slug,
            "resume",
        )
        check(unique.returncode == 0, f"unique selection failed: {unique.stderr}")
        check(
            json.loads(unique.stdout)["task_id"] == "task-one",
            "omitted task id did not select the sole unfinished task",
        )

        checkpoint_v4(
            fixture_root=fixture_root,
            implementation_root=project,
            project_slug=project_slug,
            task_id="task-two",
            current_step="second unfinished task",
            workflow_bridge=workflow_bridge,
            checkpoint_driver=checkpoint_driver,
        )
        dominated = run_wrapper(
            WRAPPER,
            project.resolve(),
            project_slug,
            "resume",
        )
        check(
            dominated.returncode == 0,
            f"multiple unfinished tasks were not deterministically selected: {dominated.stderr}",
        )
        dominated_payload = json.loads(dominated.stdout)
        check(
            dominated_payload["task_id"] == "task-two",
            f"latest valid incomplete snapshot did not dominate: {dominated_payload}",
        )
        check(
            dominated_payload["selection_reason"] == "latest_valid_incomplete_snapshot",
            f"deterministic selection reason missing: {dominated_payload}",
        )
        check(
            dominated_payload["workspace_reconciliation"]["requires_user_decision"] is False,
            f"workspace reconciliation requested user input: {dominated_payload}",
        )
        check(
            dominated_payload["wizard_preflight"]["verification_execution_status"] == "not_run",
            f"resume preflight falsely claimed verification execution: {dominated_payload}",
        )
        check(
            "workspace_baseline" in dominated_payload["wizard_preflight"],
            f"resume preflight did not consume the refreshed workspace baseline: {dominated_payload}",
        )
        execution = dominated_payload.get("wizard_preflight_execution")
        check(isinstance(execution, dict), "Resume alias did not invoke the Wizard preflight bridge")
        check(
            execution.get("status") == "ready_for_wizard_execution",
            f"Wizard resume execution contract is not ready: {execution}",
        )
        check(
            execution.get("verification_execution_status") == "not_run",
            f"Resume bridge falsely claimed verification execution: {execution}",
        )
        check(
            bool(execution.get("affected_verification_actions")),
            f"Resume bridge did not produce executable verification actions: {execution}",
        )
        check(
            isinstance(execution.get("checkpoint_update_action"), dict),
            f"Resume bridge did not produce a checkpoint update action: {execution}",
        )

        checkpoint_v4(
            fixture_root=fixture_root,
            implementation_root=project,
            project_slug=project_slug,
            task_id="task-other-goal",
            current_step="different business outcome",
            goal="publish an unrelated release artifact",
            workflow_bridge=workflow_bridge,
            checkpoint_driver=checkpoint_driver,
        )
        ambiguous = run_wrapper(WRAPPER, project.resolve(), project_slug, "resume")
        check(ambiguous.returncode == 0, f"ambiguity discovery failed: {ambiguous.stderr}")
        ambiguous_payload = json.loads(ambiguous.stdout)
        check(
            ambiguous_payload.get("status") == "needs_user_decision",
            f"latest mismatched goal was selected without evidence: {ambiguous_payload}",
        )
        check(
            ambiguous_payload.get("reason")
            == "equally_trusted_resume_candidates_have_distinct_business_outcomes",
            f"resume ambiguity reason is not deterministic: {ambiguous_payload}",
        )


def test_real_checkpoint_rejects_policy_tamper() -> None:
    checkpoint_driver = INSTALL_ROOT / CHECKPOINT_DRIVER_RELATIVE
    workflow_bridge = INSTALL_ROOT / WORKFLOW_BRIDGE_RELATIVE
    with tempfile.TemporaryDirectory(
        prefix="wuyong-task-resume-negative-integration-"
    ) as raw_temp:
        fixture_root = Path(raw_temp).resolve()
        project = fixture_root / "project"
        project.mkdir()
        project_slug = "negative-project"
        task_id = "negative-task"
        admission, _ = create_admission(
            fixture_root=fixture_root,
            implementation_root=project,
            project_slug=project_slug,
            task_id=task_id,
            workflow_bridge=workflow_bridge,
        )
        tampered_route = managed_route()
        policy = tampered_route.get("policy_decision")
        check(isinstance(policy, dict), "real route policy is not an object")
        policy["decision"] = "block"
        rejected = run_command(
            [
                sys.executable,
                str(checkpoint_driver),
                "--implementation-root",
                str(project),
                "--project-slug",
                project_slug,
                "--route-json",
                json.dumps(tampered_route, ensure_ascii=False),
                "--admission-json",
                json.dumps(admission, ensure_ascii=False),
                "--event",
                "policy-tamper-selftest",
                "--task-id",
                task_id,
            ],
            cwd=project,
        )
        check(rejected.returncode == 3, "tampered route was not policy-blocked")
        check(
            "route-policy-decision-not-allow" in rejected.stderr,
            f"tampered route rejection reason missing: {rejected.stderr}",
        )
        check(not (project / "codex_context").exists(), "rejection created context")
        check(not (project / "codex_artifact").exists(), "rejection created artifact")


def main() -> int:
    required = [
        SKILL_ROOT / "SKILL.md",
        SKILL_ROOT / "VERSION",
        SKILL_ROOT / "skill.capability.json",
        SKILL_ROOT / "agents" / "openai.yaml",
        WRAPPER,
        SKILL_ROOT / "scripts" / "install.sh",
        SKILL_ROOT / "scripts" / "install.ps1",
        SKILL_ROOT / "scripts" / "self-test.sh",
        SKILL_ROOT / "scripts" / "self-test.ps1",
        SKILL_ROOT / "scripts" / "linux" / "install.sh",
        SKILL_ROOT / "scripts" / "linux" / "self-test.sh",
        SKILL_ROOT / "scripts" / "macos" / "install.sh",
        SKILL_ROOT / "scripts" / "macos" / "self-test.sh",
        SKILL_ROOT / "scripts" / "windows" / "install.ps1",
        SKILL_ROOT / "scripts" / "windows" / "self-test.ps1",
    ]
    for path in required:
        check(path.is_file(), f"missing required file: {path}")

    source = WRAPPER.read_text(encoding="utf-8")
    for forbidden in (
        "Path.home(",
        ".expanduser(",
        "os.environ",
        "CODEX_HOME",
        "TASK_CONTEXT_ROOT",
        '".wuyong"',
    ):
        check(
            forbidden not in source,
            f"wrapper contains forbidden global fallback: {forbidden}",
        )
    check("--project-slug" in source, "wrapper does not require project_slug")

    test_wrapper_delegation_and_boundaries()
    test_real_v4_resume()
    test_real_checkpoint_rejects_policy_tamper()
    print("PASS: wuyong-task-resume canonical v4 read-only alias contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
