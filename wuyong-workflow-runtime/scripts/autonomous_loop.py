#!/usr/bin/env python3
"""Deterministic state machine for bounded, host-mediated autonomous retries.

This module does not dispatch agents or execute commands.  It decides whether a
slice may use the autonomous retry strategy and records the evidence-bearing
state transitions that the host must honour.
"""

from __future__ import annotations

import copy
import fnmatch
import hashlib
import hmac
import importlib.util
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

SCHEMA_VERSION = "2.0"
ITERATION_REVIEW_INTERVAL = 10
SAME_FAILURE_SIGNAL_THRESHOLD = 3
NO_PROGRESS_SIGNAL_THRESHOLD = 2
TERMINAL_STATUSES = {
    "blocked",
    "budget_exhausted",
    "needs_user_decision",
    "replan_required",
    "verified_done",
}
STARTABLE_STATUSES = {"ready", "retry_scheduled"}
AUTO_TASK_KINDS = {"bugfix", "code-analysis", "healthcheck", "small-task", "takeover"}
VERIFIED_PROGRESS_KINDS = {"test"}
ACCEPTANCE_CONTRACT_FIELDS = (
    "verification_command",
    "done_when",
    "evidence_required",
    "test_oracle_contract",
    "verifier_contract",
)
ACTION_KINDS = {
    "bounded-idempotent-change",
    "bounded-source-edit",
    "explicit-non-idempotent-action",
    "readonly-observation",
    "test-execution",
    "verification-probe",
}
RECOVERABLE_FAILURE_CLASSES = {
    "build-failure",
    "product-bug",
    "test-failure",
    "transient-tool-failure",
    "verification-failure",
}
BLOCKING_FAILURE_CLASSES = {
    "credential-mutation",
    "git-publish",
    "human-ownership",
    "path-boundary",
    "policy-blocked",
    "publish-gate",
    "security-review",
}
FAILURE_FINGERPRINT_FIELDS = ("failure_class", "error_code", "oracle_id", "oracle_status", "diff_hash")
VOLATILE_FINGERPRINT_FIELDS = {
    "artifact_path",
    "artifact_paths",
    "evidence_link",
    "evidence_links",
    "timestamp",
    "started_at",
    "finished_at",
    "updated_at",
}
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
VERIFICATION_GATE_ENGINE_PATH = Path(__file__).resolve().parents[2] / "scripts" / "verification_gate.py"
AUTHORITY_ENGINE_PATH = Path(__file__).resolve()
RUNNER_PRODUCER_PATH = Path(__file__).resolve().with_name("autonomous_host_runner.py")
AUTHORITY_KEY_ENV = "WUYONG_AUTONOMOUS_AUTHORITY_KEY"
RUNNER_AUTHORITY_KEY_ENV = "WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY"
RUNNER_PUBLIC_KEY_ENV = "WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY"
RUNNER_SIGNATURE_DOMAIN = b"wuyong-autonomous-runner-receipt\0"
RUNNER_SIGNATURE_SCHEME = "rsa-pkcs1v15-sha256"
HARD_MAX_RAW_OUTPUT_BYTES = 8 * 1024 * 1024
SHA256_DIGEST_INFO_PREFIX = bytes.fromhex(
    "3031300d060960864801650304020105000420"
)
BUDGET_LIMIT_FIELDS = (
    "token_limit",
    "cost_limit_microunits",
    "tool_call_limit",
    "changed_file_limit",
    "diff_byte_limit",
)
BUDGET_ORIGIN_SEMANTICS = {
    "user_explicit": "hard_stop",
    "host_safety_default": "pause_replan",
}
HOST_SAFETY_DEFAULT_WINDOW_SECONDS = 30 * 60
HOST_SAFETY_DEFAULT_LIMITS = {
    "token_limit": 64_000,
    "cost_limit_microunits": 1_000_000,
    "tool_call_limit": 64,
    "changed_file_limit": 20,
    "diff_byte_limit": 512 * 1024,
}
USAGE_TOTAL_FIELDS = (
    "tokens_used",
    "cost_microunits",
    "tool_calls_used",
    "changed_files",
    "diff_bytes",
)
GATE_EMPTY_FIELDS = (
    "missing_evidence",
    "cannot_claim_done_reasons",
    "failed_commands",
    "invalid_commands",
    "path_violations",
    "rejected_evidence",
    "security_violations",
)
VERIFICATION_RECEIPT_ID_FIELDS = (
    "loop_id",
    "admission_id",
    "admission_contract_hash",
    "policy_decision_id",
    "attempt_id",
    "action_hash",
    "attempt_result_sha256",
    "gate_input_sha256",
    "gate_output_sha256",
    "verification_gate_engine_sha256",
)


def canonical_json_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class _ManagedAdmissionAuthority:
    """Opaque same-process authority bound to one exact managed contract."""

    __slots__ = (
        "admission_contract_sha256",
        "policy_authorization_instruction_sha256",
        "policy_request_sha256",
        "wizard_decision_sha256",
    )

    def __init__(
        self,
        admission_contract_sha256: str,
        wizard_decision_sha256: str,
        policy_request_sha256: str,
        policy_authorization_instruction_sha256: str,
    ) -> None:
        self.admission_contract_sha256 = admission_contract_sha256
        self.wizard_decision_sha256 = wizard_decision_sha256
        self.policy_request_sha256 = policy_request_sha256
        self.policy_authorization_instruction_sha256 = (
            policy_authorization_instruction_sha256
        )


def _mint_managed_admission_authority(
    admission_contract: Mapping[str, Any],
    *,
    wizard_decision_sha256: str,
    policy_request_sha256: str,
    policy_authorization_instruction_sha256: str,
) -> _ManagedAdmissionAuthority:
    """Create a non-serialized authority after the Host validates Wizard/Policy."""

    for label, value in (
        ("wizard_decision_sha256", wizard_decision_sha256),
        ("policy_request_sha256", policy_request_sha256),
        (
            "policy_authorization_instruction_sha256",
            policy_authorization_instruction_sha256,
        ),
    ):
        if not isinstance(value, str) or not SHA256_PATTERN.fullmatch(value):
            raise ValueError(f"{label} must be a lowercase SHA-256 digest")
    policy = admission_contract.get("policy_decision")
    if not isinstance(policy, Mapping) or policy.get("decision") != "allow":
        raise ValueError("trusted managed admission requires an allowed Policy decision")
    return _ManagedAdmissionAuthority(
        canonical_json_sha256(admission_contract),
        wizard_decision_sha256,
        policy_request_sha256,
        policy_authorization_instruction_sha256,
    )


def _managed_admission_authority_error(
    authority: Any, admission_contract: Mapping[str, Any]
) -> str:
    if not isinstance(authority, _ManagedAdmissionAuthority):
        return "trusted_wizard_policy_admission"
    if authority.admission_contract_sha256 != canonical_json_sha256(admission_contract):
        return "trusted_admission_contract_binding"
    return ""


def receipt_sha256(payload: Mapping[str, Any]) -> str:
    material = copy.deepcopy(dict(payload))
    material.pop("receipt_sha256", None)
    return canonical_json_sha256(material)


def verification_receipt_id(payload: Mapping[str, Any]) -> str:
    """Derive a stable audit identifier from the receipt's immutable bindings."""

    material = {field: payload.get(field) for field in VERIFICATION_RECEIPT_ID_FIELDS}
    return f"vr-{canonical_json_sha256(material)[:32]}"


