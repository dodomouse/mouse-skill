#!/usr/bin/env python3
"""Bounded-recovery admission sidecar for the canonical Workflow Runtime."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Mapping


SCRIPT_DIR = Path(__file__).resolve().parent
BASE_BRIDGE_PATH = SCRIPT_DIR / "workflow_wizard_bridge.py"
LOOP_RUNTIME_PATH = SCRIPT_DIR / "autonomous_loop.py"
POLICY_ENGINE_PATH = (
    SCRIPT_DIR.parents[1]
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-policy-enforcer"
    / "scripts"
    / "policy_engine.py"
)
_POLICY_ENGINE_CACHE: Any = None
_TRUSTED_RECOVERY_REGISTRY: dict[tuple[int, int, int], dict[str, Any]] = {}


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


loop_runtime = _load_module("wuyong_autonomous_loop_runtime", LOOP_RUNTIME_PATH)


def _policy_engine_module() -> Any:
    global _POLICY_ENGINE_CACHE
    if _POLICY_ENGINE_CACHE is None:
        _POLICY_ENGINE_CACHE = _load_module(
            "wuyong_autonomous_policy_engine", POLICY_ENGINE_PATH
        )
    return _POLICY_ENGINE_CACHE


def _managed_workflow_decision(base_decision: Mapping[str, Any]) -> Mapping[str, Any]:
    decision = base_decision.get("workflow_control_decision")
    if not isinstance(decision, Mapping):
        raise ValueError("trusted recovery requires a canonical Wizard workflow decision")
    expected = {
        "status": "full-runtime",
        "boundary_status": "satisfied",
        "workflow_control_execution_ready": True,
        "workflow_admission_version": "v2",
    }
    inconsistent = [key for key, value in expected.items() if decision.get(key) != value]
    if inconsistent or decision.get("missing_boundaries") not in (None, []):
        raise ValueError(
            "Wizard workflow decision is not ready for managed recovery: "
            + ", ".join(inconsistent or ["missing_boundaries"])
        )
    return decision


def register_trusted_recovery_admission(
    base_decision: dict[str, Any],
    intent: dict[str, Any],
    admission_contract: dict[str, Any],
    authorization_context: Any,
) -> dict[str, Any]:
    """Bind exact in-memory Wizard inputs to canonical same-process Policy authority."""

    if not all(isinstance(item, dict) for item in (base_decision, intent, admission_contract)):
        raise TypeError("trusted recovery registration requires exact mutable input objects")
    decision = _managed_workflow_decision(base_decision)
    base_bridge = _load_module(
        "wuyong_trusted_workflow_wizard_bridge", BASE_BRIDGE_PATH
    )
    canonical_decision = base_bridge.workflow_control_decision(
        admission_contract, intent
    )
    if not isinstance(canonical_decision, Mapping) or dict(decision) != dict(
        canonical_decision
    ):
        raise ValueError(
            "trusted recovery requires the canonical Wizard workflow decision"
        )
    policy_engine = _policy_engine_module()
    if not isinstance(authorization_context, policy_engine.AuthorizationContext):
        raise TypeError(
            "authorization_context must be the canonical non-serialized AuthorizationContext"
        )
    request = {
        "category": "context_write",
        "action": "context_write",
        "action_type": "context_write",
    }
    policy_result = policy_engine.evaluate_trusted_policy_decision(
        request, authorization_context
    )
    if policy_result.get("decision") != "allow":
        raise ValueError("canonical Policy did not authorize managed recovery")
    request_sha256 = loop_runtime.canonical_json_sha256(request)
    instruction_sha256 = str(
        policy_result.get("authorization_instruction_sha256") or ""
    )
    trusted_policy = {
        "decision": "allow",
        "decision_id": "policy-"
        + loop_runtime.canonical_json_sha256(
            {"request": request, "result": policy_result}
        )[:24],
        "allowed_actions": ["bounded-recovery", "execute-work-unit"],
        "authorization_source": policy_result.get("authorization_source"),
        "authorization_instruction_sha256": instruction_sha256,
        "policy_request_sha256": request_sha256,
    }
    key = (id(base_decision), id(intent), id(admission_contract))
    _TRUSTED_RECOVERY_REGISTRY[key] = {
        "base_decision": base_decision,
        "intent": intent,
        "admission_contract": admission_contract,
        "base_decision_sha256": loop_runtime.canonical_json_sha256(base_decision),
        "intent_sha256": loop_runtime.canonical_json_sha256(intent),
        "admission_contract_sha256": loop_runtime.canonical_json_sha256(
            admission_contract
        ),
        "wizard_decision_sha256": loop_runtime.canonical_json_sha256(
            canonical_decision
        ),
        "policy_request_sha256": request_sha256,
        "policy_authorization_instruction_sha256": instruction_sha256,
        "policy_decision": trusted_policy,
    }
    return {
        "status": "trusted-recovery-admission-registered",
        "wizard_decision_sha256": loop_runtime.canonical_json_sha256(
            canonical_decision
        ),
        "policy_request_sha256": request_sha256,
    }


def _take_trusted_recovery_registration(
    base_decision: Mapping[str, Any],
    intent: Mapping[str, Any],
    admission_contract: Mapping[str, Any],
) -> dict[str, Any] | None:
    key = (id(base_decision), id(intent), id(admission_contract))
    registration = _TRUSTED_RECOVERY_REGISTRY.pop(key, None)
    if registration is None:
        return None
    if (
        registration["base_decision"] is not base_decision
        or registration["intent"] is not intent
        or registration["admission_contract"] is not admission_contract
        or registration["base_decision_sha256"]
        != loop_runtime.canonical_json_sha256(base_decision)
        or registration["intent_sha256"] != loop_runtime.canonical_json_sha256(intent)
        or registration["admission_contract_sha256"]
        != loop_runtime.canonical_json_sha256(admission_contract)
    ):
        return None
    return registration


def _normalized_intent(
    base_decision: Mapping[str, Any],
    intent: Mapping[str, Any],
    admission_contract: Mapping[str, Any],
    *,
    managed_authorized: bool,
) -> dict[str, Any]:
    result = copy.deepcopy(dict(intent))
    result["final_goal_provided"] = bool(
        str(admission_contract.get("primary_goal") or "").strip()
    )
    result["autonomous_execution_requested"] = managed_authorized
    units = base_decision.get("work_units") or []
    has_verifier = any(
        isinstance(item, Mapping)
        and str(item.get("resource_class") or "") in {"verification", "review"}
        for item in units
    )
    result.setdefault(
        "independent_verifier_available",
        bool(intent.get("independent_verifier_available")) or has_verifier,
    )
    result.setdefault("loop_policy", "auto")
    result.setdefault("behavior_write", bool(admission_contract.get("allowed_writes")))
    return result


def _recovery_budget_requested(intent: Mapping[str, Any]) -> bool:
    return bool(
        intent.get("final_goal_provided")
        and intent.get("autonomous_execution_requested")
        and intent.get("loop_policy", "auto") != "off"
    )


def enrich_route_decision(
    base_decision: Mapping[str, Any],
    intent: Mapping[str, Any],
    admission_contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Attach bounded recovery without replacing any base policy block."""

    result = copy.deepcopy(dict(base_decision))
    registration = _take_trusted_recovery_registration(
        base_decision, intent, admission_contract
    )
    normalized_intent = _normalized_intent(
        base_decision,
        intent,
        admission_contract,
        managed_authorized=registration is not None,
    )
    effective_contract = copy.deepcopy(dict(admission_contract))
    if registration is not None:
        effective_contract["policy_decision"] = copy.deepcopy(
            registration["policy_decision"]
        )
    materialization_error = ""
    managed_authority: Any = None
    admission_binding: dict[str, Any] | None = None
    initial_state: dict[str, Any] | None = None
    if "host_binding_time_utc" in effective_contract:
        materialization_error = (
            "caller-supplied host_binding_time_utc is forbidden; "
            "the runtime samples the Host UTC clock"
        )
    elif registration is not None and _recovery_budget_requested(normalized_intent):
        try:
            effective_contract["budget_envelope"] = (
                loop_runtime.materialize_budget_envelope(
                    effective_contract.get("budget_envelope"),
                    max_change_budget=effective_contract.get("max_change_budget"),
                )
            )
            managed_authority = loop_runtime._mint_managed_admission_authority(
                effective_contract,
                wizard_decision_sha256=registration["wizard_decision_sha256"],
                policy_request_sha256=registration["policy_request_sha256"],
                policy_authorization_instruction_sha256=registration[
                    "policy_authorization_instruction_sha256"
                ],
            )
            admission_binding = loop_runtime.build_managed_admission_binding(
                effective_contract, managed_authority
            )
            loop_policy = loop_runtime.build_loop_policy(normalized_intent)
            initial_state = loop_runtime.seal_runtime_state(
                loop_runtime.new_loop_state(
                    str(effective_contract.get("admission_id") or ""),
                    str(effective_contract.get("primary_goal") or ""),
                    loop_policy,
                    admission_binding=admission_binding,
                    managed_runtime=True,
                ),
                transition_kind="managed-admission",
            )
        except ValueError as exc:
            materialization_error = str(exc)
    admission = loop_runtime.admit_autonomous_loop(
        normalized_intent,
        effective_contract,
        managed_authority=managed_authority,
    )
    if materialization_error:
        admission = copy.deepcopy(admission)
        admission["status"] = "not-admitted"
        admission["runnable"] = False
        admission.setdefault("missing_or_blocked", []).append("budget_materialization")
        admission["missing_or_blocked"] = sorted(set(admission["missing_or_blocked"]))
        admission["budget_materialization_error"] = materialization_error
    control = base_decision.get("workflow_control_decision")
    base_status = str(
        control.get("status") if isinstance(control, Mapping) else control
        or base_decision.get("status")
        or ""
    )
    if base_status in {"blocked", "needs-user-decision", "needs_user_decision"}:
        admission = copy.deepcopy(admission)
        admission["status"] = "blocked" if base_status == "blocked" else "needs_user_decision"
        admission["runnable"] = False
        admission.setdefault("missing_or_blocked", []).append("base_workflow_decision")
        admission["missing_or_blocked"] = sorted(set(admission["missing_or_blocked"]))
    result["automatic_loop_decision"] = admission
    if admission["status"] == "admitted":
        policy = loop_runtime.build_loop_policy(normalized_intent)
        budget_envelope = copy.deepcopy(effective_contract["budget_envelope"])
        result["recovery_strategy"] = {
            "mode": "managed-bounded-autonomous",
            "max_iterations": policy["max_iterations"],
            "no_progress_limit": policy["no_progress_limit"],
            "same_failure_limit": policy["same_failure_limit"],
            "threshold_semantics": policy["threshold_semantics"],
            "user_iteration_budget": policy["user_iteration_budget"],
            "hard_stop_conditions": list(policy["hard_stop_conditions"]),
            "default_continue": policy["default_continue"],
            "automatic_execution": policy["automatic_execution"],
            "unknown_outcome_policy": policy["unknown_outcome_policy"],
            "execution_authority": "wuyong-workflow-runtime",
            "completion_authority": "Verification Gate",
            "auto_commit_policy": "forbidden",
            "auto_push_policy": "forbidden",
            "end_to_end_execution_status": admission["bundled_producer_status"],
            "runnable_scope": admission["runnable_scope"],
            "required_host_capabilities": list(admission["required_host_capabilities"]),
            "review_mode": admission["review_mode"],
            "budget_origin": budget_envelope["budget_origin"],
            "budget_semantics": budget_envelope["budget_semantics"],
            "budget_envelope": budget_envelope,
            "admission_binding": copy.deepcopy(admission_binding),
            "initial_loop_state": copy.deepcopy(initial_state),
        }
    else:
        result["recovery_strategy"] = {
            "mode": "disabled",
            "reason": admission["status"],
            "execution_authority": "wuyong-workflow-runtime",
            "completion_authority": "Verification Gate",
        }
    return result


