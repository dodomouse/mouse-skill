#!/usr/bin/env python3
"""Validate habit-full compatibility docs map to canonical profile=full."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    text = "\n".join(
        [
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "README.md").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "MODULE.md").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "config.yaml").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "references" / "mode-contract.md").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit" / "MODULE.md").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit" / "config.yaml").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit" / "references" / "playdown-integration.md").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit" / "references" / "publish-boundary.md").read_text(encoding="utf-8"),
        ]
    )
    problems = [
        needle
        for needle in (
            "canonical_skill: wuyong-habit",
            "forced_profile: full",
            "compatibility_entry: true",
            "canonical_habit_skill: wuyong-habit",
            "habit_profile: full",
            "baseline_target_agents: 4",
            "baseline_is_preference_not_hard_floor: true",
            "adaptive_concurrency: true",
            "static_agent_cap_enabled: false",
            "mode_hard_ceiling: null",
            "active_slice_limit: 1",
            "用户原始工程请求已经授权",
            "不要求先完成 plan-only 或再次确认",
            "runtime_agent_id",
            "spawn_call_id",
            "verification_command",
            "cleanup_previous_slice_agents_before_spawn: true",
            "previous_slice_evidence_satisfies_next_slice: false",
            "Worker agents must not commit or push",
            "Force push is always blocked",
        )
        if needle not in text
    ]
    forbidden = [
        needle
        for needle in (
            "minimum_spawned_sub_agents: 4",
            "fresh_agent_floor_after_cleanup: 4",
            "重新启动至少 4 个全新真实独立 agents",
        )
        if needle in text
    ]
    problems.extend(f"forbidden {needle}" for needle in forbidden)
    if problems:
        print("FAIL habit-full-hard-gate-doc-selftest")
        for needle in problems:
            print(f"- missing {needle}")
        return 1
    print("PASS habit-full-hard-gate-doc-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
