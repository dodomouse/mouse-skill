"""Deterministic Supervisor activation gate protocol."""

from __future__ import annotations

from pathlib import Path
from typing import Any


MENU_ITEMS = [
    "1. 健康检查",
    "2. 修 bug",
    "3. 分析代码",
    "4. 开发小项目 / 小任务",
    "5. 开发大项目 / 长任务",
    "6. 承接已有 Codex / 无上下文任务",
]
MENU_TEXT = "我会作为统一任务向导工作。请先选择你要做什么:\n\n" + "\n".join(MENU_ITEMS) + "\n"
BLOCKED_ACTIONS = ["direct solo implementation", "commit", "push", "worktree creation", "real worker auto-start"]
CONTROL_PLANE_REMOVED_STATUS = "blocked-control-plane-removed"
CONTROL_PLANE_REMOVED_REASON = "multi-process bridge, broker, and worktree orchestration skills were removed from this repository"
ALLOWED_WORKER_LAUNCH_METHODS = {"codex-exec-background", "manual-codex-window", "bridge-room", "not-available"}
WORKER_PROGRESS_COLUMNS = ["process_no", "task_progress", "current_progress"]
DEFAULT_INDEPENDENT_WORKER_TARGET = 3
SAFE_DRY_RUN_ROLE_FLOOR = 5
SAFE_DRY_RUN_ROLE_REASON = "safe dry-run covers planning/investigation/implementation/verification/docs"


def _session_root(repo_root: Path, config: Any) -> Path:
    raw = getattr(config, "session_root", None) or repo_root / ".wuyong" / "supervisor" / "sessions"
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = repo_root / path
    return path.resolve()