def classify_recovery_failure(failure: Mapping[str, Any]) -> dict[str, Any]:
    failure_class = str(failure.get("failure_class", "unknown"))
    if failure.get("outcome_certainty") == "unknown":
        return {
            "status": "reconciliation-required",
            "replay_allowed": False,
            "completion_claim_allowed": False,
            "next_action": "verify-before-replay",
        }
    if failure_class in {
        "policy-blocked", "path-boundary", "security-review",
        "needs-user-decision", "credential-mutation", "git-publish",
        "publish-gate", "human-ownership",
    }:
        return {
            "status": "not-recoverable",
            "replay_allowed": False,
            "completion_claim_allowed": False,
            "next_action": "honour-block-or-request-decision",
        }
    recoverable = {
        "build-failure", "product-bug", "test-failure",
        "transient-tool-failure", "verification-failure",
    }
    if failure_class not in recoverable:
        return {
            "status": "not-recoverable",
            "replay_allowed": False,
            "completion_claim_allowed": False,
            "next_action": "fail-closed-or-request-decision",
        }
    return {
        "status": "recoverable",
        "replay_allowed": True,
        "completion_claim_allowed": False,
        "next_action": (
            "change-hypothesis-and-replan-known-local-failure"
            if failure.get("side_effect_class") == "non-idempotent"
            else "record-attempt-and-evaluate-circuit"
        ),
    }


