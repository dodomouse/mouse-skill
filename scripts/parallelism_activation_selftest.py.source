#!/usr/bin/env python3
"""Real-world activation contract regression (not a scheduling benchmark)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import parallelism_activation_contract as activation_contract
from parallelism_activation_contract import (
    ActivationContractError,
    build_activation_telemetry,
    build_parallel_decision as _build_parallel_decision,
    compose_delegation_outcome,
    project_host_delegation,
    validate_assignment_context,
)
from parallelism_ab_report import compare


ROOT = Path(__file__).resolve().parent.parent
SCOPE_KERNEL_DIGEST = "sha256:" + "a" * 64


def build_parallel_decision(**kwargs: object) -> dict[str, object]:
    return _build_parallel_decision(
        scope_kernel_digest=SCOPE_KERNEL_DIGEST,
        **kwargs,
    )


def _opportunity(
    identifier: str,
    scope: str,
    *,
    write_scope: list[str] | None = None,
    blocking_dependency: bool = False,
) -> dict[str, object]:
    return {
        "id": identifier,
        "goal": f"inspect {scope}",
        "read_scope": [scope],
        "write_scope": write_scope or [],
        "blocking_dependency": blocking_dependency,
    }


def load_route_engine() -> ModuleType:
    path = ROOT / "scripts" / "wuyong_route_engine.py"
    spec = importlib.util.spec_from_file_location("activation_route_engine", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load route engine: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NONTRIVIAL_DEFAULT_EXPECTATIONS = {
    "available": ("spawn-eligible-helper", True, 1),
    "unavailable": ("single-agent-fallback", False, 0),
    "unknown": ("lightweight-spawn-probe", True, 1),
}


def _assert_nontrivial_default(
    route: dict[str, object],
    host_status: str,
) -> None:
    parallelism = route.get("parallelism")
    host = route.get("host_delegation")
    execution = route.get("execution")
    assert isinstance(parallelism, dict), route
    assert isinstance(host, dict), route
    assert isinstance(execution, dict), route
    mode, allowed, requested = NONTRIVIAL_DEFAULT_EXPECTATIONS[host_status]
    assert parallelism["policy"] == "opportunistic-safe-fanout", route
    assert parallelism["trivial_override"] is False, route
    assert parallelism["nontrivial_default_helper"] is True, route
    assert "nontrivial-task-default" in parallelism["helper_trigger_reasons"], route
    assert host["status"] == host_status, route
    assert execution["temporary_delegation_eligible"] is True, route
    assert execution["temporary_delegation_allowed"] is allowed, route
    assert execution["temporary_delegation_active"] is False, route
    assert execution["mode"] == mode, route
    assert execution["requested_helper_count"] == requested, route
    assert execution["parallel_opportunity_discovery_required"] is True, route
    assert execution["fanout_checkpoint"] == (
        "post-initial-scope-pre-deep-discovery"
    ), route
    assert execution["opportunity_discovery_action"] == (
        "identify-eligible-helper-then-spawn"
    ), route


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
        _assert_nontrivial_default(route, "available")

    pagination = route_engine.decide_route(
        user_text="修复 API pagination bug",
        real_subagent_available=True,
        useful_parallel_opportunities=1,
    )
    assert pagination["execution"]["mode"] == "spawn-eligible-helper"
    race = route_engine.decide_route(
        user_text="修复这个 state machine 的 race condition",
        real_subagent_available=True,
        useful_parallel_opportunities=1,
    )
    assert race["execution"]["mode"] == "spawn-eligible-helper"
    many_helpers = route_engine.decide_route(
        user_text="调查跨模块兼容性问题",
        real_subagent_available=True,
        useful_parallel_opportunities=5,
    )
    assert many_helpers["execution_mode"] == "direct-execution"
    assert many_helpers["temporary_delegation_requires_workflow"] is False

    trivial = route_engine.decide_route(
        user_text="修改 README 一个错别字。", real_subagent_available=True
    )
    assert trivial["parallelism"]["trivial_override"] is True, trivial
    assert trivial["parallelism"]["task_shape_trivial"] is True, trivial
    assert trivial["parallelization_preference"] == "opportunistic-safe-fanout", trivial
    assert trivial["execution"]["mode"] == "single-agent", trivial
    assert trivial["execution"]["requested_helper_count"] == 0, trivial
    assert trivial["execution"]["temporary_delegation_eligible"] is False, trivial
    assert trivial["execution"]["temporary_delegation_active"] is False, trivial

    unavailable = route_engine.decide_route(
        user_text=implicit_cases[1], real_subagent_available=False
    )
    _assert_nontrivial_default(unavailable, "unavailable")
    assert unavailable["execution"]["temporary_delegation_active"] is False, unavailable

    unknown = route_engine.decide_route(user_text=implicit_cases[2])
    _assert_nontrivial_default(unknown, "unknown")
    assert unknown["execution"]["temporary_delegation_active"] is False, unknown
    assert unknown["execution"]["capability_dependent"] is True, unknown
    unknown_with_opportunity = route_engine.decide_route(
        user_text=implicit_cases[2], useful_parallel_opportunities=1
    )
    assert unknown_with_opportunity["execution"]["mode"] == "lightweight-spawn-probe"
    assert unknown_with_opportunity["execution"]["lightweight_spawn_attempt_allowed"] is True

    assert project_host_delegation(True)["status"] == "available"
    assert project_host_delegation(False)["status"] == "unavailable"
    assert project_host_delegation(None)["status"] == "unknown"
    assert project_host_delegation({"available": True})["status"] == "available"

    spawn_decision = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("api", "src/api"),
            _opportunity("tests", "tests"),
        ],
        host_delegation={"status": "available", "source": "host-contract-fixture"},
        host_useful_capacity=3,
    )
    assert spawn_decision["decision"] == {
        "spawn_requested": True,
        "requested_agent_count": 2,
        "requested_opportunity_ids": ["api", "tests"],
        "lightweight_host_probe": False,
        "reason": "default-spawn-for-useful-safe-overlap",
        "fallback_reason": None,
    }, spawn_decision
    assert spawn_decision["ephemeral"] is True
    assert spawn_decision["scope_kernel_digest"] == SCOPE_KERNEL_DIGEST
    assert str(spawn_decision["decision_digest"]).startswith("sha256:")

    one_opportunity = build_parallel_decision(
        parallel_opportunities=[_opportunity("test-scout", "tests")],
        host_delegation=True,
    )
    assert one_opportunity["decision"]["spawn_requested"] is True
    assert one_opportunity["decision"]["requested_agent_count"] == 1
    assert one_opportunity["decision"]["requested_opportunity_ids"] == ["test-scout"]
    assert set(one_opportunity["parallel_opportunities"][0]) == {
        "id",
        "goal",
        "read_scope",
        "write_scope",
        "blocking_dependency",
    }
    unavailable_decision = build_parallel_decision(
        parallel_opportunities=spawn_decision["parallel_opportunities"],
        host_delegation=False,
    )
    assert unavailable_decision["decision"]["fallback_reason"] == "host_unavailable"
    assert unavailable_decision["host"]["useful_capacity"] == 0
    unknown_decision = build_parallel_decision(
        parallel_opportunities=spawn_decision["parallel_opportunities"],
        host_delegation=None,
    )
    assert unknown_decision["decision"]["spawn_requested"] is True
    assert unknown_decision["decision"]["lightweight_host_probe"] is True
    assert unknown_decision["decision"]["requested_agent_count"] == 1
    assert unknown_decision["host"]["useful_capacity"] is None
    conflict_decision = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("writer-a", "src", write_scope=["src/shared.py"]),
            _opportunity("writer-b", "src", write_scope=["src/shared.py"]),
            _opportunity("reviewer", "src/shared.py"),
        ],
        host_delegation=True,
    )
    assert conflict_decision["decision"]["requested_opportunity_ids"] == ["reviewer"]
    assert conflict_decision["parallel_writers"]["serialized_conflict_groups"] == [
        ["writer-a", "writer-b"]
    ]
    dependency_decision = build_parallel_decision(
        parallel_opportunities=[
            _opportunity(
                "protocol-result", "spec", blocking_dependency=True
            ),
            _opportunity("test-scout", "tests"),
        ],
        host_delegation=True,
    )
    assert dependency_decision["decision"]["requested_opportunity_ids"] == [
        "protocol-result",
        "test-scout",
    ]
    assert dependency_decision["assistive_fanout"]["blocking_dependency_ids"] == [
        "protocol-result"
    ]
    assert dependency_decision["assistive_fanout"]["wait_at_consumer_ids"] == [
        "protocol-result"
    ]
    blocking_only = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("protocol-only", "spec", blocking_dependency=True)
        ],
        host_delegation=True,
    )
    assert blocking_only["decision"]["requested_opportunity_ids"] == ["protocol-only"]
    blocking_capacity_one = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("blocking-a", "spec/a", blocking_dependency=True),
            _opportunity("blocking-b", "spec/b", blocking_dependency=True),
        ],
        host_delegation=True,
        host_useful_capacity=1,
    )
    assert blocking_capacity_one["decision"]["requested_opportunity_ids"] == [
        "blocking-a"
    ]
    assert blocking_capacity_one["assistive_fanout"]["blocking_dependency_ids"] == [
        "blocking-a",
        "blocking-b",
    ]
    assert blocking_capacity_one["assistive_fanout"]["requested_blocking_ids"] == [
        "blocking-a"
    ]
    assert blocking_capacity_one["assistive_fanout"]["wait_at_consumer_ids"] == [
        "blocking-a"
    ]
    unknown_blocking = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("protocol-probe", "spec", blocking_dependency=True)
        ],
        host_delegation=None,
    )
    assert unknown_blocking["decision"]["lightweight_host_probe"] is True
    assert unknown_blocking["decision"]["requested_opportunity_ids"] == [
        "protocol-probe"
    ]
    unavailable_blocking = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("blocked-by-host", "spec", blocking_dependency=True)
        ],
        host_delegation=False,
    )
    assert unavailable_blocking["decision"]["requested_opportunity_ids"] == []
    assert unavailable_blocking["assistive_fanout"]["requested_blocking_ids"] == []
    assert unavailable_blocking["assistive_fanout"]["wait_at_consumer_ids"] == []
    resource_decision = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("writer", "device", write_scope=["device/port"]),
            _opportunity("resource-review", "tests"),
        ],
        host_delegation=True,
        resource_conflict_writer_ids=["writer"],
    )
    assert resource_decision["decision"]["requested_opportunity_ids"] == [
        "resource-review"
    ]
    mixed_resource_decision = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("writer-held", "device", write_scope=["device/port"]),
            _opportunity("tests-readonly", "tests"),
        ],
        host_delegation=True,
        resource_conflict_writer_ids=["writer-held"],
    )
    assert mixed_resource_decision["decision"]["requested_opportunity_ids"] == [
        "tests-readonly"
    ]
    assert mixed_resource_decision["parallel_writers"]["held_ids"] == ["writer-held"]
    assert mixed_resource_decision["serialization"][
        "resource_conflict_writer_ids"
    ] == ["writer-held"]
    local_resource_decision = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("writer-device", "device", write_scope=["device/port"]),
            _opportunity("writer-ui", "ui", write_scope=["ui/view.py"]),
            _opportunity("readonly-tests", "tests"),
        ],
        host_delegation=True,
        resource_conflict_writer_ids=["writer-device"],
    )
    assert local_resource_decision["decision"]["requested_opportunity_ids"] == [
        "readonly-tests",
        "writer-ui",
    ]
    assert local_resource_decision["parallel_writers"]["held_ids"] == [
        "writer-device"
    ]
    path_and_resource_local = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("writer-a", "src", write_scope=["src/shared.py"]),
            _opportunity("writer-b", "src", write_scope=["src/shared.py"]),
            _opportunity("writer-clean", "ui", write_scope=["ui/view.py"]),
            _opportunity("readonly-review", "tests"),
        ],
        host_delegation=True,
    )
    assert path_and_resource_local["decision"]["requested_opportunity_ids"] == [
        "readonly-review",
        "writer-clean",
    ]
    assert path_and_resource_local["parallel_writers"]["held_ids"] == [
        "writer-a",
        "writer-b",
    ]
    for invalid_conflicts in (["missing"], ["readonly-tests"], ["writer-ui", "writer-ui"]):
        try:
            build_parallel_decision(
                parallel_opportunities=local_resource_decision["parallel_opportunities"],
                host_delegation=True,
                resource_conflict_writer_ids=invalid_conflicts,
            )
        except ActivationContractError:
            pass
        else:
            raise AssertionError(
                f"invalid resource conflict writer ids accepted: {invalid_conflicts}"
            )
    empty_resource_conflicts = build_parallel_decision(
        parallel_opportunities=[
            _opportunity("writer-free", "src", write_scope=["src/free.py"])
        ],
        host_delegation=True,
        resource_conflict_writer_ids=[],
    )
    assert empty_resource_conflicts["parallel_writers"]["held_ids"] == []
    assert empty_resource_conflicts["decision"]["requested_opportunity_ids"] == [
        "writer-free"
    ]
    try:
        build_parallel_decision(
            parallel_opportunities=spawn_decision["parallel_opportunities"],
            host_delegation=True,
            spawn_overhead_not_worth_it=True,
        )
    except ActivationContractError as exc:
        assert "cannot suppress" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("spawn overhead suppressed the mandatory Wizard helper")
    capacity_one = build_parallel_decision(
        parallel_opportunities=spawn_decision["parallel_opportunities"],
        host_delegation=True,
        host_useful_capacity=1,
    )
    assert capacity_one["host"]["useful_capacity"] == 1
    assert capacity_one["decision"]["spawn_requested"] is True
    assert capacity_one["decision"]["requested_agent_count"] == 1
    capacity_zero = build_parallel_decision(
        parallel_opportunities=spawn_decision["parallel_opportunities"],
        host_delegation=True,
        host_useful_capacity=0,
    )
    assert capacity_zero["decision"]["reason"] == "host-capacity-unavailable"
    many_opportunities = [_opportunity(f"helper-{index}", f"scope/{index}") for index in range(10)]
    capped = build_parallel_decision(
        parallel_opportunities=many_opportunities,
        host_delegation=True,
        host_useful_capacity=10,
    )
    assert capped["decision"]["requested_agent_count"] == 4
    assert capped["agent_concurrency"]["max_concurrent_agents"] == 5
    assert capped["agent_concurrency"]["max_concurrent_helpers"] == 4
    one_slot = build_parallel_decision(
        parallel_opportunities=many_opportunities,
        host_delegation=True,
        host_useful_capacity=10,
        active_agent_count=4,
    )
    assert one_slot["decision"]["requested_agent_count"] == 1
    at_limit = build_parallel_decision(
        parallel_opportunities=many_opportunities,
        host_delegation=True,
        host_useful_capacity=10,
        active_agent_count=5,
    )
    assert at_limit["decision"]["requested_agent_count"] == 0
    assert at_limit["decision"]["fallback_reason"] == "agent_concurrency_limit"
    capacity_telemetry = build_activation_telemetry(
        host_delegation=True,
        assignments=[],
        discovery_observations=[],
        parallel_decision=capacity_one,
    )
    assert capacity_telemetry["parallel_decision"] == capacity_one
    assert capacity_telemetry["spawn"]["requested_count"] == 1
    assert capacity_telemetry["spawn"]["fallback_reason"] is None
    repeated_decision = build_parallel_decision(
        parallel_opportunities=spawn_decision["parallel_opportunities"],
        host_delegation={"status": "available", "source": "host-contract-fixture"},
        host_useful_capacity=3,
    )
    assert repeated_decision["decision_digest"] == spawn_decision["decision_digest"]
    try:
        build_parallel_decision(parallel_opportunities=[], host_delegation=True)
    except ActivationContractError as exc:
        assert "requires at least one" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("empty Wizard helper opportunity was accepted")
    for bad_host, bad_capacity in ((False, 1), (None, 0)):
        try:
            build_parallel_decision(
                parallel_opportunities=spawn_decision["parallel_opportunities"],
                host_delegation=bad_host,
                host_useful_capacity=bad_capacity,
            )
        except ActivationContractError:
            pass
        else:
            raise AssertionError("Host status must constrain useful capacity")
    trivial_decision = build_parallel_decision(
        parallel_opportunities=[_opportunity("typo", "README.md")],
        host_delegation=True,
        task_trivial=True,
    )
    assert trivial_decision["decision"]["spawn_requested"] is True
    assert trivial_decision["decision"]["requested_agent_count"] == 1
    trivial_overhead = build_parallel_decision(
        parallel_opportunities=[_opportunity("typo", "README.md")],
        host_delegation=True,
        task_trivial=True,
        spawn_overhead_not_worth_it=True,
    )
    assert trivial_overhead["decision"]["spawn_requested"] is False
    assert trivial_overhead["decision"]["requested_agent_count"] == 0
    assert trivial_overhead["decision"]["fallback_reason"] == "spawn_overhead_not_worth_it"
    assert (
        activation_contract._validated_parallel_decision(trivial_overhead)
        == trivial_overhead
    )
    for retired_field, value in (("estimated_weight", "small"), ("depends_on", [])):
        try:
            build_parallel_decision(
                parallel_opportunities=[
                    {**_opportunity("legacy", "src"), retired_field: value}
                ],
                host_delegation=True,
            )
        except ActivationContractError:
            pass
        else:
            raise AssertionError(f"retired opportunity field accepted: {retired_field}")

    compact_assignment = validate_assignment_context(
        {
            "assignment_id": "inspect-api",
            "goal": "inspect API callers",
            "scope_kernel_digest": "sha256:scope-kernel-example",
            "read_scope": ["src/api"],
            "write_scope": [],
            "blocking_dependency": False,
            "output_contract": {
                "status": True,
                "findings": True,
                "evidence_refs": True,
                "changed_files": True,
                "risks": True,
                "recommended_next_action": True,
            },
        }
    )
    assert compact_assignment["read_scope"] == ["src/api"]
    assert compact_assignment["write_scope"] == []
    noncritical_timeout = compose_delegation_outcome(
        implementation_status="pass",
        verification_status="pass",
        helper_results=[
            {
                "id": "test-scout",
                "status": "timed_out",
                "completion_critical": False,
                "replacement_evidence": False,
            }
        ],
    )
    assert noncritical_timeout["delegation_status"] == "degraded"
    assert noncritical_timeout["overall_status"] == "pass"
    critical_timeout = compose_delegation_outcome(
        implementation_status="pass",
        verification_status="pass",
        helper_results=[
            {
                "id": "protocol-version",
                "status": "timed_out",
                "completion_critical": True,
                "replacement_evidence": False,
            }
        ],
    )
    assert critical_timeout["blocking_dependency_action"] == "wait"
    assert critical_timeout["overall_status"] == "unverified"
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
                "assignment_id": "api",
                "runtime_agent_id": "runtime-agent-1",
                "started_at": "2026-08-10T10:00:00Z",
                "finished_at": "2026-08-10T10:00:04Z",
                "read_scope": ["src/api"],
                "write_scope": [],
            },
            {
                "assignment_id": "tests",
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
                "actor": "worker:api",
                "operation": "git_status",
                "scope": ".",
                "assignment_id": "api",
                "runtime_agent_id": "runtime-agent-1",
            },
            {
                "actor": "worker:tests",
                "operation": "git_diff",
                "scope": "tests",
                "assignment_id": "tests",
                "spawn_call_id": "spawn-call-2",
            },
        ],
        files_opened=7,
        verification_duration_seconds=1.25,
        comparison_key="activation-contract-fixture",
        parallel_decision=spawn_decision,
    )
    execution = telemetry["parallel_execution"]
    discovery = telemetry["shared_discovery"]
    assert execution["reported_assignment_interval_count"] == 2, telemetry
    assert execution["spawn_count"] is None, telemetry
    assert execution["peak_concurrent_agents"] == 2, telemetry
    assert execution["peak_concurrent_helpers"] == 2, telemetry
    assert execution["peak_concurrent_agents_including_main"] == 3, telemetry
    assert execution["measurement_scope"] == "reported_assignment_batch_plus_main", telemetry
    assert execution["task_tree_peak_agents_upper_bound"] == 3, telemetry

    near_cap_decision = build_parallel_decision(
        task_trivial=False,
        host_delegation={
            "status": "available",
            "source": "host-contract-fixture",
            "useful_capacity": 4,
        },
        parallel_opportunities=[_opportunity("last-slot", "src/last-slot")],
        host_useful_capacity=4,
        active_agent_count=4,
    )
    near_cap_telemetry = build_activation_telemetry(
        host_delegation={
            "status": "available",
            "source": "host-contract-fixture",
            "useful_capacity": 4,
        },
        assignments=[
            {
                "assignment_id": "last-slot",
                "runtime_agent_id": "runtime-last-slot",
                "started_at": "2026-08-17T00:00:00Z",
                "finished_at": "2026-08-17T00:00:10Z",
                "read_scope": ["src/last-slot"],
                "write_scope": [],
            }
        ],
        discovery_observations=[],
        parallel_decision=near_cap_decision,
    )
    assert (
        near_cap_telemetry["parallel_execution"]["task_tree_peak_agents_upper_bound"]
        == 5
    ), near_cap_telemetry
    near_cap_native_projection = {
        "_capability_index": 0,
        "status": "verified",
        "source": "native:_codex_host_delegation:abi1",
        "activation_verified": True,
        "interval_verified": True,
        "assignment_id": "last-slot",
        "scope_kernel_digest": near_cap_decision["scope_kernel_digest"],
        "decision_digest": near_cap_decision["decision_digest"],
        "runtime_agent_id": "runtime-native-last-slot",
        "spawn_call_id": None,
        "started_at": "2026-08-17T00:00:00Z",
        "finished_at": "2026-08-17T00:00:10Z",
        "read_scope": ["src/last-slot"],
        "write_scope": [],
    }
    original_consume_native = activation_contract._consume_native_activations
    activation_contract._consume_native_activations = lambda capabilities: (
        [near_cap_native_projection],
        [],
    )
    try:
        near_cap_native_only = build_activation_telemetry(
            host_delegation={
                "status": "available",
                "source": "host-contract-fixture",
                "useful_capacity": 4,
            },
            assignments=[],
            discovery_observations=[],
            parallel_decision=near_cap_decision,
            native_activation_capabilities=[object()],
        )
    finally:
        activation_contract._consume_native_activations = original_consume_native
    assert near_cap_native_only["spawn"]["activation_verified"] is True
    assert (
        near_cap_native_only["parallel_execution"]["task_tree_peak_agents_upper_bound"]
        == 5
    ), near_cap_native_only

    too_many_overlapping_helpers = [
        {
            "assignment_id": f"overflow-{index}",
            "runtime_agent_id": f"runtime-overflow-{index}",
            "started_at": "2026-08-17T00:00:00Z",
            "finished_at": "2026-08-17T00:00:10Z",
            "read_scope": [f"scope-{index}"],
            "write_scope": [],
        }
        for index in range(5)
    ]
    try:
        activation_contract.aggregate_parallel_execution(too_many_overlapping_helpers)
    except activation_contract.ActivationContractError as exc:
        assert "exceeds the task-tree ceiling" in str(exc), exc
    else:
        raise AssertionError("five concurrent helpers must exceed Main-inclusive ceiling")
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
    assert telemetry["spawn"]["requested_count"] == 2, telemetry
    assert telemetry["spawn"]["observed_count"] == 2, telemetry
    assert telemetry["spawn"]["activation_verified"] is False, telemetry
    assert telemetry["spawn"]["status"] == "contract-observed-not-native-verified", telemetry
    assert telemetry["parallel_funnel"] == {
        "opportunistic_tasks": 1,
        "useful_parallel_task_ge_1": 1,
        "spawn_requested": 1,
        "spawn_observed": 1,
        "spawn_verified": 0,
    }, telemetry
    assert not {"task_id", "codex_context", "codex_artifact"}.intersection(telemetry)
    assert execution["execution_concurrency"]["is_speedup_measurement"] is False
    assert telemetry["parallel_efficiency"]["status"] == "unverified"
    assert telemetry["parallel_efficiency"]["metrics"] is None
    worker_observations = discovery["observations"]
    assert worker_observations[2]["assignment_id"] == "api"
    assert worker_observations[2]["runtime_agent_id"] == "runtime-agent-1"
    assert worker_observations[3]["spawn_call_id"] == "spawn-call-2"

    requested_not_observed = build_activation_telemetry(
        host_delegation=True,
        assignments=[],
        discovery_observations=[],
        parallel_decision=spawn_decision,
    )
    assert requested_not_observed["spawn"] == {
        "requested_count": 2,
        "observed_count": 0,
        "activation_verified": False,
        "status": "requested-not-yet-observed",
        "fallback_reason": None,
    }
    terminal_failure = build_activation_telemetry(
        host_delegation=True,
        assignments=[],
        discovery_observations=[],
        parallel_decision=spawn_decision,
        spawn_observation_terminal=True,
        host_spawn_failed=True,
    )
    assert terminal_failure["spawn"]["status"] == "host-spawn-failed"
    assert terminal_failure["spawn"]["fallback_reason"] == "host_spawn_failed"
    blocking_requested_not_observed = build_activation_telemetry(
        host_delegation=True,
        assignments=[],
        discovery_observations=[],
        parallel_decision=blocking_capacity_one,
    )
    assert blocking_requested_not_observed["blocking_helpers"] == {
        "blocking_dependency_ids": ["blocking-a", "blocking-b"],
        "requested_blocking_ids": ["blocking-a"],
        "observed_blocking_ids": [],
        "active_blocking_ids": [],
        "wait_at_consumer_ids": [],
    }
    blocking_terminal_failure = build_activation_telemetry(
        host_delegation=True,
        assignments=[],
        discovery_observations=[],
        parallel_decision=blocking_capacity_one,
        spawn_observation_terminal=True,
        host_spawn_failed=True,
    )
    assert blocking_terminal_failure["spawn"]["status"] == "host-spawn-failed"
    assert blocking_terminal_failure["blocking_helpers"]["observed_blocking_ids"] == []
    assert blocking_terminal_failure["blocking_helpers"]["active_blocking_ids"] == []
    assert blocking_terminal_failure["blocking_helpers"]["wait_at_consumer_ids"] == []
    blocking_observed = build_activation_telemetry(
        host_delegation=True,
        assignments=[
            {
                "assignment_id": "blocking-a",
                "runtime_agent_id": "runtime-blocking-a",
                "started_at": "2026-08-10T10:00:00Z",
                "finished_at": "2026-08-10T10:00:01Z",
                "read_scope": ["spec/a"],
                "write_scope": [],
            }
        ],
        discovery_observations=[],
        parallel_decision=blocking_capacity_one,
    )
    assert blocking_observed["blocking_helpers"]["observed_blocking_ids"] == [
        "blocking-a"
    ]
    assert blocking_observed["blocking_helpers"]["active_blocking_ids"] == []
    assert blocking_observed["blocking_helpers"]["wait_at_consumer_ids"] == [
        "blocking-a"
    ]
    try:
        build_activation_telemetry(
            host_delegation=True,
            assignments=[
                {
                    "assignment_id": "blocking-b",
                    "runtime_agent_id": "runtime-blocking-b",
                    "started_at": "2026-08-10T10:00:00Z",
                    "finished_at": "2026-08-10T10:00:01Z",
                    "read_scope": ["spec/b"],
                    "write_scope": [],
                }
            ],
            discovery_observations=[],
            parallel_decision=blocking_capacity_one,
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("unrequested blocking observation must fail closed")
    blocking_native_state = activation_contract._blocking_helper_state(
        blocking_capacity_one,
        observed_assignments=[],
        native_assignments=[{"assignment_id": "blocking-a"}],
    )
    assert blocking_native_state["active_blocking_ids"] == ["blocking-a"]
    assert blocking_native_state["wait_at_consumer_ids"] == ["blocking-a"]
    try:
        build_activation_telemetry(
            host_delegation=True,
            assignments=[],
            discovery_observations=[],
            parallel_decision=spawn_decision,
            host_spawn_failed=True,
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("Host failure requires terminal observation")
    mapping_only = build_activation_telemetry(
        host_delegation=True,
        assignments=[],
        discovery_observations=[],
        parallel_decision=spawn_decision,
        native_activation_capabilities=[
            {"status": "verified", "activation_verified": True}
        ],
    )
    assert mapping_only["execution"]["temporary_delegation_active"] is None
    assert mapping_only["spawn"]["activation_verified"] is False
    assert mapping_only["native_activation"]["valid_count"] == 0
    assert mapping_only["native_activation"]["failure_count"] == 1

    # Contract-level binding probes use already-consumed projection shapes. They
    # exercise correlation and partial aggregation only; they are not native
    # activation evidence and never pass through public telemetry as verified.
    matching_projection = {
        "_capability_index": 0,
        "assignment_id": "api",
        "scope_kernel_digest": spawn_decision["scope_kernel_digest"],
        "decision_digest": spawn_decision["decision_digest"],
        "runtime_agent_id": "runtime-api",
        "spawn_call_id": None,
        "started_at": "2026-08-10T10:00:00Z",
        "finished_at": "2026-08-10T10:00:01Z",
        "read_scope": ["src/api"],
        "write_scope": [],
    }
    cross_task_projection = {
        **matching_projection,
        "_capability_index": 1,
        "scope_kernel_digest": "sha256:" + "b" * 64,
    }
    bound, binding_failures = activation_contract._bind_native_activations(
        [matching_projection, cross_task_projection],
        [{"index": 2, "reason": "capability-consumption-rejected"}],
        spawn_decision,
    )
    assert [item["assignment_id"] for item in bound] == ["api"]
    assert binding_failures == [
        {"index": 2, "reason": "capability-consumption-rejected"},
        {
            "index": 1,
            "assignment_id": "api",
            "reason": "scope-kernel-digest-mismatch",
        },
    ]
    wrong_decision_projection = {
        **matching_projection,
        "decision_digest": "sha256:" + "c" * 64,
    }
    bound, binding_failures = activation_contract._bind_native_activations(
        [wrong_decision_projection], [], spawn_decision
    )
    assert not bound
    assert binding_failures[0]["reason"] == "decision-digest-mismatch"
    for field, replacement, expected_reason in (
        (
            "assignment_id",
            "missing",
            "assignment-not-requested-by-parallel-decision",
        ),
        ("read_scope", ["other"], "assignment-read-scope-mismatch"),
        ("write_scope", ["other"], "assignment-write-scope-mismatch"),
    ):
        mismatched = {**matching_projection, field: replacement}
        bound, binding_failures = activation_contract._bind_native_activations(
            [mismatched], [], spawn_decision
        )
        assert not bound
        assert binding_failures[0]["reason"] == expected_reason
    unrequested_blocking_projection = {
        **matching_projection,
        "assignment_id": "blocking-b",
        "scope_kernel_digest": blocking_capacity_one["scope_kernel_digest"],
        "decision_digest": blocking_capacity_one["decision_digest"],
        "read_scope": ["spec/b"],
    }
    bound, binding_failures = activation_contract._bind_native_activations(
        [unrequested_blocking_projection], [], blocking_capacity_one
    )
    assert not bound
    assert binding_failures[0]["reason"] == (
        "assignment-not-requested-by-parallel-decision"
    )
    tampered_decision = dict(spawn_decision)
    tampered_decision["scope_kernel_digest"] = "sha256:" + "d" * 64
    try:
        build_activation_telemetry(
            host_delegation=True,
            assignments=[],
            discovery_observations=[],
            parallel_decision=tampered_decision,
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("tampered Scope/decision correlation must fail closed")
    tampered_wait = json.loads(json.dumps(blocking_capacity_one))
    tampered_wait["assistive_fanout"]["wait_at_consumer_ids"] = [
        "blocking-a",
        "blocking-b",
    ]
    try:
        build_activation_telemetry(
            host_delegation=True,
            assignments=[],
            discovery_observations=[],
            parallel_decision=tampered_wait,
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("tampered blocking wait projection must fail closed")
    try:
        build_activation_telemetry(
            host_delegation=False,
            assignments=[],
            discovery_observations=[],
            parallel_decision=spawn_decision,
        )
    except ActivationContractError:
        pass
    else:
        raise AssertionError("decision and telemetry Host status mismatch must fail")

    duplicate_assignment = dict(telemetry["parallel_execution"]["assignments"][1])
    duplicate_assignment["assignment_id"] = "api"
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
            {
                "actor": "worker:a",
                "operation": "repo_inventory",
                "scope": ".",
                "assignment_id": "a",
                "runtime_agent_id": "runtime-a",
            },
            {"actor": "main", "operation": "graph_query", "scope": "Login"},
            {
                "actor": "worker:b",
                "operation": "graph_query",
                "scope": "Login",
                "assignment_id": "b",
                "spawn_call_id": "spawn-b",
            },
        ],
        verification_duration_seconds=0.0,
    )
    assert duplicate_telemetry["shared_discovery"]["duplicate_repo_scan_count"] == 1
    assert duplicate_telemetry["shared_discovery"]["duplicate_graph_query_count"] == 1
    assert duplicate_telemetry["shared_discovery"]["worker_duplicate_after_main_count"] == 2
    duplicate_workers = duplicate_telemetry["shared_discovery"]["duplicate_discovery_by_worker"]
    assert duplicate_workers[0]["runtime_agent_id"] == "runtime-a"
    assert duplicate_workers[1]["spawn_call_id"] == "spawn-b"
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
            "pagination_with_observed_opportunity_starts_one_helper": True,
            "single_file_race_with_observed_opportunity_starts_one_helper": True,
            "many_helpers_remain_direct_but_cap_at_four": True,
            "implicit_nontrivial_requires_opportunity_discovery": True,
            "task_without_eligible_opportunity_stays_single_agent": True,
            "host_available_route_permission_after_eligible_opportunity": True,
            "host_unavailable_single_agent_fallback": True,
            "host_unknown_lightweight_probe_after_eligible_opportunity": True,
        },
        "context_sharding": {"contract_verified": True},
        "decision_observability": {
            "useful_parallel_task_ge_1_defaults_to_spawn": True,
            "blocking_helper_spawns_early": True,
            "blocking_helper_prioritized_at_capacity_one": True,
            "wait_occurs_at_consumer_only": True,
            "conflicting_writers_only_are_serialized": True,
            "resource_conflict_holds_writer_not_reader": True,
            "noncritical_helper_failure_does_not_downgrade_task": True,
            "critical_helper_dependency_waits": True,
            "fallback_reason_observable": True,
            "spawn_request_observable": True,
            "spawn_observation_separate": True,
        },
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
