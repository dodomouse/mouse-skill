#!/usr/bin/env python3
"""Minimal deterministic validator for wuyong-loop-task contracts and results."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


VALID_EVALUATION_DECISIONS = {
    "continue",
    "stop",
    "blocked",
    "unverified",
    "max_iterations",
    "needs_human_decision",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stable_json(data), encoding="utf-8")


def emit(payload: dict[str, Any], fmt: str, exit_code: int = 0) -> int:
    if fmt == "json":
        print(stable_json(payload), end="")
    else:
        print(payload.get("status", "UNKNOWN"))
        for key, value in payload.items():
            if key != "status":
                print(f"{key}: {value}")
    return exit_code


def as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [value]


def string_list(value: Any) -> list[str]:
    return [str(item) for item in as_list(value) if str(item).strip()]


def non_empty(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(non_empty(item) for item in value)
    if isinstance(value, dict):
        return bool(value)
    return value is not None


def positive_int(value: Any) -> bool:
    try:
        return int(value) >= 1
    except (TypeError, ValueError):
        return False


def add_error(errors: list[str], path: str, message: str) -> None:
    errors.append(f"{path}: {message}")


def validate_contract_obj(contract: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required = [
        "loop_id",
        "project_slug",
        "implementation_root",
        "goal",
        "discovery_sources",
        "state_policy",
        "iteration_policy",
        "budget",
        "maker_checker",
        "verification",
        "stop_when",
        "done_when",
    ]
    for key in required:
        if key not in contract or not non_empty(contract.get(key)):
            add_error(errors, key, "required field is missing or empty")

    iteration = contract.get("iteration_policy") if isinstance(contract.get("iteration_policy"), dict) else {}
    if iteration.get("automatic_execution") is not False:
        add_error(errors, "iteration_policy.automatic_execution", "must be false")
    if iteration.get("host_mediated_only") is not True:
        add_error(errors, "iteration_policy.host_mediated_only", "must be true")
    if iteration.get("requires_human_review_between_iterations") is not True:
        add_error(errors, "iteration_policy.requires_human_review_between_iterations", "must be true")
    if not positive_int(iteration.get("max_iterations", contract.get("budget", {}).get("max_iterations") if isinstance(contract.get("budget"), dict) else None)):
        add_error(errors, "iteration_policy.max_iterations", "must be >= 1")

    state = contract.get("state_policy") if isinstance(contract.get("state_policy"), dict) else {}
    if not state:
        add_error(errors, "state_policy", "must be an object")
    if not non_empty(state.get("context_root")):
        add_error(errors, "state_policy.context_root", "required")
    if not non_empty(state.get("artifact_root")):
        add_error(errors, "state_policy.artifact_root", "required")
    if state.get("raw_evidence_policy") != "artifact-root-only":
        add_error(errors, "state_policy.raw_evidence_policy", "must be artifact-root-only")

    budget = contract.get("budget") if isinstance(contract.get("budget"), dict) else {}
    if not budget:
        add_error(errors, "budget", "must be an object")
    for key in ("max_iterations", "max_worker_units_per_iteration", "max_modified_files_per_iteration"):
        if not positive_int(budget.get(key)):
            add_error(errors, f"budget.{key}", "must be >= 1")
    if not non_empty(budget.get("token_budget_policy")):
        add_error(errors, "budget.token_budget_policy", "required")

    maker = contract.get("maker_checker") if isinstance(contract.get("maker_checker"), dict) else {}
    if not maker:
        add_error(errors, "maker_checker", "must be an object")
    if not non_empty(maker.get("generator_role")):
        add_error(errors, "maker_checker.generator_role", "required")
    if not non_empty(maker.get("evaluator_role")):
        add_error(errors, "maker_checker.evaluator_role", "required")
    if maker.get("same_agent_self_grade_allowed") is not False:
        add_error(errors, "maker_checker.same_agent_self_grade_allowed", "must be false")

    verification = contract.get("verification") if isinstance(contract.get("verification"), dict) else {}
    if not verification:
        add_error(errors, "verification", "must be an object")
    if verification.get("verification_gate_required_for_done") is not True:
        add_error(errors, "verification.verification_gate_required_for_done", "must be true")
    evaluator = verification.get("evaluator") if isinstance(verification.get("evaluator"), dict) else {}
    verifier = verification.get("verifier") if isinstance(verification.get("verifier"), dict) else {}
    if not non_empty(evaluator.get("role") or maker.get("evaluator_role")):
        add_error(errors, "verification.evaluator.role", "required")
    if not non_empty(verifier.get("role") or verification.get("verifier_role")):
        add_error(errors, "verification.verifier.role", "required")

    if not non_empty(contract.get("stop_when")):
        add_error(errors, "stop_when", "must be non-empty")
    if not non_empty(contract.get("done_when")):
        add_error(errors, "done_when", "must be non-empty")

    for index, unit in enumerate(as_list(contract.get("work_units"))):
        if not isinstance(unit, dict):
            add_error(errors, f"work_units[{index}]", "must be object")
            continue
        if not non_empty(unit.get("work_unit_id")):
            add_error(errors, f"work_units[{index}].work_unit_id", "required")
        if not non_empty(unit.get("role")):
            add_error(errors, f"work_units[{index}].role", "required")

    return errors


def result_evidence_links(result: dict[str, Any]) -> list[str]:
    links = string_list(result.get("evidence_links")) + string_list(result.get("source_refs"))
    for finding in as_list(result.get("findings")):
        if isinstance(finding, dict):
            links.extend(string_list(finding.get("evidence_links")))
            links.extend(string_list(finding.get("source_refs")))
    gate = result.get("verification_gate")
    if isinstance(gate, dict):
        links.extend(string_list(gate.get("evidence_links")))
    return [link for link in links if link]


def has_verification_gate_evidence(result: dict[str, Any]) -> bool:
    gate = result.get("verification_gate")
    if not isinstance(gate, dict):
        return False
    status = str(gate.get("status") or "").lower()
    return status in {"pass", "passed"} and bool(string_list(gate.get("evidence_links")))


def work_unit_ids(contract: dict[str, Any]) -> set[str]:
    return {
        str(unit.get("work_unit_id"))
        for unit in as_list(contract.get("work_units"))
        if isinstance(unit, dict) and unit.get("work_unit_id")
    }


def validate_worker_result_obj(contract: dict[str, Any], state: dict[str, Any], result: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not (result.get("runtime_agent_id") or result.get("spawn_call_id")):
        add_error(errors, "runtime_agent_id|spawn_call_id", "one is required")
    if not non_empty(result.get("work_unit_id")):
        add_error(errors, "work_unit_id", "required")
    elif work_unit_ids(contract) and str(result.get("work_unit_id")) not in work_unit_ids(contract):
        add_error(errors, "work_unit_id", "unknown for contract")
    if not non_empty(result.get("status")):
        add_error(errors, "status", "required")

    status = str(result.get("status") or "").lower()
    if status == "done" and not result_evidence_links(result):
        add_error(errors, "evidence_links", "status=done requires artifact/source evidence links")

    maker = contract.get("maker_checker") if isinstance(contract.get("maker_checker"), dict) else {}
    evaluator_role = str(maker.get("evaluator_role") or "")
    producer = str(result.get("result_producer_role") or result.get("producer_role") or "").lower()
    role = str(result.get("role") or "")
    if producer == "generator" and evaluator_role and role == evaluator_role:
        add_error(errors, "role", "generator result cannot use evaluator role for self-grade")
    if result.get("same_agent_self_grade") is True or result.get("self_graded_done") is True:
        add_error(errors, "self_grade", "generator self-grade is not allowed")

    decision = str(result.get("completion_decision") or "").lower()
    if decision == "done" and not has_verification_gate_evidence(result):
        add_error(errors, "completion_decision", "done requires Verification Gate evidence")

    if result.get("verified_completion") is True and not has_verification_gate_evidence(result):
        add_error(errors, "verified_completion", "true requires Verification Gate evidence")

    return errors


def markdown_state(state: dict[str, Any]) -> str:
    return (
        "# Loop State\n\n"
        f"- loop_id: {state.get('loop_id', '')}\n"
        f"- project_slug: {state.get('project_slug', '')}\n"
        f"- status: {state.get('status', '')}\n"
        f"- current_iteration: {state.get('current_iteration', 0)}\n"
        f"- max_iterations: {state.get('max_iterations', 0)}\n"
        f"- next_action: {state.get('next_action', '')}\n"
        "- automatic_execution: false\n"
        "- host_mediated_only: true\n"
        "- raw_evidence_policy: artifact-root-only\n"
        f"- verified_completion: {str(state.get('verified_completion', False)).lower()}\n\n"
        "This Markdown state is context-safe and contains no raw evidence.\n"
    )


def state_markdown_path(output: Path) -> Path:
    return output.with_suffix(".md") if output.suffix else Path(str(output) + ".md")


def cmd_validate_contract(args: argparse.Namespace) -> int:
    try:
        contract = load_json(Path(args.contract))
        errors = validate_contract_obj(contract)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        errors = [str(exc)]
        contract = {}
    payload = {
        "status": "PASS" if not errors else "FAIL",
        "contract": str(args.contract),
        "loop_id": contract.get("loop_id", ""),
        "errors": errors,
    }
    return emit(payload, args.format, 0 if not errors else 1)


def cmd_init_state(args: argparse.Namespace) -> int:
    contract_path = Path(args.contract)
    output = Path(args.output)
    contract = load_json(contract_path)
    errors = validate_contract_obj(contract)
    if errors:
        return emit({"status": "FAIL", "errors": errors}, args.format, 1)
    budget = contract.get("budget", {})
    state = {
        "artifact_links": [],
        "blocking_reasons": [],
        "contract_path": str(contract_path.resolve()),
        "created_at": now_iso(),
        "current_iteration": 0,
        "evidence_gaps": [],
        "iteration_ledger": [],
        "loop_id": contract["loop_id"],
        "max_iterations": int(budget.get("max_iterations") or contract.get("iteration_policy", {}).get("max_iterations") or 1),
        "next_action": "plan-next",
        "project_slug": contract["project_slug"],
        "raw_evidence_policy": "artifact-root-only",
        "state_policy": contract.get("state_policy", {}),
        "status": "not_started",
        "updated_at": now_iso(),
        "verified_completion": False,
    }
    write_json(output, state)
    state_markdown_path(output).write_text(markdown_state(state), encoding="utf-8")
    return emit(
        {
            "status": "PASS",
            "loop_state_path": str(output),
            "loop_state_md_path": str(state_markdown_path(output)),
            "next_action": state["next_action"],
        },
        args.format,
    )


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip())
    return cleaned.strip("-") or "item"


def cmd_plan_next(args: argparse.Namespace) -> int:
    contract = load_json(Path(args.contract))
    state_path = Path(args.state)
    state = load_json(state_path)
    errors = validate_contract_obj(contract)
    if errors:
        return emit({"status": "FAIL", "errors": errors}, args.format, 1)
    current = int(state.get("current_iteration") or 0)
    max_iterations = int(state.get("max_iterations") or contract.get("budget", {}).get("max_iterations") or 1)
    if current >= max_iterations:
        state["status"] = "max_iterations"
        state["next_action"] = "synthesize-or-human-review"
        state["updated_at"] = now_iso()
        write_json(state_path, state)
        return emit({"status": "max_iterations", "next_action": state["next_action"]}, args.format)

    iteration_index = current + 1
    iteration_id = f"iter-{iteration_index:03d}"
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_units = as_list(contract.get("work_units")) or [
        {
            "work_unit_id": "wu-implementation-001",
            "role": contract.get("maker_checker", {}).get("generator_role", "implementation-worker"),
            "scope": "next loop slice",
            "expected_output": contract.get("goal", ""),
            "verification_hint": "Return artifact-linked evidence and gaps.",
        }
    ]
    planned_units: list[dict[str, Any]] = []
    for unit in work_units:
        if not isinstance(unit, dict):
            continue
        work_unit_id = str(unit.get("work_unit_id") or "work-unit")
        result_path = output_dir / "incoming" / f"{safe_name(work_unit_id)}.json"
        planned = dict(unit)
        planned["expected_result_path"] = str(result_path)
        planned["worker_prompt_template"] = "wuyong-loop-task/templates/worker-result.json"
        planned_units.append(planned)
    plan = {
        "automatic_execution": False,
        "host_mediated_only": True,
        "iteration_id": iteration_id,
        "iteration_index": iteration_index,
        "loop_id": contract["loop_id"],
        "manual_next_run": "delegate planned work units through current host, then validate-worker-result and evaluate-iteration",
        "next_action": "host-mediated-handoff",
        "raw_evidence_policy": "artifact-root-only",
        "status": "iteration_planned",
        "work_units": planned_units,
    }
    plan_path = output_dir / f"{iteration_id}-iteration-plan.json"
    md_path = output_dir / f"{iteration_id}-iteration-plan.md"
    write_json(plan_path, plan)
    md_rows = "\n".join(
        f"| {unit.get('work_unit_id', '')} | {unit.get('role', '')} | {unit.get('expected_result_path', '')} |"
        for unit in planned_units
    )
    md_path.write_text(
        "# Loop Iteration Plan\n\n"
        f"- loop_id: {contract['loop_id']}\n"
        f"- iteration_id: {iteration_id}\n"
        "- automatic_execution: false\n"
        "- host_mediated_only: true\n"
        "- raw_evidence_policy: artifact-root-only\n\n"
        "| work_unit_id | role | expected_result_path |\n"
        "| --- | --- | --- |\n"
        f"{md_rows}\n",
        encoding="utf-8",
    )
    ledger = as_list(state.get("iteration_ledger"))
    ledger.append({"iteration_id": iteration_id, "plan_path": str(plan_path), "status": "planned"})
    state["iteration_ledger"] = ledger
    state["current_iteration"] = iteration_index
    state["status"] = "iteration_planned"
    state["next_action"] = "host-mediated-handoff"
    state["updated_at"] = now_iso()
    write_json(state_path, state)
    state_markdown_path(state_path).write_text(markdown_state(state), encoding="utf-8")
    return emit({"status": "PASS", "iteration_plan_path": str(plan_path), "iteration_plan_md_path": str(md_path), "next_action": state["next_action"]}, args.format)


def cmd_validate_worker_result(args: argparse.Namespace) -> int:
    try:
        contract = load_json(Path(args.contract))
        state = load_json(Path(args.state))
        result = load_json(Path(args.result))
        contract_errors = validate_contract_obj(contract)
        result_errors = validate_worker_result_obj(contract, state, result)
        errors = contract_errors + result_errors
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        errors = [str(exc)]
        result = {}
    payload = {
        "status": "PASS" if not errors else "FAIL",
        "result_status": result.get("status", ""),
        "work_unit_id": result.get("work_unit_id", ""),
        "verified_completion": bool(result.get("verified_completion") and not errors),
        "errors": errors,
    }
    return emit(payload, args.format, 0 if not errors else 1)


def evaluation_decision(contract: dict[str, Any], state: dict[str, Any], result: dict[str, Any], validation_errors: list[str]) -> tuple[str, str, list[str], list[str]]:
    if validation_errors:
        return "unverified", "worker result is invalid or lacks required evidence", [], validation_errors
    current = int(state.get("current_iteration") or 0)
    max_iterations = int(state.get("max_iterations") or contract.get("budget", {}).get("max_iterations") or 1)
    if current >= max_iterations:
        return "max_iterations", "maximum iteration budget reached", [], []
    if result.get("blocking_reasons"):
        return "blocked", "worker reported blocking reasons", string_list(result.get("blocking_reasons")), []
    if contract.get("iteration_policy", {}).get("requires_human_review_between_iterations") is True and not result.get("human_checkpoint"):
        return "needs_human_decision", "human checkpoint is required before the next iteration", [], []
    if result.get("stop_signal") or result.get("loop_stop_requested"):
        if has_verification_gate_evidence(result):
            return "stop", "stop signal has Verification Gate evidence", [], []
        return "unverified", "stop signal lacks Verification Gate evidence", [], ["Verification Gate evidence required for stop/done"]
    return "continue", "stop condition not met", [], []


def cmd_evaluate_iteration(args: argparse.Namespace) -> int:
    contract = load_json(Path(args.contract))
    state_path = Path(args.state)
    state = load_json(state_path)
    result = load_json(Path(args.result))
    errors = validate_contract_obj(contract) + validate_worker_result_obj(contract, state, result)
    decision, reason, blockers, gaps = evaluation_decision(contract, state, result, errors)
    if decision not in VALID_EVALUATION_DECISIONS:
        decision = "unverified"
        gaps.append("internal evaluator decision was outside allowed vocabulary")
    payload = {
        "blocking_reasons": blockers,
        "completion_decision_candidate": decision,
        "decision_reason": reason,
        "evidence_gaps": gaps,
        "iteration_index": state.get("current_iteration", 0),
        "loop_id": contract.get("loop_id", ""),
        "next_action": {
            "continue": "plan-next",
            "stop": "synthesize-loop-and-run-verification-gate",
            "blocked": "operator-review",
            "unverified": "collect-evidence-or-re-run-worker",
            "max_iterations": "synthesize-loop-and-human-review",
            "needs_human_decision": "human-checkpoint",
        }[decision],
        "status": decision,
        "verified_completion": False,
    }
    output = Path(args.output)
    write_json(output, payload)
    state["status"] = decision
    state["next_action"] = payload["next_action"]
    state["updated_at"] = now_iso()
    state["evidence_gaps"] = string_list(state.get("evidence_gaps")) + gaps
    state["blocking_reasons"] = string_list(state.get("blocking_reasons")) + blockers
    write_json(state_path, state)
    state_markdown_path(state_path).write_text(markdown_state(state), encoding="utf-8")
    return emit({"status": "PASS", "evaluation_path": str(output), **payload}, args.format)


def cmd_status(args: argparse.Namespace) -> int:
    state = load_json(Path(args.state))
    payload = {
        "status": "PASS",
        "loop_status": state.get("status", "unknown"),
        "loop_id": state.get("loop_id", ""),
        "project_slug": state.get("project_slug", ""),
        "current_iteration": state.get("current_iteration", 0),
        "max_iterations": state.get("max_iterations", 0),
        "next_action": state.get("next_action", ""),
        "verified_completion": bool(state.get("verified_completion")),
    }
    return emit(payload, args.format)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="loop_task.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    validate = sub.add_parser("validate-contract")
    validate.add_argument("--contract", required=True)
    validate.set_defaults(func=cmd_validate_contract)

    init_state = sub.add_parser("init-state")
    init_state.add_argument("--contract", required=True)
    init_state.add_argument("--output", required=True)
    init_state.set_defaults(func=cmd_init_state)

    plan_next = sub.add_parser("plan-next")
    plan_next.add_argument("--contract", required=True)
    plan_next.add_argument("--state", required=True)
    plan_next.add_argument("--output-dir", required=True)
    plan_next.set_defaults(func=cmd_plan_next)

    validate_worker = sub.add_parser("validate-worker-result")
    validate_worker.add_argument("--contract", required=True)
    validate_worker.add_argument("--state", required=True)
    validate_worker.add_argument("--result", required=True)
    validate_worker.set_defaults(func=cmd_validate_worker_result)

    evaluate = sub.add_parser("evaluate-iteration")
    evaluate.add_argument("--contract", required=True)
    evaluate.add_argument("--state", required=True)
    evaluate.add_argument("--result", required=True)
    evaluate.add_argument("--output", required=True)
    evaluate.set_defaults(func=cmd_evaluate_iteration)

    status = sub.add_parser("status")
    status.add_argument("--state", required=True)
    status.set_defaults(func=cmd_status)
    return parser


def normalize_format_arg(argv: list[str]) -> list[str]:
    """Allow `--format json` after subcommands for repo CLI consistency."""
    if "--format" not in argv:
        return argv
    index = argv.index("--format")
    if index == 0:
        return argv
    if index + 1 >= len(argv):
        return argv
    value = argv[index + 1]
    updated = list(argv)
    del updated[index : index + 2]
    return ["--format", value, *updated]


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(normalize_format_arg(raw))
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
