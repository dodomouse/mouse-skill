#!/usr/bin/env python3
"""Selftest adaptive concurrency conflict serialization rules."""

from __future__ import annotations

import json

from habit_concurrency import plan_adaptive_concurrency


def unit(index: int, **extra: object) -> dict[str, object]:
    data: dict[str, object] = {
        "work_unit_id": f"wu-{index}",
        "scope": f"scope-{index}",
        "scope_key": f"scope-{index}",
        "resource_class": "readonly",
        "state": "ready",
        "depends_on": [],
        "allowed_paths": ["."],
        "no_touch_paths": [],
        "risk_level": "low",
        "verification_hint": "selftest",
    }
    data.update(extra)
    return data


def reasons(plan: dict[str, object]) -> str:
    return json.dumps(plan.get("serialized_groups", []), ensure_ascii=False)


def wave_ids(plan: dict[str, object]) -> list[list[str]]:
    waves: list[list[str]] = []
    for wave in plan.get("serialization_waves", []):
        if not isinstance(wave, dict):
            continue
        waves.append([str(item) for item in wave.get("work_unit_ids", [])])
    return waves


def first_runnable_ids(plan: dict[str, object]) -> list[str]:
    return [str(item.get("work_unit_id")) for item in plan.get("runnable_now", []) if isinstance(item, dict)]