def classify_paths(admission_contract_path: str, intent_path: str) -> dict[str, Any]:
    base_bridge = _load_module("wuyong_workflow_wizard_bridge", BASE_BRIDGE_PATH)
    base = base_bridge.classify_payload(admission_contract_path, intent_path)
    admission_contract = json.loads(Path(admission_contract_path).read_text(encoding="utf-8"))
    intent = json.loads(Path(intent_path).read_text(encoding="utf-8"))
    return enrich_route_decision(base, intent, admission_contract)


def _emit(payload: Mapping[str, Any], output: str | None) -> None:
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if output:
        Path(output).write_text(encoded, encoding="utf-8")
    else:
        sys.stdout.write(encoded)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    classify = subparsers.add_parser("classify-route")
    classify.add_argument("--admission-contract", required=True)
    classify.add_argument("--intent", required=True)
    classify.add_argument("--output")
    failure = subparsers.add_parser("classify-failure")
    failure.add_argument("--failure", required=True)
    failure.add_argument("--output")
    args = parser.parse_args(argv)
    if args.command == "classify-route":
        payload = classify_paths(args.admission_contract, args.intent)
    else:
        payload = classify_recovery_failure(
            json.loads(Path(args.failure).read_text(encoding="utf-8"))
        )
    _emit(payload, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
