#!/usr/bin/env python3
"""Selftest for deterministic Supervisor gate data model."""

from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_PATH = ROOT / "wuyong-task-wizard" / "supervisor" / "protocol.py"
DOC_PATHS = (
    ROOT / "README.md",
    ROOT / "wuyong-task-wizard" / "SKILL.md",
    ROOT / "wuyong-task-wizard" / "references" / "routing-matrix.md",
    ROOT / "prompt-packs" / "task-wizard.md",
    ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md",
    ROOT / "AGENTS.md",
    ROOT / "CLAUDE.md",
    ROOT / "WUYONG_SKILL_CLUSTER.md",
)


def load_protocol():
    spec = importlib.util.spec_from_file_location("supervisor_protocol", PROTOCOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load supervisor protocol")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    protocol = load_protocol()
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="supervisor-gate-protocol-") as tmp:
        repo_root = Path(tmp) / "repo"
        repo_root.mkdir()
        config = SimpleNamespace(session_root=Path(".wuyong/supervisor/sessions"), max_workers=5)
        result = protocol.build_supervisor_gate(config, repo_root, task_no="123456")
        problems.extend(protocol.validate_supervisor_gate(result))
        gate = result["supervisor_worker_gate"]
        if result["supervisor_requested"] is not True:
            problems.append("supervisor_requested must be true")
        if result["resume_protocol_required"] is not True:
            problems.append("task_no must require resume protocol")
        if gate["worker_mode_required"] is not True:
            problems.append("worker_mode_required must be true")
        if gate["solo_execution_allowed"] is not False:
            problems.append("solo_execution_allowed must be false")
        cohort = result["worker_cohort_status"]
        if cohort.get("worker_mode_reason") != "-s/--supervisor flag":
            problems.append("worker_mode_reason must cite supervisor flag")
        if cohort.get("worker_cohort_status") != "blocked-control-plane-removed":
            problems.append("worker_cohort_status must be blocked after control-plane removal")
        if cohort.get("broker_status") != "removed":
            problems.append("broker_status must be removed after control-plane removal")
        if cohort.get("worker_launch_method") not in protocol.ALLOWED_WORKER_LAUNCH_METHODS:
            problems.append("worker_launch_method must be one of the allowed methods")
        if cohort.get("worker_launch_method") == "spawn_agent":
            problems.append("spawn_agent must not be a Supervisor worker launch method")
        if cohort.get("runtime_subagent_cohort") is not False:
            problems.append("runtime_subagent_cohort must be false")
        for field in ("spawned_worker_count", "registered_worker_count", "reviewer_count", "verifier_count"):
            if cohort.get(field) != 0:
                problems.append(f"{field} must start at 0")
        if cohort.get("worker_agent_evidence") != []:
            problems.append("worker_agent_evidence must start empty")
        if cohort.get("worker_exit_policy") != "one-shot-exit-after-result":
            problems.append("worker_exit_policy must be one-shot-exit-after-result")
        console = result["supervisor_console_panel"]
        if console.get("refresh_max_interval_seconds") != 10:
            problems.append("refresh_max_interval_seconds must be 10")
        if console.get("worker_progress_columns") != protocol.WORKER_PROGRESS_COLUMNS:
            problems.append("worker progress columns must be process/task/current")
        progress = result.get("progress_status") or {}
        if progress.get("progress_update_max_interval_seconds") != 30:
            problems.append("progress status must expose 30s cadence")
        for field in ("first_progress_update", "recurring_progress_update", "long_wait_after_tool_return", "final_time_report"):
            if not progress.get(field):
                problems.append(f"progress status missing {field}")
        compression = result.get("context_compression_status") or {}
        if compression.get("rtk_inspired_observation_layer") != "available-internal":
            problems.append("context compression status must expose RTK-inspired observation layer")
        if compression.get("raw_body_boundary") != "ARTIFACT_ROOT-only":
            problems.append("raw body boundary must be ARTIFACT_ROOT-only")
        runtime_sync = result.get("runtime_output_sync_gate") or {}
        if runtime_sync.get("rtk_observation_status") != "available-internal-explicit-only":
            problems.append("runtime output sync gate must expose RTK explicit-only status")
        if runtime_sync.get("hook_install_enabled") is not False or runtime_sync.get("auto_rewrite_enabled") is not False:
            problems.append("runtime output sync gate must not enable hooks or auto rewrite")
        if runtime_sync.get("explicit_wrapper_required") is not True:
            problems.append("runtime output sync gate must require explicit wrapper invocation")
        if cohort.get("default_independent_worker_target") != protocol.DEFAULT_INDEPENDENT_WORKER_TARGET:
            problems.append("protocol must output default_independent_worker_target=3")
        if cohort.get("safe_dry_run_role_floor") != protocol.SAFE_DRY_RUN_ROLE_FLOOR:
            problems.append("protocol must output safe_dry_run_role_floor=5")
        if cohort.get("effective_worker_count") != 0:
            problems.append("effective worker count must be zero after control-plane removal")
        if "multi-process" not in cohort.get("effective_worker_count_reason", ""):
            problems.append("effective worker count reason must explain control-plane removal")
        blocked = set(gate["blocked_actions"])
        for expected in ("direct solo implementation", "commit", "push", "worktree creation", "real worker auto-start"):
            if expected not in blocked:
                problems.append(f"missing blocked action: {expected}")
        if (Path(result["paths"]["session_root"]) / "pending-session").exists():
            problems.append("--gate-only model created session files")
        rendered = protocol.format_supervisor_gate(result)
        if "Supervisor Worker Gate" not in rendered or "Worker Cohort Status" not in rendered:
            problems.append("formatted gate missing required panels")
        for required in (
            "Progress Status",
            "progress_update_max_interval_seconds: 30",
            "Context Compression Status",
            "rtk_inspired_observation_layer: available-internal",
            "Runtime Output Sync Gate",
            "rtk_observation_status: available-internal-explicit-only",
            "hook_install_enabled: False",
            "auto_rewrite_enabled: False",
            "refresh_max_interval_seconds: 10",
            "worker_progress_columns: process_no, task_progress, current_progress",
            "worker_launch_method: not-available",
            "runtime_subagent_cohort: False",
            "default_independent_worker_target: 3",
            "safe_dry_run_role_floor: 5",
            "effective_worker_count: 0",
        ):
            if required not in rendered:
                problems.append(f"formatted gate missing {required}")

    for path in DOC_PATHS:
        text = path.read_text(encoding="utf-8")
        if "default independent worker target is 3" in text and "safe dry-run" not in text:
            problems.append(f"{path.relative_to(ROOT)} mentions target=3 without safe dry-run distinction")
        if "default safe dry-run worker target is 5" in text:
            problems.append(f"{path.relative_to(ROOT)} still mixes safe dry-run floor with default worker target")
        if "safe dry-run role floor is 5" in text and "default independent worker target is 3" not in text:
            problems.append(f"{path.relative_to(ROOT)} mentions safe floor without default target")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} supervisor gate protocol selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
