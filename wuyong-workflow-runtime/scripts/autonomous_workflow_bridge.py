#!/usr/bin/env python3
"""Provider-aware sidecar for Wizard route decisions and bounded recovery.

The protected v1 bridge remains the compatibility source for ordinary route
classification.  This sidecar calls it and appends the v2 autonomous recovery
decision without weakening any v1 block or changing the explicit Loop facade.
"""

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


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


loop_runtime = _load_module("wuyong_autonomous_loop_runtime", LOOP_RUNTIME_PATH)


def _explicit_loop(intent: Mapping[str, Any]) -> bool:
    calls = intent.get("explicit_skill_calls", [])
    return intent.get("task_kind") == "bounded-loop" or (
        isinstance(calls, list) and "wuyong-loop-task" in calls
    )


def _normalized_v2_intent(
    base_decision: Mapping[str, Any],
    intent: Mapping[str, Any],
    slice_contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Add v2 fields while accepting the protected v1 intent shape."""

    result = copy.deepcopy(dict(intent))
    result.setdefault("final_goal_provided", bool(str(slice_contract.get("primary_goal") or "").strip()))
    authorization_source = str(base_decision.get("workflow_auto_authorization_source") or "")
    authorized_sources = {
        "wizard-forced-workflow-runtime",
        "explicit-workflow-skill",
        "legacy-direct-call-normalized-to-route-modifier",
        "route_modifier-workflow-runtime",
        "explicit-user-confirmation",
    }
    result.setdefault(
        "autonomous_execution_requested",
        authorization_source in authorized_sources,
    )
    suggested = base_decision.get("suggested_work_units") or []
    has_verifier = any(
        isinstance(item, Mapping)
        and str(item.get("role") or "") in {"independent-verification", "verifier", "checker"}
        for item in suggested
    )
    result.setdefault("independent_verifier_available", has_verifier)
    result.setdefault("loop_policy", "auto")
    result.setdefault("behavior_write", bool(slice_contract.get("allowed_writes")))
    return result


def enrich_route_decision(
    base_decision: Mapping[str, Any],
    intent: Mapping[str, Any],
    slice_contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Attach recovery policy while preserving all base route fields."""

    result = copy.deepcopy(dict(base_decision))
    if _explicit_loop(intent):
        result["automatic_loop_decision"] = {
            "schema_version": "2.0",
            "status": "legacy-explicit-compatibility",
            "runnable": False,
            "activation_source": "explicit-loop-compatibility",
            "ralph_provider_role": "compatibility-only-not-execution-backend",
        }
        result["recovery_strategy"] = {
            "mode": "legacy-explicit-loop-facade",
            "legacy_reader_unchanged": True,
            "execution_authority": "wuyong-workflow-runtime",
            "completion_authority": "Verification Gate",
        }
        return result

    normalized_intent = _normalized_v2_intent(base_decision, intent, slice_contract)
    admission = loop_runtime.admit_autonomous_loop(normalized_intent, slice_contract)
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
        result["recovery_strategy"] = {
            "mode": "managed-bounded-autonomous",
            "max_iterations": policy["max_iterations"],
            "no_progress_limit": policy["no_progress_limit"],
            "same_failure_limit": policy["same_failure_limit"],
            "default_continue": policy["default_continue"],
            "automatic_execution": policy["automatic_execution"],
            "unknown_outcome_policy": policy["unknown_outcome_policy"],
            "execution_authority": "wuyong-workflow-runtime",
            "completion_authority": "Verification Gate",
            "auto_commit_policy": "forbidden",
            "auto_push_policy": "forbidden",
            "ralph_provider_role": "compatibility-only-not-execution-backend",
            "end_to_end_execution_status": admission[
                "bundled_producer_status"
            ],
            "runnable_scope": admission["runnable_scope"],
            "required_host_capabilities": list(
                admission["required_host_capabilities"]
            ),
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
    """Classify a failure before it is offered to the state machine."""

    failure_class = str(failure.get("failure_class", "unknown"))
    prohibited = {
        "policy-blocked",
        "path-boundary",
        "security-review",
        "needs-user-decision",
        "credential-mutation",
        "git-publish",
        "publish-gate",
        "human-ownership",
    }
    recoverable = {
        "build-failure",
        "product-bug",
        "test-failure",
        "transient-tool-failure",
        "verification-failure",
    }
    if failure.get("outcome_certainty") == "unknown":
        return {
            "status": "reconciliation-required",
            "replay_allowed": False,
            "completion_claim_allowed": False,
            "next_action": "verify-before-replay",
        }
    if failure_class in prohibited:
        return {
            "status": "not-recoverable",
            "replay_allowed": False,
            "completion_claim_allowed": False,
            "next_action": "honour-block-or-request-decision",
        }
    if failure.get("side_effect_class") == "non-idempotent" or failure_class not in recoverable:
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
        "next_action": "record-attempt-and-evaluate-circuit",
    }


def classify_paths(slice_contract_path: str, intent_path: str) -> dict[str, Any]:
    base_bridge = _load_module("wuyong_workflow_wizard_bridge_v1", BASE_BRIDGE_PATH)
    base = base_bridge.classify_payload(slice_contract_path, intent_path)
    slice_contract = json.loads(Path(slice_contract_path).read_text(encoding="utf-8"))
    intent = json.loads(Path(intent_path).read_text(encoding="utf-8"))
    return enrich_route_decision(base, intent, slice_contract)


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
    classify.add_argument("--slice-contract", required=True)
    classify.add_argument("--intent", required=True)
    classify.add_argument("--output")

    failure = subparsers.add_parser("classify-failure")
    failure.add_argument("--failure", required=True)
    failure.add_argument("--output")

    args = parser.parse_args(argv)
    if args.command == "classify-route":
        payload = classify_paths(args.slice_contract, args.intent)
    else:
        payload = classify_recovery_failure(
            json.loads(Path(args.failure).read_text(encoding="utf-8"))
        )
    _emit(payload, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