def main() -> int:
    problems: list[str] = []

    same_file = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 8,
            "ready_work_units": [
                unit(1, resource_class="write_candidate", worktree_id="wt-1", write_paths=["src/a.py"]),
                unit(2, resource_class="write_candidate", worktree_id="wt-2", write_paths=["src/a.py"]),
            ],
        }
    )
    if "overlapping write paths" not in reasons(same_file):
        problems.append("same write file must serialize")
    if same_file["runnable_width"] != 1 or len(first_runnable_ids(same_file)) != 1 or wave_ids(same_file) != [["wu-1"], ["wu-2"]]:
        problems.append("same write file units must not share runnable_now or a serialization wave")

    overlap_dir = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 8,
            "ready_work_units": [
                unit(1, resource_class="write_candidate", worktree_id="wt-1", write_paths=["src"]),
                unit(2, resource_class="write_candidate", worktree_id="wt-2", write_paths=["src/a.py"]),
            ],
        }
    )
    if "overlapping write paths" not in reasons(overlap_dir):
        problems.append("overlapping write directory must serialize")
    if wave_ids(overlap_dir) != [["wu-1"], ["wu-2"]]:
        problems.append("overlapping write directory units must be split into separate waves")

    same_worktree = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 8,
            "ready_work_units": [
                unit(1, resource_class="write_candidate", worktree_id="wt-1", write_paths=["a.py"]),
                unit(2, resource_class="write_candidate", worktree_id="wt-1", write_paths=["b.py"]),
            ],
        }
    )
    if "same worktree" not in reasons(same_worktree):
        problems.append("same worktree must serialize")
    if wave_ids(same_worktree) != [["wu-1"], ["wu-2"]]:
        problems.append("same worktree units must be split into separate waves")

    mutable_db = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 8,
            "ready_work_units": [
                unit(1, resource_class="verification", shared_mutable_db=True),
                unit(2, resource_class="verification", shared_mutable_db=True),
            ],
        }
    )
    if "shared mutable verification database" not in reasons(mutable_db) or wave_ids(mutable_db) != [["wu-1"], ["wu-2"]]:
        problems.append("mutable verification database units must serialize")

    browser_session = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 8,
            "ready_work_units": [
                unit(1, resource_class="verification", browser_session_id="browser-a"),
                unit(2, resource_class="verification", browser_session_id="browser-a"),
            ],
        }
    )
    if "same browser session" not in reasons(browser_session) or wave_ids(browser_session) != [["wu-1"], ["wu-2"]]:
        problems.append("same browser session verification units must serialize")

    candidate_slots = plan_adaptive_concurrency(
        {
            "habit_mode": "full",
            "task_phase": "execution",
            "runtime_spawn_capacity": 10,
            "ready_work_units": [
                unit(index, resource_class="write_candidate", worktree_id=f"wt-{index}", write_paths=[f"pkg/{index}.py"])
                for index in range(3)
            ],
        }
    )
    if candidate_slots["resource_slots"]["candidate_parallelism"] != 2 or candidate_slots["runnable_width"] != 2 or wave_ids(candidate_slots) != [["wu-0", "wu-1"], ["wu-2"]]:
        problems.append("write candidate default parallelism must cap each runnable wave at 2")

    no_touch_write = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 4,
            "ready_work_units": [
                unit(1, resource_class="write_candidate", worktree_id="wt-1", write_paths=["src/protected/config.py"], no_touch_paths=["src/protected"]),
                unit(2, resource_class="readonly"),
            ],
        }
    )
    if no_touch_write["adaptive_concurrency_status"] != "blocked" or no_touch_write["runnable_now"] or "no_touch" not in json.dumps(no_touch_write, ensure_ascii=False).lower():
        problems.append("write path overlapping no_touch paths must block the plan and expose no runnable_now")

    unit_high_risk = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 6,
            "ready_work_units": [
                unit(1, work_unit_id="wu-low-a", scope_key="low-a"),
                unit(2, work_unit_id="wu-high", scope_key="high", risk_level="high"),
                unit(3, work_unit_id="wu-low-b", scope_key="low-b"),
            ],
        }
    )
    high_waves = [wave for wave in wave_ids(unit_high_risk) if "wu-high" in wave]
    if high_waves != [["wu-high"]]:
        problems.append("unit risk_level=high must be isolated in a singleton serialization wave")

    safe_later_unit = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "active_agent_count": 0,
            "runtime_spawn_capacity": 2,
            "ready_work_units": [
                unit(1, work_unit_id="wu-a", scope_key="a", resource_class="write_candidate", worktree_id="wt-a", write_paths=["pkg/a.py"]),
                unit(2, work_unit_id="wu-b", scope_key="b", resource_class="write_candidate", worktree_id="wt-b", write_paths=["pkg/a.py"]),
                unit(3, work_unit_id="wu-c", scope_key="c", resource_class="write_candidate", worktree_id="wt-c", write_paths=["pkg/c.py"]),
            ],
        }
    )
    if first_runnable_ids(safe_later_unit) != ["wu-a", "wu-c"] or wave_ids(safe_later_unit)[0] != ["wu-a", "wu-c"]:
        problems.append("effective target selection must follow safe wave order instead of raw input order")

    readonly_same_worktree = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 4,
            "ready_work_units": [
                unit(1, resource_class="readonly", worktree_id="shared-wt"),
                unit(2, resource_class="readonly", worktree_id="shared-wt"),
            ],
        }
    )
    if "same worktree" in reasons(readonly_same_worktree) or wave_ids(readonly_same_worktree) != [["wu-1", "wu-2"]]:
        problems.append("readonly work units in the same worktree must remain parallelizable")

    write_readonly_same_worktree = plan_adaptive_concurrency(
        {
            "habit_mode": "lite",
            "task_phase": "execution",
            "runtime_spawn_capacity": 4,
            "ready_work_units": [
                unit(1, resource_class="write_candidate", worktree_id="shared-wt", write_paths=["src/a.py"]),
                unit(2, resource_class="readonly", worktree_id="shared-wt"),
            ],
        }
    )
    if "same worktree" not in reasons(write_readonly_same_worktree) or wave_ids(write_readonly_same_worktree) != [["wu-1"], ["wu-2"]]:
        problems.append("write+readonly in the same worktree must serialize")

    high_risk = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "active_agent_count": 4, "runtime_spawn_capacity": 10, "task_type": "auth token migration", "ready_work_units": [unit(index) for index in range(8)]})
    if "high-risk task serial rule" not in high_risk["downshift_reasons"]:
        problems.append("auth/security/db/deploy risk must force serial downshift")
    if high_risk["effective_target_agent_count"] <= 1 or high_risk["runnable_width"] != 1 or len(high_risk["runnable_now"]) != 1:
        problems.append("high-risk tasks must keep cohort target distinct from runnable_width=1")
    if any(len(wave) != 1 for wave in wave_ids(high_risk)):
        problems.append("high-risk tasks must serialize every work unit into singleton waves")

    review = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "runtime_spawn_capacity": 8, "ready_work_units": [unit(1, resource_class="review"), unit(2, resource_class="review")]})
    if review["runnable_width"] != 1 or wave_ids(review) != [["wu-1"], ["wu-2"]]:
        problems.append("review parallelism must be 1 per wave")

    handoff_release = plan_adaptive_concurrency({"habit_mode": "full", "task_phase": "execution", "runtime_spawn_capacity": 8, "ready_work_units": [unit(1, resource_class="handoff"), unit(2, resource_class="release")]})
    if handoff_release["runnable_width"] != 1 or wave_ids(handoff_release) != [["wu-1"], ["wu-2"]]:
        problems.append("handoff and release units must serialize")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
