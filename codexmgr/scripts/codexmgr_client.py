#!/usr/bin/env python3
"""JSON CLI for the local Codex Manager runtime database."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.services import runtime_db  # noqa: E402
from codexmgr.services.safety import SafetyError  # noqa: E402

RESOURCE_CLASS_HELP = "allowed: " + ", ".join(sorted(runtime_db.HABIT_RESOURCE_CLASS_VALUES))


def emit(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def parse_json_arg(value: str, *, default: Any) -> Any:
    if not value:
        return default
    data = json.loads(value)
    runtime_db.scan_metadata(data)
    return data


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--task-context-root", default=argparse.SUPPRESS)
    parser.add_argument("--database", "--codexmgr-db", dest="database_path", default=argparse.SUPPRESS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local-only Codex Manager SQLite client")
    add_common(parser)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init-db")
    add_common(p)

    p = sub.add_parser("register-process")
    add_common(p)
    p.add_argument("--role", default="worker")
    p.add_argument("--status", default="registered")
    p.add_argument("--wizard-enabled", type=int, default=0)
    p.add_argument("--habit-enabled", type=int, default=0)
    p.add_argument("--habit-mode", default="")
    p.add_argument("--habit-profile", choices=("lite", "full", "ultra"), default="")
    p.add_argument("--supervisor-enabled", type=int, default=0)
    p.add_argument("--cwd", default="")
    p.add_argument("--implementation-root", default="")
    p.add_argument("--context-root", default="")
    p.add_argument("--artifact-root", default="")
    p.add_argument("--knowledge-root", default="")
    p.add_argument("--display-name", default="")
    p.add_argument("--parent-process-id", default="")
    p.add_argument("--capabilities-json", default="")
    p.add_argument("--runtime-json", default="")
    p.add_argument("--capture-git-env", action="store_true")

    p = sub.add_parser("heartbeat")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--status", required=True)
    p.add_argument("--progress-percent", type=int)
    p.add_argument("--task-progress", default="")
    p.add_argument("--current-progress", default="")
    p.add_argument("--queue-id", default="")
    p.add_argument("--task-no", default="")
    p.add_argument("--run-id", default="")

    p = sub.add_parser("append-task")
    add_common(p)
    p.add_argument("--title", default="")
    p.add_argument("--description", required=True)
    p.add_argument("--priority", type=int, default=50)
    p.add_argument("--source", default="codexmgr")
    p.add_argument("--target-process-id", default="")
    p.add_argument("--target-role", default="")
    p.add_argument("--target-habit-mode", default="")
    p.add_argument("--target-habit-profile", choices=("lite", "full", "ultra"), default="")
    p.add_argument("--task-no", default="")
    p.add_argument("--created-by-process-id", default="")
    p.add_argument("--created-by-user", default="")
    p.add_argument("--allowed-paths-json", default="")
    p.add_argument("--no-touch-paths-json", default="")
    p.add_argument("--acceptance-json", default="")
    p.add_argument("--payload-json", default="")

    p = sub.add_parser("reserve-next")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--lease-ttl-seconds", type=int, default=1800)

    p = sub.add_parser("mark-running")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--queue-id", required=True)
    p.add_argument("--run-id", required=True)

    p = sub.add_parser("write-progress")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--queue-id", default="")
    p.add_argument("--task-progress", required=True)
    p.add_argument("--current-progress", required=True)
    p.add_argument("--progress-percent", type=int)
    p.add_argument("--task-no", default="")
    p.add_argument("--run-id", default="")
    p.add_argument("--habit-run-id", default="")
    p.add_argument("--stage", default="progress")
    p.add_argument("--details-json", default="")

    p = sub.add_parser("write-result")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--queue-id", default="")
    p.add_argument("--outcome", required=True)
    p.add_argument("--summary", required=True)
    p.add_argument("--title", default="")
    p.add_argument("--verification-status", default="")
    p.add_argument("--completion-decision", default="")
    p.add_argument("--review-status", default="")
    p.add_argument("--task-no", default="")
    p.add_argument("--run-id", default="")
    p.add_argument("--context-links-json", default="")
    p.add_argument("--artifact-links-json", default="")
    p.add_argument("--evidence-json", default="")
    p.add_argument("--metrics-json", default="")

    p = sub.add_parser("create-habit-run")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--mode", required=True, choices=("wuyong-habit", "lite", "full", "ultra", "wuyong-habit-lite", "wuyong-habit-full", "wuyong-habit-ultra"))
    p.add_argument("--habit-profile", choices=("lite", "full", "ultra"), default="")
    p.add_argument("--agent-floor", type=int, help="deprecated compatibility observation; not an admission floor")
    p.add_argument("--target-agents", type=int, help="deprecated compatibility observation; not a scheduling target")
    p.add_argument("--task-agent-ceiling", type=int, help="deprecated compatibility observation; not a scheduling ceiling")
    p.add_argument("--adaptive-concurrency", default="true", choices=("true", "false"), help="deprecated compatibility observation")
    p.add_argument("--real-parallel-required", action="store_true")
    p.add_argument("--concurrency-plan-json", default="")
    p.add_argument("--concurrency-state-json", default="")
    p.add_argument("--task-no", default="")
    p.add_argument("--run-id", default="")
    p.add_argument("--status", default="activating")
    p.add_argument("--agent-spawn-status", default="pending")
    p.add_argument("--spawned-agent-count", type=int, default=0)

    p = sub.add_parser("add-habit-agent")
    add_common(p)
    p.add_argument("--habit-run-id", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--process-id", default="")
    p.add_argument("--runtime-agent-id", default="")
    p.add_argument("--spawn-call-id", default="")
    p.add_argument("--assignment-id", default="")
    p.add_argument("--work-unit-id", default="")
    p.add_argument("--owned-paths-json", default="")
    p.add_argument("--dependencies-json", default="")
    p.add_argument("--acceptance-json", default="")
    p.add_argument("--integration-owner", default="")
    p.add_argument("--result-reference", default="")
    p.add_argument("--scope", default="")
    p.add_argument("--scope-key", default="")
    p.add_argument("--parallel-group", default="")
    p.add_argument("--resource-class", default="readonly", help=RESOURCE_CLASS_HELP)
    p.add_argument("--candidate-id", default="")
    p.add_argument("--worktree-id", default="")
    p.add_argument("--dedupe-key", default="")
    p.add_argument("--status", default="spawned")
    p.add_argument("--one-line-result", default="")
    p.add_argument("--evidence-json", default="")

    p = sub.add_parser("complete-habit-agent")
    add_common(p)
    p.add_argument("--habit-agent-id", required=True)
    p.add_argument("--result-reference", required=True)
    p.add_argument("--one-line-result", default="")
    p.add_argument("--evidence-json", default="")

    p = sub.add_parser("update-habit-run")
    add_common(p)
    p.add_argument("--habit-run-id", required=True)
    p.add_argument("--status", default="")
    p.add_argument("--agent-spawn-status", default="")
    p.add_argument("--agent-cleanup-status", default="")
    p.add_argument("--agent-inventory-status", default="")
    p.add_argument("--inventory-source", default="")
    p.add_argument("--current-run-agent-ids-json", default="")
    p.add_argument("--stale-managed-agent-ids-json", default="")
    p.add_argument("--remaining-current-run-agent-ids-json", default="")
    p.add_argument("--cleanup-blockers-json", default="")
    p.add_argument("--desired-target-agent-count", type=int)
    p.add_argument("--effective-target-agent-count", type=int, help="deprecated compatibility observation")
    p.add_argument("--task-agent-ceiling", type=int)
    p.add_argument("--concurrency-plan-json", default="")
    p.add_argument("--concurrency-state-json", default="")
    p.add_argument("--real-parallel-required", action=argparse.BooleanOptionalAction, default=None)

    p = sub.add_parser("complete-habit-run")
    add_common(p)
    p.add_argument("--habit-run-id", required=True)
    p.add_argument("--status", default="completed")

    for name in ("list-processes", "list-tasks", "list-results", "list-progress", "list-habit-runs", "list-habit-agents"):
        p = sub.add_parser(name)
        add_common(p)
        if name == "list-processes":
            p.add_argument("--status", default="")
            p.add_argument("--parent-process-id", default="")
        if name == "list-tasks":
            p.add_argument("--status", default="")
        if name == "list-progress":
            p.add_argument("--process-id", default="")
            p.add_argument("--queue-id", default="")
        if name == "list-habit-runs":
            p.add_argument("--process-id", default="")
            p.add_argument("--task-no", default="")
        if name == "list-habit-agents":
            p.add_argument("--habit-run-id", default="")
            p.add_argument("--process-id", default="")

    p = sub.add_parser("add-command")
    add_common(p)
    p.add_argument("--command-type", required=True)
    p.add_argument("--target-process-id", default="")
    p.add_argument("--target-role", default="")
    p.add_argument("--command-json", default="")
    p.add_argument("--created-by", default="codexmgr")

    p = sub.add_parser("list-commands")
    add_common(p)
    p.add_argument("--process-id", default="")

    p = sub.add_parser("poll-command")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--role", default="")

    p = sub.add_parser("ack-command")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--command-id", required=True)

    p = sub.add_parser("complete-command")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--command-id", required=True)
    p.add_argument("--result-json", default="")

    p = sub.add_parser("fail-command")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--command-id", required=True)
    p.add_argument("--result-json", default="")
    return parser


def run(args: argparse.Namespace) -> dict[str, Any]:
    if not hasattr(args, "task_context_root"):
        args.task_context_root = None
    if not hasattr(args, "database_path"):
        args.database_path = None
    common = {"task_context_root": args.task_context_root, "database_path": args.database_path}
    if args.command == "init-db":
        return runtime_db.init_db(**common)
    if args.command == "register-process":
        return runtime_db.register_process(
            **common,
            role=args.role,
            status=args.status,
            wizard_enabled=bool(args.wizard_enabled),
            habit_enabled=bool(args.habit_enabled),
            habit_mode=(f"wuyong-habit-{args.habit_profile}" if args.habit_mode == "wuyong-habit" and args.habit_profile else args.habit_mode or None),
            supervisor_enabled=bool(args.supervisor_enabled),
            cwd=args.cwd or None,
            implementation_root=args.implementation_root or None,
            context_root=args.context_root or None,
            artifact_root=args.artifact_root or None,
            knowledge_root=args.knowledge_root or None,
            display_name=args.display_name or None,
            parent_process_id=args.parent_process_id or None,
            capabilities=parse_json_arg(args.capabilities_json, default={}),
            runtime=parse_json_arg(args.runtime_json, default={}),
            capture_git_env=bool(args.capture_git_env),
        )
    if args.command == "heartbeat":
        return runtime_db.heartbeat(
            **common,
            process_id=args.process_id,
            status=args.status,
            progress_percent=args.progress_percent,
            task_progress=args.task_progress,
            current_progress=args.current_progress,
            queue_id=args.queue_id or None,
            task_no=args.task_no or None,
            run_id=args.run_id or None,
        )
    if args.command == "append-task":
        return runtime_db.append_task(
            **common,
            title=args.title,
            description=args.description,
            priority=args.priority,
            source=args.source,
            target_process_id=args.target_process_id or None,
            target_role=args.target_role or None,
            target_habit_mode=(f"wuyong-habit-{args.target_habit_profile}" if args.target_habit_mode == "wuyong-habit" and args.target_habit_profile else args.target_habit_mode or args.target_habit_profile or None),
            task_no=args.task_no or None,
            created_by_process_id=args.created_by_process_id or None,
            created_by_user=args.created_by_user or None,
            allowed_paths=parse_json_arg(args.allowed_paths_json, default=[]),
            no_touch_paths=parse_json_arg(args.no_touch_paths_json, default=[]),
            acceptance=parse_json_arg(args.acceptance_json, default=[]),
            payload=parse_json_arg(args.payload_json, default={}),
        )
    if args.command == "reserve-next":
        return runtime_db.reserve_next(
            **common,
            process_id=args.process_id,
            role=args.role,
            run_id=args.run_id,
            lease_ttl_seconds=args.lease_ttl_seconds,
        )
    if args.command == "mark-running":
        return runtime_db.mark_running(**common, process_id=args.process_id, queue_id=args.queue_id, run_id=args.run_id)
    if args.command == "write-progress":
        return runtime_db.write_progress(
            **common,
            process_id=args.process_id,
            queue_id=args.queue_id or None,
            task_progress=args.task_progress,
            current_progress=args.current_progress,
            progress_percent=args.progress_percent,
            task_no=args.task_no or None,
            run_id=args.run_id or None,
            habit_run_id=args.habit_run_id or None,
            stage=args.stage,
            details=parse_json_arg(args.details_json, default={}),
        )
    if args.command == "write-result":
        return runtime_db.write_result(
            **common,
            process_id=args.process_id,
            queue_id=args.queue_id or None,
            outcome=args.outcome,
            title=args.title,
            summary=args.summary,
            verification_status=args.verification_status,
            completion_decision=args.completion_decision,
            review_status=args.review_status,
            task_no=args.task_no or None,
            run_id=args.run_id or None,
            context_links=parse_json_arg(args.context_links_json, default={}),
            artifact_links=parse_json_arg(args.artifact_links_json, default={}),
            evidence=parse_json_arg(args.evidence_json, default={}),
            metrics=parse_json_arg(args.metrics_json, default={}),
        )
    if args.command == "create-habit-run":
        return runtime_db.create_habit_run(
            **common,
            process_id=args.process_id,
            mode=(f"wuyong-habit-{args.habit_profile}" if args.mode == "wuyong-habit" and args.habit_profile else args.mode),
            agent_floor=args.agent_floor,
            target_agents=args.target_agents,
            task_agent_ceiling=args.task_agent_ceiling,
            adaptive_concurrency=args.adaptive_concurrency == "true",
            concurrency_plan=parse_json_arg(args.concurrency_plan_json, default=None),
            concurrency_state=parse_json_arg(args.concurrency_state_json, default=None),
            real_parallel_required=args.real_parallel_required,
            task_no=args.task_no or None,
            run_id=args.run_id or None,
            status=args.status,
            agent_spawn_status=args.agent_spawn_status,
            spawned_agent_count=args.spawned_agent_count,
        )
    if args.command == "add-habit-agent":
        return runtime_db.add_habit_agent(
            **common,
            habit_run_id=args.habit_run_id,
            role=args.role,
            process_id=args.process_id or None,
            runtime_agent_id=args.runtime_agent_id or None,
            spawn_call_id=args.spawn_call_id or None,
            assignment_id=args.assignment_id or None,
            work_unit_id=args.work_unit_id or None,
            owned_paths=parse_json_arg(args.owned_paths_json, default=[]),
            dependencies=parse_json_arg(args.dependencies_json, default=[]),
            acceptance=parse_json_arg(args.acceptance_json, default=[]),
            integration_owner=args.integration_owner or None,
            result_reference=args.result_reference or None,
            scope=args.scope or None,
            scope_key=args.scope_key or None,
            parallel_group=args.parallel_group or None,
            resource_class=args.resource_class or None,
            candidate_id=args.candidate_id or None,
            worktree_id=args.worktree_id or None,
            dedupe_key=args.dedupe_key or None,
            status=args.status,
            one_line_result=args.one_line_result or None,
            evidence=parse_json_arg(args.evidence_json, default={}),
        )
    if args.command == "complete-habit-agent":
        return runtime_db.complete_habit_agent(
            **common,
            habit_agent_id=args.habit_agent_id,
            result_reference=args.result_reference,
            one_line_result=args.one_line_result or None,
            evidence=parse_json_arg(args.evidence_json, default={}),
        )
    if args.command == "update-habit-run":
        return runtime_db.update_habit_run(
            **common,
            habit_run_id=args.habit_run_id,
            status=args.status or None,
            agent_spawn_status=args.agent_spawn_status or None,
            agent_cleanup_status=args.agent_cleanup_status or None,
            agent_inventory_status=args.agent_inventory_status or None,
            inventory_source=args.inventory_source or None,
            current_run_agent_ids=parse_json_arg(args.current_run_agent_ids_json, default=None),
            stale_managed_agent_ids=parse_json_arg(args.stale_managed_agent_ids_json, default=None),
            remaining_current_run_agent_ids=parse_json_arg(args.remaining_current_run_agent_ids_json, default=None),
            cleanup_blockers=parse_json_arg(args.cleanup_blockers_json, default=None),
            desired_target_agent_count=args.desired_target_agent_count,
            effective_target_agent_count=args.effective_target_agent_count,
            task_agent_ceiling=args.task_agent_ceiling,
            concurrency_plan=parse_json_arg(args.concurrency_plan_json, default=None),
            concurrency_state=parse_json_arg(args.concurrency_state_json, default=None),
            real_parallel_required=args.real_parallel_required,
        )
    if args.command == "complete-habit-run":
        return runtime_db.complete_habit_run(
            **common,
            habit_run_id=args.habit_run_id,
            status=args.status,
        )
    if args.command == "list-processes":
        return runtime_db.list_processes(**common, status=args.status or None, parent_process_id=args.parent_process_id or None)
    if args.command == "list-tasks":
        return runtime_db.list_tasks(**common, status=args.status or None)
    if args.command == "list-results":
        return runtime_db.list_results(**common)
    if args.command == "list-progress":
        return runtime_db.list_progress(**common, process_id=args.process_id or None, queue_id=args.queue_id or None)
    if args.command == "list-habit-runs":
        return runtime_db.list_habit_runs(**common, process_id=args.process_id or None, task_no=args.task_no or None)
    if args.command == "list-habit-agents":
        return runtime_db.list_habit_agents(**common, habit_run_id=args.habit_run_id or None, process_id=args.process_id or None)
    if args.command == "add-command":
        return runtime_db.add_control_command(
            **common,
            command_type=args.command_type,
            target_process_id=args.target_process_id or None,
            target_role=args.target_role or None,
            command=parse_json_arg(args.command_json, default={}),
            created_by=args.created_by,
        )
    if args.command == "list-commands":
        return runtime_db.list_commands(**common, process_id=args.process_id or None)
    if args.command == "poll-command":
        return runtime_db.poll_command(**common, process_id=args.process_id, role=args.role or None)
    if args.command == "ack-command":
        return runtime_db.ack_command(**common, process_id=args.process_id, command_id=args.command_id)
    if args.command == "complete-command":
        return runtime_db.complete_command(
            **common,
            process_id=args.process_id,
            command_id=args.command_id,
            result=parse_json_arg(args.result_json, default={}),
        )
    if args.command == "fail-command":
        return runtime_db.fail_command(
            **common,
            process_id=args.process_id,
            command_id=args.command_id,
            result=parse_json_arg(args.result_json, default={}),
        )
    raise ValueError(f"unknown command: {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        emit(run(args))
        return 0
    except (ValueError, SafetyError, OSError, json.JSONDecodeError) as exc:
        emit({"status": "FAIL", "error_code": type(exc).__name__, "error": str(exc)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
