#!/usr/bin/env python3
"""Canonical Wizard-to-runtime dispatcher for bounded autonomous recovery.

The dispatcher persists decisions and attempt state but never executes the host
action itself.  Every host result must be bound to the admitted Slice Contract,
the current attempt, and the exact action digest before the state can advance.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


DEADLINE_CANCELLATION_GRACE_SECONDS = 0.5


SCRIPT_DIR = Path(__file__).resolve().parent
BRIDGE_PATH = SCRIPT_DIR / "autonomous_workflow_bridge.py"
VERIFICATION_GATE_PATH = SCRIPT_DIR.parents[1] / "scripts" / "verification_gate.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bridge = _load_module("wuyong_autonomous_workflow_bridge_dispatch", BRIDGE_PATH)
loop_runtime = bridge.loop_runtime
verification_gate = _load_module("wuyong_canonical_verification_gate_dispatch", VERIFICATION_GATE_PATH)


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        dict(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _state_path(state_path: Path | str, artifact_root: Path | str) -> Path:
    candidate = Path(state_path)
    return candidate if candidate.is_absolute() else Path(artifact_root) / candidate


def _next_action(status: str) -> str:
    return {
        "ready": "start-bounded-attempt",
        "running_maker": "host-execute-authorized-attempt",
        "retry_scheduled": "start-next-bounded-attempt",
        "unknown_outcome": "reconcile-before-replay",
        "verification_candidate": "run-external-verification-gate",
        "verified_done": "closeout-candidate",
        "blocked": "honour-block",
        "budget_exhausted": "stop-budget-exhausted",
        "circuit_open": "stop-circuit-open",
        "max_iterations": "stop-budget-exhausted",
        "needs_user_decision": "request-minimal-user-decision",
    }.get(status, "stop-unrecognized-state")


def _execution_deadline_handoff(binding: Mapping[str, Any]) -> dict[str, Any]:
    envelope = binding.get("budget_envelope")
    if not isinstance(envelope, Mapping):
        raise ValueError("attempt handoff requires an immutable budget envelope")
    deadline_text = str(envelope.get("deadline_utc") or "")
    try:
        deadline = datetime.fromisoformat(deadline_text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("attempt handoff deadline is invalid") from exc
    remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
    # Reserve a small handoff margin and round down so the relative timeout can
    # never authorize execution beyond the absolute deadline.  The host must
    # enforce both values and use the earlier cancellation point.
    timeout_seconds = int(
        max(0.0, remaining - DEADLINE_CANCELLATION_GRACE_SECONDS) * 1000
    ) / 1000
    if timeout_seconds <= 0:
        raise ValueError("attempt deadline expired before host execution handoff")
    return {
        "execution_deadline_utc": deadline_text,
        "execution_timeout_seconds": timeout_seconds,
        "timeout_enforcement": "host-must-cancel-before-deadline",
    }


def initialize_from_wizard(
    *,
    base_decision: Mapping[str, Any],
    intent: Mapping[str, Any],
    slice_contract: Mapping[str, Any],
    loop_id: str,
    state_path: Path | str,
    artifact_root: Path | str,
) -> dict[str, Any]:
    enriched = bridge.enrich_route_decision(base_decision, intent, slice_contract)
    admission = enriched.get("automatic_loop_decision") or {}
    if admission.get("status") != "admitted" or admission.get("runnable") is not True:
        return {
            "schema_version": "1.0",
            "status": str(admission.get("status") or "not-admitted"),
            "state_written": False,
            "next_action": "ordinary-wizard-route-or-user-decision",
            "route_decision": enriched,
            "execution_claim": "not_executed",
            "completion_authority": "Verification Gate",
        }

    policy_decision = slice_contract["policy_decision"]
    verifier_contract = slice_contract["verifier_contract"]
    oracle_contract = slice_contract.get("test_oracle_contract") or {}
    execution_context = loop_runtime.canonical_execution_context(slice_contract)
    binding = {
        "slice_id": str(slice_contract["slice_id"]),
        "slice_contract_hash": _canonical_hash(slice_contract),
        "policy_decision_id": str(policy_decision["decision_id"]),
        "verifier_id": str(verifier_contract["verifier_id"]),
        "oracle_id": str(oracle_contract.get("oracle_id") or "not-required-readonly"),
        "behavior_write": bool(slice_contract.get("allowed_writes")),
        "allowed_paths": list(slice_contract.get("allowed_files") or slice_contract.get("allowed_writes") or []),
        "implementation_root": execution_context["implementation_root"],
        "execution_cwd": execution_context["execution_cwd"],
        "verification_executable_path": execution_context[
            "verification_executable_path"
        ],
        "verification_executable_sha256": execution_context[
            "verification_executable_sha256"
        ],
    }
    for field in loop_runtime.ACCEPTANCE_CONTRACT_FIELDS:
        value = copy.deepcopy(slice_contract.get(field))
        if field == "verification_command":
            value = copy.deepcopy(execution_context["verification_command"])
        binding[field] = value
        binding[f"{field}_sha256"] = loop_runtime.canonical_json_sha256(value)
    budget_envelope = copy.deepcopy(slice_contract.get("budget_envelope"))
    budget_errors = loop_runtime.budget_envelope_errors(budget_envelope)
    if budget_errors:
        raise ValueError(f"invalid autonomous budget envelope: {', '.join(budget_errors)}")
    binding["budget_envelope"] = budget_envelope
    binding["budget_envelope_sha256"] = loop_runtime.canonical_json_sha256(budget_envelope)
    state = loop_runtime.new_loop_state(
        loop_id,
        str(slice_contract["primary_goal"]),
        loop_runtime.build_loop_policy(intent),
    )
    state["admission_binding"] = binding
    state = loop_runtime.attach_admission_authority(state)
    resolved_state = _state_path(state_path, artifact_root)
    loop_runtime.save_loop_state(resolved_state, state, artifact_root)
    return {
        "schema_version": "1.0",
        "status": "ready",
        "state_written": True,
        "state_path": str(resolved_state.resolve(strict=False)),
        "admission_binding": binding,
        "admission_receipt": copy.deepcopy(state["admission_receipt"]),
        "next_action": _next_action("ready"),
        "route_decision": enriched,
        "execution_claim": "not_executed",
        "completion_authority": "Verification Gate",
        "host_secret_environment_exclusions": [
            loop_runtime.AUTHORITY_KEY_ENV,
            loop_runtime.RUNNER_AUTHORITY_KEY_ENV,
        ],
    }


def start_bound_attempt(
    *,
    state_path: Path | str,
    artifact_root: Path | str,
    attempt_id: str,
    idempotency_key: str,
    side_effect_class: str,
    action_kind: str,
    action_digest: str,
) -> dict[str, Any]:
    resolved_state = _state_path(state_path, artifact_root)
    state = loop_runtime.load_loop_state(resolved_state, artifact_root)
    if state.get("status") == "budget_exhausted":
        loop_runtime.save_loop_state(resolved_state, state, artifact_root)
        return {
            "schema_version": "1.0",
            "status": "budget_exhausted",
            "next_action": _next_action("budget_exhausted"),
            "execution_claim": "not_executed",
            "completion_authority": "Verification Gate",
            "host_secret_environment_exclusions": [
                loop_runtime.AUTHORITY_KEY_ENV,
                loop_runtime.RUNNER_AUTHORITY_KEY_ENV,
            ],
        }
    binding = state.get("admission_binding")
    if not isinstance(binding, Mapping) or not all(
        str(binding.get(field) or "").strip()
        for field in ("slice_id", "slice_contract_hash", "policy_decision_id", "verifier_id", "oracle_id")
    ):
        raise ValueError("loop state has no complete Wizard admission binding")
    deadline_handoff = _execution_deadline_handoff(binding)
    state = loop_runtime.start_attempt(
        state,
        attempt_id=attempt_id,
        idempotency_key=idempotency_key,
        side_effect_class=side_effect_class,
        action_kind=action_kind,
        action_digest=action_digest,
    )
    loop_runtime.save_loop_state(resolved_state, state, artifact_root)
    attempt = state["attempts"][-1]
    return {
        "schema_version": "1.0",
        "status": state["status"],
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "action_digest": attempt["action_digest"],
        "admission_binding": dict(binding),
        **deadline_handoff,
        "next_action": _next_action(state["status"]),
        "execution_claim": "not_executed",
        "completion_authority": "Verification Gate",
        "host_secret_environment_exclusions": [
            loop_runtime.AUTHORITY_KEY_ENV,
            loop_runtime.RUNNER_AUTHORITY_KEY_ENV,
        ],
    }


def record_bound_result(
    *,
    state_path: Path | str,
    artifact_root: Path | str,
    attempt_result: Mapping[str, Any],
) -> dict[str, Any]:
    resolved_state = _state_path(state_path, artifact_root)
    state = loop_runtime.load_loop_state(resolved_state, artifact_root)
    attempts = state.get("attempts") or []
    if not attempts or attempts[-1].get("status") != "running":
        raise ValueError("there is no running bound attempt")
    attempt = attempts[-1]
    if attempt_result.get("attempt_id") != attempt.get("attempt_id"):
        raise ValueError("attempt result attempt_id mismatch")
    if attempt_result.get("action_hash") != attempt.get("action_hash"):
        raise ValueError("attempt result action_hash mismatch")
    state = loop_runtime.record_attempt_result(state, attempt_result, artifact_root=artifact_root)
    loop_runtime.save_loop_state(resolved_state, state, artifact_root)
    attempt = state["attempts"][-1]
    return {
        "schema_version": "1.0",
        "status": state["status"],
        "next_action": _next_action(state["status"]),
        "execution_claim": "host_result_recorded",
        "completion_claim": state["status"] == "verified_done",
        "completion_authority": "Verification Gate",
        "attempt_result_sha256": attempt["attempt_result_sha256"],
        "usage_totals": copy.deepcopy(state["usage_totals"]),
        "host_secret_environment_exclusions": [
            loop_runtime.AUTHORITY_KEY_ENV,
            loop_runtime.RUNNER_AUTHORITY_KEY_ENV,
        ],
    }


def reconcile_bound_outcome(
    *,
    state_path: Path | str,
    artifact_root: Path | str,
    reconciliation: str,
    evidence: list[Mapping[str, Any]],
) -> dict[str, Any]:
    resolved_state = _state_path(state_path, artifact_root)
    state = loop_runtime.load_loop_state(resolved_state, artifact_root)
    state = loop_runtime.reconcile_unknown_outcome(state, reconciliation, evidence)
    loop_runtime.save_loop_state(resolved_state, state, artifact_root)
    return {
        "schema_version": "1.0",
        "status": state["status"],
        "next_action": _next_action(state["status"]),
        "completion_claim": False,
        "completion_authority": "Verification Gate",
        "host_secret_environment_exclusions": [
            loop_runtime.AUTHORITY_KEY_ENV,
            loop_runtime.RUNNER_AUTHORITY_KEY_ENV,
        ],
    }


def _safe_receipt_component(value: Any) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "")).strip("-.")
    if not normalized:
        raise ValueError("receipt identifier is empty")
    return normalized


def _validate_gate_input_binding(
    state: Mapping[str, Any], gate_input: Mapping[str, Any], artifact_root: Path | str
) -> dict[str, Any]:
    attempts = state.get("attempts") or []
    if not attempts or not isinstance(attempts[-1], Mapping):
        raise ValueError("Verification Gate has no bound attempt")
    attempt = attempts[-1]
    attempt_result = attempt.get("result") or {}
    binding = state.get("admission_binding") or {}
    expected = {
        "loop_id": state.get("loop_id"),
        "slice_id": binding.get("slice_id"),
        "slice_contract_hash": binding.get("slice_contract_hash"),
        "policy_decision_id": binding.get("policy_decision_id"),
        "attempt_id": attempt.get("attempt_id"),
        "action_hash": attempt.get("action_hash"),
        "attempt_result_sha256": attempt.get("attempt_result_sha256"),
        "oracle_id": binding.get("oracle_id"),
        "verifier_id": binding.get("verifier_id"),
        "implementation_root": binding.get("implementation_root"),
        "execution_cwd": binding.get("execution_cwd"),
        "verification_executable_path": binding.get(
            "verification_executable_path"
        ),
        "verification_executable_sha256": binding.get(
            "verification_executable_sha256"
        ),
        "change_set": attempt_result.get("change_set") or [],
        "diff_sha256": attempt_result.get("diff_sha256") or "",
    }
    for field, expected_value in expected.items():
        if gate_input.get(field) != expected_value:
            raise ValueError(f"Verification Gate input {field} mismatch")
    if gate_input.get("changed_files") != expected["change_set"]:
        raise ValueError("Verification Gate input changed_files mismatch")
    if gate_input.get("allowed_paths") != binding.get("allowed_paths"):
        raise ValueError("Verification Gate input allowed_paths mismatch")
    if binding.get("behavior_write") is True:
        loop_runtime.validate_attempt_artifacts(state, attempt_result, artifact_root)
    manifest = loop_runtime.validate_gate_acceptance_contract(
        binding, gate_input, artifact_root, attempt_result
    )
    return {"attempt": attempt, "attempt_result": attempt_result, "binding": binding, "manifest": manifest}


def apply_external_verification(
    *,
    state_path: Path | str,
    artifact_root: Path | str,
    gate_input: Mapping[str, Any],
) -> dict[str, Any]:
    resolved_state = _state_path(state_path, artifact_root)
    state = loop_runtime.load_loop_state(resolved_state, artifact_root)
    if state.get("status") != "verification_candidate":
        raise ValueError("Verification Gate can only close a verification candidate")
    bound = _validate_gate_input_binding(state, gate_input, artifact_root)
    trusted_gate_input = copy.deepcopy(dict(gate_input))
    command_id = "verification-command"
    evidence_id = "verification-command-output"
    criteria = trusted_gate_input.get("acceptance_criteria") or []
    if not criteria or any(
        not isinstance(item, Mapping)
        or item.get("command_ids") != [command_id]
        or item.get("evidence_ids") != [evidence_id]
        for item in criteria
    ):
        raise ValueError(
            "Verification Gate criteria must bind the canonical trusted runner command and evidence"
        )
    runner_evidence_root = (
        Path(artifact_root).resolve(strict=False)
        / "aiskill-runtime"
        / "trusted-verification"
        / _safe_receipt_component(state["loop_id"])
        / _safe_receipt_component(bound["attempt"]["attempt_id"])
    )
    live_run = verification_gate.trusted_runner.run_trusted_command(
        verification_context_sha256_value=(
            verification_gate.trusted_runner.verification_context_sha256(
                trusted_gate_input
            )
        ),
        command_id=command_id,
        command=bound["binding"]["verification_command"],
        cwd=bound["binding"]["execution_cwd"],
        evidence_root=runner_evidence_root,
        evidence_id=evidence_id,
        oracle=bound["binding"]["test_oracle_contract"],
    )
    prior_result = trusted_gate_input["command_results"][0]
    trusted_gate_input["command_results"] = [
        {**prior_result, **live_run.command_result}
    ]
    trusted_gate_input["evidence"] = [live_run.evidence]
    live_capabilities = {command_id: live_run.capability}

    def trusted_gate_evaluator(candidate: Mapping[str, Any]) -> dict[str, Any]:
        return verification_gate.evaluate_verification_gate(
            dict(candidate), trusted_capabilities=live_capabilities
        )

    gate_output = trusted_gate_evaluator(trusted_gate_input)
    attempt = bound["attempt"]
    attempt_result = bound["attempt_result"]
    binding = bound["binding"]
    receipt_path = (
        Path(artifact_root).resolve(strict=False)
        / "aiskill-runtime"
        / "autonomous-loop-receipts"
        / _safe_receipt_component(state["loop_id"])
        / f"{_safe_receipt_component(attempt['attempt_id'])}-verification.json"
    )
    receipt = {
        "schema_version": "1.0",
        "receipt_type": "autonomous-verification-gate",
        "loop_id": state["loop_id"],
        "slice_id": binding["slice_id"],
        "slice_contract_hash": binding["slice_contract_hash"],
        "policy_decision_id": binding["policy_decision_id"],
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "attempt_result_sha256": attempt["attempt_result_sha256"],
        "change_set": attempt_result.get("change_set") or [],
        "diff_sha256": attempt_result.get("diff_sha256") or "",
        "oracle_id": binding["oracle_id"],
        "verifier_id": binding["verifier_id"],
        "implementation_root": binding["implementation_root"],
        "execution_cwd": binding["execution_cwd"],
        "verification_executable_path": binding["verification_executable_path"],
        "verification_executable_sha256": binding[
            "verification_executable_sha256"
        ],
        "gate_input": trusted_gate_input,
        "gate_output": gate_output,
        "gate_input_sha256": loop_runtime.canonical_json_sha256(trusted_gate_input),
        "gate_output_sha256": loop_runtime.canonical_json_sha256(gate_output),
        "acceptance_matrix_sha256": loop_runtime.canonical_json_sha256(
            gate_output.get("acceptance_matrix")
        ),
        "evidence_manifest_sha256": bound["manifest"]["manifest_sha256"],
        "verification_gate_engine_sha256": loop_runtime.file_sha256(VERIFICATION_GATE_PATH),
        "receipt_path": str(receipt_path),
    }
    receipt["receipt_id"] = loop_runtime.verification_receipt_id(receipt)
    receipt["receipt_sha256"] = loop_runtime.receipt_sha256(receipt)
    written_receipt = loop_runtime.write_bound_json_artifact(receipt_path, receipt, artifact_root)
    receipt_reference = {
        "receipt_id": receipt["receipt_id"],
        "receipt_path": written_receipt["receipt_path"],
        "receipt_sha256": receipt["receipt_sha256"],
    }
    state = loop_runtime.apply_verification_gate(
        state, gate_output, receipt_reference, artifact_root,
        trusted_gate_evaluator=trusted_gate_evaluator,
    )
    loop_runtime.save_loop_state(resolved_state, state, artifact_root)
    return {
        "schema_version": "1.0",
        "status": state["status"],
        "next_action": _next_action(state["status"]),
        "completion_claim": state["status"] == "verified_done",
        "completion_authority": "Verification Gate",
        "verification_receipt": receipt_reference,
        "verification_gate_output": gate_output,
        "host_secret_environment_exclusions": [
            loop_runtime.AUTHORITY_KEY_ENV,
            loop_runtime.RUNNER_AUTHORITY_KEY_ENV,
        ],
    }


def _read_json(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            f"Host control process must provide {loop_runtime.AUTHORITY_KEY_ENV}; "
            f"it may only hold the runner public key from {loop_runtime.RUNNER_PUBLIC_KEY_ENV}; "
            f"{loop_runtime.RUNNER_AUTHORITY_KEY_ENV} belongs exclusively to the foreground "
            "runner producer and is forbidden in the state process and every action subprocess."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    initialize = subparsers.add_parser("initialize-from-wizard")
    initialize.add_argument("--base-decision", required=True)
    initialize.add_argument("--intent", required=True)
    initialize.add_argument("--slice-contract", required=True)
    initialize.add_argument("--loop-id", required=True)
    initialize.add_argument("--state-path", required=True)
    initialize.add_argument("--artifact-root", required=True)

    start = subparsers.add_parser("start-attempt")
    start.add_argument("--state-path", required=True)
    start.add_argument("--artifact-root", required=True)
    start.add_argument("--attempt-id", required=True)
    start.add_argument("--idempotency-key", required=True)
    start.add_argument("--side-effect-class", required=True, choices=("readonly", "idempotent", "non-idempotent"))
    start.add_argument("--action-kind", required=True, choices=tuple(sorted(loop_runtime.ACTION_KINDS)))
    start.add_argument("--action-digest", required=True)

    record = subparsers.add_parser("record-result")
    record.add_argument("--state-path", required=True)
    record.add_argument("--artifact-root", required=True)
    record.add_argument("--result", required=True)

    reconcile = subparsers.add_parser("reconcile")
    reconcile.add_argument("--state-path", required=True)
    reconcile.add_argument("--artifact-root", required=True)
    reconcile.add_argument("--reconciliation", required=True)
    reconcile.add_argument("--evidence", required=True)

    verify = subparsers.add_parser("apply-verification-gate")
    verify.add_argument("--state-path", required=True)
    verify.add_argument("--artifact-root", required=True)
    verify.add_argument("--gate-input", required=True)

    args = parser.parse_args(argv)
    if args.command == "initialize-from-wizard":
        payload = initialize_from_wizard(
            base_decision=_read_json(args.base_decision),
            intent=_read_json(args.intent),
            slice_contract=_read_json(args.slice_contract),
            loop_id=args.loop_id,
            state_path=args.state_path,
            artifact_root=args.artifact_root,
        )
    elif args.command == "start-attempt":
        payload = start_bound_attempt(
            state_path=args.state_path,
            artifact_root=args.artifact_root,
            attempt_id=args.attempt_id,
            idempotency_key=args.idempotency_key,
            side_effect_class=args.side_effect_class,
            action_kind=args.action_kind,
            action_digest=args.action_digest,
        )
    elif args.command == "record-result":
        payload = record_bound_result(
            state_path=args.state_path,
            artifact_root=args.artifact_root,
            attempt_result=_read_json(args.result),
        )
    elif args.command == "reconcile":
        evidence = _read_json(args.evidence)
        if not isinstance(evidence, list):
            raise ValueError("reconciliation evidence must be an array")
        payload = reconcile_bound_outcome(
            state_path=args.state_path,
            artifact_root=args.artifact_root,
            reconciliation=args.reconciliation,
            evidence=evidence,
        )
    else:
        gate_input = _read_json(args.gate_input)
        if not isinstance(gate_input, Mapping):
            raise ValueError("Verification Gate input must be an object")
        payload = apply_external_verification(
            state_path=args.state_path,
            artifact_root=args.artifact_root,
            gate_input=gate_input,
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if payload.get("status") not in {
        "blocked",
        "budget_exhausted",
        "needs_user_decision",
    } else 2


if __name__ == "__main__":
    raise SystemExit(main())
