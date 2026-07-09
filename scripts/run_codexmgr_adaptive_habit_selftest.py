#!/usr/bin/env python3
"""Selftest codexmgr adaptive habit run metadata."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "codexmgr" / "scripts" / "codexmgr_client.py"


def run_cli(*args: str, expect_ok: bool = True) -> dict:
    completed = subprocess.run(
        [sys.executable, str(CLIENT), *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    data = json.loads(completed.stdout or "{}")
    if expect_ok and completed.returncode != 0:
        raise AssertionError(f"command failed: {args}\nstdout={completed.stdout}\nstderr={completed.stderr}")
    return data


def contains_key(value: object, target: str) -> bool:
    if isinstance(value, dict):
        return any(str(key) == target or contains_key(item, target) for key, item in value.items())
    if isinstance(value, list):
        return any(contains_key(item, target) for item in value)
    return False


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-adaptive-") as raw:
        root = Path(raw) / "root"
        common = ["--task-context-root", str(root)]
        proc = run_cli(*common, "register-process", "--role", "worker", "--habit-enabled", "1", "--habit-mode", "ultra", "--display-name", "ultra-main", "--cwd", str(ROOT))
        lite_proc = run_cli(
            *common,
            "register-process",
            "--role",
            "worker",
            "--habit-enabled",
            "1",
            "--habit-mode",
            "wuyong-habit-lite",
            "--display-name",
            "lite-main",
            "--cwd",
            str(ROOT),
        )
        queued = run_cli(*common, "append-task", "--description", "lite alias routing", "--target-habit-mode", "lite")
        reserved = run_cli(*common, "reserve-next", "--process-id", lite_proc["process_id"], "--role", "worker", "--run-id", "run-alias")
        reserved_gate = reserved.get("task_queue_gate", {})
        if reserved_gate.get("status") != "next_available" or reserved_gate.get("next_queue_id") != queued.get("queue_id"):
            problems.append(f"target_habit_mode alias did not match process habit mode: queued={queued} reserved={reserved}")

        for mode, floor in (("lite", 2), ("full", 4), ("ultra", 8)):
            run = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", mode)
            if run.get("agent_floor") != floor or run.get("baseline_target_agent_count") != floor:
                problems.append(f"{mode} default floor/baseline mismatch: {run}")

        raised_floor = 2 + 1
        raised = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "lite", "--agent-floor", str(raised_floor))
        if raised.get("agent_floor") != raised_floor or raised.get("baseline_target_agent_count") != raised_floor or raised.get("effective_target_agent_count") < raised_floor:
            problems.append(f"explicit floor above canonical must raise baseline/effective target: {raised}")

        disabled = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "lite", "--adaptive-concurrency", "false")
        disabled_plan = disabled.get("concurrency_plan") or {}
        if disabled.get("adaptive_concurrency_enabled") is not False or disabled_plan.get("adaptive_concurrency_status") != "disabled" or disabled_plan.get("adaptive_concurrency_enabled") is not False:
            problems.append(f"adaptive_concurrency=false must produce disabled plan: {disabled}")

        below = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "full", "--task-agent-ceiling", "3")
        below_plan = below.get("concurrency_plan") or {}
        if (
            below.get("task_agent_ceiling") != 3
            or below.get("effective_target_agent_count", 99) > 3
            or below_plan.get("task_ceiling_status") != "set"
            or below_plan.get("primary_downshift_reason") != "task_agent_ceiling=3"
        ):
            problems.append(f"task ceiling below full baseline must downshift, not fail: {below}")

        floor_guard = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "lite")
        for flag, value_name in (
            ("--task-agent-ceiling", "task_agent_ceiling"),
            ("--desired-target-agent-count", "desired_target_agent_count"),
        ):
            downshift_update = run_cli(
                *common,
                "update-habit-run",
                "--habit-run-id",
                floor_guard["habit_run_id"],
                flag,
                "1",
            )
            if downshift_update.get("status") != "ok":
                problems.append(f"{value_name} below baseline update must downshift, not fail: {downshift_update}")
        blocked_effective_update = run_cli(
            *common,
            "update-habit-run",
            "--habit-run-id",
            floor_guard["habit_run_id"],
            "--effective-target-agent-count",
            "1",
            expect_ok=False,
        )
        if blocked_effective_update.get("status") != "FAIL" or "canonical adaptive concurrency planner" not in blocked_effective_update.get("error", ""):
            problems.append(f"direct effective target update must stay blocked as planner output: {blocked_effective_update}")

        inconsistent_direct_update = run_cli(
            *common,
            "update-habit-run",
            "--habit-run-id",
            floor_guard["habit_run_id"],
            "--desired-target-agent-count",
            "10",
            "--effective-target-agent-count",
            "2",
            "--task-agent-ceiling",
            "9",
            expect_ok=False,
        )
        if inconsistent_direct_update.get("status") != "FAIL" or "effective_target_agent_count" not in inconsistent_direct_update.get("error", ""):
            problems.append(f"direct effective target update must be blocked as planner output: {inconsistent_direct_update}")

        evidence_run = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "lite")
        for index in range(2):
            incomplete = run_cli(
                *common,
                "add-habit-agent",
                "--habit-run-id",
                evidence_run["habit_run_id"],
                "--role",
                f"incomplete-agent-{index}",
                "--work-unit-id",
                f"incomplete-work-{index}",
                "--scope",
                f"incomplete-scope-{index}",
                "--scope-key",
                f"incomplete-scope-{index}",
                "--one-line-result",
                "ready without runtime identity evidence",
            )
        if (
            incomplete.get("spawned_agent_count") != 2
            or incomplete.get("count_floor_status") != "satisfied"
            or incomplete.get("evidence_gate_status") != "blocked"
            or incomplete.get("agent_spawn_status") == "satisfied"
        ):
            problems.append(f"incomplete agent evidence must not satisfy floor: {incomplete}")

        cleanup_without_runtime = run_cli(*common, "complete-habit-run", "--habit-run-id", evidence_run["habit_run_id"])
        cleanup_blockers = " ".join(str(item).lower() for item in cleanup_without_runtime.get("cleanup_blockers", []))
        if (
            cleanup_without_runtime.get("completion_status") != "cleanup_required"
            or cleanup_without_runtime.get("ended_at") is not None
            or "runtime" not in cleanup_blockers
        ):
            problems.append(f"cleanup without runtime identity evidence must request cleanup, not complete: {cleanup_without_runtime}")

        runtime_guard = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "lite")
        run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            runtime_guard["habit_run_id"],
            "--role",
            "Primary Specialist / Investigation",
            "--runtime-agent-id",
            "duplicate-runtime",
            "--spawn-call-id",
            "runtime-guard-spawn-1",
            "--work-unit-id",
            "runtime-guard-1",
            "--scope",
            "runtime/guard/one",
            "--scope-key",
            "runtime/guard/one",
            "--one-line-result",
            "first runtime identity",
        )
        duplicate_runtime = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            runtime_guard["habit_run_id"],
            "--role",
            "Independent Reviewer / Verifier",
            "--runtime-agent-id",
            "duplicate-runtime",
            "--spawn-call-id",
            "runtime-guard-spawn-2",
            "--work-unit-id",
            "runtime-guard-2",
            "--scope",
            "runtime/guard/two",
            "--scope-key",
            "runtime/guard/two",
            "--one-line-result",
            "duplicate runtime identity",
            expect_ok=False,
        )
        duplicate_runtime_error = str(duplicate_runtime.get("error", "")).lower()
        if duplicate_runtime.get("status") != "FAIL" or "duplicate" not in duplicate_runtime_error or "runtime" not in duplicate_runtime_error:
            problems.append(f"duplicate runtime_agent_id must fail: {duplicate_runtime}")

        role_guard = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "full")
        role_guard_summary: dict = {}
        for index in range(4):
            role_guard_summary = run_cli(
                *common,
                "add-habit-agent",
                "--habit-run-id",
                role_guard["habit_run_id"],
                "--role",
                "Support Agent",
                "--runtime-agent-id",
                f"role-runtime-{index}",
                "--spawn-call-id",
                f"role-spawn-{index}",
                "--work-unit-id",
                f"role-work-{index}",
                "--scope",
                f"role/scope/{index}",
                "--scope-key",
                f"role/scope/{index}",
                "--one-line-result",
                "runtime evidence exists but role coverage is incomplete",
                "--evidence-json",
                json.dumps({"evidence_links": [f"artifact://role/{index}"]}),
            )
        if role_guard_summary.get("evidence_gate_status") == "satisfied" or role_guard_summary.get("agent_spawn_status") == "satisfied":
            problems.append(f"codexmgr habit evidence gate must require role coverage, not only runtime count: {role_guard_summary}")

        full_missing_evidence = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "full")
        full_roles = [
            "Planning Scope Boundary Agent",
            "Investigation Implementation Agent",
            "Verification Testing Agent",
            "Review Evidence Integration Agent",
        ]
        for index, role in enumerate(full_roles):
            full_missing_summary = run_cli(
                *common,
                "add-habit-agent",
                "--habit-run-id",
                full_missing_evidence["habit_run_id"],
                "--role",
                role,
                "--runtime-agent-id",
                f"full-missing-runtime-{index}",
                "--spawn-call-id",
                f"full-missing-spawn-{index}",
                "--work-unit-id",
                f"full-missing-work-{index}",
                "--scope",
                f"full/missing/{index}",
                "--scope-key",
                f"full/missing/{index}",
                "--one-line-result",
                "runtime evidence exists but evidence links are missing",
            )
        if full_missing_summary.get("evidence_gate_status") == "satisfied" or full_missing_summary.get("agent_spawn_status") == "satisfied":
            problems.append(f"full mode missing evidence links must not satisfy gate: {full_missing_summary}")

        ultra_missing_evidence = run_cli(*common, "create-habit-run", "--process-id", proc["process_id"], "--mode", "ultra")
        ultra_roles = [
            ("Orchestrator Scope Agent", "ultra/orchestrator"),
            ("Boundary Risk Agent", "ultra/boundary"),
            ("Integration Synthesis Agent", "ultra/integration"),
            ("Independent Verifier Agent", "ultra/verifier"),
            ("Semantic Shard Agent A", "src/a"),
            ("Semantic Shard Agent B", "src/b"),
            ("Semantic Shard Agent C", "src/c"),
            ("Semantic Shard Agent D", "src/d"),
        ]
        for index, (role, scope_name) in enumerate(ultra_roles):
            ultra_missing_summary = run_cli(
                *common,
                "add-habit-agent",
                "--habit-run-id",
                ultra_missing_evidence["habit_run_id"],
                "--role",
                role,
                "--runtime-agent-id",
                f"ultra-missing-runtime-{index}",
                "--spawn-call-id",
                f"ultra-missing-spawn-{index}",
                "--work-unit-id",
                f"ultra-missing-work-{index}",
                "--scope",
                scope_name,
                "--scope-key",
                scope_name,
                "--one-line-result",
                "runtime evidence exists but evidence links are missing",
            )
        if ultra_missing_summary.get("evidence_gate_status") == "satisfied" or ultra_missing_summary.get("agent_spawn_status") == "satisfied":
            problems.append(f"ultra mode missing evidence links must not satisfy gate: {ultra_missing_summary}")

        direct_target_proc = run_cli(
            *common,
            "register-process",
            "--role",
            "worker",
            "--habit-enabled",
            "1",
            "--habit-mode",
            "lite",
            "--display-name",
            "direct-target-worker",
            "--cwd",
            str(ROOT),
        )
        direct_task = run_cli(
            *common,
            "append-task",
            "--description",
            "direct target with inconsistent role",
            "--target-process-id",
            direct_target_proc["process_id"],
            "--target-role",
            "verifier",
            "--target-habit-mode",
            "lite",
        )
        direct_reserved = run_cli(*common, "reserve-next", "--process-id", direct_target_proc["process_id"], "--role", "worker", "--run-id", "run-direct-inconsistent")
        direct_gate = direct_reserved.get("task_queue_gate", {})
        if direct_gate.get("status") == "next_available" or direct_gate.get("next_queue_id") == direct_task.get("queue_id"):
            problems.append(f"direct target with inconsistent role must not be reservable: task={direct_task} reserved={direct_reserved}")

        ultra = run_cli(
            *common,
            "create-habit-run",
            "--process-id",
            proc["process_id"],
            "--mode",
            "ultra",
            "--target-agents",
            "24",
            "--task-agent-ceiling",
            "32",
            "--concurrency-plan-json",
            '{"agent_floor":1,"baseline_target_agent_count":1,"mode_hard_ceiling":2,"adaptive_concurrency_enabled":false,"desired_target_agent_count":1,"effective_target_agent_count":1,"task_agent_ceiling":1,"serialized_groups":[{"members":["caller"]}],"serialization_waves":[{"members":["caller"]}],"metadata":{"review":"safe metadata","raw_output":"drop me"},"scale_decision":"blocked"}',
        )
        ultra_plan = ultra.get("concurrency_plan") or {}
        if (
            ultra.get("desired_target_agent_count") != 24
            or ultra.get("effective_target_agent_count") != ultra_plan.get("effective_target_agent_count")
            or ultra.get("effective_target_agent_count", 0) < 8
        ):
            problems.append(f"canonical planner target was not preserved: {ultra}")
        if (
            ultra.get("agent_floor") != 8
            or ultra_plan.get("agent_floor") != 8
            or ultra_plan.get("baseline_target_agent_count") != 8
            or ultra_plan.get("mode_hard_ceiling") is not None
            or ultra_plan.get("adaptive_concurrency_enabled") is not True
            or ultra_plan.get("task_agent_ceiling") != 32
            or ultra_plan.get("serialized_groups") != []
            or ultra_plan.get("serialization_waves") != []
            or ultra_plan.get("scale_decision") == "blocked"
        ):
            problems.append(f"caller concurrency plan overrode canonical fields: {ultra_plan}")
        caller_observations = ultra_plan.get("caller_concurrency_observations") or {}
        if (caller_observations.get("metadata") or {}).get("review") != "safe metadata":
            problems.append(f"caller metadata was not preserved as observations: {ultra_plan}")
        if contains_key(ultra_plan, "raw_output"):
            problems.append(f"raw output was persisted in response plan: {ultra_plan}")

        run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Semantic Shard Agent A",
            "--runtime-agent-id",
            "runtime-1",
            "--spawn-call-id",
            "spawn-1",
            "--work-unit-id",
            "wu-1",
            "--scope",
            "src/a",
            "--scope-key",
            "src/a",
            "--resource-class",
            "readonly",
            "--dedupe-key",
            "dedupe-a",
            "--one-line-result",
            "ready",
        )
        duplicate = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Semantic Shard Agent B",
            "--runtime-agent-id",
            "runtime-2",
            "--work-unit-id",
            "wu-1",
            "--scope",
            "src/b",
            "--scope-key",
            "src/b",
            "--one-line-result",
            "duplicate",
            expect_ok=False,
        )
        if duplicate.get("status") != "FAIL" or "duplicate work_unit_id" not in duplicate.get("error", ""):
            problems.append(f"duplicate work_unit_id must fail: {duplicate}")

        duplicate_scope = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Semantic Shard Agent C",
            "--runtime-agent-id",
            "runtime-3",
            "--spawn-call-id",
            "spawn-3",
            "--work-unit-id",
            "wu-3",
            "--scope",
            "src/c",
            "--scope-key",
            "src/a",
            "--one-line-result",
            "duplicate scope",
            expect_ok=False,
        )
        if duplicate_scope.get("status") != "FAIL" or "duplicate active scope_key" not in duplicate_scope.get("error", ""):
            problems.append(f"duplicate scope_key must fail: {duplicate_scope}")

        missing_worktree = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Candidate Implementation Agent Missing Worktree",
            "--runtime-agent-id",
            "writer-runtime-0",
            "--spawn-call-id",
            "writer-spawn-0",
            "--work-unit-id",
            "write-0",
            "--scope",
            "src/write",
            "--scope-key",
            "src/write",
            "--resource-class",
            "write_candidate",
            "--one-line-result",
            "missing worktree",
            expect_ok=False,
        )
        if missing_worktree.get("status") != "FAIL" or "worktree_id" not in missing_worktree.get("error", ""):
            problems.append(f"write_candidate without worktree must fail: {missing_worktree}")

        unknown_resource = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Unknown Resource Class Agent",
            "--runtime-agent-id",
            "unknown-resource-runtime",
            "--spawn-call-id",
            "unknown-resource-spawn",
            "--work-unit-id",
            "unknown-resource",
            "--scope",
            "src/unknown-resource",
            "--scope-key",
            "src/unknown-resource",
            "--resource-class",
            "mystery",
            "--one-line-result",
            "unknown resource must be blocked",
            expect_ok=False,
        )
        if unknown_resource.get("status") != "FAIL" or "resource_class" not in unknown_resource.get("error", ""):
            problems.append(f"unknown resource_class must fail instead of defaulting readonly: {unknown_resource}")

        run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Candidate Implementation Agent A",
            "--runtime-agent-id",
            "writer-runtime-1",
            "--spawn-call-id",
            "writer-spawn-1",
            "--work-unit-id",
            "write-1",
            "--scope",
            "src/write",
            "--scope-key",
            "src/write",
            "--resource-class",
            "write_candidate",
            "--worktree-id",
            "worktree-a",
            "--one-line-result",
            "writer active",
        )
        same_worktree = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Candidate Implementation Agent B",
            "--runtime-agent-id",
            "writer-runtime-2",
            "--spawn-call-id",
            "writer-spawn-2",
            "--work-unit-id",
            "write-2",
            "--scope",
            "src/other",
            "--scope-key",
            "src/other",
            "--resource-class",
            "write_candidate",
            "--worktree-id",
            "worktree-a",
            "--one-line-result",
            "same worktree",
            expect_ok=False,
        )
        if same_worktree.get("status") != "FAIL" or "same worktree writer" not in same_worktree.get("error", ""):
            problems.append(f"same worktree writer must fail: {same_worktree}")

        overlapping_write = run_cli(
            *common,
            "add-habit-agent",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--role",
            "Candidate Implementation Agent C",
            "--runtime-agent-id",
            "writer-runtime-3",
            "--spawn-call-id",
            "writer-spawn-3",
            "--work-unit-id",
            "write-3",
            "--scope",
            "src/write/nested",
            "--scope-key",
            "src/write/nested",
            "--resource-class",
            "write_candidate",
            "--worktree-id",
            "worktree-b",
            "--one-line-result",
            "overlapping path",
            expect_ok=False,
        )
        if overlapping_write.get("status") != "FAIL" or "overlapping write scope" not in overlapping_write.get("error", ""):
            problems.append(f"overlapping write path must fail: {overlapping_write}")

        cleanup_required = run_cli(*common, "complete-habit-run", "--habit-run-id", ultra["habit_run_id"])
        if (
            cleanup_required.get("completion_status") != "cleanup_required"
            or cleanup_required.get("closed_agent_count") != 0
            or cleanup_required.get("remaining_agent_count") != 2
            or cleanup_required.get("ended_at") is not None
        ):
            problems.append(f"complete_habit_run without cleanup evidence must request cleanup only: {cleanup_required}")

        run_cli(
            *common,
            "update-habit-run",
            "--habit-run-id",
            ultra["habit_run_id"],
            "--agent-cleanup-status",
            "satisfied",
            "--agent-inventory-status",
            "provided",
            "--inventory-source",
            "visible_runtime_scan",
            "--current-run-agent-ids-json",
            '["runtime-1","writer-runtime-1"]',
            "--remaining-current-run-agent-ids-json",
            "[]",
            "--cleanup-blockers-json",
            "[]",
        )
        completed = run_cli(*common, "complete-habit-run", "--habit-run-id", ultra["habit_run_id"])
        if (
            completed.get("completion_status") != "completed"
            or completed.get("closed_agent_count") != 2
            or completed.get("remaining_agent_count") != 0
            or completed.get("total_spawned_agent_count") != 2
        ):
            problems.append(f"complete_habit_run with cleanup evidence must close current active agents without losing total spawned count: {completed}")

        database = Path(run_cli(*common, "init-db")["database"])
        conn = sqlite3.connect(database)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute("SELECT * FROM habit_runs WHERE habit_run_id=?", (ultra["habit_run_id"],)).fetchone()
            events = [item[0] for item in conn.execute("SELECT event_type FROM runtime_events WHERE event_type LIKE 'habit_concurrency_%' ORDER BY event_id").fetchall()]
        finally:
            conn.close()
        if row is None:
            problems.append("ultra habit run was not persisted")
        else:
            stored_plan = json.loads(row["concurrency_plan_json"])
            if (
                row["mode"] != "ultra"
                or row["agent_floor"] != 8
                or row["task_agent_ceiling"] != 32
                or row["current_active_agent_count"] != 0
                or row["count_floor_status"] != "pending"
                or row["evidence_gate_status"] != "blocked"
            ):
                problems.append(f"stored ultra metadata mismatch: {dict(row)}")
            if stored_plan.get("scale_decision") != ultra_plan.get("scale_decision"):
                problems.append(f"stored plan scale decision drifted from canonical response: {stored_plan}")
            if contains_key(stored_plan, "raw_output"):
                problems.append(f"raw output was persisted in sqlite plan: {stored_plan}")
            stored_observations = stored_plan.get("caller_concurrency_observations") or {}
            if (stored_observations.get("metadata") or {}).get("review") != "safe metadata":
                problems.append(f"caller metadata was not saved as sqlite observations: {stored_plan}")
        if "habit_concurrency_planned" not in events or "habit_concurrency_scaled_up" not in events:
            problems.append(f"expected concurrency events were not recorded: {events}")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