def build_supervisor_gate(config: Any, repo_root: Path, task_no: str | None = None) -> dict[str, Any]:
    """Build the gate data model without creating session files or starting workers."""

    return {
        "status": CONTROL_PLANE_REMOVED_STATUS,
        "menu_text": MENU_TEXT,
        "menu_items": list(MENU_ITEMS),
        "public_menu_count": len(MENU_ITEMS),
        "supervisor_requested": True,
        "task_no": task_no,
        "resume_protocol_required": bool(task_no),
        "supervisor_mode_status": {
            "mode": "Supervisor Codex + Worker Cohort",
            "activation_flag": "-s/--supervisor",
            "supervisor_worker_mode": "required",
            "coordinator": "main codex process",
            "worker_cohort_runtime": "independent OS-level Codex processes",
            "worker_cohort_required": True,
            "runtime_subagent_cohort": False,
        },
        "progress_status": {
            "progress_status": "active",
            "first_progress_update": "printed with Supervisor activation gate before any expected >10s wizard/supervisor work",
            "recurring_progress_update": "every about 30s during wizard, supervisor, worker wait, verification, or long-running tool activity",
            "progress_update_max_interval_seconds": 30,
            "long_wait_after_tool_return": "emit a progress-cadence update before analysis or closeout when a long wait returns",
            "blocked_or_partial_progress": "still report completed facts, blocker, and next action while worker_spawn_status is manual-launch-required or blocked",
            "final_time_report": "required at closeout with total elapsed time and CST timestamp",
            "supervisor_console_refresh_interval_seconds": 2,
        },
        "context_compression_status": {
            "compression_status": "required-before-context-write",
            "context_budget_status": "minimal-bootstrap",
            "rtk_inspired_observation_layer": "available-internal",
            "taco_cleaning_required": True,
            "raw_body_boundary": "ARTIFACT_ROOT-only",
            "context_root_payloads": "compressed Markdown observations, runtime ledgers, metadata, summaries, manifests, and artifact links only",
            "full_output_recovery": "artifact-link-required",
            "missing_full_output_warning": "truncated or redacted artifacts must not be labeled complete full output",
            "gate_note": "Supervisor activation gate does not install hooks, enable telemetry, or auto rewrite output",
        },
        "runtime_output_sync_gate": {
            "runtime_output_sync_status": "not_started",
            "rtk_observation_status": "available-internal-explicit-only",
            "taco_cleaning_status": "required-before-context-or-knowledge-write",
            "raw_evidence_route": "ARTIFACT_ROOT",
            "context_route": "CONTEXT_ROOT compressed observations/ledgers/summaries/manifests/links",
            "knowledge_route": "KNOWLEDGE_ROOT proposal-only when authorized",
            "hook_install_enabled": False,
            "auto_rewrite_enabled": False,
            "telemetry_enabled": False,
            "explicit_wrapper_required": True,
            "policy_resume_gate_required": True,
            "readonly_or_unauthorized_status": "not_persisted_readonly",
        },
        "supervisor_console_panel": {
            "refresh_interval_seconds": 2,
            "refresh_max_interval_seconds": 10,
            "worker_progress_columns": list(WORKER_PROGRESS_COLUMNS),
            "worker_progress_headers": ["PROCESS", "TASK_PROGRESS", "CURRENT_PROGRESS"],
            "console_required": False,
            "console_status": CONTROL_PLANE_REMOVED_STATUS,
            "broker_status": "removed",
            "top_like_console_command": "",
            "finite_demo_command": "",
            "map_fallback_command": "",
            "read_only_console": False,
            "unavailable_reason": CONTROL_PLANE_REMOVED_REASON,
        },
        "worker_cohort_status": {
            "worker_mode_required": True,
            "worker_mode_reason": "-s/--supervisor flag",
            "worker_cohort_status": CONTROL_PLANE_REMOVED_STATUS,
            "solo_execution_allowed": False,
            "worker_cohort_required": True,
            "supervisor_worker_gate_status": CONTROL_PLANE_REMOVED_STATUS,
            "broker_status": "removed",
            "worker_spawn_status": CONTROL_PLANE_REMOVED_STATUS,
            "worker_launch_method": "not-available",
            "worker_runtime_boundary": "independent OS-level Codex process",
            "runtime_subagent_cohort": False,
            "configured_max_workers": getattr(config, "max_workers", SAFE_DRY_RUN_ROLE_FLOOR),
            "default_independent_worker_target": DEFAULT_INDEPENDENT_WORKER_TARGET,
            "safe_dry_run_role_floor": SAFE_DRY_RUN_ROLE_FLOOR,
            "effective_worker_count": 0,
            "effective_worker_count_reason": CONTROL_PLANE_REMOVED_REASON,
            "default_worker_count": DEFAULT_INDEPENDENT_WORKER_TARGET,
            "worker_floor": {
                "default_independent_worker_target": DEFAULT_INDEPENDENT_WORKER_TARGET,
                "safe_dry_run_role_floor": SAFE_DRY_RUN_ROLE_FLOOR,
            },
            "worker_scaling": "start from the default target where useful; safe dry-run fixtures cover the five standard roles",
            "worker_exit_policy": "one-shot-exit-after-result",
            "spawned_worker_count": 0,
            "registered_worker_count": 0,
            "reviewer_count": 0,
            "verifier_count": 0,
            "worker_agent_evidence": [],
            "worker_progress_columns": list(WORKER_PROGRESS_COLUMNS),
            "worker_progress_rows": [],
            "worker_launch_prompts": [],
        },
        "supervisor_worker_gate": {
            "worker_mode_required": True,
            "solo_execution_allowed": False,
            "top_like_console_command": "",
            "worker_spawn_status": CONTROL_PLANE_REMOVED_STATUS,
            "worker_launch_method": "not-available",
            "manual_launch_required": False,
            "allowed_next_actions": ["restart without -s", "use ordinary slice-first task-wizard route"],
            "blocked_actions": list(BLOCKED_ACTIONS),
            "blocked_actions_until_worker_ready": ["implementation", "verification completion claim"],
            "subagent_rule": "Supervisor worker cohort is unavailable because the multi-process control-plane skills were removed",
            "unavailable_reason": CONTROL_PLANE_REMOVED_REASON,
        },
        "paths": {
            "session_root": str(_session_root(repo_root, config)),
            "note": "activation gate only; no supervisor session files were created",
        },
    }


