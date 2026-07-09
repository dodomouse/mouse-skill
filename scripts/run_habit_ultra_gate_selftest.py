#!/usr/bin/env python3
"""Selftest ultra-specific habit gate requirements."""

from __future__ import annotations

import json
from typing import Any

from habit_gate import evaluate_habit_gate


def cleanup_ok() -> dict[str, object]:
    return {"agent_cleanup_status": "not_needed", "agent_inventory_status": "provided", "inventory_source": "visible_runtime_scan", "cleanup_blockers": []}


def evidence(count: int) -> list[dict[str, Any]]:
    roles = [
        "Ultra Orchestrator / Scope",
        "Boundary / Risk",
        "Integration / Synthesis",
        "Independent Verifier",
        "Semantic Shard Agent A",
        "Semantic Shard Agent B",
        "Semantic Shard Agent C",
        "Semantic Shard Agent D",
    ]
    return [
        {
            "role": roles[index % len(roles)],
            "runtime_agent_id": f"ultra-{index}",
            "status": "completed",
            "one_line_result": "ok",
            "scope": f"scope-{index}",
            "scope_key": f"scope-{index}",
            "work_unit_id": f"work-{index}",
            "evidence_links": [f"artifact://ultra/{index}"],
        }
        for index in range(count)
    ]


def main() -> int:
    problems: list[str] = []

    seven = evaluate_habit_gate("ultra", 7, evidence(7), "partial", "execution", cleanup_result=cleanup_ok())
    if seven["activation_status"] == "satisfied":
        problems.append("ultra 7 agents must not satisfy floor 8")

    eight = evaluate_habit_gate("ultra", 8, evidence(8), "satisfied", "execution", cleanup_result=cleanup_ok())
    if eight["activation_status"] != "satisfied" or eight["agent_floor"] != 8:
        problems.append("ultra 8 valid agents must satisfy")
    if eight["role_group_distinct_coverage_ok"] is not True or len(eight["ultra_semantic_shard_scopes"]) < 4:
        problems.append("ultra valid agents must satisfy distinct role coverage and four semantic shard scopes")
    if eight["mode_hard_ceiling"] is not None or eight["no_static_agent_ceiling"] is not True:
        problems.append("ultra must report no static mode hard ceiling")

    thirty_two = evaluate_habit_gate("ultra", 32, evidence(32), "satisfied", "execution", cleanup_result=cleanup_ok())
    if thirty_two["activation_status"] != "satisfied":
        problems.append("ultra 32 valid evidence entries must not be capped by old 20")

    no_integration = evidence(8)
    no_integration[2]["role"] = "Semantic Shard Agent E"
    if evaluate_habit_gate("ultra", 8, no_integration, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra missing integration role must block")

    no_verifier = evidence(8)
    no_verifier[3]["role"] = "Semantic Shard Agent E"
    if evaluate_habit_gate("ultra", 8, no_verifier, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra missing independent verifier must block")

    repeated_shards = evidence(8)
    for row in repeated_shards:
        if "Semantic Shard" in row["role"]:
            row["scope"] = "same-shard"
            row["scope_key"] = row["work_unit_id"]
    if evaluate_habit_gate("ultra", 8, repeated_shards, "satisfied", "execution", cleanup_result=cleanup_ok())["activation_status"] == "satisfied":
        problems.append("ultra fewer than 4 distinct semantic shard scopes must block")

    single_control_agent = evidence(8)
    single_control_agent[0]["role"] = "Ultra Orchestrator / Scope / Boundary / Risk / Integration / Synthesis / Independent Verifier"
    for index, row in enumerate(single_control_agent[1:], start=1):
        row["role"] = f"Semantic Shard Agent {index}" if index <= 4 else "Support Agent"
    bad_control_coverage = evaluate_habit_gate("ultra", 8, single_control_agent, "satisfied", "execution", cleanup_result=cleanup_ok())
    if bad_control_coverage["activation_status"] == "satisfied" or bad_control_coverage["role_group_distinct_coverage_ok"] is not False:
        problems.append("ultra control roles collapsed into one agent must block even with four semantic shard scopes")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