def file_sha256(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _authority_secret(value: str | bytes | None = None) -> bytes:
    raw = value if value is not None else os.environ.get(AUTHORITY_KEY_ENV, "")
    secret = raw if isinstance(raw, bytes) else str(raw).encode("utf-8")
    if len(secret) < 32:
        raise ValueError(
            f"host authority key must be provided through {AUTHORITY_KEY_ENV} and be at least 32 bytes"
        )
    return secret


def _runner_authority_public_key(value: str | bytes | None = None) -> str:
    raw = value if value is not None else os.environ.get(RUNNER_PUBLIC_KEY_ENV, "")
    text = raw.decode("ascii") if isinstance(raw, bytes) else str(raw)
    parts = text.split(":")
    if len(parts) != 3 or parts[0] != "rsa-v1":
        raise ValueError(
            f"runner public key must be provided through {RUNNER_PUBLIC_KEY_ENV} "
            "as rsa-v1:<n-hex>:<e-hex>"
        )
    try:
        n, e = (int(part, 16) for part in parts[1:])
    except ValueError as exc:
        raise ValueError("runner public key contains invalid hexadecimal integers") from exc
    if n.bit_length() < 2048 or n % 2 == 0 or e < 65537 or e % 2 == 0 or e >= n:
        raise ValueError("runner RSA public key must be at least 2048-bit with a valid exponent")
    canonical = f"rsa-v1:{n:x}:{e:x}"
    if text != canonical:
        raise ValueError("runner public key is not in canonical lowercase form")
    return canonical


def _runner_public_key_id(public_key: str) -> str:
    return hashlib.sha256(public_key.encode("ascii")).hexdigest()[:24]


def _state_authority_context(
    authority_secret: str | bytes | None = None,
    runner_authority_public_key: str | bytes | None = None,
) -> tuple[bytes, str]:
    """Load state secret plus runner public key; runner private key is forbidden."""

    state_secret = _authority_secret(authority_secret)
    if os.environ.get(RUNNER_AUTHORITY_KEY_ENV):
        raise ValueError(
            "runner private authority key is exposed to the autonomous state process"
        )
    runner_public_key = _runner_authority_public_key(runner_authority_public_key)
    if _authority_key_id(state_secret) == _runner_public_key_id(runner_public_key):
        raise ValueError("autonomous state and runner telemetry authority keys must be distinct")
    return state_secret, runner_public_key


def _authority_key_id(secret: bytes) -> str:
    return hashlib.sha256(secret).hexdigest()[:24]


def _authority_signature(payload: Mapping[str, Any], secret: bytes) -> str:
    material = copy.deepcopy(dict(payload))
    material.pop("authority_signature", None)
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hmac.new(secret, encoded, hashlib.sha256).hexdigest()


def _verify_runner_authority_signature(
    payload: Mapping[str, Any], signature: Any, public_key: str
) -> None:
    material = copy.deepcopy(dict(payload))
    material.pop("authority_signature", None)
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    _, n_text, e_text = public_key.split(":")
    n = int(n_text, 16)
    e = int(e_text, 16)
    modulus_bytes = (n.bit_length() + 7) // 8
    try:
        signature_bytes = bytes.fromhex(str(signature or ""))
    except ValueError as exc:
        raise ValueError("runner producer authority signature mismatch") from exc
    if len(signature_bytes) != modulus_bytes:
        raise ValueError("runner producer authority signature mismatch")
    signature_integer = int.from_bytes(signature_bytes, "big")
    if signature_integer >= n:
        raise ValueError("runner producer authority signature mismatch")
    recovered = pow(signature_integer, e, n).to_bytes(
        modulus_bytes, "big"
    )
    digest_info = SHA256_DIGEST_INFO_PREFIX + hashlib.sha256(
        RUNNER_SIGNATURE_DOMAIN + encoded
    ).digest()
    padding_length = modulus_bytes - len(digest_info) - 3
    if padding_length < 8:
        raise ValueError("runner producer authority signature mismatch")
    expected = b"\x00\x01" + (b"\xff" * padding_length) + b"\x00" + digest_info
    if not hmac.compare_digest(recovered, expected):
        raise ValueError("runner producer authority signature mismatch")


def _admission_receipt_material(
    state: Mapping[str, Any], secret: bytes, runner_public_key: str
) -> dict[str, Any]:
    binding = state.get("admission_binding")
    budget = binding.get("budget_envelope") if isinstance(binding, Mapping) else None
    return {
        "schema_version": "1.0",
        "receipt_type": "autonomous-admission-authority",
        "signature_scheme": "hmac-sha256",
        "authority_key_id": _authority_key_id(secret),
        "runner_authority_key_id": _runner_public_key_id(runner_public_key),
        "runner_authority_public_key": runner_public_key,
        "loop_id": state.get("loop_id"),
        "goal_sha256": canonical_json_sha256(state.get("goal")),
        "policy_sha256": canonical_json_sha256(state.get("policy")),
        "admission_binding_sha256": canonical_json_sha256(binding),
        "budget_envelope_sha256": canonical_json_sha256(budget),
        "authority_engine_sha256": file_sha256(AUTHORITY_ENGINE_PATH),
        "runner_producer_engine_sha256": file_sha256(RUNNER_PRODUCER_PATH),
    }


def attach_admission_authority(
    state: Mapping[str, Any], authority_secret: str | bytes | None = None
) -> dict[str, Any]:
    """Attach a host-secret HMAC receipt over every immutable admission input."""

    _require_managed_admission_binding(
        state.get("admission_binding"), validate_budget_time=False
    )
    result = copy.deepcopy(dict(state))
    secret, runner_public_key = _state_authority_context(authority_secret)
    receipt = _admission_receipt_material(result, secret, runner_public_key)
    receipt["authority_signature"] = _authority_signature(receipt, secret)
    result["admission_receipt"] = receipt
    # A changed admission root starts a fresh transition chain before the first
    # persisted runtime state.  Existing runtime transitions never call this.
    result.pop("runtime_state_seal", None)
    result.pop("transition_chain", None)
    return result


def validate_admission_authority(
    state: Mapping[str, Any], authority_secret: str | bytes | None = None
) -> dict[str, Any]:
    """Re-anchor persisted state in the host secret, not attacker-recomputable hashes."""

    _require_managed_admission_binding(
        state.get("admission_binding"), validate_budget_time=False
    )
    receipt = state.get("admission_receipt")
    if not isinstance(receipt, Mapping):
        raise ValueError("host admission authority receipt is missing")
    secret, runner_public_key = _state_authority_context(authority_secret)
    expected = _admission_receipt_material(state, secret, runner_public_key)
    supplied_signature = str(receipt.get("authority_signature") or "")
    if dict(receipt) != {**expected, "authority_signature": supplied_signature}:
        raise ValueError("admission authority signature mismatch")
    expected_signature = _authority_signature(expected, secret)
    if not hmac.compare_digest(supplied_signature, expected_signature):
        raise ValueError("admission authority signature mismatch")
    return dict(receipt)


def _runtime_state_payload_sha256(state: Mapping[str, Any]) -> str:
    material = copy.deepcopy(dict(state))
    material.pop("state_hash", None)
    material.pop("runtime_state_seal", None)
    material.pop("transition_chain", None)
    return canonical_json_sha256(material)


def _validate_transition_chain(
    state: Mapping[str, Any], secret: bytes, *, validate_current_payload: bool
) -> list[dict[str, Any]]:
    chain = state.get("transition_chain")
    seal = state.get("runtime_state_seal")
    if not isinstance(chain, list) or not chain or not all(
        isinstance(item, Mapping) for item in chain
    ):
        raise ValueError("runtime state authority seal is missing")
    previous_signature = ""
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(chain, start=1):
        entry = dict(raw)
        signature = str(entry.get("authority_signature") or "")
        expected_shape = {
            "schema_version": "1.0",
            "receipt_type": "autonomous-runtime-state-transition",
            "signature_scheme": "hmac-sha256",
            "authority_key_id": _authority_key_id(secret),
            "generation": index,
            "previous_authority_signature": previous_signature,
            "admission_authority_signature": str(
                entry.get("admission_authority_signature") or ""
            ),
            "state_payload_sha256": str(entry.get("state_payload_sha256") or ""),
            "transition_kind": str(entry.get("transition_kind") or ""),
            "authority_engine_sha256": file_sha256(AUTHORITY_ENGINE_PATH),
        }
        if entry != {**expected_shape, "authority_signature": signature}:
            raise ValueError("runtime state authority seal mismatch")
        if not SHA256_PATTERN.fullmatch(expected_shape["state_payload_sha256"]):
            raise ValueError("runtime state authority seal mismatch")
        if not expected_shape["transition_kind"]:
            raise ValueError("runtime state authority seal mismatch")
        if not hmac.compare_digest(signature, _authority_signature(expected_shape, secret)):
            raise ValueError("runtime state authority seal mismatch")
        normalized.append(entry)
        previous_signature = signature
    if not isinstance(seal, Mapping) or dict(seal) != normalized[-1]:
        raise ValueError("runtime state authority seal mismatch")
    current_admission = validate_admission_authority(state, secret)
    if normalized[-1]["admission_authority_signature"] != current_admission["authority_signature"]:
        raise ValueError("runtime state authority seal mismatch")
    if (
        validate_current_payload
        and normalized[-1]["state_payload_sha256"] != _runtime_state_payload_sha256(state)
    ):
        raise ValueError("runtime state authority seal mismatch")
    return normalized


def seal_runtime_state(
    state: Mapping[str, Any],
    *,
    transition_kind: str = "state-save",
    authority_secret: str | bytes | None = None,
) -> dict[str, Any]:
    """Append a host-HMAC transition seal over all evolving runtime state."""

    if not transition_kind.strip():
        raise ValueError("transition_kind is required")
    result = copy.deepcopy(dict(state))
    secret = _authority_secret(authority_secret)
    admission = validate_admission_authority(result, secret)
    existing = result.get("transition_chain")
    if existing:
        chain = _validate_transition_chain(result, secret, validate_current_payload=False)
    else:
        chain = []
    previous_signature = str(chain[-1]["authority_signature"]) if chain else ""
    material = {
        "schema_version": "1.0",
        "receipt_type": "autonomous-runtime-state-transition",
        "signature_scheme": "hmac-sha256",
        "authority_key_id": _authority_key_id(secret),
        "generation": len(chain) + 1,
        "previous_authority_signature": previous_signature,
        "admission_authority_signature": admission["authority_signature"],
        "state_payload_sha256": _runtime_state_payload_sha256(result),
        "transition_kind": transition_kind,
        "authority_engine_sha256": file_sha256(AUTHORITY_ENGINE_PATH),
    }
    material["authority_signature"] = _authority_signature(material, secret)
    chain.append(material)
    result["transition_chain"] = chain
    result["runtime_state_seal"] = copy.deepcopy(material)
    return result


def validate_runtime_state_seal(
    state: Mapping[str, Any], authority_secret: str | bytes | None = None
) -> dict[str, Any]:
    secret = _authority_secret(authority_secret)
    return _validate_transition_chain(
        state, secret, validate_current_payload=True
    )[-1]


def _runtime_utc_now() -> datetime:
    """Sample the Host clock inside the runtime, never from admission JSON."""

    return datetime.now(timezone.utc).astimezone(timezone.utc)


def materialize_budget_envelope(
    envelope: Any,
    *,
    max_change_budget: Any = None,
) -> dict[str, Any]:
    """Create the only canonical recovery budget envelope.

    Admission and CLI payloads are not user-authorization receipts.  A supplied
    envelope is therefore downgraded to the same finite Host safety default as
    an omitted envelope.  Resume does not call this materializer: it validates
    and reuses the envelope already sealed into canonical runtime state.
    """

    if envelope is not None and not isinstance(envelope, Mapping):
        raise ValueError("budget_envelope must be an object when supplied")

    current = _runtime_utc_now()
    changed_file_limit = HOST_SAFETY_DEFAULT_LIMITS["changed_file_limit"]
    if max_change_budget is not None:
        if (
            isinstance(max_change_budget, bool)
            or not isinstance(max_change_budget, int)
            or max_change_budget <= 0
        ):
            raise ValueError("max_change_budget must be a positive integer")
        changed_file_limit = min(changed_file_limit, max_change_budget)
    result = {
        "budget_origin": "host_safety_default",
        "budget_semantics": "pause_replan",
        "budget_binding_time_utc": current.isoformat(),
        "time_basis": "absolute-utc",
        "deadline_utc": (
            current + timedelta(seconds=HOST_SAFETY_DEFAULT_WINDOW_SECONDS)
        ).isoformat(),
        **HOST_SAFETY_DEFAULT_LIMITS,
        "changed_file_limit": changed_file_limit,
        "max_loop_depth": 1,
        "loop_depth": 1,
        "parent_loop_id": "",
        "ancestor_loop_ids": [],
    }

    errors = budget_envelope_errors(result, now=current)
    if errors:
        raise ValueError("invalid budget envelope: " + ", ".join(errors))
    return result


def budget_envelope_errors(
    envelope: Any,
    *,
    now: datetime | None = None,
    allow_user_explicit: bool = False,
) -> list[str]:
    """Return deterministic admission markers for an immutable resource envelope."""

    if not isinstance(envelope, Mapping):
        return ["budget_envelope"]
    errors: list[str] = []
    required = (
        "budget_origin",
        "budget_semantics",
        "time_basis",
        "deadline_utc",
        *BUDGET_LIMIT_FIELDS,
        "max_loop_depth",
        "loop_depth",
        "parent_loop_id",
        "ancestor_loop_ids",
    )
    for field in required:
        if field not in envelope:
            errors.append(field if field.startswith("budget_") else f"budget_{field}")
    if errors:
        return errors
    current = (now or _runtime_utc_now()).astimezone(timezone.utc)
    origin = envelope.get("budget_origin")
    semantics = envelope.get("budget_semantics")
    if origin not in BUDGET_ORIGIN_SEMANTICS:
        errors.append("budget_origin")
    if semantics not in set(BUDGET_ORIGIN_SEMANTICS.values()):
        errors.append("budget_semantics")
    if (
        origin in BUDGET_ORIGIN_SEMANTICS
        and semantics in set(BUDGET_ORIGIN_SEMANTICS.values())
        and BUDGET_ORIGIN_SEMANTICS[origin] != semantics
    ):
        errors.append("budget_origin_semantics")
    if origin == "user_explicit" and not allow_user_explicit:
        errors.append("budget_user_explicit_authorization")
    binding_time: datetime | None = None
    if origin == "host_safety_default":
        binding_time_text = envelope.get("budget_binding_time_utc")
        if not isinstance(binding_time_text, str) or not binding_time_text:
            errors.append("budget_binding_time_utc")
        else:
            try:
                binding_time = datetime.fromisoformat(
                    binding_time_text.replace("Z", "+00:00")
                )
            except (TypeError, ValueError):
                errors.append("budget_binding_time_utc")
            else:
                if (
                    binding_time.tzinfo is None
                    or binding_time.utcoffset() != timezone.utc.utcoffset(binding_time)
                ):
                    errors.append("budget_binding_time_utc")
                else:
                    binding_time = binding_time.astimezone(timezone.utc)
                    if binding_time > current:
                        errors.append("budget_binding_time_future")
    if envelope.get("time_basis") != "absolute-utc":
        errors.append("budget_time_basis")
    try:
        deadline = datetime.fromisoformat(str(envelope["deadline_utc"]).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        errors.append("budget_deadline_utc")
    else:
        if deadline.tzinfo is None or deadline.utcoffset() != timezone.utc.utcoffset(deadline):
            errors.append("budget_deadline_utc")
        elif deadline <= current:
            errors.append("budget_deadline_expired")
        elif binding_time is not None and deadline <= binding_time:
            errors.append("budget_deadline_before_binding")
        elif (
            origin == "host_safety_default"
            and binding_time is not None
            and (deadline - binding_time).total_seconds()
            > HOST_SAFETY_DEFAULT_WINDOW_SECONDS
        ):
            errors.append("budget_deadline_host_window")
    for field in BUDGET_LIMIT_FIELDS:
        value = envelope.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            errors.append(f"budget_{field}")
        elif (
            origin == "host_safety_default"
            and value > HOST_SAFETY_DEFAULT_LIMITS[field]
        ):
            errors.append(f"budget_{field}_host_limit")
    if envelope.get("max_loop_depth") != 1:
        errors.append("budget_max_loop_depth")
    if envelope.get("loop_depth") != 1:
        errors.append("budget_loop_depth")
    if envelope.get("parent_loop_id") != "":
        errors.append("budget_parent_loop_id")
    if envelope.get("ancestor_loop_ids") != []:
        errors.append("budget_ancestor_loop_ids")
    return sorted(set(errors))


def _string_list(value: Any, label: str) -> list[str]:
    if isinstance(value, str):
        result = [value]
    elif isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        result = list(value)
    else:
        raise ValueError(f"{label} must be a non-empty string list")
    if not result or any(not isinstance(item, str) or not item.strip() for item in result):
        raise ValueError(f"{label} must be a non-empty string list")
    return result


def build_managed_admission_binding(
    admission_contract: Mapping[str, Any],
    managed_authority: Any,
) -> dict[str, Any]:
    """Project one trusted, materialized admission into signed runtime state."""

    authority_error = _managed_admission_authority_error(
        managed_authority, admission_contract
    )
    if authority_error:
        raise ValueError(f"managed admission authority invalid: {authority_error}")
    authority = managed_authority
    execution = canonical_execution_context(admission_contract)
    policy = admission_contract.get("policy_decision")
    if not isinstance(policy, Mapping) or policy.get("decision") != "allow":
        raise ValueError("managed admission Policy decision is not allowed")
    policy_decision_id = str(policy.get("decision_id") or "").strip()
    if not policy_decision_id:
        raise ValueError("managed admission Policy decision_id is required")

    behavior_write = bool(admission_contract.get("allowed_writes"))
    raw_allowed_paths = (
        admission_contract.get("allowed_files")
        or admission_contract.get("allowed_writes")
        or []
    )
    allowed_paths = [] if not behavior_write else _string_list(
        raw_allowed_paths, "allowed_paths"
    )
    if len(set(allowed_paths)) != len(allowed_paths):
        raise ValueError("allowed_paths must not contain duplicates")

    oracle = admission_contract.get("test_oracle_contract")
    if not isinstance(oracle, Mapping):
        oracle = {"status": "not-required", "oracle_id": "readonly-no-oracle"}
    else:
        oracle = copy.deepcopy(dict(oracle))
        oracle.setdefault(
            "oracle_id", f"oracle-{canonical_json_sha256(oracle)[:24]}"
        )
    verifier = admission_contract.get("verifier_contract")
    if not isinstance(verifier, Mapping):
        verifier = {
            "status": "self-review-with-targeted-tests",
            "verifier_id": "self-review-targeted-tests",
        }
    else:
        verifier = copy.deepcopy(dict(verifier))
        verifier.setdefault(
            "verifier_id", f"verifier-{canonical_json_sha256(verifier)[:24]}"
        )
    envelope = copy.deepcopy(dict(admission_contract.get("budget_envelope") or {}))
    done_when = _string_list(admission_contract.get("done_when"), "done_when")
    evidence_required = _string_list(
        admission_contract.get("evidence_required"), "evidence_required"
    )
    command = execution["verification_command"]
    binding = {
        "admission_id": str(admission_contract.get("admission_id") or ""),
        "admission_contract_hash": authority.admission_contract_sha256,
        "wizard_decision_sha256": authority.wizard_decision_sha256,
        "policy_request_sha256": authority.policy_request_sha256,
        "policy_authorization_instruction_sha256": (
            authority.policy_authorization_instruction_sha256
        ),
        "policy_decision_id": policy_decision_id,
        "verifier_id": str(verifier.get("verifier_id") or ""),
        "oracle_id": str(oracle.get("oracle_id") or ""),
        "behavior_write": behavior_write,
        "allowed_paths": allowed_paths,
        **execution,
        "verification_command_sha256": canonical_json_sha256(command),
        "done_when": done_when,
        "done_when_sha256": canonical_json_sha256(done_when),
        "evidence_required": evidence_required,
        "evidence_required_sha256": canonical_json_sha256(evidence_required),
        "test_oracle_contract": oracle,
        "test_oracle_contract_sha256": canonical_json_sha256(oracle),
        "verifier_contract": verifier,
        "verifier_contract_sha256": canonical_json_sha256(verifier),
        "budget_envelope": envelope,
        "budget_envelope_sha256": canonical_json_sha256(envelope),
    }
    _require_managed_admission_binding(binding, validate_budget_time=True)
    return binding


def _require_managed_admission_binding(
    binding: Any,
    *,
    validate_budget_time: bool,
) -> None:
    if not isinstance(binding, Mapping):
        raise ValueError("managed runtime requires an admission_binding")
    required = (
        "admission_id",
        "admission_contract_hash",
        "wizard_decision_sha256",
        "policy_request_sha256",
        "policy_authorization_instruction_sha256",
        "policy_decision_id",
        "verifier_id",
        "oracle_id",
        "behavior_write",
        "allowed_paths",
        "implementation_root",
        "execution_cwd",
        "verification_executable_path",
        "verification_executable_sha256",
        "verification_command",
        "verification_command_sha256",
        "done_when",
        "done_when_sha256",
        "evidence_required",
        "evidence_required_sha256",
        "test_oracle_contract",
        "test_oracle_contract_sha256",
        "verifier_contract",
        "verifier_contract_sha256",
        "budget_envelope",
        "budget_envelope_sha256",
    )
    missing = [field for field in required if field not in binding]
    if missing:
        raise ValueError(
            "managed admission_binding is incomplete: " + ", ".join(missing)
        )
    for field in (
        "admission_contract_hash",
        "wizard_decision_sha256",
        "policy_request_sha256",
        "policy_authorization_instruction_sha256",
        "verification_executable_sha256",
        "verification_command_sha256",
        "done_when_sha256",
        "evidence_required_sha256",
        "test_oracle_contract_sha256",
        "verifier_contract_sha256",
        "budget_envelope_sha256",
    ):
        if not isinstance(binding.get(field), str) or not SHA256_PATTERN.fullmatch(
            str(binding.get(field))
        ):
            raise ValueError(f"managed admission_binding {field} is invalid")
    if not all(
        isinstance(binding.get(field), str) and str(binding.get(field)).strip()
        for field in ("admission_id", "policy_decision_id", "verifier_id", "oracle_id")
    ):
        raise ValueError("managed admission_binding identity is incomplete")
    if not isinstance(binding.get("behavior_write"), bool):
        raise ValueError("managed admission_binding behavior_write is invalid")
    allowed_paths = binding.get("allowed_paths")
    if not isinstance(allowed_paths, list) or any(
        not isinstance(item, str) or not item.strip() for item in allowed_paths
    ) or len(set(allowed_paths)) != len(allowed_paths):
        raise ValueError("managed admission_binding allowed_paths is invalid")
    if binding.get("behavior_write") and not allowed_paths:
        raise ValueError("managed behavior write requires allowed_paths")

    payload_hashes = (
        ("verification_command", "verification_command_sha256"),
        ("done_when", "done_when_sha256"),
        ("evidence_required", "evidence_required_sha256"),
        ("test_oracle_contract", "test_oracle_contract_sha256"),
        ("verifier_contract", "verifier_contract_sha256"),
        ("budget_envelope", "budget_envelope_sha256"),
    )
    for payload_field, digest_field in payload_hashes:
        if canonical_json_sha256(binding.get(payload_field)) != binding.get(digest_field):
            raise ValueError(
                f"managed admission_binding {payload_field} digest mismatch"
            )
    _string_list(binding.get("done_when"), "done_when")
    _string_list(binding.get("evidence_required"), "evidence_required")
    _execution_identity_material(binding)

    envelope = binding.get("budget_envelope")
    reference_time: datetime | None = None
    if not validate_budget_time and isinstance(envelope, Mapping):
        if envelope.get("budget_origin") == "host_safety_default":
            try:
                reference_time = datetime.fromisoformat(
                    str(envelope.get("budget_binding_time_utc") or "").replace(
                        "Z", "+00:00"
                    )
                )
            except ValueError:
                reference_time = datetime(1970, 1, 1, tzinfo=timezone.utc)
        else:
            reference_time = datetime(1970, 1, 1, tzinfo=timezone.utc)
    errors = budget_envelope_errors(
        envelope,
        now=reference_time,
        allow_user_explicit=True,
    )
    if errors:
        raise ValueError(
            "managed admission_binding budget_envelope is invalid: "
            + ", ".join(errors)
        )


def evaluate_current_verification_gate(gate_input: Mapping[str, Any]) -> dict[str, Any]:
    """Load and execute the current canonical gate instead of trusting stored output."""

    module_name = "wuyong_canonical_verification_gate_resume"
    spec = importlib.util.spec_from_file_location(module_name, VERIFICATION_GATE_ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {VERIFICATION_GATE_ENGINE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    output = module.evaluate_verification_gate(dict(gate_input))
    if not isinstance(output, Mapping):
        raise ValueError("canonical Verification Gate returned a non-object")
    return dict(output)


def _require_sha256(value: Any, field: str) -> str:
    normalized = str(value or "")
    if not SHA256_PATTERN.fullmatch(normalized):
        raise ValueError(f"{field} must be SHA256")
    return normalized


def _positive_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{field} must be a positive integer")
    return value


def build_loop_policy(intent: Mapping[str, Any]) -> dict[str, Any]:
    """Build the bounded v2 policy without claiming automatic command execution."""

    maximum = _positive_int(
        intent.get("max_iterations", ITERATION_REVIEW_INTERVAL),
        "max_iterations",
    )
    no_progress = _positive_int(
        intent.get("no_progress_limit", NO_PROGRESS_SIGNAL_THRESHOLD),
        "no_progress_limit",
    )
    same_failure = _positive_int(
        intent.get("same_failure_limit", SAME_FAILURE_SIGNAL_THRESHOLD),
        "same_failure_limit",
    )
    user_iteration_budget = intent.get("user_iteration_budget")
    if user_iteration_budget is not None:
        user_iteration_budget = _positive_int(
            user_iteration_budget,
            "user_iteration_budget",
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "enabled": intent.get("loop_policy", "auto") != "off",
        "max_iterations": maximum,
        "no_progress_limit": no_progress,
        "same_failure_limit": same_failure,
        "threshold_semantics": "advisory-recovery-signals",
        "user_iteration_budget": user_iteration_budget,
        "hard_stop_conditions": [
            "unknown-non-idempotent-external-outcome",
            "production",
            "payment-or-external-cost",
            "credential-mutation",
            "irreversible-external-action",
            "user-defined-budget-exhausted",
        ],
        "default_continue": True,
        "checkpoint_policy": "on_exception",
        # The host remains the execution authority.  This state machine only
        # authorises the next bounded attempt.
        "automatic_execution": False,
        "max_loop_depth": 1,
        "execution_model": "foreground-host-mediated",
        "unknown_outcome_policy": "reconcile-before-retry",
        "progress_interval_seconds": 30,
        "verification_gate_required": True,
    }


def admit_autonomous_loop(
    intent: Mapping[str, Any],
    admission_contract: Mapping[str, Any],
    *,
    managed_authority: Any = None,
) -> dict[str, Any]:
    """Admit local recovery with an independent-review or self-review verification path."""

    missing: list[str] = []
    task_kind = str(intent.get("task_kind", ""))
    never_auto = {"commit", "push", "publish", "release", "deploy"}

    if intent.get("loop_policy") == "off":
        missing.append("loop_policy")
    if task_kind in never_auto:
        missing.append("publish_or_git_gate")
    elif task_kind not in AUTO_TASK_KINDS:
        missing.append("task_kind")
    if intent.get("mutates_credentials"):
        missing.append("credentials")
    if intent.get("production_mutation"):
        missing.append("production_mutation")
    if intent.get("paid_external_action"):
        missing.append("payment_or_external_cost")
    if intent.get("irreversible_external_action"):
        missing.append("irreversible_external_action")
    if intent.get("unknown_non_idempotent_external_outcome"):
        missing.append("unknown_non_idempotent_external_outcome")
    state_secret: bytes | None = None
    runner_public_key: str | None = None
    try:
        state_secret = _authority_secret()
    except ValueError:
        missing.append("host_authority_key")
    try:
        runner_public_key = _runner_authority_public_key()
    except ValueError:
        missing.append("runner_authority_public_key")
    if os.environ.get(RUNNER_AUTHORITY_KEY_ENV):
        missing.extend(
            ["runner_private_key_exposed_to_state_authority", "authority_keys_not_distinct"]
        )
    if (
        state_secret is not None
        and runner_public_key is not None
        and _authority_key_id(state_secret) == _runner_public_key_id(runner_public_key)
    ):
        missing.append("authority_keys_not_distinct")
    try:
        loop_depth = int(intent.get("loop_depth", 1))
    except (TypeError, ValueError):
        loop_depth = ITERATION_REVIEW_INTERVAL
    if loop_depth > 1:
        missing.append("loop_depth")
    if not intent.get("final_goal_provided"):
        missing.append("final_goal")
    if not intent.get("autonomous_execution_requested"):
        missing.append("execution_authorization")
    authority_error = _managed_admission_authority_error(
        managed_authority, admission_contract
    )
    if authority_error:
        missing.append(authority_error)
    independent_verifier_available = bool(intent.get("independent_verifier_available"))

    policy = admission_contract.get("policy_decision")
    if not isinstance(policy, Mapping) or policy.get("decision") != "allow":
        missing.append("policy_decision")
    else:
        if not str(policy.get("decision_id") or "").strip():
            missing.append("policy_decision_id")
        allowed_actions = {str(item) for item in policy.get("allowed_actions") or []}
        if not {"execute-work-unit", "bounded-recovery"}.issubset(allowed_actions):
            missing.append("policy_allowed_actions")
    verifier = admission_contract.get("verifier_contract")
    if independent_verifier_available and (
        not isinstance(verifier, Mapping)
        or verifier.get("status") != "pass"
        or not verifier.get("verifier_id")
    ):
        missing.append("verifier_contract")
    behavior_write = bool(intent.get("behavior_write")) or bool(admission_contract.get("allowed_writes"))
    if behavior_write:
        oracle = admission_contract.get("test_oracle_contract")
        if not isinstance(oracle, Mapping) or oracle.get("status") != "pass":
            missing.append("test_oracle_contract")

    required_nonempty_fields = (
        "admission_id",
        "primary_goal",
        "primary_output",
        "implementation_root",
        "execution_cwd",
        "allowed_reads",
        "no_touch",
        "max_change_budget",
        "verification_command",
        "done_when",
        "stop_when",
        "evidence_required",
    )
    for field in required_nonempty_fields:
        value = admission_contract.get(field)
        if value is None or value == "" or value == []:
            missing.append(field)
    for field in ("allowed_writes", "allowed_files"):
        if field not in admission_contract or not isinstance(admission_contract.get(field), list):
            missing.append(field)
    try:
        canonical_verification_command(admission_contract.get("verification_command"))
    except ValueError as exc:
        marker = (
            "verification_command_requires_argv_for_backslash_paths"
            if "backslash" in str(exc)
            else "verification_command"
        )
        missing.append(marker)
    try:
        canonical_execution_context(admission_contract)
    except (OSError, ValueError):
        missing.append("execution_context")
    missing.extend(budget_envelope_errors(admission_contract.get("budget_envelope")))

    status = "admitted" if not missing else "not-admitted"
    if any(
        item in missing
        for item in (
            "credentials",
            "production_mutation",
            "payment_or_external_cost",
            "irreversible_external_action",
            "unknown_non_idempotent_external_outcome",
        )
    ):
        status = "needs_user_decision"
    if policy and isinstance(policy, Mapping) and policy.get("decision") == "block":
        status = "blocked"

    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "runnable": status == "admitted",
        "activation_source": "final-goal-default-auto" if status == "admitted" else "gate-rejected",
        "missing_or_blocked": sorted(set(missing)),
        "ralph_provider_role": "compatibility-only-not-execution-backend",
        "execution_model": "foreground-host-mediated",
        "bundled_producer_status": "host_capability_required",
        "runnable_scope": "contract-state-machine-only",
        "review_mode": (
            "independent-review"
            if independent_verifier_available
            else "self-review-with-targeted-tests"
        ),
        "required_host_capabilities": [
            "trusted-token-cost-telemetry-provider",
            "trusted-workspace-diff-provider-for-behavior-writes",
        ],
    }


def _fresh_unverified_gate_output() -> dict[str, Any]:
    """Return a schema-valid placeholder that can never authorize completion."""

    context_marker = {
        "schema_version": "1.0",
        "lifecycle_stage": "fresh",
        "completion_decision": "unverified",
        "verification_status": "unverified",
        "reason": "verification_not_run",
    }
    return {
        "completion_decision": "unverified",
        "verification_status": "unverified",
        "verification_context_sha256": canonical_json_sha256(context_marker),
        "acceptance_matrix": [],
        "command_results": [],
        "failed_commands": [],
        "invalid_commands": [],
        "security_violations": [],
        "accepted_evidence": [],
        "rejected_evidence": [],
        "missing_evidence": ["verification_not_run"],
        "cannot_claim_done_reasons": ["verification_not_run"],
        "path_violations": [],
    }


def new_loop_state(
    loop_id: str,
    goal: str,
    policy: Mapping[str, Any],
    *,
    admission_binding: Mapping[str, Any] | None = None,
    managed_runtime: bool = False,
) -> dict[str, Any]:
    if not loop_id or not goal:
        raise ValueError("loop_id and goal are required")
    if managed_runtime or admission_binding is not None:
        _require_managed_admission_binding(admission_binding, validate_budget_time=True)
    state = {
        "schema_version": SCHEMA_VERSION,
        "loop_id": loop_id,
        "goal": goal,
        "policy": copy.deepcopy(dict(policy)),
        "status": "ready",
        "attempts": [],
        "same_failure_count": 0,
        "no_progress_count": 0,
        "recovery_signals": [],
        "last_failure_fingerprint": "",
        "usage_totals": {field: 0 for field in USAGE_TOTAL_FIELDS},
        "admission_binding": copy.deepcopy(dict(admission_binding or {})),
        "verification_gate": {
            "completion_decision": "not_run",
            "gate_output": _fresh_unverified_gate_output(),
            "receipt_id": "",
            "receipt_path": "",
            "receipt_sha256": "",
            "gate_input_sha256": "",
            "acceptance_matrix_sha256": "",
            "evidence_manifest_sha256": "",
            "verification_gate_engine_sha256": "",
        },
        "evidence_links": [],
        "blocking_reasons": [],
    }
    if admission_binding is None:
        return state
    return attach_admission_authority(state)


def start_attempt(
    state: Mapping[str, Any],
    *,
    attempt_id: str,
    idempotency_key: str,
    side_effect_class: str,
    action_kind: str | None = None,
    action_digest: str | None = None,
    started_at: str | None = None,
) -> dict[str, Any]:
    _require_managed_admission_binding(
        state.get("admission_binding"), validate_budget_time=False
    )
    validate_admission_authority(state)
    exhausted = budget_exhaustion_reasons(state, inclusive=True)
    if exhausted:
        if _budget_semantics(state, exhausted) == "pause_replan":
            raise ValueError(
                "host safety autonomous budget reached; pause_replan: "
                + ", ".join(exhausted)
            )
        raise ValueError(f"immutable autonomous budget exhausted: {', '.join(exhausted)}")
    result = copy.deepcopy(dict(state))
    if result.get("status") not in STARTABLE_STATUSES:
        raise ValueError(f"loop state {result.get('status')} is not eligible for another attempt")
    user_iteration_budget = result["policy"].get("user_iteration_budget")
    if (
        isinstance(user_iteration_budget, int)
        and len(result.get("attempts", [])) >= user_iteration_budget
    ):
        raise ValueError("loop is not eligible: user-defined iteration budget exhausted")
    if side_effect_class not in {"readonly", "idempotent", "non-idempotent"}:
        raise ValueError("unsupported side_effect_class")
    if not attempt_id or not idempotency_key:
        raise ValueError("attempt_id and idempotency_key are required")
    if any(item.get("attempt_id") == attempt_id for item in result.get("attempts", [])):
        raise ValueError("duplicate attempt_id")
    if any(item.get("idempotency_key") == idempotency_key for item in result.get("attempts", [])):
        raise ValueError("duplicate idempotency_key")

    timestamp = started_at or datetime.now(timezone.utc).isoformat()
    effective_action_kind = action_kind or {
        "readonly": "readonly-observation",
        "idempotent": "bounded-idempotent-change",
        "non-idempotent": "explicit-non-idempotent-action",
    }[side_effect_class]
    if effective_action_kind not in ACTION_KINDS:
        raise ValueError("unsupported action_kind")
    effective_action_digest = action_digest or hashlib.sha256(
        f"legacy:{effective_action_kind}:{idempotency_key}".encode("utf-8")
    ).hexdigest()
    if not re.fullmatch(r"[0-9a-f]{64}", effective_action_digest):
        raise ValueError("action_digest must be SHA256")
    action_material = {
        "action_kind": effective_action_kind,
        "action_digest": effective_action_digest,
        "idempotency_key": idempotency_key,
        "side_effect_class": side_effect_class,
    }
    action_hash = hashlib.sha256(
        json.dumps(action_material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    result.setdefault("attempts", []).append(
        {
            "attempt_id": attempt_id,
            "idempotency_key": idempotency_key,
            "side_effect_class": side_effect_class,
            "action_kind": effective_action_kind,
            "action_digest": effective_action_digest,
            "action_hash": action_hash,
            "started_at": timestamp,
            "status": "running",
            "result": None,
        }
    )
    result["status"] = "running_attempt"
    return result


def _artifact_file(path: Path | str, artifact_root: Path | str, field: str) -> Path:
    resolved, _ = _bounded_path(Path(path), Path(artifact_root))
    if not resolved.is_file():
        raise ValueError(f"{field} does not reference an artifact file")
    return resolved


def _attempt_result_sha256(payload: Mapping[str, Any]) -> str:
    material = copy.deepcopy(dict(payload))
    material.pop("attempt_result_sha256", None)
    material.pop("progress_receipt", None)
    return canonical_json_sha256(material)


def _changed_path_allowed(path: str, allowed_paths: list[str]) -> bool:
    normalized = path.replace("\\", "/")
    for allowed in allowed_paths:
        pattern = str(allowed).replace("\\", "/")
        if normalized == pattern or fnmatch.fnmatchcase(normalized, pattern):
            return True
    return False


def _unified_diff_changed_files(diff_path: Path) -> list[str]:
    """Extract canonical changed paths from a bounded unified diff artifact."""

    try:
        lines = diff_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise ValueError("diff artifact must be UTF-8 unified diff text") from exc
    changed: list[str] = []
    previous_old = ""
    for line in lines:
        if line.startswith("--- "):
            previous_old = line[4:].split("\t", 1)[0].strip()
            continue
        if not line.startswith("+++ "):
            continue
        new_path = line[4:].split("\t", 1)[0].strip()
        candidate = previous_old if new_path == "/dev/null" else new_path
        if candidate == "/dev/null":
            continue
        if candidate.startswith(("a/", "b/")):
            candidate = candidate[2:]
        normalized = candidate.replace("\\", "/").strip()
        if not normalized or normalized.startswith("/") or ".." in Path(normalized).parts:
            raise ValueError("diff artifact contains an unsafe changed path")
        if normalized not in changed:
            changed.append(normalized)
    if not changed:
        raise ValueError("diff artifact contains no canonical unified-diff file headers")
    return changed


def validate_attempt_artifacts(
    state: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
) -> dict[str, Any]:
    """Bind behavior-write results to an actual diff artifact and admission paths."""

    normalized = copy.deepcopy(dict(attempt_result))
    binding = state.get("admission_binding")
    if not isinstance(binding, Mapping):
        return normalized

    expected_oracle = str(binding.get("oracle_id") or "")
    expected_verifier = str(binding.get("verifier_id") or "")
    if normalized.get("oracle_id") != expected_oracle:
        raise ValueError("attempt result oracle_id mismatch")
    if normalized.get("verifier_id") != expected_verifier:
        raise ValueError("attempt result verifier_id mismatch")

    behavior_write = binding.get("behavior_write") is True
    change_set = normalized.get("change_set")
    if behavior_write:
        if not isinstance(change_set, list) or not change_set or not all(
            isinstance(item, str) and item.strip() for item in change_set
        ):
            raise ValueError("behavior write attempt result requires a non-empty change_set")
        if len(set(change_set)) != len(change_set):
            raise ValueError("behavior write change_set contains duplicates")
        allowed_paths = [str(item) for item in binding.get("allowed_paths") or []]
        if not allowed_paths or any(not _changed_path_allowed(item, allowed_paths) for item in change_set):
            raise ValueError("behavior write change_set is outside admitted paths")
        raw_diff_path = str(normalized.get("diff_artifact_path") or "").strip()
        if not raw_diff_path:
            raise ValueError("behavior write attempt result requires diff_artifact_path")
        diff_path = _artifact_file(raw_diff_path, artifact_root, "diff_artifact_path")
        expected_diff = _require_sha256(normalized.get("diff_sha256"), "diff_sha256")
        if file_sha256(diff_path) != expected_diff:
            raise ValueError("diff_sha256 mismatch with diff artifact")
        diff_change_set = _unified_diff_changed_files(diff_path)
        normalized_change_set = [str(item).replace("\\", "/") for item in change_set]
        if diff_change_set != normalized_change_set:
            raise ValueError("behavior write change_set does not match diff artifact paths")
        normalized["diff_artifact_path"] = str(diff_path)
    elif change_set not in (None, []):
        raise ValueError("readonly attempt cannot declare a behavior change_set")
    return normalized


def _nonnegative_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _safe_artifact_component(value: Any) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "")).strip("-.")
    if not normalized:
        raise ValueError("artifact identifier is empty")
    return normalized


def _utc_timestamp(value: Any, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 UTC timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"{field} must be an ISO-8601 UTC timestamp")
    return parsed


def _runner_timing_material(
    payload: Mapping[str, Any], deadline: datetime
) -> dict[str, Any]:
    started = _utc_timestamp(payload.get("command_started_at"), "runner command start")
    terminated = _utc_timestamp(
        payload.get("process_terminated_at"), "runner process termination"
    )
    finished = _utc_timestamp(payload.get("command_finished_at"), "runner command finish")
    evidence_completed = _utc_timestamp(
        payload.get("evidence_completed_at"), "runner evidence completion"
    )
    if not (started <= terminated == finished <= evidence_completed):
        raise ValueError("runner telemetry timestamps are not ordered or canonically separated")
    timed_out = payload.get("timed_out")
    if not isinstance(timed_out, bool):
        raise ValueError("runner timed_out must be boolean")
    cancellation_text = str(payload.get("cancellation_requested_at") or "")
    if timed_out:
        cancellation = _utc_timestamp(cancellation_text, "runner cancellation request")
        if not (started <= cancellation <= terminated):
            raise ValueError("runner cancellation timestamp is not ordered")
    else:
        if cancellation_text:
            raise ValueError("non-timeout runner result cannot declare cancellation")
        cancellation = None
    deadline_overrun = payload.get("deadline_overrun")
    if not isinstance(deadline_overrun, bool) or deadline_overrun != (terminated > deadline):
        raise ValueError("runner deadline_overrun does not match process termination")
    if deadline_overrun and (
        not timed_out or cancellation is None or cancellation > deadline
    ):
        raise ValueError(
            "runner crossed the hard deadline without a pre-deadline cancellation request"
        )
    return {
        "command_started_at": started.isoformat(),
        "cancellation_requested_at": cancellation.isoformat() if cancellation else "",
        "process_terminated_at": terminated.isoformat(),
        "command_finished_at": finished.isoformat(),
        "evidence_completed_at": evidence_completed.isoformat(),
        "deadline_overrun": deadline_overrun,
    }


def canonical_verification_command(command: Any) -> list[str]:
    """Normalize a legacy safe string once; canonical runtime state is argv-only."""

    if isinstance(command, str):
        if "\\" in command:
            raise ValueError(
                "legacy verification_command strings containing backslash paths are ambiguous; "
                "use an argv array"
            )
        argv = shlex.split(command, posix=True)
    elif isinstance(command, Sequence) and not isinstance(command, (bytes, bytearray)):
        argv = list(command)
    else:
        raise ValueError("admitted verification_command must be a string or argv array")
    if not argv or any(not isinstance(item, str) or not item for item in argv):
        raise ValueError("admitted verification_command argv is invalid")
    return argv


def canonical_execution_context(admission_contract: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve cwd and argv[0] once so admission binds actual execution semantics."""

    root_input = Path(str(admission_contract.get("implementation_root") or "")).expanduser()
    cwd_input = Path(str(admission_contract.get("execution_cwd") or "")).expanduser()
    if not root_input.is_absolute() or not cwd_input.is_absolute():
        raise ValueError("implementation_root and execution_cwd must be absolute paths")
    implementation_root = root_input.resolve(strict=True)
    execution_cwd = cwd_input.resolve(strict=True)
    if not implementation_root.is_dir() or not execution_cwd.is_dir():
        raise ValueError("implementation_root and execution_cwd must be existing directories")
    try:
        execution_cwd.relative_to(implementation_root)
    except ValueError as exc:
        raise ValueError("execution_cwd must stay under implementation_root") from exc

    command = canonical_verification_command(admission_contract.get("verification_command"))
    executable_input = Path(command[0]).expanduser()
    if executable_input.is_absolute():
        executable = executable_input.resolve(strict=True)
    elif executable_input.parent != Path("."):
        executable = (execution_cwd / executable_input).resolve(strict=True)
    else:
        located = shutil.which(command[0])
        if not located:
            raise ValueError("verification command executable cannot be resolved")
        executable = Path(located).resolve(strict=True)
    if not executable.is_file():
        raise ValueError("verification command executable must be a regular file")
    command[0] = str(executable)
    return {
        "implementation_root": str(implementation_root),
        "execution_cwd": str(execution_cwd),
        "verification_command": command,
        "verification_executable_path": str(executable),
        "verification_executable_sha256": file_sha256(executable),
    }


def _verification_argv(command: Any) -> list[str]:
    if isinstance(command, str):
        raise ValueError(
            "admitted verification_command must already be a canonical argv array"
        )
    return canonical_verification_command(command)


def _execution_identity_material(binding: Mapping[str, Any]) -> dict[str, str]:
    implementation_root = str(binding.get("implementation_root") or "")
    execution_cwd = str(binding.get("execution_cwd") or "")
    executable_path = str(binding.get("verification_executable_path") or "")
    executable_sha256 = str(binding.get("verification_executable_sha256") or "")
    if not implementation_root or not execution_cwd or not executable_path:
        raise ValueError("runner execution identity binding is incomplete")
    if not SHA256_PATTERN.fullmatch(executable_sha256):
        raise ValueError("runner executable identity digest is invalid")
    command = _verification_argv(binding.get("verification_command"))
    if command[0] != executable_path:
        raise ValueError("runner command executable does not match admission binding")
    return {
        "implementation_root": implementation_root,
        "execution_cwd": execution_cwd,
        "verification_executable_path": executable_path,
        "verification_executable_sha256": executable_sha256,
    }


def _measurement_value(
    status: Any, value: Any, reason: Any, field: str
) -> tuple[str, int | None, str]:
    normalized_status = str(status or "")
    normalized_reason = str(reason or "").strip()
    if normalized_status not in {"available", "unavailable"}:
        raise ValueError(f"runner {field} measurement status is invalid")
    if not normalized_reason:
        raise ValueError(f"runner {field} measurement reason is required")
    if normalized_status == "unavailable":
        if value is not None:
            raise ValueError(f"unavailable runner {field} measurement must use null")
        return normalized_status, None, normalized_reason
    return normalized_status, _nonnegative_int(value, field), normalized_reason


def _runner_usage_telemetry_material(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
    telemetry: Mapping[str, Any],
    *,
    state_secret: bytes,
    runner_public_key: str,
) -> dict[str, Any]:
    """Rebuild one producer receipt from authoritative state and artifacts."""

    normalized_result = validate_attempt_artifacts(state, attempt_result, artifact_root)
    binding = state.get("admission_binding") or {}
    envelope = binding.get("budget_envelope") or {}
    deadline_text = str(envelope.get("deadline_utc") or "")
    deadline = _utc_timestamp(deadline_text, "runner execution deadline")
    timing = _runner_timing_material(telemetry, deadline)
    timeout_seconds = telemetry.get("execution_timeout_seconds")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or timeout_seconds <= 0
    ):
        raise ValueError("runner execution_timeout_seconds must be positive")
    admission = validate_admission_authority(state, state_secret)
    test_result = validate_test_result_receipt(
        state,
        attempt,
        str(telemetry.get("test_result_receipt_path") or ""),
        artifact_root,
        state_secret,
        runner_public_key,
    )
    timing_fields = set(timing)
    if any(telemetry.get(field) != test_result.get(field) for field in timing_fields):
        raise ValueError("runner usage telemetry timing does not match test result receipt")
    tokens_status, tokens_used, tokens_reason = _measurement_value(
        telemetry.get("tokens_measurement_status"),
        telemetry.get("tokens_used"),
        telemetry.get("tokens_measurement_reason"),
        "tokens_used",
    )
    cost_status, cost_used, cost_reason = _measurement_value(
        telemetry.get("cost_measurement_status"),
        telemetry.get("cost_microunits"),
        telemetry.get("cost_measurement_reason"),
        "cost_microunits",
    )
    tools_status, tools_used, tools_reason = _measurement_value(
        telemetry.get("tool_calls_measurement_status"),
        telemetry.get("tool_calls_used"),
        telemetry.get("tool_calls_measurement_reason"),
        "tool_calls_used",
    )
    change_set = list(normalized_result.get("change_set") or [])
    if binding.get("behavior_write") is True:
        diff_path = _artifact_file(
            normalized_result.get("diff_artifact_path"), artifact_root, "diff_artifact_path"
        )
        diff_artifact_path = str(diff_path)
        diff_sha256 = file_sha256(diff_path)
        diff_bytes = diff_path.stat().st_size
    else:
        diff_artifact_path = ""
        diff_sha256 = ""
        diff_bytes = 0
    return {
        "schema_version": "1.0",
        "signature_scheme": RUNNER_SIGNATURE_SCHEME,
        "authority_key_id": _runner_public_key_id(runner_public_key),
        "admission_authority_signature": admission["authority_signature"],
        "producer": "wuyong-autonomous-host-runner",
        "producer_engine_sha256": file_sha256(RUNNER_PRODUCER_PATH),
        "loop_id": state.get("loop_id"),
        "attempt_id": attempt.get("attempt_id"),
        "action_hash": attempt.get("action_hash"),
        "oracle_id": binding.get("oracle_id"),
        "verification_command_sha256": canonical_json_sha256(
            binding.get("verification_command")
        ),
        "command_argv_sha256": canonical_json_sha256(
            _verification_argv(binding.get("verification_command"))
        ),
        **_execution_identity_material(binding),
        **timing,
        "execution_deadline_utc": deadline_text,
        "execution_timeout_seconds": timeout_seconds,
        "timed_out": test_result["timed_out"],
        "returncode": test_result["returncode"],
        "status": test_result["status"],
        "raw_output_artifact_path": test_result["raw_output_artifact_path"],
        "raw_output_artifact_sha256": test_result["raw_output_artifact_sha256"],
        "raw_output_bytes": test_result["raw_output_bytes"],
        "raw_output_total_bytes": test_result["raw_output_total_bytes"],
        "raw_output_truncated": test_result["raw_output_truncated"],
        "raw_output_limit_bytes": test_result["raw_output_limit_bytes"],
        "receipt_type": "autonomous-runner-usage-telemetry",
        "telemetry_source": "wuyong-autonomous-host-runner",
        "test_result_receipt_path": test_result["receipt_path"],
        "test_result_receipt_sha256": test_result["receipt_file_sha256"],
        "test_result_authority_signature": test_result["authority_signature"],
        "tokens_measurement_status": tokens_status,
        "tokens_used": tokens_used,
        "tokens_measurement_reason": tokens_reason,
        "cost_measurement_status": cost_status,
        "cost_microunits": cost_used,
        "cost_measurement_reason": cost_reason,
        "tool_calls_measurement_status": tools_status,
        "tool_calls_used": tools_used,
        "tool_calls_measurement_reason": tools_reason,
        "changed_files": change_set,
        "changed_file_count": len(change_set),
        "diff_artifact_path": diff_artifact_path,
        "diff_sha256": diff_sha256,
        "diff_bytes": diff_bytes,
    }


def issue_runner_usage_telemetry(
    state: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
    *,
    tokens_used: int,
    cost_microunits: int,
    tool_calls_used: int,
    command_started_at: str | None = None,
    command_finished_at: str | None = None,
    authority_secret: str | bytes | None = None,
    runner_authority_public_key: str | bytes | None = None,
) -> dict[str, Any]:
    """Refuse in-process signing; only autonomous_host_runner.py may produce it."""

    raise ValueError(
        "autonomous host runner producer receipt required; loop cannot sign caller usage counters"
    )


def validate_runner_usage_telemetry(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    telemetry_path: Path | str,
    artifact_root: Path | str,
    authority_secret: str | bytes | None = None,
    runner_authority_public_key: str | bytes | None = None,
) -> dict[str, Any]:
    path = _artifact_file(telemetry_path, artifact_root, "runner usage telemetry")
    telemetry = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(telemetry, Mapping):
        raise ValueError("runner usage telemetry must be an object")
    state_secret, runner_public_key = _state_authority_context(
        authority_secret, runner_authority_public_key
    )
    expected = _runner_usage_telemetry_material(
        state,
        attempt,
        attempt_result,
        artifact_root,
        telemetry,
        state_secret=state_secret,
        runner_public_key=runner_public_key,
    )
    supplied = str(telemetry.get("authority_signature") or "")
    if dict(telemetry) != {**expected, "authority_signature": supplied}:
        raise ValueError("runner usage telemetry binding mismatch")
    _verify_runner_authority_signature(expected, supplied, runner_public_key)
    return {
        "receipt_path": str(path),
        "receipt_file_sha256": file_sha256(path),
        **dict(telemetry),
    }


def _usage_receipt_material(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
    *,
    runner_telemetry: Mapping[str, Any],
    secret: bytes,
) -> dict[str, Any]:
    normalized_result = validate_attempt_artifacts(state, attempt_result, artifact_root)
    binding = state.get("admission_binding") or {}
    behavior_write = binding.get("behavior_write") is True
    change_set = list(normalized_result.get("change_set") or [])
    if behavior_write:
        diff_path = _artifact_file(
            normalized_result["diff_artifact_path"], artifact_root, "diff_artifact_path"
        )
        diff_sha256 = file_sha256(diff_path)
        diff_bytes = diff_path.stat().st_size
    else:
        diff_path = None
        diff_sha256 = ""
        diff_bytes = 0
    admission = validate_admission_authority(state, secret)
    return {
        "schema_version": "1.0",
        "receipt_type": "autonomous-host-usage",
        "signature_scheme": "hmac-sha256",
        "authority_key_id": _authority_key_id(secret),
        "admission_authority_signature": admission["authority_signature"],
        "loop_id": state.get("loop_id"),
        "attempt_id": attempt.get("attempt_id"),
        "action_hash": attempt.get("action_hash"),
        "runner_telemetry_path": str(runner_telemetry.get("receipt_path") or ""),
        "runner_telemetry_sha256": str(
            runner_telemetry.get("receipt_file_sha256") or ""
        ),
        "runner_telemetry_authority_signature": str(
            runner_telemetry.get("authority_signature") or ""
        ),
        "tokens_used": _nonnegative_int(runner_telemetry.get("tokens_used"), "tokens_used"),
        "cost_microunits": _nonnegative_int(
            runner_telemetry.get("cost_microunits"), "cost_microunits"
        ),
        "tool_calls_used": _nonnegative_int(
            runner_telemetry.get("tool_calls_used"), "tool_calls_used"
        ),
        "changed_files": change_set,
        "changed_file_count": len(change_set),
        "diff_artifact_path": str(diff_path) if diff_path else "",
        "diff_sha256": diff_sha256,
        "diff_bytes": diff_bytes,
        "authority_engine_sha256": file_sha256(AUTHORITY_ENGINE_PATH),
    }


def _require_available_budget_telemetry(
    telemetry: Mapping[str, Any],
) -> tuple[int, int, int]:
    unavailable = [
        name
        for name, status_field in (
            ("tokens_used", "tokens_measurement_status"),
            ("cost_microunits", "cost_measurement_status"),
            ("tool_calls_used", "tool_calls_measurement_status"),
        )
        if telemetry.get(status_field) != "available"
    ]
    if unavailable:
        raise ValueError(
            "required budget telemetry unavailable: " + ", ".join(unavailable)
        )
    return (
        _nonnegative_int(telemetry.get("tokens_used"), "tokens_used"),
        _nonnegative_int(telemetry.get("cost_microunits"), "cost_microunits"),
        _nonnegative_int(telemetry.get("tool_calls_used"), "tool_calls_used"),
    )


def issue_usage_receipt(
    state: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
    *,
    runner_telemetry_artifact_path: Path | str | None = None,
    tokens_used: int | None = None,
    cost_microunits: int | None = None,
    tool_calls_used: int | None = None,
    authority_secret: str | bytes | None = None,
    runner_authority_public_key: str | bytes | None = None,
) -> dict[str, Any]:
    """Host-only: sign measured per-attempt usage and actual diff bytes."""

    attempts = state.get("attempts") or []
    if not attempts or attempts[-1].get("status") != "running":
        raise ValueError("there is no running attempt for a usage receipt")
    attempt = attempts[-1]
    if attempt_result.get("attempt_id") != attempt.get("attempt_id"):
        raise ValueError("usage receipt attempt_id mismatch")
    if attempt_result.get("action_hash") != attempt.get("action_hash"):
        raise ValueError("usage receipt action_hash mismatch")
    secret = _authority_secret(authority_secret)
    if state.get("runtime_state_seal"):
        validate_runtime_state_seal(state, secret)
    if not runner_telemetry_artifact_path:
        raise ValueError("runner usage telemetry artifact is required")
    telemetry = validate_runner_usage_telemetry(
        state,
        attempt,
        attempt_result,
        runner_telemetry_artifact_path,
        artifact_root,
        secret,
        runner_authority_public_key,
    )
    telemetry_counters = _require_available_budget_telemetry(telemetry)
    supplied_counters = (tokens_used, cost_microunits, tool_calls_used)
    if any(value is not None for value in supplied_counters) and supplied_counters != telemetry_counters:
        raise ValueError("caller usage counters do not match signed runner telemetry")
    receipt = _usage_receipt_material(
        state,
        attempt,
        attempt_result,
        artifact_root,
        runner_telemetry=telemetry,
        secret=secret,
    )
    receipt["authority_signature"] = _authority_signature(receipt, secret)
    receipt_path = (
        Path(artifact_root).resolve(strict=False)
        / "aiskill-runtime"
        / "autonomous-loop-receipts"
        / _safe_artifact_component(state.get("loop_id"))
        / f"{_safe_artifact_component(attempt.get('attempt_id'))}-usage.json"
    )
    written = write_bound_json_artifact(receipt_path, receipt, artifact_root)
    return {
        "receipt_path": written["receipt_path"],
        "receipt_file_sha256": written["receipt_sha256"],
        **receipt,
    }


def validate_usage_receipt(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    receipt_path: Path | str,
    artifact_root: Path | str,
    authority_secret: str | bytes | None = None,
    runner_authority_public_key: str | bytes | None = None,
) -> dict[str, Any]:
    """Validate host HMAC, attempt/action binding, and mechanical diff accounting."""

    path = _artifact_file(receipt_path, artifact_root, "usage_receipt_path")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(receipt, Mapping):
        raise ValueError("usage receipt must be an object")
    secret = _authority_secret(authority_secret)
    runner_telemetry = validate_runner_usage_telemetry(
        state,
        attempt,
        attempt_result,
        str(receipt.get("runner_telemetry_path") or ""),
        artifact_root,
        secret,
        runner_authority_public_key,
    )
    _require_available_budget_telemetry(runner_telemetry)
    expected = _usage_receipt_material(
        state,
        attempt,
        attempt_result,
        artifact_root,
        runner_telemetry=runner_telemetry,
        secret=secret,
    )
    supplied_signature = str(receipt.get("authority_signature") or "")
    if dict(receipt) != {**expected, "authority_signature": supplied_signature}:
        raise ValueError("usage authority receipt binding mismatch")
    if not hmac.compare_digest(
        supplied_signature, _authority_signature(expected, secret)
    ):
        raise ValueError("usage authority signature mismatch")
    return {
        "receipt_path": str(path),
        "receipt_file_sha256": file_sha256(path),
        "runner_telemetry": runner_telemetry,
        **dict(receipt),
    }


def _parse_canonical_test_result(
    path: Path,
    verification_command: Any,
) -> dict[str, int]:
    """Parse one strict structured result emitted by the canonical test runner."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError("canonical test runner result is not valid JSON") from exc
    required = {
        "schema_version",
        "result_type",
        "runner",
        "verification_command_sha256",
        "returncode",
        "failed_count",
        "passed_count",
    }
    if not isinstance(payload, Mapping) or set(payload) != required:
        raise ValueError("canonical test runner result has an invalid shape")
    if (
        payload.get("schema_version") != "1.0"
        or payload.get("result_type") != "wuyong-canonical-test-result"
        or payload.get("runner") != "host-canonical-test-runner"
        or payload.get("verification_command_sha256")
        != canonical_json_sha256(verification_command)
    ):
        raise ValueError("canonical test runner result identity or command binding is invalid")
    returncode = payload.get("returncode")
    if isinstance(returncode, bool) or not isinstance(returncode, int):
        raise ValueError("canonical test runner returncode must be an integer")
    failed = _nonnegative_int(payload.get("failed_count"), "failed_count")
    passed = _nonnegative_int(payload.get("passed_count"), "passed_count")
    return {
        "returncode": returncode,
        "failed_count": failed,
        "passed_count": passed,
    }


def _test_result_receipt_material(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    receipt: Mapping[str, Any],
    artifact_root: Path | str,
    *,
    state_secret: bytes,
    runner_public_key: str,
) -> dict[str, Any]:
    """Rebuild producer evidence without accepting caller-declared counts."""

    raw_output = _artifact_file(
        str(receipt.get("raw_output_artifact_path") or ""),
        artifact_root,
        "raw test output artifact",
    )
    binding = state.get("admission_binding") or {}
    admission = validate_admission_authority(state, state_secret)
    deadline_text = str((binding.get("budget_envelope") or {}).get("deadline_utc") or "")
    deadline = _utc_timestamp(deadline_text, "runner execution deadline")
    timing = _runner_timing_material(receipt, deadline)
    timeout_seconds = receipt.get("execution_timeout_seconds")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or timeout_seconds <= 0
    ):
        raise ValueError("runner test result timeout must be positive")
    returncode = receipt.get("returncode")
    if isinstance(returncode, bool) or not isinstance(returncode, int):
        raise ValueError("runner test result returncode must be an integer")
    timed_out = receipt.get("timed_out")
    if not isinstance(timed_out, bool):
        raise ValueError("runner test result timed_out must be boolean")
    status = str(receipt.get("status") or "")
    if timed_out:
        if status != "timeout" or returncode == 0:
            raise ValueError("runner timeout result is inconsistent")
    elif returncode == 0:
        if status != "pass":
            raise ValueError("runner passing result is inconsistent")
    elif status != "fail":
        raise ValueError("runner failing result is inconsistent")
    failed = 0 if status == "pass" else 1
    passed = 1 if status == "pass" else 0
    if (
        receipt.get("count_semantics") != "command-exit-status"
        or receipt.get("failed_count") != failed
        or receipt.get("passed_count") != passed
    ):
        raise ValueError("runner test counts are not mechanical command-exit counts")
    captured_bytes = raw_output.stat().st_size
    total_bytes = receipt.get("raw_output_total_bytes")
    output_limit = receipt.get("raw_output_limit_bytes")
    truncated = receipt.get("raw_output_truncated")
    if (
        isinstance(total_bytes, bool)
        or not isinstance(total_bytes, int)
        or total_bytes < captured_bytes
        or isinstance(output_limit, bool)
        or not isinstance(output_limit, int)
        or output_limit < 1
        or output_limit > HARD_MAX_RAW_OUTPUT_BYTES
        or not isinstance(truncated, bool)
        or captured_bytes > output_limit
    ):
        raise ValueError("runner raw output bounds are invalid")
    if truncated:
        if captured_bytes != output_limit or total_bytes <= captured_bytes:
            raise ValueError("runner truncated output accounting is invalid")
    elif total_bytes != captured_bytes:
        raise ValueError("runner complete output accounting is invalid")
    return {
        "schema_version": "1.0",
        "signature_scheme": RUNNER_SIGNATURE_SCHEME,
        "authority_key_id": _runner_public_key_id(runner_public_key),
        "admission_authority_signature": admission["authority_signature"],
        "producer": "wuyong-autonomous-host-runner",
        "producer_engine_sha256": file_sha256(RUNNER_PRODUCER_PATH),
        "loop_id": state.get("loop_id"),
        "attempt_id": attempt.get("attempt_id"),
        "action_hash": attempt.get("action_hash"),
        "oracle_id": binding.get("oracle_id"),
        "verification_command_sha256": canonical_json_sha256(
            binding.get("verification_command")
        ),
        "command_argv_sha256": canonical_json_sha256(
            _verification_argv(binding.get("verification_command"))
        ),
        **_execution_identity_material(binding),
        **timing,
        "execution_deadline_utc": deadline_text,
        "execution_timeout_seconds": timeout_seconds,
        "timed_out": timed_out,
        "returncode": returncode,
        "status": status,
        "raw_output_artifact_path": str(raw_output),
        "raw_output_artifact_sha256": file_sha256(raw_output),
        "raw_output_bytes": captured_bytes,
        "raw_output_total_bytes": total_bytes,
        "raw_output_truncated": truncated,
        "raw_output_limit_bytes": output_limit,
        "receipt_type": "autonomous-test-result",
        "count_semantics": "command-exit-status",
        "failed_count": failed,
        "passed_count": passed,
    }


def issue_test_result_receipt(
    state: Mapping[str, Any],
    raw_output_artifact_path: Path | str,
    artifact_root: Path | str,
    *,
    returncode: int,
    failed_count: int,
    passed_count: int,
    authority_secret: str | bytes | None = None,
) -> dict[str, Any]:
    """Refuse in-process signing; only autonomous_host_runner.py may produce it."""

    raise ValueError(
        "autonomous host runner producer receipt required; loop cannot sign caller test counts"
    )


def validate_test_result_receipt(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    receipt_path: Path | str,
    artifact_root: Path | str,
    authority_secret: str | bytes | None = None,
    runner_authority_public_key: str | bytes | None = None,
) -> dict[str, Any]:
    path = _artifact_file(receipt_path, artifact_root, "test_result_receipt_path")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(receipt, Mapping):
        raise ValueError("host test result receipt must be an object")
    state_secret, runner_public_key = _state_authority_context(
        authority_secret, runner_authority_public_key
    )
    expected = _test_result_receipt_material(
        state,
        attempt,
        receipt,
        artifact_root,
        state_secret=state_secret,
        runner_public_key=runner_public_key,
    )
    supplied_signature = str(receipt.get("authority_signature") or "")
    if dict(receipt) != {**expected, "authority_signature": supplied_signature}:
        raise ValueError("host test result authority receipt binding mismatch")
    _verify_runner_authority_signature(expected, supplied_signature, runner_public_key)
    return {
        "receipt_path": str(path),
        "receipt_file_sha256": file_sha256(path),
        **dict(receipt),
    }


def _progress_receipt_material(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
    secret: bytes,
) -> dict[str, Any]:
    if attempt_result.get("progress_kind") not in VERIFIED_PROGRESS_KINDS:
        raise ValueError("unsupported autonomous progress kind")
    attempts = state.get("attempts") or []
    attempt_index = next(
        (
            index
            for index, candidate in enumerate(attempts)
            if candidate.get("attempt_id") == attempt.get("attempt_id")
        ),
        -1,
    )
    if attempt_index < 1:
        raise ValueError("mechanical test improvement requires a previous attempt")
    previous_attempt = attempts[attempt_index - 1]
    previous_result = previous_attempt.get("result") or {}
    if not isinstance(previous_result, Mapping):
        raise ValueError("mechanical test improvement requires a previous result")
    before = validate_test_result_receipt(
        state,
        previous_attempt,
        str(previous_result.get("test_result_receipt_path") or ""),
        artifact_root,
        secret,
    )
    after = validate_test_result_receipt(
        state,
        attempt,
        str(attempt_result.get("test_result_receipt_path") or ""),
        artifact_root,
        secret,
    )
    if after["failed_count"] >= before["failed_count"]:
        raise ValueError("mechanical test improvement requires fewer failing tests")
    if after["passed_count"] < before["passed_count"]:
        raise ValueError("mechanical test improvement cannot reduce passing tests")
    if after["raw_output_artifact_sha256"] == before["raw_output_artifact_sha256"]:
        raise ValueError("mechanical test improvement requires changed canonical raw output")
    admission = validate_admission_authority(state, secret)
    usage = attempt_result.get("usage_receipt") or {}
    binding = state.get("admission_binding") or {}
    return {
        "schema_version": "1.0",
        "receipt_type": "autonomous-semantic-progress",
        "signature_scheme": "hmac-sha256",
        "authority_key_id": _authority_key_id(secret),
        "admission_authority_signature": admission["authority_signature"],
        "loop_id": state.get("loop_id"),
        "attempt_id": attempt.get("attempt_id"),
        "action_hash": attempt.get("action_hash"),
        "verifier_id": binding.get("verifier_id"),
        "oracle_id": binding.get("oracle_id"),
        "progress_kind": "test",
        "previous_attempt_id": previous_attempt.get("attempt_id"),
        "previous_attempt_result_sha256": previous_attempt.get("attempt_result_sha256"),
        "before_test_result_authority_signature": before["authority_signature"],
        "before_artifact_path": before["raw_output_artifact_path"],
        "before_artifact_sha256": before["raw_output_artifact_sha256"],
        "before_failed_count": before["failed_count"],
        "before_passed_count": before["passed_count"],
        "after_test_result_authority_signature": after["authority_signature"],
        "after_artifact_path": after["raw_output_artifact_path"],
        "after_artifact_sha256": after["raw_output_artifact_sha256"],
        "after_failed_count": after["failed_count"],
        "after_passed_count": after["passed_count"],
        "verification_command_sha256": canonical_json_sha256(
            binding.get("verification_command")
        ),
        "usage_authority_signature": str(usage.get("authority_signature") or ""),
        "previous_change_set": list(previous_result.get("change_set") or []),
        "previous_diff_sha256": str(previous_result.get("diff_sha256") or ""),
        "current_change_set": list(attempt_result.get("change_set") or []),
        "current_diff_sha256": str(attempt_result.get("diff_sha256") or ""),
        "authority_engine_sha256": file_sha256(AUTHORITY_ENGINE_PATH),
    }


def issue_progress_receipt(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
    authority_secret: str | bytes | None = None,
) -> dict[str, Any]:
    """Host-only: sign a narrowly allowlisted, mechanically verified progress claim."""

    secret = _authority_secret(authority_secret)
    if state.get("runtime_state_seal"):
        validate_runtime_state_seal(state, secret)
    receipt = _progress_receipt_material(
        state, attempt, attempt_result, artifact_root, secret
    )
    receipt["authority_signature"] = _authority_signature(receipt, secret)
    receipt_path = (
        Path(artifact_root).resolve(strict=False)
        / "aiskill-runtime"
        / "autonomous-loop-receipts"
        / _safe_artifact_component(state.get("loop_id"))
        / f"{_safe_artifact_component(attempt.get('attempt_id'))}-progress.json"
    )
    written = write_bound_json_artifact(receipt_path, receipt, artifact_root)
    return {
        "receipt_path": written["receipt_path"],
        "receipt_file_sha256": written["receipt_sha256"],
        **receipt,
    }


def validate_progress_receipt(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    receipt_path: Path | str,
    artifact_root: Path | str,
    authority_secret: str | bytes | None = None,
) -> dict[str, Any]:
    """Revalidate semantic progress under the external host authority chain."""

    path = _artifact_file(receipt_path, artifact_root, "progress_receipt_path")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(receipt, Mapping):
        raise ValueError("progress receipt must be an object")
    attempt_result = attempt.get("result") or {}
    secret = _authority_secret(authority_secret)
    expected = _progress_receipt_material(
        state, attempt, attempt_result, artifact_root, secret
    )
    supplied_signature = str(receipt.get("authority_signature") or "")
    if dict(receipt) != {**expected, "authority_signature": supplied_signature}:
        raise ValueError("progress authority receipt binding mismatch")
    if not hmac.compare_digest(
        supplied_signature, _authority_signature(expected, secret)
    ):
        raise ValueError("progress authority signature mismatch")
    return {
        "receipt_path": str(path),
        "receipt_file_sha256": file_sha256(path),
        **dict(receipt),
    }


def _normalize_attempt_result(
    state: Mapping[str, Any],
    attempt: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str | None,
) -> dict[str, Any]:
    normalized = copy.deepcopy(dict(attempt_result))
    claims_legacy_progress = normalized.get("progress_verified") is True or bool(
        normalized.get("progress_delta")
    )
    progress_path = normalized.get("progress_receipt_path")
    if progress_path:
        raise ValueError("caller-supplied progress receipt is forbidden")
    if claims_legacy_progress:
        raise ValueError("progress requires a host-authority semantic progress receipt")
    if artifact_root is not None:
        normalized = validate_attempt_artifacts(state, normalized, artifact_root)
    binding = state.get("admission_binding") or {}
    trusted_telemetry: Mapping[str, Any] | None = None
    if isinstance(binding.get("budget_envelope"), Mapping):
        usage_path = str(normalized.get("usage_receipt_path") or "").strip()
        if not usage_path:
            telemetry_path = str(
                normalized.get("runner_telemetry_receipt_path") or ""
            ).strip()
            if not telemetry_path:
                raise ValueError("budgeted autonomous attempt requires a host usage receipt")
            if artifact_root is None:
                raise ValueError(
                    "artifact_root is required to validate runner telemetry receipt"
                )
            telemetry = validate_runner_usage_telemetry(
                state, attempt, normalized, telemetry_path, artifact_root
            )
            unavailable = [
                field
                for field, status_field in (
                    ("tokens_used", "tokens_measurement_status"),
                    ("cost_microunits", "cost_measurement_status"),
                    ("tool_calls_used", "tool_calls_measurement_status"),
                )
                if telemetry.get(status_field) != "available"
            ]
            if not unavailable:
                raise ValueError(
                    "available runner telemetry must be admitted through a host usage receipt"
                )
            normalized["runner_telemetry"] = telemetry
            trusted_telemetry = telemetry
            normalized["budget_telemetry_status"] = "unavailable"
            normalized["budget_telemetry_unavailable_fields"] = unavailable
        else:
            if artifact_root is None:
                raise ValueError("artifact_root is required to validate host usage receipt")
            normalized["usage_receipt"] = validate_usage_receipt(
                state, attempt, normalized, usage_path, artifact_root
            )
            trusted_telemetry = normalized["usage_receipt"]["runner_telemetry"]
            normalized["runner_telemetry"] = trusted_telemetry
    if normalized.get("test_result_artifact_path") or normalized.get("test_result_sha256"):
        raise ValueError(
            "self-authenticated test result is forbidden; host test result receipt required"
        )
    caller_test_result_receipt_path = str(
        normalized.get("test_result_receipt_path") or ""
    ).strip()
    telemetry_test_result_receipt_path = str(
        trusted_telemetry.get("test_result_receipt_path")
        if isinstance(trusted_telemetry, Mapping)
        else ""
    ).strip()
    if caller_test_result_receipt_path and telemetry_test_result_receipt_path:
        if artifact_root is None:
            raise ValueError("artifact_root is required to compare test result receipts")
        caller_path = _artifact_file(
            caller_test_result_receipt_path,
            artifact_root,
            "test_result_receipt_path",
        )
        telemetry_path = _artifact_file(
            telemetry_test_result_receipt_path,
            artifact_root,
            "runner telemetry test_result_receipt_path",
        )
        if caller_path != telemetry_path:
            raise ValueError(
                "caller test result receipt does not match signed runner telemetry"
            )
    test_result_receipt_path = (
        telemetry_test_result_receipt_path or caller_test_result_receipt_path
    )
    if test_result_receipt_path:
        if artifact_root is None:
            raise ValueError("artifact_root is required to validate host test result receipt")
        normalized["test_result"] = validate_test_result_receipt(
            state, attempt, test_result_receipt_path, artifact_root
        )
        normalized["test_result_receipt_path"] = normalized["test_result"][
            "receipt_path"
        ]
        if normalized["test_result"].get("timed_out") is True:
            # A timeout can never be upgraded by caller-authored semantic fields.
            # Preserve it as a fail-closed unknown outcome until reconciliation.
            normalized["attempt_outcome"] = "timeout"
            normalized["outcome_certainty"] = "unknown"
            normalized["oracle_status"] = "unknown"
            normalized["verifier_status"] = "unknown"
        elif (
            normalized["test_result"].get("status") != "pass"
            or normalized["test_result"].get("returncode") != 0
        ):
            # Signed producer evidence dominates caller-authored semantic claims.
            normalized["attempt_outcome"] = "failed"
            normalized["outcome_certainty"] = "known"
            normalized["oracle_status"] = "fail"
            normalized["verifier_status"] = "not_run"
            if not str(normalized.get("failure_class") or "").strip():
                normalized["failure_class"] = "test-failure"
            if not str(normalized.get("error_code") or "").strip():
                normalized["error_code"] = (
                    "verification-command-returncode-"
                    f"{normalized['test_result'].get('returncode')}"
                )
    if normalized.get("progress_kind"):
        if artifact_root is None:
            raise ValueError("artifact_root is required to issue semantic progress receipt")
        progress = issue_progress_receipt(state, attempt, normalized, artifact_root)
        normalized["progress_receipt_path"] = progress["receipt_path"]
        normalized["progress_receipt"] = progress
    computed = _attempt_result_sha256(normalized)
    supplied = normalized.get("attempt_result_sha256")
    if supplied is not None and supplied != computed:
        raise ValueError("attempt_result_sha256 mismatch")
    normalized["attempt_result_sha256"] = computed
    return normalized


def _has_meaningful_progress(attempt_result: Mapping[str, Any]) -> bool:
    progress = attempt_result.get("progress_receipt")
    return bool(
        isinstance(progress, Mapping)
        and progress.get("receipt_type") == "autonomous-semantic-progress"
        and progress.get("authority_signature")
    )


def _finish_attempt(result: dict[str, Any], attempt_result: Mapping[str, Any]) -> dict[str, Any]:
    attempts = result.get("attempts", [])
    if not attempts or attempts[-1].get("status") != "running":
        raise ValueError("there is no running attempt to record")
    attempts[-1]["status"] = "recorded"
    attempts[-1]["finished_at"] = datetime.now(timezone.utc).isoformat()
    attempts[-1]["result"] = copy.deepcopy(dict(attempt_result))
    attempts[-1]["attempt_result_sha256"] = str(attempt_result["attempt_result_sha256"])
    links = attempt_result.get("evidence_links", [])
    if isinstance(links, list):
        result.setdefault("evidence_links", []).extend(str(link) for link in links)
    return attempts[-1]


def recompute_usage_totals(state: Mapping[str, Any]) -> dict[str, int]:
    totals = {field: 0 for field in USAGE_TOTAL_FIELDS}
    for attempt in state.get("attempts") or []:
        result = attempt.get("result") if isinstance(attempt, Mapping) else None
        usage = result.get("usage_receipt") if isinstance(result, Mapping) else None
        if not isinstance(usage, Mapping):
            continue
        totals["tokens_used"] += _nonnegative_int(usage.get("tokens_used"), "tokens_used")
        totals["cost_microunits"] += _nonnegative_int(
            usage.get("cost_microunits"), "cost_microunits"
        )
        totals["tool_calls_used"] += _nonnegative_int(
            usage.get("tool_calls_used"), "tool_calls_used"
        )
        totals["changed_files"] += _nonnegative_int(
            usage.get("changed_file_count"), "changed_file_count"
        )
        totals["diff_bytes"] += _nonnegative_int(usage.get("diff_bytes"), "diff_bytes")
    return totals


def budget_exhaustion_reasons(
    state: Mapping[str, Any], *, inclusive: bool, now: datetime | None = None
) -> list[str]:
    binding = state.get("admission_binding") or {}
    envelope = binding.get("budget_envelope")
    if not isinstance(envelope, Mapping):
        return []
    if binding.get("budget_envelope_sha256") != canonical_json_sha256(envelope):
        raise ValueError("budget envelope hash mismatch")
    deadline = datetime.fromisoformat(str(envelope["deadline_utc"]).replace("Z", "+00:00"))
    reasons: list[str] = []
    if (now or datetime.now(timezone.utc)) >= deadline:
        reasons.append("deadline_utc")
    totals = state.get("usage_totals") or {}
    pairs = (
        ("tokens_used", "token_limit"),
        ("cost_microunits", "cost_limit_microunits"),
        ("tool_calls_used", "tool_call_limit"),
        ("changed_files", "changed_file_limit"),
        ("diff_bytes", "diff_byte_limit"),
    )
    for total_field, limit_field in pairs:
        total = _nonnegative_int(totals.get(total_field), total_field)
        limit = _nonnegative_int(envelope.get(limit_field), limit_field)
        exhausted = total >= limit if inclusive else total > limit
        if exhausted:
            reasons.append(limit_field)
    return reasons


def _budget_semantics(state: Mapping[str, Any], reasons: Sequence[str]) -> str:
    if "user_iteration_budget" in reasons:
        return "hard_stop"
    policy = state.get("policy") or {}
    user_iteration_budget = (
        policy.get("user_iteration_budget") if isinstance(policy, Mapping) else None
    )
    if (
        isinstance(user_iteration_budget, int)
        and not isinstance(user_iteration_budget, bool)
        and len(state.get("attempts") or []) >= user_iteration_budget
    ):
        return "hard_stop"
    binding = state.get("admission_binding") or {}
    envelope = binding.get("budget_envelope") if isinstance(binding, Mapping) else None
    if isinstance(envelope, Mapping):
        semantics = str(envelope.get("budget_semantics") or "")
        if semantics in set(BUDGET_ORIGIN_SEMANTICS.values()):
            return semantics
    return "hard_stop"


def budget_boundary_status(state: Mapping[str, Any], reasons: Sequence[str]) -> str:
    return (
        "replan_required"
        if _budget_semantics(state, reasons) == "pause_replan"
        else "budget_exhausted"
    )


def mark_budget_exhausted(
    state: Mapping[str, Any], reasons: list[str]
) -> dict[str, Any]:
    result = copy.deepcopy(dict(state))
    if _budget_semantics(result, reasons) == "pause_replan":
        result["status"] = "replan_required"
        result["blocking_reasons"] = [
            f"host safety recovery budget reached; pause_replan: {item}"
            for item in reasons
        ]
        signal = {
            "signal": "host_safety_budget_reached",
            "action": "pause_replan",
            "count": max(1, len(result.get("attempts") or [])),
        }
        signals = [
            item
            for item in result.get("recovery_signals") or []
            if not (
                isinstance(item, Mapping)
                and item.get("signal") == signal["signal"]
            )
        ]
        result["recovery_signals"] = [*signals, signal]
    else:
        result["status"] = "budget_exhausted"
        result["blocking_reasons"] = [
            f"immutable autonomous budget exhausted: {item}" for item in reasons
        ]
    return result


def record_attempt_result(
    state: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str | None = None,
) -> dict[str, Any]:
    """Record one result and decide whether a bounded retry may be scheduled."""

    validate_admission_authority(state)
    result = copy.deepcopy(dict(state))
    attempts = result.get("attempts") or []
    if not attempts or attempts[-1].get("status") != "running":
        raise ValueError("there is no running attempt to record")
    normalized_result = _normalize_attempt_result(
        result, attempts[-1], attempt_result, artifact_root
    )
    attempt = _finish_attempt(result, normalized_result)
    result["usage_totals"] = recompute_usage_totals(result)
    if normalized_result.get("outcome_certainty") == "unknown":
        attempt["status"] = "unknown_outcome"
        result["status"] = "unknown_outcome"
        result["blocking_reasons"] = ["attempt outcome must be reconciled before retry"]
        return result
    if normalized_result.get("budget_telemetry_status") == "unavailable":
        unavailable = list(
            normalized_result.get("budget_telemetry_unavailable_fields") or []
        )
        result["status"] = "blocked"
        result["blocking_reasons"] = [
            "required budget telemetry unavailable: " + ", ".join(unavailable)
        ]
        return result
    over_budget = budget_exhaustion_reasons(result, inclusive=False)
    if over_budget:
        return mark_budget_exhausted(result, over_budget)

    fully_verified_by_workers = (
        normalized_result.get("attempt_outcome") == "success"
        and normalized_result.get("oracle_status") == "pass"
        and normalized_result.get("verifier_status") == "pass"
        and (
            not isinstance(
                (result.get("admission_binding") or {}).get("budget_envelope"),
                Mapping,
            )
            or (
                isinstance(normalized_result.get("test_result"), Mapping)
                and normalized_result["test_result"].get("status") == "pass"
                and normalized_result["test_result"].get("returncode") == 0
                and normalized_result["test_result"].get("timed_out") is False
            )
        )
    )
    if fully_verified_by_workers:
        result["status"] = "verification_candidate"
        result["blocking_reasons"] = ["external Verification Gate has not completed"]
        return result

    failure_class = str(normalized_result.get("failure_class") or "")
    if failure_class in BLOCKING_FAILURE_CLASSES:
        result["status"] = "blocked"
        result["blocking_reasons"] = [f"failure class is outside autonomous recovery: {failure_class}"]
        return result
    if failure_class not in RECOVERABLE_FAILURE_CLASSES:
        result["status"] = "needs_user_decision"
        result["blocking_reasons"] = [f"unknown or non-recoverable failure class: {failure_class or 'missing'}"]
        return result

    fingerprint = stable_failure_fingerprint(normalized_result)
    if fingerprint == result.get("last_failure_fingerprint"):
        result["same_failure_count"] = int(result.get("same_failure_count", 0)) + 1
    else:
        result["same_failure_count"] = 1
    result["last_failure_fingerprint"] = fingerprint

    if _has_meaningful_progress(normalized_result):
        result["no_progress_count"] = 0
    else:
        result["no_progress_count"] = int(result.get("no_progress_count", 0)) + 1

    policy = result["policy"]
    recovery_signals: list[dict[str, Any]] = []
    if result["same_failure_count"] >= policy["same_failure_limit"]:
        recovery_signals.append(
            {
                "signal": "same_failure_threshold_reached",
                "action": "change_hypothesis_and_inspect_deeper",
                "count": result["same_failure_count"],
            }
        )
    if result["no_progress_count"] >= policy["no_progress_limit"]:
        recovery_signals.append(
            {
                "signal": "no_progress_threshold_reached",
                "action": "replan_or_gather_new_evidence",
                "count": result["no_progress_count"],
            }
        )
    if len(result["attempts"]) >= policy["max_iterations"]:
        recovery_signals.append(
            {
                "signal": "iteration_review_interval_reached",
                "action": "summarize_and_continue_if_progress_or_new_path_exists",
                "count": len(result["attempts"]),
            }
        )
    result["recovery_signals"] = recovery_signals
    at_budget = budget_exhaustion_reasons(result, inclusive=True)
    user_iteration_budget = policy.get("user_iteration_budget")
    if (
        isinstance(user_iteration_budget, int)
        and len(result["attempts"]) >= user_iteration_budget
    ):
        at_budget.append("user_iteration_budget")
    if at_budget:
        result = mark_budget_exhausted(result, at_budget)
    else:
        result["status"] = "retry_scheduled"
        result["blocking_reasons"] = []
    return result


def reconcile_unknown_outcome(
    state: Mapping[str, Any], reconciliation: str, evidence_links: list[Mapping[str, Any]]
) -> dict[str, Any]:
    validate_admission_authority(state)
    result = copy.deepcopy(dict(state))
    exhausted = budget_exhaustion_reasons(result, inclusive=True)
    if exhausted:
        return mark_budget_exhausted(result, exhausted)
    if result.get("status") != "unknown_outcome" or not result.get("attempts"):
        raise ValueError("loop does not have an unknown outcome to reconcile")
    attempt = result["attempts"][-1]
    if not evidence_links or not all(isinstance(item, Mapping) for item in evidence_links):
        raise ValueError("reconciliation evidence must be a non-empty array of bound evidence objects")
    for evidence in evidence_links:
        if evidence.get("attempt_id") != attempt.get("attempt_id"):
            raise ValueError("reconciliation evidence attempt_id mismatch")
        if evidence.get("action_hash") != attempt.get("action_hash"):
            raise ValueError("reconciliation evidence action_hash mismatch")
        if not str(evidence.get("evidence_uri") or "").strip():
            raise ValueError("reconciliation evidence_uri is required")
    attempt["reconciliation"] = reconciliation
    attempt["reconciliation_evidence"] = copy.deepcopy(list(evidence_links))
    result.setdefault("evidence_links", []).extend(
        str(item["evidence_uri"]) for item in evidence_links
    )

    evidence_confirms_no_effect = all(
        item.get("postcondition_status") == "no-effect" for item in evidence_links
    )
    if (
        reconciliation == "confirmed-no-effect"
        and evidence_confirms_no_effect
        and attempt.get("side_effect_class") in {"readonly", "idempotent"}
    ):
        attempt["status"] = "reconciled-no-effect"
        at_budget = budget_exhaustion_reasons(result, inclusive=True)
        if at_budget:
            result = mark_budget_exhausted(result, at_budget)
        elif (
            isinstance(result["policy"].get("user_iteration_budget"), int)
            and len(result["attempts"])
            >= result["policy"]["user_iteration_budget"]
        ):
            result = mark_budget_exhausted(result, ["user_iteration_budget"])
        else:
            result["status"] = "retry_scheduled"
            result["blocking_reasons"] = []
        return result

    result["status"] = "needs_user_decision"
    result["blocking_reasons"] = ["unknown side effect cannot be safely replayed"]
    return result


def validate_evidence_manifest(
    gate_input: Mapping[str, Any],
    artifact_root: Path | str,
    expected_requirements: list[str] | None = None,
) -> dict[str, Any]:
    """Require gate evidence to resolve to non-empty, hash-matched ARTIFACT_ROOT files."""

    manifest_path = _artifact_file(
        str(gate_input.get("evidence_manifest_path") or ""),
        artifact_root,
        "evidence_manifest_path",
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifacts = manifest.get("artifacts") if isinstance(manifest, Mapping) else None
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("evidence manifest artifacts must be non-empty")
    if expected_requirements is not None and len(artifacts) != len(expected_requirements):
        raise ValueError("Verification Gate acceptance contract evidence count mismatch")
    resolved_artifacts: list[str] = []
    for index, entry in enumerate(artifacts):
        if not isinstance(entry, Mapping):
            raise ValueError(f"evidence manifest artifacts[{index}] must be an object")
        artifact = _artifact_file(
            str(entry.get("artifact_path") or ""),
            artifact_root,
            f"evidence manifest artifacts[{index}].artifact_path",
        )
        if artifact.stat().st_size == 0:
            raise ValueError(f"evidence artifact is empty: {artifact}")
        expected = _require_sha256(
            entry.get("sha256"), f"evidence manifest artifacts[{index}].sha256"
        )
        if file_sha256(artifact) != expected:
            raise ValueError(f"evidence artifact SHA256 mismatch: {artifact}")
        if (
            expected_requirements is not None
            and entry.get("evidence_requirement") != expected_requirements[index]
        ):
            raise ValueError(
                "Verification Gate acceptance contract evidence requirement mismatch"
            )
        resolved_artifacts.append(str(artifact))

    declared_evidence = gate_input.get("evidence") or []
    if declared_evidence:
        if not isinstance(declared_evidence, list) or not all(
            isinstance(item, Mapping)
            and str(item.get("reference") or "").strip()
            for item in declared_evidence
        ):
            raise ValueError(
                "Verification Gate evidence must be command-bound evidence objects"
            )
        resolved_declared = [
            str(
                _artifact_file(
                    str(item["reference"]),
                    artifact_root,
                    "Verification Gate evidence reference",
                )
            )
            for item in declared_evidence
        ]
        if resolved_declared != resolved_artifacts:
            raise ValueError("Verification Gate evidence does not match evidence manifest")
    return {
        "manifest_path": str(manifest_path),
        "manifest_sha256": file_sha256(manifest_path),
        "artifact_paths": resolved_artifacts,
    }


def validate_gate_acceptance_contract(
    binding: Mapping[str, Any],
    gate_input: Mapping[str, Any],
    artifact_root: Path | str,
    attempt_result: Mapping[str, Any],
) -> dict[str, Any]:
    """Require gate inputs and executable criteria to equal the admitted contract."""

    for field in ACCEPTANCE_CONTRACT_FIELDS:
        expected = binding.get(field)
        expected_hash = binding.get(f"{field}_sha256")
        if canonical_json_sha256(expected) != expected_hash:
            raise ValueError(
                f"Verification Gate acceptance contract binding hash mismatch: {field}"
            )
        if gate_input.get(field) != expected:
            raise ValueError(f"Verification Gate acceptance contract mismatch: {field}")

    done_when = binding.get("done_when")
    criteria = gate_input.get("acceptance_criteria")
    if not isinstance(done_when, list) or not done_when:
        raise ValueError("Verification Gate acceptance contract done_when is invalid")
    if not isinstance(criteria, list) or len(criteria) != len(done_when):
        raise ValueError("Verification Gate acceptance contract criteria count mismatch")
    for index, (criterion, expected) in enumerate(zip(criteria, done_when)):
        if not isinstance(criterion, Mapping):
            raise ValueError("Verification Gate acceptance contract criterion must be an object")
        if criterion.get("id") != f"criterion-{index + 1}" or criterion.get("criterion") != expected:
            raise ValueError("Verification Gate acceptance contract criterion mismatch")

    commands = _verification_argv(binding.get("verification_command"))
    command_results = gate_input.get("command_results")
    if (
        not isinstance(command_results, list)
        or len(command_results) != 1
    ):
        raise ValueError("Verification Gate acceptance contract command count mismatch")
    signed_test_result = attempt_result.get("test_result")
    if not isinstance(signed_test_result, Mapping):
        raise ValueError("Verification Gate requires a signed test result receipt")
    command_result = command_results[0]
    if not isinstance(command_result, Mapping) or command_result.get("command") != commands:
        raise ValueError("Verification Gate acceptance contract command mismatch")
    expected_result_fields = {
        "returncode": signed_test_result.get("returncode"),
        "timed_out": signed_test_result.get("timed_out"),
        "status": signed_test_result.get("status"),
        "test_result_receipt_sha256": signed_test_result.get("receipt_file_sha256"),
        "implementation_root": signed_test_result.get("implementation_root"),
        "execution_cwd": signed_test_result.get("execution_cwd"),
        "verification_executable_path": signed_test_result.get(
            "verification_executable_path"
        ),
        "verification_executable_sha256": signed_test_result.get(
            "verification_executable_sha256"
        ),
    }
    for field, expected in expected_result_fields.items():
        if command_result.get(field) != expected:
            raise ValueError(
                f"Verification Gate command result does not match signed test receipt: {field}"
            )

    requirements = binding.get("evidence_required")
    if not isinstance(requirements, list) or not all(
        isinstance(item, str) and item.strip() for item in requirements
    ):
        raise ValueError("Verification Gate acceptance contract evidence_required is invalid")
    return validate_evidence_manifest(
        gate_input, artifact_root, expected_requirements=list(requirements)
    )


def gate_output_allows_completion(gate_output: Mapping[str, Any]) -> bool:
    matrix = gate_output.get("acceptance_matrix")
    return bool(
        gate_output.get("completion_decision") == "pass"
        and isinstance(matrix, list)
        and matrix
        and all(isinstance(item, Mapping) and item.get("status") == "pass" for item in matrix)
        and all(gate_output.get(field) == [] for field in GATE_EMPTY_FIELDS)
    )


def validate_verification_receipt(
    state: Mapping[str, Any],
    receipt_reference: Mapping[str, Any],
    artifact_root: Path | str,
    expected_gate_output: Mapping[str, Any] | None = None,
    trusted_gate_evaluator: Any | None = None,
) -> dict[str, Any]:
    """Recompute every receipt binding and reject stale or tampered closeout evidence."""

    validate_admission_authority(state)
    path = _artifact_file(
        str(receipt_reference.get("receipt_path") or ""),
        artifact_root,
        "verification receipt_path",
    )
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(receipt, Mapping):
        raise ValueError("verification receipt must be an object")
    computed_receipt_sha256 = receipt_sha256(receipt)
    if (
        receipt.get("receipt_sha256") != computed_receipt_sha256
        or receipt_reference.get("receipt_sha256") != computed_receipt_sha256
    ):
        raise ValueError("verification receipt hash mismatch")
    if receipt.get("receipt_path") != str(path):
        raise ValueError("verification receipt path mismatch")
    expected_receipt_id = verification_receipt_id(receipt)
    if (
        receipt.get("receipt_id") != expected_receipt_id
        or receipt_reference.get("receipt_id") != expected_receipt_id
    ):
        raise ValueError("verification receipt_id mismatch")

    attempts = state.get("attempts") or []
    if not attempts or not isinstance(attempts[-1], Mapping):
        raise ValueError("verification receipt has no bound attempt")
    attempt = attempts[-1]
    attempt_result = attempt.get("result") or {}
    binding = state.get("admission_binding") or {}
    expected_fields = {
        "loop_id": state.get("loop_id"),
        "admission_id": binding.get("admission_id"),
        "admission_contract_hash": binding.get("admission_contract_hash"),
        "policy_decision_id": binding.get("policy_decision_id"),
        "attempt_id": attempt.get("attempt_id"),
        "action_hash": attempt.get("action_hash"),
        "attempt_result_sha256": attempt.get("attempt_result_sha256"),
        "change_set": attempt_result.get("change_set") or [],
        "diff_sha256": attempt_result.get("diff_sha256") or "",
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
    }
    for field, expected in expected_fields.items():
        if receipt.get(field) != expected:
            raise ValueError(f"verification receipt {field} mismatch")
    if attempt.get("attempt_result_sha256") != _attempt_result_sha256(attempt_result):
        raise ValueError("verification receipt attempt_result_sha256 mismatch")

    gate_input = receipt.get("gate_input")
    gate_output = receipt.get("gate_output")
    if not isinstance(gate_input, Mapping) or not isinstance(gate_output, Mapping):
        raise ValueError("verification receipt must contain full gate input and output")
    for field, expected in expected_fields.items():
        if gate_input.get(field) != expected:
            raise ValueError(f"Verification Gate input {field} mismatch")
    if gate_input.get("allowed_paths") != binding.get("allowed_paths"):
        raise ValueError("Verification Gate input allowed_paths mismatch")
    if gate_input.get("changed_files") != expected_fields["change_set"]:
        raise ValueError("Verification Gate input changed_files mismatch")
    contract_gate_input = copy.deepcopy(dict(gate_input))
    # Admission evidence and live command output have different trust sources.
    # Revalidate the admitted manifest files and hashes without treating them as
    # evidence that the trusted runner executed its command.
    contract_gate_input["evidence"] = []
    manifest = validate_gate_acceptance_contract(
        binding, contract_gate_input, artifact_root, attempt_result
    )
    if expected_gate_output is not None and dict(gate_output) != dict(expected_gate_output):
        raise ValueError("verification receipt gate output mismatch")

    gate_input_sha256 = canonical_json_sha256(gate_input)
    gate_output_sha256 = canonical_json_sha256(gate_output)
    acceptance_matrix_sha256 = canonical_json_sha256(gate_output.get("acceptance_matrix"))
    for field, actual in (
        ("gate_input_sha256", gate_input_sha256),
        ("gate_output_sha256", gate_output_sha256),
        ("acceptance_matrix_sha256", acceptance_matrix_sha256),
    ):
        if receipt.get(field) != actual:
            raise ValueError(f"verification receipt {field} mismatch")
    if receipt.get("evidence_manifest_sha256") != manifest["manifest_sha256"]:
        raise ValueError("verification receipt evidence_manifest_sha256 mismatch")
    engine_sha256 = file_sha256(VERIFICATION_GATE_ENGINE_PATH)
    if receipt.get("verification_gate_engine_sha256") != engine_sha256:
        raise ValueError("verification receipt engine hash mismatch")
    if trusted_gate_evaluator is None:
        canonical_output = evaluate_current_verification_gate(gate_input)
        if gate_output_allows_completion(gate_output):
            raise ValueError(
                "trusted host capability unavailable across process/session; rerun verification"
            )
    else:
        canonical_output = trusted_gate_evaluator(gate_input)
    if canonical_output != dict(gate_output):
        raise ValueError("canonical Verification Gate output mismatch")
    if binding.get("behavior_write") is True:
        validate_attempt_artifacts(state, attempt_result, artifact_root)
    return dict(receipt)


def apply_verification_gate(
    state: Mapping[str, Any],
    gate_output: Mapping[str, Any],
    receipt_reference: Mapping[str, Any],
    artifact_root: Path | str,
    *,
    trusted_gate_evaluator: Any | None = None,
) -> dict[str, Any]:
    validate_admission_authority(state)
    exhausted = budget_exhaustion_reasons(state, inclusive=False)
    if exhausted:
        raise ValueError(
            f"Verification Gate cannot complete after budget exhaustion: {', '.join(exhausted)}"
        )
    result = copy.deepcopy(dict(state))
    if result.get("status") != "verification_candidate":
        raise ValueError("Verification Gate can only close a verification candidate")
    receipt = validate_verification_receipt(
        result,
        receipt_reference,
        artifact_root,
        expected_gate_output=gate_output,
        trusted_gate_evaluator=trusted_gate_evaluator,
    )
    result["verification_gate"] = {
        "completion_decision": str(gate_output.get("completion_decision") or "unverified"),
        "gate_output": copy.deepcopy(dict(gate_output)),
        "receipt_id": str(receipt_reference["receipt_id"]),
        "receipt_path": str(receipt_reference["receipt_path"]),
        "receipt_sha256": str(receipt_reference["receipt_sha256"]),
        "gate_input_sha256": str(receipt["gate_input_sha256"]),
        "acceptance_matrix_sha256": str(receipt["acceptance_matrix_sha256"]),
        "evidence_manifest_sha256": str(receipt["evidence_manifest_sha256"]),
        "verification_gate_engine_sha256": str(receipt["verification_gate_engine_sha256"]),
    }
    result.setdefault("evidence_links", []).extend(
        str(item["reference"])
        for item in receipt["gate_input"].get("evidence") or []
        if isinstance(item, Mapping) and item.get("reference")
    )
    if gate_output_allows_completion(gate_output):
        result["status"] = "verified_done"
        result["blocking_reasons"] = []
    else:
        result["status"] = "blocked"
        result["blocking_reasons"] = [
            f"Verification Gate decision: {gate_output.get('completion_decision') or 'unverified'}"
        ]
    return result


def stable_failure_fingerprint(failure: Mapping[str, Any]) -> str:
    stable = {field: failure.get(field) for field in FAILURE_FINGERPRINT_FIELDS}
    payload = json.dumps(stable, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def progress_update_due(state: Mapping[str, Any], now: str | None = None) -> bool:
    if state.get("status") != "running_attempt" or not state.get("attempts"):
        return False
    attempt = state["attempts"][-1]
    baseline = attempt.get("last_progress_update_at") or attempt.get("started_at")
    if not baseline:
        return True
    current = datetime.fromisoformat(now or datetime.now(timezone.utc).isoformat())
    started = datetime.fromisoformat(str(baseline))
    return (current - started).total_seconds() >= state["policy"].get("progress_interval_seconds", 30)


def _state_digest(state: Mapping[str, Any]) -> str:
    payload = {key: value for key, value in state.items() if key != "state_hash"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _bounded_path(path: Path, artifact_root: Path) -> tuple[Path, Path]:
    root = artifact_root.resolve(strict=False)
    resolved = path.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("state path is outside artifact root") from exc
    return resolved, root


def write_bound_json_artifact(
    artifact_path: Path | str,
    payload: Mapping[str, Any],
    artifact_root: Path | str,
) -> dict[str, str]:
    root_input = Path(artifact_root)
    root_input.mkdir(parents=True, exist_ok=True)
    path, _ = _bounded_path(Path(artifact_path), root_input)
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return {"receipt_path": str(path), "receipt_sha256": file_sha256(path)}


def save_loop_state(state_path: Path | str, state: Mapping[str, Any], artifact_root: Path | str) -> None:
    payload = seal_runtime_state(state, transition_kind="state-save")
    root_input = Path(artifact_root)
    root_input.mkdir(parents=True, exist_ok=True)
    path, _ = _bounded_path(Path(state_path), root_input)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload["state_hash"] = _state_digest(payload)
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_loop_state(state_path: Path | str, artifact_root: Path | str) -> dict[str, Any]:
    path, _ = _bounded_path(Path(state_path), Path(artifact_root))
    payload = json.loads(path.read_text(encoding="utf-8"))
    expected = payload.get("state_hash")
    if not isinstance(expected, str) or expected != _state_digest(payload):
        raise ValueError("loop state hash mismatch")
    validate_admission_authority(payload)
    validate_runtime_state_seal(payload)
    for attempt in payload.get("attempts") or []:
        attempt_result = attempt.get("result") if isinstance(attempt, Mapping) else None
        if not isinstance(attempt_result, Mapping):
            continue
        if attempt.get("attempt_result_sha256") != _attempt_result_sha256(attempt_result):
            raise ValueError("attempt result hash mismatch")
        if payload.get("admission_binding", {}).get("behavior_write") is True:
            validate_attempt_artifacts(payload, attempt_result, artifact_root)
        if isinstance(
            payload.get("admission_binding", {}).get("budget_envelope"), Mapping
        ):
            usage_path = str(attempt_result.get("usage_receipt_path") or "").strip()
            if not usage_path:
                raise ValueError("budgeted autonomous attempt is missing host usage receipt")
            usage = validate_usage_receipt(
                payload, attempt, attempt_result, usage_path, artifact_root
            )
            if attempt_result.get("usage_receipt") != usage:
                raise ValueError("usage authority receipt binding mismatch")
        test_receipt_path = str(
            attempt_result.get("test_result_receipt_path") or ""
        ).strip()
        if test_receipt_path:
            test_result = validate_test_result_receipt(
                payload, attempt, test_receipt_path, artifact_root
            )
            if attempt_result.get("test_result") != test_result:
                raise ValueError("host test result receipt binding mismatch")
        progress_path = attempt_result.get("progress_receipt_path")
        if progress_path:
            progress = validate_progress_receipt(payload, attempt, progress_path, artifact_root)
            if attempt_result.get("progress_receipt") != progress:
                raise ValueError("progress receipt binding mismatch")
    recomputed_totals = recompute_usage_totals(payload)
    if payload.get("usage_totals") != recomputed_totals:
        raise ValueError("cumulative usage totals mismatch")
    budget_transitioned = False
    over_budget = budget_exhaustion_reasons(payload, inclusive=False)
    must_transition_over_budget = bool(
        any(item != "deadline_utc" for item in over_budget)
        or payload.get("status") not in TERMINAL_STATUSES
    )
    if (
        over_budget
        and must_transition_over_budget
        and payload.get("status") != budget_boundary_status(payload, over_budget)
    ):
        payload = mark_budget_exhausted(payload, over_budget)
        budget_transitioned = True
    at_budget = budget_exhaustion_reasons(payload, inclusive=True)
    if at_budget and payload.get("status") in STARTABLE_STATUSES:
        payload = mark_budget_exhausted(payload, at_budget)
        budget_transitioned = True
    gate_state = payload.get("verification_gate") or {}
    if gate_state.get("receipt_path"):
        validate_verification_receipt(
            payload,
            {
                "receipt_id": gate_state.get("receipt_id"),
                "receipt_path": gate_state.get("receipt_path"),
                "receipt_sha256": gate_state.get("receipt_sha256"),
            },
            artifact_root,
            expected_gate_output=gate_state.get("gate_output") or {},
        )
    if budget_transitioned:
        payload = seal_runtime_state(
            payload, transition_kind="budget-boundary-on-resume"
        )
        payload["state_hash"] = _state_digest(payload)
    return payload


def validate_loop_state(state: Mapping[str, Any], schema_path: Path | str) -> list[str]:
    """Perform the deterministic subset of schema checks needed by the runtime."""

    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    errors: list[str] = []
    for field in schema.get("required", []):
        if field not in state:
            errors.append(f"missing required field: {field}")
    if schema.get("additionalProperties") is False:
        allowed = set((schema.get("properties") or {}).keys())
        for field in state:
            if field not in allowed:
                errors.append(f"unknown field: {field}")
    if state.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version must be 2.0")
    statuses = schema.get("properties", {}).get("status", {}).get("enum", [])
    if statuses and state.get("status") not in statuses:
        errors.append(f"unsupported status: {state.get('status')}")
    if not isinstance(state.get("attempts"), list):
        errors.append("attempts must be an array")
    else:
        item_schema = schema.get("properties", {}).get("attempts", {}).get("items", {})
        item_allowed = set((item_schema.get("properties") or {}).keys())
        for index, attempt in enumerate(state["attempts"]):
            if not isinstance(attempt, Mapping):
                errors.append(f"attempts[{index}] must be an object")
                continue
            for field in item_schema.get("required", []):
                if field not in attempt:
                    errors.append(f"attempts[{index}] missing required field: {field}")
            if item_schema.get("additionalProperties") is False:
                for field in attempt:
                    if field not in item_allowed:
                        errors.append(f"attempts[{index}] unknown field: {field}")
            for field in ("action_digest", "action_hash", "attempt_result_sha256"):
                if field in attempt and not re.fullmatch(r"[0-9a-f]{64}", str(attempt[field])):
                    errors.append(f"attempts[{index}] {field} must be SHA256")
            if attempt.get("status") != "running" and isinstance(attempt.get("result"), Mapping):
                if "attempt_result_sha256" not in attempt:
                    errors.append(f"attempts[{index}] missing required field: attempt_result_sha256")
    if not isinstance(state.get("policy"), Mapping):
        errors.append("policy must be an object")
    else:
        policy_schema = schema.get("properties", {}).get("policy", {})
        policy_allowed = set((policy_schema.get("properties") or {}).keys())
        for field in policy_schema.get("required", []):
            if field not in state["policy"]:
                errors.append(f"policy missing required field: {field}")
        if policy_schema.get("additionalProperties") is False:
            for field in state["policy"]:
                if field not in policy_allowed:
                    errors.append(f"policy unknown field: {field}")
    binding = state.get("admission_binding")
    if binding is not None:
        binding_schema = schema.get("properties", {}).get("admission_binding", {})
        if not isinstance(binding, Mapping):
            errors.append("admission_binding must be an object")
        else:
            for field in binding_schema.get("required", []):
                if field not in binding:
                    errors.append(f"admission_binding missing required field: {field}")
            allowed = set((binding_schema.get("properties") or {}).keys())
            if binding_schema.get("additionalProperties") is False:
                for field in binding:
                    if field not in allowed:
                        errors.append(f"admission_binding unknown field: {field}")
    gate = state.get("verification_gate")
    gate_schema = schema.get("properties", {}).get("verification_gate", {})
    if not isinstance(gate, Mapping):
        errors.append("verification_gate must be an object")
    else:
        for field in gate_schema.get("required", []):
            if field not in gate:
                errors.append(f"verification_gate missing required field: {field}")
        allowed = set((gate_schema.get("properties") or {}).keys())
        if gate_schema.get("additionalProperties") is False:
            for field in gate:
                if field not in allowed:
                    errors.append(f"verification_gate unknown field: {field}")
        for field in (
            "receipt_sha256",
            "gate_input_sha256",
            "acceptance_matrix_sha256",
            "evidence_manifest_sha256",
            "verification_gate_engine_sha256",
        ):
            value = gate.get(field)
            if value and not SHA256_PATTERN.fullmatch(str(value)):
                errors.append(f"verification_gate {field} must be SHA256")
        if state.get("status") == "verified_done":
            if not gate_output_allows_completion(gate.get("gate_output") or {}):
                errors.append("verified_done requires a completed canonical Verification Gate output")
            if not gate.get("receipt_path") or not gate.get("receipt_sha256"):
                errors.append("verified_done requires a bound verification receipt")
    return errors
