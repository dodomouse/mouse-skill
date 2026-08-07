#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import agent_result_cache
import runner_primitives
import runtime_core
import spawn_driver
import worktree_adapter


SUCCESS_STATUSES = {
    "PASS",
    "OK",
    "planned",
    "stored",
    "invalidated",
    "found",
    "not_found",
    "skipped-worktree-git-unavailable",
    "blocked_by_default",
    "single_agent_fallback",
}


def emit(payload: dict, fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    return 0 if payload.get("status") in SUCCESS_STATUSES else 1


def fail(code: str, message: str, fmt: str, recoverability: str = "fix-input") -> int:
    return emit({"status": "FAIL", "error_code": code, "message": message, "recoverability": recoverability}, fmt)


def _extract_global_options(argv: list[str]) -> list[str]:
    normalized: list[str] = []
    remaining = list(argv)
    for option in ("--format", "--runtime-root", "--artifact-root"):
        if option not in remaining:
            continue
        idx = remaining.index(option)
        if idx + 1 >= len(remaining):
            break
        value = remaining[idx + 1]
        del remaining[idx : idx + 2]
        normalized.extend([option, value])
    normalized.extend(remaining)
    return normalized


def _identity_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--runtime-agent-id", default="")
    parser.add_argument("--spawn-call-id", default="")


def _binding_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--spawn-request-id", required=True)
    parser.add_argument("--assignment-id", required=True)
    parser.add_argument("--work-unit-id", required=True)


def main() -> int:
    normalized_argv = _extract_global_options(sys.argv[1:])

    parser = argparse.ArgumentParser(prog="foundationctl.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--runtime-root", default="")
    parser.add_argument("--artifact-root", default="")
    sub = parser.add_subparsers(dest="domain")

    status = sub.add_parser("status")
    status.add_argument("--implementation-root", default="")

    runtime = sub.add_parser("runtime")
    runtime_sub = runtime.add_subparsers(dest="runtime_cmd")
    init_run = runtime_sub.add_parser("init-run")
    init_run.add_argument("--admission-contract", required=True)
    init_run.add_argument("--artifact-root", required=False)
    show = runtime_sub.add_parser("show")
    show.add_argument("--run-id", required=True)

    spawn = sub.add_parser("spawn")
    spawn_sub = spawn.add_subparsers(dest="spawn_cmd")
    spawn_plan = spawn_sub.add_parser("plan")
    spawn_plan.add_argument("--run-id", required=True)
    spawn_plan.add_argument("--work-units", required=True)
    spawn_plan.add_argument("--driver", default="auto-host-readonly")
    spawn_plan.add_argument("--host-capability", choices=("available", "unavailable"), default="unavailable")
    spawn_plan.add_argument("--real-parallel-required", action="store_true")
    emit_prompts = spawn_sub.add_parser("emit-prompts")
    emit_prompts.add_argument("--run-id", required=True)
    emit_prompts.add_argument("--output-dir", required=True)
    bind = spawn_sub.add_parser("bind")
    _binding_arguments(bind)
    _identity_arguments(bind)
    ingest = spawn_sub.add_parser("ingest-result")
    ingest.add_argument("--run-id", required=True)
    ingest.add_argument("--result", required=True)
    reconcile = spawn_sub.add_parser("reconcile-unknown")
    _binding_arguments(reconcile)
    reconcile.add_argument(
        "--outcome",
        choices=("still-unknown", "confirmed-not-started", "confirmed-completed"),
        required=True,
    )
    reconcile.add_argument("--result-reference", default="")

    cache = sub.add_parser("cache")
    cache_sub = cache.add_subparsers(dest="cache_cmd")
    lookup = cache_sub.add_parser("lookup")
    lookup.add_argument("--cache-key", required=True)
    store = cache_sub.add_parser("store")
    store.add_argument("--result", required=True)
    invalidate = cache_sub.add_parser("invalidate")
    invalidate.add_argument("--scope", required=True)
    invalidate.add_argument("--reason", required=True)

    worktree = sub.add_parser("worktree")
    worktree_sub = worktree.add_subparsers(dest="worktree_cmd")
    wt_decide = worktree_sub.add_parser("decide")
    wt_decide.add_argument("--write-candidate", action="store_true")
    wt_decide.add_argument("--risk-signals", default="")
    wt_plan = worktree_sub.add_parser("plan")
    wt_plan.add_argument("--repo", required=True)
    wt_plan.add_argument("--refs", required=True)
    wt_plan.add_argument("--mode", default="read-only")
    wt_create = worktree_sub.add_parser("create-readonly")
    wt_create.add_argument("--repo", required=True)
    wt_create.add_argument("--ref", required=True)
    wt_create.add_argument("--artifact-root", required=False)
    wt_create.add_argument("--policy-decision", default="")
    wt_create.add_argument("--confirmed-readonly-scan", action="store_true")
    wt_cleanup_plan = worktree_sub.add_parser("cleanup-plan")
    wt_cleanup_plan.add_argument("--worktree-id", required=True)
    wt_cleanup = worktree_sub.add_parser("cleanup")
    wt_cleanup.add_argument("--worktree-id", required=True)
    wt_cleanup.add_argument("--policy-decision", default="")

    primitive = sub.add_parser("primitive")
    primitive_sub = primitive.add_subparsers(dest="primitive_cmd")
    primitive_sub.add_parser("list")
    prim_validate = primitive_sub.add_parser("validate")
    prim_validate.add_argument("--contract", required=True)
    prim_plan = primitive_sub.add_parser("plan")
    prim_plan.add_argument("--contract", required=True)

    args = parser.parse_args(normalized_argv)
    fmt = args.format
    runtime_root = Path(args.runtime_root) if args.runtime_root else None
    artifact_root = Path(args.artifact_root) if args.artifact_root else None
    resolved_runtime_root = runtime_core.resolve_runtime_root(runtime_root, artifact_root)
    try:
        if args.domain == "status":
            return emit(runtime_core.status(args.implementation_root), fmt)
        if args.domain == "runtime" and args.runtime_cmd == "init-run":
            return emit(runtime_core.init_run(Path(args.admission_contract), artifact_root, runtime_root), fmt)
        if args.domain == "runtime" and args.runtime_cmd == "show":
            return emit(runtime_core.show(args.run_id, resolved_runtime_root), fmt)
        if args.domain == "spawn" and args.spawn_cmd == "plan":
            return emit(
                spawn_driver.plan(
                    args.run_id,
                    Path(args.work_units),
                    args.driver,
                    resolved_runtime_root,
                    args.host_capability,
                    args.real_parallel_required,
                ),
                fmt,
            )
        if args.domain == "spawn" and args.spawn_cmd == "emit-prompts":
            return emit(spawn_driver.emit_prompts(args.run_id, Path(args.output_dir)), fmt)
        if args.domain == "spawn" and args.spawn_cmd == "bind":
            return emit(
                spawn_driver.bind_assignment(
                    args.run_id,
                    args.spawn_request_id,
                    args.assignment_id,
                    args.work_unit_id,
                    args.runtime_agent_id,
                    args.spawn_call_id,
                    resolved_runtime_root,
                ),
                fmt,
            )
        if args.domain == "spawn" and args.spawn_cmd == "ingest-result":
            return emit(spawn_driver.ingest_result(args.run_id, Path(args.result), resolved_runtime_root), fmt)
        if args.domain == "spawn" and args.spawn_cmd == "reconcile-unknown":
            return emit(
                spawn_driver.reconcile_unknown(
                    args.run_id,
                    args.spawn_request_id,
                    args.assignment_id,
                    args.work_unit_id,
                    args.outcome,
                    args.result_reference,
                    resolved_runtime_root,
                ),
                fmt,
            )
        if args.domain == "cache" and args.cache_cmd == "lookup":
            return emit(agent_result_cache.lookup(args.cache_key, resolved_runtime_root), fmt)
        if args.domain == "cache" and args.cache_cmd == "store":
            return emit(agent_result_cache.store(Path(args.result), resolved_runtime_root), fmt)
        if args.domain == "cache" and args.cache_cmd == "invalidate":
            return emit(agent_result_cache.invalidate(args.scope, args.reason, resolved_runtime_root), fmt)
        if args.domain == "worktree" and args.worktree_cmd == "decide":
            signals = [item.strip() for item in args.risk_signals.split(",") if item.strip()]
            return emit(worktree_adapter.decide_isolation(args.write_candidate, signals), fmt)
        if args.domain == "worktree" and args.worktree_cmd == "plan":
            return emit(worktree_adapter.plan(Path(args.repo), Path(args.refs), args.mode), fmt)
        if args.domain == "worktree" and args.worktree_cmd == "create-readonly":
            return emit(worktree_adapter.create_readonly(Path(args.repo), args.ref, artifact_root, resolved_runtime_root, args.policy_decision, args.confirmed_readonly_scan), fmt)
        if args.domain == "worktree" and args.worktree_cmd == "cleanup-plan":
            return emit(worktree_adapter.cleanup_plan(args.worktree_id, resolved_runtime_root), fmt)
        if args.domain == "worktree" and args.worktree_cmd == "cleanup":
            return emit(worktree_adapter.cleanup(args.worktree_id, resolved_runtime_root, args.policy_decision), fmt)
        if args.domain == "primitive" and args.primitive_cmd == "list":
            return emit(runner_primitives.list_primitives(), fmt)
        if args.domain == "primitive" and args.primitive_cmd == "validate":
            return emit(runner_primitives.validate(Path(args.contract)), fmt)
        if args.domain == "primitive" and args.primitive_cmd == "plan":
            return emit(runner_primitives.plan(Path(args.contract)), fmt)
    except Exception as exc:
        return fail("runtime_exception", str(exc), fmt, "inspect-input-or-runtime")
    return fail("unknown_command", "Unsupported foundationctl command", fmt)


if __name__ == "__main__":
    raise SystemExit(main())