def format_supervisor_gate(result: dict[str, Any]) -> str:
    gate = result["supervisor_worker_gate"]
    console = result["supervisor_console_panel"]
    cohort = result["worker_cohort_status"]
    progress = result["progress_status"]
    compression = result["context_compression_status"]
    runtime_sync = result["runtime_output_sync_gate"]
    return "\n".join(
        [
            result.get("menu_text", MENU_TEXT).rstrip(),
            "",
            "Progress Status",
            f"- progress_status: {progress['progress_status']}",
            f"- first_progress_update: {progress['first_progress_update']}",
            f"- recurring_progress_update: {progress['recurring_progress_update']}",
            f"- progress_update_max_interval_seconds: {progress['progress_update_max_interval_seconds']}",
            f"- long_wait_after_tool_return: {progress['long_wait_after_tool_return']}",
            f"- blocked_or_partial_progress: {progress['blocked_or_partial_progress']}",
            f"- final_time_report: {progress['final_time_report']}",
            "",
            "Context Compression Status",
            f"- compression_status: {compression['compression_status']}",
            f"- rtk_inspired_observation_layer: {compression['rtk_inspired_observation_layer']}",
            f"- taco_cleaning_required: {compression['taco_cleaning_required']}",
            f"- raw_body_boundary: {compression['raw_body_boundary']}",
            f"- context_root_payloads: {compression['context_root_payloads']}",
            f"- full_output_recovery: {compression['full_output_recovery']}",
            f"- missing_full_output_warning: {compression['missing_full_output_warning']}",
            "",
            "Runtime Output Sync Gate",
            f"- runtime_output_sync_status: {runtime_sync['runtime_output_sync_status']}",
            f"- rtk_observation_status: {runtime_sync['rtk_observation_status']}",
            f"- taco_cleaning_status: {runtime_sync['taco_cleaning_status']}",
            f"- raw_evidence_route: {runtime_sync['raw_evidence_route']}",
            f"- context_route: {runtime_sync['context_route']}",
            f"- hook_install_enabled: {runtime_sync['hook_install_enabled']}",
            f"- auto_rewrite_enabled: {runtime_sync['auto_rewrite_enabled']}",
            f"- explicit_wrapper_required: {runtime_sync['explicit_wrapper_required']}",
            "",
            "Supervisor Mode Status",
            f"- mode: {result['supervisor_mode_status']['mode']}",
            f"- worker_cohort_runtime: {result['supervisor_mode_status']['worker_cohort_runtime']}",
            f"- runtime_subagent_cohort: {result['supervisor_mode_status']['runtime_subagent_cohort']}",
            "",
            "Supervisor Console Panel",
            f"- console_status: {console['console_status']}",
            f"- top_like_console_command: {console['top_like_console_command']}",
            f"- unavailable_reason: {console.get('unavailable_reason', '')}",
            f"- refresh_interval_seconds: {console['refresh_interval_seconds']}",
            f"- refresh_max_interval_seconds: {console['refresh_max_interval_seconds']}",
            f"- worker_progress_columns: {', '.join(console['worker_progress_columns'])}",
            "",
            "Worker Cohort Status",
            f"- worker_mode_required: {cohort['worker_mode_required']}",
            f"- worker_mode_reason: {cohort['worker_mode_reason']}",
            f"- worker_cohort_status: {cohort['worker_cohort_status']}",
            f"- solo_execution_allowed: {cohort['solo_execution_allowed']}",
            f"- broker_status: {cohort['broker_status']}",
            f"- worker_spawn_status: {cohort['worker_spawn_status']}",
            f"- worker_launch_method: {cohort['worker_launch_method']}",
            f"- runtime_subagent_cohort: {cohort['runtime_subagent_cohort']}",
            f"- default_independent_worker_target: {cohort['default_independent_worker_target']}",
            f"- safe_dry_run_role_floor: {cohort['safe_dry_run_role_floor']}",
            f"- effective_worker_count: {cohort['effective_worker_count']}",
            f"- effective_worker_count_reason: {cohort['effective_worker_count_reason']}",
            f"- worker_exit_policy: {cohort['worker_exit_policy']}",
            f"- registered_worker_count: {cohort['registered_worker_count']}",
            f"- spawned_worker_count: {cohort['spawned_worker_count']}",
            "",
            "Supervisor Worker Gate",
            f"- worker_mode_required: {gate['worker_mode_required']}",
            f"- solo_execution_allowed: {gate['solo_execution_allowed']}",
            f"- top_like_console_command: {gate['top_like_console_command']}",
            f"- worker_spawn_status: {gate['worker_spawn_status']}",
            f"- manual_launch_required: {gate['manual_launch_required']}",
            f"- subagent_rule: {gate['subagent_rule']}",
        ]
    )


