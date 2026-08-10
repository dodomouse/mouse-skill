#!/usr/bin/env python3
"""Real-world activation contract regression (not a scheduling benchmark)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

from parallelism_activation_contract import (
    ActivationContractError,
    build_activation_telemetry,
    project_host_delegation,
    validate_assignment_context,
)
from parallelism_ab_report import compare


ROOT = Path(__file__).resolve().parent.parent


def load_route_engine() -> ModuleType:
    path = ROOT / "scripts" / "wuyong_route_engine.py"
    spec = importlib.util.spec_from_file_location("activation_route_engine", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load route engine: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _assert_adaptive(
    route: dict[str, object],
    host_status: str,
    *,
    delegation_allowed: bool,
) -> None:
    parallelism = route.get("parallelism")
    host = route.get("host_delegation")
    execution = route.get("execution")
    assert isinstance(parallelism, dict), route
    assert isinstance(host, dict), route
    assert isinstance(execution, dict), route
    assert parallelism["policy"] == "adaptive-safe-overlap", route
    assert parallelism["trivial_override"] is False, route
    assert host["status"] == host_status, route
    assert execution["temporary_delegation_eligible"] is True, route
    assert execution["temporary_delegation_allowed"] is delegation_allowed, route
    assert execution["temporary_delegation_active"] is False, route
    assert execution["ready_now_analysis_required"] is True, route


def main() -> int:
    if not __debug__:
        raise RuntimeError("parallelism_activation_selftest requires assertions; do not use python -O")
    route_engine = load_route_engine()
    implicit_cases = (
        "检查设备发现为什么慢，看看前端、Java 服务、Native mDNS、设备通信和测试有没有问题。",
        "分析登录问题，检查 API、service、数据库访问和对应测试。",
        "检查这个仓库是否存在架构问题、测试缺口和性能风险。",
    )
    implicit_routes = [
        route_engine.decide_route(user_text=text, real_subagent_available=True)
        for text in implicit_cases
    ]
    for route in implicit_routes:
        _assert_adaptive(route, "available", delegation_allowed=True)

    trivial = route_engine.decide_route(
        user_text="修改 README 一个错别字。", real_subagent_available=True
    )
    assert trivial["parallelism"]["trivial_override"] is True, trivial
    assert trivial["parallelization_preference"] == "single-agent", trivial
    assert trivial["execution"]["mode"] == "single-agent", trivial
    assert trivial["execution"]["temporary_delegation_active"] is False, trivial

    unavailable = route_engine.decide_route(
        user_text=implicit_cases[1], real_subagent_available=False
    )
    _assert_adaptive(unavailable, "unavailable", delegation_allowed=False)
    assert unavailable["execution"]["mode"] == "single-agent-fallback", unavailable
    assert unavailable["execution"]["temporary_delegation_active"] is False, unavailable

    unknown = route_engine.decide_route(user_text=implicit_cases[2])
    _assert_adaptive(unknown, "unknown", delegation_allowed=False)
    assert unknown["execution"]["mode"] == "host-dependent", unknown
    assert unknown["execution"]["temporary_delegation_active"] is False, unknown
    assert unknown["execution"]["capability_dependent"] is True, unknown

    assert project_host_delegation(True)["status"] == "available"
    assert project_host_delegation(False)["status"] == "unavailable"
    assert project_host_delegation(None)["status"] == "unknown"
    assert project_host_delegation({"available": True})["status"] == "available"

    compact_assignment = validate_assignment_context(
        {
            "goal": "inspect API callers",
            "scope_kernel_digest": "sha256:scope-kernel-example",
            "read_scope": ["src/api"],
            "write_scope": [],
            "relevant_nodes": ["Login API"],
            "relevant_files": ["src/api/login.py"],
            "output_contract": {
                "status": True,
                "findings": True,
                "relevant_files": True,
                "evidence": True,
                "recommended_action": True,
                "blockers": True,
                "follow_up_findings": True,
            },
        }
    )
    assert compact_assignment["read_scope"] == ["src/api"]
    try:
        validate_assignment_context(
            {**compact_assignment, "full_task_history": "unsharded conversation"}
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("unsharded full task history must be rejected")

    telemetry = build_activation_telemetry(
        host_delegation={"status": "available", "source": "host-contract-fixture"},
        assignments=[
            {
                "assignment_id": "inspect-api",
                "runtime_agent_id": "runtime-agent-1",
                "started_at": "2026-08-10T10:00:00Z",
                "finished_at": "2026-08-10T10:00:04Z",
                "read_scope": ["src/api"],
                "write_scope": [],
            },
            {
                "assignment_id": "inspect-tests",
                "spawn_call_id": "spawn-call-2",
                "started_at": "2026-08-10T10:00:01Z",
                "finished_at": "2026-08-10T10:00:03Z",
                "read_scope": ["tests"],
                "write_scope": [],
            },
        ],
        discovery_observations=[
            {
                "actor": "main",
                "operation": "repo_inventory",
                "scope": ".",
                "files_opened": 1,
            },
            {
                "actor": "main",
                "operation": "graph_query",
                "scope": "Login",
            },
            {
                "actor": "worker:inspect-api",
                "operation": "git_status",
                "scope": ".",
            },
            {
                "actor": "worker:inspect-tests",
                "operation": "git_diff",
                "scope": "tests",
            },
        ],
        files_opened=7,
        verification_duration_seconds=1.25,
        comparison_key="activation-contract-fixture",
    )
    execution = telemetry["parallel_execution"]
    discovery = telemetry["shared_discovery"]
    assert execution["reported_assignment_interval_count"] == 2, telemetry
    assert execution["spawn_count"] is None, telemetry
    assert execution["peak_concurrent_agents"] == 2, telemetry
    assert execution["wall_clock_seconds"] == 4.0, telemetry
    assert execution["estimated_serial_work_seconds"] == 6.0, telemetry
    assert execution["agent_seconds_overlap"] == 2.0, telemetry
    assert execution["wall_time_with_concurrency_seconds"] == 2.0, telemetry
    assert discovery["repo_inventory_calls"] == 1, telemetry
    assert discovery["graph_queries"] == 1, telemetry
    assert discovery["worker_git_status_calls"] == 1, telemetry
    assert discovery["worker_git_diff_calls"] == 1, telemetry
    assert discovery["duplicate_repo_scan_count"] == 0, telemetry
    assert discovery["duplicate_graph_query_count"] == 0, telemetry
    assert telemetry["execution"]["temporary_delegation_observed"] is True, telemetry
    assert telemetry["execution"]["temporary_delegation_active"] is None, telemetry
    assert telemetry["execution"]["activation_verification"] == "unverified", telemetry

    duplicate_assignment = dict(telemetry["parallel_execution"]["assignments"][1])
    duplicate_assignment["assignment_id"] = "inspect-api"
    try:
        build_activation_telemetry(
            host_delegation=True,
            assignments=[telemetry["parallel_execution"]["assignments"][0], duplicate_assignment],
            discovery_observations=[],
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("duplicate assignment_id must be rejected")

    duplicate_identity = dict(telemetry["parallel_execution"]["assignments"][1])
    duplicate_identity["spawn_call_id"] = None
    duplicate_identity["runtime_agent_id"] = "runtime-agent-1"
    try:
        build_activation_telemetry(
            host_delegation=True,
            assignments=[telemetry["parallel_execution"]["assignments"][0], duplicate_identity],
            discovery_observations=[],
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("duplicate runtime identity must be rejected")

    duplicate_telemetry = build_activation_telemetry(
        host_delegation=None,
        assignments=[],
        discovery_observations=[
            {"actor": "main", "operation": "repo_inventory", "scope": "./"},
            {"actor": "worker:a", "operation": "repo_inventory", "scope": "."},
            {"actor": "main", "operation": "graph_query", "scope": "Login"},
            {"actor": "worker:b", "operation": "graph_query", "scope": "Login"},
        ],
        verification_duration_seconds=0.0,
    )
    assert duplicate_telemetry["shared_discovery"]["duplicate_repo_scan_count"] == 1
    assert duplicate_telemetry["shared_discovery"]["duplicate_graph_query_count"] == 1
    assert duplicate_telemetry["shared_discovery"]["worker_duplicate_after_main_count"] == 2
    assert duplicate_telemetry["execution"]["temporary_delegation_observed"] is False
    assert duplicate_telemetry["execution"]["temporary_delegation_active"] is None

    single_agent_telemetry = build_activation_telemetry(
        host_delegation=False,
        assignments=[
            {
                "assignment_id": "single-agent-work",
                "runtime_agent_id": "main-agent",
                "started_at": 0.0,
                "finished_at": 6.0,
                "read_scope": ["src"],
                "write_scope": [],
            }
        ],
        discovery_observations=[
            {"actor": "main", "operation": "repo_inventory", "scope": "."}
        ],
        verification_duration_seconds=2.0,
        comparison_key="activation-contract-fixture",
    )
    ab_probe = compare(single_agent_telemetry, telemetry)
    assert ab_probe["analysis_only"] is True
    assert ab_probe["single_agent"]["wall_clock_seconds"] == 6.0
    assert ab_probe["parallel"]["wall_clock_seconds"] == 4.0
    assert ab_probe["wall_clock_speedup"] is None
    assert ab_probe["evidence"]["real_codex_ab_verified"] is False

    malformed = dict(single_agent_telemetry)
    malformed.pop("verification_duration_seconds")
    try:
        compare(malformed, telemetry)
    except ValueError:
        pass
    else:
        raise AssertionError("A/B report must reject missing required metrics")

    missing_peak = {
        **single_agent_telemetry,
        "parallel_execution": {
            key: value
            for key, value in single_agent_telemetry["parallel_execution"].items()
            if key not in {"peak_agents", "peak_concurrent_agents"}
        },
    }
    try:
        compare(missing_peak, telemetry)
    except ValueError:
        pass
    else:
        raise AssertionError("A/B report must reject missing agent-count metrics")

    result = {
        "status": "pass",
        "route_activation": {
            "implicit_nontrivial_cases": len(implicit_routes),
            "adaptive_without_parallel_keywords": True,
            "trivial_single_agent_override": True,
            "host_available_route_permission": True,
            "host_unavailable_single_agent_fallback": True,
            "host_unknown_host_dependent": True,
        },
        "context_sharding": {"contract_verified": True},
        "telemetry": telemetry,
        "duplicate_counter_probe": duplicate_telemetry["shared_discovery"],
        "ab_report_probe": ab_probe,
        "evidence": {
            "synthetic_scheduler": {"verified": False, "reason": "covered by parallelism_speed_selftest.py"},
            "route_activation": {"verified": True},
            "host_spawn_binding": {
                "verified": False,
                "contract_verified": True,
                "level": "contract-shaped started/finished identity events",
                "reason": "no native Host spawn was performed by this selftest",
            },
            "real_codex_wall_clock_speedup": {
                "verified": False,
                "status": "unverified",
                "reason": "no real Codex single-agent/parallel A/B was executed",
            },
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