def validate_supervisor_gate(result: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if result.get("public_menu_count") != 6 or len(result.get("menu_items") or []) != 6:
        problems.append("public menu must have exactly six items")
    gate = result.get("supervisor_worker_gate") or {}
    cohort = result.get("worker_cohort_status") or {}
    if gate.get("worker_mode_required") is not True or cohort.get("worker_mode_required") is not True:
        problems.append("worker_mode_required must be true")
    if gate.get("solo_execution_allowed") is not False or cohort.get("solo_execution_allowed") is not False:
        problems.append("solo_execution_allowed must be false")
    if result.get("supervisor_mode_status", {}).get("runtime_subagent_cohort") is not False:
        problems.append("runtime_subagent_cohort must be false for Supervisor Worker Cohort")
    progress = result.get("progress_status") or {}
    if progress.get("progress_update_max_interval_seconds") != 30:
        problems.append("Supervisor gate must expose 30s progress cadence")
    for field in ("progress_status", "first_progress_update", "recurring_progress_update", "long_wait_after_tool_return", "final_time_report"):
        if not progress.get(field):
            problems.append(f"progress status missing field: {field}")
    compression = result.get("context_compression_status") or {}
    if compression.get("rtk_inspired_observation_layer") != "available-internal":
        problems.append("Supervisor gate must expose RTK-inspired observation layer status")
    if compression.get("raw_body_boundary") != "ARTIFACT_ROOT-only":
        problems.append("raw body boundary must remain ARTIFACT_ROOT-only")
    if compression.get("taco_cleaning_required") is not True:
        problems.append("TACO cleaning must be required before context writes")
    runtime_sync = result.get("runtime_output_sync_gate") or {}
    if runtime_sync.get("rtk_observation_status") != "available-internal-explicit-only":
        problems.append("RTK observation helpers must be explicit internal helpers")
    if runtime_sync.get("hook_install_enabled") is not False or runtime_sync.get("auto_rewrite_enabled") is not False:
        problems.append("Supervisor gate must not enable RTK hooks or auto rewrite")
    if runtime_sync.get("explicit_wrapper_required") is not True or runtime_sync.get("policy_resume_gate_required") is not True:
        problems.append("wuyong_observe wrapper must remain explicit and gated")
    if cohort.get("runtime_subagent_cohort") is not False:
        problems.append("worker cohort must not be a runtime subagent cohort")
    launch_method = cohort.get("worker_launch_method")
    if launch_method not in ALLOWED_WORKER_LAUNCH_METHODS:
        problems.append("worker launch method must be one of the allowed OS-level/bridge methods")
    if launch_method == "spawn_agent" or gate.get("worker_launch_method") == "spawn_agent":
        problems.append("spawn_agent must not be used as Supervisor worker_launch_method")
    blocked = set(gate.get("blocked_actions") or [])
    for action in BLOCKED_ACTIONS:
        if action not in blocked:
            problems.append(f"blocked action missing: {action}")
    console = result.get("supervisor_console_panel", {})
    if console.get("console_status") != CONTROL_PLANE_REMOVED_STATUS:
        problems.append("supervisor console must be marked removed after control-plane deletion")
    if console.get("top_like_console_command"):
        problems.append("supervisor console command must be empty after control-plane deletion")
    if console.get("refresh_max_interval_seconds") != 10:
        problems.append("refresh max interval must be 10 seconds")
    if console.get("worker_progress_columns") != WORKER_PROGRESS_COLUMNS:
        problems.append("worker progress columns must match process/task/current progress")
    if result.get("paths", {}).get("note") != "activation gate only; no supervisor session files were created":
        problems.append("gate-only path note missing")
    if cohort.get("worker_mode_reason") != "-s/--supervisor flag":
        problems.append("worker mode reason must cite supervisor flag")
    if cohort.get("worker_cohort_status") != CONTROL_PLANE_REMOVED_STATUS:
        problems.append("worker cohort status must be blocked after control-plane deletion")
    if cohort.get("broker_status") != "removed":
        problems.append("broker status must be removed after control-plane deletion")
    if cohort.get("worker_exit_policy") != "one-shot-exit-after-result":
        problems.append("worker exit policy must be one-shot-exit-after-result")
    for field in ("spawned_worker_count", "registered_worker_count", "reviewer_count", "verifier_count"):
        if cohort.get(field) != 0:
            problems.append(f"{field} must start at 0 before independent workers register")
    if cohort.get("worker_agent_evidence") != []:
        problems.append("worker_agent_evidence must start empty in activation gate")
    if cohort.get("default_independent_worker_target") != DEFAULT_INDEPENDENT_WORKER_TARGET:
        problems.append("default independent worker target must be 3")
    if cohort.get("safe_dry_run_role_floor") != SAFE_DRY_RUN_ROLE_FLOOR:
        problems.append("safe dry-run role floor must be 5")
    if cohort.get("effective_worker_count") != 0:
        problems.append("effective worker count must be zero after control-plane deletion")
    if cohort.get("effective_worker_count_reason") != CONTROL_PLANE_REMOVED_REASON:
        problems.append("effective worker count reason must explain control-plane removal")
    return problems
